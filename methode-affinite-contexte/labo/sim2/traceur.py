"""Traceur de lumière aux seuls points utiles : la même physique que Cycles, sans fabriquer d'image.

Une scène au format 2 (`tuile.py`, `labo/trace/rendre.py`) donne directement ce que l'extraction lirait dans les rendus : chaque pixel de la vue de référence, et chaque cellule dans
les autres vues, sous chaque LED. Deux idées font la vitesse :

- on ne trace que les pixels lus, pas les huit images entières
- à chaque rebond, le point touché est éclairé par **toutes** les LED. Cycles n'en tire qu'une : 1 024 de ses échantillons font 34 mesures par LED, autant que 34 des nôtres

Les matières reprennent le Principled BSDF de Cycles 5.2 (Apache-2.0, https://github.com/blender/cycles, tag v5.2.0) : GGX, diffus EON, vernis, sheen LTC, couches pesées par ses tables
d'albédo (`tables_cycles.npz`), marche aléatoire sous la surface. Les rayons passent par OptiX, grâce à Mitsuba 3 et Dr.Jit (BSD-3).
"""

import os
import math
from pathlib import Path

import drjit as dr
import mitsuba as mi
import numpy as np
import torch

from labo.sim2.banque import SurGPU

mi.set_variant("cuda_ad_rgb")

F, U, M, V3, V2, C3 = mi.Float, mi.UInt32, mi.Mask, mi.Vector3f, mi.Vector2f, mi.Color3f
V4 = mi.Vector4f
PI = math.pi
ECART = 1e-3        # mm, départ d'un rayon hors de sa surface
FLOU_BRILLANT = 0.3  # `blur_glossy` de `rendre.py`
ENTREE, SOUS = (0.0, 3) if os.environ.get("GRAIN_ANCIEN") else (0.35, 12)  # part des rayons qui entrent sous une surface sombre, et rayons en plus là où la lumière entre (`tracer_net`). GRAIN_ANCIEN : le simulateur d'avant E272, pour le comparer
ECRETAGE = 300.0    # somme RVB au-delà de laquelle une contribution indirecte est bornée. Cycles : 30 (`sample_clamp_indirect` = 10), à remettre pour s'y comparer
ROULETTE = 20.0     # survie d'un chemin de poids w : w * ROULETTE. À 1, un reflet sur du plastique noir (0,05) passait une fois sur 20, 20 fois trop clair : des points blancs
N_MAT = 40
SUR = {k: i for i, k in enumerate(("metal", "w2", "sigma", "sheen", "sheen_r", "vernis", "vernis_r", "aniso", "fond", "sss", "tA", "nA", "cA", "tB", "nB", "cB", "lambert", "tC", "nC", "cC", "verre", "halo_n", "rebond", "ampA", "cl0", "cl1", "cl2", "te0", "te1", "te2", "ter", "teb", "phase"))}
VARIE = ("cl0", "cl1", "cl2", "te0", "te1", "te2", "ter", "teb", "phase")  # variation de couleur d'une même matière (E264) : clarté et teinte à trois échelles, direction de la teinte
_h = np.random.default_rng(264)
ONDES = []  # par échelle (0,5 à 2 mm, 2 à 10, 10 à 50) : huit ondes planes au hasard, fixes
for _bas in (0.5, 2.0, 10.0):
    _d = _h.normal(size=(8, 3))
    ONDES.append((_d / np.linalg.norm(_d, axis=1, keepdims=True) * 2 * PI / np.exp(_h.uniform(math.log(_bas), math.log(4.5 * _bas), (8, 1))), _h.uniform(0, 2 * PI, (8, 2)), _h.uniform(0.5, 9.5, 8)))
LONGUEURS = (0.61, 0.54, 0.465)  # micromètres, centres des trois canaux : le halo d'un poli fin diffuse plus le bleu


def _t(x):
    """Tableau torch ou numpy vers un tampon Dr.Jit à plat."""
    x = torch.as_tensor(np.ascontiguousarray(x) if isinstance(x, np.ndarray) else x).to("cuda")
    return x.reshape(-1).contiguous()


def tampon(x, genre=F):
    x = _t(x)
    return genre(x.float() if genre is F else x.to(torch.int64).to(torch.uint32) if genre is U else x)


class Maillage:
    """Maillage sur GPU, avec les mêmes questions que `lecture.Rayons` : premier contact et occultation. Entrées et sorties en torch."""

    def __init__(self, v, f):
        vide = mi.TensorXf()
        m = mi.Mesh("m", mi.TensorXu(tampon(f, U), (len(f), 3)), mi.TensorXf(tampon(v), (len(v), 3)), vide, vide, face_normals=True)
        self.scene = mi.load_dict({"type": "scene", "m": m})
        self.v, self.f = _t(v).float().view(-1, 3), _t(f).long().view(-1, 3)

    @staticmethod
    def rayon(o, d, t=None):
        o, d = (mi.Point3f(*(F(x[:, k].contiguous()) for k in range(3))) for x in (o.float(), d.float()))
        r = mi.Ray3f(o, V3(d))
        if t is not None:
            r.maxt = F(t.float().contiguous())
        return r

    def premier(self, o, d):
        if not len(o):
            return o.new_zeros(0, dtype=torch.long), o.new_zeros(0)
        pi = self.scene.ray_intersect_preliminary(self.rayon(o, d), coherent=False)
        t, i = pi.t.torch(), pi.prim_index.torch().long()
        ok = torch.isfinite(t)
        return torch.where(ok, i, -1), t

    def occulte(self, o, d, t):
        if not len(o):
            return o.new_zeros(0, dtype=torch.bool)
        x = self.scene.ray_test(self.rayon(o, d, t), coherent=False)
        return dr.select(x, F(1), F(0)).torch() > 0.5

    def normales(self, i):
        a, b, c = self.v[self.f[i]].double().unbind(1)
        n = torch.linalg.cross(b - a, c - a)
        return (n / n.norm(dim=1, keepdim=True).clamp_min(1e-20)).float()


def paquet_tuile(geo, m, i, couche):
    """Les canaux que lit le traceur [n, n, 8] : pente en u et en v (dérivée d'une spline cubique, comme l'interpolation de Blender), rugosité, F0, couleur, poids du halo (second lobe)."""
    t = {k: torch.as_tensor(np.asarray(geo[f"t{couche}{i}_{k}"], np.float32), device="cuda") for k in "hrcsw" if f"t{couche}{i}_{k}" in geo}
    if not t:
        return None
    n = next(iter(t.values())).shape[0]
    x = torch.zeros(n, n, 8, device="cuda")
    if "h" in t:
        h, pas = t["h"], m["cote" + couche] / n
        lisse = lambda y, axe: (torch.roll(y, 1, axe) + 4 * y + torch.roll(y, -1, axe)) / 6
        x[..., 0] = lisse((torch.roll(h, -1, 1) - torch.roll(h, 1, 1)) / (2 * pas), 0)
        x[..., 1] = lisse((torch.roll(h, -1, 0) - torch.roll(h, 1, 0)) / (2 * pas), 1)
        if m.get("creux") and couche == "A":
            bas, haut = m["creux_bornes"]
            x[..., 4:7] += torch.log(1 - m["creux"] * (1 - ((h - bas) / (haut - bas)).clamp(0, 1)))[..., None]
    for k, j in (("r", 2), ("s", 3), ("w", 7)):
        if k in t:
            x[..., j] = t[k]
    if "c" in t:
        x[..., 4:7] += t["c"]
    return x


class Scene:
    """Une scène au format 2, prête à tracer."""

    tables, gpu = None, SurGPU()

    def __init__(self, desc, geo):
        self.desc, self.masques = desc, {}
        self.lueur = float(desc.get("lueur", 0.0))  # la pièce n'est jamais tout à fait noire : part de l'éclairement que chaque direction libre renvoie
        v, f = np.asarray(geo["v"], np.float32), np.asarray(geo["f"], np.int64)
        n = np.asarray(geo["n"], np.float32)
        nf, mats = len(f), desc["mats"]
        s = desc["support"]
        self.n_objet, self.faces_objet = nf, f
        self.maillage_objet = Maillage(v, f)  # sans support, comme le maillage donné à l'extraction
        coins = torch.zeros(nf, 3, 16, device="cuda")
        c = lambda k, d: torch.as_tensor(np.asarray(geo[k], np.float32), device="cuda").view(nf, 3, d)
        coins[..., 0:3], coins[..., 3] = c("rho", 3), c("r1", 1)[..., 0]
        coins[..., 4:7], coins[..., 7] = c("f0", 3), c("r2", 1)[..., 0]
        coins[..., 8:10], coins[..., 10] = c("uv", 2), c("m", 1)[..., 0]
        if "tan" in geo:
            coins[..., 12:15] = c("tan", 3)
        if "halo" in geo:  # logarithme du poids du second lobe, au coin : taches, rayures trop fines pour l'image, zones polies
            coins[..., 11] = c("halo", 1)[..., 0]
        e = torch.as_tensor(np.asarray(geo["e"]).astype(np.int64), device="cuda")
        self.etiquettes = torch.as_tensor(np.asarray(geo["e_vrai"]).astype(np.int64), device="cuda") if "e_vrai" in geo else e
        if s:  # le support : un disque, purement diffus
            k = 96
            a = np.linspace(0, 2 * np.pi, k, endpoint=False)
            d = np.stack([desc["cible"][0] + s["rayon"] * np.cos(a), desc["cible"][1] + s["rayon"] * np.sin(a), np.full(k, s["z"])], 1).astype(np.float32)
            fs = len(v) + np.stack([np.zeros(k - 2, int), np.arange(1, k - 1), np.arange(2, k)], 1)
            v, f = np.vstack([v, d]), np.vstack([f, fs])
            n = np.vstack([n, np.tile(np.array([[0, 0, 1.0]], np.float32), (k, 1))])
            sol = torch.zeros(len(fs), 3, 16, device="cuda")
            sol[..., 0:3], sol[..., 3], sol[..., 7] = s["albedo"], 1, 1
            coins, e = torch.cat([coins, sol]), torch.cat([e, torch.full((len(fs),), len(mats), device="cuda")])
        self.maillage = Maillage(v, f)
        self.V, self.N, self.f = tampon(v), tampon(n), tampon(f, U)
        self.coins_t = coins
        self.coins, self.e = tampon(coins), tampon(e, U)
        table, tuiles, decal = torch.zeros(len(mats) + 1, N_MAT), [], 0
        for i, m in enumerate(mats):
            l = {"metal": m["metal"], "w2": m["w2"], "sigma": min(1.0, m["sigma"]), "sheen": m["sheen"], "sheen_r": m.get("sheen_r", 0.4), "vernis": m["vernis"],
                 "vernis_r": m.get("vernis_r", 0.06), "aniso": m["aniso"] if "tan" in geo else 0.0, "fond": float(m["metal"] and m["fond"] > 0), "sss": m.get("sss_mm", 0.0), "verre": m.get("verre", 0.0),
                 "halo_n": m.get("halo_n", 0.0), "rebond": m.get("rebond", 0.0), "ampA": m.get("ampA", 1.0), **{k: m.get(k, 0.0) for k in VARIE}}
            for couche in "ABC":
                x = self.gpu(tuple(m["tuile" + couche])) if "tuile" + couche in m else paquet_tuile(geo, m, i, couche)
                if x is not None:
                    l["t" + couche], l["n" + couche], l["c" + couche] = decal, x.shape[0], 1 / m["cote" + couche]
                    tuiles.append(x.half().reshape(-1))
                    decal += x.shape[0] ** 2
            for k, w in l.items():
                table[i, SUR[k]] = float(w)
        table[len(mats), SUR["lambert"]] = 1
        self.table = tampon(table)
        self.tuiles = dr.cuda.ad.Float16(torch.cat(tuiles) if tuiles else torch.zeros(8, device="cuda", dtype=torch.float16))
        self.verre, self.rebond = any(m.get("verre") for m in mats), any(m.get("rebond") for m in mats)
        self.varie = any(m.get("phase") for m in mats)
        self.sss, self.metal = any(m.get("sss_mm") for m in mats), any(m["metal"] for m in mats)
        self.matiere = e[: self.n_objet]
        self.sousface = torch.tensor([bool(m.get("sss_mm")) for m in mats], device="cuda")
        self.bruyante = torch.tensor([bool(m.get("sss_mm") or m["metal"] or m.get("verre")) for m in mats], device="cuda")
        if Scene.tables is None:
            with np.load(Path(__file__).with_name("tables_cycles.npz")) as z:
                Scene.tables = {k: tampon(z[k]) for k in z.files}
                dr.eval(Scene.tables)


# ------------------------------------------------------------------------------------------------ lectures

def moyenne(c):
    """Moyenne des trois couleurs. `dr.mean` écrirait la taille du lot dans le noyau, qui se recompilerait à chaque scène."""
    return (c.x + c.y + c.z) * (1 / 3)


def table1(t, x, n, debut=0):
    x = dr.clip(x, 0, 1) * (n - 1)
    i = dr.minimum(U(x), n - 2)
    a = x - F(i)
    return dr.lerp(dr.gather(F, t, debut + i), dr.gather(F, t, debut + i + 1), a)


def table2(t, x, y, n, debut=0):
    """Tables 32 x 32 de Cycles : `x` varie le plus vite."""
    y = dr.clip(y, 0, 1) * (n - 1)
    j = dr.minimum(U(y), n - 2)
    return dr.lerp(table1(t, x, n, debut + j * n), table1(t, x, n, debut + (j + 1) * n), y - F(j))


def table3(t, x, y, z, n=16):
    z = dr.clip(z, 0, 1) * (n - 1)
    k = dr.minimum(U(z), n - 2)
    return dr.lerp(table2(t, x, y, n, k * n * n), table2(t, x, y, n, (k + 1) * n * n), z - F(k))


def lire_tuile(sc, base, n, u, v, actif):
    """Huit canaux d'une tuile périodique, en bilinéaire."""
    x, y = u * n - 0.5, v * n - 0.5
    x0, y0 = dr.floor(x), dr.floor(y)
    a, b = x - x0, y - y0
    N = mi.Int32(n)
    boucle = lambda q: U(((mi.Int32(q) % N) + N) % N)
    i0, i1, j0, j1 = boucle(x0), boucle(x0 + 1), boucle(y0), boucle(y0 + 1)
    n = U(n)
    s = [F(0)] * 8
    for i, j, w in ((i0, j0, (1 - a) * (1 - b)), (i1, j0, a * (1 - b)), (i0, j1, (1 - a) * b), (i1, j1, a * b)):
        p = 2 * (base + j * n + i)
        g = [dr.gather(dr.cuda.ad.Array4f16, sc["tuiles"], p + k, actif) for k in (0, 1)]
        for k in range(8):
            s[k] = s[k] + F(g[k // 4][k % 4]) * w
    return s


class Point:
    """Ce qu'il faut savoir d'un point de surface pour l'éclairer. Structure lue par Dr.Jit."""

    DRJIT_STRUCT = {"P": V3, "Ng": V3, "Ns": V3, "N": V3, "Nd": V3, "Nc": V3, "T": V3, "V": V3, "rho": C3, "f0": C3, "a1": F, "a2": F, "w2": F, "w2c": C3, "sigma": F, "metal": M, "fond": F, "sheen": F, "sheen_r": F,
                    "vernis": F, "vernis_r": F, "ac": F, "aniso": F, "sss": F, "nv": F, "nvc": F, "wd1": F, "wd2": F, "ws": F, "wsheen": F, "wcoat": F, "ecoat": F, "ab1": F, "ab2": F, "acoat": F, "asheen": F, "verre": F,
                    "lambert": M, "prim": U, "b": V2, "Nb": V3, "pente": V3, "efface": C3}


def fresnel(c, eta):
    g2 = eta * eta - 1 + c * c
    g = dr.sqrt(dr.maximum(g2, 0))
    a = (g - c) / (g + c)
    b = (c * (g + c) - 1) / (c * (g - c) + 1)
    return dr.select(g2 > 0, 0.5 * a * a * (1 + b * b), 1)


def valide(Ng, V, N):
    """`ensure_valid_specular_reflection` de Cycles : la normale penchée juste assez pour que le reflet sorte de la surface."""
    R = 2 * dr.dot(N, V) * N - V
    iz = dr.dot(V, Ng)
    seuil = dr.minimum(0.9 * iz, 0.01)
    X = dr.normalize(N - dr.dot(N, Ng) * Ng)
    ix = dr.dot(V, X)
    a = ix * ix + iz * iz
    b = 2 * (a + iz * seuil)
    c = (seuil + iz) ** 2
    d = dr.safe_sqrt(b * b - 4 * a * c)
    nz2 = dr.clip(dr.select(ix < 0, b + d, b - d) / dr.maximum(4 * a, 1e-12), 0, 1)
    M_ = dr.safe_sqrt(1 - nz2) * X + dr.sqrt(nz2) * Ng
    return dr.select(dr.dot(Ng, R) >= seuil, N, dr.normalize(M_))


def surface(sc, tab, prim, b, V, actif, min_pdf, releve=None):
    """Géométrie, matière et poids des couches au point touché. `V` va vers l'observateur. `releve` : (place, masque) des premiers points, dont la couleur et la normale viennent d'un relevé (`tracer`, `releve`)."""
    g3 = lambda t, i: dr.gather(V3, t, i, actif)
    i = [dr.gather(U, sc["f"], 3 * prim + k, actif) for k in range(3)]
    P, Nn = [g3(sc["V"], x) for x in i], [g3(sc["N"], x) for x in i]
    w = (1 - b.x - b.y, b.x, b.y)
    q = Point()
    q.prim, q.b, q.V = prim, b, V
    q.P = P[0] * w[0] + P[1] * w[1] + P[2] * w[2]
    e1, e2 = P[1] - P[0], P[2] - P[0]
    nn = dr.cross(e1, e2)
    aire2 = dr.maximum(dr.norm(nn), 1e-12)
    nn = nn / aire2
    ns = Nn[0] * w[0] + Nn[1] * w[1] + Nn[2] * w[2]
    ns = dr.select(dr.squared_norm(ns) > 1e-12, dr.normalize(ns), nn)
    dos = dr.dot(nn, V) < 0
    q.Ng, q.Ns = dr.select(dos, -nn, nn), dr.select(dos, -ns, ns)
    k = [[dr.gather(V4, sc["coins"], 4 * (3 * prim + c) + j, actif) for j in range(4)] for c in range(3)]
    A = [k[0][j] * w[0] + k[1][j] * w[1] + k[2][j] * w[2] for j in range(4)]
    m = dr.gather(U, sc["e"], prim, actif) * N_MAT
    par = lambda nom: dr.gather(F, sc["table"], m + SUR[nom], actif)
    rho, f0, r1, r2, masque = C3(A[0].x, A[0].y, A[0].z), C3(A[1].x, A[1].y, A[1].z), A[0].w, A[1].w, A[2].z
    # Tuiles : pentes, rugosité, F0, couleur
    s = [F(0)] * 8
    for couche in "ABC":  # C : un imprimé, que de la couleur
        n = par("n" + couche)
        ici = actif & (n > 0.5)
        x = lire_tuile(sc, U(par("t" + couche)), dr.maximum(n, 1), A[2].x * par("c" + couche), A[2].y * par("c" + couche), ici)
        poids = dr.select(ici, F(1) if couche != "B" else masque, 0)
        if couche == "A" and "rebond" in sc:
            amp = par("ampA")
            x[0], x[1] = x[0] * amp, x[1] * amp
        s = [a + poids * c for a, c in zip(s, x)]
    du = [k[c][2].x - k[0][2].x for c in (1, 2)]
    dv = [k[c][2].y - k[0][2].y for c in (1, 2)]
    c1, c2 = dr.cross(e2, nn) / aire2, dr.cross(nn, e1) / aire2
    pente = s[0] * (du[0] * c1 + du[1] * c2) + s[1] * (dv[0] * c1 + dv[1] * c2)
    q.Nd = dr.normalize(q.Ns - pente)
    q.Nb, q.pente, q.efface = V3(q.Ns), V3(pente), C3(1)
    f_r = dr.exp(s[2])
    limiter = lambda r: dr.clip(r * f_r, 0.03, 1)
    f0 = f0 * dr.exp(s[3])
    rho = rho * C3(dr.exp(s[4]), dr.exp(s[5]), dr.exp(s[6]))
    if "varie" in sc:
        ph, lum_, tei = par("phase"), F(0), F(0)
        for j, (K_, a_, m_) in enumerate(ONDES):
            f_, g_ = F(0), F(0)
            for k_, p_, z_ in zip(K_, a_, m_):
                x_ = q.P.x * float(k_[0]) + q.P.y * float(k_[1]) + q.P.z * float(k_[2]) + ph * float(z_)
                f_ += dr.cos(x_ + float(p_[0]))
                g_ += dr.cos(1.13 * x_ + float(p_[1]))
            lum_ += 0.5 * f_ * par(f"cl{j}")  # huit ondes : écart-type 2, ramené à 1
            tei += 0.5 * g_ * par(f"te{j}")
        varie = dr.exp(lum_ + tei * C3(par("ter"), -par("ter") - par("teb"), par("teb")))
        rho = rho * varie
    if releve is not None:  # E258 : la couleur, la normale et la force du reflet de ce pixel, lues sur une vraie photo
        place, ici = releve[0], actif & releve[1]
        n_ = dr.gather(V3, sc["rel_n"], place, ici)
        lue = ici & (dr.squared_norm(n_) > 0.25)
        q.Nd = dr.select(lue, dr.normalize(n_), q.Nd)
        q.Nb, q.pente = dr.select(lue, q.Nd, q.Nb), dr.select(lue, V3(0), q.pente)  # un relief lu sur une photo est déjà effacé
        motif = C3(dr.exp(s[4]), dr.exp(s[5]), dr.exp(s[6])) if "rel_motif" in sc else C3(1)
        motif = motif * varie if "varie" in sc and "rel_motif" in sc else motif  # une matière d'usine garde le motif de sa tuile
        rho = dr.select(ici, dr.gather(C3, sc["rel_rho"], place, ici) * motif, rho)
        f0 = f0 * dr.select(ici, dr.exp(dr.gather(F, sc["rel_f0"], place, ici)), 1)
    q.N = valide(q.Ng, V, q.Nd)
    # Filtre des reflets indirects de Cycles
    p = min_pdf / sc["flou_brillant"]
    flou = dr.select(p < 1, 0.5 * dr.safe_sqrt(1 - p), 0)
    a1, a2 = limiter(r1) ** 2, limiter(r2) ** 2
    q.a1, q.a2 = dr.maximum(a1, flou), dr.maximum(a2, flou)
    q.rho, q.f0, q.metal = dr.clip(rho, 0, 1), dr.clip(f0, 0, 1), par("metal") > 0.5
    q.efface = 1 - par("rebond") * q.rho  # E260 : plus la couleur est claire, plus la lumière renvoyée d'un flanc à l'autre efface l'ombrage du relief
    w2, k = par("w2"), dr.exp(dr.clip(s[7] + A[2].w, -4, 4))
    q.w2 = w2 * k / (1 - w2 + w2 * k)  # le halo prend au coeur ce qu'il gagne : l'énergie ne change pas
    hn = par("halo_n")
    q.w2c = dr.clip(q.w2 * C3(*(dr.power(F(LONGUEURS[1] / l), hn) for l in LONGUEURS)), 0, 1)
    q.sigma, q.fond, q.aniso, q.sss = par("sigma"), par("fond"), par("aniso"), par("sss")
    q.sheen, q.sheen_r, q.vernis, q.vernis_r = par("sheen"), par("sheen_r"), par("vernis"), par("vernis_r")
    q.ac = dr.maximum(q.vernis_r**2, flou)
    q.lambert, q.verre = par("lambert") > 0.5, par("verre")
    T = V3(A[3].x, A[3].y, A[3].z)
    Y = dr.cross(q.N, T)
    q.T = dr.cross(dr.select(dr.squared_norm(Y) > 1e-12, dr.normalize(Y), mi.coordinate_system(q.N)[0]), q.N)
    # Poids des couches (tables d'albédo)
    q.nv = dr.dot(q.N, V)
    nv = dr.clip(q.nv, 0, 1)
    q.Nc = valide(q.Ng, V, q.Ns)  # le vernis est lisse : il ne suit pas le relief qu'il couvre
    q.nvc = dr.dot(q.Nc, V)
    nvc = dr.clip(q.nvc, 0, 1)
    nvd = dr.clip(dr.dot(q.Nd, V), 0, 1)
    R = dr.select(q.sheen > 0, table2(tab["sheen"], nvd, q.sheen_r, 32, 2048), 0)
    q.asheen = q.sheen * R
    W = dr.clip(1 - q.asheen, 0, 1)
    q.wsheen = q.sheen
    # Vernis d'indice 1,5
    E = dr.maximum(table2(tab["E"], q.vernis_r, nvc, 32), 1e-3)
    moy = table1(tab["Eavg"], q.vernis_r, 32)
    fss = 0.5 / (4.08567 + 1.00071 * 1.5)
    fms = fss * moy / (1 - fss * (1 - moy))
    sombre = E + fms * (1 - E)
    Ac = dr.lerp(0.04, 1, table3(tab["schlick"], q.vernis_r, nvc, F(math.sqrt(0.2))))
    q.acoat = q.vernis * sombre * Ac * W
    q.wcoat, q.ecoat = q.vernis * sombre * W, 1 / E
    W = W * dr.clip(1 - q.vernis * sombre * Ac, 0, 1)
    q.ws = W
    F0 = q.f0.x
    z = dr.sqrt(dr.safe_sqrt(F0))  # sqrt(|(eta-1)/(eta+1)|), avec F0 = ((eta-1)/(eta+1))^2
    s1, s2 = (dr.lerp(F0, 1, table3(tab["schlick"], dr.sqrt(a), nv, z)) for a in (a1, a2))
    m0 = moyenne(q.f0)
    q.ab1, q.ab2 = dr.select(q.metal, m0, s1) * W, dr.select(q.metal, m0, s2) * W
    q.wd1, q.wd2 = dr.select(q.metal, 0, W * dr.clip(1 - s1, 0, 1)), dr.select(q.metal, 0, W * dr.clip(1 - s2, 0, 1))
    return q


def _eon(nl, nv, lv, sigma, rho):
    """Diffus de Cycles 5 : Oren-Nayar de Fujii avec multi-diffusion. Sans la couleur, facteur du cosinus compris."""
    k = PI / 2 - 2 / 3
    a = 1 / (PI + sigma * k)
    b = sigma * a

    def G(c):
        s = dr.safe_sqrt(1 - c * c)
        return dr.select(c < 1e-6, k - c, s * (dr.safe_acos(c) - 2 / 3 - s * c) + (2 / 3) * (s / dr.maximum(c, 1e-6)) * (1 - s * s * s))

    eavg = a * PI + (2 * PI - 5.6) / 3 * b
    ems = (1 / PI) * rho * rho * (eavg / dr.maximum(1 - eavg, 1e-6)) / (1 - rho * (1 - eavg))
    t = lv - nl * nv
    t = dr.select(t > 0, t / dr.maximum(dr.maximum(nl, nv), 1e-6), t)
    multi = (1 - (a * PI + b * G(nv))) * (1 - (a * PI + b * G(nl)))
    return dr.select(sigma < 1e-5, C3(nl / PI), nl * (a + b * t + ems * multi))


def _ggx(q, a, L, H, nl, nh, aniso):
    """D et G du lobe. Rend (D / (4 nv (1 + Lv + Ll)), pdf de L par tirage des normales visibles)."""
    asp = dr.sqrt(1 - 0.9 * aniso)
    ax, ay = dr.clip(a / asp, 1e-4, 1), dr.clip(a * asp, 1e-4, 1)
    B = dr.cross(q.N, q.T)
    hx, hy = dr.dot(H, q.T) / ax, dr.dot(H, B) / ay
    D = 1 / (PI * ax * ay * dr.maximum((hx * hx + hy * hy + nh * nh) ** 2, 1e-20))
    lam = lambda w, c: 0.5 * (dr.sqrt(1 + ((ax * dr.dot(w, q.T)) ** 2 + (ay * dr.dot(w, B)) ** 2) / dr.maximum(c * c, 1e-12)) - 1)
    lv, ll = lam(q.V, q.nv), lam(L, nl)
    base = D / dr.maximum(4 * q.nv, 1e-6)
    return base / (1 + lv + ll), base / (1 + lv)


def _ggx_rond(N, V, nv, a, L, H):
    # Le même lobe, sans direction privilégiée, autour d'une autre normale
    nl, nh = dr.dot(N, L), dr.clip(dr.dot(N, H), 0, 1)
    D = a * a / (PI * dr.maximum((nh * nh * (a * a - 1) + 1) ** 2, 1e-20))
    lam = lambda c: 0.5 * (dr.sqrt(1 + a * a * (1 / dr.maximum(c * c, 1e-12) - 1)) - 1)
    base = D / dr.maximum(4 * nv, 1e-6)
    ok = (nl > 0) & (nv > 0)
    return dr.select(ok, base / (1 + lam(nv) + lam(nl)), 0), dr.select(ok, base / (1 + lam(nv)), 0)


def eclairer(sc, tab, q, L, pdfs=None):
    """Réflectance fois cosinus vers `L`. `pdfs` : probabilités des lobes (diffus, brillant 1, brillant 2, vernis), pour rendre aussi la densité du tirage."""
    H = dr.normalize(q.V + L)
    nl, nh, vh = dr.dot(q.N, L), dr.clip(dr.dot(q.N, H), 0, 1), dr.clip(dr.dot(q.V, H), 0, 1)
    nld, nvd = dr.maximum(dr.dot(q.Nd, L), 0), dr.maximum(dr.dot(q.Nd, q.V), 0)
    devant = (nl > 0) & (q.nv > 0) & ~q.lambert
    # Ombrage des normales de relief (Cycles, `bump_shadowing_term`)
    nsl = dr.dot(q.Ns, L)
    signe = nsl * dr.dot(q.Ns, q.N) * nl
    cd, ci = dr.abs(dr.dot(q.Ns, q.Nd)), dr.abs(nsl)
    t2 = dr.clip(0.125 * (1 / dr.maximum(cd * cd, 1e-9) - 1), 0, 1)
    ombre = 2 / (1 + dr.sqrt(1 + t2 * (1 / dr.maximum(ci * ci, 1e-9) - 1)))
    ombre = dr.select((cd >= 0.99999) | (ci >= 1), 1, dr.select(ci < 1e-6, 0, ombre))
    ombre = dr.select(nsl * dr.dot(q.Ns, q.Nd) * nld < 0, 0, ombre)  # avant que `nld` ne devienne une couleur
    lambert = dr.maximum(dr.dot(q.Nd, L), 0) / PI
    # Diffus
    if "rebond" in sc:
        nld = C3(*(dr.maximum(dr.dot(dr.normalize(q.Nb - q.efface[i] * q.pente), L), 0) for i in range(3)))
    diffus = q.rho * _eon(nld, nvd, dr.dot(L, q.V), q.sigma, q.rho) * dr.lerp(q.wd1, q.wd2, q.w2) * dr.select(q.sss > 0, 0, 1)
    diffus += dr.select(q.fond > 0, q.rho * lambert, 0)
    s = diffus * ombre
    # Reflets
    c5 = (1 - vh) ** 5
    F0 = q.f0.x
    r0 = dr.sqrt(dr.clip(F0, 0, 0.99))
    eta = (1 + r0) / (1 - r0)
    reel = dr.clip((fresnel(vh, eta) - F0) / dr.maximum(1 - F0, 1e-6), 0, 1)
    Fr = dr.select(q.metal, q.f0 + (1 - q.f0) * c5, C3(dr.lerp(F0, 1, reel)))
    f1, p1 = _ggx(q, q.a1, L, H, nl, nh, q.aniso)
    f2, p2 = _ggx(q, q.a2, L, H, nl, nh, q.aniso)
    fc, pc = _ggx_rond(q.Nc, q.V, q.nvc, q.ac, L, H)
    s += dr.select(devant & (signe >= 0), Fr * q.ws * (f1 * (1 - q.w2c) + f2 * q.w2c), 0) + dr.select(q.lambert, 0, q.wcoat * q.ecoat * fresnel(vh, F(1.5)) * fc)
    # Sheen
    B = dr.cross(q.Nd, q.V)
    B = dr.select(dr.squared_norm(B) > 1e-10, dr.normalize(B), mi.coordinate_system(q.Nd)[0])
    T = dr.cross(B, q.Nd)
    A_, Bl = table2(tab["sheen"], nvd, q.sheen_r, 32, 0), table2(tab["sheen"], nvd, q.sheen_r, 32, 1024)
    wx, wy, wz = dr.dot(L, T), dr.dot(L, B), dr.dot(L, q.Nd)
    l2 = (A_ * wx + Bl * wz) ** 2 + (A_ * wy) ** 2 + wz * wz
    s += dr.select((q.sheen > 0) & (wz > 0), q.asheen * wz / PI * (A_ / dr.maximum(l2, 1e-9)) ** 2, 0) * ombre
    s = dr.select(q.lambert, q.rho * lambert, s)
    if pdfs is None:
        return s
    p = pdfs[0] * lambert + dr.select(devant, pdfs[1] * p1 + pdfs[2] * p2, 0) + pdfs[3] * pc
    return s, p


def decalage_ombre(sc, q, actif):
    """Petit décalage du départ des rayons d'ombre sur les facettes vues de biais (`shadow_ray_smooth_surface_offset`, réglage 0,1 de Blender)."""
    i = [dr.gather(U, sc["f"], 3 * q.prim + k, actif) for k in range(3)]
    P = [dr.gather(V3, sc["V"], x, actif) for x in i]
    N = [dr.gather(V3, sc["N"], x, actif) for x in i]
    u, v, w = 1 - q.b.x - q.b.y, q.b.x, q.b.y
    n = N[0] * u + N[1] * v + N[2] * w
    a, b, c = dr.dot(N[2] - N[0], P[0] - P[2]), dr.dot(N[2] - N[1], P[1] - P[2]), dr.dot(N[1] - N[0], P[1] - P[0])
    h = a * u * (u - 1) + (a + b + c) * u * v + b * v * (v - 1)
    s = dr.select(dr.dot(n, q.Ng) > 0, F(1), F(-1))
    m = lambda x, y: dr.maximum(dr.maximum(x, y), 0)
    h0 = m(s * dr.dot(P[1] - P[0], N[0]), s * dr.dot(P[2] - P[0], N[0]))
    h1 = m(s * dr.dot(P[0] - P[1], N[1]), s * dr.dot(P[2] - P[1], N[1]))
    h2 = m(s * dr.dot(P[0] - P[2], N[2]), s * dr.dot(P[1] - P[2], N[2]))
    h0, h1, h2 = (dr.maximum(s * dr.dot(p - q.P, k) + x, 0) for p, k, x in zip(P, N, (h0, h1, h2)))
    return s * n * dr.maximum(dr.minimum(dr.minimum(h0, h1), h2), 0.5 * s * h)


def normale_visible(q, a, aniso, u, vern):
    # Normale de microfacette visible depuis `q.V`, par la calotte de Dupuy et Benyoub (2023). `vern` : autour de la normale lisse du vernis
    asp = dr.sqrt(1 - 0.9 * aniso)
    ax, ay = dr.clip(a / asp, 1e-4, 1), dr.clip(a * asp, 1e-4, 1)
    N = dr.select(vern, q.Nc, q.N)
    T = dr.select(vern, mi.coordinate_system(q.Nc)[0], q.T)
    B = dr.cross(N, T)
    v = dr.normalize(V3(ax * dr.dot(q.V, T), ay * dr.dot(q.V, B), dr.maximum(dr.dot(N, q.V), 1e-4)))
    phi = 2 * PI * u.x
    z = dr.fma(1 - u.y, 1 + v.z, -v.z)
    st = dr.safe_sqrt(1 - z * z)
    h = V3(st * dr.cos(phi), st * dr.sin(phi), z) + v
    h = dr.normalize(V3(ax * h.x, ay * h.y, dr.maximum(h.z, 1e-6)))
    return h.x * T + h.y * B + h.z * N


def rebondir(q, u0, u):
    """Tire une direction. Rend (L, probabilités des lobes, vrai si diffus, vrai si la lumière entre sous la surface, sa probabilité)."""
    wd = dr.lerp(q.wd1, q.wd2, q.w2)
    dessous = dr.select(q.sss > 0, dr.maximum(moyenne(q.rho), ENTREE) * wd, 0)  # une matière sombre renvoie peu, mais c'est ce peu qui se voit : entrer au moins aussi souvent que dans une claire (E259)
    pd = moyenne(q.rho) * wd * dr.select(q.sss > 0, 0, 1) + dr.select(q.fond > 0, moyenne(q.rho), 0) + q.asheen + 1e-4
    p1, p2, pc = (1 - q.w2) * q.ab1, q.w2 * q.ab2, q.acoat
    total = pd + p1 + p2 + pc + dessous
    p = [dr.select(q.lambert, F(1 if k == 0 else 0), x / total) for k, x in enumerate((pd, p1, p2, pc, dessous))]
    c = [p[0], p[0] + p[1], p[0] + p[1] + p[2], p[0] + p[1] + p[2] + p[3]]
    diffus, vern, entre = u0 < c[0], (u0 >= c[2]) & (u0 < c[3]), ~q.lambert & (u0 >= c[3]) & (p[4] > 0)
    a = dr.select(u0 < c[1], q.a1, dr.select(u0 < c[2], q.a2, q.ac))
    H = normale_visible(q, dr.select(entre, q.a1, a), dr.select(vern, 0, q.aniso), u, vern)
    Lb = 2 * dr.dot(q.V, H) * H - q.V
    # Réfraction, pour la lumière qui entre
    r0 = dr.sqrt(dr.clip(q.f0.x, 0, 0.99))
    ieta = (1 - r0) / (1 + r0)
    cv = dr.dot(q.V, H)
    Le = (ieta * cv - dr.safe_sqrt(1 - ieta * ieta * (1 - cv * cv))) * H - ieta * q.V
    Ld = mi.Frame3f(q.Nd).to_world(mi.warp.square_to_cosine_hemisphere(mi.Point2f(u)))
    return dr.normalize(dr.select(entre, Le, dr.select(diffus, Ld, Lb))), p, diffus, entre, p[4]


@dr.syntax
def marcher(scene, P, D, rho, libre, rng, actif, pas_max=256):
    """Marche aléatoire sous la surface, sans direction privilégiée (`subsurface_random_walk.h`, conversion de van de Hulst). `libre` : libre parcours moyen en mm."""
    rho = dr.clip(rho, 1e-3, 1)
    s2 = (4.20863 * rho - dr.sqrt(9.59217 + 41.6808 * rho + 17.7126 * rho * rho) + 4.09712) ** 2
    alpha = dr.clip(1 - s2, 0, 0.999999)
    poids = dr.select(alpha < 0.2, alpha / 0.2, C3(1))
    alpha = dr.maximum(alpha, 0.2)
    sig = 1 / (C3(1.0, 0.7, 0.5) * dr.maximum(libre, 1e-3))
    sorti, prim, b, k, vif = M(False), U(0), V2(0), U(0), M(actif)
    while dr.hint(vif, label="marche"):
        w = poids * alpha
        somme = dr.maximum(w.x + w.y + w.z, 1e-12)
        w = w / somme
        u = rng.next_float32()
        st = dr.select(u < w.x, sig.x, dr.select(u < w.x + w.y, sig.y, sig.z))
        t = -dr.log(dr.maximum(1 - rng.next_float32(), 1e-9)) / st
        r = mi.Ray3f(mi.Point3f(P), D)
        r.maxt = t
        pi = scene.ray_intersect_preliminary(r, coherent=False, active=vif)
        touche = pi.is_valid()
        tt = dr.select(touche, pi.t, t)
        T = dr.exp(-sig * tt)
        pdf = dr.select(touche, dr.dot(w, T), dr.dot(w, sig * T))
        poids = dr.select(vif, poids * dr.select(touche, T, sig * alpha * T) / dr.maximum(pdf, 1e-20), poids)
        sorti |= vif & touche
        prim, b = dr.select(vif & touche, pi.prim_index, prim), dr.select(vif & touche, V2(pi.prim_uv), b)
        k += 1
        vif &= ~touche & (k < pas_max) & (dr.max(poids) > 1e-3)
        P = dr.select(vif, P + D * tt, P)
        D = dr.select(vif, mi.warp.square_to_uniform_sphere(mi.Point2f(rng.next_float32(), rng.next_float32())), D)
    return sorti, prim, b, D, poids


@dr.syntax
def passer(scene, sc, r, actif, parois=8):
    """Vrai si une surface opaque coupe le rayon : la lumière d'une LED traverse les parois de verre, sans déviation."""
    cache, vif, k, o, reste = M(False), M(actif), U(0), mi.Point3f(r.o), F(r.maxt)
    while dr.hint(vif, label="verre"):
        s = mi.Ray3f(o, r.d)
        s.maxt = reste
        pi = scene.ray_intersect_preliminary(s, coherent=False, active=vif)
        touche = vif & pi.is_valid()
        clair = dr.gather(F, sc["table"], dr.gather(U, sc["e"], pi.prim_index, touche) * N_MAT + SUR["verre"], touche) > 0
        cache |= touche & (~clair | (k >= parois))
        t = pi.t + 10 * ECART
        o, reste = dr.select(touche, o + r.d * t, o), dr.select(touche, reste - t, reste)
        k += 1
        vif &= touche & clair & ~cache & (reste > 0)
    return cache


@dr.syntax
def suivre(scene, sc, tab, ray, slot, base_led, rng, acc, touche_objet, n_objet, n_led, prof, avec_sss, avec_verre, separe, decal_ind, moitie, alb, strate, tirs, releve=False):
    """Suit un lot de chemins partis des caméras et ajoute dans `acc` [slot, LED, 3] ce que chaque LED y envoie. `touche_objet` compte les échantillons qui voient l'objet.

    `separe` : le premier point touché (lumière directe) va au début de `acc`, le reste aux places `decal_ind` et `2 decal_ind`, selon la `moitie` de l'échantillon, et `alb` reçoit
    l'albédo du premier point. `strate` : au premier point, le lobe et la direction viennent des `tirs`, bien répartis d'un échantillon à l'autre, au lieu du hasard."""
    beta, actif, k_rebond, premier = C3(1), M(True), U(0), M(True)
    min_pdf, n_diff, n_bril = F(dr.inf), U(0), U(0)
    dehors, prim_s, b_s = M(False), U(0), V2(0)   # sortie d'une marche sous la surface : le point est déjà connu
    etapes = U(0)
    while dr.hint(actif, label="chemin"):
        pi = scene.ray_intersect_preliminary(ray, coherent=False, active=actif & ~dehors)
        actif_avant = M(actif)
        actif &= (dehors | pi.is_valid()) & (etapes < 40)  # borne sûre : ni le verre ni la marche sous la surface ne comptent comme rebonds
        libre, beta_libre = actif_avant & ~actif & ~premier, C3(beta)
        etapes += 1
        prim, b = dr.select(dehors, prim_s, pi.prim_index), dr.select(dehors, b_s, V2(pi.prim_uv))
        dr.scatter_add(touche_objet, F(1), slot, actif & premier & (prim < n_objet))
        premier = M(False)
        q = surface(sc, tab, prim, b, dr.select(dehors, ray.d, -ray.d), actif, min_pdf, (slot, (etapes == 1) & (prim < n_objet)) if releve else None)
        q.lambert |= dehors
        q.rho = dr.select(dehors, 1, q.rho)
        dec = decalage_ombre(sc, q, actif)
        base_acc = slot * n_led
        if separe:
            base_acc = base_acc + dr.select(etapes == 1, U(0), decal_ind * (1 + moitie))
            dr.scatter_add(alb, dr.select(q.metal, q.f0, q.rho), slot, actif & (etapes == 1) & (prim < n_objet))
        j = U(0)
        while dr.hint(actif & (j < n_led), label="led"):
            p = dr.gather(V3, sc["led_p"], base_led + j)
            axe = dr.gather(V3, sc["led_a"], base_led + j)
            mu_i = dr.gather(V2, sc["led_i"], base_led + j)
            d = p - q.P
            r2 = dr.squared_norm(d)
            L = d * dr.rsqrt(r2)
            e = mu_i.y * dr.power(dr.maximum(-dr.dot(L, axe), 1e-9), mu_i.x) / r2
            c = beta * eclairer(sc, tab, q, L) * e
            somme = c.x + c.y + c.z
            limite = sc["ecretage"] / F(n_led)
            c = dr.select((k_rebond > 0) & (somme > limite), c * limite / dr.maximum(somme, 1e-9), c)
            ngl, nsl = dr.dot(q.Ng, L), dr.dot(q.Ns, L)
            part = dr.select(nsl < 0.1, dr.clip(2 - (ngl + nsl) / 0.1, 0, 1), dr.clip(1 - ngl / 0.1, 0, 1))
            o = q.P + dec * part + q.Ng * dr.select(ngl > 0, F(ECART), F(-ECART))
            d = p - o
            r = dr.norm(d)
            ro = mi.Ray3f(mi.Point3f(o), d / r)
            ro.maxt = r * 0.9999
            utile = somme > 0
            if avec_verre:
                cache = passer(scene, sc, ro, utile)
            else:
                cache = scene.ray_test(ro, coherent=False, active=utile)
            dr.scatter_add(acc, dr.select(cache, 0, c), base_acc + j, utile)
            j += 1
        # Rebond
        u0, u = rng.next_float32(), V2(rng.next_float32(), rng.next_float32())
        if strate:
            u0, u = dr.select(etapes == 1, tirs[0], u0), dr.select(etapes == 1, V2(tirs[1], tirs[2]), u)
        L, pl, diffus, entre, p_entre = rebondir(q, u0, u)
        f, pdf = eclairer(sc, tab, q, L, pl)
        dehors = M(False)
        o = q.P + q.Ng * ECART
        if avec_sss:
            sorti, prim_n, b_n, D, w = marcher(scene, q.P - q.Ng * ECART, L, q.rho, q.sss, rng, actif & entre)
            f = dr.select(entre, w * dr.lerp(q.wd1, q.wd2, q.w2) / dr.maximum(p_entre, 1e-6), f)
            pdf = dr.select(entre, 1, pdf)
            actif &= ~entre | sorti
            dehors = entre & sorti
            prim_s, b_s, L = dr.select(dehors, prim_n, prim_s), dr.select(dehors, b_n, b_s), dr.select(dehors, D, L)
        traverse = M(False)
        if avec_verre:  # paroi transparente : tout droit, neuf fois sur dix. Le reflet garde le reste
            traverse = actif & (q.verre > 0) & (rng.next_float32() < 0.9)
            c = dr.clip(dr.abs(q.nv), 0, 1)
            f = dr.select(traverse, C3(q.verre * (1 - fresnel(c, F(1.5))) / 0.9), dr.select(q.verre > 0, f * 10, f))
            pdf, L, o = dr.select(traverse, 1, pdf), dr.select(traverse, -q.V, L), dr.select(traverse, q.P - q.V * 10 * ECART, o)  # avance le long du rayon : de biais, un pas selon la normale retrouverait la même paroi
        brillant = ~(diffus | entre | traverse)
        diffus &= ~traverse
        n_diff, n_bril = n_diff + dr.select(diffus, U(1), U(0)), n_bril + dr.select(brillant, U(1), U(0))
        actif &= (pdf > 1e-9) & (n_diff <= 3) & (n_bril <= 4) & (dehors | traverse | (dr.dot(q.Ng, L) > 0))
        beta = beta * f / dr.maximum(pdf, 1e-9)
        min_pdf = dr.select(dehors, 0.3, dr.select(traverse, min_pdf, dr.minimum(min_pdf, pdf)))
        k_rebond += dr.select(entre | traverse, U(0), U(1))  # comme Cycles, un passage sous la surface ne compte pas comme un rebond
        # Roulette russe : l'objet est isolé, la plupart des chemins ne rapportent plus rien
        garde = dr.clip(dr.max(beta) * sc["roulette"], 0.05, 1)
        actif &= (rng.next_float32() < garde) & (k_rebond < prof)
        beta = beta / garde
        ray = mi.Ray3f(mi.Point3f(o), L)
        dr.scatter_add(sc["fuite"], beta_libre, slot, libre)  # après la boucle des LED, qui lit `sc`


def r2(k):
    """Suite R2 : des positions bien réparties dans le pixel."""
    k = np.arange(k) + 1
    return np.stack([(0.5 + k * 0.7548776662466927) % 1, (0.5 + k * 0.5698402909980532) % 1], 1).astype(np.float32)


PAS_SUITE = tuple(int((p**0.5 % 1) * 2**32) | 1 for p in (2, 3, 5, 7, 11, 13, 17, 19, 23))


def tracer(sc, R, C, focale, centre, led_p, led_a, mu, I0, pixels, vue, spp=32, prof=7, graine=0, flou=0.0, voies=24_000_000, bilineaire=False, bloc=1, ecretage=None, separer=False, strate=False, releve=None):
    """Radiance [N, L, 3] de pixels sous chaque LED, et part des échantillons qui voient l'objet [N].

    `R`, `C` : caméras [V, 3, 3], [V, 3]. `led_p`, `led_a` : LED dans le repère du monde [V, L, 3]. `pixels` : [N, 2] colonne et ligne (centre du premier pixel en 0), `vue` : [N].
    `bilineaire` : position quelconque, lue comme une interpolation entre quatre pixels, moyennés d'abord par blocs de `bloc` pixels. C'est la lecture des autres vues.
    `flou` : écart-type en pixels du flou de l'image.
    `releve` : dict de `rho` [N, 3], `n` [N, 3] (repère du monde, nulle : celle du maillage) et `f0` [N] (logarithme d'un facteur), qui remplacent la matière au premier point touché de chaque pixel.
    `strate` : flou de l'image, lobe, direction du premier rebond et place lue dans le bloc suivent une suite bien répartie, décalée au hasard pour chaque pixel.
    `separer` : rend (direct, indirect A, indirect B, albédo du premier point [N, 3], vus), les deux indirects venant d'une moitié des échantillons chacun."""
    N, L, dev = len(pixels), led_p.shape[1], "cuda"
    fx, fy = focale if isinstance(focale, (tuple, list)) else (focale, focale)
    t = lambda x: torch.as_tensor(x, dtype=torch.float32, device=dev)
    buf = {"V": sc.V, "N": sc.N, "f": sc.f, "coins": sc.coins, "e": sc.e, "table": sc.table, "tuiles": sc.tuiles, "led_p": tampon(t(led_p)), "led_a": tampon(t(led_a)),
           "led_i": tampon(torch.stack([t(mu), t(I0)], 1).repeat(led_p.shape[0], 1))}
    if releve is not None:
        buf["rel_rho"], buf["rel_n"], buf["rel_f0"] = (tampon(t(releve[k])) for k in ("rho", "n", "f0"))
        if releve.get("motif"):
            buf["rel_motif"] = dr.opaque(F, 1.0)
    buf["ecretage"], buf["flou_brillant"] = dr.opaque(F, ecretage or ECRETAGE), dr.opaque(F, FLOU_BRILLANT)
    buf["roulette"] = dr.opaque(F, ROULETTE)
    if sc.rebond:
        buf["rebond"] = dr.opaque(F, 1.0)
    if sc.varie:
        buf["varie"] = dr.opaque(F, 1.0)
    buf["fuite"] = dr.zeros(F, N * 3)
    dr.make_opaque(buf["fuite"])
    cam, cen, pix, vu = tampon(t(R)), tampon(t(C)), tampon(t(pixels)), tampon(vue, U)
    acc, vus = dr.zeros(F, N * L * 3 * (3 if separer else 1)), dr.zeros(F, N)
    alb = dr.zeros(F, N * 3 if separer else 3)
    par_lot = max(1, min(spp, voies // max(N, 1)))
    decal = tampon(r2(spp))
    fixe = mi.PCG32(size=N, initstate=dr.opaque(mi.UInt64, graine + 1))  # un décalage par pixel, commun à tous ses échantillons
    g0, g1 = fixe.next_float32(), fixe.next_float32()
    dr.eval(g0, g1)
    if strate:
        rot = [fixe.next_uint32() for _ in PAS_SUITE]
        dr.eval(rot)
    dr.make_opaque(acc, vus, alb)
    fait = 0
    while fait < spp:
        k = min(par_lot, spp - fait)
        i = dr.arange(U, N * k)
        slot, ech = i % dr.opaque(U, N), i // dr.opaque(U, N) + dr.opaque(U, fait)
        rng = mi.PCG32(size=N * k, initstate=dr.opaque(mi.UInt64, graine * 1009 + fait))
        j = dr.gather(V2, decal, ech) + V2(dr.gather(F, g0, slot), dr.gather(F, g1, slot))
        j = j - dr.floor(j)
        p = dr.gather(V2, pix, slot)
        tirs = [F(0)] * len(PAS_SUITE)
        if strate:
            tirs = [dr.minimum(F(dr.gather(U, r, slot) + ech * dr.opaque(U, pas)) * 2**-32, 0.99999994) for r, pas in zip(rot, PAS_SUITE)]
        if bilineaire:  # un des quatre pixels, avec la probabilité de son poids, puis un pixel du bloc moyenné
            b = dr.floor(p)
            a = p - b
            h = V2(rng.next_float32(), rng.next_float32())
            if strate:
                h = V2(tirs[3], tirs[4])
            p = b + dr.select(h < a, V2(1), V2(0))
            if bloc > 1:
                o = V2(rng.next_float32(), rng.next_float32())
                if strate:
                    o = V2(tirs[5], tirs[6])
                p = p + dr.floor(o * bloc) - bloc // 2
        p = p + j - 0.5
        if flou:
            z = mi.Point2f(rng.next_float32(), rng.next_float32())
            if strate:
                z = mi.Point2f(tirs[7], tirs[8])
            p = p + dr.opaque(F, flou) * V2(mi.warp.square_to_std_normal(z))
        v = dr.gather(U, vu, slot)
        d = V3((p.x - dr.opaque(F, centre[0])) / dr.opaque(F, fx), (p.y - dr.opaque(F, centre[1])) / dr.opaque(F, fy), 1)
        m = [dr.gather(V3, cam, 3 * v + r) for r in range(3)]
        d = dr.normalize(V3(dr.dot(m[0], d), dr.dot(m[1], d), dr.dot(m[2], d)))
        ray = mi.Ray3f(mi.Point3f(dr.gather(V3, cen, v)), d)
        suivre(sc.maillage.scene, buf, Scene.tables, ray, slot, v * dr.opaque(U, L), rng, acc, vus, dr.opaque(U, sc.n_objet), dr.opaque(U, L), dr.opaque(U, prof), sc.sss, sc.verre,
               separer, dr.opaque(U, N * L), ech & 1, alb, strate, tirs[:3], releve is not None)
        dr.eval(acc, vus, alb, buf["fuite"])
        fait += k
    dr.sync_thread()
    lueur = 0.0
    if sc.lueur:  # la même pour toutes les directions, à l'échelle de chaque LED
        e = t(I0)[None] / ((t(led_p) - t(sc.desc["cible"])) ** 2).sum(-1)
        lueur = sc.lueur * buf["fuite"].torch().view(N, 1, 3) / spp * e[torch.as_tensor(vue, device=dev).long()][..., None]
    if not separer:
        return acc.torch().view(N, L, 3) / spp + lueur, vus.torch() / spp
    x, vu = acc.torch().view(3, N, L, 3), vus.torch()
    return x[0] / spp, x[1] / ((spp + 1) // 2) + lueur, x[2] / max(1, spp // 2) + lueur, alb.torch().view(N, 3) / vu.clamp_min(1)[:, None], vu / spp


def tracer_net(sc, spp=32, graine=0, fois=3, adapte=0.0, **k):
    """`tracer`, avec `fois` fois plus d'échantillons là où la surface est du métal ou laisse entrer la lumière : leur grain dépasserait celui d'un vrai capteur et trahirait la matière.

    `adapte` : à la place de cette règle, la part des points dont les deux moitiés d'échantillons s'accordent le moins reçoit les rayons en plus."""
    separer = k.get("separer", False)
    if adapte:
        D, A, B, alb, vu = tracer(sc, spp=spp, graine=graine, **{**k, "separer": True})
        note = ((A - B).mean(-1) ** 2).mean(-1).sqrt() / ((D + (A + B) / 2).mean((-1, -2)) + 0.002)
        i = torch.topk(note * (vu > 0), max(1, int(adapte * len(vu)))).indices
        z = tracer(sc, spp=(fois - 1) * spp, graine=graine + 7919, **{**k, "separer": True, "pixels": torch.as_tensor(k["pixels"], device="cuda")[i], "vue": torch.as_tensor(k["vue"], device="cuda")[i]})
        for x, y in zip((D, A, B), z):
            x[i] = (x[i] + (fois - 1) * y) / fois
        return (D, A, B, alb, vu) if separer else (D + (A + B) / 2, vu)
    r = tracer(sc, spp=spp, graine=graine, **k)
    y, vu = r[0], r[-1]
    if fois <= 1 or not (sc.sss or sc.metal or sc.verre):
        return r
    R, C, (cx, cy) = k["R"], k["C"], k["centre"]
    p, v = k["pixels"], torch.as_tensor(k["vue"], device="cuda")
    d = torch.einsum("nij,nj->ni", R[v], torch.stack([(p[:, 0] - cx) / k["focale"], (p[:, 1] - cy) / k["focale"], torch.ones(len(p), device="cuda")], 1))
    f, _ = sc.maillage_objet.premier(C[v], d / d.norm(dim=1, keepdim=True))
    mat, deja = sc.matiere[f.clamp_min(0)].long(), 1
    for classe, n in ((sc.bruyante, fois), (sc.sousface, SOUS)):  # la lumière qui entre sous la surface garde trois à six fois plus de grain que le métal (E259)
        i = torch.nonzero((f >= 0) & classe[mat])[:, 0]
        if len(i) > 50 and n > deja:
            z = tracer(sc, spp=(n - deja) * spp, graine=graine + 7919 * n, **{**k, "pixels": p[i], "vue": v[i]})
            for x, ajout in zip(r[:3] if separer else (y,), z):
                x[i] = (deja * x[i] + (n - deja) * ajout) / n
        deja = n
    return r

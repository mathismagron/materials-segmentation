"""Chaussures découpées en pièces, pour poser ensuite une matière par pièce : scans libres de Google (CC BY 4.0) et formes entièrement procédurales.

    python -m labo.sim2.chaussures preparer ~/s/chaussures --coeurs 5
    python -m labo.sim2.chaussures planche ~/s/chaussures sortie.jpg --n 24

`chaussure(graine, dossier)` rend un maillage en mm (z vers le haut, pointe vers +y), une pièce par face et le rôle de chaque pièce. Trois découpages :
« scan » suit les couleurs du scan, « patron » trace des panneaux de cordonnerie sans regarder la couleur, « procedural » fabrique aussi la forme.
Toutes les frontières sont des lignes lisses qui coupent vraiment les triangles, pas des escaliers de faces.
"""

import argparse
import json
import os
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.ndimage import gaussian_filter1d, uniform_filter1d
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

TABLE = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
ATLAS = 4096 * 0.15  # mm d'un côté d'atlas, corrigé ensuite par l'étirement médian de chaque scan
SEMELLE, INTERCALAIRE, TIGE, INTERIEUR = 0, 1, 2, 3


# --- maillage : un dictionnaire v [S,3], n [S,3], f [F,3], uv [F,3,2], s (attributs de sommet), p (attributs de face)

def aretes(f):
    """Arêtes uniques [E,2] et, pour chaque face, l'indice de ses arêtes (coin k vers coin k+1)."""
    e = np.sort(np.stack([f, np.roll(f, -1, 1)], 2).reshape(-1, 2), 1).astype(np.int64)
    u, i = np.unique(e[:, 0] * (f.max() + 1) + e[:, 1], return_inverse=True)
    return np.stack([u // (f.max() + 1), u % (f.max() + 1)], 1), i.reshape(-1, 3)


_COUPES = {0: [(0, 1, 2)], 7: [(0, 3, 5), (3, 1, 4), (5, 4, 2), (3, 4, 5)]}
for _k in range(3):  # points 3, 4, 5 : milieux des arêtes 0-1, 1-2, 2-0
    _a, _b, _c = _k, (_k + 1) % 3, (_k + 2) % 3
    _COUPES[1 << _k] = [(_a, 3 + _k, _c), (3 + _k, _b, _c)]
    _COUPES[(1 << _k) | (1 << _b)] = [(3 + _k, _b, 3 + _b), (_a, 3 + _k, 3 + _b), (_a, 3 + _b, _c)]


def fendre(m, marque, t=None, E=None, fe=None, rond=0.0):
    """Coupe les arêtes marquées en t (0 à 1) et retriangule. `rond` : arrondit vers la surface courbe donnée par les normales (tessellation de Phong)."""
    if E is None:
        E, fe = aretes(m["f"])
    f, S = m["f"], len(m["v"])
    k = np.nonzero(marque)[0]
    if not len(k):
        return m
    t = np.full(len(E), 0.5) if t is None else t
    a, b, w = E[k, 0], E[k, 1], t[k][:, None]
    mel = lambda x: np.concatenate([x, ((1 - t[k]) * x[a].T + t[k] * x[b].T).T.astype(x.dtype)])
    p = (1 - w) * m["v"][a] + w * m["v"][b]
    if rond:
        proj = lambda q: p - ((p - m["v"][q]) * m["n"][q]).sum(1, keepdims=True) * m["n"][q]
        p = (1 - rond) * p + rond * ((1 - w) * proj(a) + w * proj(b))
    n = mel(m["n"])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
    neuf = np.full(len(E), -1)
    neuf[k] = S + np.arange(len(k))
    coins = np.concatenate([f, neuf[fe]], 1)
    sens = np.where(f == E[fe][..., 0], t[fe], 1 - t[fe])[..., None]
    uv = np.concatenate([m["uv"], (1 - sens) * m["uv"] + sens * np.roll(m["uv"], -1, 1)], 1)
    code = (marque[fe] * [1, 2, 4]).sum(1)
    F, U, pere = [], [], []
    for c, tris in _COUPES.items():
        q = np.nonzero(code == c)[0]
        for tri in tris if len(q) else ():
            F.append(coins[q][:, tri])
            U.append(uv[q][:, tri])
            pere.append(q)
    pere = np.concatenate(pere)
    return {**m, "v": np.concatenate([m["v"], p]), "n": n, "f": np.concatenate(F), "uv": np.concatenate(U),
            "s": {c: mel(x) for c, x in m["s"].items()}, "p": {c: x[pere] for c, x in m["p"].items()}}


def subdiviser(m, cible):
    """Coupe les arêtes trop longues jusqu'à environ `cible` faces."""
    aire = aires(m).sum()
    lmax = 1.75 * np.sqrt(aire / cible * 4 / np.sqrt(3))
    for _ in range(6):
        E, fe = aretes(m["f"])
        long = np.linalg.norm(m["v"][E[:, 0]] - m["v"][E[:, 1]], axis=1) > lmax
        if not long.any():
            break
        m = fendre(m, long, None, E, fe, rond=0.6)
    return m


def couper(m, phi, zone=None):
    """Coupe les faces de `zone` le long de phi = 0. Rend (maillage, faces du côté positif)."""
    m = {**m, "s": {**m["s"], "_phi": phi.astype(np.float64)}, "p": {**m["p"], "_zone": np.ones(len(m["f"]), bool) if zone is None else zone}}
    E, fe = aretes(m["f"])
    a, b = phi[E[:, 0]], phi[E[:, 1]]
    touche = np.zeros(len(E), bool)
    touche[fe[m["p"]["_zone"]].ravel()] = True
    marque = touche & (a * b < 0)
    t = np.clip(a / np.where(marque, a - b, 1), 0.12, 0.88)
    neuf = len(m["v"])
    m = fendre(m, marque, t, E, fe)
    m["s"]["_phi"][neuf:] = 0
    return m, (m["s"].pop("_phi")[m["f"]].sum(1) > 0) & m["p"].pop("_zone")


def couper_etiquettes(m, P, zone):
    """Coupe les faces de `zone` là où l'étiquette la plus forte de P [S,K] change. Rend (maillage, étiquette par face, -1 hors de la zone)."""
    lab = P.argmax(1)
    m = {**m, "s": {**m["s"], "_lab": lab.astype(np.float64)}, "p": {**m["p"], "_zone": zone}}
    E, fe = aretes(m["f"])
    la, lb = lab[E[:, 0]], lab[E[:, 1]]
    touche = np.zeros(len(E), bool)
    touche[fe[zone].ravel()] = True
    marque = touche & (la != lb)
    da = P[E[:, 0], la] - P[E[:, 0], lb]
    db = P[E[:, 1], lb] - P[E[:, 1], la]
    t = np.clip(da / (da + db + 1e-12), 0.12, 0.88)
    S = len(m["v"])
    m = fendre(m, marque, t, E, fe)
    x = np.concatenate([lab, np.full(len(m["v"]) - S, -1)])[m["f"]]  # chaque morceau garde un ancien sommet, sauf le centre des triangles à trois étiquettes
    z = m["p"].pop("_zone")
    m["s"].pop("_lab")
    e = x.max(1)
    seul = e < 0
    if seul.any():
        e[seul] = e[~seul & z][0] if (~seul & z).any() else 0  # miette de moins d'un mm2, absorbée ensuite par `nettoyer`
    return m, np.where(z, e, -1)


def aires(m):
    a, b, c = (m["v"][m["f"][:, k]] for k in range(3))
    return np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2


def normales(v, f):
    a, b, c = (v[f[:, k]] for k in range(3))
    g = np.cross(b - a, c - a)
    n = np.stack([np.bincount(f.T.ravel(), np.tile(g[:, k], 3), len(v)) for k in range(3)], 1)
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)


def voisinage(m, tension=None):
    """Matrice de diffusion : moyenne des voisins, pesée par `tension` [E] si elle est donnée."""
    E, _ = aretes(m["f"])
    w = np.ones(len(E)) if tension is None else tension(E)
    S = len(m["v"])
    W = sp.coo_matrix((np.r_[w, w], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), (S, S)).tocsr()
    return sp.diags(1 / (np.asarray(W.sum(1)).ravel() + 1e-9)) @ W


def diffuser(W, x, tours):
    for _ in range(tours):
        x = 0.5 * x + 0.5 * (W @ x)
    return x


def distance(m, source, limite=np.inf):
    """Distance le long de la surface depuis les sommets `source` (bool), en mm."""
    E, _ = aretes(m["f"])
    d = np.linalg.norm(m["v"][E[:, 0]] - m["v"][E[:, 1]], axis=1) + 1e-6
    G = sp.coo_matrix((d, E.T), (len(m["v"]),) * 2).tocsr()
    if not source.any():
        return np.full(len(m["v"]), min(limite, 1e3))
    return np.minimum(dijkstra(G, directed=False, indices=np.nonzero(source)[0], min_only=True, limit=limite), min(limite, 1e3)) * 0.96


# --- lancer de rayons (embree)

def scene(v, f):
    from embreex import rtcore_scene
    from embreex.mesh_construction import TriangleMesh
    s = rtcore_scene.EmbreeScene()
    TriangleMesh(s, v.astype(np.float32), f.astype(np.int32))
    return s


def tirer(s, o, d, quoi="INTERSECT"):
    return s.run(np.ascontiguousarray(o, np.float32), np.ascontiguousarray(d, np.float32), query=quoi)


def ouverture(v, n, s, K=32, graine=0):
    """Part du ciel local (demi-sphère autour de la normale) que rien ne cache, et part cachée par une paroi à plus de 15 mm."""
    a = np.random.default_rng(graine)
    u = (np.arange(K) + a.random(K)) / K
    phi, r = 2 * np.pi * np.arange(K) * 0.61803, np.sqrt(u)
    loc = np.stack([r * np.cos(phi), r * np.sin(phi), np.sqrt(1 - u)], 1)
    h = np.where(np.abs(n[:, :1]) > 0.8, [[0, 1.0, 0]], [[1.0, 0, 0]])
    tx = np.cross(h, n)
    tx /= np.linalg.norm(tx, axis=1, keepdims=True) + 1e-9
    ty = np.cross(n, tx)
    libre, loin = np.zeros(len(v)), np.zeros(len(v))
    for l in loc:
        d = tirer(s, v + 0.3 * n, l[0] * tx + l[1] * ty + l[2] * n, "DISTANCE")
        libre += d > 1e6
        loin += (d < 1e6) & (d > 15)
    return libre / K, loin / K


# --- préparation d'un scan

def lire_obj(d):
    v, vt, f, ft = [], [], [], []
    for l in open(d / "model.obj"):
        p = l.split()
        if p and p[0] == "v":
            v.append(p[1:4])
        elif p and p[0] == "vt":
            vt.append(p[1:3])
        elif p and p[0] == "f":
            q = [a.split("/") for a in p[1:4]]
            f.append([a[0] for a in q])
            ft.append([a[1] for a in q])
    return np.array(v, float) * 1000, np.array(vt, float), np.array(f, int) - 1, np.array(ft, int) - 1


def lab(c):
    import cv2
    return cv2.cvtColor(np.asarray(c, np.float32).reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3)


def charger(d, cible=105_000):
    """Maillage d'un scan, pointe vers +y, subdivisé, avec sa couleur (RVB 0..1, lissée à 0,5 mm) et ses coordonnées d'atlas en mm."""
    import cv2
    v, vt, f, ft = lire_obj(d)
    e = np.ptp(v, axis=0)
    v = v @ (np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.0]]) if e[0] > e[1] else np.diag([-1.0, -1, 1]))  # la pointe des scans est vers -y ou vers -x
    v -= [np.mean([v[:, 0].min(), v[:, 0].max()]), v[:, 1].min(), v[:, 2].min()]
    g = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    bon = np.linalg.norm(g, axis=1) > 1e-6
    f, ft = f[bon], ft[bon]
    m = {"v": v, "n": normales(v, f), "f": f, "uv": vt[ft] * ATLAS, "s": {}, "p": {}}
    p, q = m["uv"][:, 1] - m["uv"][:, 0], m["uv"][:, 2] - m["uv"][:, 0]
    au = np.abs(p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]) / 2
    ech = np.sqrt(np.median(aires(m) / (au + 1e-9)))
    m = subdiviser(m, cible)
    tex = cv2.imread(str(d / "texture.png")).astype(np.float32)[..., ::-1] / 255
    plein = (tex.sum(2) > 0.004).astype(np.float32)
    g = lambda x: cv2.GaussianBlur(x, (0, 0), 3)
    tex = (g(tex * plein[..., None]) / (g(plein)[..., None] + 1e-4))
    co = lambda uv: tex[np.clip((4096 - uv[..., 1] / 0.15).astype(int), 0, 4095), np.clip((uv[..., 0] / 0.15).astype(int), 0, 4095)]
    c = co(m["uv"] * (4095.9 / 4096))
    k = np.bincount(m["f"].ravel(), minlength=len(m["v"])) + 1e-9
    m["s"]["rvb"] = np.stack([np.bincount(m["f"].ravel(), c[..., j].ravel(), len(m["v"])) / k for j in range(3)], 1)
    m["uv"] = m["uv"] * ech
    return m


def contour(v):
    """Contour lisse de la chaussure vue de dessus, un point par mm environ : position et normale rentrante."""
    import cv2
    bas = v[v[:, 2] < max(45, 0.45 * v[:, 2].max())]
    o = bas[:, :2].min(0) - 20
    im = np.zeros((int(np.ptp(bas[:, 1])) + 41, int(np.ptp(bas[:, 0])) + 41), np.float32)
    ij = (bas[:, :2] - o).astype(int)
    im[ij[:, 1], ij[:, 0]] = 1
    im = cv2.morphologyEx(im, cv2.MORPH_CLOSE, np.ones((9, 9)))
    c, _ = cv2.findContours((im > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    im = cv2.drawContours(np.zeros_like(im), c, -1, 1, -1)
    c, _ = cv2.findContours((cv2.GaussianBlur(im, (0, 0), 5) > 0.45).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(c, key=len)[:, 0].astype(float) + o + 0.5
    c = gaussian_filter1d(c, 6, axis=0, mode="wrap")
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(np.r_[c, c[:1]], axis=0), axis=1))]
    q = np.arange(0, l[-1] - 0.5, 1.0)
    c = np.stack([np.interp(q, l, np.r_[c[:, k], c[0, k]]) for k in range(2)], 1)
    d = np.roll(c, -3, 0) - np.roll(c, 3, 0)
    n = np.stack([-d[:, 1], d[:, 0]], 1) / np.linalg.norm(d, axis=1, keepdims=True)
    if ((c.mean(0) - c) * n).sum() < 0:
        n = -n
    return c, n


def chemin(cout, pente=2):
    """Ligne fermée de coût minimal h(t) dans une image [T,H], qui monte ou descend d'au plus `pente` cases par pas."""
    T, H = cout.shape
    C = np.concatenate([cout, cout, cout])
    acc, dos = C[0].copy(), np.zeros(C.shape, np.int8)
    for i in range(1, 3 * T):
        ch = np.stack([np.r_[np.full(max(k, 0), 1e9), acc[max(-k, 0):H - max(k, 0)], np.full(max(-k, 0), 1e9)] + 0.05 * abs(k) for k in range(-pente, pente + 1)])
        dos[i] = ch.argmin(0)
        acc = ch.min(0) + C[i]
    h = np.zeros(3 * T, int)
    h[-1] = acc.argmin()
    for i in range(3 * T - 1, 0, -1):
        h[i - 1] = h[i] - (dos[i, h[i]] - pente)
    return h[T:2 * T]


def facade(m, s, c, n, pas=0.75, haut=110):
    """La chaussure vue de tout son tour, déroulée : face touchée, retrait (mm) et couleur Lab, [T, H]."""
    z = np.arange(0.5, min(haut, m["v"][:, 2].max() - 2), pas)
    o = np.concatenate([np.repeat((c - 60 * n)[:, None], len(z), 1), np.broadcast_to(z[None, :, None], (len(c), len(z), 1))], 2)
    d = np.broadcast_to(np.r_["1", n, np.zeros((len(n), 1))][:, None], o.shape)
    f = tirer(s, o.reshape(-1, 3), d.reshape(-1, 3)).reshape(len(c), len(z))
    r = tirer(s, o.reshape(-1, 3), d.reshape(-1, 3), "DISTANCE").reshape(len(c), len(z)) - 60
    ok = (f >= 0) & (r < 60)
    r = np.where(ok, r, np.nan)
    L = lab(m["s"]["rvb"])[m["f"][np.maximum(f, 0)]].mean(2)
    return z, np.where(ok, f, -1), r, L


QS = np.array([0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.35])  # hauteurs de semelle essayées, en part de la hauteur usuelle


def lignes_semelle(m, s, c, n, voute, part=None):
    """Hauteur h(t) de la jonction semelle et tige, puis de la jonction semelle d'usure et intercalaire, tout autour. Cherche un pli rentrant et un changement
    de couleur qui se suivent sur tout le tour. Rend aussi la force moyenne de chaque ligne."""
    z, f, r, L = facade(m, s, c, n)
    pas = z[1] - z[0]
    ok = f >= 0
    r = np.where(ok, r, 60.0)
    k = lambda mm: max(1, int(round(mm / pas)))
    dec = lambda x, j: np.concatenate([x[:, j:], np.repeat(x[:, -1:], j, 1)], 1) if j > 0 else np.concatenate([np.repeat(x[:, :1], -j, 1), x[:, :j]], 1)
    L3 = uniform_filter1d(np.nan_to_num(L), k(3), axis=1)
    dc = np.linalg.norm(dec(L3, k(2)) - dec(L3, -k(2)), axis=2)
    marche = np.clip(dec(r, k(2)) - dec(r, -k(2)) - 0.7 * np.clip(dec(r, k(7)) - dec(r, k(2)), 0, 5), 0, 5)  # la tige rentre au-dessus de la semelle, pente ôtée
    pli = np.clip(r - 0.5 * (dec(r, k(3)) + dec(r, -k(3))), 0, 3)       # sillon entre les deux
    force = np.minimum(1.1 * np.minimum(dc, 45) / 45 + 0.8 * marche / 4 + 0.4 * pli / 2, 1.5)
    force = gaussian_filter1d(gaussian_filter1d(force, 1.0, axis=1), 2.0, axis=0, mode="wrap")
    y = (c[:, 1] - c[:, 1].min()) / np.ptp(c[:, 1])
    h0 = 22 + 10 * (1 - y)
    releve = np.where(y > 0.6, np.clip(np.interp(y, *voute), 0, 15), 0)  # la pointe est souvent relevée
    haut = np.interp(np.linspace(0.2, 0.6, 9), *voute)
    talon = haut.max() > 26                                             # talon haut : la semelle suit la voûte, le talon entier est sous la ligne
    if talon:
        yy = np.linspace(0, 1, 101)
        b = np.interp(yy, *voute)
        i = 15 + int(np.argmax(b[15:60]))
        releve = 0
        h0 = np.interp(y, yy, np.maximum(gaussian_filter1d(np.where(yy <= yy[i], b[i], b), 3) + 7, 9))
    loc = np.stack([force[np.arange(len(y)), np.clip(((q * h0 + releve) / pas).astype(int) + j, 0, force.shape[1] - 1)] for q in QS for j in range(-3, 4)]).reshape(len(QS), 7, -1)
    note = loc.max(1).mean(1) - 0.3 * np.log2(QS) ** 2 * (5 if talon else 1)
    q = QS[np.nonzero(note > note.max() - 0.12)[0][0]] if part is None else part  # à note presque égale, la ligne la plus basse : les plis de la tige sont au-dessus
    h0 = (q * h0 + releve)[:, None]
    ecart = (z[None] - h0) / (7 if part is None else 4)
    h1 = chemin(0.5 * ecart**2 - 1.5 * force + np.where(ok, 0, 1.5) + 3.0 * (z[None] < 5))
    f1 = float(np.take_along_axis(force, h1[:, None], 1).mean())
    h1 = gaussian_filter1d(z[h1], 4, mode="wrap")
    h20 = np.clip(0.33 * h1, 4, 14)[:, None]
    force2 = np.minimum(dc, 40) / 40 + 0.4 * np.clip(np.abs(dec(r, k(1.5)) - dec(r, -k(1.5))), 0, 4) / 4
    force2 = gaussian_filter1d(gaussian_filter1d(force2, 1.0, axis=1), 2.0, axis=0, mode="wrap")
    h2 = chemin(0.5 * ((z[None] - h20) / 6) ** 2 - 1.2 * force2 + 4.0 * ((z[None] > h1[:, None] - 5) | (z[None] < 2.5)))
    f2 = float(np.take_along_axis(force2, h2[:, None], 1).mean())
    return h1, gaussian_filter1d(z[h2], 4, mode="wrap"), f1, f2


def preparer(d, cible=105_000, part=None, ouverte=False):
    """Tout ce qui ne dépend pas de la graine : maillage subdivisé, intérieur, lignes de semelle, champs de cordonnerie."""
    m = charger(d, cible)
    v, n = m["v"], m["n"]
    s = scene(v, m["f"])
    m["s"]["libre"], m["s"]["loin"] = ouverture(v, n, s)
    c, nc = contour(v)
    W = voisinage(m)
    dessous = np.asarray(tirer(s, v - [0, 0, 0.3], np.tile([0, 0, -1.0], (len(v), 1)))) < 0
    y = v[:, 1] / v[:, 1].max()
    q = dessous & (n[:, 2] < -0.5)
    i = np.clip((y[q] * 40).astype(int), 0, 39)
    voute = np.array([np.median(v[q, 2][i == j]) if (i == j).sum() > 5 else np.nan for j in range(40)])  # hauteur du dessous le long de la chaussure
    k = np.isfinite(voute)
    h1, h2, f1, f2 = lignes_semelle(m, s, c, nc, ((np.arange(40)[k] + 0.5) / 40, voute[k]), part)
    t = cKDTree(c).query(v[:, :2])[1]
    # intérieur : le ciel y est caché par une paroi lointaine. Amorces nettes, puis diffusion pour une limite lisse près du bord du col
    lib, loin = diffuser(W, m["s"]["libre"], 6), diffuser(W, m["s"]["loin"], 6)
    x = np.clip((0.60 - lib) * 4, -1, 1) * np.where(lib < 0.6, np.clip(loin * 3, 0.1, 1), 1)
    x = np.where((dessous & (n[:, 2] < 0)) | (v[:, 2] < 4), -1, x)
    m["s"]["inter"] = diffuser(W, x, 10)
    m["s"]["semelle"] = diffuser(W, np.where(dessous & (n[:, 2] < -0.75) | dessous & (n[:, 2] < -0.35) & (v[:, 2] < h1[t] + 3), 6.0, np.clip(h1[t] - v[:, 2], -25, 25)), 3)
    m["s"]["usure"] = diffuser(W, np.where(dessous & (n[:, 2] < -0.6), 6.0, np.clip(h2[t] - v[:, 2], -25, 25)), 3)
    if ouverte:  # sandale : la tige est ce qui a du vide dessous, le dessus de la semelle est la première
        bas = v[:, 2] - 0.5 - tirer(s, v - [0, 0, 0.5], np.tile([0, 0, -1.0], (len(v), 1)), "DISTANCE")
        haut = n[:, 2] > 0.2                                    # une bride est mince, ou laisse du vide au-dessus de la première
        tige = np.isfinite(bas) & (bas > 0) & np.where(haut, (v[:, 2] - bas < 9) & (bas > 9), bas > 11)
        m["s"]["inter"] = diffuser(W, np.where(~tige & (n[:, 2] > 0.5) & (v[:, 2] > 8), 1.0, -1.0), 8)
        m["s"]["semelle"] = diffuser(W, np.where(tige, -5.0, 5.0), 4)
    m["force"] = (f1, f2)
    return m


def base(m):
    """Les quatre grandes zones : semelle d'usure, intercalaire, tige, intérieur. Coupe le maillage et note `zone` par face."""
    m, dedans = couper(m, m["s"]["inter"])
    dedans = garder_grandes(m, dedans, 2000)
    m["p"]["dedans"] = dedans
    m, sem = couper(m, m["s"]["semelle"], ~dedans)
    m["p"]["sem"] = sem
    m, usu = couper(m, m["s"]["usure"], sem)
    z = np.full(len(m["f"]), TIGE)
    z[m["p"].pop("dedans")] = INTERIEUR
    z[m["p"].pop("sem")] = INTERCALAIRE
    z[usu] = SEMELLE
    m["p"]["zone"] = nettoyer(m, z, 60)
    return m


def garder_grandes(m, quoi, aire):
    """Enlève de `quoi` les composantes de moins de `aire` mm2, et rebouche ses trous de moins de `aire`."""
    for sens in (True, False):
        k = composantes(m, (quoi == sens).astype(int))
        a = np.bincount(k, aires(m))
        quoi = np.where((quoi == sens) & (a[k] < aire), not sens, quoi)
    return quoi


def composantes(m, e):
    """Composantes connexes (par arête) des faces de même étiquette."""
    E, fe = aretes(m["f"])
    o = np.argsort(fe.ravel(), kind="stable")
    g, q = fe.ravel()[o], np.repeat(np.arange(len(fe)), 3)[o]
    i = np.nonzero((g[1:] == g[:-1]))[0]
    a, b = q[i], q[i + 1]
    ok = e[a] == e[b]
    return connected_components(sp.coo_matrix((np.ones(ok.sum()), (a[ok], b[ok])), (len(fe),) * 2), directed=False)[1]


def voisines(m, k):
    """Longueur de frontière commune entre composantes : (a, b, longueur) avec a < b."""
    E, fe = aretes(m["f"])
    o = np.argsort(fe.ravel(), kind="stable")
    g, q = fe.ravel()[o], np.repeat(np.arange(len(fe)), 3)[o]
    i = np.nonzero(g[1:] == g[:-1])[0]
    a, b = k[q[i]], k[q[i + 1]]
    l = np.linalg.norm(m["v"][E[g[i], 0]] - m["v"][E[g[i], 1]], axis=1)
    ok = a != b
    a, b = np.minimum(a, b)[ok], np.maximum(a, b)[ok]
    M = sp.coo_matrix((l[ok], (a, b)), (k.max() + 1,) * 2).tocsr().tocoo()
    return M.row, M.col, M.data


def nettoyer(m, e, aire=25.0):
    """Chaque composante de moins de `aire` mm2 prend l'étiquette de la voisine avec qui elle partage la plus longue frontière."""
    A = aires(m)
    for _ in range(4):
        k = composantes(m, e)
        a = np.bincount(k, A)
        petit = a < aire
        if not petit.any():
            break
        i, j, l = voisines(m, k)
        i, j, l = np.r_[i, j], np.r_[j, i], np.r_[l, l]
        l = l * np.where(petit[j], 1e-3, 1)
        ek = np.zeros(len(a), int)
        ek[k] = e
        o = np.argsort(l, kind="stable")
        mieux = np.arange(len(a))
        mieux[i[o]] = j[o]
        e = np.where(petit[k], ek[mieux[k]], e)
    return e


# --- repères de cordonnerie

def bords(m, e):
    """Sommets posés sur une frontière entre deux étiquettes de face."""
    S = len(m["v"])
    lo, hi = np.full(S, 1 << 30), np.full(S, -1)
    np.minimum.at(lo, m["f"].ravel(), np.repeat(e, 3))
    np.maximum.at(hi, m["f"].ravel(), np.repeat(e, 3))
    return lo < hi, lo, hi


def reperes(m):
    """Champs de sommet qui servent à tracer les pièces, tous en mm : distance à la semelle et au col le long de la surface, hauteur sur la semelle, écart signé à
    la ligne de crête, relief local, et gorge (zone des lacets et de la languette)."""
    v, z = m["v"], m["p"]["zone"]
    W = voisinage(m)
    b, lo, hi = bords(m, z)
    s = m["s"]
    lisse = lambda x, k=4: diffuser(W, x, k)
    s["dsem"] = lisse(distance(m, b & (lo <= INTERCALAIRE) & (hi >= TIGE)))
    s["dcol"] = lisse(distance(m, b & (lo == TIGE) & (hi == INTERIEUR)))
    L = v[:, 1].max()
    y = v[:, 1] / L
    tige = lo <= TIGE
    tige &= hi >= TIGE
    q = np.clip((y * 60).astype(int), 0, 59)
    haut, crete, demi = np.full(60, np.nan), np.full(60, np.nan), np.full(60, np.nan)
    for j in range(60):
        k = np.nonzero((q == j) & (hi == TIGE))[0]
        if len(k) > 20:
            haut[j] = np.percentile(v[k, 2], 99.5)
            o = k[v[k, 2] > haut[j] - 7]
            crete[j] = 0.5 * (v[o, 0].min() + v[o, 0].max())
            demi[j] = np.ptp(v[k, 0]) / 2
    x = (np.arange(60) + 0.5) / 60
    ok = np.isfinite(haut)
    rep = lambda a: np.interp(x, x[ok], a[ok])
    crete, demi = gaussian_filter1d(rep(crete), 3), gaussian_filter1d(rep(demi), 1.5)
    s["ecart"] = v[:, 0] - np.interp(y, x, crete)
    bas = b & (lo <= INTERCALAIRE) & (hi >= TIGE)
    s["hsem"] = np.zeros(len(v))
    for g in (-1, 1):  # hauteur au-dessus de la ligne de semelle du même côté
        k = bas & (g * s["ecart"] > 0)
        o = np.argsort(v[k, 1])
        yy, zz = v[k, 1][o], v[k, 2][o]
        c = np.bincount((yy / L * 80).astype(int).clip(0, 79), zz, 80) / np.maximum(np.bincount((yy / L * 80).astype(int).clip(0, 79), minlength=80), 1)
        w = c > 0
        k = g * s["ecart"] >= 0
        s["hsem"][k] = v[k, 2] - np.interp(y[k], ((np.arange(80) + 0.5) / 80)[w], gaussian_filter1d(c[w], 1.5))
    s["relief"] = ((v - diffuser(W, v, 40)) * m["n"]).sum(1)
    col = b & (lo == TIGE) & (hi == INTERIEUR)
    m["avant"] = float(np.percentile(v[col, 1], 99)) if col.sum() > 30 else 0.45 * L   # point avant du col
    m["L"], m["H"] = float(L), float(v[:, 2].max())
    m["demi"] = float(demi.max())
    return m


# --- découpage « scan » : couleurs, puis diffusion et seuil (énergie de Potts comme une coupe de graphe, mais avec des frontières lisses)

def _centres(x, K, a, tours=12):
    c = x[[a.integers(len(x))]]
    for _ in range(K - 1):
        d = ((x[:, None] - c[None]) ** 2).sum(2).min(1)
        c = np.concatenate([c, x[[a.choice(len(x), p=d / d.sum())]]])
    for _ in range(tours):
        e = ((x[:, None] - c[None]) ** 2).sum(2).argmin(1)
        c = np.stack([x[e == k].mean(0) if (e == k).any() else c[k] for k in range(K)])
    return c, np.bincount(e, minlength=K)


def potts(m, U, zone_s, tension, tours=8, rayon=8, force=0.55):
    """Étiquettes régulières : diffusion des indicatrices et retour au plus fort, répétés. U [S,K] : préférence de chaque sommet, 0 au mieux."""
    W = voisinage(m, tension)
    X = np.eye(U.shape[1])[U.argmax(1)]
    U = np.maximum(U, -4) * force / 4
    for _ in range(tours):
        X = diffuser(W, X * zone_s[:, None], rayon) + U
        X = np.eye(U.shape[1])[X.argmax(1)]
    return diffuser(voisinage(m), X * zone_s[:, None], 6)


def pieces_couleur(m, a, zone, K=8, seuil=13.0):
    """Régions de même couleur sur les faces de `zone`. Rend le maillage coupé et une étiquette par face, -1 hors de la zone."""
    zs = np.zeros(len(m["v"]), bool)
    zs[m["f"][zone].ravel()] = True
    x = lab(m["s"]["rvb"]) * [0.75, 1, 1]
    x = diffuser(voisinage(m), x, 3)
    c, n = _centres(x[a.choice(np.nonzero(zs)[0], 6000)], K, a)
    while len(c) > 2:  # fusion des couleurs voisines
        D = np.linalg.norm(c[:, None] - c[None], axis=2) + np.eye(len(c)) * 1e3
        i, j = np.unravel_index(D.argmin(), D.shape)
        if D[i, j] > seuil:
            break
        c[i], n[i] = (n[i] * c[i] + n[j] * c[j]) / (n[i] + n[j] + 1e-9), n[i] + n[j]
        c, n = np.delete(c, j, 0), np.delete(n, j)
    d2 = ((x[:, None] - c[None]) ** 2).sum(2)
    U = -(d2 - d2.min(1, keepdims=True)) / (2 * 8.0**2)
    P = potts(m, U, zs, lambda E: np.exp(-((np.linalg.norm(x[E[:, 0]] - x[E[:, 1]], axis=1) / 10) ** 2)) + 0.03)
    return couper_etiquettes(m, P, zone)


def fusionner(m, e, zone, combien, aire=60.0):
    """Régions connexes de `e`, réunies de la moins utile à la plus utile jusqu'à `combien` groupes de même étiquette."""
    k = composantes(m, np.where(zone, e, -1))
    A = aires(m)
    x = lab(m["s"]["rvb"][m["f"]].mean(1))
    n = k.max() + 1
    a = np.bincount(k, A, n)
    c = np.stack([np.bincount(k, A * x[:, j], n) for j in range(3)], 1) / a[:, None]
    vrai = np.zeros(n, bool)
    vrai[k[zone]] = True
    i, j, l = voisines(m, k)
    g = {}
    for p, q, r in zip(i, j, l):
        if vrai[p] and vrai[q]:
            g.setdefault(p, {})[q] = r
            g.setdefault(q, {})[p] = r
    chef = np.arange(n)
    ek = np.zeros(n, int)
    ek[k] = e
    vivants = set(np.nonzero(vrai)[0])
    while len(vivants) > 1:
        groupes = {}
        for p in vivants:
            groupes.setdefault(ek[p], []).append(p)
        trop = sum(min(len(q), 3) for q in groupes.values()) > combien
        note = {p: a[p] * (1 + max((min(np.linalg.norm(c[p] - c[q]), 40) for q in g.get(p, {})), default=0) / 20) for p in vivants if g.get(p)}
        if not note:
            break
        p = min(note, key=note.get)
        if a[p] >= aire and not trop:
            break
        q = max(g[p], key=lambda r: g[p][r] / (8 + np.linalg.norm(c[p] - c[r])))
        for r, w in g.pop(p).items():
            g[r].pop(p)
            if r != q:
                g[q][r] = g[q].get(r, 0) + w
                g[r][q] = g[q][r]
        c[q] = (a[p] * c[p] + a[q] * c[q]) / (a[p] + a[q])
        a[q] += a[p]
        chef[p] = q
        vivants.remove(p)
    for p in range(n):
        while chef[chef[p]] != chef[p]:
            chef[p] = chef[chef[p]]
    return np.where(zone, chef[k], -1)


def lacets(m, a):
    """Lacets et brides fines : relief qui dépasse de la tige dans la gorge, aidé par sa couleur quand elle tranche. Coupe le maillage et rend un booléen par face."""
    s = m["s"]
    v = m["v"]
    W = voisinage(m)
    r = diffuser(W, s["relief"], 2)
    k = m["L"] / 290
    gorge = (np.abs(s["ecart"]) < 0.62 * m["demi"]) & (v[:, 1] > m["avant"] - 45 * k) & (s["dcol"] < 140 * k) & (v[:, 1] < 0.86 * m["L"]) & (s["hsem"] > 24 * k) & (s["inter"] < 0)
    tige = np.zeros(len(v), bool)
    tige[m["f"][m["p"]["zone"] == TIGE].ravel()] = True
    gorge &= tige
    sur, creux = gorge & (r > 1.3), gorge & (r < 0.2)
    x = np.clip(r - 0.75, -1.5, 1.5)
    if sur.sum() > 200 and creux.sum() > 200:
        c = lab(s["rvb"]) * [0.75, 1, 1]
        cs, cc = np.median(c[sur], 0), np.median(c[creux], 0)
        if np.linalg.norm(cs - cc) > 14:
            x = x + np.clip((np.linalg.norm(c - cc, axis=1) - np.linalg.norm(c - cs, axis=1)) / 12, -1.2, 1.2)
    bord = diffuser(W, gorge.astype(float), 8)
    phi = diffuser(W, x * (tige & (bord > 0.05)), 2) - 3 * (1 - bord)
    m, l = couper(m, phi, m["p"]["zone"] == TIGE)
    return m, garder_grandes(m, l, 60 * k * k)


# --- découpage « patron » : panneaux de cordonnerie tracés sans regarder la couleur

def _onde(a, ampli, n=3):
    """Petite courbe lisse au hasard de [0,1] vers les mm."""
    k, p, q = a.uniform(0.4, 2.2, n), a.uniform(0, 2 * np.pi, n), a.normal(0, ampli / np.sqrt(n), n)
    return lambda t: (q * np.sin(2 * np.pi * k * np.asarray(t)[..., None] + p)).sum(-1)


def _marche(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Atelier:
    """Maillage en cours de découpe : `poser` coupe les faces libres le long de phi = 0 et donne le côté positif à une nouvelle pièce."""

    def __init__(self, m):
        self.m, self.noms, self.niveau, self.porteur = m, [], [], []
        m["p"]["piece"] = np.full(len(m["f"]), -1)
        self.k = m["L"] / 290
        self.fixe = set()

    def nouvelle(self, faces, nom, niveau=0.0, porteur=-1, fixe=False):
        self.m["p"]["piece"][faces] = len(self.noms)
        self.noms.append(nom)
        self.niveau.append(niveau)
        self.porteur.append(porteur)
        if fixe:
            self.fixe.add(len(self.noms) - 1)
        return len(self.noms) - 1

    def poser(self, phi, nom, niveau=0.0, sur=(TIGE,), dans=None, mini=60.0, fixe=False, lisse=2, porteur=False):
        m = self.m
        libre = np.isin(m["p"]["zone"], sur) & ~np.isin(m["p"]["piece"], list(self.fixe))
        if dans is not None:
            libre &= np.isin(m["p"]["piece"], dans)
        x = phi(m["s"], m["v"])
        if lisse:
            x = diffuser(voisinage(m), x, lisse)
        self.m, q = couper(m, x, libre)
        if aires(self.m)[q].sum() < mini * self.k**2:
            return -1
        sous = np.bincount(np.maximum(self.m["p"]["piece"][q], 0)).argmax() if porteur else -1
        bas = max((self.niveau[i] for i in np.unique(self.m["p"]["piece"][q]) if i >= 0), default=0.0) if niveau else 0.0
        return self.nouvelle(q, nom, bas + niveau, sous, fixe)


GENRES = ("basket", "course", "derby", "bateau", "bottine", "ballerine", "enfiler")


def tracer(at, a, genre, part=1.0):
    """Pose les panneaux d'un genre de chaussure, du dessous vers le dessus. Chaque genre tire ses pièces et leurs courbes au hasard."""
    m, k = at.m, at.k
    L, av, demi = m["L"], m["avant"], m["demi"]
    y_ = lambda v: v[:, 1]
    oui = lambda p: a.random() < p * part
    e = lambda: a.uniform(0.5, 1.4) * k
    haute = m["H"] > 135 * k
    sport = genre in ("basket", "course")

    if oui({"basket": 0.65, "course": 0.35, "derby": 0.8, "bateau": 0.25, "bottine": 0.8, "ballerine": 0.25, "enfiler": 0.4}[genre]):  # quartier et empeigne séparés
        y0, p, o = av + a.uniform(-25, 45) * k, a.uniform(-0.9, 0.5), _onde(a, 7 * k)
        at.poser(lambda s, v: y0 + p * s["hsem"] + o(s["hsem"] / (80 * k)) - y_(v), "quartier", e() if oui(0.5) else 0)
    if oui({"basket": 0.4, "course": 0.75}.get(genre, 0.12)):  # fenêtres de mesh, une par côté ou une seule
        for g in (-1, 1) if oui(0.7) else (a.choice([-1, 1]),):
            yc, hc, ra, rb, an = a.uniform(0.25, 0.68) * L, a.uniform(18, 34) * k, a.uniform(20, 48) * k, a.uniform(9, 18) * k, a.uniform(-0.5, 0.5)
            o = _onde(a, 0.16, 2)

            def fen(s, v, g=g, yc=yc, hc=hc, ra=ra, rb=rb, an=an, o=o):
                p, q = y_(v) - yc, s["hsem"] - hc
                p, q = (p * np.cos(an) + q * np.sin(an)) / ra, (q * np.cos(an) - p * np.sin(an)) / rb
                r = (np.abs(p) ** 2.6 + np.abs(q) ** 2.6) ** (1 / 2.6)
                return np.minimum((1 + o(np.arctan2(q, p) / (2 * np.pi)) - r) * rb, g * s["ecart"] - 6 * k)
            at.poser(fen, "mesh_lateral")
    if genre in ("bateau", "enfiler") and oui(0.75):  # plateau de mocassin
        w, o = a.uniform(18, 30) * k, _onde(a, 2 * k)
        at.poser(lambda s, v: np.minimum(s["dsem"] - w - o(y_(v) / L), y_(v) - av + 20 * k), "plateau", -e() if oui(0.3) else 0)
    if oui({"basket": 0.55, "course": 0.6, "bottine": 0.35, "derby": 0.1, "bateau": 0.15}.get(genre, 0.1)):  # garde-boue le long de la semelle
        w0, w1, w2, o = a.uniform(-8, 14) * k, a.uniform(14, 34) * k, a.uniform(8, 30) * k, _onde(a, 3 * k, 4)
        at.poser(lambda s, v: w0 + (w1 - w0) * _marche(y_(v) / L, 0.5, 0.85) + (w2 - w0) * _marche(1 - y_(v) / L, 0.6, 0.9) + o(y_(v) / L) - s["dsem"], "garde_boue", e())
    if oui({"basket": 0.5, "course": 0.35, "derby": 0.75, "bottine": 0.55, "ballerine": 0.55, "bateau": 0.1, "enfiler": 0.3}[genre]):  # embout
        t, c, f = a.uniform(28, 62) * k, a.uniform(-12, 26) * k, a.choice(["droit", "droit", "golf", "coque"])
        o = _onde(a, 2.5 * k)
        if f == "golf":
            t0, ai, ld, ag = a.uniform(48, 66) * k, a.uniform(30, 60) * k, a.uniform(0.18, 0.32), a.uniform(14, 26) * k
            phi = lambda s, v: t0 + ag * np.exp(-((s["ecart"] / demi / ld) ** 2)) + ai * np.abs(s["ecart"] / demi) ** 2.2 - 14 * k - (L - y_(v))
        elif f == "coque":
            phi = lambda s, v: 0.55 * t - 0.35 * np.maximum(s["hsem"] - 12 * k, 0) + o(s["ecart"] / demi) - (L - y_(v))
        else:
            phi = lambda s, v: t + c * (s["ecart"] / demi) ** 2 + o(s["ecart"] / demi) - (L - y_(v))
        i = at.poser(phi, "embout", e())
        if i >= 0 and genre in ("derby", "bottine") and oui(0.5):
            at.perforer = (i, a.uniform(3.0, 4.5) * k)
    if genre != "ballerine" and oui({"derby": 0.6, "bateau": 0.6}.get(genre, 0.8)) or oui(0.3):  # contrefort
        c0, c1, ht, o = a.uniform(26, 52) * k, a.uniform(0, 34) * k, a.uniform(35, 120) * k, _onde(a, 4 * k)
        at.poser(lambda s, v: np.minimum(c0 + c1 * np.clip(1 - s["hsem"] / (60 * k), -0.6, 1) + o(s["hsem"] / (70 * k)) - y_(v), ht - s["hsem"]), "contrefort", e())
    gor = "dgor" in m["s"]
    if gor and oui(0.85):  # garant, la bande des oeillets
        w, o, r = a.uniform(10, 24) * k, _onde(a, 2.5 * k), a.uniform(-0.1, 0.25)
        i = at.poser(lambda s, v: w + r * (av - y_(v)) + o(y_(v) / L) - s["dgor"], "garant", e())
        at.garant = (i, w)
    if oui({"basket": 0.7, "course": 0.75, "bottine": 0.6, "bateau": 0.5}.get(genre, 0.35)):  # col
        c, d, o = a.uniform(6, 16) * k * (1.6 if haute else 1), a.uniform(0, 14) * k, _onde(a, 1.2 * k)
        at.poser(lambda s, v: c + d * _marche(1 - y_(v) / L, 0.7, 0.95) + o(y_(v) / L) - s["dcol"], "col", 0)
    motif = a.choice(["bandes", "logo", "croisillons", "virgule", "rien"], p={"basket": [0.3, 0.25, 0.05, 0.25, 0.15], "course": [0.15, 0.15, 0.4, 0.2, 0.1]}.get(genre, [0.03, 0.12, 0.0, 0.02, 0.83]))
    cotes = (-1, 1) if oui(0.75) else (a.choice([-1, 1]),)
    y0, th = a.uniform(0.36, 0.52) * L, a.uniform(0.5, 1.2) * a.choice([-1, 1], p=[0.25, 0.75])
    lo, hi = a.uniform(2, 10) * k, a.uniform(38, 60) * k
    cote = lambda s: np.max([g * s["ecart"] for g in cotes], 0) - 5 * k
    if motif == "bandes":
        n, w, pas = a.integers(2, 6), a.uniform(4, 9) * k, 0
        pas = w * a.uniform(1.6, 2.3)

        def bandes(s, v):
            r = (y_(v) - y0) * np.cos(th) + (s["hsem"] - 25 * k) * np.sin(th)
            j = np.clip(np.round(r / pas), -(n // 2), n - n // 2 - 1)
            return np.min([w / 2 - np.abs(r - j * pas), s["hsem"] - lo, hi - s["hsem"], cote(s)], 0)
        at.poser(bandes, "bandes", e() * 0.7)
    elif motif == "logo":
        r0, hc, o = a.uniform(9, 17) * k, a.uniform(22, 34) * k, _onde(a, 0.1, 2)
        nb, am, ph = a.integers(2, 6), a.uniform(0, 0.35), a.uniform(0, 6.28)
        at.poser(lambda s, v: np.minimum(r0 * (1 + am * np.cos(nb * np.arctan2(s["hsem"] - hc, y_(v) - y0) + ph)) - np.hypot(y_(v) - y0, s["hsem"] - hc), cote(s)), "logo", e() * 0.5)
    elif motif == "virgule":
        l0, l1, cb, w, p = a.uniform(0.18, 0.3) * L, a.uniform(0.6, 0.74) * L, a.uniform(-28, 28) * k, a.uniform(6, 13) * k, a.uniform(0.5, 1.6)
        ha, hb = a.uniform(10, 40) * k, a.uniform(8, 45) * k

        def virgule(s, v):
            t = np.clip((y_(v) - l0) / (l1 - l0), 0, 1)
            return np.min([w * np.sin(np.pi * t**p) ** 0.8 - np.abs(s["hsem"] - (ha + (hb - ha) * t + 4 * cb * t * (1 - t))), cote(s), y_(v) - l0, l1 - y_(v)], 0)
        at.poser(virgule, "virgule", e() * 0.6)
    elif motif == "croisillons":
        w, pas, t2, y1, y2 = a.uniform(2.2, 4.5) * k, a.uniform(11, 26) * k, a.uniform(0.5, 1.3), a.uniform(0.15, 0.5) * L, a.uniform(0.6, 0.95) * L
        deux = oui(0.6)

        def croix(s, v):
            r = [w / 2 - np.abs((y_(v) * np.cos(q) + s["hsem"] * np.sin(q) + pas / 2) % pas - pas / 2) for q in ((t2, -t2) if deux else (t2,))]
            return np.min([np.max(r, 0), y_(v) - y1, y2 - y_(v), np.abs(s["ecart"]) - 14 * k], 0)
        at.poser(croix, "tpu_soude", 0.5 * k, lisse=1)
    if genre in ("enfiler", "bateau") and oui(0.45) or sport and not gor and oui(0.8) or oui(0.04):  # brides ou sangles sur le cou-de-pied
        n, w, p = (1 if genre in ("enfiler", "bateau") else a.integers(1, 4)), a.uniform(14, 24) * k, a.uniform(-0.25, 0.25)
        y1 = av + a.uniform(6, 16) * k
        for j in range(n):
            at.poser(lambda s, v, j=j: np.minimum(w / 2 - np.abs(y_(v) - y1 - (n - 1 - j) * w * 1.35 + p * s["ecart"]), s["hsem"] - 14 * k), "sangle", 1.6 * k)
    if genre in ("bottine", "enfiler") and oui(0.3):  # empiècement élastique
        yc, w, p, ht = 0.3 * L if haute else av - 12 * k, a.uniform(9, 17) * k, a.uniform(0.05, 0.3), a.uniform(28, 65) * k
        at.poser(lambda s, v: np.min([w - p * s["dcol"] - np.abs(y_(v) - yc), ht - s["dcol"], np.abs(s["ecart"]) - 12 * k], 0), "elastique")
    if oui({"basket": 0.45, "course": 0.4, "bottine": 0.45, "derby": 0.5, "bateau": 0.4}.get(genre, 0.2)):  # bande arrière ou tirant
        w, ht, c = a.uniform(5, 13) * k, a.uniform(30, 200) * k, a.uniform(0, 0.15)
        at.poser(lambda s, v: np.min([w + c * s["hsem"] - np.abs(s["ecart"]), 40 * k - y_(v), ht - s["dcol"]], 0), "bande_arriere" if ht > 60 * k else "tirant", e())
    if oui(0.3):  # liseré au ras de la semelle
        w = a.uniform(2.2, 4.0) * k
        at.poser(lambda s, v: w - s["dsem"], "lisere", 0.4 * k, lisse=3)


def semelles(at, a):
    """Détails de la semelle : cale de talon, pare-pierre, filet peint ou moulé."""
    m, k = at.m, at.k
    L = m["L"]
    if a.random() < 0.3:
        c, p = a.uniform(0.18, 0.42) * L, a.uniform(-1.2, 1.2)
        at.poser(lambda s, v: c + p * s["semelle"] - v[:, 1], "cale_talon", 0, (INTERCALAIRE,), lisse=3)
    if a.random() < 0.3:
        c, p = a.uniform(12, 34) * k, a.uniform(-0.8, 0.8)
        at.poser(lambda s, v: c + p * s["semelle"] - (L - v[:, 1]), "pare_pierre", 0.4 * k, (INTERCALAIRE,), lisse=3)
    if a.random() < 0.3:
        w, d = a.uniform(1.2, 2.6) * k, a.uniform(4, 12) * k
        at.poser(lambda s, v: w - np.abs(s["semelle"] - d), "filet", 0, (INTERCALAIRE,), lisse=2)


def interieur(at, ouverte):
    """Sépare la première de propreté (le fond) de la doublure (les parois)."""
    fond = at.nouvelle(at.m["p"]["zone"] == INTERIEUR, "doublure")
    at.poser(lambda s, v: np.minimum(at.m["n"][:, 2] - 0.6, 1.0 if ouverte else (0.45 * at.m["H"] + 10 - v[:, 2]) / 20), "premiere", 0, (INTERIEUR,), mini=1500, lisse=12)
    return fond


def gorge(at, l, a):
    """À partir des lacets : la languette dessous et la distance à la gorge, d'où part le garant."""
    m, k = at.m, at.k
    b = np.zeros(len(m["v"]), bool)
    b[m["f"][l].ravel()] = True
    d1 = distance(m, b, 40 * k)
    d2 = distance(m, d1 > 8 * k, 40 * k)
    s = m["s"]
    creux = d2 - 12.5 * k
    dessus = np.min([0.40 * m["demi"] - np.abs(s["ecart"]), 26 * k - s["dcol"], m["v"][:, 1] - m["avant"] + 28 * k, np.percentile(m["v"][m["f"][l]][..., 1], 45) - m["v"][:, 1]], 0)
    # bande tendue entre les bouts des lacets, rang par rang : elle tient même quand des lacets ont échappé à la détection
    c = m["v"][m["f"][l]].mean(1)
    ec, y = s["ecart"][m["f"][l]].mean(1), c[:, 1]
    q = np.floor((y - y.min()) / (7 * k)).astype(int)
    r = [(j, *np.percentile(ec[q == j], [4, 96])) for j in np.unique(q) if (q == j).sum() > 15]
    bande = np.full(len(m["v"]), -6.0 * k)
    if len(r) > 2:
        j, bg, bd = np.array(r).T
        yy = y.min() + (j + 0.5) * 7 * k
        bg, bd = gaussian_filter1d(np.minimum(bg, -4 * k), 1.5, mode="nearest"), gaussian_filter1d(np.maximum(bd, 4 * k), 1.5, mode="nearest")
        yv = m["v"][:, 1]
        bande = np.min([s["ecart"] - np.interp(yv, yy, bg) - 6 * k, np.interp(yv, yy, bd) - 6 * k - s["ecart"], yv - yy[0], np.percentile(y, 98) - 3 * k - yv, s["hsem"] - 22 * k], 0)
    m["s"]["_g"] = diffuser(voisinage(m), np.max([np.clip(x, -6 * k, 6 * k) for x in (creux, dessus, bande)], 0), 30)
    i = at.poser(lambda s, v: s["_g"], "languette", 0, mini=150, fixe=True)
    m = at.m
    m["s"].pop("_g")
    if i >= 0:  # les îlots enfermés entre les lacets et la languette sont de la languette
        p = m["p"]["piece"]
        g = np.isin(p, list(at.fixe))
        plein = garder_grandes(m, g, 2500 * k * k) | g
        p[plein & ~g & (m["p"]["zone"] == TIGE)] = i
        dans = np.zeros(len(m["v"]), bool)
        dans[m["f"][plein & (p >= 0) & (m["p"]["zone"] == TIGE)].ravel()] = True
        m["s"]["dgor"] = diffuser(voisinage(m), distance(m, dans), 20)


def courbes(m, phi, faces):
    """Lignes phi = 0 sur les faces choisies : liste de (points, normales, fermée)."""
    f = m["f"][faces]
    if not len(f):
        return []
    E, fe = aretes(f)
    a, b = phi[E[:, 0]], phi[E[:, 1]]
    c = (a > 0) != (b > 0)
    w = np.clip(a / np.where(c, a - b, 1), 0, 1)[:, None]
    P = (1 - w) * m["v"][E[:, 0]] + w * m["v"][E[:, 1]]
    N = (1 - w) * m["n"][E[:, 0]] + w * m["n"][E[:, 1]]
    k = c[fe]
    q = np.nonzero(k.sum(1) == 2)[0]
    if not len(q):
        return []
    seg = fe[q][k[q]].reshape(-1, 2)
    vois = {}
    for i, j in seg.tolist():
        vois.setdefault(i, []).append(j)
        vois.setdefault(j, []).append(i)
    vus, sortie = set(), []
    for d in [i for i in vois if len(vois[i]) == 1] + list(vois):
        if d in vus:
            continue
        ch, i = [d], d
        vus.add(d)
        while True:
            s = [j for j in vois[i] if j not in vus]
            if not s:
                break
            i = s[0]
            vus.add(i)
            ch.append(i)
        if len(ch) > 3:
            n = N[ch]
            sortie.append((P[ch], n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-9), len(vois[d]) == 2))
    return sortie


def jalons(c, pas, phase=0.5):
    """Points espacés de `pas` mm le long d'une courbe : position, normale, tangente."""
    P, N, _ = c
    P = gaussian_filter1d(P, 1.5, axis=0, mode="nearest")
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    q = np.arange(phase * pas, l[-1] - 0.3 * pas, pas)
    if not len(q):
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3))
    lire = lambda X, q: np.stack([np.interp(q, l, X[:, j]) for j in range(3)], 1)
    t = lire(P, np.minimum(q + 0.4 * pas, l[-1])) - lire(P, np.maximum(q - 0.4 * pas, 0))
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-9
    n = lire(N, q)
    n -= (n * t).sum(1, keepdims=True) * t
    return lire(P, q), n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-9), t


def tube(P, r, cotes=8, fermer=False, plat=1.0, N=None):
    """Tube le long de P [n,3], rayon r (nombre ou [n]), aplati le long de N si `plat` < 1. Rend v, f, n, uv par coin en mm."""
    n = len(P)
    t = np.roll(P, -1, 0) - np.roll(P, 1, 0) if fermer else np.gradient(P, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-9
    if N is None:
        N = np.zeros_like(P)
        x = np.cross(t[0], [0.3, 0.5, 0.8])
        for i in range(n):
            x = x - (x @ t[i]) * t[i]
            x = x / (np.linalg.norm(x) + 1e-9)
            N[i] = x
    N = N - (N * t).sum(1, keepdims=True) * t
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
    B = np.cross(t, N)
    a = np.arange(cotes) / cotes * 2 * np.pi
    r = np.broadcast_to(r, n)[:, None, None]
    d = plat * np.cos(a)[None, :, None] * N[:, None] + np.sin(a)[None, :, None] * B[:, None]
    v = (P[:, None] + r * d).reshape(-1, 3)
    nn = np.cos(a)[None, :, None] * N[:, None] / plat + np.sin(a)[None, :, None] * B[:, None]
    nn = (nn / np.linalg.norm(nn, axis=2, keepdims=True)).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n if fermer else n - 1), np.arange(cotes), indexing="ij")
    i, j = i.ravel(), j.ravel()
    i2, j2 = (i + 1) % n, (j + 1) % cotes
    q = lambda i, j: i * cotes + j
    f = np.concatenate([np.stack([q(i, j), q(i2, j), q(i2, j2)], 1), np.stack([q(i, j), q(i2, j2), q(i, j2)], 1)])
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    l = np.r_[l, l[-1] + np.linalg.norm(P[0] - P[-1])]
    q3 = v.reshape(n, cotes, 3)
    c = np.r_[0, np.cumsum(np.median(np.linalg.norm(np.roll(q3, -1, 1) - q3, axis=2), 0))]  # tour développé
    R = float(c[-1]) / cotes
    p = lambda i, j: np.stack([l[i], c[j]], 1)
    uv = np.concatenate([np.stack([p(i, j), p(i + 1, j), p(i + 1, j + 1)], 1), np.stack([p(i, j), p(i + 1, j + 1), p(i, j + 1)], 1)])
    if not fermer:  # bouts fermés en pointe
        k = len(v)
        v = np.concatenate([v, P[:1] - 0.3 * r[0, 0] * t[:1], P[-1:] + 0.3 * r[-1, 0] * t[-1:]])
        nn = np.concatenate([nn, -t[:1], t[-1:]])
        j = np.arange(cotes)
        g = np.concatenate([np.stack([np.full(cotes, k), j, (j + 1) % cotes], 1), np.stack([np.full(cotes, k + 1), q(n - 1, (j + 1) % cotes), q(n - 1, j)], 1)])
        f = np.concatenate([f, g])
        e = np.stack([np.zeros((cotes, 2)), np.stack([np.cos(a), np.sin(a)], 1) * R, np.stack([np.cos(a + a[1]), np.sin(a + a[1])], 1) * R], 1)
        uv = np.concatenate([uv, e, e])
    x = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    if (x * nn[f].mean(1)).sum() < 0:
        f, uv = f[:, ::-1], uv[:, ::-1]
    return v, f, nn, uv


def coutures(m, faces, retrait, pas, r, a, double=0.0):
    """Points de piqûre en relief, parallèles au bord des pièces : petits fuseaux de fil. Rend une liste de morceaux de maillage."""
    P, N, T = [], [], []
    for d in (retrait, retrait + double) if double else (retrait,):
        for c in courbes(m, m["s"]["_couture"] - d, faces):
            p, n, t = jalons(c, pas, a.random())
            if len(p) > 2:
                P.append(p), N.append(n), T.append(t)
    if not P:
        return []
    n = min(1800, max(0, (385_000 - len(m["f"])) // 60))
    P, N, T = np.concatenate(P)[:n], np.concatenate(N)[:n], np.concatenate(T)[:n]
    x = np.array([-0.5, -0.38, 0.0, 0.38, 0.5]) * 0.74 * pas
    h = np.array([-0.35, 0.25, 0.55, 0.25, -0.35]) * r
    g = np.stack([x, np.zeros(5), h], 1)
    v0, f0, n0, uv0 = tube(g, np.array([0.35, 0.9, 1.0, 0.9, 0.35]) * r, 6, N=np.tile([[0, 0, 1.0]], (5, 1)))
    R = np.stack([T, np.cross(N, T), N], 1)  # [k,3,3]
    k = len(P)
    v = np.einsum("ij,kjl->kil", v0, R) + P[:, None]
    n = np.einsum("ij,kjl->kil", n0, R)
    f = (f0[None] + np.arange(k)[:, None, None] * len(v0)).reshape(-1, 3)
    return [(v.reshape(-1, 3), f, n.reshape(-1, 3), np.tile(uv0, (k, 1, 1)))]


def anneaux(P, N, R, r):
    """Oeillets : tores posés à plat sur la surface."""
    sortie = []
    for p, n in zip(P, N):
        t = np.cross(n, [0.2, 0.9, 0.1])
        t /= np.linalg.norm(t)
        b = np.cross(n, t)
        a = np.arange(20) / 20 * 2 * np.pi
        c = p + 0.25 * r * n + R * (np.cos(a)[:, None] * t + np.sin(a)[:, None] * b)
        sortie.append(tube(c, r, 8, True, 0.8, np.tile(n, (20, 1))))
    return sortie


def percer(at, P, r, porteur, prof=1.0, nom="perforations"):
    """Petits trous ronds : raffine le maillage autour des points, coupe les cercles, enfonce le fond."""
    if not len(P):
        return
    A = cKDTree(P)
    for lmax in (0.9 * r, 0.6 * r, 0.6 * r):
        E, fe = aretes(at.m["f"])
        v = at.m["v"]
        l = np.linalg.norm(v[E[:, 0]] - v[E[:, 1]], axis=1)
        d = A.query(v)[0]
        at.m = fendre(at.m, (np.minimum(d[E[:, 0]], d[E[:, 1]]) < r + l) & (l > lmax), None, E, fe)
    zone = np.unique(at.m["p"]["zone"][at.m["p"]["piece"] == porteur])
    q = at.poser(lambda s, v: r - A.query(v)[0], nom, 0, tuple(zone), (porteur,), mini=0.5, lisse=0)
    if q >= 0:
        at.porteur[q] = porteur
        at.niveau[q] = at.niveau[porteur] - prof


def assembler(at, a, echelle, piqures=True):
    """Nettoie, met en relief, ajoute coutures et oeillets, et rend le dictionnaire de `chaussure`."""
    m, k = at.m, at.k
    e = m["p"]["piece"]
    trous = np.isin(e, [i for i, n in enumerate(at.noms) if n == "perforations"])
    net = nettoyer(m, np.where(trous, np.array(at.porteur)[e], e), 25 * k * k)
    tot = np.bincount(net, aires(m), len(at.noms))
    for i in np.nonzero((tot < 70 * k * k) & (tot > 0) & ~np.isin(np.arange(len(at.noms)), list(at.fixe)))[0]:  # pièce trop petite : sa plus longue voisine l'absorbe
        q, r, l = voisines(m, net)
        o = [(w, y if x == i else x) for x, y, w in zip(q, r, l) if i in (x, y)]
        if o:
            net[net == i] = max(o)[1]
    m["p"]["piece"] = np.where(trous & np.isin(np.array(at.porteur)[e], np.unique(net)), e, net)
    A = aires(m)
    bon = A > 1e-4
    m = {**m, "f": m["f"][bon], "uv": m["uv"][bon], "p": {c: x[bon] for c, x in m["p"].items()}}
    e = m["p"]["piece"]
    niv = np.array(at.niveau) * 1.0
    if (niv != 0).any():  # maille plus fine le long des bords en relief, sinon la marche d'épaisseur fait des dents de scie
        for _ in range(2):
            E, fe = aretes(m["f"])
            b, lo, hi = bords(m, e)
            b &= niv[np.minimum(lo, len(niv) - 1)] != niv[hi]
            q = m["v"][b]
            if not len(q):
                break
            pres = cKDTree(q).query(m["v"], distance_upper_bound=1.3 * k)[0] < 1.3 * k
            long = np.linalg.norm(m["v"][E[:, 0]] - m["v"][E[:, 1]], axis=1) > 0.8 * k
            if len(m["f"]) + 2 * (long & pres[E].any(1)).sum() > 330_000:
                break
            m = fendre(m, long & pres[E].any(1), None, E, fe)
            e = m["p"]["piece"]
    # distance euclidienne au bord de pièce, mesurée sur des points serrés de la frontière
    E, fe = aretes(m["f"])
    lo, hi = np.full(len(E), 1 << 30), np.full(len(E), -1)
    np.minimum.at(lo, fe.ravel(), np.repeat(e, 3))
    np.maximum.at(hi, fe.ravel(), np.repeat(e, 3))
    b = np.nonzero(lo < hi)[0]
    per = [i for i, x in enumerate(at.noms) if x == "perforations"]
    v, S = m["v"], len(m["v"])
    if len(b):
        w = np.array([0.0, 0.33, 0.67])
        q = ((1 - w)[None, :, None] * v[E[b, 0]][:, None] + w[None, :, None] * v[E[b, 1]][:, None]).reshape(-1, 3)
        d, i = cKDTree(q).query(v, distance_upper_bound=60 * k)
        loin = ~np.isfinite(d)
        d[loin] = 60 * k
        bas = np.minimum(niv[lo[b]], niv[hi[b]])[np.where(loin, 0, i) // 3]
        np.minimum.at(bas_v := np.full(S, 1e9), m["f"].ravel(), np.repeat(niv[e], 3))  # au bord, la plus basse des pièces
        h = np.where(bas < bas_v, bas + (bas_v - bas) * _marche(d, 0, 0.9 * k), bas_v)
        o = ~(np.isin(lo[b], per) | np.isin(hi[b], per))
        m["s"]["_couture"] = cKDTree(q.reshape(-1, 3, 3)[o].reshape(-1, 3)).query(v, distance_upper_bound=9 * k)[0].clip(0, 9 * k) if o.any() else np.full(S, 9 * k)
        n0 = normales(v, m["f"])
        m["v"] = v + h[:, None] * m["n"]
        n = m["n"] + normales(m["v"], m["f"]) - n0
        m["n"] = n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-9)
        m["s"]["bord"] = np.minimum(d, np.maximum(m["s"]["dsem"], 0)) if "langue" in m["p"] else d  # semelle et tige procédurales se touchent sans être soudées
    else:
        m["s"]["bord"] = np.full(S, 60 * k)
    morceaux, noms, porteur = [], list(at.noms), list(at.porteur)
    if piqures:
        hautes = np.array([n > 0.25 * k and nom not in ("tpu_soude", "lisere", "filet", "pare_pierre", "cale_talon", "perforations", "logo") for n, nom in zip(at.niveau, noms)] + [False])
        pas = a.uniform(2.2, 3.6) * k
        c = coutures(m, hautes[e], a.uniform(1.8, 2.8) * k, pas, a.uniform(0.28, 0.42) * k, a, a.uniform(1.6, 2.4) * k if a.random() < 0.3 else 0) if hautes.any() else []
        if c:
            morceaux.append((c, "piqures"))
    if getattr(at, "oeillets", None) is not None and len(at.oeillets[0]):
        P, N = at.oeillets[:2]
        ut = np.unique(m["f"][m["p"]["zone"] == TIGE])
        ut = ut[(np.linalg.norm(m["n"][ut], axis=1) > 0.5) & (cKDTree(P).query(m["v"][ut], distance_upper_bound=9 * k)[0] < 9 * k)]
        q = cKDTree(np.c_[m["v"][ut], 3 * m["n"][ut]]).query(np.c_[P, 3 * N])[1]
        j = ut[q]
        morceaux.append((anneaux(m["v"][j], m["n"][j], a.uniform(2.3, 3.2) * k, a.uniform(0.55, 0.9) * k), "oeillets"))
    for x, nom in getattr(at, "plus", []):
        morceaux.append((x, nom))
    V, F, N, U, Q, B = [m["v"]], [m["f"]], [m["n"]], [m["uv"]], [e], [m["s"]["bord"][m["f"]].mean(1)]
    C = [m["s"]["rvb"][m["f"]].mean(1)] if "rvb" in m["s"] else [np.full((len(e), 3), 0.5)]
    base_v = S
    for liste, nom in morceaux:
        for v1, f1, n1, u1 in liste:
            V.append(v1), F.append(f1 + base_v), N.append(n1), U.append(u1)
            Q.append(np.full(len(f1), len(noms))), B.append(np.full(len(f1), 0.5 * k)), C.append(np.full((len(f1), 3), 0.5))
            base_v += len(v1)
        noms.append(nom)
        porteur.append(-1)
    v, f, n, u, e, b, c = (np.concatenate(x) for x in (V, F, N, U, Q, B, C))
    garde, e = np.unique(e, return_inverse=True)
    num = {int(g): i for i, g in enumerate(garde)}
    ut = np.unique(f)
    i = np.full(len(v), -1)
    i[ut] = np.arange(len(ut))
    r = echelle / m["L"]
    return {"v": (v[ut] * r).astype(np.float32), "f": i[f].astype(np.int32), "n": n[ut].astype(np.float32), "piece": e.astype(np.int32),
            "noms": [noms[g] for g in garde], "porteur": [num.get(porteur[g], -1) for g in garde], "uv": (u * r).reshape(-1, 2).astype(np.float32),
            "bord": (b * r).astype(np.float32), "couleur": np.clip(c, 0, 1).astype(np.float32)}


def nommer(m, e, genre):
    """Rôle plausible de chaque région d'un découpage par couleur, d'après sa place et sa forme. Rend {étiquette: rôle}."""
    A, k, L, s = aires(m), m["L"] / 290, m["L"], m["s"]
    c = m["v"][m["f"]].mean(1)
    g = lambda x: s[x][m["f"]].mean(1)
    dcol, dsem, ec = g("dcol"), g("dsem"), g("ecart")
    tot = A[e >= 0].sum()
    r = {}
    for j in np.unique(e[e >= 0]):
        q = e == j
        w = A[q] / A[q].sum()
        y, dc, ds, a = (c[q, 1] * w).sum() / L, (dcol[q] * w).sum() / k, (dsem[q] * w).sum() / k, A[q].sum()
        part, x = a / tot, np.abs((ec[q] * w).sum()) / k
        if part > 0.33:
            r[j] = "empeigne"
        elif y > 0.8 and part > 0.02:
            r[j] = "embout"
        elif dc < 9 and part < 0.15:
            r[j] = "col"
        elif y < 0.16:
            r[j] = "contrefort" if part > 0.02 else "tirant"
        elif ds < 9 and part < 0.12:
            r[j] = "garde_boue" if part > 0.02 else "lisere"
        elif x < 13 and y * L > m["avant"] - 25 * k and part < 0.12:
            r[j] = "languette"
        elif part < 0.05:
            r[j] = "logo" if part < 0.02 else "bandes"
        else:
            r[j] = "quartier"
    return r


# --- chaussures entièrement procédurales

SORTES = {  # hauteur du col à l'arrière et à l'avant, avancée du col, longueur de gorge (part de L), talon (mm pour L = 290), semelle à l'avant, genre de panneaux
    "tennis": ((58, 78), (72, 92), (0.50, 0.58), (0.10, 0.20), (0, 8), (16, 30), "basket"),
    "running": ((60, 82), (72, 95), (0.48, 0.56), (0.12, 0.22), (4, 14), (18, 38), "course"),
    "montante": ((105, 150), (110, 160), (0.36, 0.44), (0.22, 0.34), (0, 8), (18, 34), "basket"),
    "derby": ((55, 68), (62, 80), (0.50, 0.56), (0.08, 0.15), (14, 26), (8, 14), "derby"),
    "mocassin": ((50, 62), (52, 70), (0.58, 0.68), (0, 0), (6, 20), (8, 16), "enfiler"),
    "bateau": ((48, 60), (55, 70), (0.56, 0.62), (0.03, 0.07), (4, 10), (12, 20), "bateau"),
    "bottine": ((110, 160), (115, 170), (0.36, 0.42), (0.18, 0.32), (12, 45), (8, 22), "bottine"),
    "botte": ((200, 330), (205, 340), (0.38, 0.44), (0, 0), (10, 40), (8, 26), "bottine"),
    "ballerine": ((42, 55), (18, 28), (0.72, 0.80), (0, 0), (2, 60), (4, 9), "ballerine"),
    "sandale": ((60, 80), (62, 78), (0.50, 0.58), (0, 0), (0, 40), (10, 34), "sandale"),
}


def _spline(P, n, ferme=False):
    from scipy.interpolate import CubicSpline, PchipInterpolator
    P = np.asarray(P, float)
    if ferme:
        P = np.concatenate([P, P[:1]])
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1) ** 0.7)]
    c = CubicSpline(l, P, bc_type="periodic") if ferme else PchipInterpolator(l, P)
    Q = c(np.linspace(0, l[-1], 3000))
    return reprendre(Q, n)


def reprendre(Q, n):
    """Même courbe, n points à pas constant."""
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    q = np.linspace(0, l[-1], n)
    return np.stack([np.interp(q, l, Q[:, j]) for j in range(Q.shape[1])], 1)


def grille(P, tour=False, retourner=False):
    """Triangles d'une grille de points [a,b,3], avec les indices plats."""
    a, b = P.shape[:2]
    i, j = np.meshgrid(np.arange(a - 1), np.arange(b if tour else b - 1), indexing="ij")
    i, j, j2 = i.ravel(), j.ravel(), (j.ravel() + 1) % b
    p, q, r, s = i * b + j, (i + 1) * b + j, (i + 1) * b + j2, i * b + j2
    f = np.concatenate([np.stack([p, q, r], 1), np.stack([p, r, s], 1)])
    return f[:, ::-1] if retourner else f


def deplier(V, F, U, tours=40):
    """Dépliage au plus rigide (ARAP) d'une surface à bord, depuis une première mise à plat U [n,2]. Rend les coordonnées en mm."""
    from scipy.sparse.linalg import factorized
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    x = b - a
    lx = np.linalg.norm(x, axis=1) + 1e-9
    x /= lx[:, None]
    n = np.cross(x, c - a)
    dn = np.linalg.norm(n, axis=1)
    bon = dn > 1e-3
    F, a, b, c, x, lx, n = F[bon], a[bon], b[bon], c[bon], x[bon], lx[bon], n[bon] / dn[bon, None]
    y = np.cross(n, x)
    L = np.stack([np.zeros((len(F), 2)), np.stack([lx, np.zeros(len(F))], 1), np.stack([((c - a) * x).sum(1), ((c - a) * y).sum(1)], 1)], 1)
    cot = []
    for k in range(3):
        u, w = L[:, (k + 1) % 3] - L[:, k], L[:, (k + 2) % 3] - L[:, k]
        cot.append(np.clip((u * w).sum(1) / (np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) + 1e-9), 0.05, 20))
    i = np.concatenate([F[:, 1], F[:, 2], F[:, 0]])
    j = np.concatenate([F[:, 2], F[:, 0], F[:, 1]])
    w = np.concatenate(cot)
    dl = np.concatenate([L[:, 1] - L[:, 2], L[:, 2] - L[:, 0], L[:, 0] - L[:, 1]])
    S = len(V)
    A = sp.coo_matrix((np.r_[w, w, -w, -w], (np.r_[i, j, i, j], np.r_[i, j, j, i])), (S, S)).tocsc() + 1e-6 * sp.eye(S, format="csc")
    res = factorized(A)
    aire = lambda U: ((U[F[:, 1]] - U[F[:, 0]])[:, 0] * (U[F[:, 2]] - U[F[:, 0]])[:, 1] - (U[F[:, 1]] - U[F[:, 0]])[:, 1] * (U[F[:, 2]] - U[F[:, 0]])[:, 0]).sum()
    if aire(U) < 0:
        U = U * [-1, 1]
    for _ in range(tours):
        d = U[i] - U[j]
        M = np.einsum("n,na,nb->nab", w, d, dl).reshape(3, -1, 2, 2).sum(0)
        t = np.arctan2(M[:, 1, 0] - M[:, 0, 1], M[:, 0, 0] + M[:, 1, 1])
        R = np.stack([np.stack([np.cos(t), -np.sin(t)], 1), np.stack([np.sin(t), np.cos(t)], 1)], 1)
        r = np.einsum("n,nab,nb->na", w, np.tile(R, (3, 1, 1)), dl)
        B = np.stack([np.bincount(i, r[:, q], S) - np.bincount(j, r[:, q], S) for q in range(2)], 1) + 1e-6 * U
        U = np.stack([res(B[:, 0]), res(B[:, 1])], 1)
    return U


def forme(a, sorte=None):
    """Chaussure inventée : empreinte, ligne de crête et col tirés au hasard, tige tendue entre l'empreinte et la crête, semelle, doublure, languette et lacets.
    Rend (maillage prêt à découper, morceaux ajoutés, genre de panneaux)."""
    from scipy.ndimage import map_coordinates
    sorte = sorte or str(a.choice(list(SORTES), p=[0.2, 0.2, 0.13, 0.09, 0.07, 0.05, 0.1, 0.05, 0.05, 0.06]))
    har, hav, avc, gor, tal, sem, genre = SORTES[sorte]
    u = a.uniform
    L, har, hav, avc, gor, tal, sem = 290.0, u(*har), u(*hav), u(*avc) * 290, u(*gor) * 290, u(*tal), u(*sem)
    sport = genre in ("basket", "course")
    # empreinte : contour fermé, du milieu du talon vers la pointe par le côté extérieur (x > 0), puis retour
    lt, pt = u(0.92, 1.1), u(0.6, 1.35) if not sport else u(0.85, 1.2)  # largeur, rondeur de la pointe
    c = np.array([(0, 0), (0.072, 0.018), (0.108, 0.07), (0.117, 0.16), (0.112, 0.34), (0.142, 0.55), (0.158, 0.70), (0.128 * (0.6 + 0.4 * pt), 0.875), (0.068 * pt, 0.97), (-0.012, 1.0),
                  (-0.085 * pt, 0.965), (-0.128 * (0.6 + 0.4 * pt), 0.86), (-0.142, 0.71), (-0.115, 0.55), (-0.086, 0.38), (-0.104, 0.16), (-0.1, 0.07), (-0.068, 0.018)])
    c = _spline(c * [L * lt, L], 1500, True)
    ip = int(c[:, 1].argmax())
    N, T = 200, 64
    moit = [reprendre(c[:ip + 1], N), reprendre(np.concatenate([c[ip:], c[:1]])[::-1], N)]
    # hauteur du dessus de semelle : talon, avant, relevé de pointe
    rel = u(3, 14)
    hb = lambda y: sem + tal * (1 - _marche(y / L, 0.22, 0.66)) + rel * _marche(y / L, 0.72, 1.0) ** 1.5
    # crête, de l'avant du col à la pointe
    zc, hp = hav + sem + tal * 0.4, u(34, 50) if sorte != "ballerine" else u(26, 36)
    ped = 0.70 * L
    zp = hb(ped) + hp * u(1.0, 1.2) + 4
    pts = [(avc, zc)]
    if zc > 125:  # tige haute : le devant descend presque droit jusqu'au cou-de-pied
        pts += [(avc + 2, 0.55 * zc + 45), (avc + 22, 92 + 0.3 * tal)]
    if avc < 0.62 * L:
        pts.append((max(avc + 32, 0.62 * L), min(zp + 12, zc - 6)))
    pts += [(max(0.76 * L, avc + 14), hb(0.76 * L) + hp * 0.97), (0.89 * L, hb(0.89 * L) + hp * u(0.72, 0.86)), (0.965 * L, hb(0.965 * L) + hp * 0.5), (0.995 * L, hb(L) + hp * 0.2), (L * 0.999, hb(L))]
    crete = _spline(pts, 2000)
    xc = lambda y: np.interp(y / L, [0, 0.5, 0.75, 1], [0, 0.004 * L, -0.002 * L, -0.012 * L])
    pc = (avc + 0.06 * L) / L  # part de l'empreinte qui monte au col
    grilles, bas_g, ouvre = [], [], u(0.55, 0.78) if sorte != "ballerine" else 0.97
    if sorte == "botte":
        ouvre = u(0.8, 1.1)
    creux = u(4, 14)
    for g, e in zip((1, -1), moit):
        l = np.linspace(0, 1, N)
        ic = np.searchsorted(e[:, 1], pc * L) / N
        # col : demi-ovale de l'arrière vers l'avant
        w = np.clip(l / ic, 0, 1)
        ang = np.pi * w ** 1.05
        wc = 0.105 * L * lt * ouvre
        rx = np.sin(ang) ** (0.8 if sorte != "ballerine" else 0.6) * wc
        yc = 4 + (avc - 4) * (1 - np.cos(ang)) / 2
        zc_ = har + sem + tal + (zc - har - sem - tal) * w ** 1.5 - creux * np.sin(np.pi * w) ** 2
        col = np.stack([xc(yc) + g * rx, yc, zc_], 1)
        r = reprendre(np.c_[xc(crete[:, 0]), crete], 1500)
        q = np.clip((l - ic) / (1 - ic), 0, 1)
        k = q * 1499
        haut = np.where((l <= ic)[:, None], col, np.stack([np.interp(k, np.arange(1500), r[:, j]) for j in range(3)], 1))
        d = np.gradient(e, axis=0)
        nor = np.stack([d[:, 1], -d[:, 0]], 1) * g
        nor /= np.linalg.norm(nor, axis=1, keepdims=True)
        B = np.c_[e - nor * 1.0, hb(e[:, 1])]
        D = np.linalg.norm(haut - B, axis=1)[:, None]
        be = np.radians(10 + 14 * _marche(l, 0.3, 0.7))[:, None]
        t0 = np.concatenate([np.sin(be) * nor, np.cos(be)], 1)
        vers = _marche(l, ic - 0.02, ic + 0.10)[:, None]
        dedans = B - haut
        dedans /= np.linalg.norm(dedans, axis=1, keepdims=True) + 1e-9
        lar = np.stack([np.full(N, g * 1.0), np.zeros(N), np.zeros(N)], 1)
        t1 = (1 - vers) * dedans + vers * lar
        t1 /= np.linalg.norm(t1, axis=1, keepdims=True) + 1e-9
        demi = np.abs(B[:, 0] - haut[:, 0])[:, None]
        t = np.linspace(0, 1, 160)[None, :, None]
        c1, c2 = B + 0.42 * np.minimum(D, 90) * t0, haut + ((1 - vers) * 0.33 * D + vers * np.minimum(0.62 * demi, D)) * t1
        c1, c2 = (gaussian_filter1d(c, 5, axis=0, mode="nearest") for c in (c1, c2))  # sinon la surface se replie là où le col rejoint la crête
        X = (1 - t) ** 3 * B[:, None] + 3 * (1 - t) ** 2 * t * c1[:, None] + 3 * (1 - t) * t**2 * c2[:, None] + t**3 * haut[:, None]
        if zc > 125:  # cheville plus fine
            X[..., 0] -= xc(X[..., 1])
            X[..., 0] *= 1 - u(0.08, 0.2) * np.exp(-(((X[..., 2] - 95 - tal) / 38) ** 2)) * (X[..., 1] < 0.62 * L)
            X[..., 0] += xc(X[..., 1])
        G = np.stack([reprendre(X[i], T) for i in range(N)])
        G[..., 0] = np.where((np.arange(T) == T - 1)[None] & (l > ic)[:, None], xc(G[..., 1]), G[..., 0])
        G[0, :, 0] = 0
        grilles.append(G)
        bas_g.append(e)
    # tige : deux demi-grilles soudées sur la crête et au talon, mises à plat ensemble (couture au talon)
    V = np.concatenate([G.reshape(-1, 3) for G in grilles])
    F = np.concatenate([grille(grilles[0], retourner=False), grille(grilles[1], retourner=True) + N * T])
    # plis et bosses douces
    bruit = sum(u(0.1, 0.5) * np.sin(V @ (a.normal(size=3) / u(6, 26)) + u(0, 6)) for _ in range(5)) * u(0.2, 1.0)
    pli = u(0, 0.9) * np.sin(V[:, 1] / u(2.2, 4.0) + V[:, 0] / 20) * np.exp(-(((V[:, 1] - 0.72 * L) / 16) ** 2)) * _marche(V[:, 2], hb(0.72 * L) + 15, hb(0.72 * L) + 35)
    ser = np.arange(0, N, 5) if (N - 1) % 5 == 0 else np.unique(np.r_[np.arange(0, N, 5), N - 1])
    sert = np.unique(np.r_[np.arange(0, T, 4), T - 1])
    gu = []
    Vc, Uc = [], []
    for g, G in zip((1, -1), grilles):
        P = G[np.ix_(ser, sert)]
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P[:, 0], axis=0), axis=1))]
        h = np.concatenate([np.zeros((len(ser), 1)), np.cumsum(np.linalg.norm(np.diff(P, axis=1), axis=2), 1)], 1)
        Vc.append(P.reshape(-1, 3))
        Uc.append(np.stack([np.broadcast_to(s[:, None], h.shape), g * (h[:, -1:] - h + 0.15 * (s[-1] - s[:, None]) * (P[:, -1:, 1] < avc))], 2).reshape(-1, 2))
        gu.append(grille(P, retourner=g < 0))
    nc = len(Vc[0])
    Vc, Uc, Fc = np.concatenate(Vc), np.concatenate(Uc), np.concatenate([gu[0], gu[1] + nc])
    pareil = np.arange(2 * nc)
    bout = (np.arange(len(ser)) * len(sert) + len(sert) - 1)
    joint = bout[grilles[0][ser, -1, 1] > avc + 1]
    pareil[joint + nc] = joint
    dernier = np.arange((len(ser) - 1) * len(sert), len(ser) * len(sert))
    pareil[dernier] = dernier[-1]
    pareil[dernier + nc] = dernier[-1]
    ut, inv = np.unique(pareil, return_inverse=True)
    Fc = inv[Fc]
    Fc = Fc[(Fc[:, 0] != Fc[:, 1]) & (Fc[:, 1] != Fc[:, 2]) & (Fc[:, 0] != Fc[:, 2])]
    Uc = deplier(Vc[ut], Fc, Uc[ut])[inv].reshape(2, len(ser), len(sert), 2)
    ii, jj = np.meshgrid(np.interp(np.arange(N), ser, np.arange(len(ser))), np.interp(np.arange(T), sert, np.arange(len(sert))), indexing="ij")
    UV = np.concatenate([np.stack([map_coordinates(Uc[g, ..., q], [ii, jj], order=1) for q in range(2)], 2).reshape(-1, 2) for g in range(2)])
    # soudure exacte de la crête, du talon et de la pointe
    soude = np.arange(2 * N * T)
    r = np.arange(N) * T + T - 1
    r = r[grilles[0][:, -1, 1] > avc + 1]
    soude[r + N * T] = r
    soude[np.arange(T) + N * T] = np.arange(T)
    p = np.arange((N - 1) * T, N * T)
    soude[p] = soude[p + N * T] = p[-1]
    uvf = UV[F]
    F = soude[F]
    bon = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    F, uvf = F[bon], uvf[bon]
    n = normales(V, F)
    V = V + ((bruit + pli) * np.minimum(1, (V[:, 2] - hb(V[:, 1])) / 10))[:, None] * n
    n = normales(V, F)
    m = {"v": V, "n": n, "f": F, "uv": uvf, "s": {"ligne": np.tile(np.tile(np.arange(T), N), 2) / (T - 1.0)}, "p": {}}
    # gorge ou découpe en brides : on enlève de la matière
    ec = lambda v: v[:, 0] - xc(v[:, 1])
    larg = u(9, 15)
    if gor > 5:
        o = _onde(a, 1.5)
        ferme = u(0.6, 1.0)

        def trou(v):
            av = v[:, 1] - avc
            w_ = larg * (1 - (1 - ferme) * _marche(av, 0, gor))
            fin = gor - av - 0.5 * np.abs(ec(v)) ** 2 / larg
            return np.minimum(np.minimum(w_ + o(v[:, 1] / L) - np.abs(ec(v)), fin), np.where(v[:, 1] > avc - 25, 1, -1) * 50)
        m, q = couper(m, trou(m["v"]))
        q &= m["n"][m["f"][:, 0], 2] > -0.2
        m = {**m, "f": m["f"][~q], "uv": m["uv"][~q], "p": {}}
    if sorte == "sandale":
        nb, ph = a.integers(1, 5), []
        y0, y1 = avc + 4, 0.90 * L  # derrière, le dessus est ouvert : une bride y pendrait dans le vide
        for j in range(nb):
            y, w, pe = y0 + (y1 - y0) * (j + 0.5 + u(-0.2, 0.2)) / nb, u(7, 0.36 * (y1 - y0) / nb + 5), u(-0.6, 0.6)
            ph.append(lambda v, y=y, w=w, pe=pe: np.minimum(w - np.abs(v[:, 1] - y - pe * ec(v)), v[:, 1] - avc - 1))
        if a.random() < 0.45:  # entre-doigt
            l_, yl = u(5, 9), u(0.82, 0.88) * L
            ph.append(lambda v: np.min([l_ - np.abs(ec(v) + 6), v[:, 1] - avc - 1, yl - v[:, 1]], 0))
        if a.random() < 0.6:  # bride de talon
            z, lz = u(38, 52) + sem + tal, u(6, 11)
            ph.append(lambda v: np.min([lz - np.abs(v[:, 2] - z - 0.12 * v[:, 1]), 0.5 * L - v[:, 1]], 0))
            ph.append(lambda v: np.min([9 - np.abs(v[:, 1] - 0.42 * L - 0.2 * (v[:, 2] - z)), z + 0.05 * L + 10 - v[:, 2]], 0))
        m, q = couper(m, np.max([p(m["v"]) for p in ph], 0))
        m = {**m, "f": m["f"][q], "uv": m["uv"][q], "p": {}}
        q = garder_grandes(m, np.ones(len(m["f"]), bool), 400)
        m = {**m, "f": m["f"][q], "uv": m["uv"][q]}
    ut, inv = np.unique(m["f"], return_inverse=True)
    m = {**m, "v": m["v"][ut], "n": m["n"][ut], "f": inv.reshape(-1, 3), "s": {q: x[ut] for q, x in m["s"].items()}}
    # doublure : copie rentrée, reliée par un ourlet arrondi sur tous les bords libres sauf la ligne de semelle
    S = len(m["v"])
    E, fe = aretes(m["f"])
    nb = np.bincount(fe.ravel(), minlength=len(E))
    libre = np.nonzero(nb == 1)[0]
    demi_ = np.concatenate([m["f"][:, [0, 1]], m["f"][:, [1, 2]], m["f"][:, [2, 0]]])  # sens de parcours des arêtes de bord
    sens = {(min(p, q), max(p, q)): (p, q) for p, q in demi_[np.isin(fe.T.ravel(), libre)].tolist()}
    bd = np.array([sens[tuple(x)] for x in E[libre].tolist()])
    bas = m["s"]["ligne"][bd].max(1) < 0.02
    b_sem, b_col = np.zeros(S, bool), np.zeros(S, bool)
    b_sem[bd[bas]] = True
    bd = bd[~bas]
    b_col[bd] = True
    dcol = distance(m, b_col) if b_col.any() else np.full(S, 200.0)
    mousse, ep = (u(2.5, 7) if sport or sorte == "bottine" else u(0, 2)), u(1.4, 2.4)
    epais = ep + mousse * _marche(-dcol, -16, -3) * _marche(-m["v"][:, 1], -avc - 8, -avc + 20) * (1 - 0.7 * _marche(-dcol, -3, 0))
    vi = m["v"] - epais[:, None] * m["n"]
    pt_, qt = bd[:, 0], bd[:, 1]
    dehors = np.zeros((S, 3))  # direction qui sort du bord, dans le plan de la surface
    x = np.cross(m["v"][qt] - m["v"][pt_], m["n"][pt_])
    np.add.at(dehors, pt_, x), np.add.at(dehors, qt, x)
    dehors /= np.linalg.norm(dehors, axis=1, keepdims=True) + 1e-9
    k1, k2 = 2 * S, 3 * S
    r1 = m["v"] - 0.25 * epais[:, None] * m["n"] + 0.38 * epais[:, None] * dehors
    r2 = m["v"] - 0.75 * epais[:, None] * m["n"] + 0.38 * epais[:, None] * dehors
    lb = np.linalg.norm(m["v"][qt] - m["v"][pt_], axis=1)
    rubans, uvr, zr = [], [], []
    for (h0, h1, z_) in ((0, k1, TIGE), (k1, k2, INTERIEUR), (k2, S, INTERIEUR)):
        rubans += [np.stack([qt + h0, pt_ + h0, pt_ + h1], 1), np.stack([qt + h0, pt_ + h1, qt + h1], 1)]
        y0 = m["v"][pt_, 1]
        uvr += [np.stack([np.stack([y0 + lb, 0 * lb], 1), np.stack([y0, 0 * lb], 1), np.stack([y0, 0 * lb + 0.8], 1)], 1), np.stack([np.stack([y0 + lb, 0 * lb], 1), np.stack([y0, 0 * lb + 0.8], 1), np.stack([y0 + lb, 0 * lb + 0.8], 1)], 1)]
        zr += [np.full(2 * len(bd), z_)]
    v = np.concatenate([m["v"], vi, r1, r2])
    x = np.concatenate(rubans[2:4])  # le milieu de l'ourlet doit regarder dehors
    if (np.cross(v[x[:, 1]] - v[x[:, 0]], v[x[:, 2]] - v[x[:, 0]]) * np.tile(dehors[pt_], (2, 1))).sum() < 0:
        rubans, uvr = [x[:, ::-1] for x in rubans], [x[:, ::-1] for x in uvr]
    nt = len(m["f"])
    f = np.concatenate([m["f"], m["f"][:, ::-1] + S] + rubans)
    uv = np.concatenate([m["uv"], m["uv"][:, ::-1]] + uvr)
    zone = np.concatenate([np.full(nt, TIGE), np.full(nt, INTERIEUR)] + zr)
    # semelle : anneaux empilés autour de l'empreinte, dessous à crampons, dessus plat
    cot = np.concatenate([bas_g[0], bas_g[1][-2:0:-1]])
    M = len(cot)
    d = np.roll(cot, -1, 0) - np.roll(cot, 1, 0)
    nor = np.stack([d[:, 1], -d[:, 0]], 1) / np.linalg.norm(d, axis=1, keepdims=True)
    nor = gaussian_filter1d(nor, 3, axis=0, mode="wrap")
    y = cot[:, 1]
    talonne = tal > 11 and not sport
    brc = u(0.24, 0.32) * L
    fond_ = lambda y: (np.where(talonne, 1, 0) * np.maximum(hb(y) - (sem * 0.75 + 1.5), 0) * _marche(y, brc - 1.5, brc + 1.5) * (1 - _marche(y, 0.56 * L, 0.70 * L)) + rel * _marche(y / L, 0.74, 1.0) ** 1.6)
    ztop, zbot = hb(y), fond_(y)
    welt = u(0.5, 6) if genre in ("derby", "bottine", "bateau") else u(0.5, 3)
    leve = u(2, 9) if sport else u(0, 3)  # la semelle remonte sur la tige
    evase, bombe, creneaux = u(-2, 7) if not talonne else u(-6, 2), u(0, 4), (u(0.6, 2.5) if a.random() < 0.45 else 0)
    per, prof = u(7, 16), (u(2, 5) if sport or a.random() < 0.4 else 0.6)
    vag = (u(1, 5), u(12, 30)) if genre == "course" and a.random() < 0.5 else (0, 20)
    s_ = np.r_[0, np.cumsum(np.linalg.norm(np.diff(cot, axis=0), axis=1))]
    K = 26
    h_ = np.linspace(0, 1, K)[:, None]
    H_ = (ztop + leve - zbot)[None]
    zz = zbot[None] + h_ * H_
    dd = welt + evase * (1 - h_) + bombe * 4 * h_ * (1 - h_) - 1.2 * _marche(-h_, -0.08, 0) * 1.0 + vag[0] * np.sin(2 * np.pi * (s_[None] / vag[1] + 0.8 * h_)) * np.sin(np.pi * h_)
    rain = creneaux * (np.arange(K)[:, None] % a.integers(3, 8) == 0) * (h_ > 0.25) * (h_ < 0.9)
    dents = prof * ((s_[None] / per) % 1 < 0.35) * (h_ < min(0.3, 4.5 / max(H_.mean(), 5)))
    Rn = np.concatenate([cot[None] + dd[..., None] * nor[None], zz[..., None]], 2)
    dd = dd - rain - dents
    Rm = np.concatenate([cot[None] + dd[..., None] * nor[None], zz[..., None]], 2)
    # lèvre du haut, vers la tige
    lev = np.concatenate([np.c_[cot + (0.45 * welt + 0.2) * nor, ztop + leve + 0.25][None], np.c_[cot - 2.2 * nor, ztop + leve - 0.8][None], np.c_[cot - 4.0 * nor, ztop - 2][None]])
    Rm, Rn = np.concatenate([Rm, lev]), np.concatenate([Rn, lev])
    fs = grille(Rm, True, retourner=True)
    ln = np.concatenate([np.zeros((1, M)), np.cumsum(np.linalg.norm(np.diff(Rn, axis=0), axis=2), 0)])
    st = np.r_[s_, s_[-1] + np.linalg.norm(cot[0] - cot[-1])]
    a_, b_ = np.divmod(fs, M)
    uu = st[np.where((b_ == 0) & (b_.max(1, keepdims=True) == M - 1), M, b_)]
    us = np.stack([uu, ln[a_, b_]], 2)
    part = u(0.12, 0.35) if genre != "ballerine" else 1.0
    zs = np.where(a_.mean(1) < part * K, SEMELLE, INTERCALAIRE)
    # dessous et première : bandes d'un côté à l'autre
    J = 44
    w = np.linspace(0, 1, J)[None, :, None]
    ga, dr = np.arange(N), (-np.arange(N)) % M
    bb = Rm[0]
    dess = bb[ga][:, None] * (1 - w) + bb[dr][:, None] * w
    cr = a.choice(["blocs", "chevrons", "barres"])
    X_, Y_ = dess[..., 0], dess[..., 1]
    q = {"blocs": np.maximum(((X_ / per) % 1 < 0.28), ((Y_ / per) % 1 < 0.28)), "chevrons": (((Y_ + np.abs(X_)) / per) % 1 < 0.35), "barres": ((Y_ / per) % 1 < 0.35)}[cr]
    int_ = np.minimum(np.minimum(np.arange(J), np.arange(J)[::-1])[None], 3) / 3.0
    dess = dess.copy()
    dess[..., 2] = fond_(Y_) + prof * q * int_ * (H_.mean() > 6)
    hautp = Rm[-1]
    prem = hautp[ga][:, None] * (1 - w) + hautp[dr][:, None] * w
    cuv = u(1, 5)
    prem = prem.copy()
    prem[..., 2] = hb(prem[..., 1]) + 1.5 + cuv * (2 * np.abs(w[..., 0] - 0.5)) ** 3 - 1.0
    fd, fp = grille(dess, retourner=True), grille(prem, retourner=False)
    plat = lambda P, f: P.reshape(-1, 3)[f][..., :2]
    parts = [(v, f, uv, zone), (Rm.reshape(-1, 3), fs, us, zs), (dess.reshape(-1, 3), fd, plat(dess, fd), np.full(len(fd), SEMELLE)), (prem.reshape(-1, 3), fp, plat(prem, fp), np.full(len(fp), INTERIEUR))]
    langue = 0
    if gor > 5:  # languette : bande glissée sous la gorge, qui dépasse au-dessus du col
        top = crete[(crete[:, 0] > avc) & (crete[:, 0] < avc + gor + 12)]
        t = top[0] - top[min(int(u(160, 330)), len(top) - 1)]
        t = t / np.linalg.norm(t)
        dep = u(6, 32)
        lig = np.concatenate([top[0] + t * np.linspace(dep, 1, 40)[:, None], top])
        lig = reprendre(np.c_[xc(lig[:, 0]), lig], 90)
        tg = np.gradient(lig, axis=0)
        tg /= np.linalg.norm(tg, axis=1, keepdims=True)
        nl = np.cross(np.tile([[1.0, 0, 0]], (90, 1)), tg)
        nl *= np.sign(nl[:, 1:2] + nl[:, 2:3] + 1e-9)
        wl = (larg + 9) * (1 - 0.75 * np.maximum(1 - (np.arange(90) + 0.3) / u(5, 14), 0) ** 2.2) ** 0.5
        x = np.linspace(-1, 1, 22)
        fl = lambda c_, e: lig[:, None] + (wl[:, None] * x[None])[..., None] * [[[1.0, 0, 0]]] - (c_ + e + (0.012 + 0.05 / larg * 4) * (wl[:, None] * x[None]) ** 2)[..., None] * nl[:, None]
        el = u(1.5, 5)
        d0, d1 = fl(1.2, 0), fl(1.2, el)
        d1[:, 0], d1[:, -1] = 0.5 * (d0[:, 0] + d1[:, 0]), 0.5 * (d0[:, -1] + d1[:, -1])
        d0[:, 0], d0[:, -1], d0[0], d1[0] = d1[:, 0], d1[:, -1], 0.5 * (d0[0] + d1[0]), 0.5 * (d0[0] + d1[0])
        al = np.r_[0, np.cumsum(np.linalg.norm(np.diff(lig, axis=0), axis=1))]
        tr = np.concatenate([np.zeros((90, 1)), np.cumsum(np.linalg.norm(np.diff(d1, axis=1), axis=2), 1)], 1)
        ul = np.stack([tr - tr.mean(1, keepdims=True), np.broadcast_to(al[:, None], (90, 22))], 2).reshape(-1, 2)
        g0 = grille(d0)
        x_ = np.cross(d0.reshape(-1, 3)[g0[:, 1]] - d0.reshape(-1, 3)[g0[:, 0]], d0.reshape(-1, 3)[g0[:, 2]] - d0.reshape(-1, 3)[g0[:, 0]])
        if (x_.sum(0) * nl.mean(0)).sum() < 0:
            g0 = g0[:, ::-1]
        parts += [(d0.reshape(-1, 3), g0, ul[g0], np.full(len(g0), TIGE)), (d1.reshape(-1, 3), g0[:, ::-1], ul[g0[:, ::-1]], np.full(len(g0), INTERIEUR))]
        langue = len(g0)
    dec = np.cumsum([0] + [len(p[0]) for p in parts])
    v, f, uv, zone = np.concatenate([p[0] for p in parts]), np.concatenate([p[1] + o for p, o in zip(parts, dec)]), np.concatenate([p[2] for p in parts]), np.concatenate([p[3] for p in parts])
    est_langue = np.zeros(len(f), bool)
    if langue:
        est_langue[-2 * langue:-langue] = True
    x = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) > 1e-3
    f, uv, zone, est_langue = f[x], uv[x], zone[x], est_langue[x]
    b = v[:, 2].min()
    v[:, 2] -= b
    crete = crete - [0, b]
    m2 = {"v": v, "n": normales(v, f), "f": f, "uv": uv, "s": {}, "p": {"zone": zone, "langue": est_langue}, "avant": float(avc), "L": L, "H": float(v[:, 2].max()), "demi": 0.15 * L * lt}
    tout = lambda x, reste: np.concatenate([x, x, x, x, np.full(len(v) - 4 * S, reste)])
    s = m2["s"]
    s["dsem"] = tout(distance(m, b_sem), 1e3) if b_sem.any() else np.full(len(v), 1e3)
    s["dcol"] = tout(distance(m, b_col & (m["v"][:, 1] < avc + 3) if gor > 5 else b_col), 1e3)
    if gor > 5:
        s["dgor"] = tout(diffuser(voisinage(m), distance(m, b_col & (m["v"][:, 1] > avc - 2)), 4), 1e3)
    s["ecart"] = v[:, 0] - xc(v[:, 1])
    s["hsem"] = v[:, 2] + b - hb(v[:, 1])
    s["semelle"] = hb(v[:, 1]) + leve - v[:, 2] - b
    s["inter"] = np.zeros(len(v))
    plus = lacer(m2, a, crete, xc, larg, avc, gor, m2["n"][:S], S) if gor > 5 and a.random() < 0.9 else []
    return m2, plus, genre


def lacer(m, a, crete, xc, larg, avc, gor, n, S):
    """Lacets croisés entre des paires d'oeillets de part et d'autre de la gorge, avec un noeud une fois sur deux. Pose aussi `oeillets` dans le maillage."""
    u = a.uniform
    v = m["v"][:S]
    d = m["s"]["dgor"][:S]
    r = gor + (crete[0, 1] - np.interp(avc + 0.1 * m["L"], crete[:, 0], crete[:, 1])) * 0.5
    nb = int(np.clip(round(r / u(11, 17)), 2, 9))
    ret = u(5, 8)
    top = crete[(crete[:, 0] > avc - 1) & (crete[:, 0] < avc + gor - 4)]
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(top, axis=0), axis=1))]
    ps = [np.interp((np.arange(nb) + 0.6) / (nb + 0.3) * l[-1], l, top[:, j]) for j in range(2)]
    P = np.zeros((2, nb, 3))
    N = np.zeros((2, nb, 3))
    for g in (0, 1):
        k = np.nonzero(((m["s"]["ecart"][:S] > 0) == (g == 0)) & (np.abs(d - ret) < 2.2))[0]
        if len(k) < 5:
            return []
        for i in range(nb):
            q = k[(np.abs(v[k, 1] - ps[0][i]) + 0.6 * np.abs(v[k, 2] - ps[1][i])).argmin()]
            P[g, i], N[g, i] = v[q], n[q]
    m["oeillets"] = (P.reshape(-1, 3), N.reshape(-1, 3))
    rond = a.random() < 0.4
    ray, plat = (u(1.1, 1.9), 1.0) if rond else (u(2.3, 3.8), u(0.28, 0.45))
    nc = np.stack([np.zeros(nb), N[..., 1].mean(0), N[..., 2].mean(0)], 1)
    nc /= np.linalg.norm(nc, axis=1, keepdims=True)
    sortie = []

    def brin(p, q, np_, nq, haut):
        t = np.linspace(0, 1, 22)[:, None]
        nn = (1 - t) * np_ + t * nq
        nn /= np.linalg.norm(nn, axis=1, keepdims=True)
        c = (1 - t) * p + t * q
        ep = ray * plat
        arc = np.linalg.norm(q - p) * 0.13
        c = c + nn * (np.sin(np.pi * t) ** 0.6 * (arc + haut) + ep * 0.9 - 2.2 * ep * (np.abs(2 * t - 1) ** 14))
        sortie.append(tube(c, ray, 10, False, plat, nn))
    droit = a.random() < 0.3
    brin(P[0, -1], P[1, -1], N[0, -1], N[1, -1], 0)
    for i in range(nb - 1):
        if droit:
            brin(P[0, i], P[1, i], N[0, i], N[1, i], 0)
        else:
            brin(P[0, i + 1], P[1, i], N[0, i + 1], N[1, i], 0)
            brin(P[1, i + 1], P[0, i], N[1, i + 1], N[0, i], 2.2 * ray * plat)
    if a.random() < 0.55:  # noeud : deux boucles et deux bouts qui retombent
        h = 0.5 * (P[0, 0] + P[1, 0]) + nc[0] * (np.linalg.norm(P[0, 0] - P[1, 0]) * 0.13 + 3 * ray * plat + 1)
        av = np.array([0, nc[0][2], -nc[0][1]])
        lb = u(16, 32)
        for g in (-1, 1):
            t = np.linspace(0, 1, 40)[:, None]
            w = np.sin(np.pi * t)
            c = h + g * lb * w * [[1.0, 0, 0]] * (0.85 + 0.15 * t) + av * (np.sin(2 * np.pi * t) * lb * 0.28 + w * lb * u(0, 0.5)) + nc[0] * (2 + 5 * w * (1 - 0.8 * w) - 0.012 * (g * lb * w) ** 2)
            sortie.append(tube(c, ray, 10, False, plat, np.tile(nc[0], (40, 1))))
            lo = u(25, 50)
            c = h + g * lo * 0.55 * t * [[1.0, 0, 0]] + av * lo * t * u(0.6, 1.0) + nc[0] * (2 - 0.010 * (lo * t) ** 2 * 0.8 + 2 * np.sin(np.pi * t))
            sortie.append(tube(c, ray, 10, False, plat, np.tile(nc[0], (40, 1))))
        sortie.append(tube(h + np.linspace(-1, 1, 8)[:, None] * [[2.2 * ray, 0, 0]] + nc[0] * 2, np.array([0.6, 1, 1.25, 1.3, 1.3, 1.25, 1, 0.6]) * max(ray * 0.9, 1.6), 10))
    return [(sortie, "lacets")]


# --- entrée principale

def fiche_scan(nom):
    """Réglages d'un scan tirés de la table : genre, lacets, chaussure ouverte, à écarter."""
    import re
    vrai = lambda c: any(re.search(x, nom) for x in TABLE[c])
    genre = next((g for g, l in TABLE["genres"].items() if any(re.search(x, nom) for x in l)), "basket")
    return {"genre": genre, "lacets": not vrai("sans_lacets"), "ouverte": vrai("ouvertes"), "imprime": vrai("imprimes"), "ecarter": vrai("ecarter"), "semelle": TABLE["semelle"].get(nom)}


def scans(dossier):
    """Identifiants utilisables, triés."""
    return [d.name for d in sorted((Path(dossier).expanduser() / "brut/objects").iterdir()) if not fiche_scan(d.name)["ecarter"]]


def en_cache(nom, dossier, cible=105_000):
    """Préparation d'un scan, lue ou écrite dans `cache/<nom>.npz` : zones de base, lacets et repères compris."""
    d = Path(dossier).expanduser()
    c = d / "cache" / f"{nom}.npz"
    if c.exists():
        z = np.load(c)
        m = {q: z[q] for q in ("v", "n", "f", "uv")}
        m |= {"s": {q[2:]: z[q].astype(np.float64) for q in z.files if q[:2] == "s_"}, "p": {q[2:]: z[q] for q in z.files if q[:2] == "p_"}}
        return m | {q: float(z[q]) for q in ("avant", "L", "H", "demi")}
    fi = fiche_scan(nom)
    m = reperes(base(preparer(d / "brut/objects" / nom, cible, fi["semelle"], fi["ouverte"])))
    m["p"]["lacet"] = np.zeros(len(m["f"]), bool)
    if fi["lacets"]:
        m, l = lacets(m, np.random.default_rng(0))
        if aires(m)[l].sum() > 250 * (m["L"] / 290) ** 2:
            m["p"]["lacet"] = l
    c.parent.mkdir(exist_ok=True)
    prov = c.with_name(f"{nom}.{os.getpid()}.tmp.npz")  # écrit à part puis renommé : plusieurs processus peuvent préparer le même scan
    np.savez(prov, **{q: m[q].astype(np.float32) if m[q].dtype.kind == "f" else m[q] for q in ("v", "n", "f", "uv")}, **{q: m[q] for q in ("avant", "L", "H", "demi")},
             **{"s_" + q: x.astype(np.float32) for q, x in m["s"].items() if q in ("dsem", "dcol", "ecart", "hsem", "semelle", "relief", "rvb", "inter")}, **{"p_" + q: x for q, x in m["p"].items()})
    os.replace(prov, c)
    return en_cache(nom, dossier, cible)


def chaussure(graine, dossier, echelle=None, mode=None, nom=None, piqures=None):
    """Une chaussure tirée au hasard. `mode` : scan, patron, mixte ou procedural (au hasard sinon). `nom` impose un scan. `echelle` : longueur en mm (60 à 300)."""
    a = np.random.default_rng([76, int(graine)])
    mode = mode or a.choice(["scan", "mixte", "patron", "procedural"], p=[0.25, 0.15, 0.3, 0.3])
    echelle = float(echelle or a.uniform(90, 300))
    if mode == "procedural":
        m, plus, genre = forme(a)
        at = Atelier(m)
        at.plus = plus
        source, page, licence = "procédural", "", "CC0-1.0"
    else:
        noms = scans(dossier)
        nom = nom or noms[a.integers(len(noms))]
        m, fi = en_cache(nom, dossier), fiche_scan(nom)
        at, genre = Atelier(m), fi["genre"]
        if fi["imprime"]:  # léopard, éclaboussures : la couleur n'y dessine pas des pièces
            mode = "patron"
        source, page, licence = f"Google Scanned Objects, {nom}, Copyright 2020 Google LLC", TABLE["page"], "CC-BY-4.0"
        if mode == "patron" and genre != "sandale" and a.random() < 0.3:
            genre = str(a.choice(GENRES))
    z = m["p"]["zone"]
    i_sem = at.nouvelle(z == SEMELLE, "semelle")
    at.nouvelle(z == INTERCALAIRE, "intercalaire")
    emp = at.nouvelle(z == TIGE, "empeigne" if genre != "sandale" else "bride")
    if a.random() < 0.25:  # semelle d'une seule pièce
        m["p"]["piece"][z == INTERCALAIRE] = i_sem
    interieur(at, genre == "sandale")
    if "lacet" in m["p"] and at.m["p"]["lacet"].any():
        l = at.m["p"]["lacet"] & (at.m["p"]["zone"] == TIGE)
        at.nouvelle(l, "lacets", fixe=True)
        gorge(at, l, a)
    if "langue" in m["p"] and at.m["p"]["langue"].any():
        at.nouvelle(at.m["p"]["langue"], "languette", fixe=True)
    if "oeillets" in m:
        at.oeillets = m["oeillets"]
    if mode in ("scan", "mixte"):
        colorier(at, a, genre, emp, TIGE, 10 if mode == "scan" else 6)
        colorier(at, a, genre, 1, INTERCALAIRE, 3)
    if genre != "sandale" and (mode in ("patron", "procedural") or mode == "mixte" or len(np.unique(at.m["p"]["piece"])) < 6):
        tracer(at, a, genre, 0.5 if mode == "mixte" else 1.0)
    if mode != "scan":
        semelles(at, a)
    percements(at, a, genre)
    d = assembler(at, a, echelle, a.random() < 0.7 if piqures is None else piqures)
    return d | {"source": source, "page": page, "licence": licence, "mode": str(mode), "genre": genre, "id": nom or f"procedural_{graine}"}


def tirer_matiere(role, a):
    """Une matière plausible pour ce rôle : nom, substance, tuile de relief (nom pour `reliefs.fabriquer`, ou rien) et rugosité. Rien pour un simple trou."""
    p = TABLE["matieres_par_role"].get(role, TABLE["matieres_par_role"]["empeigne"])
    if not p:
        return None
    nom = str(a.choice(list(p), p=np.array(list(p.values())) / sum(p.values())))
    x = TABLE["matieres"][nom]
    return {"matiere": nom, "substance": x["substance"], "tuile": x["tuiles"][a.integers(len(x["tuiles"]))], "rugosite": float(a.uniform(*x["rugosite"]))}


def colorier(at, a, genre, piece, zone, combien):
    """Découpe une pièce de base selon les couleurs du scan et nomme les morceaux."""
    m = at.m
    libre = (m["p"]["piece"] == piece)
    if aires(m)[libre].sum() < 500 * at.k**2:
        return
    m, e = pieces_couleur(m, a, libre, 8 if zone == TIGE else 4)
    libre = e >= 0
    k = fusionner(m, e, libre, combien, (90 if zone == TIGE else 200) * at.k**2)
    at.m = m
    if zone == TIGE:
        role = nommer(m, k, genre)
        if genre == "sandale":
            role = {j: "bride" for j in role}
    else:
        A = np.bincount(k[k >= 0], aires(m)[k >= 0])
        role = {j: "intercalaire" if j == A.argmax() else "cale" for j in np.unique(k[k >= 0])}
    groupes = {}
    for j, r in role.items():  # même couleur et même rôle : une seule pièce
        groupes.setdefault((int(np.bincount(e[k == j]).argmax()), r), []).append(j)
    gros = max(groupes, key=lambda g: aires(m)[np.isin(k, groupes[g])].sum())
    for g, l in groupes.items():
        q = np.isin(k, l)
        if g == gros:
            m["p"]["piece"][q] = piece
            at.noms[piece] = g[1] if zone == TIGE else at.noms[piece]
        else:
            at.nouvelle(q, g[1])


def percements(at, a, genre):
    """Oeillets le long de la gorge, trous fleuris des richelieus, trous d'aération."""
    k = at.k
    gar = getattr(at, "garant", (-1, 0))
    if hasattr(at, "oeillets"):  # déjà posés avec les lacets
        P, m = at.oeillets[0], at.m
        c = m["v"][m["f"]].mean(1)
        q = np.nonzero(m["p"]["zone"] == TIGE)[0]
        h = m["p"]["piece"][q[cKDTree(c[q]).query(P)[1]]]
        for i in np.unique(h):
            percer(at, P[h == i], 1.6 * k, int(i), 0.9 * k)
        if a.random() < 0.35:
            del at.oeillets
    elif gar[0] >= 0 and a.random() < 0.6:
        m = at.m
        P, N = [], []
        n = a.integers(3, 8)
        for c in courbes(m, m["s"]["dgor"] - min(0.45 * gar[1], 8 * k), m["p"]["piece"] == gar[0]):
            l = np.linalg.norm(np.diff(c[0], axis=0), axis=1).sum()
            if l > 40 * k:
                p, q, _ = jalons(c, max(l / (2 * n + 1), 9 * k))
                w = np.abs(p[:, 0]) > 4 * k
                P.append(p[w]), N.append(q[w])
        if P:
            P, N = np.concatenate(P), np.concatenate(N)
            if a.random() < 0.6:
                at.oeillets = (P, N)
            percer(at, P, 1.6 * k, gar[0], 0.9 * k)
    if hasattr(at, "perforer"):
        i, d = at.perforer
        m = at.m
        b, lo, hi = bords(m, (m["p"]["piece"] == i).astype(int))
        db = distance(m, b, 12 * k)
        P = [jalons(c, 3.6 * k)[0] for c in courbes(m, db - d, m["p"]["piece"] == i)]
        P = np.concatenate(P) if P else np.zeros((0, 3))
        percer(at, P[:140], 0.8 * k, i, 0.7 * k)
    elif genre in ("basket", "course", "enfiler") and a.random() < 0.3:  # trous d'aération en semis sur l'avant
        m = at.m
        pas, y0, y1, w = a.uniform(5, 9) * k, a.uniform(0.62, 0.72) * m["L"], a.uniform(0.78, 0.9) * m["L"], a.uniform(12, 26) * k
        g = np.stack(np.meshgrid(np.arange(-w, w + 0.1, pas), np.arange(y0, y1, pas)), 2)
        g[1::2, :, 0] += pas / 2
        p = m["p"]["piece"]
        libre = (m["p"]["zone"] == TIGE) & ~np.isin(p, list(at.fixe))
        s = np.unique(m["f"][libre])
        s = s[m["n"][s, 2] > 0.35]
        if len(s) > 500:
            q = np.stack([m["s"]["ecart"][s], m["v"][s, 1]], 1)
            dist, j = cKDTree(q).query(g.reshape(-1, 2))
            P = m["v"][s[j[dist < 1.5 * k]]]
            fs = np.full(len(m["v"]), -1)
            fs[m["f"].ravel()] = np.repeat(p, 3)
            for h in np.unique(fs[s[j[dist < 1.5 * k]]]):
                percer(at, P[fs[s[j[dist < 1.5 * k]]] == h], a.uniform(0.7, 1.2) * k, h, 0.8 * k)


# --- vues pour les planches

def vue(m, couleur, az, el, L=300, H=220, ombre=True, zoom=1.0, centre=None):
    """Image [H,L,3] : `couleur` [F,3] ou [S,3] sous une lumière simple."""
    v, f = m["v"], m["f"]
    assert np.isfinite(v).all(), "sommets invalides"  # embree bouclerait sans fin
    c = (v.max(0) + v.min(0)) / 2 if centre is None else np.asarray(centre)
    a, e = np.radians(az), np.radians(el)
    d = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
    r = np.array([-np.sin(a), np.cos(a), 0])
    u = np.cross(d, r)
    ext = max(np.abs((v - c) @ r).max() / L, np.abs((v - c) @ u).max() / H) * 2.06 / zoom
    X, Y = np.meshgrid((np.arange(L) + 0.5 - L / 2) * ext, -(np.arange(H) + 0.5 - H / 2) * ext)
    o = (c + d * 600 + X[..., None] * r + Y[..., None] * u).reshape(-1, 3)
    t = np.asarray(tirer(scene(v, f), o, np.tile(-d, (len(o), 1))))
    im = np.ones((len(o), 3))
    k = t >= 0
    if len(couleur) == len(f):
        co = couleur[t[k]]
    else:
        co = couleur[f[t[k]]].mean(1)
    p, q, w = (v[f[t[k], j]] for j in range(3))
    g = np.cross(q - p, w - p)
    g /= np.linalg.norm(g, axis=1, keepdims=True) + 1e-12
    im[k] = co * ((0.45 + 0.6 * np.clip(g @ (0.7 * d + 0.5 * u + 0.2 * r), 0, 1))[:, None] if ombre else 1)
    return (np.clip(im, 0, 1).reshape(H, L, 3) * 255).astype(np.uint8)


TEINTES = np.array([[31, 119, 180], [255, 127, 14], [44, 160, 44], [214, 39, 40], [148, 103, 189], [140, 86, 75], [227, 119, 194], [127, 127, 127], [188, 189, 34],
                    [23, 190, 207], [255, 215, 90], [20, 60, 60], [170, 220, 255], [255, 180, 200], [80, 255, 160], [90, 0, 90], [200, 120, 40], [0, 90, 255]]) / 255


def planche(ds, chemin, colonnes=3, L=260, H=190):
    """Planche : à gauche la couleur d'origine, puis une couleur par pièce sous deux angles."""
    import cv2
    I = []
    for d in ds:
        m, t = {"v": d["v"].astype(float), "f": d["f"]}, TEINTES[d["piece"] % len(TEINTES)]
        im = np.concatenate([vue(m, d["couleur"], 180, 12, L, H), vue(m, t, 180, 12, L, H), vue(m, t, 50, 40, L, H)], 1).copy()
        cv2.putText(im, f"{d['id'][:44]} {d['mode']} {len(d['noms'])}", (3, 11), 0, 0.38, (200, 0, 0), 1, cv2.LINE_AA)
        I.append(im)
    I += [np.full_like(I[0], 255)] * (-len(I) % colonnes)
    cv2.imwrite(str(chemin), np.concatenate([np.concatenate(I[k:k + colonnes], 1) for k in range(0, len(I), colonnes)], 0)[..., ::-1])


def _preparer(x):
    try:
        en_cache(*x)
        return None
    except Exception as e:
        return f"{x[0]} {e!r}"


def _une(x):
    return chaussure(*x[:2], mode=x[2], nom=x[3], echelle=290)


def principal():
    from multiprocessing import Pool
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("quoi", choices=["preparer", "planche"])
    p.add_argument("dossier")
    p.add_argument("sortie", nargs="?")
    p.add_argument("--coeurs", type=int, default=5)
    p.add_argument("--n", type=int, default=24)
    p.add_argument("--graine", type=int, default=0)
    p.add_argument("--mode")
    a = p.parse_args()
    with Pool(a.coeurs) as q:
        if a.quoi == "preparer":
            print("échecs :", [r for r in q.imap_unordered(_preparer, [(n, a.dossier) for n in scans(a.dossier)]) if r], flush=True)
        else:
            planche(q.map(_une, [(a.graine + i, a.dossier, a.mode, None) for i in range(a.n)], chunksize=1), a.sortie)


if __name__ == "__main__":
    principal()

"""Les parties lourdes de la chaîne en PyTorch : le même code tourne sur processeur et sur GPU (E015).

Mêmes formules que `diffus.py` et `ajustement.py`, qui restent la référence numpy, avec les mêmes précisions : angles
en simple précision, lobes et sommes par point en double. Tout est indépendant d'un point à l'autre, sauf le choix de
la rugosité du diffus, qui est une médiane sur l'objet. Les points sont donc traités par lots, ce qui borne la mémoire
quelle que soit la densité.
"""

import math

import numpy as np
import torch

from matseg import ajustement as aj
from matseg.diffus import RESIDU_DIFFUS_MAX, SIGMAS

LOT = 300_000  # observations (point, pose) par lot : environ 3 Go de mémoire de travail


def appareil(nom=None):
    return torch.device(nom or ("cuda" if torch.cuda.is_available() else "cpu"))


def lots(i, taille=LOT):
    """Tranches d'observations qui ne coupent aucun point. `i` : indice du point de chaque observation, croissant."""
    fins = np.cumsum(np.bincount(i))
    bornes, debut = [0], 0
    while debut < len(i):
        k = max(np.searchsorted(fins, debut + taille, side="right"), np.searchsorted(fins, debut, side="right") + 1)
        debut = int(fins[min(k, len(fins)) - 1])
        bornes.append(debut)
    return list(zip(bornes[:-1], bornes[1:]))


def tenseurs(d, m, a, b, device):
    """Les colonnes utiles des observations `a` à `b`, sur l'appareil. Les points sont renumérotés à partir de 0."""
    p0, p1 = int(d["i"][a]), int(d["i"][b - 1]) + 1

    def t(x, dtype=None):
        return torch.as_tensor(np.ascontiguousarray(x), dtype=dtype, device=device)

    mm = t(m[a:b])
    l = t(d["l"][a:b], torch.float32)
    return {
        "p": (p0, p1),
        "i": t(d["i"][a:b] - p0, torch.long),
        "l": l,
        "l64": l.double(),
        "v": t(d["v"][a:b], torch.float64),
        "lv": t(d["lv"][a:b], torch.float32),
        "n0": t(d["n0"][p0:p1], torch.float64),
        "m": mm,
        "gris": mm.mean(-1),
        "ok": t(d["ok"][a:b], torch.bool),
        "valide": t(d["drapeaux"][a:b] == 0, torch.bool),
    }


def somme(i, x, n_points):
    """Somme par point, en double précision, de valeurs données par observation."""
    return torch.zeros((n_points, *x.shape[1:]), dtype=torch.float64, device=x.device).index_add_(0, i, x.double())


def normer(v):
    return v / v.norm(dim=-1, keepdim=True)


def oren_nayar(nl, nv, lv, sigma):
    s2 = sigma * sigma
    a, b = 1.0 - 0.5 * s2 / (s2 + 0.33), 0.45 * s2 / (s2 + 0.09)
    return a + b * torch.clamp(lv - nl * nv, min=0) / torch.clamp(torch.maximum(nl, nv), min=1e-3)


def prediction(t, n, sigma):
    ni = n[t["i"]]
    nl = torch.einsum("nki,ni->nk", t["l64"], ni)
    nv = torch.clamp((t["v"] * ni).sum(1), min=1e-3)[:, None]
    c = torch.clamp(nl, min=0)
    return c * oren_nayar(c, nv, t["lv"], sigma)


def affiner_normales(t, sigma, tours=3):
    """Normale par point par stéréophotométrie sur toutes ses vues (`diffus.affiner_normales`)."""
    gris, n, i = t["gris"].double(), t["n0"].clone(), t["i"]
    unite = torch.eye(3, dtype=torch.float64, device=n.device)
    for _ in range(tours):
        ni = n[i]
        nl = torch.einsum("nki,ni->nk", t["l64"], ni)
        nv = torch.clamp((t["v"] * ni).sum(1), min=1e-3)[:, None]
        f = oren_nayar(torch.clamp(nl, min=0), nv, t["lv"], sigma)
        w = (t["ok"] & (nl > 0.05)).double()
        b = somme(i, torch.einsum("nk,nka->na", gris / f * w, t["l64"]), len(n))
        A = somme(i, torch.einsum("nk,nka,nkc->nac", w, t["l64"], t["l64"]), len(n))
        A = A + 1e-6 * torch.diagonal(A, dim1=1, dim2=2).sum(1)[:, None, None] * unite + 1e-12 * unite
        nouveau = normer(torch.linalg.solve(A, b[..., None])[..., 0] + 1e-30)
        garde = torch.isfinite(nouveau).all(1, keepdim=True) & ((nouveau * t["n0"]).sum(1, keepdim=True) > 0.5)
        n = torch.where(garde, nouveau, n)
    return n


def residu(t, pred, mini=30):
    """Part des mesures que le modèle mat n'explique pas, par point (`diffus.residu`)."""
    i, n_points = t["i"], len(t["n0"])
    ok = (t["ok"] & (pred > 0)).double()
    m = t["m"].double()
    pp = somme(i, (pred * pred * ok).sum(1), n_points)
    smm = somme(i, (m * m * ok[..., None]).sum((1, 2)), n_points)
    explique = (somme(i, torch.einsum("nkc,nk->nc", m, pred * ok), n_points) ** 2).sum(1)
    r = torch.sqrt(torch.clamp(smm - explique / pp, min=0) / smm)
    return torch.where(somme(i, ok.sum(1), n_points) >= mini, r, torch.nan)


def normales_reflet(t, cone_deg=25.0, part_du_pic=0.25, mesures_mini=8):
    """Normale au centre du reflet de chaque point (`diffus.normales_reflet`)."""
    n0, i = t["n0"], t["i"]
    n_points = len(n0)
    x, y = (torch.tensor(a, dtype=torch.float64, device=n0.device) for a in ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0]))
    t1 = normer(torch.linalg.cross(n0, torch.where(n0[:, :1].abs() < 0.9, x, y)))
    t2 = torch.linalg.cross(n0, t1)
    h = normer(t["l64"] + t["v"][:, None])
    u, w, c = (torch.einsum("nki,ni->nk", h, b[i]) for b in (t1, t2, n0))
    gris = t["gris"]
    dedans = t["valide"] & (c > math.cos(math.radians(cone_deg))) & (gris > 0)
    pic_obs = torch.where(dedans, gris, 0).amax(1)
    pic = torch.zeros(n_points, dtype=gris.dtype, device=gris.device).scatter_reduce_(0, i, pic_obs, "amax")
    garde = dedans & (gris > part_du_pic * pic[i][:, None])
    poids = (gris / torch.clamp(pic[i][:, None], min=1e-30)).double() * garde
    phi = torch.stack([torch.ones_like(u), u, w, -(u * u + w * w)], -1)
    logs = torch.log(torch.where(garde, gris, 1)).double()
    A = somme(i, torch.einsum("nk,nkp,nkq->npq", poids, phi, phi), n_points)
    b = somme(i, torch.einsum("nk,nkp->np", poids * logs, phi), n_points)
    compte = somme(i, garde.sum(1), n_points)
    sol = torch.linalg.solve(A + 1e-9 * torch.eye(4, dtype=torch.float64, device=n0.device), b[..., None])[..., 0]
    e = sol[:, 3]
    u0, w0 = sol[:, 1] / (2 * e), sol[:, 2] / (2 * e)
    valide = (compte >= mesures_mini) & (e > 0) & (torch.hypot(u0, w0) < math.sin(math.radians(20)))
    zero = torch.zeros_like(u0)
    return normer(n0 + torch.where(valide, u0, zero)[:, None] * t1 + torch.where(valide, w0, zero)[:, None] * t2), valide


def normales(t, sigma, n_diffus=None):
    """Normale de chaque point : par le diffus, sinon par le centre du reflet, sinon celle du maillage (`diffus.normales`)."""
    n_diffus = affiner_normales(t, sigma) if n_diffus is None else n_diffus
    r = residu(t, prediction(t, n_diffus, sigma))
    n_reflet, valide = normales_reflet(t)
    explique = torch.nan_to_num(r, nan=1.0) < RESIDU_DIFFUS_MAX
    n = torch.where(explique[:, None], n_diffus, torch.where(valide[:, None], n_reflet, t["n0"]))
    return n, explique, ~explique & valide


def angles(t, n):
    """n·l, n·v et n·h de chaque mesure, en simple précision (`ajustement.angles`)."""
    ni, v = n[t["i"]].float(), t["v"].float()
    nl = torch.einsum("nki,ni->nk", t["l"], ni)
    nv = torch.clamp((v * ni).sum(1), min=1e-3)[:, None]
    # Même somme de carrés qu'en NumPy. Un seul arrondi différent de la norme
    # en float32 suffit à décaler les coûts GGX près du miroir pour les lobes fins.
    h = t["l"] + v[:, None]
    # Sur certains CPU, sqrt en simple précision diffère d'un cran de NumPy.
    # Garder la somme en float32, puis arrondir la racine après le calcul en double.
    h = h / torch.sqrt((h * h).sum(-1, keepdim=True).double()).to(h.dtype)
    nh = torch.einsum("nki,ni->nk", h, ni)
    return nl, nv, nh


def ggx(nl, nv, nh, alpha):
    """Reflet GGX multiplié par n·l, sans Fresnel (`ajustement.ggx`). Entrées en simple précision, sortie en double."""
    a2 = alpha * alpha
    D = a2 / (math.pi * ((nh * nh).double() * (a2 - 1) + 1) ** 2)
    c = torch.clamp(nl, min=1e-3)
    c64, nv64 = c.double(), nv.double()
    g = ((2 * c).double() / (c64 + torch.sqrt(a2 + (1 - a2) * c64 * c64))) * ((2 * nv).double() / (nv64 + torch.sqrt(a2 + (1 - a2) * nv64 * nv64)))
    return torch.where(nl > 0, D * g / (4 * nv).double(), 0.0)


def explique(b0, b1, d00, d01, d11):
    """Énergie expliquée par deux fonctions de base à coefficients positifs (`ajustement.explique`)."""
    det = d00 * d11 - d01 * d01
    x0, x1 = (d11 * b0 - d01 * b1) / det, (d00 * b1 - d01 * b0) / det
    zero = torch.zeros_like(b1)
    seule = torch.maximum(torch.clamp(b0, min=0) ** 2 / d00, torch.where(d11 > 0, torch.clamp(b1, min=0) ** 2 / d11, zero))
    return torch.where((det > 1e-9 * d00 * d11) & (x0 >= 0) & (x1 >= 0), b0 * x0 + b1 * x1, seule)


def couts(t, n, plancher, rasant, metaux):
    """Résidu de chaque point pour chaque candidat, diffus libre et poids relatifs (`ajustement.couts`).

    Renvoie les colonnes grises [points, candidats], les coûts des métaux par canal ou None, et le nombre de mesures.
    """
    i, n_points = t["i"], len(t["n0"])
    nl, nv, nh = angles(t, n)
    ok = t["valide"] & (nl > rasant) & (nv > rasant)
    w = (1.0 / (torch.clamp(t["gris"], min=0) + plancher) ** 2).double() * ok
    f0 = torch.clamp(nl, min=0) / math.pi
    f1 = f0 * torch.clamp(t["lv"] - nl * nv, min=0) / torch.clamp(torch.maximum(nl, nv), min=1e-3)
    m = t["m"]
    d00, d01, d11 = (x[:, None] for x in somme(i, (torch.stack([f0 * f0, f0 * f1, f1 * f1], -1).double() * w[..., None]).sum(1), n_points).unbind(1))
    d00 = torch.clamp(d00, min=1e-30)
    A = somme(i, ((m * m).double() * w[..., None]).sum(1), n_points)
    B0 = somme(i, ((m * f0[..., None]).double() * w[..., None]).sum(1), n_points)
    B1 = somme(i, ((m * f1[..., None]).double() * w[..., None]).sum(1), n_points)
    wf0, wf1, wm = f0.double() * w, f1.double() * w, m.double() * w[..., None]
    forces = aj.FORCES[aj.FORCES <= aj.F0_DIELECTRIQUE_MAX] if metaux else aj.FORCES
    s = torch.as_tensor(forces, dtype=torch.float64, device=i.device)[None, :, None]
    sm = torch.as_tensor(aj.FORCES_METAL, dtype=torch.float64, device=i.device)[None, :, None]
    colonnes = [(A - explique(B0, B1, d00, d01, d11)).sum(1, keepdim=True)]
    metal = []
    for alpha in aj.ALPHAS:
        g = ggx(nl, nv, nh, float(alpha))
        par_obs = torch.cat([((g * g) * w).sum(1, keepdim=True), (wf0 * g).sum(1, keepdim=True), (wf1 * g).sum(1, keepdim=True), torch.einsum("nk,nkc->nc", g, wm)], 1)
        G, H0, H1, C = somme(i, par_obs, n_points).split([1, 1, 1, 3], 1)
        reste = A[:, None] - 2 * s * C[:, None] + s * s * G[:, None] - explique(B0[:, None] - s * H0[:, None], B1[:, None] - s * H1[:, None], d00[:, None], d01[:, None], d11[:, None])
        colonnes.append(reste.sum(2))
        if metaux:
            metal.append((A[:, None] - 2 * sm * C[:, None] + sm * sm * G[:, None]).float())
            colonnes.append(metal[-1].sum(2).double())
    return torch.cat(colonnes, 1), (torch.stack(metal, 1) if metaux else None), somme(i, ok.sum(1), n_points)


def candidats(metaux):
    forces = aj.FORCES[aj.FORCES <= aj.F0_DIELECTRIQUE_MAX] if metaux else aj.FORCES
    liste = [(np.nan, 0.0, 0)]
    for alpha in aj.ALPHAS:
        liste += [(alpha, s, 0) for s in forces] + ([(alpha, s, 1) for s in aj.FORCES_METAL] if metaux else [])
    return np.array(liste)


@torch.no_grad()
def preparer(d, m, metaux=True, device=None, lot=LOT, plancher=0.02, rasant=0.2):
    """Étapes 1 à 3 de la chaîne (`chaine.preparer`), sur processeur ou sur GPU. Mêmes sorties."""
    device = appareil(device)
    tranches = lots(d["i"], lot)
    essais, residus = [], []
    for a, b in tranches:
        t = tenseurs(d, m, a, b, device)
        ns = [affiner_normales(t, s) for s in SIGMAS[:4]]
        essais.append(ns)
        residus.append(torch.stack([residu(t, prediction(t, n, s)) for n, s in zip(ns, SIGMAS[:4])]).cpu())
    medianes = np.nanmedian(torch.cat(residus, 1).numpy(), axis=1)
    j = min(range(4), key=lambda k: float(medianes[k]))
    sigma = SIGMAS[j]
    sorties = []
    for (a, b), ns in zip(tranches, essais):
        t = tenseurs(d, m, a, b, device)
        n, par_diffus, par_reflet = normales(t, sigma, ns[j])
        gris, metal, n_mesures = couts(t, n, plancher, rasant, metaux)
        sorties.append([x.cpu().numpy() if x is not None else None for x in (gris, metal, n_mesures, n, par_diffus, par_reflet)])
    gris, metal, n_mesures, n, par_diffus, par_reflet = (np.concatenate(x) if x[0] is not None else None for x in zip(*sorties))
    return {
        "cout": aj.Couts(gris, metal) if metaux else gris,
        "candidats": candidats(metaux),
        "n_mesures": n_mesures.astype(np.int64),
        "sigma": sigma,
        "info_normales": {"par_le_diffus": float(par_diffus.mean()), "par_le_reflet": float(par_reflet.mean())},
        "normales": n,
    }


# ---------------------------------------------------------------------------------------------------------------------
# Coûts robustes (E015). Trois changements par rapport à `couts`, chacun motivé par une mesure de la fiche E015 :
# 1. Le poids d'une mesure vient du plus grand de la mesure et de la prédiction d'un premier ajustement, et une mesure
#    très en dessous de cette prédiction (ombre manquée) est écartée. Le poids 1 / (mesure + plancher)² d'origine fait
#    payer une mesure sombre jusqu'à 2 500 fois plus qu'un pic manqué : 1 % d'ombres manquées suffisait à tout fausser.
# 2. Une mesure saturée est une borne basse : elle coûte seulement si la prédiction passe dessous. L'écarter jetait
#    93 % des mesures au cœur du reflet de la boule vernie.
# 3. La normale est affinée pour chaque matériau retenu, sur une petite grille et sur les directions des pics, avec un
#    a priori d'écart. Un lobe plus étroit que l'erreur de normale tombait sinon à côté du pic mesuré.
ALPHA_NET = 0.06  # lobe plus étroit que l'erreur de normale (2 à 3°) : sa normale se lit sur le pic
CONE_PIC = 6.0  # degrés autour de la normale de base où un pic peut la corriger
SIGMA_NORMALE = 2.0  # degrés, écart-type a priori de la normale de base (1,4° sphère mate, 2,8° boule, E015)
RAYONS_GRILLE = ((2.5, 6), (5.0, 12))  # degrés et nombre de directions de la grille de normales
SEUIL_ABERRANT = 3.0  # en écarts-types robustes du résidu relatif, côté sombre seulement


def tenseurs_robustes(d, m, a, b, device):
    t = tenseurs(d, m, a, b, device)
    t["sature"] = torch.as_tensor(np.ascontiguousarray(d["drapeaux"][a:b] == 4), device=device)
    return t


def resoudre(b0, b1, d00, d01, d11):
    """Comme `explique`, avec les deux coefficients positifs en plus de l'énergie expliquée."""
    det = d00 * d11 - d01 * d01
    x0, x1 = (d11 * b0 - d01 * b1) / det, (d00 * b1 - d01 * b0) / det
    deux = (det > 1e-9 * d00 * d11) & (x0 >= 0) & (x1 >= 0)
    c0, c1 = torch.clamp(b0, min=0), torch.clamp(b1, min=0)
    e0, e1 = c0 * c0 / d00, torch.where(d11 > 0, c1 * c1 / d11, torch.zeros_like(b1))
    zero = torch.zeros_like(e0)
    seul0 = e0 >= e1
    x0 = torch.where(deux, x0, torch.where(seul0, c0 / d00, zero))
    x1 = torch.where(deux, x1, torch.where(seul0, zero, torch.where(d11 > 0, c1 / d11, zero)))
    return torch.where(deux, b0 * x0 + b1 * x1, torch.maximum(e0, e1)), x0, x1


def bases(t, n, w, ok):
    """Sommes par point qui ne dépendent pas du lobe, pour une normale par point, des poids et des mesures fixés."""
    i, n_points = t["i"], len(t["n0"])
    nl, nv, nh = angles(t, n)
    w = w * ok
    f0 = torch.clamp(nl, min=0) / math.pi
    f1 = f0 * torch.clamp(t["lv"] - nl * nv, min=0) / torch.clamp(torch.maximum(nl, nv), min=1e-3)
    m = t["m"]
    d00, d01, d11 = (x[:, None] for x in somme(i, (torch.stack([f0 * f0, f0 * f1, f1 * f1], -1).double() * w[..., None]).sum(1), n_points).unbind(1))
    b = {"nl": nl, "nv": nv, "nh": nh, "f0": f0, "f1": f1, "w": w, "d00": torch.clamp(d00, min=1e-30), "d01": d01, "d11": d11}
    b["A"] = somme(i, ((m * m).double() * w[..., None]).sum(1), n_points)
    b["B0"] = somme(i, ((m * f0[..., None]).double() * w[..., None]).sum(1), n_points)
    b["B1"] = somme(i, ((m * f1[..., None]).double() * w[..., None]).sum(1), n_points)
    b["wf0"], b["wf1"], b["wm"] = f0.double() * w, f1.double() * w, m.double() * w[..., None]
    return b


def sommes_lobe(t, b, g):
    par_obs = torch.cat([((g * g) * b["w"]).sum(1, keepdim=True), (b["wf0"] * g).sum(1, keepdim=True), (b["wf1"] * g).sum(1, keepdim=True), torch.einsum("nk,nkc->nc", g, b["wm"])], 1)
    return somme(t["i"], par_obs, len(t["n0"])).split([1, 1, 1, 3], 1)


def satures(t, b, ok_angles, plancher):
    """Mesures saturées à prendre comme bornes basses : indices, valeurs par canal, poids, fonctions de base."""
    obs, led = torch.nonzero(t["sature"] & ok_angles, as_tuple=True)
    m = t["m"][obs, led].double()
    return {"obs": obs, "led": led, "point": t["i"][obs], "m": m, "w": 1.0 / (m.mean(-1) + plancher) ** 2, "f0": b["f0"][obs, led].double(), "f1": b["f1"][obs, led].double()}


def censure(z, g, s, x0, x1, n_points):
    """Coût des mesures saturées : seule compte la part de la borne basse que la prédiction n'atteint pas.

    `g` : lobe des mesures saturées [mesures]. `s`, `x0`, `x1` : force et diffus par point [points, ..., 3].
    """
    forme = (-1,) + (1,) * (x0.dim() - 1)
    p = z["point"]
    pred = s[p] * g.view(forme) + x0[p] * z["f0"].view(forme) + x1[p] * z["f1"].view(forme)
    manque = torch.clamp(z["m"].view(len(p), *(1,) * (x0.dim() - 2), 3) - pred, min=0)
    cout = (manque * manque).sum(-1) * z["w"].view(forme[:-1] if x0.dim() > 2 else (-1,))
    return torch.zeros((n_points, *cout.shape[1:]), dtype=torch.float64, device=cout.device).index_add_(0, p, cout)


def cout_materiaux(t, b, mats, z=None):
    """Coût de matériaux explicites (rugosité, force R, V, B, métal) pour chaque point : [points, matériaux]."""
    n_points, colonnes = len(t["n0"]), []
    for alpha, *s, metal in mats:
        s = torch.tensor(s, dtype=torch.float64, device=b["A"].device)[None]
        if np.isnan(alpha):
            g = torch.zeros_like(b["w"])
        else:
            g = ggx(b["nl"], b["nv"], b["nh"], float(alpha))
        G, H0, H1, C = sommes_lobe(t, b, g)
        reste = b["A"] - 2 * s * C + s * s * G
        x0 = x1 = torch.zeros_like(reste)
        if not metal:
            e, x0, x1 = resoudre(b["B0"] - s * H0, b["B1"] - s * H1, b["d00"], b["d01"], b["d11"])
            reste = reste - e
        cout = reste.sum(1)
        if z is not None and len(z["obs"]):
            cout = cout + censure(z, g[z["obs"], z["led"]], s.expand(n_points, 3), x0, x1, n_points)
        colonnes.append(cout)
    return torch.stack(colonnes, 1)


def grille_candidats(t, b, metaux, z=None):
    """Coût de tous les candidats de la grille, comme `couts`, avec les mesures saturées en bornes basses."""
    n_points = len(t["n0"])
    A, B0, B1, d00, d01, d11 = (b[c] for c in ("A", "B0", "B1", "d00", "d01", "d11"))
    forces = aj.FORCES[aj.FORCES <= aj.F0_DIELECTRIQUE_MAX] if metaux else aj.FORCES
    s = torch.as_tensor(forces, dtype=torch.float64, device=A.device)[None, :, None]
    sm = torch.as_tensor(aj.FORCES_METAL, dtype=torch.float64, device=A.device)[None, :, None]
    avec_z = z is not None and len(z["obs"]) > 0
    e, x0, x1 = resoudre(B0, B1, d00, d01, d11)
    mat = (A - e).sum(1, keepdim=True)
    if avec_z:
        mat = mat + censure(z, torch.zeros_like(z["w"]), torch.zeros_like(x0), x0, x1, n_points)[:, None]
    gris, metal = [mat], []
    for alpha in aj.ALPHAS:
        g = ggx(b["nl"], b["nv"], b["nh"], float(alpha))
        G, H0, H1, C = (x[:, None] for x in sommes_lobe(t, b, g))
        e, x0, x1 = resoudre(B0[:, None] - s * H0, B1[:, None] - s * H1, d00[:, None], d01[:, None], d11[:, None])
        reste = (A[:, None] - 2 * s * C + s * s * G - e).sum(2)
        gz = g[z["obs"], z["led"]] if avec_z else None
        if avec_z:
            reste = reste + censure(z, gz, s.expand(n_points, -1, 3), x0, x1, n_points)
        gris.append(reste)
        if metaux:
            canaux = A[:, None] - 2 * sm * C + sm * sm * G
            if avec_z:
                manque = torch.clamp(z["m"][:, None] - sm * gz[:, None, None], min=0)
                canaux = canaux.index_add(0, z["point"], manque * manque * z["w"][:, None, None])
            metal.append(canaux.float())
            gris.append(metal[-1].sum(2).double())
    return torch.cat(gris, 1), (torch.stack(metal, 1) if metaux else None)


def meilleur_candidat(gris, metal, cand):
    """Le candidat le moins coûteux de chaque point : rugosité, force par canal, métal."""
    j = gris.argmin(1)
    alpha, s, est_metal = cand[j, 0], cand[j, 1][:, None].expand(-1, 3).clone(), cand[j, 2] > 0
    if metal is not None:
        par_canal, k = metal.double().min(2)
        total, a = par_canal.sum(2).min(1)
        mieux = total < gris.gather(1, j[:, None])[:, 0]
        alphas = torch.as_tensor(aj.ALPHAS, dtype=torch.float64, device=gris.device)
        forces = torch.as_tensor(aj.FORCES_METAL, dtype=torch.float64, device=gris.device)
        alpha = torch.where(mieux, alphas[a], alpha)
        s = torch.where(mieux[:, None], forces[k[torch.arange(len(a)), a]], s)
        est_metal = est_metal | mieux
    return alpha, s, est_metal


def prediction_grise(t, b, alpha, s, est_metal):
    """Moyenne sur les canaux de la prédiction du candidat de chaque point, pour chaque mesure."""
    i = t["i"]
    a = torch.nan_to_num(alpha, nan=1.0)[i][:, None]
    g = torch.where(torch.isnan(alpha)[i][:, None], torch.zeros_like(b["w"]), ggx(b["nl"], b["nv"], b["nh"], a))
    G, H0, H1, C = sommes_lobe(t, b, g)
    _, x0, x1 = resoudre(b["B0"] - s * H0, b["B1"] - s * H1, b["d00"], b["d01"], b["d11"])
    x0, x1 = (torch.where(est_metal[:, None], torch.zeros_like(x), x).mean(1) for x in (x0, x1))
    return s.mean(1)[i][:, None] * g + x0[i][:, None] * b["f0"] + x1[i][:, None] * b["f1"]


def residu_relatif(t, p_gris, plancher):
    gris = torch.clamp(t["gris"].double(), min=0)
    return (gris - p_gris) / (torch.maximum(gris, p_gris) + plancher)


def poids_robustes(t, p_gris, plancher, echelle):
    """Poids relatifs symétriques, et retrait progressif des mesures très en dessous de la prédiction (ombres manquées)."""
    gris = torch.clamp(t["gris"].double(), min=0)
    r = residu_relatif(t, p_gris, plancher)
    sombre = torch.clamp(-r, min=0) / (SEUIL_ABERRANT * echelle)
    return 1.0 / ((torch.maximum(gris, p_gris) + plancher) ** 2 * (1 + sombre * sombre))


def normales_des_pics(t, n, p_gris, ok_angles, rangs=3):
    """Pour chaque point, les bissectrices des mesures qui dépassent le plus la prédiction, près de la normale de base."""
    i, n_points = t["i"], len(n)
    h = normer(t["l64"] + t["v"][:, None])
    proche = torch.einsum("nki,ni->nk", h, n[i]) > math.cos(math.radians(CONE_PIC))
    exces = torch.where((t["valide"] | t["sature"]) & ok_angles & proche, t["gris"].double() - p_gris, -torch.inf)
    numeros = torch.arange(len(i), device=i.device)
    sorties = []
    for _ in range(rangs):
        par_obs, led = exces.max(1)
        maxi = torch.full((n_points,), -torch.inf, dtype=torch.float64, device=i.device).scatter_reduce_(0, i, par_obs, "amax")
        gagne = (par_obs == maxi[i]) & (par_obs > 0)
        obs = torch.full((n_points,), -1, dtype=torch.long, device=i.device).scatter_reduce_(0, i[gagne], numeros[gagne], "amax")
        a_un_pic = obs >= 0
        o = torch.clamp(obs, min=0)
        sorties.append(torch.where(a_un_pic[:, None], h[o, led[o]], n))
        exces[o[a_un_pic], led[o][a_un_pic]] = -torch.inf
    return sorties


def grille_normales(n):
    """Normales voisines de la normale de base, et leur écart en degrés : [directions, points, 3] et [directions]."""
    x, y = (torch.tensor(a, dtype=torch.float64, device=n.device) for a in ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0]))
    t1 = normer(torch.linalg.cross(n, torch.where(n[:, :1].abs() < 0.9, x, y)))
    t2 = torch.linalg.cross(n, t1)
    liste, ecarts = [n], [0.0]
    for rayon, nombre in RAYONS_GRILLE:
        for k in range(nombre):
            phi = 2 * math.pi * k / nombre
            liste.append(normer(n + math.tan(math.radians(rayon)) * (math.cos(phi) * t1 + math.sin(phi) * t2)))
            ecarts.append(rayon)
    return liste, ecarts


@torch.no_grad()
def preparer_robuste(d, m, metaux=True, device=None, lot=LOT, plancher=0.02, rasant=0.2, k_max=6):
    """Étapes 1 à 4 de la chaîne révisée : normales de base, coûts robustes, matériaux, normale affinée par matériau.

    Renvoie les sorties de `preparer` (coûts de la grille à la normale de base ou au pic), plus `choisis` (les
    matériaux candidats, au plus `k_max`), `cout_materiaux` [points, matériaux] à la normale affinée, et
    `ecart_normale` [points, matériaux], l'écart en degrés entre la normale affinée et la normale de base.
    """
    device = appareil(device)
    tranches = lots(d["i"], lot)
    essais, residus = [], []
    for a, b in tranches:
        t = tenseurs(d, m, a, b, device)
        ns = [affiner_normales(t, s) for s in SIGMAS[:4]]
        essais.append(ns)
        residus.append(torch.stack([residu(t, prediction(t, n, s)) for n, s in zip(ns, SIGMAS[:4])]).cpu())
    medianes = np.nanmedian(torch.cat(residus, 1).numpy(), axis=1)
    j = min(range(4), key=lambda k: float(medianes[k]))
    sigma = SIGMAS[j]
    cand = torch.as_tensor(candidats(metaux), dtype=torch.float64, device=device)

    # passe 1 : coûts d'origine, meilleur candidat de chaque point, échelle des résidus de l'objet
    etat, echantillon = [], []
    for (a, b), ns in zip(tranches, essais):
        t = tenseurs_robustes(d, m, a, b, device)
        n, par_diffus, par_reflet = normales(t, sigma, ns[j])
        nl, nv, _ = angles(t, n)
        ok_angles = (nl > rasant) & (nv > rasant)
        ok = t["valide"] & ok_angles
        bb = bases(t, n, (1.0 / (torch.clamp(t["gris"], min=0) + plancher) ** 2).double(), ok)
        gris, metal = grille_candidats(t, bb, metaux)
        alpha, s, est_metal = meilleur_candidat(gris, metal, cand)
        r = residu_relatif(t, prediction_grise(t, bb, alpha, s, est_metal), plancher)[ok]
        echantillon.append(r[:: max(1, len(r) // 200_000)].cpu())
        etat.append((n, alpha, s, est_metal, par_diffus, par_reflet))
    r = torch.cat(echantillon).numpy()
    echelle = max(float(1.4826 * np.median(np.abs(r - np.median(r)))), 1e-3)

    # passe 2 : coûts robustes de la grille. Les lobes nets sont aussi essayés à la normale du pic le plus fort
    nets = [k for k, alpha in enumerate(aj.ALPHAS) if alpha <= ALPHA_NET]
    par_alpha = len(candidats(metaux)) // len(aj.ALPHAS)
    sorties, garde = [], []
    for (a, b), (n, alpha, s, est_metal, par_diffus, par_reflet) in zip(tranches, etat):
        t = tenseurs_robustes(d, m, a, b, device)
        nl, nv, _ = angles(t, n)
        ok_angles = (nl > rasant) & (nv > rasant)
        ok = t["valide"] & ok_angles
        bb = bases(t, n, (1.0 / (torch.clamp(t["gris"], min=0) + plancher) ** 2).double(), ok)
        p_gris = prediction_grise(t, bb, alpha, s, est_metal)
        w = poids_robustes(t, p_gris, plancher, echelle)
        bb = bases(t, n, w, ok)
        gris, metal = grille_candidats(t, bb, metaux, satures(t, bb, ok_angles, plancher))
        pics = normales_des_pics(t, n, p_gris, ok_angles)
        bp = bases(t, pics[0], w, ok)
        gris_p, metal_p = grille_candidats(t, bp, metaux, satures(t, bp, ok_angles, plancher))
        for k in nets:
            c = slice(1 + k * par_alpha, 1 + (k + 1) * par_alpha)
            mieux = gris_p[:, c].min(1).values < gris[:, c].min(1).values
            gris[:, c] = torch.where(mieux[:, None], gris_p[:, c], gris[:, c])
            if metaux:
                metal[:, k] = torch.where(mieux[:, None, None], metal_p[:, k], metal[:, k])
        n_mesures = somme(t["i"], ok.sum(1), len(n))
        sorties.append([x.cpu().numpy() if x is not None else None for x in (gris, metal, n_mesures, n, par_diffus, par_reflet)])
        garde.append((n, w.float().cpu(), [p.cpu() for p in pics]))
    gris, metal, n_mesures, n_base, par_diffus, par_reflet = (np.concatenate(x) if x[0] is not None else None for x in zip(*sorties))
    cout = aj.Couts(gris, metal) if metaux else gris
    cand_np = candidats(metaux)
    assez = n_mesures >= 30
    choisis = aj.regrouper(cout[assez], k_max)[-1][1]
    mats = [aj.decrire(c, cand_np) for c in dict.fromkeys(choisis)]

    # passe 3 : pour chaque matériau retenu, la normale de chaque point est affinée sur une grille et sur ses pics
    profils, ecarts = [], []
    for (a, b), (n, w, pics) in zip(tranches, garde):
        t = tenseurs_robustes(d, m, a, b, device)
        w = w.to(device).double()
        nl, nv, _ = angles(t, n)
        ok_angles = (nl > rasant) & (nv > rasant)
        ok = t["valide"] & ok_angles
        nm = torch.clamp(somme(t["i"], ok.sum(1), len(n)), min=1)[:, None]
        liste, angles_deg = grille_normales(n)
        for p in pics:
            p = p.to(device)
            liste.append(p)
            angles_deg.append(torch.rad2deg(torch.acos(torch.clamp((p * n).sum(1), -1, 1))))
        meilleur = torch.full((len(n), len(mats)), torch.inf, dtype=torch.float64, device=device)
        ecart = torch.zeros_like(meilleur)
        for nj, aj_deg in zip(liste, angles_deg):
            bb = bases(t, nj, w, ok)
            c = cout_materiaux(t, bb, mats, satures(t, bb, ok_angles, plancher))
            aj_deg = torch.as_tensor(aj_deg, dtype=torch.float64, device=device) * torch.ones(len(n), dtype=torch.float64, device=device)
            c = torch.clamp(c, min=1e-300) * torch.exp((aj_deg[:, None] / SIGMA_NORMALE) ** 2 / nm)
            mieux = c < meilleur
            meilleur = torch.where(mieux, c, meilleur)
            ecart = torch.where(mieux, aj_deg[:, None].expand_as(ecart), ecart)
        profils.append(meilleur.cpu().numpy())
        ecarts.append(ecart.cpu().numpy())
    return {
        "cout": cout,
        "candidats": cand_np,
        "n_mesures": n_mesures.astype(np.int64),
        "sigma": sigma,
        "info_normales": {"par_le_diffus": float(par_diffus.mean()), "par_le_reflet": float(par_reflet.mean())},
        "normales": n_base,
        "materiaux": mats,
        "cout_materiaux": np.concatenate(profils),
        "ecart_normale": np.concatenate(ecarts),
        "echelle_residu": echelle,
    }

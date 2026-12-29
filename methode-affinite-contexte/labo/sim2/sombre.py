"""Loi `sombre` (E093) : les objets de la loi v2, faits de matières très sombres qui ne diffèrent que par la finition et le relief.

Au moins deux matières non métalliques d'albédo `ALBEDO`, souvent de la même teinte. Une même matière existe parfois en deux teintes. Les veines et les
mouchetures ne sont que de la couleur. Dans un tiers des scènes, un métal clair est à nu en petites zones ou en petites pièces."""

import colorsys
import math

import numpy as np

from labo.sim2 import matieres as M
from labo.sim2.habillage import tirer

ALBEDO = (0.003, 0.05)  # luminance diffuse, tirée en log uniforme. `log_base` vaut environ log(albédo / pi)
MEME_TEINTE = 0.55      # part des matières qui reprennent la teinte d'une autre : environ 40 % des paires ont la même
DEUX_TEINTES = 0.3      # part des matières sombres peintes en deux teintes
METAL = 1 / 3           # part des scènes avec du métal clair

# Familles de la loi v2 gardées (objets à vraies pièces, socle, groupes, formes, récipients), avec leur poids
FAMILLES = {"pieces_usage": 12, "pieces_tout": 10, "pieces_cuisine": 8, "pieces_jouet": 5, "pieces_metal": 5, "socle_figurine": 10, "nature_morte": 10, "forme_abstraite": 8,
            "pierre_galet": 4, "recipient": 10, "objet_usage": 10, "cuisine": 5, "echantillons": 6, "bois_meuble": 3}

# Matières sombres : poids, sorte de `M.SORTES`, et ce qui la change. `veines` : chance d'une veine ou de mouchetures
TYPES = {
    "pierre_polie": (2.0, "pierre_polie", {}, 0.8),
    "pierre_brute": (0.6, "pierre_brute", {}, 0.6),
    "patine": (1.5, "laque", dict(nom="patine", sur="patine", r=(0.25, 0.7), sigma=(0.1, 0.5), vernis=0.0, tuiles=("fonderie", "sable", "martele", "pierre_grenue", "peau_orange")), 0.5),
    "plastique_brillant": (1.5, "plastique_brillant", {}, 0.1),
    "plastique_satine": (1.0, "plastique_satine", {}, 0.1),
    "plastique_mat": (1.5, "plastique_mat", {}, 0.1),
    "caoutchouc": (1.5, "caoutchouc", {}, 0.1),
    "cuir_lisse": (0.7, "cuir_lisse", {}, 0.2),
    "cuir_graine": (0.7, "cuir_graine", {}, 0.2),
    "bois_brut": (0.6, "bois_brut", {}, 0.7),
    "bois_cire": (0.8, "bois_cire", {}, 0.7),
    "bois_verni": (0.6, "bois_verni", {}, 0.7),
    "laque": (1.2, "laque", {}, 0.15),
    "email": (0.8, "email", {}, 0.3),
    "fonte_peinte": (1.0, "laque", dict(nom="fonte_peinte", sur="peinture", r=(0.15, 0.65), vernis=0.0, tuiles=("fonderie", "sable", "peau_orange")), 0.2),
    "tissu": (1.0, "tissu", {}, 0.1),
    "tissu_duveteux": (0.5, "tissu_duveteux", {}, 0.1),
}


def matiere(alea, pas):
    """Une matière sombre neuve, et sa chance d'être veinée."""
    nom = alea.choices(list(TYPES), [p for p, *_ in TYPES.values()])[0]
    _, sorte, change, veines = TYPES[nom]
    m = M.substance(alea, sorte, pas)
    if change:
        m |= {"nom": change["nom"], "sur": change["sur"], "r": alea.uniform(*change["r"]), "vernis": change["vernis"], "sigma": alea.uniform(*change.get("sigma", (0.0, 0.0)))}
        m["A"] = M.tirer_tuile(alea, m["sur"], change["tuiles"], 0.0) if alea.random() < 0.8 else None
    m["sss_mm"], m["finitions"] = 0.0, m["finitions"] if m["A"] else 0
    return m, veines


def teinte_sombre(alea):
    l = math.exp(alea.uniform(*map(math.log, ALBEDO)))
    s = alea.uniform(0.0, 0.2) if alea.random() < 0.5 else alea.uniform(0.2, 0.7)
    c = np.array(colorsys.hsv_to_rgb(alea.random(), s, 1.0)) + 0.02
    return l * c / c.mean()


def assortiment(alea, pas):
    """2 à 5 matières séparables deux à deux, au moins deux sombres et non métalliques. Le métal clair, s'il y en a, est la dernière."""
    avec_metal = alea.random() < METAL
    K = alea.choices([2, 3, 4, 5], [0.34, 0.34, 0.2, 0.12])[0]
    n = max(2, K - avec_metal)
    for _ in range(50):
        mats, veines = [], []
        for _ in range(60 * n):
            if len(mats) == n:
                break
            m, v = matiere(alea, pas)
            if all(M.separables(m, x, pas) for x in mats):
                mats.append(m), veines.append(v)
        if len(mats) >= 2:
            break
    if avec_metal:
        for _ in range(100):
            m = tirer(alea, "metal", pas)
            if m["nom"] not in ("fer_noirci", "acier_bleui") and sum(m["f0"]) / 3 > 0.45 and all(M.separables(m, x, pas) for x in mats):
                mats.append(m), veines.append(0.0)
                return mats, veines, len(mats) - 1
    return mats, veines, None


def aires(m):
    return np.linalg.norm(np.cross(m.v[m.f[:, 1]] - m.v[m.f[:, 0]], m.v[m.f[:, 2]] - m.v[m.f[:, 0]]), axis=1)


def habiller(m, alea, h, pas, taille, famille, dedans):
    """Pose `m.mat` et `m.teinte` sur la géométrie `m`. Rend (substances, palette, chance de veines de chaque substance)."""
    from labo.sim2.usine import couper

    mats, veines, metal = assortiment(alea, pas)
    sombres = len(mats) - (metal is not None)
    unite = getattr(m, "slot", m.piece)  # emplacements de matière d'un modèle à pièces, sinon ses pièces
    n = int(unite.max()) + 1
    aire = np.bincount(unite, aires(m), n)
    ordre = [int(u) for u in np.argsort(-aire) if aire[u] > 0]
    petites = []
    if metal is not None and len(ordre) > 2 and alea.random() < 0.5:  # des pièces de métal clair : les plus petites
        petites = ordre[-alea.randint(1, max(1, len(ordre) // 3)) :]
        ordre = ordre[: -len(petites)]
    if famille == "recipient":
        a = alea.randrange(2)
        m.mat = np.full(len(m.f), a)
        couper(m, dedans)
        m.mat = np.where(dedans(m.v[m.f].mean(1)) > 0, 1 - a, m.mat)
        for k in range(2, sombres):
            zoner(alea, h, m, taille, pas, k)
    elif len(ordre) >= 2 and (famille == "socle_figurine" or alea.random() < 0.8):
        t = np.zeros(n, int)
        rang = alea.sample(range(sombres), sombres)
        if famille == "socle_figurine":  # le socle, dernier emplacement, a sa matière
            socle = n - 1
            t[:] = rang[1]
            t[socle] = rang[0]
        else:
            for r, u in enumerate(ordre):
                t[u] = rang[r] if r < sombres and (r < 2 or alea.random() < 0.8) else alea.randrange(sombres)
        t[petites] = metal if metal is not None else 0
        m.mat = t[unite]
        for k in range(sombres):  # les matières sans pièce prennent une zone
            if not (m.mat == k).any():
                zoner(alea, h, m, taille, pas, k)
    else:
        m.mat = np.zeros(len(m.f), int)
        for k in range(1, sombres):
            zoner(alea, h, m, taille, pas, k)
    for k in (0, 1):  # les deux premières doivent se voir
        a = aires(m)
        if a[m.mat == k].sum() < 0.08 * a.sum():
            zoner(alea, h, m, taille, pas, k)
    if metal is not None and not (m.mat == metal).any():
        fin = alea.random() < 0.6
        for _ in range(alea.randint(1, 3)):
            zoner(alea, h, m, taille, pas, metal, (0.02, 0.2) if not fin else (0.01, 0.2), fin)

    # Couleurs : une teinte par matière, souvent la même qu'une autre, puis parfois une seconde teinte pour la même matière
    palette = []
    for k in range(len(mats)):
        palette.append(palette[alea.randrange(k)] * math.exp(alea.uniform(-0.05, 0.05)) if k and alea.random() < MEME_TEINTE else teinte_sombre(alea))
    m.teinte = m.mat.copy()
    for k in range(sombres):
        if alea.random() >= DEUX_TEINTES:
            continue
        autres = [palette[j] for j in range(sombres) if j != k and abs(math.log(palette[j].mean() / palette[k].mean())) > 0.4]
        if autres and alea.random() < 0.4:  # la teinte d'une autre matière : la couleur trompe alors
            c = alea.choice(autres)
        else:
            for _ in range(20):
                c = teinte_sombre(alea)
                if abs(math.log(c.mean() / palette[k].mean())) > 0.5:
                    break
        palette.append(c)
        zoner(alea, h, m, taille, pas, len(palette) - 1, (0.2, 0.65), False, "teinte", lambda: m.mat == k)
    return mats, np.array(palette), veines


def zoner(alea, h, m, taille, pas, valeur, part=(0.12, 0.5), fin=False, nom="mat", ou=None):
    """Découpe une zone de la surface (ou des seules faces `ou()`) et lui donne `valeur`."""
    from labo.sim2.usine import couper, zone

    if len(m.f) >= 420_000:
        return
    for _ in range(30):
        champ = zone(alea, h, m, taille, fin, pas)[1]
        ici = ou() if ou else np.ones(len(m.f), bool)
        a = aires(m) * ici
        if part[0] <= a[champ(m.v[m.f].mean(1)) > 0].sum() / max(a.sum(), 1e-9) <= part[1]:
            break
    else:
        return
    couper(m, champ, ou() if ou else None)
    dedans = champ(m.v[m.f].mean(1)) > 0
    setattr(m, nom, np.where(dedans & (ou() if ou else True), valeur, getattr(m, nom)))


def veiner(alea, h, m, geo, mats, veines, taille, forces=(0.15, 0.45)):
    """Veines et mouchetures de faible contraste, aux coins des faces : de la couleur seulement, la matière et son étiquette ne changent pas."""
    from labo.sim2.usine import bruit

    X = m.v[m.f.reshape(-1)]
    rho = geo["rho"].astype(np.float64)
    e = np.repeat(m.mat, 3)
    for k, x in enumerate(mats):
        if x is None or x["metal"] or alea.random() >= veines[k]:
            continue
        P = X[e == k]
        force = alea.choice([-1, 1]) * alea.uniform(*forces)
        if alea.random() < 0.6:  # veines : le long des zéros d'un bruit étiré
            b = bruit(h, taille * alea.uniform(0.3, 1.0), 3, alea.choice([1, 3, 5]))(P)
            q = np.exp(-((b / alea.uniform(0.08, 0.3)) ** 2))
        else:  # mouchetures
            q = 1 / (1 + np.exp(-(bruit(h, alea.uniform(4, 15), 2)(P) - alea.uniform(0.3, 1.2)) * 5))
        rho[e == k] *= np.exp(force * q)[:, None]
    geo["rho"] = np.clip(rho, 0.002, 0.95).astype(np.float16)

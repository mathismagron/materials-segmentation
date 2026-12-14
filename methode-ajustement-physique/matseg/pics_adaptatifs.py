"""E042. Les pics décident du nombre, une descente adaptative place les frontières.

Le nombre de groupes et leur taux de pics viennent d'E037, sans changement : seuil absolu, exposition corrigée par
classe d'angle, modes des fenêtres d'E020 F. Seule la descente au point change. Les fenêtres fixes de 2 000 mesures
d'E020 mélangent les deux côtés d'une frontière sur une soixantaine de points. On les remplace par l'approche de
propagation et séparation de Polzehl et Spokoiny (2006, https://doi.org/10.1007/s00440-005-0464-1), pour un taux de
Poisson constant par morceaux avec exposition :

- chaque point part de ses seuls comptes, puis réunit à chaque pas 1,25 fois plus de voisins
- le poids d'un voisin baisse avec la distance (noyau 1 - u, u carré de la distance réduite) et avec l'écart de
  vraisemblance entre les deux taux estimés au pas précédent, N_i KL(theta_i, theta_j) / lambda, noyau exp(-s) tronqué
  à 5. N_i est l'exposition déjà réunie autour du point. Le seuil s'adapte donc tout seul à la quantité de preuve,
  ce qui manquait à la coupe de graphe d'E019 (un même `lam` pour 0,034 nat et 0,46 nat par mesure)
- lambda est le quantile à 0,99 de la loi du chi-deux à un degré de liberté, valeur par défaut de l'article en 2D.
  Il n'est réglé sur aucune scène
- pas d'étape de mémoire (version simplifiée étudiée par Becker et Mathé, 2013, https://doi.org/10.1214/13-ejs860)
- voisins limités à `pics.POINTS_PAR_MORCEAU`, la borne des fenêtres d'E020, et pas de voisin de normale opposée
  (convention de `ajustement.graphe_voisins`, E015)

Chaque point qui a au moins une mesure dans la bande du reflet prend le groupe dont le taux est le plus proche de son
estimation, au sens de la même divergence. Les autres prennent le groupe du plus proche point qui en a une (E038).

`segmenter_hybride` garde le nombre des pics mais prend les étiquettes de la chaîne d'E016 à ce nombre de matériaux,
sur son propre chemin de retraits.

    python -m matseg.controle_couleur s04_facettes_d8 s05_rock_d8 lego_d8 rock_d8 --etendu --courbe --sortie runs/E042 --methodes ...
"""

import numpy as np
from scipy.spatial import cKDTree
from scipy.stats import chi2

from matseg import descente, groupes, pics, pics_angles

CROISSANCE = 1.25
LAMBDA = float(chi2.ppf(0.99, 1))
TRONCATURE = 5.0
LOT = 1000
_PREPARATIONS = {}


def kl(a, b):
    """Divergence de Kullback-Leibler entre deux lois de Poisson de taux a et b, par unité d'exposition."""
    a, b = np.maximum(a, 0.0), np.maximum(b, 1e-300)
    return np.where(a > 0, a * np.log(np.maximum(a, 1e-300) / b), 0.0) - a + b


def voisins(tous, normales, k_max):
    """Plus proches voisins de chaque point, lui-même en premier. Un voisin de normale opposée est retiré."""
    k_max = min(k_max, len(tous))
    arbre = cKDTree(tous)
    distance, indice = np.empty((len(tous), k_max), np.float32), np.empty((len(tous), k_max), np.int32)
    for a in range(0, len(tous), LOT):  # par lots : à 20 000 points, la requête entière dépasse 0,8 Go
        d, j = arbre.query(tous[a : a + LOT], k_max)
        d, j = d.reshape(-1, k_max), j.reshape(-1, k_max)
        if normales is not None:
            # À 20 000 points, normales[indice] hors de la boucle prendrait à lui seul 1,2 Go.
            oppose = (normales[j] * normales[a : a + LOT, None]).sum(2) <= 0
            d[oppose] = np.inf
        distance[a : a + LOT], indice[a : a + LOT] = d, j
    return distance, indice


def propager(R, K, tous, normales=None, k_max=pics.POINTS_PAR_MORCEAU, lam=LAMBDA, croissance=CROISSANCE):
    """Taux estimé et exposition réunie de chaque point, par propagation et séparation.

    `R` : exposition de chaque point (zéro s'il n'est pas vu), `K` : ses pics. Renvoie theta, N et le nombre de pas.
    """
    R, K = np.asarray(R, float), np.asarray(K, float)
    distance, indice = voisins(tous, normales, k_max)
    n = len(R)
    N, S = R.copy(), K.copy()
    theta = np.where(N > 0, S / np.maximum(N, 1e-300), 0.0)
    k, pas = 1, 0
    while k < distance.shape[1]:
        k = min(distance.shape[1], max(k + 1, int(np.ceil(k * croissance))))
        pas += 1
        N_nouv, S_nouv = np.empty(n), np.empty(n)
        for a in range(0, n, LOT):
            b = min(n, a + LOT)
            d, j = distance[a:b, :k], indice[a:b, :k]
            h = d[:, -1:].astype(float)
            h = np.where(np.isfinite(h), h, np.nanmax(np.where(np.isfinite(d), d, np.nan), 1, keepdims=True))
            u = (d / np.maximum(h, 1e-12)) ** 2
            loc = np.where(np.isfinite(d), np.clip(1 - u, 0, None), 0.0)
            loc[:, 0] = 1.0
            ni = N[a:b, None]
            nu = 1 / (2 * np.maximum(ni, 1e-12))
            tj = (1 - nu) * theta[j] + nu * theta[a:b, None]
            s = np.where(ni > 0, ni * kl(theta[a:b, None], tj) / lam, 0.0)
            w = loc * np.where(s <= TRONCATURE, np.exp(-s), 0.0)
            N_nouv[a:b], S_nouv[a:b] = (w * R[j]).sum(1), (w * K[j]).sum(1)
        N, S = N_nouv, S_nouv
        theta = np.where(N > 0, S / np.maximum(N, 1e-300), 0.0)
    return theta, N, pas


def affecter(theta, R, taux, tous):
    """Groupe de taux le plus proche, au sens de KL, pour les points avec mesure. Plus proche voisin pour les autres."""
    z = np.zeros(len(tous), int)
    mesure = R > 0
    if len(taux) < 2 or not mesure.any():
        return z
    z[mesure] = kl(theta[mesure, None], np.asarray(taux)[None]).argmin(1)
    if not mesure.all():
        z[~mesure] = z[mesure][cKDTree(tous[mesure]).query(tous[~mesure])[1]]
    return z


def taux_e037(d, m, tous, vus, corriger=True):
    """Comptes par point de tous les points, et taux des groupes d'E037, à l'identique (seuil absolu)."""
    s = pics.mesurer(d, m, doublement=False)
    return taux_depuis_pics(s, tous, vus, corriger)


def taux_depuis_pics(s, tous, vus, corriger=True):
    """Permet à E044 de relever les expositions brutes sans recalculer les pics."""
    n = int(vus.sum())
    c = descente.compter(s, n)
    if corriger:
        c["R"], _ = pics_angles.exposition(s, n)
    R, K = np.zeros(len(tous)), np.zeros(len(tous))
    R[vus], K[vus] = c["R"], c["K"]
    if c["R"].sum() < pics.MESURES_MINI:
        return R, K, np.array([pics.TAUX_PLANCHER])
    plancher = max(pics.TAUX_PLANCHER, float(c["Kt"].sum() / max(c["Rt"].sum(), 1)))
    f = descente.fenetres(tous, vus, c)
    return R, K, groupes.modes(f, f["R"], f["K"], plancher)


def segmenter(d, m, tous, vus, normales=None, *, corriger=True):
    R, K, taux = taux_e037(d, m, tous, vus, corriger)
    info = {"taux_des_groupes": np.round(taux, 6).tolist()}
    if len(taux) < 2:
        return np.zeros(len(tous), int), info
    theta, N, pas = propager(R, K, tous, normales)
    z = affecter(theta, R, taux, tous)
    info.update(pas=pas, points_avec_mesure=int((R > 0).sum()))
    return np.unique(z, return_inverse=True)[1].ravel(), info


def segmenter_hybride(d, m, tous, vus, normales=None, device="cpu"):
    """Nombre de matériaux des pics d'E037, étiquettes de la chaîne d'E016 à ce nombre, plus proche voisin vu ensuite."""
    from matseg import ajustement as aj
    from matseg import calcul, chaine

    _, _, taux = taux_e037(d, m, tous, vus)
    k = len(taux)
    info = {"k_pics": k}
    if k < 2:
        return np.zeros(len(tous), int), info
    cle = (id(d), m.shape, float(np.asarray(m).ravel()[::9973].sum()))
    if cle not in _PREPARATIONS:
        # `e042_hybride` puis `e043_combine` sur les mêmes mesures : une seule fois la partie lente d'E016.
        _PREPARATIONS.clear()
        _PREPARATIONS[cle] = calcul.preparer_robuste(d, m, True, device)
    prep = _PREPARATIONS[cle]
    C, nm = np.maximum(prep["cout_materiaux"], 1e-300), prep["n_mesures"]
    u = np.zeros((len(tous), C.shape[1]))
    u[vus] = 0.5 * nm[:, None] * np.log(C / C.min(1, keepdims=True))
    graphe = aj.graphe_voisins(tous, chaine.VOISINS)
    chemin = chaine.chemin_d_elagage(u, graphe, chaine.LAM, 0.5 * np.median(nm))
    gardes, z, _ = min(chemin, key=lambda c: abs(len(c[0]) - k))
    if (~vus).any():
        z = z.copy()
        z[~vus] = z[vus][cKDTree(tous[vus]).query(tous[~vus])[1]]
    info.update(k_e016_candidats=len(chemin[0][0]), materiaux=[[round(float(x), 3) for x in prep["materiaux"][j]] for j in gardes])
    return np.unique(z, return_inverse=True)[1].ravel(), info


def exposes(d, m, tous, vus):
    """Points qui ont au moins une mesure à moins de `pics.CONE` du reflet (même définition que le contrôle)."""
    s = pics.mesurer(d, m, doublement=False)
    x = np.zeros(len(tous), bool)
    x[np.flatnonzero(vus)[np.unique(s["point"][s["reflet"]])]] = True
    return x


def completer(z, x, tous):
    """Garde les étiquettes des points exposés `x`, et donne aux autres celle du plus proche point exposé."""
    z = np.asarray(z).copy()
    if x.any() and not x.all():
        z[~x] = z[x][cKDTree(tous[x]).query(tous[~x])[1]]
    return np.unique(z, return_inverse=True)[1].ravel()


def segmenter_combine(d, m, tous, vus, normales=None, device="cpu"):
    """E043. Nombre des pics d'E037, étiquettes d'E016 à ce nombre sur les points exposés au reflet, plus proche
    point exposé ailleurs. E016 n'a de preuve de matière qu'aux points qui voient un reflet."""
    z, info = segmenter_hybride(d, m, tous, vus, normales, device)
    if info["k_pics"] < 2:
        return z, info
    x = exposes(d, m, tous, vus)
    info["points_exposes"] = int(x.sum())
    return completer(z, x, tous), info


def deriver_combine(dossier):
    """E043 sur le contrôle, sans refaire E016 : `completer` appliqué aux étiquettes d'`e042_hybride` en cache.

    Identique à `segmenter_combine`, qui appelle la même chaîne sur les mêmes mesures. Écrit `<coloration>_e043_combine.npy`.
    """
    from pathlib import Path

    dossier = Path(dossier)
    tous = np.load(dossier / "points.npy")
    for scene in (p for p in dossier.iterdir() if p.is_dir()):
        for f in scene.glob("*_e042_hybride.npy"):
            nom = f.name.split("_", 1)[0]
            x = scene / f"expose_{nom}.npy"
            if x.exists():
                np.save(scene / f"{nom}_e043_combine.npy", completer(np.load(f), np.load(x), tous))

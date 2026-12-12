"""Ajustement physique par objet : lobes de reflet partagés, couleur diffuse de chaque point éliminée par le calcul.

Un matériau candidat est un couple (rugosité GGX, force du reflet). Pour un point et un candidat, le modèle est
linéaire en la couleur diffuse du point : la meilleure couleur se calcule directement, et le coût du candidat est le
résidu qui reste. La couleur ne peut donc pas peser sur le choix du matériau.

Le diffus d'Oren-Nayar s'écrit n·l × (A + B t) : il est linéaire en deux fonctions, n·l et n·l × t. Avec
`diffus_libre`, chaque point a un coefficient libre sur chacune, par canal. Sa rugosité de diffus est alors
éliminée comme sa couleur, sans grille.
"""

import numpy as np
from scipy.spatial import cKDTree

from matseg.diffus import oren_nayar
from matseg.mesures import normer

ALPHAS = np.geomspace(0.05, 0.8, 13)
FORCES = np.geomspace(0.005, 1.0, 16)  # ponytail: échelle de la simulation, à rapporter à l'échelle des images sur le réel


def angles(d, n):
    """n·l, n·v et n·h de chaque mesure pour une normale par point."""
    ni = n[d["i"]].astype(np.float32)
    v = d["v"].astype(np.float32)
    nl = np.einsum("nki,ni->nk", d["l"], ni)
    nv = np.clip((v * ni).sum(1), 1e-3, None)[:, None]
    nh = np.einsum("nki,ni->nk", normer(d["l"] + v[:, None]), ni)
    return nl, nv, nh


def ggx(nl, nv, nh, alpha):
    """Reflet GGX multiplié par n·l, sans Fresnel : D G / (4 n·v), masquage de Smith. Nul si la LED est derrière."""
    a2 = alpha * alpha
    D = a2 / (np.pi * (nh * nh * (a2 - 1) + 1) ** 2)
    c = np.clip(nl, 1e-3, None)
    g = (2 * c / (c + np.sqrt(a2 + (1 - a2) * c * c))) * (2 * nv / (nv + np.sqrt(a2 + (1 - a2) * nv * nv)))
    return np.where(nl > 0, D * g / (4 * nv), 0.0)


def diffus(nl, nv, lv, sigma):
    """Diffus d'albédo 1 multiplié par n·l, de Lambert (sigma = 0) à Oren-Nayar."""
    c = np.clip(nl, 0, None)
    return c * oren_nayar(c, nv, lv, sigma) / np.pi


def explique(b0, b1, d00, d01, d11):
    """Énergie expliquée par deux fonctions de base à coefficients positifs. Une seule compte si d11 est nul."""
    det = d00 * d11 - d01 * d01
    with np.errstate(divide="ignore", invalid="ignore"):
        x0, x1 = (d11 * b0 - d01 * b1) / det, (d00 * b1 - d01 * b0) / det
        seule = np.maximum(np.clip(b0, 0, None) ** 2 / d00, np.where(d11 > 0, np.clip(b1, 0, None) ** 2 / d11, 0.0))
        return np.where((det > 1e-9 * d00 * d11) & (x0 >= 0) & (x1 >= 0), b0 * x0 + b1 * x1, seule)


def couts(d, m, n, ok, sigma=0.0, diffus_libre=False, plancher=None, rasant=0.0):
    """Résidu de chaque point pour chaque candidat. Renvoie les coûts [points, candidats], les candidats et la couleur mate.

    Avec `plancher`, le résidu est relatif : chaque mesure pèse 1 / (valeur + plancher)², ce qui convient à un bruit
    proportionnel au signal et évite que les reflets les plus forts dominent le coût. `rasant` écarte les mesures
    dont n·l ou n·v est sous ce seuil : les modèles de diffus s'y contredisent, et aucun reflet du dôme n'y tombe.
    """
    nl, nv, nh = angles(d, n)
    ok = ok & (nl > rasant) & (nv > rasant)
    point, n_points = np.broadcast_to(d["i"][:, None], ok.shape)[ok], len(n)
    poids = 1.0 if plancher is None else (1.0 / (m.mean(-1) + plancher) ** 2)[ok]

    def somme(x):
        return np.bincount(point, x[ok].astype(np.float64) * poids, n_points)

    if diffus_libre:
        f0 = np.clip(nl, 0, None) / np.pi
        f1 = f0 * np.clip(d["lv"] - nl * nv, 0, None) / np.maximum(np.maximum(nl, nv), 1e-3)
    else:
        f0, f1 = diffus(nl, nv, d["lv"], sigma), np.zeros_like(nl)
    d00, d01, d11 = (x[:, None] for x in (np.maximum(somme(f0 * f0), 1e-30), somme(f0 * f1), somme(f1 * f1)))
    A = np.stack([somme(m[..., c] ** 2) for c in range(3)], 1)
    B0 = np.stack([somme(m[..., c] * f0) for c in range(3)], 1)
    B1 = np.stack([somme(m[..., c] * f1) for c in range(3)], 1)
    candidats, colonnes = [(np.nan, 0.0)], [(A - explique(B0, B1, d00, d01, d11)).sum(1)]
    for alpha in ALPHAS:
        g = ggx(nl, nv, nh, alpha)
        G, H0, H1 = somme(g * g)[:, None], somme(f0 * g)[:, None], somme(f1 * g)[:, None]
        C = np.stack([somme(m[..., c] * g) for c in range(3)], 1)
        for s in FORCES:
            reste = A - 2 * s * C + s * s * G - explique(B0 - s * H0, B1 - s * H1, d00, d01, d11)
            candidats.append((alpha, s))
            colonnes.append(reste.sum(1))
    return np.stack(colonnes, 1), np.array(candidats), np.clip(B0, 0, None) / d00


def regrouper(cout, k_max):
    """Matériaux ajoutés un à un parmi les candidats, puis affinés par alternance.

    Chaque point va au candidat retenu le moins coûteux, chaque groupe reprend le candidat qui le sert le mieux.
    Renvoie, pour k = 1 à k_max : les étiquettes, les candidats retenus et le résidu total.
    """
    choisis, etapes, lignes = [], [], np.arange(len(cout))
    for _ in range(k_max):
        actuel = cout[:, choisis].min(1) if choisis else np.full(len(cout), np.inf)
        choisis = choisis + [int(np.minimum(cout, actuel[:, None]).sum(0).argmin())]
        for _ in range(50):
            etiquettes = cout[:, choisis].argmin(1)
            nouveaux = [int(cout[etiquettes == j].sum(0).argmin()) if (etiquettes == j).any() else c for j, c in enumerate(choisis)]
            if nouveaux == choisis:
                break
            choisis = nouveaux
        etiquettes = cout[:, choisis].argmin(1)
        etapes.append((etiquettes, list(choisis), float(cout[lignes, np.array(choisis)[etiquettes]].sum())))
    return etapes


def nombre_de_materiaux(etapes, gain_mini):
    """Plus petit k tel qu'un matériau de plus réduit le résidu de moins de `gain_mini` fois le résidu plancher."""
    totaux = np.array([e[2] for e in etapes])
    gains = (totaux[:-1] - totaux[1:]) / max(totaux[-1], 1e-30)
    trop_faibles = np.flatnonzero(gains < gain_mini)
    return int(trop_faibles[0]) + 1 if len(trop_faibles) else len(totaux)


def lisser(points, cout, choisis, voisins=20):
    """Étiquettes après mise en commun des coûts de chaque point avec ceux de ses plus proches voisins."""
    # ponytail: voisinage fixe sur le nuage de points, coupe de graphe sur le maillage si les frontières comptent
    proches = cKDTree(points).query(points, voisins)[1]
    return cout[:, choisis][proches].sum(1).argmin(1)


def ari(a, b):
    """Indice de Rand ajusté entre deux étiquetages."""
    if len(a) == 0:
        return None
    table = np.zeros((a.max() + 1, b.max() + 1))
    np.add.at(table, (a, b), 1)

    def paires(x):
        return (x * (x - 1) / 2).sum()

    ensemble, attendu = paires(table), paires(table.sum(1)) * paires(table.sum(0)) / paires(table.sum())
    maxi = (paires(table.sum(1)) + paires(table.sum(0))) / 2
    return float((ensemble - attendu) / (maxi - attendu)) if maxi != attendu else 1.0

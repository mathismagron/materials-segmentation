"""E044. Frontière géométrique entre les matériaux déjà distingués par les pics d'E042.

Une même estimation sert à la base, au témoin à poids constants et à toutes les coupes.
Les seules entrées sont les mesures et la géométrie. La couleur diffuse n'intervient pas.
"""

from dataclasses import dataclass

import numpy as np
from scipy.sparse.csgraph import connected_components

from matseg import ajustement as aj
from matseg import chaine, pics, pics_adaptatifs as pa

SEUIL = np.log(20)
METHODES = ("e044_sans_contour", "e044_aretes")


@dataclass
class Lumiere:
    base: np.ndarray
    couts: np.ndarray
    marge: np.ndarray
    expose: np.ndarray

    @property
    def sur(self):
        return self.marge > SEUIL


def preuve(base, couts, expose):
    """Marge propre à la décision entre les deux meilleurs taux, en nats.

    Sans mesure ou sans concurrent, aucun rapport de vraisemblance n'est disponible.
    Les taux jamais choisis ne deviennent pas des étiquettes par la coupe.
    """
    groupes, z = np.unique(base, return_inverse=True)
    u = couts - couts.min(1, keepdims=True)
    u[~expose] = 0
    marge = np.partition(u, 1, axis=1)[:, 1] if u.shape[1] > 1 else np.zeros(len(z))
    return Lumiere(z.ravel(), u[:, groupes], marge, expose)


def comptes(d, m, tous, vus):
    """Comptes d'E037 et exposition brute, avant correction par angle."""
    s = pics.mesurer(d, m, doublement=False)
    R, K, taux = pa.taux_depuis_pics(s, tous, vus)
    expose = np.zeros(len(tous), bool)
    expose[np.flatnonzero(vus)[s["point"][s["reflet"]]]] = True
    return R, K, taux, expose


def descendre(comptes_pics, tous, normales, k_max=pics.POINTS_PAR_MORCEAU):
    """Même descente et même numérotation des groupes qu'e042_ps, en gardant les coûts."""
    R, K, taux, expose = comptes_pics
    if len(taux) < 2:
        return preuve(np.zeros(len(tous), int), np.zeros((len(tous), 1)), expose), 0
    theta, N, pas = pa.propager(R, K, tous, normales, k_max=k_max)
    base = pa.affecter(theta, R, taux, tous)
    couts = N[:, None] * pa.kl(theta[:, None], taux)
    # Une classe d'angle sans aucun pic sur l'objet peut aussi avoir un poids nul.
    couts[R == 0] = 0
    return preuve(base, couts, expose), pas


def mesurer(d, m, tous, vus, normales):
    return descendre(comptes(d, m, tous, vus), tous, normales)[0]


def ponderer(graphe, normales, marge):
    """Affaiblit les liens selon l'angle des normales et le plus petit doute des deux extrémités."""
    w = graphe.astype(float, copy=True).tocsr()
    w.eliminate_zeros()
    i, j = w.nonzero()
    if not len(i):
        return w
    n = normales / np.linalg.norm(normales, axis=1, keepdims=True)
    angle = 2 * np.arcsin(np.clip(np.linalg.norm(n[i] - n[j], axis=1) / 2, 0, 1))
    borne = min(4 * np.median(angle), np.pi)
    # 1 - cos(angle) = 2 sin²(angle / 2). Sur des faces planes la médiane peut être nulle.
    if borne == 0:
        force = (angle > 0).astype(float)
    else:
        force = np.minimum(1, (np.sin(angle / 2) / np.sin(borne / 2)) ** 2)
    doute = np.exp(-marge)
    w.data *= 1 - force * np.minimum(doute[i], doute[j])
    w.eliminate_zeros()
    return w


def couper(lumiere, graphe, poids, lam=1., *, cout_nul=False):
    """G1. Un groupe sans point sûr ne peut pas être garanti par la coupe. On conserve alors la base.

    On fige aussi les composantes du graphe sans point sûr. Un contrôle final refuse une coupe qui
    ajouterait une région sans appui, y compris en cas d'égalité de coûts sur des liens de poids nul.
    """
    z, sur = lumiere.base, lumiere.sur
    if lumiere.couts.shape[1] == 1:
        return z.copy(), "groupe_unique"
    if len(np.unique(z[sur])) != lumiere.couts.shape[1]:
        return z.copy(), "groupe_sans_point_sur"
    _, comp = connected_components(graphe, directed=False)
    fixe = sur | ~np.isin(comp, comp[sur])
    u = np.zeros_like(lumiere.couts) if cout_nul else lumiere.couts.copy()
    u[fixe] = np.inf
    u[fixe, z[fixe]] = 0
    candidat = aj.couper(u, poids, lam, depart=z, echelle=10000.)
    if not np.array_equal(candidat[fixe], z[fixe]) or not np.array_equal(np.unique(candidat), np.unique(z)):
        raise RuntimeError("La coupe a modifié un point fixé ou le nombre de groupes")
    # Connexité sur la surface, même si couper une arête de cette surface ne coûte rien.
    regions = graphe.copy()
    i, j = regions.nonzero()
    regions.data[candidat[i] != candidat[j]] = 0
    regions.eliminate_zeros()
    _, region = connected_components(regions, directed=False)
    if not np.isin(region[candidat != z], region[sur]).all():
        return z.copy(), "region_sans_point_sur"
    return candidat, "coupe"


def variantes(lumiere, tous, normales, lambdas=(1.,), *, comparer_cout_nul=False):
    """Étiquettes et motif d'un éventuel retour à la base, à estimation lumineuse constante."""
    graphe = pondere = None
    if lumiere.couts.shape[1] > 1:
        graphe = aj.graphe_voisins(tous, min(chaine.VOISINS, len(tous) - 1), normales)
        pondere = ponderer(graphe, normales, lumiere.marge)
    for methode, poids in zip(METHODES, (graphe, pondere)):
        for lam in lambdas:
            nom = methode if lam == 1 else f"{methode}_lambda_{lam:g}"
            yield nom, *couper(lumiere, graphe, poids, lam)
        if comparer_cout_nul:
            yield methode + "_cout_nul", *couper(lumiere, graphe, poids, cout_nul=True)

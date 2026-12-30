"""Bandes étroites, comme le fond des sillons d'un velours : 1 à 2 mm de large, donc à peine plus que l'erreur d'un tracé ou d'une photo.

Deux façons de savoir où elles sont : la couleur, quand elle change, ou des traits dessinés à la main par plusieurs personnes sur plusieurs photos,
quand elle ne change pas. Dans les deux cas on obtient une valeur par point de la surface, un peu bruitée. On la moyenne alors dans le sens de la bande et
presque pas en travers : la ligne devient nette sans s'élargir. Une cellule est dans la bande si sa valeur passe le seuil.

Tout suppose des photos bien alignées sur le maillage : voir `recalage.deformer`.
"""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.spatial import cKDTree

from . import contours

LONG, TRAVERS = 0.9, 0.16  # écarts types de la moyenne, dans le sens de la bande et en travers (unités du maillage)
RAYON = 2.0
ANGLES = 12


def part_dessinee(surface, dessins, prefixe):
    """Part des dessins, pondérée par l'angle de vue, qui mettent chaque cellule dans une forme dont le nom commence par `prefixe`.

    Un dessin compte pour une cellule s'il a tracé cette pose et si elle y est vue de face. NaN si aucun ne compte.
    """
    somme, poids = np.zeros(len(surface), np.float32), np.zeros(len(surface), np.float32)
    for dessin in dessins:
        for k, formes in dessin.items():
            k = int(k)
            garde = [{**f, "zone": "x" if f["zone"].startswith(prefixe) else "y"} for f in formes]
            image = contours.carte(surface.obj.masque(k)[surface.zone(k)], garde, ["x", "y"])
            ids, v, u = surface.visibles(k)
            vers = surface.obj.C[k] - surface.position[ids]
            cos = np.einsum("ij,ij->i", vers, surface.normale[ids]) / np.linalg.norm(vers, axis=1)
            ok = (cos > 0.35) & (image[v, u] > 0)
            somme[ids[ok]] += cos[ok] ** 2 * (image[v[ok], u[ok]] == 1)
            poids[ids[ok]] += cos[ok] ** 2
    return np.where(poids > 0, somme / np.maximum(poids, 1e-9), np.nan)


def moyenner(surface, valeur, points, normales, long=LONG, travers=TRAVERS, rayon=RAYON, voisines=160, bloc=8_000):
    """`valeur` (une par cellule, NaN ignorés) moyennée autour de chaque point dans la direction où elle varie le moins."""
    sources = np.flatnonzero(np.isfinite(valeur))
    arbre, sortie = cKDTree(surface.position[sources]), np.full(len(points), np.nan, np.float32)
    theta = np.arange(ANGLES) * np.pi / ANGLES
    c, s = np.cos(theta).astype(np.float32), np.sin(theta).astype(np.float32)

    def un_bloc(debut):
        p, n = points[debut:debut + bloc], normales[debut:debut + bloc]
        d, i = arbre.query(p, k=min(voisines, len(sources)), distance_upper_bound=rayon)
        ok = np.isfinite(d)
        i[~ok] = 0
        i = sources[i]
        ok &= np.einsum("ijk,ik->ij", surface.normale[i], n) > 0.2
        # Repère du plan tangent : un axe quelconque, puis son perpendiculaire.
        a = np.where(np.abs(n[:, :1]) < 0.8, [[1.0, 0, 0]], [[0, 1.0, 0]])
        e1 = np.cross(n, a)
        e1 /= np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-9)
        e2 = np.cross(n, e1)
        r = surface.position[i] - p[:, None]
        x, y = (np.einsum("ijk,ik->ij", r, e).astype(np.float32) for e in (e1, e2))
        v = np.where(ok, valeur[i], 0).astype(np.float32)
        meilleure, plus_bas = np.full(len(p), np.nan, np.float32), np.full(len(p), np.inf, np.float32)
        for k in range(ANGLES):
            w = np.where(ok, np.exp(-0.5 * (((x * c[k] + y * s[k]) / long) ** 2 + ((y * c[k] - x * s[k]) / travers) ** 2)), 0)
            total = np.maximum(w.sum(1), 1e-6)
            m = (w * v).sum(1) / total
            dispersion = (w * (v - m[:, None]) ** 2).sum(1) / total
            mieux = (dispersion < plus_bas) & (total > 0.5)
            meilleure[mieux], plus_bas[mieux] = m[mieux], dispersion[mieux]
        sortie[debut:debut + bloc] = meilleure

    with ThreadPoolExecutor(6) as fils:
        list(fils.map(un_bloc, range(0, len(points), bloc)))
    return sortie


def tracer(surface, valeur, seuil, dans, points, normales, pres=1.5):
    """Vrai pour chaque point de la bande. `dans` : cellules où la chercher. On ne moyenne que près d'un passage du seuil, ailleurs la réponse est claire."""
    brut = np.where(dans & np.isfinite(valeur), valeur, np.nan)
    dedans = np.nan_to_num(brut, nan=-np.inf) > seuil
    arbre = [cKDTree(surface.position[x]) if x.any() else None for x in (dedans, dans & np.isfinite(valeur) & ~dedans)]
    if arbre[0] is None:
        return np.zeros(len(points), bool)
    loin = arbre[0].query(points, distance_upper_bound=pres, workers=-1)[0]
    sortie, ids = np.zeros(len(points), bool), np.flatnonzero(np.isfinite(loin))
    sortie[ids] = np.nan_to_num(moyenner(surface, brut, points[ids], normales[ids]), nan=-np.inf) > seuil
    return sortie

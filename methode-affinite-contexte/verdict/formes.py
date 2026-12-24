"""Briques géométriques des scènes du verdict gelé : anneaux balayés, plans percés, normales, relief. Longueurs en mm.

Une forme est une suite d'anneaux fermés de même nombre de points, reliés deux à deux. Chaque face garde son rang (entre
quels anneaux elle se trouve) et sa colonne, ce qui donne des frontières de matière et de couleur exactes, le long des
arêtes du maillage.
"""

from dataclasses import dataclass

import numpy as np
import shapely
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


@dataclass
class Forme:
    v: np.ndarray
    f: np.ndarray
    rang: np.ndarray
    colonne: np.ndarray


def coque(anneaux, pole_debut=None, pole_fin=None, boucle=False):
    """Relie des anneaux [m, n, 3]. Un pôle ferme un bout. `rang` vaut i entre les anneaux i et i + 1, -1 au pôle de
    début et m - 1 au pôle de fin. Les faces regardent dehors."""
    anneaux = np.asarray(anneaux, float)
    m, n = anneaux.shape[:2]
    v = anneaux.reshape(-1, 3)
    i, j = (x.ravel() for x in np.meshgrid(np.arange(m if boucle else m - 1), np.arange(n), indexing="ij"))
    suivant = (j + 1) % n
    a, b, c, d = i * n + j, i * n + suivant, (i + 1) % m * n + j, (i + 1) % m * n + suivant
    par_ad = np.linalg.norm(v[a] - v[d], axis=1) < np.linalg.norm(v[b] - v[c], axis=1)
    t1 = np.where(par_ad[:, None], np.c_[a, c, d], np.c_[a, c, b])
    t2 = np.where(par_ad[:, None], np.c_[a, d, b], np.c_[b, c, d])
    f, rang, colonne = [np.stack([t1, t2], 1).reshape(-1, 3)], [np.repeat(i, 2)], [np.repeat(j, 2)]
    t = np.arange(n)
    if pole_debut is not None:
        f.append(np.c_[t, (t + 1) % n, np.full(n, len(v))])
        rang.append(np.full(n, -1))
        colonne.append(t)
        v = np.vstack([v, pole_debut])
    if pole_fin is not None:
        dernier = (m - 1) * n
        f.append(np.c_[dernier + (t + 1) % n, dernier + t, np.full(n, len(v))])
        rang.append(np.full(n, m - 1))
        colonne.append(t)
        v = np.vstack([v, pole_fin])
    f = np.vstack(f)
    # Volume signé vu du centre du premier anneau : juste aussi pour une pièce ouverte dont le bord est ce premier anneau.
    p = v[f] - anneaux[0].mean(0)
    if np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() < 0:
        f = f[:, ::-1]
    return Forme(v, f, np.concatenate(rang), np.concatenate(colonne))


def reechantillonner(courbe, n):
    """n points régulièrement espacés sur une courbe plane fermée, dans le sens direct. Renvoie aussi le périmètre."""
    c = np.asarray(courbe, float)
    x, y = c.T
    if (x * np.roll(y, -1) - y * np.roll(x, -1)).sum() < 0:
        c = c[::-1]
    ferme = np.vstack([c, c[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(ferme, axis=0), axis=1))]
    t = np.linspace(0, s[-1], n, endpoint=False)
    return np.c_[np.interp(t, s, ferme[:, 0]), np.interp(t, s, ferme[:, 1])], s[-1]


def cercle(n, rayon=1.0):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return rayon * np.c_[np.cos(t), np.sin(t)]


def superellipse(a, b, exposant, n):
    t = np.linspace(0, 2 * np.pi, 7200, endpoint=False)
    c, s = np.cos(t), np.sin(t)
    p = 2 / exposant
    return reechantillonner(np.c_[a * np.sign(c) * np.abs(c) ** p, b * np.sign(s) * np.abs(s) ** p], n)[0]


def polygone_arrondi(sommets, rayon, n):
    """Polygone convexe aux coins arrondis, de même taille hors tout que le polygone rentré de `rayon`, puis élargi."""
    contour = shapely.Polygon(sommets).buffer(-rayon).buffer(rayon, quad_segs=64).exterior
    return reechantillonner(np.asarray(contour.coords)[:-1], n)


def ligne(points, pas):
    """Ligne brisée échantillonnée à `pas` au plus, en gardant ses points."""
    points = np.asarray(points, float)
    sortie = [points[:1]]
    for p, q in zip(points[:-1], points[1:]):
        k = max(1, int(np.ceil(np.linalg.norm(q - p) / pas)))
        sortie.append(p + (q - p) * (np.arange(1, k + 1) / k)[:, None])
    return np.vstack(sortie)


def conge(centre, rayon, debut, fin, n=8):
    """Arc de cercle dans le plan du profil (r, z), angles en degrés."""
    t = np.radians(np.linspace(debut, fin, n))
    return np.c_[centre[0] + rayon * np.cos(t), centre[1] + rayon * np.sin(t)]


def tourner(profil, section):
    """Anneaux d'un profil (échelle, z) appliqué à une section plane fermée."""
    profil = np.asarray(profil, float)
    xy = profil[:, None, :1] * section[None]
    return np.concatenate([xy, np.broadcast_to(profil[:, None, 1:], xy.shape[:2] + (1,))], -1)


def plan_perce(contour, trous, z):
    """Plan horizontal tourné vers le haut, limité par `contour` et percé par `trous`, sans sommet ajouté."""
    triangles = shapely.constrained_delaunay_triangles(shapely.Polygon(contour, trous))
    coins = np.array([np.asarray(t.exterior.coords)[:3] for t in triangles.geoms]).reshape(-1, 2)
    v, f = np.unique(coins, axis=0, return_inverse=True)
    f = f.reshape(-1, 3)
    p = v[f]
    a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    aire = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    f[aire < 0] = f[aire < 0][:, ::-1]
    f = f[np.abs(aire) > 1e-9]
    zero = np.zeros(len(f), int)
    return Forme(np.c_[v, np.full(len(v), z)], f, zero, zero)


def aires(v, f):
    return np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2


def couper_rangs(forme, parts):
    """Zone de chaque face quand on coupe la suite d'anneaux en parts d'aire données, dans l'ordre des rangs."""
    rang = np.maximum(forme.rang, 0)
    cumul = np.cumsum(np.bincount(rang, aires(forme.v, forme.f)))
    seuils = np.searchsorted(cumul / cumul[-1], np.cumsum(parts)[:-1])
    return np.searchsorted(seuils, rang, side="left")


def separer_aretes(v, f, angle=38.0):
    """Dédouble les sommets le long des arêtes vives, pour que l'ombrage lisse ne les arrondisse pas. Mêmes faces, dans
    le même ordre. Renvoie (indices des sommets d'origine, faces)."""
    m = trimesh.Trimesh(v, f, process=False)
    doux = m.face_adjacency[m.face_adjacency_angles < np.radians(angle)]
    n = len(f)
    groupe = connected_components(coo_matrix((np.ones(len(doux)), (doux[:, 0], doux[:, 1])), (n, n)), directed=False)[1]
    cle = f.astype(np.int64) * n + groupe[:, None]
    uniques, nouveau = np.unique(cle.ravel(), return_inverse=True)
    return uniques // n, nouveau.reshape(-1, 3)


FAMILLES_RELIEF = ("picots", "moletage", "cotes")


def ondes_relief(famille, periode):
    """Vecteurs d'onde (u, w) et amplitudes d'un relief de hauteur crête à creux 2 et de moyenne nulle. `periode` est la
    longueur d'onde de chaque onde, donc la plus courte période du motif."""
    k = 2 * np.pi / periode
    if famille == "picots":
        c = np.sqrt(3) / 2
        return np.array([[c * k, -k / 2], [0, k], [c * k, k / 2]]), np.full(3, 2 / 4.5)
    if famille == "moletage":
        return np.array([[k, k], [k, -k]]) / np.sqrt(2), np.full(2, 0.5)
    if famille == "cotes":
        return np.array([[0.0, k]]), np.ones(1)
    raise ValueError(famille)


def relief(famille, periode, pente, u, w, tour):
    """Hauteur en (u, w), avec une pente quadratique moyenne donnée. Le motif est ajusté pour se refermer sur le tour
    de longueur `tour`, sans jamais passer sous la période demandée. Renvoie (hauteur, crête à creux, période vraie)."""
    k, a = ondes_relief(famille, periode)
    ku = np.abs(k[:, 0]).max()
    if ku > 0:
        motifs = np.floor(tour * ku / (2 * np.pi))
        k = k * (2 * np.pi * motifs / tour) / ku
    amplitude = pente / np.sqrt((a ** 2 * (k ** 2).sum(1)).sum() / 2)
    h = sum(ai * np.cos(ki[0] * u + ki[1] * w) for ki, ai in zip(k, a)) * amplitude
    vraie = 2 * np.pi / np.linalg.norm(k, axis=1).max()
    return h, float(2 * amplitude), float(vraie)

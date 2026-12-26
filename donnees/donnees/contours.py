"""Cale les limites d'un dessin sur les vraies ruptures de la surface, sans réseau et sans apprentissage.

On garde le cœur de chaque zone dessinée (`coeurs`), puis chaque cellule restante rejoint le cœur le plus facile à atteindre en
marchant sur la surface. Un pas coûte peu dans une matière unie et cher là où la couleur ou le relief changent : la limite se pose donc
sur la rupture la plus nette entre deux cœurs (ligne de partage des eaux). Sans rupture, elle tombe à mi-chemin, comme le dessin.
"""

import numpy as np


def voisines(surface, nombre=9, accord=0.0):
    """Paires de cellules voisines, chacune une seule fois. `accord` : cosinus minimal entre leurs normales."""
    from scipy.spatial import cKDTree

    b = cKDTree(surface.position).query(surface.position, k=nombre, workers=-1)[1]
    a = np.repeat(np.arange(len(surface)), nombre - 1)
    b = b[:, 1:].ravel()
    bon = np.einsum("ij,ij->i", surface.normale[a], surface.normale[b]) > accord
    a, b = a[bon], b[bon]
    cles = np.unique(np.minimum(a, b).astype(np.int64) * len(surface) + np.maximum(a, b))
    return cles // len(surface), cles % len(surface)


def _graphe(surface, liens, cout):
    from scipy.sparse import coo_matrix

    a, b = liens
    n = len(surface)
    return coo_matrix((np.concatenate([cout, cout]), (np.concatenate([a, b]), np.concatenate([b, a]))), (n, n)).tocsr()


def distance(surface, liens, depart, limite=np.inf):
    """Distance le long de la surface jusqu'à la cellule de `depart` la plus proche, et cette cellule (-1 au-delà de `limite`)."""
    from scipy.sparse.csgraph import dijkstra

    pas = np.linalg.norm(surface.position[liens[0]] - surface.position[liens[1]], axis=1) + 1e-6
    d, _, source = dijkstra(_graphe(surface, liens, pas), indices=np.flatnonzero(depart), min_only=True, return_predecessors=True, limit=limite)
    return d, np.where(np.isfinite(d), source, -1)


def coeurs(surface, liens, zone, marge):
    """`zone` sans une bande de largeur `marge` (un nombre, ou un par numéro de zone) le long de ses limites. 0 : pas de zone."""
    a, b = liens
    differe = zone[a] != zone[b]
    bord = np.zeros(len(surface), bool)
    bord[a[differe]] = bord[b[differe]] = True
    marge = np.asarray(marge, float)
    largeur = marge[zone] if marge.ndim else np.full(len(surface), float(marge))
    return np.where(distance(surface, liens, bord, largeur.max() + 1e-6)[0] > largeur, zone, 0)


def rupture(liens, traits):
    """Écart entre les deux cellules de chaque lien, chaque trait étant ramené à l'écart courant sur l'objet. NaN ignorés."""
    a, b = liens
    total = np.zeros(len(a), np.float32)
    for trait in np.asarray(traits, np.float32).T:
        ecart = np.abs(trait[a] - trait[b])
        connu = np.isfinite(ecart)
        total += np.where(connu, ecart / max(float(np.median(ecart[connu])), 1e-9), 1.0)
    return total / np.shape(traits)[1]


def ajuster(surface, liens, graines, traits, force=4.0):
    """Zone de chaque cellule d'après les cœurs `graines` (0 = à décider). 0 si aucun cœur n'est atteignable.

    Le coût d'un pas monte avec la rupture, à la puissance `force` : plus elle est grande, plus la limite colle aux bords francs.
    """
    from scipy.sparse.csgraph import dijkstra

    pas = np.linalg.norm(surface.position[liens[0]] - surface.position[liens[1]], axis=1) / max(surface.taille, 1e-9)
    cout = pas * (0.2 + np.minimum(rupture(liens, traits), 12.0) ** (force / 2)) + 1e-6
    depart = np.flatnonzero(graines)
    d, _, source = dijkstra(_graphe(surface, liens, cout), indices=depart, min_only=True, return_predecessors=True)
    return np.where(np.isfinite(d), graines[np.maximum(source, 0)], 0)

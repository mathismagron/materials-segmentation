"""Voisinage par arête et nettoyage des tracés sur la surface scannée."""

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components


def voisins(faces):
    """Indice de la face d'en face pour chaque arête. Une frontière du scan ne transmet rien."""
    n = len(faces)
    ids = np.arange(3*n, dtype=np.int32)
    cle = np.empty(3*n, np.int64)
    for i in range(3):
        a, b = faces[:, i], faces[:, (i+1) % 3]
        cle[i::3] = (np.minimum(a, b).astype(np.int64) << 32) + np.maximum(a, b)
    ordre = np.argsort(cle)
    trie = cle[ordre]
    del cle
    p = np.flatnonzero(trie[:-1] == trie[1:])
    del trie
    # Une arête non-manifold ne définit pas un voisin unique.
    if not len(p):
        return (ids // 3).reshape(n, 3)
    proches = np.diff(p) == 1
    p = p[~np.r_[False, proches] & ~np.r_[proches, False]]
    a, b = ordre[p], ordre[p+1]
    ids[a], ids[b] = b, a
    return (ids // 3).reshape(n, 3)


def bord(labels, adj):
    return np.flatnonzero((labels[adj[:, 0]] != labels) | (labels[adj[:, 1]] != labels)
                          | (labels[adj[:, 2]] != labels)).astype(np.int32)


def lisser(labels, adj, pas=18):
    """Diffusion sur les triangles adjacents. Une bande suffit pour ne pas allouer un volume par matière."""
    ids = bord(labels, adj)
    zone = np.zeros(len(labels), bool)
    zone[ids] = True
    for _ in range(8):
        v = adj[ids].ravel()
        ids = np.unique(v[~zone[v]])
        zone[ids] = True
    ids = np.flatnonzero(zone)
    renum = np.full(len(labels), -1, np.int32)
    renum[ids] = np.arange(len(ids), dtype=np.int32)
    liens = renum[adj[ids]]
    liens = np.where(liens < 0, np.arange(len(ids), dtype=np.int32)[:, None], liens)
    valeurs = labels[ids]
    meilleur = np.zeros(len(ids), np.float32)
    sortie = valeurs.copy()
    for m in np.unique(valeurs):
        score = (valeurs == m).astype(np.float32)
        for _ in range(pas):
            score = (score + score[liens[:, 0]] + score[liens[:, 1]] + score[liens[:, 2]]) * .25
        change = score > meilleur
        sortie[change] = m
        np.maximum(score, meilleur, out=meilleur)
    labels[ids] = sortie


def composantes(labels, adj):
    """Composantes exactement connexes par arête, séparées par matériau."""
    # Chaque ligne du graphe a trois entrées, dont des boucles pour bloquer les changements de matière.
    indices = adj.copy()
    for i in range(3):
        autres = indices[:, i]
        diff = np.flatnonzero(labels[autres] != labels)
        autres[diff] = diff
    g = csr_matrix((np.ones(indices.size, np.uint8), indices.ravel(),
                    np.arange(0, indices.size+1, 3, dtype=np.int32)), shape=(len(labels), len(labels)))
    _, groupes = connected_components(g, directed=False)
    return groupes


def nettoyer(labels, adj, minimum=150):
    """Réaffecte les petits îlots au matériau qui partage le plus d'arêtes avec eux."""
    groupes = composantes(labels, adj)
    tailles = np.bincount(groupes)
    petits = np.flatnonzero(tailles[groupes] < minimum)
    if not len(petits):
        return 0
    autres = adj[petits]
    largeur = int(labels.max()) + 1
    cle = groupes[petits, None]*largeur + labels[autres]
    ok = tailles[groupes[autres]] >= minimum
    votes = np.bincount(cle[ok], minlength=len(tailles)*largeur).reshape(-1, largeur)
    candidats = votes.argmax(1)[groupes[petits]]
    changer = candidats != 0
    labels[petits[changer]] = candidats[changer]
    return int(changer.sum())

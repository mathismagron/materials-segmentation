"""E023. Profils de pics par voisinage, scissions confirmées sur des poses réservées.

Variante destinée aux surfaces opaques à reflets de largeurs différentes. L'albédo est une
nuisance additive estimée par point. La couleur des reflets n'est pas encore exploitée.
"""
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse.csgraph import dijkstra

from matseg.ajustement import graphe_voisins

BORNES = np.array([1.5, 3, 5, 9, 13, 17, 21, 25, 29, 33, 37])
B = len(BORNES)


def profils(d, ordre):
    """Nombre d'occasions et somme des contrastes par point et bande angulaire."""
    i = d["point"][ordre]
    n, l, v = d["n"][i], d["l"][ordre], d["v"][ordre]
    nl = np.einsum("njk,nk->nj", l, n)
    nv = (n * v).sum(1)[:, None]
    nh = (nl + nv) / np.sqrt(2 + 2 * d["lv"][ordre])
    valide = (d["drapeaux"][ordre] == 0) & (nl > .45) & (nv > .45)
    q = np.pi * d["m"][ordre].mean(2) / np.maximum(nl, .01)
    theta = np.degrees(np.arccos(nh.clip(-1, 1)))
    # La médiane s'ajuste séparément sur chaque moitié, sans étiquette.
    r, j = np.nonzero(valide & (theta >= 16) & (theta < 28))
    effectifs = np.bincount(i[r], minlength=len(d["p"]))
    fond = np.full(len(effectifs), np.nan)
    limites = np.r_[0, effectifs.cumsum()]
    ref = q[r, j]
    for k in np.flatnonzero(effectifs >= 6):
        fond[k] = np.median(ref[limites[k]:limites[k+1]])
    r, j = np.nonzero(valide & np.isfinite(fond[i, None]) & (theta < BORNES[-1]))
    case = i[r] * B + np.searchsorted(BORNES, theta[r, j], side="right")
    contraste = np.arcsinh((q[r, j] - fond[i[r]]) / .10).clip(-1, 2.5)
    taille = len(fond)*B
    return (np.bincount(case, minlength=taille).reshape(-1, B),
            np.bincount(case, contraste, minlength=taille).reshape(-1, B))


def voisinages(blocs, voisins):
    """Prendre le plus petit rayon ayant assez d'occasions dans les deux blocs."""
    tous = np.zeros((2, len(voisins), B))
    assez = np.zeros(len(voisins), bool)
    for k in (24, 64):
        pres = voisins[:, :k]
        quantites = np.stack([m[pres].sum(1) for m, _ in blocs])
        garde = (quantites[:, :, :4] >= [3, 6, 9, 10]).all(axis=(0, 2)) & ~assez
        valeurs = np.stack([s[pres].sum(1) for _, s in blocs])
        tous[:, garde] = valeurs[:, garde] / np.maximum(quantites[:, garde], 1)
        assez |= garde
    return tous[:, assez], assez


def groupes(x):
    """Découpage récursif sur les quatre bandes proches. Aucun nombre de classes fourni."""
    apprentissage, validation = x[:, :, :4]
    file = [np.arange(x.shape[1])]
    fin = []
    while file:
        indices = file.pop()
        a, b = apprentissage[indices], validation[indices]
        if len(a) < 24:
            fin.append(indices)
            continue
        # Initialisation déterministe puis deux moyennes sur les observations d'apprentissage.
        c0 = np.median(a, axis=0)
        c1 = a[np.sum((a-c0)**2, axis=1).argmax()]
        for _ in range(25):
            droite = ((a-c1)**2).sum(1) < ((a-c0)**2).sum(1)
            if min(droite.sum(), (~droite).sum()) < 12:
                break
            c0, c1 = a[~droite].mean(0), a[droite].mean(0)
        else:
            # La partition et les prototypes sont figés pour la validation.
            avant = np.sum((b-a.mean(0))**2, axis=1)
            apres = np.sum((b-np.where(droite[:, None], c1, c0))**2, axis=1)
            gains = [np.mean((avant-apres)[g]) for g in (droite, ~droite)]
            accord = (b[droite].mean(0)-b[~droite].mean(0)) @ (c1-c0)
            if (np.linalg.norm(c1-c0) >= .8 and accord >= .5 and
                    min(gains) >= -.015 and np.mean(gains) >= .20):
                file.extend([indices[droite], indices[~droite]])
                continue
        fin.append(indices)
    return fin


def propager(p, normales, cout, poids):
    """Ancrages photométriques, puis propagation par distances sur le graphe de surface."""
    ordre = np.argsort(cout, axis=1)
    marge = np.take_along_axis(cout, ordre[:, :2], axis=1)
    fiable = ((marge[:, 1] - marge[:, 0]) > .12 * poids) & (poids > .04)
    if not fiable.any():
        return np.zeros(len(p), int), fiable
    graphe = graphe_voisins(p, 10, normales).tocsr()
    i, j = graphe.nonzero()
    graphe.data[:] = np.linalg.norm(p[i]-p[j], axis=1)
    _, _, source = dijkstra(graphe, indices=np.flatnonzero(fiable), min_only=True, return_predecessors=True)
    labels = ordre[np.maximum(source, 0), 0]
    labels[source < 0] = np.argmin(cout.sum(0))
    return labels, fiable


def segmenter(d):
    p = d["p"]
    if np.any(np.diff(d["point"]) < 0):
        raise ValueError("Trier les mesures par point avant l'ajustement")
    poses = np.random.default_rng(19).permutation(np.unique(d["pose"]))
    blocs = [profils(d, np.isin(d["pose"], lot)) for lot in np.array_split(poses, 2)]
    voisins = cKDTree(p).query(p, 64)[1]
    x, assez = voisinages(blocs, voisins)
    classes = groupes(x)
    diagnostic = {"centres": int(assez.sum()), "supports": [len(g) for g in classes]}
    if len(classes) <= 1:
        return dict(diagnostic, k=1, etiquettes=np.zeros(len(p), int))
    modeles = np.stack([x[:, g].mean(1) for g in classes], axis=1)
    c = modeles.mean(axis=0)
    # Donner plus de poids aux bandes où les deux blocs indiquent la même séparation.
    ecart = np.ptp(c, axis=0)
    bruit = np.abs(modeles[0]-modeles[1]).max(0)
    actif = (ecart > .045) & (ecart > 2*bruit)
    effectifs, somme = [a+b for a, b in zip(*blocs)]
    y = somme / np.maximum(effectifs, 1)
    w = np.minimum(effectifs, 8) * actif
    # Une occasion rare avec un fort contraste compte, même sur une petite région.
    cout = (w[:, None] * (y[:, None] - c[None])**2).sum(2)
    poids = (w * ecart**2).sum(1)
    labels, fiable = propager(p, d["n"], cout, poids)
    _, labels = np.unique(labels, return_inverse=True)
    return dict(diagnostic, k=int(labels.max()+1), etiquettes=labels, ancrages=int(fiable.sum()),
                profils=c.round(3).tolist(), bandes_actives=BORNES[actif].tolist())

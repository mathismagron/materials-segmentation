"""E128 : rendre à la carte ses bords fins, une fois la surface partagée.

La partition se décide sur 3 000 points de toute la surface. Chaque vue a pourtant 3 000 appuis et 40 000 à 70 000 cellules, et l'avis visuel a une valeur par cellule. Avec des points parfaitement étiquetés,
la carte de `sneakers` ne vaut que 0,75 à 0,81 d'ARI : un lacet ou une couture passe entre les points.

Le nombre de matières et leur place ne changent pas ici. Chaque appui, puis chaque cellule, choisit seulement entre les matières déjà présentes autour de lui : celle avec laquelle sa log-cote moyenne est la plus
haute, plus le logarithme de la part qu'elle occupe dans le voisinage. Aucune vérité n'est lue.
"""

import numpy as np
import torch
from scipy.spatial import cKDTree

APPUIS, CELLULES, TOURS, PROCHES = 32, 24, 3, 6


def possibles(nappe, e, X, K, k=PROCHES):
    """[n, K] : une matière n'est possible que si un des `k` points de la partition les plus proches la porte. Le bord ne bouge donc que de l'écart entre ces points, il ne peut pas envahir une pièce."""
    i = nappe.query(X, k=min(k, len(e)))[1].reshape(len(X), -1)
    r = np.zeros((len(X), K), bool)
    r[np.arange(len(X))[:, None], np.asarray(e, np.int64)[i]] = True
    return torch.as_tensor(r)


def meilleure(s, l, K, permis=None):
    """`s` [n, k] log-cotes avec k voisins, `l` [n, k] leur matière, `permis` [n, K]. Rend la matière choisie [n]."""
    n, k = s.shape
    somme = torch.zeros(n, K).scatter_add_(1, l, s)
    compte = torch.zeros(n, K).scatter_add_(1, l, torch.ones_like(s))
    note = torch.where(compte > 0, somme / compte.clamp_min(1) + torch.log(compte.clamp_min(1) / k), -1e6)
    return (note if permis is None else torch.where(permis, note, -1e9)).argmax(1)


def affiner_appuis(S, P, N, pas, sur, K, permis=None, k=APPUIS, tours=TOURS):
    """Les appuis d'une vue rechoisissent leur matière d'après la log-cote complète [n, n] avec leurs voisins sur la surface."""
    X = np.c_[P, 3 * pas * N]
    i = torch.as_tensor(cKDTree(X).query(X, k=min(k + 1, len(X)))[1][:, 1:].copy())
    s, sur = S.gather(1, i).float(), torch.as_tensor(np.asarray(sur), dtype=torch.long)
    for _ in range(tours):
        avant, sur = sur, meilleure(s, sur[i], K, permis)
        if (avant == sur).all():
            break
    return sur.numpy()


def affiner_cellules(P, N, Pc, Nc, ia, pas, sur, K, avis, permis=None, k=CELLULES, bloc=8000):
    """Chaque cellule choisit entre les matières des appuis proches. `avis` : [(poids, z [Nc, d], biais)], `ia` : la cellule de chaque appui."""
    i = torch.as_tensor(cKDTree(np.c_[P, 3 * pas * N]).query(np.c_[Pc, 3 * pas * Nc], k=min(k, len(P)))[1].copy())
    ia, sur, sorties = torch.as_tensor(np.asarray(ia), dtype=torch.long), torch.as_tensor(np.asarray(sur), dtype=torch.long), []
    for a in range(0, len(i), bloc):
        j = i[a:a + bloc]
        s = torch.zeros(j.shape)
        for poids, z, biais in avis:
            s = s + poids * (biais - ((z[a:a + bloc, None] - z[ia[j]]) ** 2).sum(-1)).clamp(-6, 6)
        sorties.append(meilleure(s, sur[j], K, None if permis is None else permis[a:a + bloc]))
    return torch.cat(sorties).numpy()


def avis_cellules(dossiers, cas):
    """[(poids, z par cellule, biais)] d'une tête, ou de plusieurs graines à parts égales (`dossier+dossier`)."""
    r, ds = [], dossiers.split("+")
    for d in ds:
        with np.load(f"{d}/{cas}__0.npz") as f:
            r.append((1 / len(ds), torch.from_numpy(f["tete" if "tete" in f.files else "z"].astype(np.float32)), float(f["biais"])))  # `z` : un réseau, écrit par `labo.exporter_z`
    return r

"""E138 : une partition décidée par plusieurs tirages de points et plusieurs niveaux voisins, au lieu d'un seul.

La partition se décide sur 3 000 points tirés au hasard. Une réunion de deux groupes tient parfois à quelques centièmes de cote : un autre tirage, ou un niveau à peine différent, fait basculer la carte. Ici, chaque tirage et
chaque niveau donne sa partition, reportée sur les mêmes points. Deux points sont ensemble si la majorité des partitions les met ensemble, en moyenne sur leurs groupes (accumulation de preuves, Fred et Jain, 2005).
"""

import numpy as np
import torch
from scipy.spatial import cKDTree

NIVEAUX = (-0.25, 0.0, 0.25)


def reporter(P, N, pas, g, Q, M):
    """Étiquettes des points (Q, M) d'après le point (P, N) le plus proche, à la même face de la surface."""
    return np.asarray(g)[cKDTree(np.c_[P, 3 * pas * N]).query(np.c_[Q, 3 * pas * M])[1]]


def accord(partitions):
    """[n, n] : part des partitions qui mettent deux points ensemble."""
    A = torch.zeros(len(partitions[0]), len(partitions[0]))
    for g in partitions:
        u = torch.nn.functional.one_hot(torch.as_tensor(np.asarray(g), dtype=torch.long)).float()
        A += u @ u.T
    return A / len(partitions)


def reunir(partitions, mini, decalage=0.0):
    """Partition finale des points communs. `decalage` : 0 pour la majorité, positif pour réunir plus volontiers."""
    from labo.pyramide import deux_matrices

    S = 12 * (accord(partitions) - 0.5)
    r, (g,) = deux_matrices(S, S, mini, [12 * decalage])
    return g[r]

"""E118 : décider région par région si c'est la même matière, en comparant deux régions à leur propre accord interne.

La partition d'avant réunit deux régions quand la log-cote moyenne entre leurs cellules dépasse un seuil. Avec S(i, j) = biais - |zi - zj|², cette moyenne vaut

    R(A, B) = biais - |moyenne(A) - moyenne(B)|² - désordre(A) - désordre(B)

Le désordre interne y pèse comme un écart de matière. Deux surfaces lisses et bien rangées (une coque et une mousse blanches) gardent une cote haute même si leurs moyennes diffèrent nettement, et deux pièces
d'un même tissu très texturé une cote basse. L'écart propre s'obtient sans rien réapprendre : E(A, B) = R(A, B) - (R(A, A) + R(B, B)) / 2 = -|moyenne(A) - moyenne(B)|².

La décision lit donc, pour chaque avis, la cote R et l'écart E, réunis par une règle de `labo.reel.regle` apprise sur les couples de régions d'objets annotés, chaque objet laissé de côté à son tour.
"""

import numpy as np
import torch
from scipy.spatial import cKDTree

from affinite_contexte.partition import SURDECOUPE, appuis_min, optimiser
from labo.pyramide import _arbre
from labo.reel.regle import appliquer


def resumer(S, r):
    """Moyenne de S entre régions [R, R] et taille de chaque région. La diagonale est l'accord interne, sans compter un point avec lui-même."""
    u = torch.zeros(len(r), int(r.max()) + 1)
    u[torch.arange(len(r)), torch.as_tensor(r)] = 1
    n = u.sum(0)
    T = u.T @ S @ u
    d = u.T @ torch.diagonal(S)
    M = T / n[:, None] / n[None]
    i = torch.arange(len(n))
    M[i, i] = torch.where(n > 1, (T[i, i] - d) / (n * (n - 1)).clamp_min(1), M[i, i])
    return M.numpy().astype(np.float64), n.numpy().astype(np.float64)


def indices(R):
    """[..., 2 K] : pour chaque avis sa cote R [K, m, m], puis son écart E."""
    d = np.diagonal(R, axis1=1, axis2=2)
    E = R - 0.5 * (d[:, :, None] + d[:, None, :])
    return np.moveaxis(np.concatenate([R, E]), 0, -1)


def relative(S, P, k=12):
    """Chaque cote rapportée à l'accord de ses deux points avec leurs voisins sur la surface : 0 pour deux points aussi proches entre eux que de leurs voisins, quel que soit le désordre de la matière."""
    i = torch.as_tensor(cKDTree(P).query(P, k=k + 1)[1][:, 1:])
    s = S.gather(1, i).mean(1)
    return S - 0.5 * (s[:, None] + s[None])


def surdecouper(S, P, cellules, marge=0.8, brute=False):
    """Régions fines. D'après la cote relative : deux surfaces lisses qui diffèrent un peu se séparent, un tissu texturé reste entier. `brute` : la surdécoupe d'avant, sur la cote elle-même."""
    X, d = (S, SURDECOUPE) if brute else (relative(S, P), marge)
    return optimiser(X, appuis_min(len(S), cellules), d, _arbre(X.numpy()))


def score(regle, R):
    X = torch.as_tensor(indices(R))
    return appliquer(regle["regle"], [torch.tensor(t, dtype=torch.double) for t in regle["parametres"]], X[..., regle["colonnes"]] if "colonnes" in regle else X).numpy()


def reunir(regle, R, n, decalages):
    """Réunit tant que le meilleur couple a un score positif. Les cotes d'une réunion sont les moyennes pesées de ses parties, accord interne compris. Rend une étiquette par région et par décalage."""
    R, n = R.copy(), n.astype(float).copy()
    actifs, etapes, plus_bas = list(range(len(n))), [], np.inf
    while len(actifs) > 1:
        x = score(regle, R[np.ix_(range(len(R)), actifs, actifs)])
        np.fill_diagonal(x, -np.inf)
        i, j = sorted(divmod(int(x.argmax()), len(x)))
        a, b = actifs[i], actifs[j]
        plus_bas = min(plus_bas, float(x[i, j]))  # une réunion ne se défait pas : le score d'une étape est au plus celui des précédentes
        etapes.append((plus_bas, a, b))
        na, nb = n[a], n[b]
        interne = (na**2 * R[:, a, a] + nb**2 * R[:, b, b] + 2 * na * nb * R[:, a, b]) / (na + nb) ** 2
        ligne = (na * R[:, a] + nb * R[:, b]) / (na + nb)
        R[:, a], R[:, :, a] = ligne, ligne
        R[:, a, a] = interne
        n[a] += nb
        actifs.remove(b)
    sorties = []
    for d in decalages:
        g = np.arange(len(n))
        for s, a, b in etapes:
            if s + d <= 0:
                break
            g[g == b] = a
        sorties.append(np.unique(g, return_inverse=True)[1])
    return sorties

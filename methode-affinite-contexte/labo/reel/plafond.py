"""E145 : ce qui sépare une carte de la perfection. Les régions, leur regroupement, ou le seuil ?

    python -m labo.reel.plafond <json de labo.reel.moyenner> --essai "t13+M1+N115+q~" --tetes q=<avis>+<avis> [--objets sneakers,moka_pot] [--fils 5]

Sur les points de surface où se décide la partition (`sneakers` : zone de réglage seule), pour chaque niveau :
- `chaîne` : la partition de la chaîne, avant bords et reflets
- `pièces vraies` : on donne les pièces exactes (une matière, d'un seul tenant), la chaîne ne fait que les réunir par leur cote moyenne
- `matières vraies` : on donne les matières exactes, et on regarde lesquelles la chaîne réunirait
- `plafond` : chaque région fine de la chaîne reçoit sa vraie matière majoritaire
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from labo.reel.couples import TOUS, nappe_de
from labo.reel.zones import ari_table, table

NIVEAUX = [-4, -3, -2.5, -2, -1.5, -1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 1, 1.5, 2]
ari = lambda a, b: ari_table(table(a, b)[0])


def morceler(P, e, rayon):
    """Pièces d'un seul tenant : même matière et voisins à moins de `rayon`."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    i, j = cKDTree(P).query_pairs(rayon, output_type="ndarray").T
    g = e[i] == e[j]
    return connected_components(coo_matrix((np.ones(g.sum()), (i[g], j[g])), (len(P), len(P))), directed=False)[1]


def regrouper(S, g, niveaux):
    """Fusion ascendante des groupes `g` par cote moyenne (la règle de la chaîne) : étiquette de chaque point à chaque niveau."""
    k = np.unique(g, return_inverse=True)[1]
    u = np.zeros((len(k), k.max() + 1), np.float32)
    u[np.arange(len(k)), k] = 1
    T, n, ou, sortie = (u.T @ S @ u).astype(np.float64), u.sum(0).astype(np.float64), np.arange(k.max() + 1), {}
    vif = np.ones(len(n), bool)
    for x in sorted(niveaux):  # un niveau plus haut réunit davantage
        while vif.sum() > 1:
            R = T / n[:, None] / n[None]
            R[~vif], R[:, ~vif] = -np.inf, -np.inf
            np.fill_diagonal(R, -np.inf)
            a, b = np.unravel_index(R.argmax(), R.shape)
            if R[a, b] + x <= 0:
                break
            T[a] += T[b]
            T[:, a] += T[:, b]
            n[a] += n[b]
            vif[b], ou[ou == b] = False, a
        sortie[x] = ou[k]
    return sortie


def un(tache):
    from affinite_contexte.partition import SURDECOUPE, _arbre, appuis_min, optimiser
    from labo.pyramide import deux_matrices

    objet, essai, r, tetes = tache
    torch.set_num_threads(3)
    _, V, P, N, pas, total, A, e, noms = nappe_de(objet, essai, r, tetes)
    ici, S = e > 0, total.numpy()
    mini = appuis_min(len(P), int(np.mean([v["n"] for v in V])))
    rang, gs = deux_matrices(total, total, mini, NIVEAUX)
    L = {"chaîne": {x: ari(e[ici], g[rang][ici]) for x, g in zip(NIVEAUX, gs)}}
    Si, ei = S[np.ix_(ici, ici)], e[ici]
    pieces = morceler(P[ici], ei, 4 * pas)
    gros = np.bincount(pieces)[pieces] >= 5
    L["pièces vraies"] = {x: ari(ei[gros], g) for x, g in regrouper(Si[np.ix_(gros, gros)], pieces[gros], NIVEAUX).items()}
    L["matières vraies"] = {x: ari(ei, g) for x, g in regrouper(Si, ei, NIVEAUX).items()}
    f = np.asarray(optimiser(total, mini, SURDECOUPE, _arbre(S)))[ici]
    maj = {k: np.bincount(ei[f == k]).argmax() for k in np.unique(f)}
    v = np.array([maj[k] for k in f])
    k = np.unique(ei)
    n = np.array([(ei == a).sum() for a in k])
    R = np.array([[Si[np.ix_(ei == a, ei == b)].mean() for b in k] for a in k])
    return objet, L, (len(np.unique(f)), ari(ei, v)), [noms[int(a)] if isinstance(noms, dict) and int(a) in noms else str(a) for a in k], n, R


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reglages", type=Path)
    p.add_argument("--essai", required=True)
    p.add_argument("--tetes", nargs="+", required=True)
    p.add_argument("--objets", default=",".join(TOUS))
    p.add_argument("--fils", type=int, default=5)
    a = p.parse_args()
    r, tetes = json.loads(a.reglages.read_text(encoding="utf-8"))[a.essai], dict(x.split("=", 1) for x in a.tetes)
    moy = {}
    with ProcessPoolExecutor(a.fils) as ex:
        for o, L, (k, plafond), noms, n, R in ex.map(un, [(o, a.essai, r, tetes) for o in a.objets.split(",")]):
            print(f"\n{o}   {k} régions fines, plafond {plafond:.3f}\n{'':18s}" + "".join(f"{x:>7g}" for x in NIVEAUX))
            for m, l in L.items():
                print(f"{m:18s}" + "".join(f"{l[x]:7.3f}" for x in NIVEAUX), flush=True)
                moy.setdefault(m, []).append([l[x] for x in NIVEAUX])
            if o in ("sneakers", "Shoe"):
                print("cote moyenne entre matières\n" + " " * 34 + "".join(f"{x[:7]:>8s}" for x in noms))
                for x, m, l in zip(noms, n, R):
                    print(f"{x[:26]:26s}{m:6d}  " + "".join(f"{y:8.1f}" for y in l))
    print("\nmoyenne")
    for m, l in moy.items():
        print(f"{m:18s}" + "".join(f"{x:7.3f}" for x in np.mean(l, 0)) + f"   au meilleur niveau de chaque objet {np.mean(np.max(l, 1)):.3f}")


if __name__ == "__main__":
    principal()

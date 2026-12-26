"""E046 sur le banc simulé : quels niveaux votent pour les pièces fines ? python -m labo.e046_sim <dossier de lectures>"""

import sys

from labo.epaisseur import *
from labo.sim import SIM, lire_scene

BRAS = {"E045": U_FINE, "entier et tuiles": {"entier": 1, "tuiles": 1}, "tuiles": {"tuiles": 1, "entier": 1e-6}}
DEC = [0.0, 0.5, 1.0]


def un(chemin, n):
    la, ia, nc = reprendre(chemin)
    r, t, _ = lire_scene(n)
    t, m = t[ia] + 1, r.masque.numpy() > 0
    niv, mini, f = par_niveau(la, len(ia)), appuis_min(len(ia), nc), max(1, -(-max(m.shape) // COTE))
    s = []
    for u in BRAS.values():
        e, g, _ = par_epaisseur(niv, np.argwhere(m)[ia], m, f, mini, DEC, u)
        s.append([noter(x[e], t) for x in g])
    return s, len(np.unique(t[t > 0]))


if __name__ == "__main__":
    R = paralleles(un, [(f, int(f.stem)) for f in sorted((SIM / sys.argv[1]).glob("*.pt"))], 6)
    A, K = np.array([a for a, _ in R]), np.array([k for _, k in R])
    for i, nom in enumerate(BRAS):
        d = A[:, i, 1] - A[:, 0, 1]
        print(f"{nom:18s} tout {A[:, i].mean(0).round(3)} plusieurs {A[K > 1, i].mean(0).round(3)} homogènes {A[K == 1, i].mean(0).round(2)}"
              f" | écart à E045 {d.mean():+.4f} +- {d.std(ddof=1) / len(d) ** 0.5:.4f}")

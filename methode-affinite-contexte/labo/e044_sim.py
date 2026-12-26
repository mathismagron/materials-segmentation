"""E044 sur le banc simulé : découper avec une lecture, réunir avec une autre. Écarts scène par scène et leur erreur type.

python -m labo.e044_sim <dossier de lectures dans runs/sim>
"""

import sys

from labo.pyramide import *
from labo.sim import SIM, lire_scene

U = {"seul": {"entier": 1}, "gros": {"entier": 1, "gros": 1}, "trois": {"entier": 1, "gros": 1, "tuiles": 1}, "tuiles": {"entier": 1, "tuiles": 1}}
BRAS = {"actuelle": ("seul", "seul"), "E041, trois": ("trois", "trois"), "E044": ("seul", "gros"), "seul puis trois": ("seul", "trois"),
        "tuiles puis gros": ("tuiles", "gros"), "tuiles puis trois": ("tuiles", "trois")}
DEC = [0.0, 0.5, 1.0, 1.5]


def un(chemin, n):
    la, ia, nc = reprendre(chemin)
    t = lire_scene(n)[1][ia] + 1
    niv = par_niveau(la, len(ia))
    S = {k: melanger(niv, p) for k, p in U.items()}
    s = {}
    for nom, (a, b) in BRAS.items():
        e, g = deux_matrices(S[a], S[b], appuis_min(len(ia), nc), DEC)
        s[nom] = [(noter(x[e], t), int(x.max() + 1)) for x in g]
    return s, len(np.unique(t[t > 0]))


if __name__ == "__main__":
    d = SIM / sys.argv[1]
    R = paralleles(un, [(f, int(f.stem)) for f in sorted(d.glob("*.pt"))], 6)
    K = np.array([k for _, k in R])
    base = np.array([[a for a, _ in s["actuelle"]] for s, _ in R])
    print(len(K), "scènes,", int((K == 1).sum()), "homogènes. Décalages", DEC)
    for nom in BRAS:
        A = np.array([[a for a, _ in s[nom]] for s, _ in R])
        e = A[:, 1] - base[:, 1]
        print(f"{nom:18s} tout " + " ".join(f"{x:.3f}" for x in A.mean(0)) + " | plusieurs " + " ".join(f"{x:.3f}" for x in A[K > 1].mean(0))
              + " | homogènes " + " ".join(f"{x:.2f}" for x in A[K == 1].mean(0)) + f" | écart à 0,5 : {e.mean():+.3f} +- {e.std(ddof=1) / len(e) ** 0.5:.3f}")

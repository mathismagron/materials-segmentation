"""E041 sur le banc simulé : lire (`lire <jeu> [debut fin]`), puis comparer les mélanges et les décalages (`juger <jeu>`)."""

import sys
import time

from labo.pyramide import *
from labo.sim import SIM, lire_scene, scenes

MELANGES = {"176 seul": {"entier": 1}, "176 et gros": {"entier": 1, "gros": 1}, "176 et tuiles": {"entier": 1, "tuiles": 1},
            "les trois": {"entier": 1, "gros": 1, "tuiles": 1}}
DEC = [0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0]


def juger(chemin, n):
    la, ia, nc = reprendre(chemin)
    r, t, _ = lire_scene(n)
    t = t[ia] + 1
    yx = torch.nonzero(r.masque > 0).numpy()[ia].astype(float)
    f = max(1, -(-max(r.masque.shape) // COTE))
    niv = par_niveau(la, len(ia))
    s = {}
    for nom, p in (("pureté, 176", {"entier": 1}), ("pureté, 176+gros", {"entier": 1, "gros": 1})):
        S = choisir_echelle(niv, p, yx, f, appuis_min(len(ia), nc))
        s[nom] = [(noter(e, t), int(e.max() + 1)) for e in actuelle((S + S.T) / 2, nc, DEC)]
    for nom, p in MELANGES.items():
        s[nom] = [(noter(e, t), int(e.max() + 1)) for e in actuelle(melanger(niv, p), nc, DEC)]
    return s, len(np.unique(t[t > 0]))


if __name__ == "__main__":
    jeu = int(sys.argv[2])
    d = SIM / f"lectures_{jeu}"
    if sys.argv[1] == "lire":
        res = reseau()
        for n in scenes():
            f = d / f"{n:03d}.pt"
            if not f.exists():
                t = time.time()
                r, e, _ = lire_scene(n)
                ia = appuis(len(e))
                ls = lectures(res, r, jeu)
                garder(f, aux_appuis(ls, ia), ia, len(e))
                print(n, len(ls), f"{time.time() - t:.0f} s", flush=True)
    else:
        ns = [int(f.stem) for f in sorted(d.glob("*.pt"))]
        R = paralleles(juger, [(d / f"{n:03d}.pt", n) for n in ns], 6)
        K = np.array([k for _, k in R])
        print(len(ns), "scènes,", int((K == 1).sum()), "homogènes")
        for nom in R[0][0]:
            A = np.array([[a for a, _ in s[nom]] for s, _ in R])
            Kp = np.array([[k for _, k in s[nom]] for s, _ in R])
            print(f"{nom:14s} tout " + " ".join(f"{x:.3f}" for x in A.mean(0)) + "  | plusieurs " + " ".join(f"{x:.3f}" for x in A[K > 1].mean(0))
                  + "  | homogènes " + " ".join(f"{x:.2f}" for x in A[K == 1].mean(0)) + "  | K exacts " + " ".join(f"{x:.2f}" for x in (Kp == K[:, None]).mean(0)))

"""E045 aux appuis, à partir de lectures gardées : `sim <dossier>` sur le banc simulé, `banc <dossier de lectures>` sur le vrai banc (note comptée)."""

import sys

from labo.epaisseur import *
from labo.relire import cache
from labo.sim import SIM, lire_scene

DEC = [0.0, 0.5, 1.0, 1.5]


def un_sim(chemin, n):
    la, ia, nc = reprendre(chemin)
    r, t, _ = lire_scene(n)
    t, m = t[ia] + 1, r.masque.numpy() > 0
    niv, mini = par_niveau(la, len(ia)), appuis_min(len(ia), nc)
    e, g, ep = par_epaisseur(niv, np.argwhere(m)[ia], m, max(1, -(-max(m.shape) // COTE)), mini, DEC)
    b = actuelle(melanger(niv, {"entier": 1}), nc, DEC)
    return [noter(x[e], t) for x in g], [noter(x, t) for x in b], len(np.unique(t[t > 0])), float((ep[e] < BLOCS_FINS).mean())


def un_banc(dossier, nom):
    la, ia, nc = reprendre(RUNS / dossier / f"{nom}.pt")
    with np.load(cache(nom)) as z:
        h, w = int(z["forme"][0]), int(z["forme"][1])
        m = np.zeros(h * w, bool)
        m[z["cellules"]] = True
    m = m.reshape(h, w)
    e, g, ep = par_epaisseur(par_niveau(la, len(ia)), np.argwhere(m)[ia], m, max(1, -(-max(-(-h // 4) * 4, -(-w // 4) * 4) // COTE)), appuis_min(len(ia), nc), DEC)
    t = verites()[nom][ia]
    return [noter(x[e], t) for x in g], [int(x.max() + 1) for x in g], float((ep[e] < BLOCS_FINS).mean())


if __name__ == "__main__":
    if sys.argv[1] == "sim":
        d = SIM / sys.argv[2]
        R = paralleles(un_sim, [(f, int(f.stem)) for f in sorted(d.glob("*.pt"))], 6)
        A, B, K = np.array([r[0] for r in R]), np.array([r[1] for r in R]), np.array([r[2] for r in R])
        for nom, X in (("actuelle", B), ("E045", A)):
            print(f"{nom:10s} tout", X.mean(0).round(3), "plusieurs", X[K > 1].mean(0).round(3), "homogènes", X[K == 1].mean(0).round(2))
        x = A[:, 1] - B[:, 1]
        print(f"écart à 0,5 : {x.mean():+.3f} +- {x.std(ddof=1) / len(x) ** 0.5:.3f}, part d'appuis dans une région fine {np.mean([r[3] for r in R]):.2f}")
    else:
        R = dict(zip(TOUS, paralleles(un_banc, [(sys.argv[2], n) for n in TOUS], 6)))
        t = termes({n: r[0][1] for n, r in R.items()})
        print(ligne("E045 " + sys.argv[2], t), "| lectures", inscrire("E045", sys.argv[2], t))
        for n, (a, k, f) in R.items():
            if a[1] < 0.9:
                print(f"    {n:36s} note {a[1]:.2f} K {k[1]} fines {f:.2f} | à 0 {a[0]:.2f}, 1 {a[2]:.2f}, 1,5 {a[3]:.2f}")

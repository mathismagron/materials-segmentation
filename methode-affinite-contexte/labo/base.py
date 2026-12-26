"""Refait S aux appuis pour la version actuelle sur les trois jeux d'essais, et le plafond (oracle) du niveau de coupe par cas."""

import json

import numpy as np

from labo.commun import *

FINS = [round(x, 2) for x in np.arange(-2, 5.01, 0.25)]


def un(d, nom):
    z, b, ia, n = charger(d, nom)
    e = actuelle(cotes(z, b), n, FINS)
    t = verites()[nom][ia]
    return [noter(x, t) for x in e], [int(x.max() + 1) for x in e], len(np.unique(t[t > 0]))


if __name__ == "__main__":
    import sys
    for d in sys.argv[1:] or JEUX["t13"]:
        R = dict(zip(TOUS, paralleles(un, [(d, n) for n in TOUS])))
        i = FINS.index(0.5)
        t = termes({n: r[0][i] for n, r in R.items()})
        print(ligne(d, t), "| lectures", inscrire("base", d, t))
        print(ligne("  oracle du niveau par cas", termes({n: max(r[0]) for n, r in R.items()})))
        if d == JEUX["t13"][0] or len(sys.argv) > 1:
            for n in TOUS:
                a, k, kt = R[n]
                if a[i] < 0.9:
                    bons = [FINS[j] for j in range(len(FINS)) if a[j] >= max(a) - 0.01]
                    print(f"    {n:36s} Kt {kt} K {k[i]} note {a[i]:.2f} oracle {max(a):.2f} de {bons[0]} à {bons[-1]}")
        (RUNS / "base").mkdir(exist_ok=True)
        json.dump(R, open(RUNS / "base" / (d.replace("/", "_") + ".json"), "w"))

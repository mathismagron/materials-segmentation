"""Notes des scènes habillées par objet : python -m labo.par_objet <n par objet> <dossier de labo.gpu>... Un homogène vaut 1 s'il reste entier."""

import sys

import numpy as np
from donnees.evaluation import ari

from labo.noter_lot2 import RUNS

if __name__ == "__main__":
    par, *dossiers = sys.argv[1:]
    for d in dossiers:
        R = {}
        for f in sorted((RUNS / d).glob("*.npz")):
            n = int(f.stem.split("_")[0])
            with np.load(f) as z:
                v, e = z["vrai"], z["e"]
            m = v >= 0
            K = len(np.unique(v[m]))
            x = float(ari(e[m], v[m])) if K > 1 else float(len(np.unique(e)) == 1)
            R.setdefault((n - 95000) // int(par), []).append((n, K, len(np.unique(e[m])), x))
        print(f"{d:22s} " + " | ".join(f"objet {o} : tout {np.mean([x[3] for x in l]):.2f}, plusieurs {np.mean([x[3] for x in l if x[1] > 1] or [np.nan]):.2f} "
              f"({sum(x[1] > 1 for x in l)}), entiers {np.mean([x[3] for x in l if x[1] == 1] or [np.nan]):.2f}" for o, l in R.items()))

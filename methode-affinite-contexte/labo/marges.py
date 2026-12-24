"""Juge continu, sur le PC : log-cote moyenne entre matières différentes et dans une même matière, et aire sous la courbe des paires.

python -m labo.marges <dossier de labo.gpu --garder>... S_synth avance par marches (une pose du bol y vaut 0,036) : ces mesures bougent sans à-coups."""

import sys

import numpy as np
from scipy.stats import rankdata

from labo.commun import *
from labo.pyramide import melanger, par_niveau, reprendre

SUIVIS = [cas("s07_bol", p)[0] for p in POSES] + [cas(o)[0] for o in ("s09_relief", "s10_sneaker", "s11_camera_cinema", "s12_montre")]


def mesurer(f, nom):
    la, ia, _ = reprendre(f)
    niv = par_niveau(la, len(ia))
    S = melanger(niv, {k: 1 for k in niv}).numpy()
    t = verites()[nom][ia]
    ok = np.flatnonzero(t > 0)
    h = np.random.default_rng(0)
    i, j = h.choice(ok, 200_000), h.choice(ok, 200_000)
    s, meme = S[i, j], t[i] == t[j]
    # Paires équilibrées entre matières : chaque couple de matières pèse autant
    c = np.minimum(t[i], t[j]) * 1000 + np.maximum(t[i], t[j])
    moy = {k: s[c == k].mean() for k in np.unique(c) if (c == k).sum() > 50}
    inter = [v for k, v in moy.items() if k // 1000 != k % 1000]
    r = rankdata(s)
    auc = (r[meme].sum() - meme.sum() * (meme.sum() + 1) / 2) / meme.sum() / max(1, (~meme).sum())
    return np.mean([v for k, v in moy.items() if k // 1000 == k % 1000]), np.max(inter) if inter else np.nan, np.mean(inter) if inter else np.nan, auc


if __name__ == "__main__":
    for d in sys.argv[1:]:
        R = {n: mesurer(RUNS / d / "lectures" / f"{n}.pt", n) for n in SUIVIS}
        bol = np.array([R[n] for n in SUIVIS[:7]])
        print(f"{d:24s} bol, entre matières par pose " + " ".join(f"{x:+.1f}" for x in bol[:, 2]) + f" | moyenne {bol[:, 2].mean():+.2f}, dedans {bol[:, 0].mean():+.2f}")
        for n in SUIVIS[7:]:
            print(f"    {n:32s} même {R[n][0]:+.2f}  différentes {R[n][2]:+.2f} (la plus haute {R[n][1]:+.2f})  aire {R[n][3]:.3f}")

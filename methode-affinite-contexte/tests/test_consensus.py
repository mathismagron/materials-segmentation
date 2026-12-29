"""Le vote de plusieurs partitions : il garde ce que la majorité voit, et une partition aberrante ne compte pas."""

import numpy as np

from labo.consensus import accord, reporter, reunir

VRAI = np.repeat([0, 1, 2], 200)


def test_la_majorite_l_emporte():
    fusion = np.where(VRAI == 2, 1, VRAI)  # un tirage malheureux réunit deux matières
    g = reunir([VRAI, VRAI + 3, fusion, VRAI, VRAI], 5)
    assert len(np.unique(g)) == 3 and all(len(np.unique(g[VRAI == k])) == 1 for k in range(3))
    assert len(np.unique(reunir([fusion, fusion, VRAI], 5))) == 2


def test_accord_et_report():
    A = accord([VRAI, np.zeros(600, int)])
    assert A[0, 1] == 1 and A[0, 599] == 0.5
    P = np.random.default_rng(0).uniform(0, 1, (600, 3))
    N = np.tile([0, 0, 1.0], (600, 1))
    assert np.array_equal(reporter(P, N, 0.1, VRAI, P[::7], N[::7]), VRAI[::7])

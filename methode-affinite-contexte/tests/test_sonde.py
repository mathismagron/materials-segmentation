"""La sonde trouve une matière qui se voit dans les mesures, et ne prend pas l'endroit pour une matière."""

import numpy as np

from labo.reel.sonde import sonder


def test_sonde():
    h = np.random.default_rng(0)
    P = h.uniform(-1, 1, (4000, 3)) * [1, 3, 1]
    y = P[:, 0] > 0
    X = h.normal(size=(4000, 5))
    assert abs(sonder(X, P, y) - 0.5) < 0.04
    X[:, 2] += 2 * y
    assert sonder(X, P, y) > 0.85

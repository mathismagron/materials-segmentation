import numpy as np

from labo.reel.couples_tetes import cotes


def test_un_zero_qui_glisse_ne_compte_pas():
    h = np.random.default_rng(0)
    e = np.repeat([1, 2, 0], 500)
    z = h.normal(0, 0.1, (1500, 8)) + np.repeat([[0.0], [0.5], [9.0]], 500, 0)
    c, r = cotes(z, 3.0, e)
    c2, r2 = cotes(z, 2.0, e)
    assert set(c) == {(1, 1), (1, 2), (2, 2)}  # le bruit non jugé reste dehors
    assert c[1, 1] > 2.7 and c[1, 2] < 1.2
    assert abs(c2[1, 2] - c[1, 2] + 1) < 0.01 and abs(r2[1, 2] - r[1, 2]) < 0.01

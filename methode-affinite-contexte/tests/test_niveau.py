"""Le choix du niveau de coupe par la stabilité."""

import numpy as np

from labo.reel.niveau import choisir, stabilite

VRAI = np.repeat([0, 1, 2], 100)


def test_prend_le_palier():
    h = np.random.default_rng(0)
    bruit = [h.integers(0, 8, 300) for _ in range(4)]
    d = [*bruit[:2], VRAI, VRAI, VRAI, VRAI, VRAI, *bruit[2:]]
    i, s = choisir([-1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1], d)
    assert (d[i] == VRAI).all() and s[i] > 0.9


def test_un_seul_groupe_partout_reste_a_zero():
    d = [np.zeros(300, int)] * 5
    i, s = choisir([-0.5, -0.25, 0, 0.25, 0.5], d)
    assert i == 2 and s[i] == 1


def test_stabilite_basse_entre_decoupes_au_hasard():
    h = np.random.default_rng(1)
    assert stabilite([h.integers(0, 5, 500) for _ in range(5)]).max() < 0.1

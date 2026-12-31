import numpy as np

from labo.reel.sonde_fautes import moities, separer


def test_une_droite_se_juge_sur_des_pieces_neuves():
    h = np.random.default_rng(0)
    g = np.repeat(np.arange(24), 40)
    m = g % 2
    propre = h.normal(size=(24, 6))[g]  # chaque pièce a sa couleur à elle : apprise par coeur, elle ne sert à rien sur une pièce neuve
    bruit = propre + 0.3 * h.normal(size=(len(g), 6))
    ga, gb = np.arange(0, 24, 2), np.arange(1, 24, 2)
    assert 0.2 < separer(bruit, ga, gb, g) < 0.8
    assert separer(np.c_[bruit, 3.0 * m + 0.3 * h.normal(size=len(g))], ga, gb, g) > 0.95


def test_les_moities_sont_d_un_seul_tenant():
    P, g = np.zeros((80, 3)), np.repeat(np.arange(8), 10)
    P[:, 0] = g
    a, b = moities(P, np.arange(8), g)
    assert {tuple(sorted(a)), tuple(sorted(b))} == {(0, 1, 2, 3), (4, 5, 6, 7)}

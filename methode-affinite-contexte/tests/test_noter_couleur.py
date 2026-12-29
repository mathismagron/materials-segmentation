"""Les zones sûres par la couleur ne se recouvrent pas."""

import numpy as np

from labo.reel.noter_couleur import OBJETS, zones_sures


def test_zones_disjointes():
    h = np.random.default_rng(0)
    base, lignes = h.random((20000, 3)), h.integers(0, 100, 20000)
    for o in OBJETS:
        z = np.array(list(zones_sures(o, base, lignes, 100).values()))
        assert z.sum(0).max() <= 1 and (z.sum(1) > 50).all()


def test_couleurs_attendues():
    z = zones_sures("obj_13_mushroom", np.array([[0.7, 0.3, 0.15], [0.8, 0.8, 0.75], [0.8, 0.8, 0.75]]), np.array([10, 10, 90]), 100)
    assert z["feutre"].tolist() == [True, False, False] and z["pastilles"].tolist() == [False, True, False] and z["pied"].tolist() == [False, False, True]

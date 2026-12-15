import numpy as np
import pytest

from matseg.courbes_s29 import FORMES, geometrie, rendre, visible
from matseg.stabilite_s29 import tirages, restreindre
from matseg.echelle import ECHELLE_RVB


def test_tirages():
    noyau, lots = tirages()
    for i in range(3):
        petit, grand = lots[6000, i], lots[20000, i]
        assert len(np.unique(petit)) == 6000 and len(np.unique(grand)) == 20000
        assert np.isin(petit, grand).all()
        j = (i+1) % 3
        np.testing.assert_array_equal(np.intersect1d(petit, lots[6000, j]), noyau)
        assert len(np.intersect1d(grand, lots[20000, j])) == 8000


def test_rayons():
    d = np.array([[0, 0, 1], [70, 0, 15], [20, 0, 10], [0, 1, -1]])
    assert visible(np.zeros(3), d, FORMES["cuvette"]).tolist() == [True, False, True, False]


@pytest.mark.parametrize("forme", FORMES)
def test_interventions(forme):
    g = geometrie(FORMES[forme], "ideal", 60)
    a, b, a2 = (rendre(g, 2, "ideal", v) for v in ("A", "B", "A2"))
    np.testing.assert_array_equal(a["rvb_E"], a2["rvb_E"])
    np.testing.assert_array_equal(a["drapeaux"], b["drapeaux"])
    assert np.any(a["rvb_E"] != b["rvb_E"])
    c = rendre(g, 2, "plafond", "A")
    sat = (a["rvb_E"]*ECHELLE_RVB).max(-1) >= .65
    np.testing.assert_array_equal(sat, (c["drapeaux"] & 4) != 0)
    h = geometrie(FORMES[forme], "normale", 60)
    np.testing.assert_array_equal(a["rvb_E"], rendre(h, 2, "normale", "A")["rvb_E"])
    dot = (a["normales"]*h[0]["normales"]).sum(1)
    np.testing.assert_allclose(np.degrees(np.arccos(dot)), 1.5)
    d = restreindre(c, np.arange(0, 60, 2), [4, 5])
    assert np.isin(d["obs_pose"], [4, 5]).all()
    np.testing.assert_array_equal(d["obs_point"], np.repeat(np.arange(30), np.diff(d["debut"])))

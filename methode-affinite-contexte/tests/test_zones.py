"""La coupe de `sneakers` et le compte des erreurs."""

import numpy as np
import pytest

from labo.reel import zones


def test_les_deux_cotes_et_la_bande():
    milieu = zones.NORMALE * zones.DECALAGE  # un point du plan
    assert zones.cote([milieu])[0] == 0
    assert zones.cote([milieu + 3 * zones.NORMALE])[0] == 1
    assert zones.cote([milieu - 3 * zones.NORMALE])[0] == -1
    assert abs(np.linalg.norm(zones.NORMALE) - 1) < 1e-6


def test_ari_comme_celui_du_socle():
    evaluation = pytest.importorskip("donnees.evaluation")
    h = np.random.default_rng(0)
    v = h.integers(1, 5, 4000)
    e = np.where(h.random(4000) < 0.7, v, h.integers(1, 7, 4000))
    assert abs(zones.ari_table(zones.table(v, e)[0]) - evaluation.ari(e, v)) < 1e-9


def test_couts_designe_le_couple_reuni():
    v = np.repeat([1, 2, 3], [400, 300, 300])
    e = np.where(v == 3, 2, 1)  # 1 et 2 réunis
    C, _, _ = zones.table(v, e)
    r = zones.couts(C, ["tige", "talon", "mousse"])
    assert next(iter(r["reunies"])) == "talon et tige" and r["total_coupees"] == 0
    assert r["ari_si_separe"]["talon et tige"] == 1.0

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


def test_separation_et_temoins():
    h = np.random.default_rng(0)
    P = h.uniform(0, 100, (6000, 3))
    v = 1 + (P[:, 0] // 12.5).astype(int)  # huit matières en tranches
    e = np.where(v <= 4, 1, 2)
    C, _, _ = zones.table(v, e)
    s = zones.separation(C)
    assert s == {"entieres": 8, "pures": 0, "separes": 16, "couples": 28}
    grossiere = np.where(v == 1, 1, 2)
    t = zones.temoins(v, v, P, grossiere, tirages=30)
    assert t["bandes"]["moyenne"] < 0.5 and t["reference_coupee"]["sans_coupe"] < t["reference_coupee"]["moyenne"] < 1  # couper au hasard fait monter une carte trop grossière


def test_intervalles_des_ecarts():
    h = np.random.default_rng(0)
    P = h.uniform(0, 100, (6000, 3))
    v = 1 + (P[:, 0] // 25).astype(int)
    bruit = lambda p: np.where(h.random(6000) < p, v, h.integers(1, 5, 6000))
    r = zones.ecarts(v, {"bonne": bruit(0.95), "moins bonne": bruit(0.7), "pareille": bruit(0.95)}, P, tirages=300)
    assert r["bonne"]["ecart"] == (0.0, 0.0, 0.0) and r["moins bonne"]["ecart"][1] > 0.1
    a, b, c = r["pareille"]["ecart"]
    assert b < 0 < c and b < a < c and r["bonne"]["ari"][1] < r["bonne"]["ari"][0] < r["bonne"]["ari"][2]


def test_entiere_et_pure_ne_recompense_pas_les_fusions():
    """Une carte à un seul groupe garde toutes les matières « entières », mais n'en trouve aucune."""
    fusion = zones.separation(np.array([[50.0], [30.0], [20.0]]))
    assert (fusion["entieres"], fusion["pures"]) == (3, 0)
    assert zones.separation(np.array([[90.0, 10.0]]))["pures"] == 1  # une seule matière, presque entière
    # la première est seule dans son groupe, la deuxième absorbe la troisième, petite : elle reste pure à 90 %, la troisième non
    mele = zones.separation(np.array([[100.0, 0.0], [0.0, 90.0], [0.0, 10.0]]))
    assert (mele["entieres"], mele["pures"]) == (3, 2)

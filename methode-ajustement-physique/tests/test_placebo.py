import numpy as np

from matseg import placebo


def sommes_jouet(n, rng):
    return {"qq": rng.random((n, 3)) + 1, "qs": rng.random((n, 48, 3)), "ss": rng.random((n, 48)) + 1}


def test_gain_par_sommes_reunies_egal_au_gain_par_points():
    rng = np.random.default_rng(0)
    SA, SB = sommes_jouet(100, rng), sommes_jouet(100, rng)
    i1, i2 = np.arange(40), np.arange(40, 100)
    direct = placebo.gain(SA, SB, i1, i2)
    reunies = placebo.gain_sommes(placebo.sommes(SA, i1), placebo.sommes(SB, i1), placebo.sommes(SA, i2), placebo.sommes(SB, i2))
    assert np.isclose(direct, reunies)


def test_gain_fort_entre_deux_lobes_differents_et_faible_dans_un_seul():
    """Deux zones aux lobes très différents, mêmes lobes sur les deux moitiés de poses : gain net. Une zone coupée en
    deux : gain nul."""
    rng = np.random.default_rng(1)
    n, na = 200, 48
    ss = np.ones((n, na))
    qs = np.zeros((n, na, 3))
    qs[:100, 5] = 1.0   # zone 1 : lobe d'indice 5
    qs[100:, 30] = 1.0  # zone 2 : lobe d'indice 30
    qq = np.ones((n, 3)) * 1.05
    S = {"qq": qq, "qs": qs + rng.normal(0, 0.01, qs.shape).clip(0), "ss": ss}
    vrai = placebo.gain(S, S, np.arange(100), np.arange(100, 200))
    seul = placebo.gain(S, S, np.arange(50), np.arange(50, 100))
    assert vrai > 1 and abs(seul) < 0.05


def test_regions_couvrent_tous_les_points_et_paires_ordonnees():
    rng = np.random.default_rng(2)
    p = rng.normal(size=(600, 3))
    r, paires = placebo.regions(p, 60)
    assert len(r) == 600 and r.min() == 0
    assert all(a < b for a, b in paires)

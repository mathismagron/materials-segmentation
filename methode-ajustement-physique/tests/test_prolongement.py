import numpy as np
import pytest

from matseg import prolongement as pr


def test_composante_sans_ancre_et_etiquettes_arbitraires():
    # Deux composantes séparées, une seule observée. Les points 20 à 39 se rabattent sur le point 19.
    points = np.r_[np.arange(20), np.arange(100, 120)][:, None].astype(float)
    vus = np.zeros(40, bool)
    vus[[0, 19]] = True
    z = np.full(40, -1)
    z[vus] = [12, 4]
    for harmonique in (False, True):
        p = pr.prolonger(points, vus, z, harmonique)
        assert np.array_equal(p[vus], z[vus])
        # Après symétrisation, les points 9 et 10 sont chacun reliés aux 19 autres.
        # Le prolongement harmonique donne donc deux égalités, toutes deux pour la première classe.
        limite = 11 if harmonique else 10
        assert (p[:limite] == 12).all() and (p[limite:] == 4).all()
    assert (z[~vus] == -1).all()


def test_ancre_unique_et_absence_de_mesures():
    p = np.arange(5)[:, None]
    z = np.array([5, 5, 8, 8, 8])
    assert (pr.prolonger(p, z == 8, z) == 8).all()
    with pytest.raises(ValueError, match="Aucun point vu"):
        pr.prolonger(p, z < 0, z)


def test_appariement_fixe_sur_les_points_vus():
    a = np.array([1, 0, 0, 0, 1, 1])
    b = np.array([7, 4, 7, 7, 4, 4])
    assert pr.changements(a, b, np.arange(6) < 2) == {"vus": 0, "non_vus": 4}

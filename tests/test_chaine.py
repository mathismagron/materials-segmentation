"""Garde-fou de la chaîne des mesures : échoue si une convention de repère ou l'ordre des LED casse."""

import os

import numpy as np
import pytest

from matseg.dome import alpha_de_demi_largeur, demi_largeur_ggx, demi_largeur_ggx_numerique
from matseg.mesures import charger_scene, echantillonner_points, rassembler
from matseg.verification import accord_mat, erreur_normale


def test_demi_largeur_ggx():
    for alpha in (0.05, 0.1, 0.3, 0.5, 0.8):
        assert abs(demi_largeur_ggx(alpha) - demi_largeur_ggx_numerique(alpha)) < 1e-3
        assert abs(alpha_de_demi_largeur(demi_largeur_ggx(alpha)) - alpha) < 1e-9
    assert abs(demi_largeur_ggx(0.3, 0.1) - demi_largeur_ggx_numerique(0.3, 0.1)) < 1e-3
    assert np.isnan(demi_largeur_ggx(0.9))


@pytest.mark.skipif("MATERIALS_SEG_DATA" not in os.environ, reason="MATERIALS_SEG_DATA n'est pas défini")
def test_la_bonne_convention_gagne():
    base = charger_scene("lego", "d8")
    points, normales, n_geo = echantillonner_points(base, 2000, graine=1)

    def accord(**options):
        scene = charger_scene("lego", "d8", base=base, **options)
        t = rassembler(scene, points, normales, n_geo, poses=[5, 33, 60])
        return np.nanmedian(accord_mat(t)[0]), np.nanmedian(erreur_normale(t, normales))

    residu, angle = accord()
    assert residu < 0.3 and angle < 12, (residu, angle)
    for options in ({"retournement_w": False}, {"decalage_led": 1}, {"decalage_led": -1}):
        r, a = accord(**options)
        assert r > 1.5 * residu and a > 2 * angle, (options, r, a, residu, angle)


if __name__ == "__main__":
    test_demi_largeur_ggx()
    test_la_bonne_convention_gagne()
    print("ok")


def test_diffus_rugueux_se_reduit_a_lambert():
    import numpy as np

    from matseg.diffus import oren_nayar

    nl, nv, lv = np.array([0.2, 0.9]), np.array([0.5, 0.8]), np.array([0.7, 0.95])
    assert np.allclose(oren_nayar(nl, nv, lv, 0.0), 1.0)
    assert (oren_nayar(nl, nv, lv, 0.5) < 1.0 + 0.45).all() and (oren_nayar(nl, nv, lv, 0.5) > 0.5).all()

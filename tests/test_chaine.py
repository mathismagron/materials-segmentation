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


def test_ajustement_retrouve_deux_rugosites():
    import numpy as np

    from matseg import ajustement as aj
    from matseg.etape_b import COULEURS, PROPRE, simuler
    from matseg.mesures import normer

    rng = np.random.default_rng(0)
    n_points, n_vues = 120, 40
    i = np.repeat(np.arange(n_points), n_vues)
    v = normer(np.array([0.0, 0.0, 1.0]) + 0.5 * rng.standard_normal((len(i), 3)))
    l = normer(v[:, None] + 0.35 * rng.standard_normal((len(i), 30, 3))).astype(np.float32)
    d = {"i": i, "v": v, "l": l, "lv": np.einsum("nki,ni->nk", l, v), "n0": np.tile([0.0, 0.0, 1.0], (n_points, 1))}
    materiau, couleur = np.arange(n_points) % 2, rng.integers(0, len(COULEURS), n_points)
    m = simuler(d, [0.1, 0.4], materiau, couleur, PROPRE, rng)
    cout, candidats, _ = aj.couts(d, m, d["n0"], np.ones(l.shape[:2], bool))
    etiquettes, choisis, _ = aj.regrouper(cout, 2)[1]
    assert aj.ari(etiquettes, materiau) == 1.0
    assert sorted(np.round(candidats[choisis][:, 0], 2)) == [0.1, 0.4]

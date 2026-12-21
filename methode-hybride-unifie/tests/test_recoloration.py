import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

from hybride_unifie.cli import _cache_p1, _predire_p1
from hybride_unifie.recoloration import MODES_P1, VERSION_P1, recolorer_exr


def test_pile_exr_masque_saturation_et_determinisme():
    images = np.tile(np.array([0.3, 0.1, 0.2], np.float32), (7, 2, 2, 1))
    images[0, 0, 0] = [1, 0.2, 0.6]
    masque = np.array([[True, True], [False, False]])
    avant = images.copy()
    resultats = []
    for mode in MODES_P1:
        recol = recolorer_exr(images, masque, mode)
        np.testing.assert_array_equal(recol, recolorer_exr(images, masque, mode))
        np.testing.assert_array_equal(recol[:, ~masque], avant[:, ~masque])
        np.testing.assert_array_equal(recol[0, 0, 0], avant[0, 0, 0])
        assert not np.array_equal(recol, avant)
        assert all(not np.array_equal(recol, autre) for autre in resultats)
        resultats.append(recol)
    np.testing.assert_allclose(resultats[0][1, 0, 0], [0.1, 0.2, 0.3])
    np.testing.assert_array_equal(images, avant)


@pytest.mark.parametrize("mode", MODES_P1)
def test_p1_recalcule_le_reseau_et_transmet_ses_sorties(monkeypatch, mode):
    from hybride_unifie import fusion

    masque = np.ones((1, 2), dtype=bool)
    carte = np.array([[0, 1]])
    d = SimpleNamespace(meta={"recoloration_exr": mode}, masque=masque)
    cache = {"meta": {"recoloration_exr": mode, "jeu": "j", "objet": "o", "tier": "d8",
                      "n_vues": 8, "recol_delta_rel": 0.25}, "masque": masque, "gains_led": [0.8]}
    res = {"diagnostics": {"c_illum": [1, 2, 3]}}

    def segmenter(modele, donnees, cfg, cache_m1, cfg_m1, prior, device):
        # Le témoin physique doit venir de la même image recolorée.
        assert donnees is d and cache_m1 is cache
        return SimpleNamespace(carte_pixels=carte, n_groupes=2)

    def fusionner(pred, k, cm, rm, cfg, prior):
        assert pred is carte and k == 2 and cm is cache and rm is res
        return pred, k, []

    def raffiner(pred, m, *args, **kwargs):
        assert pred is carte and kwargs["gains_led"] == [0.8]
        np.testing.assert_array_equal(kwargs["c_illum"], [1, 2, 3])
        images = np.random.default_rng(1).uniform(0, 0.5, (5, 1, 2, 3))
        scene = SimpleNamespace(masque=lambda pose: masque)
        np.testing.assert_array_equal(kwargs["recolor_fn"](images, scene, 0), recolorer_exr(images, masque, mode))
        return pred

    monkeypatch.setattr(fusion, "segmenter_avec_temoins", segmenter)
    monkeypatch.setattr(fusion, "fusionner_gnn_et_physique", fusionner)
    monkeypatch.setattr(fusion, "raffiner_corridor_multivues_p1", raffiner)
    monkeypatch.setattr(fusion, "absorber_groupes_inverifiables", lambda pred, cm, cfg, prior: (pred, 0))
    opts = dict(mode=mode, modele=None, cfg_g=None, device="cpu", cfg_m1=None, prior=None, ray_backend="auto")
    assert _predire_p1(d, cache, res, **opts)[0] is carte
    d.meta.clear()
    with pytest.raises(ValueError, match="incohérente"):
        _predire_p1(d, cache, res, **opts)


@pytest.mark.skipif(os.environ.get("TEST_EXR_P1") != "1", reason="Nécessite s03 d8")
def test_p1_exr_s03():
    from hybride_unifie.cache import BANC_DEFAUT, extraire_cache_scene
    from hybride_unifie.garde import GARDE_VERITE
    from hybride_unifie.gnn.photometrie import extraire_regions_multi_vues_modes
    from hybride_unifie.gnn.types import ConfigPhotometrie

    with GARDE_VERITE:
        obj = "s03_croisement"
        original = extraire_cache_scene(BANC_DEFAUT, obj, n_vues=1)
        original["meta"] = json.loads(str(original["meta_json"].item()))
        ref = extraire_regions_multi_vues_modes(
            BANC_DEFAUT, obj, [1], {"geo_albedo": ConfigPhotometrie(taille_region_mm=1.4)}
        )[1, "geo_albedo"]
        empreintes = {ref.meta["hash_config"]}
        for mode in MODES_P1:
            cache = _cache_p1(original, mode, "auto")
            cfg = ConfigPhotometrie(taille_region_mm=1.4, recoloration_mode=f"{VERSION_P1}_{mode}")
            d = extraire_regions_multi_vues_modes(BANC_DEFAUT, obj, [1], {"geo_albedo": cfg})[1, "geo_albedo"]
            assert cache["meta"]["recoloration_exr"] == d.meta["recoloration_exr"] == mode
            np.testing.assert_array_equal(cache["masque"], d.masque)
            assert not np.array_equal(original["I_cal"], cache["I_cal"])
            assert d.rgb_moy is not None and not np.array_equal(d.rgb_moy, ref.rgb_moy)
            assert d.meta["hash_config"] not in empreintes
            empreintes.add(d.meta["hash_config"])
            print(mode, cache["meta"]["recol_delta_rel"], d.n_regions)
        assert GARDE_VERITE.verite_open_count == 0

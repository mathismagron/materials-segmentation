"""Intégration du masque E010 dans la commande d'évaluation, sans données externes."""

import json
from dataclasses import replace

import numpy as np
import pytest
import torch

from reseau_regions import cli, solveur
from reseau_regions.contraste import COTE, dispositif, profil, simuler
from reseau_regions.garde import GARDE_VERITE
from reseau_regions.modele import RegionPhysGNN, sous_angle
from reseau_regions.photometrie import sauver_regions_npz
from reseau_regions.types import ConfigSolveur


@pytest.fixture(scope="module")
def exemple():
    alpha, _ = profil("constant", 0.5, 0)
    d = simuler(dispositif(46000), alpha, 8, 46000)
    carte = np.arange(d.n_regions, dtype=np.int32).reshape(COTE, COTE)
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(46)
        modele = RegionPhysGNN().eval()
    return modele, replace(d, carte_regions=carte, masque=carte >= 0)


def test_inference_directe_identique_a_e010(exemple):
    modele, d = exemple
    reference = solveur.inferer_reseau(modele, sous_angle(d, 29))
    masque = solveur.inferer_reseau(modele, d, masque_29=True)
    for cle, valeurs in reference.items():
        np.testing.assert_array_equal(masque[cle], valeurs)
    cfg = ConfigSolveur(masque_29=True)
    direct = solveur.segmenter_regions(modele, d, cfg)
    cache = solveur.segmenter_regions(modele, d, cfg, preds_cache=masque)
    np.testing.assert_array_equal(direct.p_diff_aretes, reference["p_diff"].astype(np.float32))
    np.testing.assert_array_equal(direct.labels_regions, cache.labels_regions)
    with pytest.raises(ValueError, match="incompatible"):
        solveur.segmenter_regions(modele, d, ConfigSolveur(), preds_cache=masque)
    with pytest.raises(ValueError, match="incompatible"):
        solveur.segmenter_regions(modele, d, cfg, preds_cache=solveur.inferer_reseau(modele, d))


@pytest.mark.parametrize("actif", [False, True])
def test_evaluer_calibre_et_predit_avec_le_meme_masque(exemple, tmp_path, monkeypatch, actif):
    modele, d = exemple
    torch.save({"model": modele.state_dict()}, tmp_path / "modele.pt")
    sauver_regions_npz(d, tmp_path / "exemple.npz")
    # Toutes les scènes pointent sur un même petit graphe. Ce test contrôle le
    # parcours du programme et le rapport, sans prétendre mesurer ces objets.
    scenes = cli.SCENES_D8_HOMOG + cli.SCENES_D8_MULTI + cli.SPHERES_CALIB + (("martine", "sneakers", "d4"),)
    fichiers = {cli._cle_cache_nom(*s, 8, "geo"): "exemple.npz" for s in scenes}
    fichiers[cli._cle_cache_nom("martine", "rock", "d8", 8, "geo_mr")] = "exemple.npz"
    fichiers[cli._cle_cache_nom("synthetic-cluster", "s03_croisement", "d8", 8, "geo_recol")] = "exemple.npz"
    (tmp_path / "index_caches.json").write_text(json.dumps({"fichiers": fichiers}), encoding="utf-8")

    def verite(*args, **kwargs):
        assert not GARDE_VERITE.actif
        return np.ones((COTE, COTE), dtype=np.uint8), {}

    appels = []
    original = solveur.inferer_reseau

    def verifier(*args, **kwargs):
        assert GARDE_VERITE.actif
        appels.append(kwargs.get("masque_29", False))
        return original(*args, **kwargs)

    monkeypatch.setattr(cli, "charger_verite_pose", verite)
    monkeypatch.setattr(cli, "inferer_reseau", verifier)
    monkeypatch.setattr(solveur, "inferer_reseau", verifier)
    options = ["evaluer", "--ckpt", str(tmp_path / "modele.pt"), "--cache-dir", str(tmp_path),
               "--out-dir", str(tmp_path), "--vues", "8", "--modes", "geo", "--poids-varpro", "0",
               "--sneakers"]
    if actif:
        options.append("--masque-29")
    assert cli.main(options) == 0
    rapport = json.loads((tmp_path / "rapport_eval.json").read_text(encoding="utf-8"))
    assert rapport["masque_local_deg"] == (29 if actif else None)
    assert rapport["verite_open_count"] == 0
    assert set(rapport["calibrations"]) == {"v8_geo_vp00", "v8_geo_vp00_mr"}
    assert {"rock_mr", "sneakers", "s03_croisement_recol"} <= rapport["variantes"]["v8_geo_vp00"]["scenes"].keys()
    assert appels == [actif] * (len(scenes) + 6)  # cibles, deux compléments et deux calibrations de trois objets

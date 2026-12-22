"""Contrôles du protocole Q15, sans téléchargement ni poids entraînés."""

import numpy as np
import pytest
import torch

from reseau_regions.contraste import COTE, bilan, dispositif, mesurer, profil, simuler
from reseau_regions.modele import RegionPhysGNN
from reseau_regions.types import ConfigSolveur


def test_profils_apparies():
    marche, classes = profil("marche", 0.2, 0.4)
    rampe, unique = profil("rampe", 0.2, 0.4)
    constant, temoin = profil("constant", 0.2, 0)
    assert np.bincount(classes).tolist() == [COTE**2 // 2] * 2
    assert not unique.any() and not temoin.any()
    assert torch.allclose(constant, torch.full_like(constant, 0.04))
    assert marche.min() == rampe.min() == constant.min()
    assert marche.max() == rampe.max() == pytest.approx(0.36)
    assert torch.unique(rampe).numel() == COTE


def test_orientation_oblique_conserve_les_extremes():
    vertical, a = profil("marche", 0.5, 0.4)
    oblique, b = profil("marche", 0.5, 0.4, 33.0)
    rampe, c = profil("rampe", 0.5, 0.4, 33.0)
    assert not np.array_equal(a, b)
    assert np.bincount(a).tolist() == np.bincount(b).tolist()
    assert torch.equal(vertical.sort().values, oblique.sort().values)
    assert rampe.min() == oblique.min() and rampe.max() == oblique.max()
    assert not c.any()


def test_rendu_apparie_et_solveur():
    scene = dispositif(41000)
    alpha, _ = profil("constant", 0.2, 0)
    rampe, _ = profil("rampe", 0.2, 0)
    d = simuler(scene, alpha, 1, 41000)
    jumeau = simuler(scene, rampe, 1, 41000)
    np.testing.assert_array_equal(d.exces_brut_rvb, jumeau.exces_brut_rvb)
    assert d.aretes.shape == (2 * COTE * (COTE - 1), 2)
    assert d.meta["mode_decoupage"] == "geo"
    marche, verite = profil("marche", 0.2, 0.4)
    multi = simuler(scene, marche, 8, 41000)
    mono = simuler(scene, marche, 1, 41000)
    np.testing.assert_array_equal(mono.centres_3d, multi.centres_3d)
    assert np.all(multi.compte_ang >= mono.compte_ang)
    assert multi.compte_ang.sum() > mono.compte_ang.sum() > 0
    with torch.random.fork_rng(devices=[]), torch.inference_mode():
        torch.manual_seed(123)
        scores = mesurer(RegionPhysGNN().eval(), multi, ConfigSolveur(tau_loc=0.248, tau_glob=0.248), verite)
    assert 1 <= scores["k"] <= COTE**2
    assert np.isfinite(list(scores.values())).all()


def test_succes_sur_la_meme_graine():
    def essai(k_marche, ari, k_rampe, k_constant):
        m = dict(k=k_marche, ari=ari, k_local=2, msym=1, rappel=1, frontiere_observee=1,
                 p_bord=1, p_interieur=0, fausses_coupes=0)
        return dict(marche=m, rampe={"k": k_rampe}, constant={"k": k_constant})

    scores = bilan([essai(2, 0.80, 1, 1), essai(2, 0.79, 1, 1), essai(3, 0.95, 1, 1),
                    essai(2, 1, 2, 1), essai(2, 1, 1, 2)])
    assert scores["marche_ok"] == 3
    assert scores["rampe_ok"] == scores["constant_ok"] == 4
    assert scores["succes"] == 1

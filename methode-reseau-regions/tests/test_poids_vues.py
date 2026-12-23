"""Contrôles des interventions sur les statistiques du réseau local."""

from dataclasses import replace

import numpy as np
import pytest
import torch

from reseau_regions.contraste import dispositif, mesurer, profil, simuler
from reseau_regions.modele import RegionPhysGNN, donnees_vers_entrees_torch
from reseau_regions.poids_vues import effectif, par_tranche, ponderer, variantes
from reseau_regions.solveur import inferer_reseau
from reseau_regions.types import ConfigSolveur


@pytest.fixture(scope="module")
def graphe():
    alpha, verite = profil("marche", 0.5, 0.2)
    return simuler(dispositif(42000), alpha, 1, 42000), verite


def test_comptages_sans_changement_de_signal(graphe):
    face, verite = graphe
    initial = effectif(face)
    vues = ponderer(face, 6)
    repetitions = ponderer(face, 8)
    cas = {k: (physique, entree) for k, physique, entree in variantes(face, vues, repetitions)}
    assert cas["V_vers_F"][0] is vues
    assert cas["R_vers_F"][0] is repetitions
    for cle in ("V_vers_F", "R_vers_F"):
        assert effectif(cas[cle][1]) == pytest.approx(initial)
    assert effectif(cas["F_vers_V"][1]) == pytest.approx(6 * initial)
    assert effectif(face) == initial
    avant = donnees_vers_entrees_torch(face)
    apres = donnees_vers_entrees_torch(vues)
    torch.testing.assert_close(avant["bin_obs"], apres["bin_obs"])
    torch.testing.assert_close(avant["stats"]["y_phys_log"], apres["stats"]["y_phys_log"])
    assert not torch.equal(avant["bin_feat"], apres["bin_feat"])
    a, b = par_tranche(face, verite), par_tranche(vues, verite)
    assert a["aretes_communes"] == b["aretes_communes"]
    np.testing.assert_allclose(a["ecarts_cumules"], b["ecarts_cumules"], atol=1e-6)


def test_refus_effectif_nul(graphe):
    d, _ = graphe
    vide = replace(d, compte_ang=np.zeros_like(d.compte_ang), compte_sature=np.zeros_like(d.compte_sature))
    with pytest.raises(ValueError, match="sans observation"):
        list(variantes(d, vide, d))


def test_cache_sans_intervention_reproduit_le_solveur(graphe):
    d, verite = graphe
    with torch.random.fork_rng(devices=[]), torch.inference_mode():
        torch.manual_seed(127)
        modele = RegionPhysGNN().eval()
        cfg = ConfigSolveur(tau_loc=0.248, tau_glob=0.248)
        scores = mesurer(modele, d, cfg, verite)
        preds = inferer_reseau(modele, ponderer(d, 1.0))
        assert mesurer(modele, d, cfg, verite, preds_cache=preds) == scores

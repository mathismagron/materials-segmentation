import numpy as np
import pytest
import torch

from hybride_unifie.gnn.modele import RegionPhysGNN
from hybride_unifie.gnn.solveur import _couper_en_morceaux, _mediane_ponderee, _scores_morceaux
from hybride_unifie.gnn.types import DonneesRegions


@pytest.fixture
def donnees():
    rng, n = np.random.default_rng(0), 90
    normales = rng.normal(size=(n, 3))
    centres = np.array([1.8, 5.2, 9.5, 15.5, 24.0, 36.5, 54.5])
    return DonneesRegions(
        n_regions=n, n_tranches=7, tranches_centres_deg=centres, tranches_bornes_deg=np.stack([centres, centres], 1),
        poids_px=np.full(n, 10.0), centres_3d=rng.normal(size=(n, 3)),
        normales_moy=normales / np.linalg.norm(normales, axis=1, keepdims=True), courbure_locale=np.zeros(n),
        aretes=np.zeros((0, 2), np.int32), longueurs_aretes=np.zeros(0), exces_rvb=rng.random((n, 2, 7, 3)),
        exces_brut_rvb=rng.random((n, 2, 7, 3)), poids_ang=np.ones((n, 2, 7)), compte_ang=np.ones((n, 2, 7), np.int32),
        compte_sature=np.zeros((n, 2, 7), np.int32), taux_sature=np.zeros((n, 2, 7)), chi_spec=np.zeros((n, 2, 2)),
        poids_chi=np.zeros((n, 2)), albedo_rvb=np.zeros((n, 3)), albedo_lab=np.zeros((n, 3)), gains_led=np.ones(4),
        sigma_diffus=0.05,
    )


def test_les_morceaux_respectent_les_groupes_et_la_taille(donnees):
    lab = np.repeat([0, 1, -1], [50, 30, 10])
    morceau, groupe = _couper_en_morceaux(donnees, lab, 12)
    assert (morceau[lab < 0] == -1).all()
    assert np.array_equal(groupe[morceau[lab >= 0]], lab[lab >= 0])
    assert np.bincount(morceau[morceau >= 0]).max() <= 12


def test_quelques_intrus_ne_deplacent_pas_la_mediane():
    assert _mediane_ponderee(np.array([[0.1, 0.1, 0.99]]), np.array([[5.0, 4.0, 1.0]])) == pytest.approx(0.1)
    assert _mediane_ponderee(np.array([[0.1, 0.99]]), np.array([[1.0, 9.0]])) == pytest.approx(0.99)


def test_les_scores_entre_morceaux_sont_symetriques(donnees):
    morceau, groupe = _couper_en_morceaux(donnees, np.zeros(90, int), 20)
    P, px = _scores_morceaux(RegionPhysGNN().eval(), donnees, morceau, len(groupe), "cpu")
    assert np.array_equal(P, P.T) and px.sum() == pytest.approx(900)
    assert ((P >= 0) & (P <= 1)).all()

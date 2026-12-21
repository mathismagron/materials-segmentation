"""Preuve exigée d'un groupe que la physique ajoute contre l'avis du réseau (E012)."""

import numpy as np
import pytest

from hybride_unifie import fusion
from hybride_unifie.calibration import seuil_ajout
from hybride_unifie.diffusion import ConfigDiffusion

N = 20


def test_seuil_entre_identite_et_spheres():
    assert seuil_ajout({"tau_merge": 0.6, "spheres_separees": {"sep_spheres": 1.8}}) == pytest.approx(1.2)
    # Sans marge mesurée, on revient à la fusion d'E004.
    assert seuil_ajout({"tau_merge": 0.6, "spheres_separees": {"sep_spheres": 0.5}}) == 0.0
    assert seuil_ajout({"tau_merge": 0.6, "spheres_separees": None}) == 0.0


@pytest.mark.parametrize("debut, d_brute, d_interieur, tau_ajout, k_attendu", [
    (10, 2.0, 1.0, 1.2, 1),  # intérieurs trop proches
    (10, 2.0, 1.5, 1.2, 2),
    (10, 2.0, 1.0, 0.0, 2),  # règle désactivée, comme E004
    (18, 1.5, 0.0, 1.2, 2),  # bande sans intérieur suffisant, jugée entière
    (18, 1.0, 0.0, 1.2, 1),
])
def test_ajout_confirme_sur_son_interieur(monkeypatch, debut, d_brute, d_interieur, tau_ajout, k_attendu):
    """L'intérieur décide quand il existe, sinon le groupe entier avec la même exigence."""
    surfels = np.arange(N * N).reshape(N, N)
    aretes = np.concatenate([np.stack([surfels[:, :-1].ravel(), surfels[:, 1:].ravel()], 1),
                             np.stack([surfels[:-1].ravel(), surfels[1:].ravel()], 1)])
    droite = np.tile(np.arange(N) >= debut, N)
    nul, nul3 = np.zeros((N * N, 8)), np.zeros((N * N, 3))
    tailles = []

    def distance(*args):
        tailles.append((args[12], args[13]))
        return (d_brute if args[12] + args[13] == N * N else d_interieur), 0.0, True

    monkeypatch.setattr(fusion, "extraire_stats_angulaires", lambda *a: {
        "s1": nul, "s2": nul, "cnt": nul, "cs1": nul3, "cs2": nul3, "ccnt": nul3[:, 0], "is_obs": np.ones(N * N, bool),
        "surf_comp": np.zeros(N * N, int), "rho_dir": None, "smooth_edges": aretes,
    })
    monkeypatch.setattr(fusion, "distance_regions_shift", distance)
    monkeypatch.setattr(fusion, "_distance_saut_frontiere", lambda *a: (0.0, False))
    monkeypatch.setattr(fusion, "_construire_laplacien_conductance", lambda *a: None)
    monkeypatch.setattr(fusion, "_diffuser_harmonique_dirichlet", lambda *a, **k: (droite.astype(int), None))
    cache = {"masque": np.ones((N, N), bool), "carte_surfels": surfels, "centres_3d": nul3, "aretes": aretes}
    res = {"k_pred": 2, "labels_surfels": droite.astype(int)}
    cfg = ConfigDiffusion(tau_merge=0.6, tau_ajout=tau_ajout, min_core_abs=30)
    carte, k, _ = fusion.fusionner_gnn_et_physique(np.zeros((N, N), int), 1, cache, res, cfg, np.ones(3))
    assert k == k_attendu == len(np.unique(carte))
    if tau_ajout and debut == 10:
        # Les deux colonnes de la frontière sont exclues de la preuve.
        assert tailles[1] == (9 * N, 9 * N)


def test_poses_imposees_incoherentes_refusees():
    from hybride_unifie.cache import extraire_cache_scene, racine_donnees

    try:
        present = (racine_donnees() / "synthetic-cluster" / "s01_sphere_coupee").is_dir()
    except RuntimeError:
        present = False
    if not present:
        pytest.skip("Banc de synthèse absent")
    with pytest.raises(ValueError, match="Poses imposées"):
        extraire_cache_scene("synthetic-cluster", "s01_sphere_coupee", n_vues=8, poses=[0, 1])

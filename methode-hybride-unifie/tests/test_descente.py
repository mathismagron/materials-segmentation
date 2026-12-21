"""Coupe vérifiée après RAG-1, sur un réseau factice où le score ne dépend que d'un matériau caché."""

from dataclasses import replace

import numpy as np
import pytest

from hybride_unifie.gnn import solveur
from hybride_unifie.gnn.types import ConfigSolveur, DonneesRegions

N = 20


def _donnees(materiau: np.ndarray, observe: np.ndarray) -> DonneesRegions:
    n = len(materiau)
    idm = np.arange(n).reshape(N, N)
    aretes = np.concatenate([
        np.stack([idm[:, :-1].ravel(), idm[:, 1:].ravel()], 1), np.stack([idm[:-1].ravel(), idm[1:].ravel()], 1),
    ]).astype(np.int32)
    poids = np.ones((n, 2, 7))
    poids[~observe, :, :4] = 0.0
    zeros = np.zeros((n, 2, 7))
    return DonneesRegions(
        n_regions=n, n_tranches=7, tranches_centres_deg=np.array([1.75, 5.25, 9.5, 15.5, 24, 36.5, 54.5]),
        tranches_bornes_deg=np.zeros((7, 2)), poids_px=np.full(n, 5.0), centres_3d=np.zeros((n, 3)),
        normales_moy=np.tile([0.0, 0, 1], (n, 1)), courbure_locale=np.zeros(n), aretes=aretes,
        longueurs_aretes=np.ones(len(aretes)), exces_rvb=np.zeros((n, 2, 7, 3)), exces_brut_rvb=np.zeros((n, 2, 7, 3)),
        poids_ang=poids, compte_ang=poids.astype(int), compte_sature=zeros.astype(int), taux_sature=zeros,
        chi_spec=np.zeros((n, 2, 2)), poids_chi=np.zeros((n, 2)), albedo_rvb=np.zeros((n, 3)),
        albedo_lab=np.zeros((n, 3)), gains_led=np.ones(3), sigma_diffus=0.01, meta={"materiau": materiau},
    )


@pytest.fixture
def scene(monkeypatch):
    """Deux moitiés de matériaux différents séparées par trois colonnes jamais vues près du reflet."""
    colonne = np.tile(np.arange(N), N)
    materiau = (colonne >= 10).astype(int)
    observe = (colonne < 9) | (colonne > 11)
    d = _donnees(materiau, observe)
    # La frontière aveugle ressemble à un intérieur, à peine moins sûr.
    ca, cb = colonne[d.aretes[:, 0]], colonne[d.aretes[:, 1]]
    p = np.where((np.minimum(ca, cb) >= 8) & (np.maximum(ca, cb) <= 12), 0.03, 0.005)
    preds = {"p_diff": p, "p_drift": np.zeros(len(p)), "p_blind": np.zeros(len(p)), "z": np.ones((N * N, 2))}

    def moyenne(idx, groupes, k):
        return np.array([materiau[idx][groupes == g].mean() for g in range(k)])

    def scores(modele, donnees, idx, groupes, z, cfg, device):
        m = moyenne(idx, groupes, groupes.max() + 1)
        return np.abs(m[:, None] - m[None])

    def ecart(modele, donnees, idx, cotes, libres, z, cfg, device):
        m = moyenne(idx, cotes, 2)
        return np.abs(materiau[idx[libres]] - m[0]) - np.abs(materiau[idx[libres]] - m[1])

    monkeypatch.setattr(solveur, "_scores_entre_groupes", scores)
    monkeypatch.setattr(solveur, "_ecart_aux_cotes", ecart)
    return d, preds, materiau, observe


CFG = ConfigSolveur(tau_loc=0.25, tau_glob=0.25, seuil_descente=0.8)


def _descendre(d, preds, cfg=CFG, confirmer=None):
    return solveur._descente_verifiee(None, d, np.zeros(d.n_regions, int), preds, cfg, "cpu", confirmer)


def test_rag1_fuit_et_la_descente_retrouve_les_deux_materiaux(scene):
    d, preds, materiau, observe = scene
    rag1, _ = solveur._rag1_agglomeration(
        d.n_regions, d.aretes, d.longueurs_aretes, preds["p_diff"], preds["p_drift"], preds["p_blind"], preds["z"],
        d.poids_px, None, CFG,
    )
    assert rag1.max() == 0
    lab, pire, coupes = _descendre(d, preds)
    assert coupes == 1 and pire == 1.0 and len(np.unique(lab)) == 2
    # Toutes les régions observées sont bien classées, et aucune région n'est perdue.
    assert len(set(lab[observe & (materiau == 0)])) == len(set(lab[observe & (materiau == 1)])) == 1
    assert (lab >= 0).all()


def test_un_materiau_unique_reste_entier(scene):
    d, preds, materiau, _ = scene
    materiau[:] = 0
    lab, pire, coupes = _descendre(d, preds)
    assert lab.max() == 0 and pire == 0.0 and coupes == 0


def test_le_second_temoin_peut_refuser(scene):
    d, preds, *_ = scene
    vus = []
    lab, _, coupes = _descendre(d, preds, confirmer=lambda a, b: vus.append((a, b)) or False)
    assert coupes == 0 and lab.max() == 0 and vus
    assert not set(vus[0][0]) & set(vus[0][1])


def test_noyaux_trop_peu_observes_sans_coupe(scene):
    d, preds, *_ = scene
    assert _descendre(d, preds, replace(CFG, min_obs_noyau=250))[2] == 0


@pytest.mark.parametrize("norme, k_attendu", [(0.0, 1), (1.2, 2)])
def test_petit_groupe_garde_seulement_avec_signature_metallique(monkeypatch, norme, k_attendu):
    from hybride_unifie import fusion
    from hybride_unifie.diffusion import ConfigDiffusion

    surfels = np.arange(400).reshape(20, 20)
    carte = np.zeros((20, 20), np.int32)
    carte[5:7, 5:9] = 1  # 8 surfels, sous le noyau minimal
    petit = (carte == 1).ravel()
    ccnt = np.where(petit, 2.0, 0.0)
    cs1 = np.zeros((400, 3))
    cs1[petit, 0] = norme * 2.0
    monkeypatch.setattr(fusion, "extraire_stats_angulaires",
                        lambda *a: {"is_obs": np.ones(400, bool), "ccnt": ccnt, "cs1": cs1})
    cache = {"masque": np.ones((20, 20), bool), "carte_surfels": surfels}
    sortie, n = fusion.absorber_groupes_inverifiables(carte, cache, ConfigDiffusion(), np.ones(3))
    assert len(np.unique(sortie)) == k_attendu and n == 2 - k_attendu and (sortie >= 0).all()
    # Le grand groupe et le fond restent en place, l'entrée n'est pas modifiée.
    assert (sortie[carte == 0] == 0).all() and carte.max() == 1


def test_seuil_ajout_entre_identite_et_spheres():
    from hybride_unifie.calibration import seuil_ajout

    assert seuil_ajout({"tau_merge": 0.6, "spheres_separees": {"sep_spheres": 1.8}}) == pytest.approx(1.2)
    # Sans marge mesurée, on revient à la fusion d'E004.
    assert seuil_ajout({"tau_merge": 0.6, "spheres_separees": {"sep_spheres": 0.5}}) == 0.0
    assert seuil_ajout({"tau_merge": 0.6, "spheres_separees": None}) == 0.0


@pytest.mark.parametrize("d_interieur, k_attendu", [(1.0, 1), (1.5, 2)])
def test_ajout_physique_confirme_sur_son_interieur(monkeypatch, d_interieur, k_attendu):
    """La distance brute passe toujours, seule celle de l'intérieur décide."""
    from hybride_unifie import fusion
    from hybride_unifie.diffusion import ConfigDiffusion

    n = 20
    surfels = np.arange(n * n).reshape(n, n)
    aretes = np.concatenate([np.stack([surfels[:, :-1].ravel(), surfels[:, 1:].ravel()], 1),
                             np.stack([surfels[:-1].ravel(), surfels[1:].ravel()], 1)])
    droite = np.tile(np.arange(n) >= 10, n)
    nul = np.zeros((n * n, 8))
    stm = {"s1": nul, "s2": nul, "cnt": nul, "cs1": np.zeros((n * n, 3)), "cs2": np.zeros((n * n, 3)),
           "ccnt": np.zeros(n * n), "is_obs": np.ones(n * n, bool), "surf_comp": np.zeros(n * n, int),
           "rho_dir": None, "smooth_edges": aretes}
    vus = []

    def distance(ia, ib):
        vus.append((ia, ib))
        plein = len(ia) + len(ib) == n * n
        return 2.0 if plein else d_interieur

    monkeypatch.setattr(fusion, "extraire_stats_angulaires", lambda *a: stm)
    monkeypatch.setattr(fusion, "_distance_physique", lambda *a: (np.arange(8), np.ones(8), 8, 20, distance))
    monkeypatch.setattr(fusion, "_construire_laplacien_conductance", lambda *a: None)
    monkeypatch.setattr(fusion, "_diffuser_harmonique_dirichlet", lambda *a, **k: (droite.astype(int), None))
    cache = {"masque": np.ones((n, n), bool), "carte_surfels": surfels, "centres_3d": np.zeros((n * n, 3)), "aretes": aretes}
    res = {"k_pred": 2, "labels_surfels": droite.astype(int)}
    _, k, _ = fusion.fusionner_gnn_et_physique(
        np.zeros((n, n), int), 1, cache, res, ConfigDiffusion(tau_merge=0.6, tau_ajout=1.2), np.ones(3))
    assert k == k_attendu
    # Les surfels de la frontière sont exclus de la preuve.
    assert not {9, 10} & (set(vus[1][0] % n) | set(vus[1][1] % n))

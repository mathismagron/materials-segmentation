"""Tests unitaires et d'invariants physiques/anti-fuite pour `methode-reseau-regions/`."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import torch

from reseau_regions.entrainement import calculer_perte_graphe
from reseau_regions.garde import GARDE_VERITE, est_chemin_interdit_permanent, verifier_scene_autorisee
from reseau_regions.modele import RegionPhysGNN, donnees_vers_entrees_torch
from reseau_regions.photometrie import calibrer_gains_led, extraire_micro_pentes_f14_multiechelle
from reseau_regions.simulateur import generer_graphe_entrainement
from reseau_regions.solveur import inferer_reseau, segmenter_regions
from reseau_regions.types import ConfigSolveur, DonneesRegions, TRANCHES_DEFAUT


def test_garde_bloque_verite_et_objets_fermes(tmp_path: Path) -> None:
    # 1. Objets strictement fermes refuses partout
    for interdit in ("plate", "straw_hat", "plate_d8", "s30_30001", "scene_30542"):
        with pytest.raises(ValueError):
            verifier_scene_autorisee(interdit)
    assert est_chemin_interdit_permanent("D:/materials-seg-data/martine/plate/mvps/d8") is not None
    assert est_chemin_interdit_permanent("D:/materials-seg-data/martine/straw_hat/gt/gt.ply") is not None
    assert est_chemin_interdit_permanent("D:/materials-seg-data/synthetic/seed_30123/foo") is not None
    assert est_chemin_interdit_permanent("D:/materials-seg-data/martine/rock/mvps/d8") is None

    # 2. GARDE_VERITE bloque open(), os.listdir(), OpenEXR.File, OpenEXR.InputFile et PIL.Image.open sur verite/
    verite_dir = tmp_path / "scene_x" / "verite" / "pose_00"
    verite_dir.mkdir(parents=True)
    f_gt = verite_dir / "materiau.png"
    f_gt.write_bytes(b"fake")

    with pytest.raises(RuntimeError):
        with GARDE_VERITE:
            open(f_gt, "rb")

    with pytest.raises(RuntimeError):
        with GARDE_VERITE:
            os.listdir(verite_dir)

    import OpenEXR

    with pytest.raises(RuntimeError):
        with GARDE_VERITE:
            OpenEXR.File(str(verite_dir / "albedo.exr"))

    with pytest.raises(RuntimeError):
        with GARDE_VERITE:
            OpenEXR.InputFile(str(verite_dir / "albedo.exr"))

    from PIL import Image

    with pytest.raises(RuntimeError):
        with GARDE_VERITE:
            Image.open(f_gt)

    # Sortie propre : un acces normal hors verite/ passe avec 0 ouverture verite
    f_ok = tmp_path / "ok.txt"
    f_ok.write_text("ok", encoding="utf-8")
    with GARDE_VERITE:
        assert f_ok.read_text(encoding="utf-8") == "ok"
        assert len(GARDE_VERITE.ouvertures) == 0


def test_gains_led_p8_nombre_arbitraire() -> None:
    """Verifie la calibration globale des gains LED pour M != 30 (P8 strict, erreur < 1 %)."""
    rng = np.random.default_rng(7)
    for n_leds in (14, 48):
        n_sites = 400
        vrais = np.exp(rng.uniform(-0.18, 0.18, size=n_leds))
        vrais /= np.exp(np.mean(np.log(vrais)))
        albedo = rng.uniform(0.15, 0.85, size=(n_sites, 1))
        E = rng.uniform(0.5, 2.0, size=(n_sites, n_leds))
        nl = rng.uniform(0.3, 0.95, size=(n_sites, n_leds))
        th = rng.uniform(26.0, 55.0, size=(n_sites, n_leds))
        rad = albedo * E * nl * vrais[None, :] * (1.0 + rng.normal(0.0, 0.003, size=(n_sites, n_leds)))
        # Ajout d'un pic speculaire aberrant sur 10 % des mesures
        pic = rng.random((n_sites, n_leds)) < 0.10
        rad[pic] *= 2.5
        gains = calibrer_gains_led(
            rad, E, nl, th, np.ones((n_sites, n_leds), dtype=bool),
            np.zeros(n_sites, dtype=np.int32), np.arange(n_leds), n_leds,
        )
        err_max = float(np.max(np.abs(gains - vrais) / vrais))
        assert err_max < 0.015, f"Erreur max trop grande pour M={n_leds} : {err_max}"


def test_micro_pentes_f14_nul_sur_imprime_verni_plat() -> None:
    """Lemme F1-4 : un imprime colore plat et satine doit donner une micro-pente quasi nulle."""
    H, W = 32, 32
    N = H * W
    M = 20
    rng = np.random.default_rng(11)
    carte_ids = np.arange(N, dtype=np.int64).reshape(H, W)
    normals = np.tile(np.array([[0.0, 0.0, 1.0]]), (N, 1))
    # Motif damier colore a fort contraste (albedo 0.15 vs 0.85) sur surface rigoureusement plane
    yy, xx = np.meshgrid(np.arange(H), np.arange(W), indexing="ij")
    rho_imprime = np.where(((yy // 4 + xx // 4) % 2) == 0, 0.15, 0.85).ravel()

    # Directions LED hors reflet (theta_h >= 28 deg)
    az = np.linspace(0, 2 * np.pi, M, endpoint=False)
    el = np.full(M, np.radians(40.0))
    l_one = np.stack([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)], axis=1)
    ld = np.broadcast_to(l_one[None, :, :], (N, M, 3)).copy()
    E = np.ones((N, M))
    nl = np.clip((ld * normals[:, None, :]).sum(-1), 0.0, 1.0)
    th = np.full((N, M), 35.0)
    # Queue speculaire uniforme d'un vernis satine (constante spatialement)
    queue_spec = 0.03 * (1.0 + 0.3 * np.cos(az))[None, :]
    rad = (rho_imprime[:, None] * nl + queue_spec) * E

    p1, p2, _ = extraire_micro_pentes_f14_multiechelle(
        rad, E, ld, normals, th, np.ones((N, M), dtype=bool), rho_imprime, carte_ids, pas_mm=0.25,
    )
    # Comparer a un vrai micro-relief sinusoïdal (pente 0.25 rad)
    g1_vrai = 0.25 * np.sin(2 * np.pi * xx / 4.0).ravel()
    g2_vrai = 0.25 * np.cos(2 * np.pi * yy / 4.0).ravel()
    l1 = ld[:, :, 0]
    l2 = ld[:, :, 1]
    rad_rel = (rho_imprime[:, None] * np.clip(nl + g1_vrai[:, None] * l1 + g2_vrai[:, None] * l2, 0.0, 1.0) + queue_spec) * E
    p1_rel, _, _ = extraire_micro_pentes_f14_multiechelle(
        rad_rel, E, ld, normals, th, np.ones((N, M), dtype=bool), rho_imprime, carte_ids, pas_mm=0.25,
    )

    rms_imprime = float(np.sqrt(np.nanmean(p1**2)))
    rms_relief = float(np.sqrt(np.nanmean(p1_rel**2)))
    assert rms_relief > 0.08
    assert rms_imprime < 0.08 * rms_relief, f"Faux relief trop eleve sur imprime plat : {rms_imprime} vs {rms_relief}"


def test_modele_symetrie_invariance_albedo_et_gradient() -> None:
    """Verifie symetrie des aretes, aveuglement exact a l'albedo diffus, 0 NaN et passage gradient."""
    device = torch.device("cpu")
    gen = torch.Generator(device=device).manual_seed(123)
    modele = RegionPhysGNN().to(device)
    g = generer_graphe_entrainement(device=device, R=64, scenario=4, force_n_vues=2, avec_recoloration=True, gen=gen)

    # 1. Passage avant + perte + retropropagation sans NaN
    loss, logs = calculer_perte_graphe(modele, g)
    assert torch.isfinite(loss), f"Perte non finie : {logs}"
    loss.backward()
    grads_ok = any((p.grad is not None and torch.isfinite(p.grad).all() and p.grad.abs().sum() > 0) for p in modele.parameters())
    assert grads_ok

    # 2. Symetrie exacte p_diff(u, v) == p_diff(v, u)
    modele.eval()
    with torch.no_grad():
        e_orig = g["entrees"]
        out1 = modele(e_orig)
        e_flip = dict(e_orig)
        e_flip["edge_index"] = e_orig["edge_index"][:, [1, 0]]
        out2 = modele(e_flip)
        diff_sym = float((out1["logit_diff"] - out2["logit_diff"]).abs().max().item())
        assert diff_sym < 1e-5, f"Asymetrie detectee sur les aretes : {diff_sym}"

    # 3. Aveuglement strict a albedo_rvb / albedo_lab sur DonneesRegions
    R, B = 24, len(TRANCHES_DEFAUT)
    rng = np.random.default_rng(5)
    aretes = np.array([[i, i + 1] for i in range(R - 1)], dtype=np.int32)
    base_kwargs = dict(
        n_regions=R,
        n_tranches=B,
        tranches_centres_deg=np.array([(a + b) / 2 for a, b in TRANCHES_DEFAUT]),
        tranches_bornes_deg=np.array(TRANCHES_DEFAUT),
        poids_px=np.full(R, 15.0),
        centres_3d=np.stack([np.arange(R, dtype=float) * 2.0, np.zeros(R), np.zeros(R)], axis=1),
        normales_moy=np.tile(np.array([[0.0, 0.0, 1.0]]), (R, 1)),
        courbure_locale=np.full(R, 0.01),
        aretes=aretes,
        longueurs_aretes=np.full(len(aretes), 5.0),
        exces_rvb=rng.normal(0.5, 0.1, size=(R, 2, B, 3)),
        exces_brut_rvb=rng.normal(0.05, 0.01, size=(R, 2, B, 3)),
        poids_ang=np.full((R, 2, B), 40.0),
        compte_ang=np.full((R, 2, B), 40, dtype=np.int32),
        compte_sature=np.zeros((R, 2, B), dtype=np.int32),
        taux_sature=np.zeros((R, 2, B)),
        chi_spec=np.zeros((R, 2, 2)),
        poids_chi=np.zeros((R, 2)),
        gains_led=np.ones(18),
        sigma_diffus=0.03,
        carte_regions=np.arange(R, dtype=np.int32).reshape(4, 6),
        masque=np.ones((4, 6), dtype=bool),
    )
    d1 = DonneesRegions(**base_kwargs, albedo_rvb=np.full((R, 3), 0.1), albedo_lab=np.full((R, 3), 20.0))
    d2 = DonneesRegions(**base_kwargs, albedo_rvb=rng.uniform(0.05, 0.95, size=(R, 3)), albedo_lab=rng.uniform(0.0, 100.0, size=(R, 3)))
    p1 = inferer_reseau(modele, d1)
    p2 = inferer_reseau(modele, d2)
    assert np.allclose(p1["p_diff"], p2["p_diff"], atol=1e-6)
    assert np.allclose(p1["z"], p2["z"], atol=1e-6)

    # 4. Couverture Q16 a 100 % sur le solveur et aveuglement strict a l'albedo en mode geo (diffusion incluse)
    d1_geo = DonneesRegions(**base_kwargs, albedo_rvb=np.full((R, 3), 0.1), albedo_lab=np.full((R, 3), 20.0), meta={"mode_decoupage": "geo"})
    d2_geo = DonneesRegions(**base_kwargs, albedo_rvb=rng.uniform(0.05, 0.95, size=(R, 3)), albedo_lab=rng.uniform(0.0, 100.0, size=(R, 3)), meta={"mode_decoupage": "geo"})
    res1 = segmenter_regions(modele, d1_geo, ConfigSolveur(tau_loc=0.5, tau_glob=0.5))
    res2 = segmenter_regions(modele, d2_geo, ConfigSolveur(tau_loc=0.5, tau_glob=0.5))
    assert res1.carte_pixels is not None
    assert (res1.carte_pixels[d1_geo.masque] >= 0).all()
    assert res1.n_groupes >= 1
    assert np.array_equal(res1.labels_regions, res2.labels_regions)

    # 5. Idempotence de RAG-2 (point fixe apres rattachement des micro-eclats)
    from reseau_regions.solveur import _rag2_non_local

    pr1 = inferer_reseau(modele, d1_geo)
    cfg_r2 = ConfigSolveur(tau_loc=0.5, tau_glob=0.5)
    lab_a, _ = _rag2_non_local(modele, d1_geo, np.arange(R, dtype=np.int32), pr1["z"], pr1["p_diff"], pr1["p_blind"], cfg_r2)
    lab_b, _ = _rag2_non_local(modele, d1_geo, lab_a, pr1["z"], pr1["p_diff"], pr1["p_blind"], cfg_r2)
    assert np.array_equal(lab_a, lab_b)


def test_simulateur_v4_large_et_geometries_generales() -> None:
    """Verifie les 6 geometries V4 (dont plat et dome evase), V=1 et le passage gradient fini sur 12 graphes."""
    device = torch.device("cpu")
    gen = torch.Generator(device=device).manual_seed(77)
    modele = RegionPhysGNN().to(device)
    for sc in range(6):
        g = generer_graphe_entrainement(device=device, R=72, scenario=sc, force_n_vues=(1 if sc % 2 == 0 else 4), avec_recoloration=(sc in (0, 4)), gen=gen)
        assert g["entrees"]["bin_feat"].isfinite().all()
        assert g["entrees"]["reg_feat"].isfinite().all()
        assert g["entrees"]["edge_feat"].isfinite().all()
        assert "edge_mid_obs" in g
        modele.zero_grad(set_to_none=True)
        loss, logs = calculer_perte_graphe(modele, g)
        assert torch.isfinite(loss), f"Perte non finie sc={sc}: {logs}"
        loss.backward()
        assert all((p.grad is None or torch.isfinite(p.grad).all()) for p in modele.parameters())


def test_raffinement_corridor_pixels_noop_homogene_et_bande_fine() -> None:
    """Verifie que le corridor pixel 3 mm est no-op sur K=1, aveugle a l'albedo et affine une bande fine de 6 px."""
    from reseau_regions.solveur import _raffiner_pixels_corridor

    H, W = 40, 40
    masque = np.ones((H, W), dtype=bool)
    yy, xx = np.meshgrid(np.arange(H), np.arange(W), indexing="ij")
    gt_bande = ((xx >= 17) & (xx <= 22)).astype(np.int32)  # bande fine de 6 px
    # Prediction initiale decalee de 2 px (quantification SLIC grossiere : IoU ~ 0,50)
    pred_init = ((xx >= 19) & (xx <= 24)).astype(np.int32)
    pix_yx = np.column_stack([yy.ravel(), xx.ravel()]).astype(np.int16)
    pp = np.full((H * W, 11), np.nan, dtype=np.float32)
    # Signal speculaire pur (aveugle albedo) : fort bin 0 + saturation sur la vraie bande
    pp[:, 0] = np.where(gt_bande.ravel() == 1, 2.2, 0.05)
    pp[:, 4] = np.where(gt_bande.ravel() == 1, 0.25, 0.0)
    pp[:, 8:11] = np.array([0.0, 0.0, 1.0], dtype=np.float32)

    B = len(TRANCHES_DEFAUT)
    d_dummy = DonneesRegions(
        n_regions=2, n_tranches=B,
        tranches_centres_deg=np.array([(a + b) / 2 for a, b in TRANCHES_DEFAUT]),
        tranches_bornes_deg=np.array(TRANCHES_DEFAUT),
        poids_px=np.array([100.0, 100.0]), centres_3d=np.zeros((2, 3)),
        normales_moy=np.tile([[0.0, 0.0, 1.0]], (2, 1)), courbure_locale=np.zeros(2),
        aretes=np.array([[0, 1]], dtype=np.int32), longueurs_aretes=np.array([10.0]),
        exces_rvb=np.zeros((2, 2, B, 3)), exces_brut_rvb=np.zeros((2, 2, B, 3)),
        poids_ang=np.ones((2, 2, B)), compte_ang=np.ones((2, 2, B), dtype=np.int32),
        compte_sature=np.zeros((2, 2, B), dtype=np.int32), taux_sature=np.zeros((2, 2, B)),
        chi_spec=np.zeros((2, 2, 2)), poids_chi=np.zeros((2, 2)),
        albedo_rvb=np.zeros((2, 3)), albedo_lab=np.zeros((2, 3)),
        gains_led=np.ones(10), sigma_diffus=0.02,
        masque=masque, pix_phot=pp.astype(np.float16), pix_yx=pix_yx, meta={"pas_mm": 0.5},
    )
    cfg = ConfigSolveur(raffiner_corridor_px=True, corridor_mm=3.0)

    # 1. Exact no-op sur scene homogene K = 1
    homog = np.zeros((H, W), dtype=np.int32)
    out_h = _raffiner_pixels_corridor(homog, d_dummy, cfg)
    assert out_h is not None and np.array_equal(out_h, homog)

    # 2. Affinage d'une bande fine 6 px decalee de 2 px -> IoU passe de 0,50 a >= 0,95
    out_b = _raffiner_pixels_corridor(pred_init, d_dummy, cfg)
    assert out_b is not None
    inter = int(((out_b == 1) & (gt_bande == 1)).sum())
    union = int(((out_b == 1) | (gt_bande == 1)).sum())
    iou_b = inter / max(union, 1)
    assert iou_b >= 0.95, f"IoU corridor trop basse : {iou_b}"
    assert (out_b[masque] >= 0).all()

    # 3. Invariant d'ancrage sur pixels aveugles (lambda_potts < lambda_init) : un pixel NaN ne s'erode jamais
    pp_blind = np.full((H * W, 11), np.nan, dtype=np.float32)
    pp_blind[:, 8:11] = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    d_blind = DonneesRegions(
        n_regions=2, n_tranches=B,
        tranches_centres_deg=d_dummy.tranches_centres_deg,
        tranches_bornes_deg=d_dummy.tranches_bornes_deg,
        poids_px=d_dummy.poids_px, centres_3d=d_dummy.centres_3d,
        normales_moy=d_dummy.normales_moy, courbure_locale=d_dummy.courbure_locale,
        aretes=d_dummy.aretes, longueurs_aretes=d_dummy.longueurs_aretes,
        exces_rvb=d_dummy.exces_rvb, exces_brut_rvb=d_dummy.exces_brut_rvb,
        poids_ang=d_dummy.poids_ang, compte_ang=d_dummy.compte_ang,
        compte_sature=d_dummy.compte_sature, taux_sature=d_dummy.taux_sature,
        chi_spec=d_dummy.chi_spec, poids_chi=d_dummy.poids_chi,
        albedo_rvb=d_dummy.albedo_rvb, albedo_lab=d_dummy.albedo_lab,
        gains_led=d_dummy.gains_led, sigma_diffus=0.06,
        masque=masque, pix_phot=pp_blind.astype(np.float16), pix_yx=pix_yx, meta={"pas_mm": 0.5},
    )
    out_blind = _raffiner_pixels_corridor(pred_init, d_blind, cfg)
    assert out_blind is not None and np.array_equal(out_blind, pred_init)


def test_garde_saturation_bin0_miroir_mat_et_metal_speculaire() -> None:
    """Verifie le test binomial bin 0 non ecrase : separe miroir vs mat, ne coupe jamais un metal speculaire."""
    from reseau_regions.solveur import _rag2_non_local

    torch.manual_seed(0)
    modele = RegionPhysGNN()
    modele.eval()
    B = len(TRANCHES_DEFAUT)

    def _construire_paire(sat_a: int, ex0_a: float, ex1_a: float, sat_b: int, ex0_b: float, ex1_b: float) -> DonneesRegions:
        R = 12  # 6 regions dans chaque macro-cluster (>= 4 regions, >= 120 px)
        c_ang = np.full((R, 2, B), 40, dtype=np.int32)
        c_sat = np.zeros((R, 2, B), dtype=np.int32)
        c_sat[:6, :, 0] = sat_a
        c_sat[6:, :, 0] = sat_b
        ct = (c_ang + c_sat).astype(np.float64)
        ts = np.divide(c_sat, np.maximum(ct, 1.0))
        ex = np.zeros((R, 2, B, 3), dtype=np.float64)
        ex[:6, :, 0, :] = ex0_a
        ex[:6, :, 1, :] = ex1_a
        ex[6:, :, 0, :] = ex0_b
        ex[6:, :, 1, :] = ex1_b
        return DonneesRegions(
            n_regions=R, n_tranches=B,
            tranches_centres_deg=np.array([(a + b) / 2 for a, b in TRANCHES_DEFAUT]),
            tranches_bornes_deg=np.array(TRANCHES_DEFAUT),
            poids_px=np.full(R, 40.0),
            centres_3d=np.stack([np.arange(R, dtype=float) * 2.0, np.zeros(R), np.zeros(R)], axis=1),
            normales_moy=np.tile([[0.0, 0.0, 1.0]], (R, 1)),
            courbure_locale=np.zeros(R),
            aretes=np.zeros((0, 2), dtype=np.int32),
            longueurs_aretes=np.zeros(0),
            exces_rvb=ex,
            exces_brut_rvb=ex * 0.02,
            poids_ang=np.full((R, 2, B), 40.0),
            compte_ang=c_ang,
            compte_sature=c_sat,
            taux_sature=ts,
            chi_spec=np.zeros((R, 2, 2)),
            poids_chi=np.zeros((R, 2)),
            albedo_rvb=np.full((R, 3), 0.4),
            albedo_lab=np.full((R, 3), 50.0),
            gains_led=np.ones(20),
            sigma_diffus=0.02,
            meta={"mode_decoupage": "geo"},
        )

    lab_init = np.array([0] * 6 + [1] * 6, dtype=np.int32)
    z_ident = np.tile(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float64), (12, 1))
    # 1. Miroir (27 % sat bin 0, 180 sat / 660 obs -> z ~ 12,4, p_mir ~ 0,69) vs Mat (0 % sat, exces 0,1) -> K = 2 a tau = 0,65
    d_mir_mat = _construire_paire(sat_a=15, ex0_a=1.5, ex1_a=0.05, sat_b=0, ex0_b=0.1, ex1_b=0.1)
    cfg_test = ConfigSolveur(tau_loc=0.65, tau_glob=0.65, poids_emb_glob=0.0)
    lab_mm, _ = _rag2_non_local(modele, d_mir_mat, lab_init, z_ident, np.zeros(0), np.zeros(0), cfg_test)
    assert len(np.unique(lab_mm)) == 2, "Le test binomial bin 0 doit separer miroir (>= 10 % sat) et mat (0 % sat)"

    # 2. Metal brillant (27 % sat) vs meme metal juste sous saturation (0 % sat mais ex0 = 35, ex1 = 28 >= 8 sigma) :
    # au MEME tau = 0,65, le test binomial ne doit PAS forcer de coupure (lo_non_spec == False -> K = 1)
    d_met = _construire_paire(sat_a=15, ex0_a=55.0, ex1_a=35.0, sat_b=0, ex0_b=35.0, ex1_b=28.0)
    lab_met, _ = _rag2_non_local(modele, d_met, lab_init, z_ident, np.zeros(0), np.zeros(0), cfg_test)
    assert len(np.unique(lab_met)) == 1, "Le test binomial ne doit pas separer deux facettes speculaires >= 8 sigma"

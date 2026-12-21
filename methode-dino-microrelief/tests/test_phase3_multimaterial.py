"""Tests unitaires Phase 3 : RAG-1 bande frontiere (`s06b` -> K=1), Q14 or/acier, recoloration `s03` et micro-relief."""

from __future__ import annotations

import numpy as np

from dino_relief.clustering import l2_normalize_rows
from dino_relief.photometry import PhotometricRegions, THETA_H_BINS
from dino_relief.rag_multimaterial import (
    MultiMaterialCalibConfig,
    calibrate_multimaterial_from_nulls,
    segment_multimaterial_rag,
)


def _make_grid_photometric_regions(
    name: str,
    h: int,
    w: int,
    spec_curve_per_cell: np.ndarray,      # [H*W, B]
    *,
    sat_rate_per_cell: np.ndarray | None = None,
    chi_per_cell: np.ndarray | None = None,
    chi_w_per_cell: np.ndarray | None = None,
    micro_per_cell: np.ndarray | None = None,
    noise_std: float = 0.004,
    seed: int = 0,
) -> PhotometricRegions:
    rng = np.random.default_rng(seed)
    n = h * w
    b = len(THETA_H_BINS)
    bin_centers = np.array([0.5 * (lo + hi) for lo, hi in THETA_H_BINS], dtype=np.float64)
    ids = np.arange(n, dtype=np.int32).reshape(h, w)
    eh = np.column_stack((ids[:, :-1].ravel(), ids[:, 1:].ravel()))
    ev = np.column_stack((ids[:-1, :].ravel(), ids[1:, :].ravel()))
    edges = np.vstack((eh, ev)).astype(np.int32)
    elen = np.ones(len(edges), dtype=np.float64)

    # 2 plis independants avec bruit realiste
    spec_mean = np.zeros((n, 2, b, 3), dtype=np.float64)
    for f in (0, 1):
        noisy = spec_curve_per_cell + rng.normal(0.0, noise_std, size=(n, b))
        spec_mean[:, f, :, :] = noisy[..., None]
    spec_var = np.full((n, 2, b), noise_std * noise_std * 4.0, dtype=np.float64)
    spec_cnt = np.full((n, 2, b), 40, dtype=np.int32)

    if sat_rate_per_cell is None:
        sat_r = np.zeros((n, 2, b), dtype=np.float64)
    else:
        sat_r = np.clip(sat_rate_per_cell[:, None, :] + rng.normal(0.0, 0.01, size=(n, 2, b)), 0.0, 1.0)
    tot_cnt = np.full((n, 2, b), 40, dtype=np.int32)
    sat_cnt = np.rint(sat_r * tot_cnt).astype(np.int32)

    if chi_per_cell is None or chi_w_per_cell is None:
        chi_spec = np.full((n, 2, 2), np.nan, dtype=np.float64)
        chi_w = np.zeros((n, 2), dtype=np.float64)
    else:
        chi_spec = chi_per_cell[:, None, :] + rng.normal(0.0, 0.015, size=(n, 2, 2))
        chi_w = np.repeat(chi_w_per_cell[:, None], 2, axis=1).astype(np.float64)

    yy, xx = np.mgrid[0:h, 0:w]
    centers_3d = np.stack([xx.ravel() * 2.0, yy.ravel() * 2.0, np.zeros(n)], axis=1).astype(np.float64)
    normals = np.tile(np.array([0.0, 0.0, 1.0]), (n, 1))
    mask = np.ones((h, w), dtype=bool)
    return PhotometricRegions(
        name=name,
        n_regions=n,
        n_bins=b,
        bin_centers_deg=bin_centers,
        areas=np.full(n, 25.0, dtype=np.float64),
        centers_3d=centers_3d,
        normals_reg=normals,
        edges=edges,
        edge_lengths=elen,
        spec_mean=spec_mean,
        spec_var=spec_var,
        spec_cnt=spec_cnt,
        sat_cnt=sat_cnt,
        tot_cnt=tot_cnt,
        sat_rate=sat_r,
        chi_spec=chi_spec,
        chi_w=chi_w,
        rho_rgb=np.full((n, 3), 0.5, dtype=np.float64),
        rho_lab=np.full((n, 3), 50.0, dtype=np.float64),
        sigma_scene=noise_std,
        sigma_diff_rel=0.02,
        gains_led=np.ones(24, dtype=np.float64),
        region_map=ids,
        mask_crop=mask,
        mask_full=mask,
        bbox=(0, h, 0, w),
        shape_full=(h, w),
        micro_feat=l2_normalize_rows(micro_per_cell).astype(np.float32) if micro_per_cell is not None else None,
    )


def test_continuous_roughness_gradient_collapses_to_k1() -> None:
    """Un gradient continu de rugosite (type `s06b_rugosite_variable`) doit fusionner en K = 1 via RAG-1 frontiere."""
    h, w = 12, 24
    b = len(THETA_H_BINS)
    th = np.array([0.5 * (lo + hi) for lo, hi in THETA_H_BINS])

    # Temoin nul mat et temoin nul brillant pour calibration stricte
    null_matte = _make_grid_photometric_regions("sphere_lambertian", h, h, np.zeros((h * h, b)), seed=1)
    gloss_curve = 0.65 * np.exp(-((th / 9.0) ** 2))
    null_gloss = _make_grid_photometric_regions("sphere_specular", h, h, np.tile(gloss_curve, (h * h, 1)), seed=2)
    cfg, rep = calibrate_multimaterial_from_nulls([null_matte, null_gloss], safety_factor=1.35)
    assert rep["sphere_lambertian_vs_specular"]["unified_ratio"] > 2.0

    # Gradient continu de rugosite de gauche a droite (amplitude 0.02 -> 0.45 sans aucun saut!)
    xx = np.tile(np.linspace(0.0, 1.0, w), h)
    amp = 0.02 + 0.40 * xx
    ramp_curves = amp[:, None] * np.exp(-((th[None, :] / 12.0) ** 2))
    reg_ramp = _make_grid_photometric_regions("s06b_synth", h, w, ramp_curves, seed=3)

    lab, diag = segment_multimaterial_rag(reg_ramp, cfg, use_micro=False)
    assert diag["k_pred"] == 1
    assert len(np.unique(lab)) == 1


def test_q14_chromaticity_separates_gold_and_steel() -> None:
    """Deux metaux de meme profil angulaire speculaire mais de chromaticite Q14 distincte doivent donner K = 2."""
    h, w = 10, 16
    b = len(THETA_H_BINS)
    th = np.array([0.5 * (lo + hi) for lo, hi in THETA_H_BINS])
    metal_curve = 0.55 * np.exp(-((th / 10.0) ** 2))

    # Calibration stricte sur temoin brillant achromatique (chi ~ 0, 0)
    null_gloss = _make_grid_photometric_regions(
        "sphere_specular",
        h,
        h,
        np.tile(metal_curve, (h * h, 1)),
        chi_per_cell=np.zeros((h * h, 2)),
        chi_w_per_cell=np.full(h * h, 30.0),
        seed=10,
    )
    cfg, _ = calibrate_multimaterial_from_nulls([null_gloss], safety_factor=1.35)

    # Scene acier (gauche, chi=(0,0)) vs or (droite, chi=(+0.35, -0.70))
    xx = np.tile(np.arange(w), h)
    gt = (xx >= w // 2).astype(np.int32)
    chi = np.where(gt[:, None] == 0, np.array([[0.0, 0.0]]), np.array([[0.35, -0.70]]))
    reg_s06a = _make_grid_photometric_regions(
        "s06a_synth",
        h,
        w,
        np.tile(metal_curve, (h * w, 1)),
        chi_per_cell=chi,
        chi_w_per_cell=np.full(h * w, 30.0),
        seed=11,
    )
    lab, diag = segment_multimaterial_rag(reg_s06a, cfg, use_micro=False)
    assert diag["k_pred"] == 2
    assert (lab[gt == 0] == lab[0]).all()
    assert (lab[gt == 1] == lab[w - 1]).all()
    assert lab[0] != lab[w - 1]


def test_microrelief_separates_matte_white_fabrics() -> None:
    """Deux tissus mats blancs (spec=0) de micro-reliefs distincts se separent proprement via `d_micro`."""
    rng = np.random.default_rng(77)
    h, w, d = 10, 14, 32
    b = len(THETA_H_BINS)
    p0 = rng.normal(size=d)
    p1 = rng.normal(size=d)
    p0 /= np.linalg.norm(p0)
    p1 /= np.linalg.norm(p1)

    null_rock = _make_grid_photometric_regions(
        "rock_synth", h, h, np.zeros((h * h, b)), micro_per_cell=p0[None, :] + 0.04 * rng.normal(size=(h * h, d)), seed=20
    )
    cfg, _ = calibrate_multimaterial_from_nulls([null_rock], safety_factor=1.35)
    _, d_null = segment_multimaterial_rag(null_rock, cfg, use_micro=True)
    assert d_null["k_pred"] == 1

    xx = np.tile(np.arange(w), h)
    gt = (xx >= w // 2).astype(np.int32)
    micro = np.where(gt[:, None] == 0, p0[None, :], p1[None, :]) + 0.04 * rng.normal(size=(h * w, d))
    reg_sn = _make_grid_photometric_regions("sneakers_synth", h, w, np.zeros((h * w, b)), micro_per_cell=micro, seed=21)
    lab, diag = segment_multimaterial_rag(reg_sn, cfg, use_micro=True)
    assert diag["k_pred"] == 2
    assert (lab[gt == 0] == lab[0]).all()
    assert (lab[gt == 1] == lab[w - 1]).all()


def test_bounded_p1_albedo_never_splits_flat_print_but_helps_borderline_materials() -> None:
    """P1 : la modulation bornee par albedo CIELab ne coupe JAMAIS un imprime plat 10:1 (K=1), mais tranche les cas limites."""
    rng = np.random.default_rng(99)
    h, w, d = 10, 14, 32
    b = len(THETA_H_BINS)
    p0 = rng.normal(size=d)
    p0 /= np.linalg.norm(p0)

    # 1. Imprime plat brillant a fort contraste de couleur (Delta E = 85 Lab, meme materiau physique -> K = 1!)
    th = np.array([0.5 * (lo + hi) for lo, hi in THETA_H_BINS])
    gloss = 0.45 * np.exp(-((th / 10.0) ** 2))
    null_g = _make_grid_photometric_regions("sphere_specular", h, h, np.tile(gloss, (h * h, 1)), seed=30)
    cfg, _ = calibrate_multimaterial_from_nulls([null_g], safety_factor=1.35)

    reg_print = _make_grid_photometric_regions("flat_print_10_1", h, w, np.tile(gloss, (h * w, 1)), seed=31)
    yy, xx = np.mgrid[0:h, 0:w]
    chk = ((yy // 3 + xx // 3) % 2) == 0
    reg_print.rho_lab = np.where(chk.ravel()[:, None], np.array([[90.0, 20.0, 20.0]]), np.array([[10.0, -20.0, -20.0]]))
    _, diag_p = segment_multimaterial_rag(reg_print, cfg, use_micro=False)
    assert diag_p["k_pred"] == 1

    # 2. Deux materiaux limites en physique (D_phys ~ 0.92, juste sous 1.0) mais couleur nettement differente -> K = 2 !
    h2, w2 = 12, 20
    _, xx2 = np.mgrid[0:h2, 0:w2]
    p1 = rng.normal(size=d)
    p1 -= np.dot(p1, p0) * p0
    p1 /= np.linalg.norm(p1)
    # Construire deux vecteurs separes de cos_dist = 0.92 * tau_micro (sous 1.0 sans albedo, > 1.0 avec co-evidence P1!)
    tau_m = 0.10
    cos_target = 1.0 - 0.92 * tau_m
    p_border = cos_target * p0 + np.sqrt(max(1.0 - cos_target * cos_target, 0.0)) * p1
    cfg_m = MultiMaterialCalibConfig(tau_spec=cfg.tau_spec, tau_sat=cfg.tau_sat, tau_chi=cfg.tau_chi, tau_micro=tau_m)
    gt = (xx2.ravel() >= w2 // 2).astype(np.int32)
    micro = np.where(gt[:, None] == 0, p0[None, :], p_border[None, :])
    reg_b = _make_grid_photometric_regions("borderline_mat", h2, w2, np.zeros((h2 * w2, b)), micro_per_cell=micro, seed=32)
    reg_b.rho_lab = np.where(gt[:, None] == 0, np.array([[85.0, 0.0, 0.0]]), np.array([[15.0, 40.0, -30.0]]))
    lab_b, diag_b = segment_multimaterial_rag(reg_b, cfg_m, use_micro=True)
    assert diag_b["k_pred"] == 2
    assert float((lab_b[gt == 0] == lab_b[0]).mean()) >= 0.90
    assert float((lab_b[gt == 1] == lab_b[w2 - 1]).mean()) >= 0.90
    assert lab_b[0] != lab_b[w2 - 1]


def test_continuous_curved_micro_gradient_collapses_to_k1() -> None:
    """Un gradient continu de micro-relief sur panneau courbe (sans saut ni changement de couleur) fusionne en K = 1."""
    rng = np.random.default_rng(123)
    h, w, d = 10, 24, 32
    b = len(THETA_H_BINS)
    p0 = rng.normal(size=d)
    p0 /= np.linalg.norm(p0)
    p1 = rng.normal(size=d)
    p1 -= np.dot(p1, p0) * p0
    p1 /= np.linalg.norm(p1)

    # Derive angulaire lisse de 0 a 32 deg (cos_dist globale ~ 0.15 > tau_micro = 0.08, mais saut local continu!)
    ang = np.tile(np.linspace(0.0, np.radians(32.0), w), h)
    micro = np.cos(ang)[:, None] * p0[None, :] + np.sin(ang)[:, None] * p1[None, :]
    reg_grad = _make_grid_photometric_regions("curved_fabric_grad", h, w, np.zeros((h * w, b)), micro_per_cell=micro, seed=41)
    cfg = MultiMaterialCalibConfig(tau_spec=2.0, tau_sat=1.0, tau_chi=2.4, tau_micro=0.08)
    lab, diag = segment_multimaterial_rag(reg_grad, cfg, use_micro=True)
    assert diag["k_pred"] == 1
    assert len(np.unique(lab)) == 1


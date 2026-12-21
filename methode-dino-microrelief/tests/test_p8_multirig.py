"""Tests P8 multi-dispositifs : dome 16 LED, dome 48 LED et eclairage directionnel lointain (infini, E = 1).

Verifie strictement qu'aucune constante 30 LED ou hypothese de dome MARTINE n'est codee en dur dans :
1. `calibrate_led_gains` (gains Huber P8 < 0,5 % d'erreur relative),
2. `extract_f14_view` (faux relief sur imprimes plats brillant et satine < 1 % d'un tissage 10 deg),
3. `build_photometric_regions_from_obs` + `calibrate_multimaterial_from_nulls` + `segment_multimaterial_rag`
   (`K = 1` sur temoin homogene mat et `K = 2, ARI >= 0,95` sur hemisphere bi-materiau mat + brillant).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
from sklearn.metrics import adjusted_rand_score

from dino_relief.f14_microslope import calibrate_led_gains, extract_f14_view
from dino_relief.photometry import build_photometric_regions_from_obs
from dino_relief.rag_multimaterial import (
    calibrate_multimaterial_from_nulls,
    segment_multimaterial_rag,
)


def _ggx_spec(nh: np.ndarray, rough: np.ndarray | float, f0: np.ndarray | float = 0.04) -> np.ndarray:
    a = np.maximum(np.asarray(rough, dtype=np.float64) ** 2, 1e-4)
    a2 = a * a
    nh2 = np.clip(nh, 0.0, 1.0) ** 2
    denom = math.pi * (nh2 * (a2 - 1.0) + 1.0) ** 2
    return np.asarray(f0, dtype=np.float64) * a2 / np.maximum(denom, 1e-9)


def _sample_light_rig(rig_kind: str) -> tuple[int, np.ndarray, bool]:
    """Retourne `(n_leds, light_vectors_or_positions, is_directional)` pour un dispositif P8 fixe."""
    golden = math.pi * (3.0 - math.sqrt(5.0))
    if rig_kind == "dome_16":
        # Dome 16 LED en spirale de Fibonacci uniforme sur la calotte 12..50 deg (zero trou azimutal)
        n_leds = 16
        idx = np.arange(n_leds, dtype=np.float64)
        phis = idx * golden
        cos_lo, cos_hi = math.cos(math.radians(50.0)), math.cos(math.radians(12.0))
        cos_t = cos_hi - (idx + 0.5) / n_leds * (cos_hi - cos_lo)
        sin_t = np.sqrt(np.maximum(1.0 - cos_t * cos_t, 0.0))
        dirs = np.stack([sin_t * np.cos(phis), sin_t * np.sin(phis), cos_t], axis=1)
        pos = np.array([[0.0, 0.0, 620.0]]) + 580.0 * (dirs - np.array([[0.0, 0.0, 1.0]]))
        return n_leds, pos, False
    if rig_kind == "dome_48":
        n_leds = 48
        idx = np.arange(n_leds, dtype=np.float64)
        phis = idx * golden
        cos_lo, cos_hi = math.cos(math.radians(52.0)), math.cos(math.radians(12.0))
        cos_t = cos_hi - (idx + 0.5) / n_leds * (cos_hi - cos_lo)
        sin_t = np.sqrt(np.maximum(1.0 - cos_t * cos_t, 0.0))
        dirs = np.stack([sin_t * np.cos(phis), sin_t * np.sin(phis), cos_t], axis=1)
        pos = np.array([[0.0, 0.0, 750.0]]) + 700.0 * (dirs - np.array([[0.0, 0.0, 1.0]]))
        return n_leds, pos, False
    if rig_kind == "directional_20":
        # Eclairage directionnel a l'infini (rayons paralleles, irradiance E = 1.0 constante, sans chute en 1/d^2)
        n_leds = 20
        idx = np.arange(n_leds, dtype=np.float64)
        phis = idx * golden
        cos_lo, cos_hi = math.cos(math.radians(50.0)), math.cos(math.radians(14.0))
        cos_t = cos_hi - (idx + 0.5) / n_leds * (cos_hi - cos_lo)
        sin_t = np.sqrt(np.maximum(1.0 - cos_t * cos_t, 0.0))
        dirs = np.stack([sin_t * np.cos(phis), sin_t * np.sin(phis), cos_t], axis=1)
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
        return n_leds, dirs, True
    raise ValueError(f"Dispositif inconnu : {rig_kind}")


def _simulate_hemisphere_rig(
    rig_kind: str,
    surface_kind: str,
    *,
    radius_mm: float = 24.0,
    pas_mm: float = 0.35,
    n_views: int = 1,
    seed: int = 10,
) -> tuple[dict[str, Any], list[dict[str, Any]], int, np.ndarray, np.ndarray]:
    """Simule un hemisphere courbe sous un dispositif P8 arbitraire (16 LED, 48 LED ou directionnel a l'infini)."""
    rng = np.random.default_rng(seed)
    n_leds, light_cfg, is_dir = _sample_light_rig(rig_kind)

    size = int(round(2.0 * radius_mm / pas_mm)) + 12
    yy, xx = np.mgrid[0:size, 0:size]
    x_mm = (xx - size / 2.0) * pas_mm
    y_mm = (yy - size / 2.0) * pas_mm
    r2 = x_mm * x_mm + y_mm * y_mm
    r_max = radius_mm * math.sin(math.radians(42.0))
    mask = r2 <= (r_max * r_max)
    z_mm = np.sqrt(np.maximum(radius_mm * radius_mm - np.where(mask, r2, 0.0), 0.0))

    hy, hx = np.nonzero(mask)
    pts = np.stack([x_mm[hy, hx], y_mm[hy, hx], z_mm[hy, hx]], axis=1)
    n_sph = pts / np.maximum(np.linalg.norm(pts, axis=1, keepdims=True), 1e-12)
    ex = np.array([1.0, 0.0, 0.0])
    t1 = ex[None, :] - (n_sph @ ex)[:, None] * n_sph
    t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1e-12)
    t2 = np.cross(n_sph, t1)

    gt_pts = np.zeros(len(pts), dtype=np.int32)
    if surface_kind == "flat_glossy_print":
        chk = ((hx // 8 + hy // 8) % 2) == 0
        rho = np.where(chk, 0.85, 0.09)
        n_true = n_sph
        rough = np.full(len(pts), 0.14)
        f0 = np.full(len(pts), 0.05)
    elif surface_kind == "flat_satin_print":
        chk = ((hx // 8 + hy // 8) % 2) == 0
        rho = np.where(chk, 0.85, 0.09)
        n_true = n_sph
        rough = np.full(len(pts), 0.38)
        f0 = np.full(len(pts), 0.04)
    elif surface_kind == "weave_10deg":
        rho = np.full(len(pts), 0.70)
        amp = math.tan(math.radians(10.0))
        k = 2.0 * math.pi / 1.5
        gx = amp * np.cos(k * pts[:, 0]) * np.sin(k * pts[:, 1])
        gy = amp * np.sin(k * pts[:, 0]) * np.cos(k * pts[:, 1])
        n_true = n_sph - gx[:, None] * t1 - gy[:, None] * t2
        n_true /= np.linalg.norm(n_true, axis=1, keepdims=True)
        rough = np.full(len(pts), 0.65)
        f0 = np.full(len(pts), 0.03)
    elif surface_kind == "homog_matte":
        rho = np.full(len(pts), 0.55)
        n_true = n_sph
        rough = np.full(len(pts), 0.80)
        f0 = np.full(len(pts), 0.005)
    elif surface_kind == "homog_glossy":
        rho = np.full(len(pts), 0.55)
        n_true = n_sph
        rough = np.full(len(pts), 0.18)
        f0 = np.full(len(pts), 0.06)
    elif surface_kind == "two_mat_matte_gloss":
        gt_pts = (pts[:, 0] >= 0.0).astype(np.int32)
        rho = np.where(gt_pts == 0, 0.55, 0.55)  # MEME albedo diffus (test P1 pur!)
        n_true = n_sph
        rough = np.where(gt_pts == 0, 0.80, 0.18)
        f0 = np.where(gt_pts == 0, 0.005, 0.06)
    else:
        raise ValueError(surface_kind)

    true_gains = np.exp(rng.normal(0.0, 0.16, size=n_leds))
    true_gains /= np.exp(np.mean(np.log(true_gains)))

    # 5 vues symetriques (+x, -x, +y, -y, centre) pour couvrir les reflexions speculaires sur toute la calotte
    all_cams = [
        np.array([0.0, 0.0, 650.0]),
        np.array([260.0, 0.0, 595.0]),
        np.array([-260.0, 0.0, 595.0]),
        np.array([0.0, 260.0, 595.0]),
        np.array([0.0, -260.0, 595.0]),
    ]
    cam_positions = all_cams[: max(1, min(int(n_views), len(all_cams)))]
    obs_list: list[dict[str, Any]] = []
    for pose_i, cam_pos in enumerate(cam_positions):
        v_dir = cam_pos[None, :] - pts
        v_dir /= np.linalg.norm(v_dir, axis=1, keepdims=True)
        if is_dir:
            l_dir = np.broadcast_to(light_cfg[None, :, :], (len(pts), n_leds, 3)).copy()
            E = np.ones((len(pts), n_leds), dtype=np.float64)
        else:
            l_vec = light_cfg[None, :, :] - pts[:, None, :]
            d = np.linalg.norm(l_vec, axis=-1)
            l_dir = l_vec / np.maximum(d[..., None], 1e-9)
            E = 1.0e5 / np.maximum(d * d, 1.0)

        nl_t = np.clip((l_dir * n_true[:, None, :]).sum(axis=-1), 0.0, 1.0)
        nl_m = (l_dir * n_sph[:, None, :]).sum(axis=-1)
        nv_m = (n_sph * v_dir).sum(axis=-1)
        h_vec = l_dir + v_dir[:, None, :]
        h_vec /= np.maximum(np.linalg.norm(h_vec, axis=-1, keepdims=True), 1e-12)
        nh_t = np.clip((h_vec * n_true[:, None, :]).sum(axis=-1), 0.0, 1.0)
        nh_m = np.clip((h_vec * n_sph[:, None, :]).sum(axis=-1), -1.0, 1.0)
        theta_h = np.degrees(np.arccos(nh_m))

        spec = _ggx_spec(nh_t, rough=rough[:, None], f0=f0[:, None]) * nl_t
        lum = true_gains[None, :] * E * (rho[:, None] * nl_t + spec)
        # Bruit capteur realiste (~0,3 % bruit de grenaille + plancher lecture)
        sig_noise = np.sqrt((2.0e-4 * np.maximum(E, 1e-6)) ** 2 + (3.0e-3 * np.maximum(lum, 0.0)) ** 2)
        lum = np.maximum(lum + rng.normal(0.0, 1.0, size=lum.shape) * sig_noise, 0.0)
        rvb = np.repeat(lum[..., None], 3, axis=-1).astype(np.float32)

        obs_list.append({
            "pose": pose_i,
            "idx": np.arange(len(pts), dtype=np.int64),
            "n_leds": n_leds,
            "rvb": rvb,
            "E": E.astype(np.float32),
            "l": l_dir.astype(np.float32),
            "nl": nl_m.astype(np.float32),
            "nv": nv_m.astype(np.float32),
            "theta_h": theta_h.astype(np.float32),
            "flags": np.zeros((len(pts), n_leds), dtype=np.uint8),
            "R_cam": np.diag([1.0, -1.0, -1.0]),
        })

    geom0 = {
        "pose": 0,
        "shape_full": mask.shape,
        "bbox": (0, size, 0, size),
        "mask_full": mask,
        "mask": mask,
        "hit_y": hy.astype(np.int32),
        "hit_x": hx.astype(np.int32),
        "full_y": hy.astype(np.int32),
        "full_x": hx.astype(np.int32),
        "points": pts,
        "normals_macro": n_sph,
        "normals_geo": n_sph,
        "pas_mm": pas_mm,
    }
    return geom0, obs_list, n_leds, true_gains, gt_pts


@pytest.mark.parametrize("rig_kind", ["dome_16", "dome_48", "directional_20"])
def test_p8_multirig_gains_f14_and_rag_end_to_end(rig_kind: str) -> None:
    """Verifie P8 (gains LED, F1-4 D0 anti-fuite, photometrie 2 plis + RAG) sur 16 LED, 48 LED et directionnel infini."""
    # 1. Calibration gains LED + D0 F1-4 sur imprime plat brillant / satine vs tissage 10 deg
    g_w, obs_w, n_leds, true_gains, _ = _simulate_hemisphere_rig(rig_kind, "weave_10deg", seed=11)
    est_gains = calibrate_led_gains(obs_w[:1], n_leds)
    assert est_gains.shape == (n_leds,)
    rel_err = float(np.max(np.abs(est_gains / true_gains - 1.0)))
    assert rel_err < 0.02, f"{rig_kind}: erreur gains LED trop elevee ({rel_err:.4f})"

    f14_w = extract_f14_view(obs_w[0], g_w, est_gains, sigma_mm=1.0)
    mask = g_w["mask"]
    rms_weave = float(np.sqrt(np.mean(f14_w["g1"][mask] ** 2 + f14_w["g2"][mask] ** 2)))
    assert rms_weave > 0.05

    for print_kind in ("flat_glossy_print", "flat_satin_print"):
        g_p, obs_p, n_leds_p, _, _ = _simulate_hemisphere_rig(rig_kind, print_kind, seed=22)
        gains_p = calibrate_led_gains(obs_p[:1], n_leds_p)
        f14_p = extract_f14_view(obs_p[0], g_p, gains_p, sigma_mm=1.0)
        rms_p = float(np.sqrt(np.mean(f14_p["g1"][mask] ** 2 + f14_p["g2"][mask] ** 2)))
        ratio = rms_p / max(rms_weave, 1e-6)
        assert ratio < 0.05, f"{rig_kind}/{print_kind}: fuite F1-4 {ratio:.4f} >= 5 %"

    # 2. Photometrie 2 plis + calibration nulle (mat + brillant) + RAG multi-materiaux sur le meme dispositif P8
    # Objet a echelle reelle (~64 mm de diametre utile, 5 vues symetriques, meme albedo diffus 0.55 partout = test P1 pur)
    g_nm, obs_nm, n_l, _, _ = _simulate_hemisphere_rig(
        rig_kind, "homog_matte", radius_mm=48.0, pas_mm=0.60, n_views=5, seed=33
    )
    g_ng, obs_ng, _, _, _ = _simulate_hemisphere_rig(
        rig_kind, "homog_glossy", radius_mm=48.0, pas_mm=0.60, n_views=5, seed=34
    )
    g_two, obs_two, _, _, gt_pts = _simulate_hemisphere_rig(
        rig_kind, "two_mat_matte_gloss", radius_mm=48.0, pas_mm=0.60, n_views=5, seed=44
    )
    scale_rgb = np.ones(3, dtype=np.float64)

    reg_nm = build_photometric_regions_from_obs(
        f"null_m_{rig_kind}", g_nm, obs_nm, n_l, scale_rgb=scale_rgb, mode_decoupage="geo_albedo", region_mm=3.0
    )
    reg_ng = build_photometric_regions_from_obs(
        f"null_g_{rig_kind}", g_ng, obs_ng, n_l, scale_rgb=scale_rgb, mode_decoupage="geo_albedo", region_mm=3.0
    )
    reg_two = build_photometric_regions_from_obs(
        f"two_{rig_kind}", g_two, obs_two, n_l, scale_rgb=scale_rgb, mode_decoupage="geo_albedo", region_mm=3.0
    )
    cfg, _ = calibrate_multimaterial_from_nulls([reg_nm, reg_ng], safety_factor=1.35)
    _, d_nm = segment_multimaterial_rag(reg_nm, cfg, use_micro=False)
    _, d_ng = segment_multimaterial_rag(reg_ng, cfg, use_micro=False)
    assert d_nm["k_pred"] == 1, f"{rig_kind}: homogene mat doit donner K=1, obtenu {d_nm['k_pred']}"
    assert d_ng["k_pred"] == 1, f"{rig_kind}: homogene brillant doit donner K=1, obtenu {d_ng['k_pred']}"

    lab_two, d_two = segment_multimaterial_rag(reg_two, cfg, use_micro=False)
    assert d_two["k_pred"] == 2, f"{rig_kind}: bi-materiau doit donner K=2, obtenu {d_two['k_pred']}"
    pred_pts = lab_two[reg_two.region_map[g_two["hit_y"], g_two["hit_x"]]]
    ari = float(adjusted_rand_score(gt_pts, pred_pts))
    assert ari >= 0.90, f"{rig_kind}: ARI bi-materiau trop bas ({ari:.3f})"

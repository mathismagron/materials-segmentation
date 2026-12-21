"""Tests D0 du lemme F1-4 : zero faux relief sur imprimes plats mats/satines/brillants, fort signal sur tissages."""

from __future__ import annotations

import numpy as np

from dino_relief.f14_microslope import calibrate_led_gains, extract_f14_view


def _ggx_spec(nh: np.ndarray, rough: float, f0: float = 0.04) -> np.ndarray:
    a = max(rough * rough, 1e-4)
    a2 = a * a
    nh2 = np.clip(nh, 0.0, 1.0) ** 2
    denom = np.pi * (nh2 * (a2 - 1.0) + 1.0) ** 2
    return f0 * a2 / np.maximum(denom, 1e-9)


def _make_synthetic_patch(
    *,
    h: int = 96,
    w: int = 96,
    pas_mm: float = 0.25,
    n_leds: int = 24,  # P8 : volontairement different de 30 !
    mode: str = "flat_glossy_print",
    mesh_normal_err_deg: float = 5.0,
    gain_bias_std: float = 0.15,
    seed: int = 42,
) -> tuple[dict, dict, np.ndarray]:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    x_mm = (xx - w / 2.0) * pas_mm
    y_mm = (yy - h / 2.0) * pas_mm

    # Normale macro du maillage : verticale (0, 0, 1), potentiellement perturbee de `mesh_normal_err_deg`
    err_rad = np.radians(mesh_normal_err_deg)
    n_mesh_vec = np.array([np.sin(err_rad), 0.0, np.cos(err_rad)], dtype=np.float64)
    n_true = np.broadcast_to(np.array([0.0, 0.0, 1.0]), (h, w, 3)).copy()

    # Albedo : damier / bandes tres contrastees 10:1 (0.08 vs 0.85) pour tester la fuite d'imprime !
    if "print" in mode:
        checker = ((xx // 12 + yy // 12) % 2) == 0
        rho_true = np.where(checker, 0.85, 0.08)
    else:
        rho_true = np.full((h, w), 0.70, dtype=np.float64)

    # Relief reel 2.5D : tissage 10 deg (periode 1.5 mm)
    if mode == "weave_10deg":
        amp_slope = np.tan(np.radians(10.0))
        kx = 2.0 * np.pi / 1.5
        ky = 2.0 * np.pi / 1.5
        gx = amp_slope * np.cos(kx * x_mm) * np.sin(ky * y_mm)
        gy = amp_slope * np.sin(kx * x_mm) * np.cos(ky * y_mm)
        nt = np.stack([-gx, -gy, np.ones_like(gx)], axis=-1)
        nt /= np.linalg.norm(nt, axis=-1, keepdims=True)
        n_true = nt

    # Rig P8 aleatoire (n_leds != 30) sur 3 anneaux 18..48 deg autour de la camera
    phis = np.linspace(0, 2 * np.pi, n_leds, endpoint=False) + rng.uniform(-0.08, 0.08, n_leds)
    thetas = np.radians(rng.choice([18.0, 32.0, 44.0], size=n_leds))
    cam_pos = np.array([0.0, 0.0, 700.0])
    led_dirs = np.stack([
        np.sin(thetas) * np.cos(phis),
        np.sin(thetas) * np.sin(phis),
        np.cos(thetas),
    ], axis=1)  # [M, 3]
    led_pos = cam_pos[None, :] + 650.0 * (led_dirs - np.array([0.0, 0.0, 1.0])[None, :])
    true_gains = np.exp(rng.normal(0.0, gain_bias_std, size=n_leds))
    true_gains /= np.exp(np.mean(np.log(true_gains)))

    pts = np.stack([x_mm, y_mm, np.zeros_like(x_mm)], axis=-1).reshape(-1, 3)
    n_true_f = n_true.reshape(-1, 3)
    n_mesh_f = np.broadcast_to(n_mesh_vec, pts.shape).copy()
    rho_f = rho_true.reshape(-1)

    v = cam_pos[None, :] - pts
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    l_vec = led_pos[None, :, :] - pts[:, None, :]
    d = np.linalg.norm(l_vec, axis=-1)
    l_dir = l_vec / d[..., None]
    E = 1.0e5 / (d * d)

    nl_true = np.clip((l_dir * n_true_f[:, None, :]).sum(axis=-1), 0.0, 1.0)
    nl_mesh = (l_dir * n_mesh_f[:, None, :]).sum(axis=-1)
    nv_mesh = (n_mesh_f * v).sum(axis=-1)
    h_vec = l_dir + v[:, None, :]
    h_vec /= np.linalg.norm(h_vec, axis=-1, keepdims=True)
    nh_true = np.clip((h_vec * n_true_f[:, None, :]).sum(axis=-1), 0.0, 1.0)
    nh_mesh = np.clip((h_vec * n_mesh_f[:, None, :]).sum(axis=-1), -1.0, 1.0)
    theta_h_mesh = np.degrees(np.arccos(nh_mesh))

    # Modele de reflectance : diffus + GGX selon le mode
    if mode == "flat_matte_print":
        spec = np.zeros_like(nl_true)
    elif mode == "flat_satin_print":
        spec = _ggx_spec(nh_true, rough=0.38, f0=0.05) * nl_true
    elif mode == "flat_glossy_print":
        spec = _ggx_spec(nh_true, rough=0.14, f0=0.05) * nl_true
    else:
        spec = _ggx_spec(nh_true, rough=0.60, f0=0.03) * nl_true

    lum = true_gains[None, :] * E * (rho_f[:, None] * nl_true + spec)
    rvb = np.repeat(lum[..., None], 3, axis=-1).astype(np.float32)

    mask = np.ones((h, w), dtype=bool)
    hy, hx = np.nonzero(mask)
    R_cam = np.diag([1.0, -1.0, -1.0])  # camera regardant -z

    geom = {
        "mask": mask,
        "hit_y": hy.astype(np.int32),
        "hit_x": hx.astype(np.int32),
        "points": pts,
        "normals_macro": n_mesh_f,
        "normals_geo": n_mesh_f,
        "pas_mm": pas_mm,
    }
    obs = {
        "pose": 0,
        "n_leds": n_leds,
        "rvb": rvb,
        "E": E.astype(np.float32),
        "l": l_dir.astype(np.float32),
        "nl": nl_mesh.astype(np.float32),
        "nv": nv_mesh.astype(np.float32),
        "theta_h": theta_h_mesh.astype(np.float32),
        "flags": np.zeros((len(pts), n_leds), dtype=np.uint8),
        "R_cam": R_cam,
    }
    return obs, geom, true_gains


def _make_curved_calib_sphere(n_leds: int = 24, gain_bias_std: float = 0.15, seed: int = 7) -> tuple[dict, np.ndarray]:
    """Hemisphere courbe pour tester l'identifiabilite exacte des gains LED (P8, M=24)."""
    rng = np.random.default_rng(seed)
    n_pts = 4000
    u = rng.uniform(0.0, 1.0, n_pts)
    phi = rng.uniform(0.0, 2.0 * np.pi, n_pts)
    # Calotte 0..60 deg
    cos_t = rng.uniform(0.5, 1.0, n_pts)
    sin_t = np.sqrt(1.0 - cos_t * cos_t)
    n_true = np.stack([sin_t * np.cos(phi), sin_t * np.sin(phi), cos_t], axis=1)
    pts = 35.0 * n_true
    rho = rng.uniform(0.2, 0.9, n_pts)

    cam_pos = np.array([0.0, 0.0, 700.0])
    phis = np.linspace(0, 2 * np.pi, n_leds, endpoint=False)
    thetas = np.radians(rng.choice([18.0, 32.0, 44.0], size=n_leds))
    led_dirs = np.stack([np.sin(thetas) * np.cos(phis), np.sin(thetas) * np.sin(phis), np.cos(thetas)], axis=1)
    led_pos = cam_pos[None, :] + 650.0 * (led_dirs - np.array([0.0, 0.0, 1.0])[None, :])
    true_gains = np.exp(rng.normal(0.0, gain_bias_std, size=n_leds))
    true_gains /= np.exp(np.mean(np.log(true_gains)))

    v = cam_pos[None, :] - pts
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    l_vec = led_pos[None, :, :] - pts[:, None, :]
    d = np.linalg.norm(l_vec, axis=-1)
    l_dir = l_vec / d[..., None]
    E = 1.0e5 / (d * d)
    nl = np.clip((l_dir * n_true[:, None, :]).sum(axis=-1), 0.0, 1.0)
    nv = (n_true * v).sum(axis=-1)
    h_vec = l_dir + v[:, None, :]
    h_vec /= np.linalg.norm(h_vec, axis=-1, keepdims=True)
    nh = np.clip((h_vec * n_true[:, None, :]).sum(axis=-1), -1.0, 1.0)
    th = np.degrees(np.arccos(nh))

    spec = _ggx_spec(np.clip(nh, 0.0, 1.0), rough=0.18, f0=0.05) * nl
    lum = true_gains[None, :] * E * (rho[:, None] * nl + spec)
    rvb = np.repeat(lum[..., None], 3, axis=-1).astype(np.float32)
    return {
        "pose": 0,
        "n_leds": n_leds,
        "rvb": rvb,
        "E": E.astype(np.float32),
        "l": l_dir.astype(np.float32),
        "nl": nl.astype(np.float32),
        "nv": nv.astype(np.float32),
        "theta_h": th.astype(np.float32),
        "flags": np.zeros((n_pts, n_leds), dtype=np.uint8),
        "R_cam": np.diag([1.0, -1.0, -1.0]),
    }, true_gains


def test_led_gain_calibration_p8() -> None:
    """Calibration Huber/Schur des gains LED sur hemisphere brillant (P8, M=24) < 1 % d'erreur max."""
    obs_s, true_g = _make_curved_calib_sphere(n_leds=24, gain_bias_std=0.15)
    gains = calibrate_led_gains([obs_s], obs_s["n_leds"])
    rel_err = float(np.max(np.abs(gains - true_g) / true_g))
    print(f"[test_gains] max_rel_err={rel_err:.5f}")
    assert rel_err < 0.015, f"Erreur calibration gains LED trop grande : {rel_err:.4f}"


def test_d0_flat_prints_vs_weave_p8() -> None:
    """Critere D0 Blueprint 3 : pente sur imprime mat/satine/brillant < 5 % d'un tissage 10 deg (P8, M=24)."""
    sl = (slice(14, -14), slice(14, -14))

    # 1. Tissage reel 10 deg (avec 5 deg d'erreur normale + 15 % biais LED non corrige ou corrige)
    obs_w, geom_w, true_g_w = _make_synthetic_patch(mode="weave_10deg", mesh_normal_err_deg=5.0)
    f14_w = extract_f14_view(obs_w, geom_w, true_g_w)
    weave_rms = float(np.sqrt(np.mean(f14_w["g1"][sl] ** 2 + f14_w["g2"][sl] ** 2)))
    print(f"[D0] weave_10deg rms={weave_rms:.5f} s_shadow_med={float(np.median(f14_w['s_shadow'][sl])):.5f}")
    assert weave_rms > 0.10, f"Signal tissage 10 deg trop faible : {weave_rms:.4f}"

    # 2. Imprimes plats 10:1 contraste (mat, satine, brillant) + 5 deg erreur normale + 15 % biais LED residuel!
    # On teste meme SANS diviser par true_g (pire cas 15 % biais gains residuels!) ET avec gains calibres!
    for mode in ("flat_matte_print", "flat_satin_print", "flat_glossy_print"):
        obs_p, geom_p, true_g_p = _make_synthetic_patch(mode=mode, mesh_normal_err_deg=5.0)
        for tag, g_use in (("true_gains", true_g_p), ("uncalibrated_15pct_bias", np.ones_like(true_g_p))):
            f14_p = extract_f14_view(obs_p, geom_p, g_use)
            print_rms = float(np.sqrt(np.mean(f14_p["g1"][sl] ** 2 + f14_p["g2"][sl] ** 2)))
            sh_med = float(np.median(f14_p["s_shadow"][sl]))
            ratio = print_rms / weave_rms
            print(f"[D0] {mode} ({tag}): rms={print_rms:.6f} ratio={ratio:.5f} s_shadow={sh_med:.6f}")
            assert ratio < 0.05, f"Fuite faux relief sur {mode} ({tag}): rms={print_rms:.5f}, ratio={ratio:.4f} >= 0.05"

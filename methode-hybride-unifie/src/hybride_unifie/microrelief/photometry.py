# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Photometrie multi-vues 2 plis P8 + calibration dynamique sur spheres + fusion RAG unifiee (Phase 3).

Strictement P8 :
- Aucune constante 30 LED ni aucune constante d'exposition/couleur de MARTINE codee en dur.
- L'echelle `scale_rgb` et la chromaticite blanche des LED sont mesurees dynamiquement sur les spheres de calibration
  (`lambertian` et `specular`), avec repli auto-normalise si aucune sphere n'est presente.
- Evaluation complete sous `AUDIT_GUARD` (`verite_open_count == 0` en calibration et prediction).
- Inclut le test authentique de recoloration diffuse sur `rvb` brut (`s03_croisement`).
"""

from __future__ import annotations

import gc
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.sparse import csr_matrix

from hybride_unifie.microrelief.clustering import l2_normalize_rows, _potts_mrf_refine
from hybride_unifie.microrelief.f14_microslope import calibrate_led_gains
from hybride_unifie.microrelief.guard import AUDIT_GUARD, assert_scene_allowed
from hybride_unifie.microrelief.io_scene import (
    FLAG_LED_EXCLUDED,
    FLAG_NL_NEG,
    FLAG_SATURATED,
    FLAG_SHADOW,
    FLAG_TURNTABLE_SHADOW,
    data_root,
    load_scene,
    measure_view_streaming,
    normalize_rows,
    project_view_onto_target,
    raycast_view_pixels,
    read_exr,
    select_farthest_poses,
)
from hybride_unifie.microrelief.regions import build_compact_regions, project_labels_to_mask

THETA_H_BINS: tuple[tuple[float, float], ...] = (
    (0.0, 3.0),
    (3.0, 6.0),
    (6.0, 10.0),
    (10.0, 15.0),
    (15.0, 22.0),
    (22.0, 34.0),
    (34.0, 55.0),
)


def rgb_to_cielab(rgb: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgb, dtype=np.float64)
    fin = np.isfinite(arr).all(axis=-1)
    c = np.maximum(np.where(np.isfinite(arr), arr, 0.0), 0.0)
    m = np.array([
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ])
    white = np.array([0.95047, 1.0, 1.08883])
    t = (c @ m.T) / white
    eps, kappa = 216.0 / 24389.0, 24389.0 / 27.0
    f = np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)
    lab = np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], axis=-1)
    lab[..., 0] = np.clip(lab[..., 0], 0.0, 100.0)
    lab[~fin] = np.nan
    return lab


@dataclass
class PhotometricRegions:
    """Statistiques suffisantes a 2 plis par region compacte 2 mm + canal micro-relief optionnel."""

    name: str
    n_regions: int
    n_bins: int
    bin_centers_deg: np.ndarray     # [B]
    areas: np.ndarray               # [R] pixels
    centers_3d: np.ndarray          # [R, 3] mm
    normals_reg: np.ndarray         # [R, 3]
    edges: np.ndarray               # [E, 2] int32
    edge_lengths: np.ndarray        # [E]
    # 2 plis disjoints (fold 0 et fold 1)
    spec_mean: np.ndarray           # [R, 2, B, 3] exces speculaire (I/E - rho*nl)*nv*scale, NaN si vide
    spec_var: np.ndarray            # [R, 2, B] variance empirique / bruit par tranche
    spec_cnt: np.ndarray            # [R, 2, B] int32
    sat_cnt: np.ndarray             # [R, 2, B] int32
    tot_cnt: np.ndarray             # [R, 2, B] int32
    sat_rate: np.ndarray            # [R, 2, B] in [0, 1]
    chi_spec: np.ndarray            # [R, 2, 2] log-chromaticite (R/G, B/G) Q14, NaN si faible SNR ou fuite diffuse
    chi_w: np.ndarray               # [R, 2] poids SNR^2
    rho_rgb: np.ndarray             # [R, 3] albedo diffus moyen
    rho_lab: np.ndarray             # [R, 3] CIELab
    sigma_scene: float              # echelle de bruit mediane de la scene
    sigma_diff_rel: float           # bruit diffus relatif (Oren-Nayar / bruit capteur)
    gains_led: np.ndarray           # [M]
    region_map: np.ndarray          # [Hb, Wb] int32 (-1 hors masque)
    mask_crop: np.ndarray           # [Hb, Wb] bool
    mask_full: np.ndarray           # [H, W] bool
    bbox: tuple[int, int, int, int]
    shape_full: tuple[int, int]
    micro_feat: np.ndarray | None = None  # [R, D] L2-normalise optionnel (DINOv2-DoRA + WPHC)
    meta: dict[str, Any] = field(default_factory=dict)


def _load_calibration_sphere_views(
    sphere_kind: str,
    *,
    n_views: int = 4,
    downsample: int = 8,
    light_model: str = "anisotropic",
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    """Lit une sphere de calibration MARTINE (`lambertian` ou `specular`) en d8 analytique (0 maillage, P8 strict)."""
    if sphere_kind not in ("lambertian", "specular"):
        raise ValueError(f"Sphere inconnue : {sphere_kind}")
    sdir = data_root() / "martine" / "calibration" / "spheres" / sphere_kind
    d1 = sdir / "d1"
    sjson_p = sdir / "sphere.json"
    sfm_p = d1 / "sfm.json"
    lights_p = data_root() / "martine" / "calibration" / "lights" / f"{light_model}.json"
    AUDIT_GUARD.check_path(sjson_p)
    AUDIT_GUARD.check_path(sfm_p)
    AUDIT_GUARD.check_path(lights_p)

    sinfo = json.loads(sjson_p.read_text(encoding="utf-8"))
    sfm = json.loads(sfm_p.read_text(encoding="utf-8"))
    leds = sorted(json.loads(lights_p.read_text(encoding="utf-8"))["leds"], key=lambda d: int(d["index"]))
    n_leds = len(leds)
    led_pos = np.array([d["position"] for d in leds], dtype=np.float64)
    led_axis = np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64)
    led_mu = np.array([d.get("mu", 0.0) for d in leds], dtype=np.float64)
    led_i0 = np.array([d["I0"] for d in leds], dtype=np.float64)

    radius_mm = 0.5 * float(sinfo["nominal_diameter_mm"])
    scale_mm = radius_mm / float(sinfo["radius"])
    centre_world = np.array(sinfo["centre"], dtype=np.float64) * scale_mm

    transforms = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    views_by_idx: dict[int, dict[str, Any]] = {}
    for v in sfm["views"]:
        m = re.search(r"view_(\d+)|pose_(\d+)", v["path"])
        if m is not None:
            k = int(m.group(1) or m.group(2))
            views_by_idx[k] = v
    all_keys = sorted(views_by_idx)
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == views_by_idx[all_keys[0]]["intrinsicId"])
    w_full, h_full = int(intr["width"]), int(intr["height"])
    f_full = float(intr["focalLength"]) * w_full / float(intr["sensorWidth"])
    cx_full = w_full / 2.0 + float(intr["principalPoint"][0])
    cy_full = h_full / 2.0 + float(intr["principalPoint"][1])

    # Sous-echantillonnage propre d1 -> d8
    ds = int(downsample)
    w_s, h_s = w_full // ds, h_full // ds
    f_s, cx_s, cy_s = f_full / ds, cx_full / ds, cy_full / ds

    # Selection deterministe de `n_views` vues reparties uniformement
    sel_indices = [all_keys[int(i * len(all_keys) / max(n_views, 1))] for i in range(min(n_views, len(all_keys)))]

    # Geometrie de la vue cible 0 (intersection rayon-sphere analytique exacte dans le repere monde!)
    def _cam_rc(vk: int) -> tuple[np.ndarray, np.ndarray]:
        tr = transforms[views_by_idx[vk]["poseId"]]
        R = np.array(tr["rotation"], dtype=np.float64).reshape(3, 3)
        C = np.array(tr["center"], dtype=np.float64) * scale_mm
        return R, C

    def _mask_view(vk: int) -> np.ndarray:
        for pat in (f"view_{vk:02d}.png", f"pose_{vk:02d}.png"):
            p = d1 / "masks" / pat
            if p.exists():
                AUDIT_GUARD.check_path(p)
                im = Image.open(p).convert("L").resize((w_s, h_s), Image.Resampling.NEAREST)
                return np.asarray(im) > 127
        raise FileNotFoundError(f"Masque introuvable pour sphere {sphere_kind} vue {vk}")

    def _img_folder(vk: int) -> Path:
        for pat in (f"view_{vk:02d}", f"pose_{vk:02d}"):
            p = d1 / "images" / pat
            if p.exists():
                return p
        raise FileNotFoundError(f"Images introuvables pour sphere {sphere_kind} vue {vk}")

    def _dark_view(vk: int) -> np.ndarray:
        for pat in (f"view_{vk:02d}.exr", f"pose_{vk:02d}.exr"):
            p = d1 / "dark" / pat
            if p.exists():
                raw = read_exr(p)
                return raw[: h_s * ds, : w_s * ds].reshape(h_s, ds, w_s, ds, 3).mean(axis=(1, 3))
        return np.zeros((h_s, w_s, 3), dtype=np.float32)

    v0 = sel_indices[0]
    R0, C0 = _cam_rc(v0)
    mask0 = _mask_view(v0)
    vy, vx = np.nonzero(mask0)
    y0, y1 = int(vy.min()), int(vy.max()) + 1
    x0, x1 = int(vx.min()), int(vx.max()) + 1

    # Intersection analytique rayon-sphere pour les pixels du masque de vue 0
    d_loc = np.stack([(vx - cx_s) / f_s, (vy - cy_s) / f_s, np.ones(len(vx))], axis=1)
    dirs = normalize_rows(d_loc @ R0.T)
    oc = C0 - centre_world
    b = dirs @ oc
    c_val = float(np.dot(oc, oc) - radius_mm * radius_mm)
    disc = b * b - c_val
    hit = disc > 0.0
    t_hit = -b[hit] - np.sqrt(disc[hit])
    ok_hit = t_hit > 0.0
    idx_h = np.flatnonzero(hit)[ok_hit]
    pts = C0[None, :] + t_hit[ok_hit, None] * dirs[idx_h]
    normals = normalize_rows(pts - centre_world[None, :])
    # Retirer l'extreme bord rasant (erode rayon de 2 % ou nv >= 0.30) ou le rayon ajuste a 3 px d'incertitude
    nv0 = (normals * (-dirs[idx_h])).sum(axis=1)
    keep = nv0 >= 0.32
    idx_h = idx_h[keep]
    pts = pts[keep]
    normals = normals[keep]

    fy, fx = vy[idx_h], vx[idx_h]
    hy, hx = fy - y0, fx - x0
    pas_mm = float(np.median(np.linalg.norm(C0 - pts, axis=1)) / f_s)

    geom0 = {
        "pose": v0,
        "shape_full": (h_s, w_s),
        "bbox": (y0, y1, x0, x1),
        "mask_full": mask0,
        "mask": mask0[y0:y1, x0:x1],
        "hit_y": hy.astype(np.int32),
        "hit_x": hx.astype(np.int32),
        "full_y": fy.astype(np.int32),
        "full_x": fx.astype(np.int32),
        "points": pts,
        "normals_macro": normals,
        "normals_geo": normals,
        "pas_mm": pas_mm,
    }

    obs_list: list[dict[str, Any]] = []
    for vk in sel_indices:
        Rk, Ck = _cam_rc(vk)
        pc = (pts - Ck) @ Rk
        z = pc[:, 2]
        u = f_s * pc[:, 0] / np.maximum(z, 1e-6) + cx_s
        v = f_s * pc[:, 1] / np.maximum(z, 1e-6) + cy_s
        to_cam = normalize_rows(Ck - pts)
        nv = (normals * to_cam).sum(axis=1)
        mk = _mask_view(vk)
        vis = (z > 1.0) & (nv >= 0.30) & (u >= 0) & (u < w_s - 1) & (v >= 0) & (v < h_s - 1)
        if vis.any():
            vi = np.rint(v[vis]).astype(np.int32)
            ui = np.rint(u[vis]).astype(np.int32)
            vis[vis] = mk[vi, ui]
        idx_v = np.flatnonzero(vis)
        if len(idx_v) == 0:
            continue

        pv = pts[idx_v]
        nv_v = normals[idx_v]
        tv_v = to_cam[idx_v]
        yy_v = np.rint(v[idx_v]).astype(np.int32)
        xx_v = np.rint(u[idx_v]).astype(np.int32)

        sources = Ck + led_pos @ Rk.T
        axes = led_axis @ Rk.T
        l_vec = sources[None, :, :] - pv[:, None, :]
        d = np.linalg.norm(l_vec, axis=-1)
        l_dir = l_vec / np.maximum(d[..., None], 1e-12)
        cos_beam = np.clip(-(l_dir * axes[None, :, :]).sum(axis=-1), 0.0, None)
        E = (led_i0[None, :] * (cos_beam ** led_mu[None, :])) / np.maximum(d * d, 1e-6)
        nl = (l_dir * nv_v[:, None, :]).sum(axis=-1)
        h_vec = normalize_rows(l_dir + tv_v[:, None, :])
        th = np.degrees(np.arccos(np.clip((h_vec * nv_v[:, None, :]).sum(axis=-1), -1.0, 1.0)))

        flags = np.zeros((len(idx_v), n_leds), dtype=np.uint8)
        flags[nl <= 0.0] |= FLAG_NL_NEG

        img_dir = _img_folder(vk)
        by0, by1 = int(yy_v.min()), int(yy_v.max()) + 1
        bx0, bx1 = int(xx_v.min()), int(xx_v.max()) + 1
        dy_v = yy_v - by0
        dx_v = xx_v - bx0
        bh, bw = by1 - by0, bx1 - bx0

        # Lire dark uniquement dans la boite englobante de la sphere (15x plus rapide en RAM/CPU)
        dark_crop = np.zeros((bh, bw, 3), dtype=np.float32)
        for pat in (f"view_{vk:02d}.exr", f"pose_{vk:02d}.exr"):
            dp = d1 / "dark" / pat
            if dp.exists():
                raw_d = read_exr(dp)[by0 * ds : by1 * ds, bx0 * ds : bx1 * ds]
                dark_crop = raw_d.reshape(bh, ds, bw, ds, 3).mean(axis=(1, 3)).astype(np.float32)
                break
        dark = dark_crop[dy_v, dx_v]

        def _read_ds(li: int) -> tuple[np.ndarray, np.ndarray]:
            raw = read_exr(img_dir / f"lighting_{li:02d}.exr")
            sub = raw[by0 * ds : by1 * ds, bx0 * ds : bx1 * ds].reshape(bh, ds, bw, ds, 3)
            px = sub.mean(axis=(1, 3))[dy_v, dx_v]
            sat = sub.max(axis=(1, 3, 4))[dy_v, dx_v] >= 0.90
            return (px - dark).astype(np.float32), sat

        rvb = np.empty((len(idx_v), n_leds, 3), dtype=np.float32)
        with ThreadPoolExecutor(max_workers=4) as pool:
            for li, (px, sat) in enumerate(pool.map(_read_ds, range(n_leds))):
                rvb[:, li, :] = px
                flags[sat, li] |= FLAG_SATURATED

        obs_list.append({
            "pose": int(vk),
            "idx": idx_v.astype(np.int32),
            "n_leds": n_leds,
            "rvb": rvb,
            "E": E.astype(np.float32),
            "nl": nl.astype(np.float32),
            "nv": (nv_v * tv_v).sum(axis=1).astype(np.float32),
            "theta_h": th.astype(np.float32),
            "flags": flags,
        })

    return geom0, obs_list, n_leds


def calibrate_device_scale_from_spheres(n_views: int = 4) -> dict[str, Any]:
    """Calibre dynamiquement `scale_rgb` (echelle physique + balance blanche LED) sur les 2 spheres MARTINE (P8)."""
    with AUDIT_GUARD:
        g_lam, obs_lam, n_leds = _load_calibration_sphere_views("lambertian", n_views=n_views)
        g_spec, obs_spec, _ = _load_calibration_sphere_views("specular", n_views=n_views)

        gains_lam = calibrate_led_gains(obs_lam, n_leds)
        # 1. Albedo median de la sphere mate (normalise pour R ~ 0.75, P8)
        rho_samples = []
        bad_bits = FLAG_SHADOW | FLAG_NL_NEG | FLAG_SATURATED | FLAG_LED_EXCLUDED | FLAG_TURNTABLE_SHADOW
        for ob in obs_lam:
            rvb = ob["rvb"].astype(np.float64) / gains_lam[None, :, None]
            E, nl, th, fl = ob["E"], ob["nl"], ob["theta_h"], ob["flags"]
            ok = ((fl & bad_bits) == 0) & (nl >= 0.30) & (th >= 25.0) & (E > 1e-12)
            if ok.any():
                ii, jj = np.nonzero(ok)
                rho_samples.append(rvb[ii, jj] / (E[ii, jj, None] * nl[ii, jj, None]))
        rho_med = np.median(np.vstack(rho_samples), axis=0)  # [3]

        # 2. Couleur des reflets dielectriques sur la sphere brillante (non satures, exces > 2 * diffus)
        gains_spec = calibrate_led_gains(obs_spec, n_leds)
        spec_rgb_sum = np.zeros(3, dtype=np.float64)
        n_peaks = 0
        for ob in obs_spec:
            rvb = ob["rvb"].astype(np.float64) / gains_spec[None, :, None]
            E, nl, th, fl = ob["E"], ob["nl"], ob["theta_h"], ob["flags"]
            ok_ns = ((fl & bad_bits) == 0) & (nl >= 0.25) & (E > 1e-12)
            off = ok_ns & (th >= 25.0)
            y_e = np.where(ok_ns[..., None], rvb / np.maximum(E[..., None], 1e-12), np.nan)
            ratio = np.where(off[..., None], y_e / np.maximum(nl[..., None], 1e-6), np.nan)
            has_off = off.sum(axis=1) >= 4
            if not has_off.any():
                continue
            rho_p = np.zeros((len(rvb), 3), dtype=np.float64)
            rho_p[has_off] = np.nanmedian(ratio[has_off], axis=1)
            ex = np.nan_to_num(y_e, nan=0.0) - rho_p[:, None, :] * nl[..., None]
            peak = ok_ns & has_off[:, None] & (th < 15.0) & (ex.mean(axis=-1) > 2.0 * (rho_p.mean(axis=1)[:, None] * nl)) & (ex > 0).all(axis=-1)
            if peak.any():
                spec_rgb_sum += ex[peak].sum(axis=0)
                n_peaks += int(peak.sum())

        if n_peaks >= 20 and (spec_rgb_sum > 0).all():
            led_color = spec_rgb_sum / spec_rgb_sum.mean()
        else:
            led_color = np.ones(3, dtype=np.float64)

        scale_r = 0.75 / max(float(rho_med[0] * math.pi), 1e-6)
        # Normalisation pour qu'un reflet dielectrique devienne achromatique [1, 1, 1]
        scale_rgb = scale_r * (led_color[0] / np.maximum(led_color, 1e-6))
        v_open = AUDIT_GUARD.verite_open_count

    return {
        "scale_rgb": [float(x) for x in scale_rgb],
        "led_color": [float(x) for x in led_color],
        "n_peaks_specular_sphere": int(n_peaks),
        "verite_open_count": int(v_open),
        "lam_data": (g_lam, obs_lam, n_leds),
        "spec_data": (g_spec, obs_spec, n_leds),
    }


def _apply_true_diffuse_recoloration(
    obs_list: list[dict[str, Any]],
    points: np.ndarray,
    gains: np.ndarray,
    seed: int = 2026,
) -> list[dict[str, Any]]:
    """Recoloration diffuse authentique sur les images brutes `rvb` AVANT extraction (controle P1 sur `s03`).

    1. Permute les canaux RVB de la composante diffuse (R->G->B->R) ET applique un motif spatial bicolore
       fort (facteur 0.45..1.65 par canal sur 3 bandes aleatoires dans le repere 3D de l'objet) UNIQUEMENT sur
       la composante diffuse `rho_diff * E * nl`, en laissant 100 % intact l'exces speculaire physique !
    2. Permet de verifier que la segmentation est strictement invariante a une recoloration diffuse arbitraire
       (`|Delta ARI| <= 0.02`, `K = 3/3` sur `s03_croisement`) sans jamais lire `verite/`.
    """
    rng = np.random.default_rng(seed)
    axis = rng.normal(size=3)
    axis /= max(float(np.linalg.norm(axis)), 1e-9)
    proj = points @ axis
    q33, q66 = np.quantile(proj, [0.33, 0.66])
    zone = np.where(proj < q33, 0, np.where(proj < q66, 1, 2))
    # 3 teintes diffuses tres contrastees (rouge chaud, cyan froid, vert vif) independantes de la verite terrain !
    tints = np.array([
        [1.55, 0.45, 0.50],
        [0.45, 1.35, 1.55],
        [0.55, 1.50, 0.45],
    ], dtype=np.float64)
    mult_pt = tints[zone]  # [N_pts, 3]

    bad_bits = FLAG_SHADOW | FLAG_NL_NEG | FLAG_SATURATED | FLAG_LED_EXCLUDED | FLAG_TURNTABLE_SHADOW
    out_obs = []
    for ob in obs_list:
        ob_new = dict(ob)
        idx = ob["idx"]
        rvb = ob["rvb"].astype(np.float64)
        E = ob["E"].astype(np.float64)
        nl = ob["nl"].astype(np.float64)
        th = ob["theta_h"].astype(np.float64)
        fl = ob["flags"]
        g = gains[None, :, None]

        ok_ns = ((fl & bad_bits) == 0) & (nl >= 0.20) & (E > 1e-12)
        off = ok_ns & (th >= 25.0)
        y_e = np.where(ok_ns[..., None], (rvb / g) / np.maximum(E[..., None], 1e-12), np.nan)
        ratio = np.where(off[..., None], y_e / np.maximum(nl[..., None], 1e-6), np.nan)
        has_off = off.sum(axis=1) >= 3
        rho = np.zeros((len(idx), 3), dtype=np.float64)
        if has_off.any():
            rho[has_off] = np.nanmedian(ratio[has_off], axis=1)
        rho = np.maximum(np.nan_to_num(rho, nan=0.0), 0.0)

        # Nouvelle couleur diffuse : permutation cyclique + teinte spatiale mult_pt
        rho_recol = rho[:, [1, 2, 0]] * mult_pt[idx]
        diff_old = rho[:, None, :] * (E * nl)[..., None] * g
        diff_new = rho_recol[:, None, :] * (E * nl)[..., None] * g
        # Remplacer la composante diffuse tout en gardant l'exces speculaire identique !
        rvb_new = np.maximum(rvb - diff_old + diff_new, 0.0)
        # Garder les pics deja satures satures
        sat = (fl & FLAG_SATURATED) != 0
        rvb_new[sat] = rvb[sat]
        ob_new["rvb"] = rvb_new.astype(np.float32)
        out_obs.append(ob_new)
    return out_obs


def build_photometric_regions_from_obs(
    name: str,
    geom0: dict[str, Any],
    obs_list: list[dict[str, Any]],
    n_leds: int,
    *,
    scale_rgb: np.ndarray,
    mode_decoupage: str = "geo_albedo",
    region_mm: float = 2.0,
    seuil_diffus_deg: float = 25.0,
    seuil_nl: float = 0.22,
    seuil_nv: float = 0.18,
    micro_feat_hit: np.ndarray | None = None,
) -> PhotometricRegions:
    """Construit les statistiques suffisantes a 2 plis par region compacte 2 mm (strict P8)."""
    pts = geom0["points"]
    n_pts = len(pts)
    n_bins = len(THETA_H_BINS)
    bin_centers = np.array([0.5 * (lo + hi) for lo, hi in THETA_H_BINS], dtype=np.float64)
    scale_rgb = np.asarray(scale_rgb, dtype=np.float64)

    gains = calibrate_led_gains(obs_list, n_leds)

    # Accumulateurs par point et par pli (fold = (rank + led) % 2)
    taille = n_pts * 2 * n_bins
    sum_x = np.zeros((taille, 3), dtype=np.float64)
    sum_x2 = np.zeros(taille, dtype=np.float64)
    cnt_ns = np.zeros(taille, dtype=np.int64)
    cnt_sat = np.zeros(taille, dtype=np.int64)
    cnt_tot = np.zeros(taille, dtype=np.int64)

    chi_sum = np.zeros((n_pts * 2, 2), dtype=np.float64)
    chi_w = np.zeros(n_pts * 2, dtype=np.float64)
    rho_sum = np.zeros((n_pts, 3), dtype=np.float64)
    rho_w = np.zeros(n_pts, dtype=np.float64)
    diff_res_samples: list[np.ndarray] = []

    bad_no_sat = FLAG_SHADOW | FLAG_NL_NEG | FLAG_LED_EXCLUDED | FLAG_TURNTABLE_SHADOW
    led_ids = np.arange(n_leds, dtype=np.int64)

    for rank, ob in enumerate(obs_list):
        idx = np.asarray(ob["idx"], dtype=np.int64)
        if len(idx) == 0:
            continue
        rvb = np.asarray(ob["rvb"], dtype=np.float64) / gains[None, :, None]
        E = np.asarray(ob["E"], dtype=np.float64)
        nl = np.asarray(ob["nl"], dtype=np.float64)
        nv = np.asarray(ob["nv"], dtype=np.float64)
        th = np.asarray(ob["theta_h"], dtype=np.float64)
        fl = np.asarray(ob["flags"], dtype=np.uint8)

        ok_geom = ((fl & bad_no_sat) == 0) & (nl >= seuil_nl) & (nv[:, None] >= seuil_nv) & (E > 1e-12) & np.isfinite(rvb).all(axis=-1)
        sat = (fl & FLAG_SATURATED) != 0
        ok_ns = ok_geom & ~sat

        bin_idx = np.full(th.shape, -1, dtype=np.int64)
        for b, (lo, hi) in enumerate(THETA_H_BINS):
            bin_idx[(th >= lo) & (th < hi)] = b

        fold = (rank + led_ids) % 2
        E_safe = np.maximum(E, 1e-12)
        y_e = (rvb / E_safe[..., None]) * scale_rgb[None, None, :]
        ratio = y_e / np.maximum(nl[..., None], 1e-6)

        off = ok_ns & (th >= seuil_diffus_deg)
        # Repli >= 15 deg uniquement pour les pixels purement frontaux ayant < 4 LED au-dela de 25 deg
        few_off = off.sum(axis=1) < 4
        if few_off.any():
            off[few_off] = ok_ns[few_off] & (th[few_off] >= 15.0)

        has_all = off.sum(axis=1) >= 4
        rho_all = np.full((len(idx), 3), np.nan, dtype=np.float64)
        if has_all.any():
            rho_all[has_all] = np.nanmedian(np.where(off[has_all][..., None], ratio[has_all], np.nan), axis=1)
        rho_ok_all = has_all & np.isfinite(rho_all).all(axis=1)
        rho_all = np.where(rho_ok_all[:, None], np.maximum(rho_all, 0.0), np.nan)

        if rho_ok_all.any():
            n_off = off.sum(axis=1)
            rho_sum[idx[rho_ok_all]] += rho_all[rho_ok_all] * n_off[rho_ok_all, None]
            rho_w[idx[rho_ok_all]] += n_off[rho_ok_all]

            # Echantillon de residu diffus relatif (pour calibrer le plancher Oren-Nayar / bruit)
            m_res = off & rho_ok_all[:, None]
            if m_res.any():
                rg = np.maximum(rho_all.mean(axis=1), 1e-3)
                rel = np.abs(ratio.mean(axis=-1) - rho_all.mean(axis=1)[:, None]) / rg[:, None]
                vals = rel[m_res]
                diff_res_samples.append(vals[:: max(1, len(vals) // 50_000)])

        # Comptage total geometrique (denominateur coherent de sat_rate)
        ig, jg = np.nonzero(ok_geom & (bin_idx >= 0))
        if len(ig):
            flat_g = (idx[ig] * 2 + fold[jg]) * n_bins + bin_idx[ig, jg]
            cnt_tot += np.bincount(flat_g, minlength=taille).astype(np.int64)
            s_g = sat[ig, jg]
            if s_g.any():
                cnt_sat += np.bincount(flat_g[s_g], minlength=taille).astype(np.int64)

        # Estimation strictement disjointe de rho_f par pli (f = 0, 1) -> zero fuite inter-plis !
        for f in (0, 1):
            mf = fold[None, :] == f
            off_f = off & mf
            has_f = off_f.sum(axis=1) >= 2
            if not has_f.any():
                continue
            rho_f = np.full((len(idx), 3), np.nan, dtype=np.float64)
            rho_f[has_f] = np.nanmedian(np.where(off_f[has_f][..., None], ratio[has_f], np.nan), axis=1)
            rok = has_f & np.isfinite(rho_f).all(axis=1)
            rho_f = np.where(rok[:, None], np.maximum(rho_f, 0.0), 0.0)

            # Exces speculaire geometrique (y/E - rho*nl)*nv
            x_spec = (y_e - rho_f[:, None, :] * nl[..., None]) * nv[:, None, None]
            # Rejet des ombres implicites non modelisees (rvb << diffus predit)
            pred_d = rho_f.mean(axis=1)[:, None] * nl
            lum_ye = y_e.mean(axis=-1)
            imp_sh = (pred_d > 0.02) & (lum_ye < 0.15 * pred_d)

            m_ex = ok_ns & ~imp_sh & mf & rok[:, None] & (bin_idx >= 0) & np.isfinite(x_spec).all(axis=-1)
            io, jo = np.nonzero(m_ex)
            if len(io):
                flat = (idx[io] * 2 + f) * n_bins + bin_idx[io, jo]
                cnt_ns += np.bincount(flat, minlength=taille).astype(np.int64)
                xv = x_spec[io, jo]
                for c in range(3):
                    sum_x[:, c] += np.bincount(flat, weights=xv[:, c], minlength=taille)
                sum_x2 += np.bincount(flat, weights=(xv.mean(axis=-1) ** 2), minlength=taille)

            # Q14 Log-chromaticite speculaire : plancher scalaire strict anti-fuite diffuse (invariance recoloration P1!)
            rho_max = rho_f.max(axis=1)[:, None]
            floor_chi = np.maximum(0.025, 0.35 * (rho_max * nl * nv[:, None]))[..., None]
            m_chi = ok_ns & ~imp_sh & mf & rok[:, None] & (th < 15.0) & (x_spec > floor_chi).all(axis=-1)
            ic, jc = np.nonzero(m_chi)
            if len(ic):
                ex = x_spec[ic, jc]
                snr = np.clip((ex / np.maximum(floor_chi[ic, jc], 1e-6)).min(axis=1), 0.0, 15.0)
                w = snr * snr
                chi0 = np.log(ex[:, 0] / ex[:, 1])
                chi1 = np.log(ex[:, 2] / ex[:, 1])
                fc = idx[ic] * 2 + f
                chi_sum[:, 0] += np.bincount(fc, weights=w * chi0, minlength=n_pts * 2)
                chi_sum[:, 1] += np.bincount(fc, weights=w * chi1, minlength=n_pts * 2)
                chi_w += np.bincount(fc, weights=w, minlength=n_pts * 2)

    # Albedo diffus point par point -> Lab pour decoupage `geo_albedo` (P1)
    rho_pt = np.divide(rho_sum, np.maximum(rho_w[:, None], 1e-12), out=np.full((n_pts, 3), np.nan), where=rho_w[:, None] > 0)
    max_pt = np.where(np.isfinite(rho_pt).all(axis=1), rho_pt.max(axis=1), np.nan)
    scale_lab = float(np.nanquantile(max_pt, 0.98)) if np.isfinite(max_pt).any() else 1.0
    scale_lab = max(scale_lab, 1e-4)
    lab_pt = rgb_to_cielab(np.clip(rho_pt / scale_lab, 0.0, 1.0))

    # Decoupage en super-regions compactes 2 mm (`geo` ou `geo_albedo`)
    sx = sum_x.reshape(n_pts, 2, n_bins, 3)
    sx2 = sum_x2.reshape(n_pts, 2, n_bins)
    cn = cnt_ns.reshape(n_pts, 2, n_bins)
    cs = cnt_sat.reshape(n_pts, 2, n_bins)
    ct = cnt_tot.reshape(n_pts, 2, n_bins)

    extras = None
    if mode_decoupage == "geo_albedo":
        near = bin_centers < 15.0
        n_near = cn[:, :, near].sum(axis=(1, 2)).astype(np.float64)
        ex_near = sx[:, :, near, :].sum(axis=(1, 2, 3)) / 3.0
        spec_near = np.maximum(np.divide(ex_near, np.maximum(n_near, 1.0), out=np.zeros(n_pts), where=n_near > 0), 0.0)
        sat_near = cs[:, :, near].sum(axis=(1, 2)) / np.maximum(ct[:, :, near].sum(axis=(1, 2)), 1)
        sp_sig = np.log1p(spec_near * 15.0) + 1.5 * sat_near
        extras = np.hstack([np.nan_to_num(lab_pt / 15.0, nan=0.0), sp_sig[:, None]])
    elif mode_decoupage != "geo":
        raise ValueError(f"mode_decoupage inconnu : {mode_decoupage}")

    reg = build_compact_regions(
        geom0,
        region_mm=region_mm,
        extra_features_hit=extras,
        extra_weight=0.75 if extras is not None else 0.0,
        min_px=5,
    )
    n_reg = reg["n_regions"]
    comp = reg["comp_hit"]
    S = csr_matrix((np.ones(n_pts, dtype=np.float64), (comp, np.arange(n_pts))), shape=(n_reg, n_pts))

    def _agg(arr: np.ndarray) -> np.ndarray:
        flat = np.asarray(arr, dtype=np.float64).reshape(n_pts, -1)
        return np.asarray(S @ flat).reshape((n_reg, *arr.shape[1:]))

    sx_r = _agg(sx)
    sx2_r = _agg(sx2)
    cn_r = _agg(cn)
    cs_r = _agg(cs)
    ct_r = _agg(ct)

    spec_mean = np.divide(sx_r, np.maximum(cn_r[..., None], 1.0), out=np.full_like(sx_r, np.nan), where=cn_r[..., None] > 0)
    lum_mean = np.nan_to_num(spec_mean.mean(axis=-1), nan=0.0)
    # Variance intra-region par pli et tranche
    var_raw = np.divide(sx2_r, np.maximum(cn_r, 1.0), out=np.zeros_like(sx2_r), where=cn_r > 0) - lum_mean ** 2
    spec_var = np.maximum(var_raw, 0.0)
    sat_rate = np.divide(cs_r, np.maximum(ct_r, 1.0))

    # Estimation empirique de l'echelle de bruit de scene a partir de l'ecart entre les 2 plis disjoints !
    both_f = (cn_r[:, 0, :] >= 3) & (cn_r[:, 1, :] >= 3)
    if both_f.any():
        d_fold = np.abs(spec_mean[:, 0, :, :].mean(axis=-1) - spec_mean[:, 1, :, :].mean(axis=-1))
        n_eff = (cn_r[:, 0, :] * cn_r[:, 1, :]) / np.maximum(cn_r[:, 0, :] + cn_r[:, 1, :], 1.0)
        # Normaliser par sqrt(n_eff) -> echelle sigma par observation
        sig_obs = d_fold[both_f] * np.sqrt(n_eff[both_f])
        sigma_scene = max(float(np.median(sig_obs)), 2e-3)
    else:
        sigma_scene = 1e-2

    sigma_diff_rel = float(1.4826 * np.median(np.concatenate(diff_res_samples))) if diff_res_samples else 0.03

    # Chromaticite Q14 par region et pli
    chi_s_r = _agg(chi_sum.reshape(n_pts, 2, 2))
    chi_w_r = _agg(chi_w.reshape(n_pts, 2))
    chi_spec = np.divide(chi_s_r, np.maximum(chi_w_r[..., None], 1e-12), out=np.full_like(chi_s_r, np.nan), where=chi_w_r[..., None] > 0)

    # Albedo diffus par region
    rw_r = _agg(rho_w)
    rs_r = _agg(rho_sum)
    rho_reg = np.divide(rs_r, np.maximum(rw_r[:, None], 1e-12), out=np.full((n_reg, 3), np.nan), where=rw_r[:, None] > 0)
    rho_lab = rgb_to_cielab(np.clip(rho_reg / scale_lab, 0.0, 1.0))

    micro_reg = None
    if micro_feat_hit is not None and len(micro_feat_hit) == n_pts:
        cnt_hit = np.maximum(np.asarray(S.sum(axis=1)).ravel(), 1.0)
        micro_reg = l2_normalize_rows(np.asarray(S @ micro_feat_hit.astype(np.float64)) / cnt_hit[:, None]).astype(np.float32)

    return PhotometricRegions(
        name=name,
        n_regions=n_reg,
        n_bins=n_bins,
        bin_centers_deg=bin_centers,
        areas=reg["areas_full"].astype(np.float64),
        centers_3d=reg["centers_3d"].astype(np.float64),
        normals_reg=reg["normals_reg"].astype(np.float64),
        edges=reg["rag_edges"].astype(np.int32),
        edge_lengths=reg["rag_lengths"].astype(np.float64),
        spec_mean=spec_mean,
        spec_var=spec_var,
        spec_cnt=np.rint(cn_r).astype(np.int32),
        sat_cnt=np.rint(cs_r).astype(np.int32),
        tot_cnt=np.rint(ct_r).astype(np.int32),
        sat_rate=sat_rate,
        chi_spec=chi_spec,
        chi_w=chi_w_r,
        rho_rgb=rho_reg,
        rho_lab=rho_lab,
        sigma_scene=sigma_scene,
        sigma_diff_rel=sigma_diff_rel,
        gains_led=gains,
        region_map=reg["region_map"],
        mask_crop=geom0["mask"],
        mask_full=geom0["mask_full"],
        bbox=geom0["bbox"],
        shape_full=geom0["shape_full"],
        micro_feat=micro_reg,
        meta={"mode_decoupage": mode_decoupage, "n_views": len(obs_list), "n_leds": n_leds, "pas_mm": geom0["pas_mm"]},
    )


def extract_scene_photometric_regions(
    dataset: str,
    name: str,
    tier: str = "d8",
    *,
    n_views: int = 8,
    target_pose: int = 0,
    scale_rgb: np.ndarray | None = None,
    modes: tuple[str, ...] = ("geo", "geo_albedo"),
    recolor_diffuse: bool = False,
    recolor_seed: int = 2026,
) -> dict[str, PhotometricRegions]:
    """Charge une scene, streame V vues sous `AUDIT_GUARD`, et construit les `PhotometricRegions`."""
    assert_scene_allowed(name)
    t0 = time.perf_counter()
    scale = np.ones(3, dtype=np.float64) if scale_rgb is None else np.asarray(scale_rgb, dtype=np.float64)

    with AUDIT_GUARD:
        scene = load_scene(name=name, dataset=dataset, tier=tier, load_mesh=True)
        poses = select_farthest_poses(scene.C, target_pose=target_pose, n_views=n_views)
        g0 = raycast_view_pixels(scene, poses[0], macro_sigma_mm=1.2, fine_sigma_mm=0.25)

        obs_list: list[dict[str, Any]] = []
        for rank, pk in enumerate(poses):
            if rank == 0:
                ob = measure_view_streaming(scene, pk, g0, normal_key="normals_fine")
                ob["idx"] = np.arange(len(g0["points"]), dtype=np.int32)
                obs_list.append(ob)
            else:
                mk = scene.mask(pk)
                vy, vx = np.nonzero(mk)
                bbox_k = (int(vy.min()), int(vy.max()) + 1, int(vx.min()), int(vx.max()) + 1)
                vis, py, px, _ = project_view_onto_target(
                    scene, pk, g0["points"], g0["normals_fine"], g0["normals_geo"], mk[bbox_k[0]:bbox_k[1], bbox_k[2]:bbox_k[3]], bbox_k
                )
                idx_v = np.flatnonzero(vis)
                if len(idx_v) == 0:
                    continue
                sub_g = {
                    "points": g0["points"][idx_v],
                    "normals_fine": g0["normals_fine"][idx_v],
                    "normals_geo": g0["normals_geo"][idx_v],
                    "full_y": np.clip(np.rint(py + bbox_k[0]).astype(np.int32), 0, scene.height - 1),
                    "full_x": np.clip(np.rint(px + bbox_k[2]).astype(np.int32), 0, scene.width - 1),
                }
                ob = measure_view_streaming(scene, pk, sub_g, normal_key="normals_fine")
                ob["idx"] = idx_v.astype(np.int32)
                obs_list.append(ob)

        if recolor_diffuse:
            gains_pre = calibrate_led_gains(obs_list, scene.n_leds)
            obs_list = _apply_true_diffuse_recoloration(obs_list, g0["points"], gains_pre, seed=recolor_seed)

        n_leds = scene.n_leds
        del scene
        gc.collect()

        out: dict[str, PhotometricRegions] = {}
        for mode in modes:
            out[mode] = build_photometric_regions_from_obs(
                name=name,
                geom0=g0,
                obs_list=obs_list,
                n_leds=n_leds,
                scale_rgb=scale,
                mode_decoupage=mode,
            )
            out[mode].meta["duration_s"] = round(time.perf_counter() - t0, 2)
            out[mode].meta["verite_open_count"] = AUDIT_GUARD.verite_open_count
            out[mode].meta["recolor_diffuse"] = bool(recolor_diffuse)

        del obs_list
        gc.collect()

    return out

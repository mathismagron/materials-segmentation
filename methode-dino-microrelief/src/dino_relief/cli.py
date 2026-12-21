"""CLI reproductible pour Phase 1 (extraction F1-4, generation de temoins nuls externes, evaluation zero-shot)."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage
from scipy.sparse import csr_matrix

from dino_relief.clustering import (
    calibrate_clustering_from_nulls,
    cluster_regions_calibrated,
    l2_normalize_rows,
    measure_null_macro_separation,
)
from dino_relief.eval_metrics import load_ground_truth_pose, score_segmentation
from dino_relief.f14_microslope import (
    calibrate_led_gains,
    compute_multiscale_micro_descriptors,
    extract_f14_view,
)
from dino_relief.guard import AUDIT_GUARD, assert_scene_allowed
from dino_relief.regions import build_compact_regions, extract_scene_f14_pack
from dino_relief.wphc import extract_wphc_descriptors


def _ggx_spec(nh: np.ndarray, rough: float, f0: float = 0.04) -> np.ndarray:
    a = max(rough * rough, 1e-4)
    a2 = a * a
    nh2 = np.clip(nh, 0.0, 1.0) ** 2
    denom = np.pi * (nh2 * (a2 - 1.0) + 1.0) ** 2
    return f0 * a2 / np.maximum(denom, 1e-9)


def generate_external_null_pack(
    kind: str,
    out_path: Path,
    *,
    radius_mm: float = 35.0,
    pas_mm: float = 0.25,
    n_leds: int = 24,
    seed: int = 101,
) -> dict[str, Any]:
    """Genere un objet homogene courbe externe (HORS `banc-synthese/`) pour calibrer le seuil nul de K.

    Types :
    - `null_flat_glossy_print` : hemisphere brillant (r=0.14) a damier colore 10:1 + 5 deg d'erreur normale + 15 % gains LED.
    - `null_uniform_weave` : hemisphere courbe couvert d'une trame tissee uniforme 12 deg (periode 1.4 mm) + 15 % gains LED.
    """
    rng = np.random.default_rng(seed)
    size = int(round(2.0 * radius_mm / pas_mm)) + 24
    yy, xx = np.mgrid[0:size, 0:size]
    x_mm = (xx - size / 2.0) * pas_mm
    y_mm = (yy - size / 2.0) * pas_mm
    r2 = x_mm * x_mm + y_mm * y_mm
    # Calotte spherique (evite l'incidence rasante extreme > 68 deg)
    r_max = radius_mm * math.sin(math.radians(68.0))
    mask = r2 <= (r_max * r_max)
    z_mm = np.sqrt(np.maximum(radius_mm * radius_mm - np.where(mask, r2, 0.0), 0.0))

    hy, hx = np.nonzero(mask)
    pts = np.stack([x_mm[hy, hx], y_mm[hy, hx], z_mm[hy, hx]], axis=1)
    n_sphere = pts / np.maximum(np.linalg.norm(pts, axis=1, keepdims=True), 1e-12)

    # Erreur lisse de normale maillage (3 a 5 deg) pour le cas reel
    rot_err = math.radians(4.0)
    R_err = np.array([
        [math.cos(rot_err), 0.0, math.sin(rot_err)],
        [0.0, 1.0, 0.0],
        [-math.sin(rot_err), 0.0, math.cos(rot_err)],
    ])
    n_mesh = (n_sphere @ R_err.T)
    n_mesh /= np.linalg.norm(n_mesh, axis=1, keepdims=True)

    # Tangentes sur la sphere pour appliquer le relief 2.5D
    ex = np.array([1.0, 0.0, 0.0])
    t1 = ex[None, :] - (n_sphere @ ex)[:, None] * n_sphere
    t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1e-12)
    t2 = np.cross(n_sphere, t1)

    if kind == "null_flat_glossy_print":
        checker = ((hx // 14 + hy // 14) % 2) == 0
        rho_true = np.where(checker, 0.85, 0.09)
        n_true = n_sphere.copy()
        rough = 0.14
        f0 = 0.05
    elif kind == "null_uniform_weave":
        rho_true = np.full(len(pts), 0.72, dtype=np.float64)
        amp = math.tan(math.radians(12.0))
        k = 2.0 * math.pi / 1.4
        gx = amp * np.cos(k * pts[:, 0]) * np.sin(k * pts[:, 1])
        gy = amp * np.sin(k * pts[:, 0]) * np.cos(k * pts[:, 1])
        n_true = n_sphere - gx[:, None] * t1 - gy[:, None] * t2
        n_true /= np.linalg.norm(n_true, axis=1, keepdims=True)
        rough = 0.65
        f0 = 0.03
    elif kind == "null_bicolor_curved_weave":
        # Temoin nul P1 realiste (HORS banc-synthese) : UN seul tissu tisse courbe avec impression bicolore 10:1,
        # amortissement multi-rebonds 1,9x sur le blanc, et rotation continue de trame sur surface courbee -> K = 1 !
        checker = ((hx // 22 + hy // 22) % 2) == 0
        rho_true = np.where(checker, 0.80, 0.08)
        # Amortissement multi-rebonds physique ~1,9x entre tissu blanc et tissu noir identique
        damp = np.where(checker, 1.0 / 1.9, 1.0)
        amp = math.tan(math.radians(14.0)) * damp
        k = 2.0 * math.pi / 1.35
        ang = 0.45 * math.pi * (pts[:, 0] / max(r_max, 1.0))
        ca, sa = np.cos(ang), np.sin(ang)
        u_rot = ca * pts[:, 0] + sa * pts[:, 1]
        v_rot = -sa * pts[:, 0] + ca * pts[:, 1]
        gx = amp * np.cos(k * u_rot) * np.sin(k * v_rot)
        gy = amp * np.sin(k * u_rot) * np.cos(k * v_rot)
        n_true = n_sphere - gx[:, None] * t1 - gy[:, None] * t2
        n_true /= np.linalg.norm(n_true, axis=1, keepdims=True)
        rough = 0.62
        f0 = 0.03
    else:
        raise ValueError(f"Type de temoin nul inconnu : {kind}")

    cam_pos = np.array([0.0, 0.0, 700.0])
    phis = np.linspace(0, 2 * math.pi, n_leds, endpoint=False) + rng.uniform(-0.05, 0.05, n_leds)
    thetas = np.radians(rng.choice([18.0, 32.0, 44.0], size=n_leds))
    led_dirs = np.stack([np.sin(thetas) * np.cos(phis), np.sin(thetas) * np.sin(phis), np.cos(thetas)], axis=1)
    led_pos = cam_pos[None, :] + 650.0 * (led_dirs - np.array([0.0, 0.0, 1.0])[None, :])
    true_gains = np.exp(rng.normal(0.0, 0.14, size=n_leds))
    true_gains /= np.exp(np.mean(np.log(true_gains)))

    v = cam_pos[None, :] - pts
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    l_vec = led_pos[None, :, :] - pts[:, None, :]
    d = np.linalg.norm(l_vec, axis=-1)
    l_dir = l_vec / d[..., None]
    E = 1.0e5 / (d * d)

    nl_true = np.clip((l_dir * n_true[:, None, :]).sum(axis=-1), 0.0, 1.0)
    nl_mesh = (l_dir * n_mesh[:, None, :]).sum(axis=-1)
    nv_mesh = (n_mesh * v).sum(axis=-1)
    h_vec = l_dir + v[:, None, :]
    h_vec /= np.linalg.norm(h_vec, axis=-1, keepdims=True)
    nh_true = np.clip((h_vec * n_true[:, None, :]).sum(axis=-1), 0.0, 1.0)
    nh_mesh = np.clip((h_vec * n_mesh[:, None, :]).sum(axis=-1), -1.0, 1.0)
    theta_h_mesh = np.degrees(np.arccos(nh_mesh))

    spec = _ggx_spec(nh_true, rough=rough, f0=f0) * nl_true
    lum = true_gains[None, :] * E * (rho_true[:, None] * nl_true + spec)
    # Bruit capteur realiste (~0.5 % shot + read)
    noise = rng.normal(0.0, 1.0, size=lum.shape) * np.sqrt(1e-8 + 2e-5 * np.maximum(lum, 0.0))
    lum = np.maximum(lum + noise, 0.0)
    rvb = np.repeat(lum[..., None], 3, axis=-1).astype(np.float32)

    geom = {
        "mask": mask,
        "hit_y": hy.astype(np.int32),
        "hit_x": hx.astype(np.int32),
        "points": pts,
        "normals_macro": n_mesh,
        "normals_geo": n_mesh,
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
        "R_cam": np.diag([1.0, -1.0, -1.0]),
    }

    with AUDIT_GUARD:
        gains = calibrate_led_gains([obs], n_leds)
        f14 = extract_f14_view(obs, geom, gains, sigma_mm=1.0)
        m_pad = f14["m_micro"].copy()
        if (~mask).any() and mask.any():
            nn_idx = ndimage.distance_transform_edt(~mask, return_indices=True)[1]
            for c in range(3):
                ch = m_pad[..., c]
                ch[~mask] = ch[nn_idx[0][~mask], nn_idx[1][~mask]]
                m_pad[..., c] = ch

        micro_desc_map = compute_multiscale_micro_descriptors(f14["g1"], f14["g2"], f14["s_shadow"], mask, pas_mm)
        micro_desc_hit = micro_desc_map[hy, hx]
        reg_geo = build_compact_regions(geom, region_mm=2.0, extra_features_hit=None)
        reg_micro = build_compact_regions(geom, region_mm=2.0, extra_features_hit=micro_desc_hit[:, :6], extra_weight=0.35)

        payload: dict[str, Any] = {
            "poses": np.array([0], dtype=np.int32),
            "gains": gains.astype(np.float32),
            "shape_full": np.array(mask.shape, dtype=np.int32),
            "bbox_0": np.array([0, size, 0, size], dtype=np.int32),
            "mask_full_0": mask.astype(np.uint8),
            "mask_0": mask.astype(np.uint8),
            "hit_y_0": hy.astype(np.int32),
            "hit_x_0": hx.astype(np.int32),
            "pas_mm_0": np.array(pas_mm, dtype=np.float32),
            "v0_pose": np.array(0, dtype=np.int32),
            "v0_bbox": np.array([0, size, 0, size], dtype=np.int32),
            "v0_mask": mask.astype(np.uint8),
            "v0_pas_mm": np.array(pas_mm, dtype=np.float32),
            "v0_g1": f14["g1"].astype(np.float16),
            "v0_g2": f14["g2"].astype(np.float16),
            "v0_shadow": f14["s_shadow"].astype(np.float16),
            "v0_m_micro_pad": np.clip(np.rint(m_pad * 255.0), 0, 255).astype(np.uint8),
            "v0_vis": np.ones(len(pts), dtype=np.uint8),
            "v0_py": hy.astype(np.float32),
            "v0_px": hx.astype(np.float32),
            "v0_pw": (np.clip(nv_mesh, 0.0, 1.0) ** 2).astype(np.float32),
        }
        for prefix, reg in (("geo", reg_geo), ("geomicro", reg_micro)):
            n_r = reg["n_regions"]
            S = csr_matrix(
                (np.ones(len(reg["comp_hit"])), (reg["comp_hit"], np.arange(len(reg["comp_hit"])))),
                shape=(n_r, len(reg["comp_hit"])),
            )
            cnt = np.maximum(np.asarray(S.sum(axis=1)).ravel(), 1.0)
            micro_reg = (S @ micro_desc_hit.astype(np.float64)) / cnt[:, None]
            payload[f"reg_{prefix}_n"] = np.array(n_r, dtype=np.int32)
            payload[f"reg_{prefix}_comp_hit"] = reg["comp_hit"]
            payload[f"reg_{prefix}_map"] = reg["region_map"]
            payload[f"reg_{prefix}_areas"] = reg["areas_full"]
            payload[f"reg_{prefix}_centers"] = reg["centers_3d"]
            payload[f"reg_{prefix}_normals"] = reg["normals_reg"]
            payload[f"reg_{prefix}_edges"] = reg["rag_edges"]
            payload[f"reg_{prefix}_edge_len"] = reg["rag_lengths"]
            payload[f"reg_{prefix}_micro_stats"] = micro_reg.astype(np.float32)

        verite_count = AUDIT_GUARD.verite_open_count

    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_path, **payload)
    g_rms = float(np.sqrt(np.mean(f14["g1"][mask] ** 2 + f14["g2"][mask] ** 2)))
    s_med = float(np.median(f14["s_shadow"][mask]))
    meta = {
        "kind": kind,
        "g_rms": round(g_rms, 5),
        "s_med": round(s_med, 5),
        "n_regions_geo": int(payload["reg_geo_n"]),
        "verite_open_count": int(verite_count),
    }
    print(f"[null] {kind}: g_rms={g_rms:.5f} s_med={s_med:.5f} regions={meta['n_regions_geo']}", flush=True)
    return meta


def extract_wphc_for_packs(
    packs_dir: Path,
    out_dir: Path,
    pack_names: list[str],
    *,
    max_views_eval: tuple[int, ...] = (1, 8),
) -> None:
    """Calcule les descripteurs WPHC invariants en rotation (0 param, sans couleur) par super-region."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with AUDIT_GUARD:
        for pname in pack_names:
            with np.load(packs_dir / f"{pname}.npz") as data:
                n_views_pack = int(len(data["poses"]))
                hy0 = data["hit_y_0"].astype(np.int64)
                hx0 = data["hit_x_0"].astype(np.int64)
                n_hit = len(hy0)
                reg_modes = {
                    rm: (int(data[f"reg_{rm}_n"]), data[f"reg_{rm}_comp_hit"].astype(np.int64))
                    for rm in ("geo", "geomicro")
                    if f"reg_{rm}_comp_hit" in data
                }
                view_maps = []
                for rank in range(n_views_pack):
                    g1 = data[f"v{rank}_g1"].astype(np.float32)
                    g2 = data[f"v{rank}_g2"].astype(np.float32)
                    sh = data[f"v{rank}_shadow"].astype(np.float32)
                    mk = data[f"v{rank}_mask"].astype(bool)
                    pas = float(data[f"v{rank}_pas_mm"])
                    wmap = extract_wphc_descriptors(g1, g2, sh, mk, pas)  # [H, W, D]
                    view_maps.append(wmap)

                c_dim = view_maps[0].shape[-1]
                out_arrays: dict[str, np.ndarray] = {}
                for v_lim in max_views_eval:
                    v_use = min(int(v_lim), n_views_pack)
                    f_sum = np.zeros((n_hit, c_dim), dtype=np.float64)
                    w_sum = np.zeros(n_hit, dtype=np.float64)
                    for rank in range(v_use):
                        wmap = view_maps[rank]
                        vis = data[f"v{rank}_vis"].astype(bool)
                        py = data[f"v{rank}_py"].astype(np.float32)
                        px = data[f"v{rank}_px"].astype(np.float32)
                        pw = data[f"v{rank}_pw"].astype(np.float32)
                        if rank == 0:
                            yi = np.clip(np.rint(py).astype(np.int64), 0, wmap.shape[0] - 1)
                            xi = np.clip(np.rint(px).astype(np.int64), 0, wmap.shape[1] - 1)
                            f_sum += wmap[yi, xi] * pw[:, None]
                            w_sum += pw
                        else:
                            idx_v = np.flatnonzero(vis)
                            if len(idx_v) == 0:
                                continue
                            yi = np.clip(np.rint(py).astype(np.int64), 0, wmap.shape[0] - 1)
                            xi = np.clip(np.rint(px).astype(np.int64), 0, wmap.shape[1] - 1)
                            f_sum[idx_v] += wmap[yi, xi] * pw[:, None]
                            w_sum[idx_v] += pw
                    pts_feat = f_sum / np.maximum(w_sum[:, None], 1e-6)
                    for rm, (n_r, comp_hit) in reg_modes.items():
                        S = csr_matrix(
                            (np.ones(n_hit, dtype=np.float64), (comp_hit, np.arange(n_hit))),
                            shape=(n_r, n_hit),
                        )
                        cnt = np.maximum(np.asarray(S.sum(axis=1)).ravel(), 1.0)
                        out_arrays[f"v{v_lim}_{rm}_wphc"] = ((S @ pts_feat) / cnt[:, None]).astype(np.float32)
                    if v_use == n_views_pack and v_lim > n_views_pack:
                        break
            np.savez_compressed(out_dir / f"{pname}_wphc.npz", **out_arrays)
            print(f"[wphc] {pname}: {n_views_pack} views, D={c_dim} saved", flush=True)


def evaluate_zeroshot_run(
    packs_dir: Path,
    feats_dir: Path,
    out_dir: Path,
    *,
    reg_mode: str = "geomicro",
    feat_suffix: str = "multi",
    safety_factor: float = 1.25,
    extra_feats_dir: Path | None = None,
    linkage_mode: str = "average",
) -> dict[str, Any]:
    """Calibre K EXCLUSIVEMENT sur `rock` + temoins nuls externes, predit sous `AUDIT_GUARD`, puis note via `donnees.evaluation`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {
        "reg_mode": reg_mode,
        "feat_suffix": feat_suffix,
        "safety_factor": safety_factor,
        "linkage_mode": linkage_mode,
        "views": {},
    }
    f_extra = extra_feats_dir or feats_dir

    # Statistiques de centrage WPHC calculees EXCLUSIVEMENT sur les objets temoins nuls de la meme vue v_tag !
    wphc_stats_by_v: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    if feat_suffix in ("wphc_cal", "dora_dino_wphc", "scratch_cnn_wphc"):
        for v_cal in ("v1", "v8"):
            cal_rows = []
            for pname, p_vtag in (("rock_d8", v_cal), ("null_flat_glossy_print", "v1"), ("null_uniform_weave", "v1")):
                with np.load(feats_dir / f"{pname}_wphc.npz") as fw:
                    cal_rows.append(fw[f"{p_vtag}_{reg_mode}_wphc"].astype(np.float64))
            w_all = np.vstack(cal_rows)
            wphc_stats_by_v[v_cal] = (w_all.mean(axis=0), np.maximum(w_all.std(axis=0), 0.15))

    def _load_wphc_cal(pname: str, p_vtag: str, cal_vtag: str) -> np.ndarray:
        wphc_mu, wphc_sd = wphc_stats_by_v[cal_vtag]
        with np.load(feats_dir / f"{pname}_wphc.npz") as fw:
            z = (fw[f"{p_vtag}_{reg_mode}_wphc"].astype(np.float64) - wphc_mu) / wphc_sd
            return l2_normalize_rows(np.hstack([z, np.full((len(z), 1), 3.0)]))

    def _load_feat(pname: str, p_vtag: str, cal_vtag: str = "v8") -> np.ndarray:
        if feat_suffix == "wphc":
            with np.load(feats_dir / f"{pname}_wphc.npz") as ft:
                return ft[f"{p_vtag}_{reg_mode}_wphc"].astype(np.float64)
        if feat_suffix == "wphc_cal":
            return _load_wphc_cal(pname, p_vtag, cal_vtag)
        if feat_suffix in ("dora_dino", "scratch_cnn"):
            with np.load(f_extra / f"{pname}_{feat_suffix}.npz") as ft:
                return l2_normalize_rows(ft[f"{p_vtag}_{reg_mode}_{feat_suffix}"].astype(np.float64))
        if feat_suffix in ("dora_dino_wphc", "scratch_cnn_wphc"):
            base_tag = feat_suffix.replace("_wphc", "")
            with np.load(f_extra / f"{pname}_{base_tag}.npz") as ft:
                f1 = l2_normalize_rows(ft[f"{p_vtag}_{reg_mode}_{base_tag}"].astype(np.float64))
            f2 = _load_wphc_cal(pname, p_vtag, cal_vtag)
            return l2_normalize_rows(np.hstack([f1, 0.55 * f2]))
        if feat_suffix == "dino_wphc":
            with np.load(feats_dir / f"{pname}_dino.npz") as fd, np.load(feats_dir / f"{pname}_wphc.npz") as fw:
                f1 = l2_normalize_rows(fd[f"{p_vtag}_{reg_mode}_multi"].astype(np.float64))
                f2 = l2_normalize_rows(fw[f"{p_vtag}_{reg_mode}_wphc"].astype(np.float64))
                return np.hstack([f1, 0.7 * f2])
        with np.load(feats_dir / f"{pname}_dino.npz") as ft:
            return ft[f"{p_vtag}_{reg_mode}_{feat_suffix}"].astype(np.float64)

    # Etape 1 : Calibration + Prediction strictement sous AUDIT_GUARD (verite_open_count == 0)
    predictions: dict[str, dict[str, Any]] = {}
    with AUDIT_GUARD:
        for v_tag in ("v1", "v8"):
            null_packs = [
                ("rock_d8", v_tag),
                ("null_flat_glossy_print", "v1"),
                ("null_uniform_weave", "v1"),
            ]
            null_meas = []
            null_data = []
            null_details = {}
            for pname, p_vtag in null_packs:
                with np.load(packs_dir / f"{pname}.npz") as pk:
                    f_dino = _load_feat(pname, p_vtag, v_tag)
                    areas = pk[f"reg_{reg_mode}_areas"].astype(np.float64)
                    edges = pk[f"reg_{reg_mode}_edges"].astype(np.int32)
                    elen = pk[f"reg_{reg_mode}_edge_len"].astype(np.float64)
                    m = measure_null_macro_separation(f_dino, areas, edges, elen, linkage_mode=linkage_mode)
                    null_meas.append(m)
                    null_data.append((f_dino, areas, edges, elen))
                    null_details[pname] = m

            cfg = calibrate_clustering_from_nulls(
                null_meas, safety_factor=safety_factor, null_datasets=null_data, linkage_mode=linkage_mode
            )
            predictions[v_tag] = {
                "calibration": {
                    "nulls": null_details,
                    "tau_local": cfg.tau_local,
                    "tau_global": cfg.tau_global,
                },
                "scenes": {},
            }

            for scene_pack, ds, name, tier in (
                ("rock_d8", "martine", "rock", "d8"),
                ("sneakers_d4", "martine", "sneakers", "d4"),
                ("null_flat_glossy_print", "external_null", "null_flat_glossy_print", "synth"),
                ("null_uniform_weave", "external_null", "null_uniform_weave", "synth"),
            ):
                use_v = v_tag if ds == "martine" else "v1"
                with np.load(packs_dir / f"{scene_pack}.npz") as pk:
                    f_dino = _load_feat(scene_pack, use_v, v_tag)
                    areas = pk[f"reg_{reg_mode}_areas"].astype(np.float64)
                    edges = pk[f"reg_{reg_mode}_edges"].astype(np.int32)
                    elen = pk[f"reg_{reg_mode}_edge_len"].astype(np.float64)
                    reg_map = pk[f"reg_{reg_mode}_map"].astype(np.int32)
                    shape_full = tuple(int(x) for x in pk["shape_full"])
                    y0, y1, x0, x1 = (int(x) for x in pk["bbox_0"])
                    mask_full = pk["mask_full_0"].astype(bool)

                    reg_labels, diag = cluster_regions_calibrated(f_dino, areas, edges, elen, cfg)
                    pred_crop = np.where(reg_map >= 0, reg_labels[np.maximum(reg_map, 0)], -1).astype(np.int32)
                    pred_full = np.full(shape_full, -1, dtype=np.int32)
                    pred_full[y0:y1, x0:x1] = pred_crop

                    np.savez_compressed(
                        out_dir / f"pred_{scene_pack}_{v_tag}_{reg_mode}_{feat_suffix}.npz",
                        pred_full=pred_full,
                        mask_full=mask_full.astype(np.uint8),
                        reg_labels=reg_labels,
                    )
                    predictions[v_tag]["scenes"][scene_pack] = {
                        "dataset": ds,
                        "name": name,
                        "tier": tier,
                        "diag": diag,
                    }

        verite_open_pred = AUDIT_GUARD.verite_open_count

    results["verite_open_count_calib_pred"] = int(verite_open_pred)

    # Etape 2 : Notation hors AUDIT_GUARD avec donnees.evaluation sur gt_annote = (gt > 0) & (gt < 255)
    for v_tag, v_data in predictions.items():
        v_res: dict[str, Any] = {"calibration": v_data["calibration"], "scenes": {}}
        for scene_pack, info in v_data["scenes"].items():
            ds, name, tier = info["dataset"], info["name"], info["tier"]
            entry = {"diag": info["diag"]}
            if ds == "martine":
                with np.load(out_dir / f"pred_{scene_pack}_{v_tag}_{reg_mode}_{feat_suffix}.npz") as zp:
                    pred_full = zp["pred_full"]
                    mask_full = zp["mask_full"].astype(bool)
                gt_full, gt_meta = load_ground_truth_pose(ds, name, tier=tier, pose=0)
                metrics = score_segmentation(pred_full, gt_full, mask_full)
                entry["metrics"] = metrics
                entry["gt_meta"] = gt_meta
            v_res["scenes"][scene_pack] = entry
        results["views"][v_tag] = v_res

    out_json = out_dir / f"zeroshot_eval_{reg_mode}_{feat_suffix}.json"
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description="CLI methode dino-microrelief")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract-phase1", help="Extrait les packs F1-4 pour rock d8, sneakers d4 et temoins nuls")
    p_ext.add_argument("--out-dir", type=Path, default=Path("runs/phase1/packs"))
    p_ext.add_argument("--n-views", type=int, default=8)
    p_ext.add_argument("--force", action="store_true")

    p_ext4 = sub.add_parser("extract-phase4", help="Extrait les packs multi-vues denses F1-4 (V=16) pour rock d8 et sneakers d4")
    p_ext4.add_argument("--out-dir", type=Path, default=Path("runs/phase4/packs"))
    p_ext4.add_argument("--n-views", type=int, default=16)
    p_ext4.add_argument("--force", action="store_true")

    p_ev = sub.add_parser("eval-zeroshot", help="Calibre sur temoins nuls et evalue les descripteurs micro-relief")
    p_ev.add_argument("--packs-dir", type=Path, default=Path("runs/phase1/packs"))
    p_ev.add_argument("--feats-dir", type=Path, default=Path("runs/phase1/feats/zeroshot_feats"))
    p_ev.add_argument("--extra-feats-dir", type=Path, default=None)
    p_ev.add_argument("--out-dir", type=Path, default=Path("runs/phase1/eval"))
    p_ev.add_argument("--reg-mode", default="geomicro", choices=("geo", "geomicro"))
    p_ev.add_argument(
        "--feat-suffix",
        default="multi",
        choices=("multi", "last", "wphc", "wphc_cal", "dino_wphc", "dora_dino", "scratch_cnn", "dora_dino_wphc", "scratch_cnn_wphc"),
    )
    p_ev.add_argument("--safety-factor", type=float, default=1.25)
    p_ev.add_argument("--linkage-mode", default="average", choices=("ward_cos", "average"))

    p_wp = sub.add_parser("extract-wphc", help="Extrait les descripteurs WPHC (0 param) depuis les packs F1-4")
    p_wp.add_argument("--packs-dir", type=Path, default=Path("runs/phase1/packs"))
    p_wp.add_argument("--out-dir", type=Path, default=Path("runs/phase1/feats"))
    p_wp.add_argument("--packs", default="rock_d8,sneakers_d4,null_flat_glossy_print,null_uniform_weave")

    p_p3 = sub.add_parser("eval-phase3", help="Lance la chaine multi-materiaux complete Phase 3 (d8 V=8/V=1 + sneakers d4)")
    p_p3.add_argument("--out-dir", type=Path, default=Path("runs/phase3/eval_final"))
    p_p3.add_argument("--packs-dir", type=Path, default=Path("runs/phase1/packs"))
    p_p3.add_argument("--dora-dir", type=Path, default=Path("runs/phase2/duel_v2/feats"))
    p_p3.add_argument("--wphc-dir", type=Path, default=Path("runs/phase1/feats/zeroshot_feats"))
    p_p3.add_argument("--zs-dir", type=Path, default=None)
    p_p3.add_argument("--zs-weight", type=float, default=0.0)
    p_p3.add_argument("--null-whiten-lam", type=float, default=1.0e-2)
    p_p3.add_argument("--micro-vtag", default="v8")
    p_p3.add_argument("--modes", default="geo_albedo,geo")
    p_p3.add_argument("--views", default="8,1")
    p_p3.add_argument("--no-cache", action="store_true")
    p_p3.add_argument("--safety-factor", type=float, default=1.35)

    p_3d = sub.add_parser(
        "eval-3d-consistency",
        help="Verifie la coherence 3D multi-vues P7 sur 4 poses de sneakers d4 (verite_open_count == 0)",
    )
    p_3d.add_argument("--pred-pose0", type=Path, required=True)
    p_3d.add_argument("--pack-v16", type=Path, default=Path("runs/phase4/packs/sneakers_d4_v16.npz"))
    p_3d.add_argument("--pred-v1", type=Path, default=None)
    p_3d.add_argument("--pred-v16-geo", type=Path, default=None)
    p_3d.add_argument("--out-json", type=Path, default=Path("runs/phase4/eval_final/consistency_3d_sneakers.json"))
    p_3d.add_argument("--poses", default="0,9,16,75")
    p_3d.add_argument("--covis-radius-mm", type=float, default=2.5)

    args = ap.parse_args()
    if args.cmd == "extract-phase1":
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for kind in ("null_flat_glossy_print", "null_uniform_weave"):
            p = args.out_dir / f"{kind}.npz"
            if args.force or not p.exists():
                generate_external_null_pack(kind, p)
        for ds, nm, tr, fname in (
            ("martine", "rock", "d8", "rock_d8.npz"),
            ("martine", "sneakers", "d4", "sneakers_d4.npz"),
        ):
            p = args.out_dir / fname
            if args.force or not p.exists():
                extract_scene_f14_pack(ds, nm, tr, p, n_views=args.n_views)
    elif args.cmd == "extract-phase4":
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for kind in ("null_flat_glossy_print", "null_uniform_weave", "null_bicolor_curved_weave"):
            p = args.out_dir / f"{kind}.npz"
            if args.force or not p.exists():
                generate_external_null_pack(kind, p)
        nv = int(args.n_views)
        for ds, nm, tr, fname in (
            ("martine", "rock", "d8", f"rock_d8_v{nv}.npz"),
            ("martine", "sneakers", "d4", f"sneakers_d4_v{nv}.npz"),
        ):
            p = args.out_dir / fname
            if args.force or not p.exists():
                extract_scene_f14_pack(ds, nm, tr, p, n_views=nv)
    elif args.cmd == "extract-wphc":
        pack_list = [p.strip() for p in args.packs.split(",") if p.strip()]
        extract_wphc_for_packs(args.packs_dir, args.out_dir, pack_list)
    elif args.cmd == "eval-phase3":
        from dino_relief.pipeline_full import run_phase3_full_benchmark

        modes = tuple(m.strip() for m in args.modes.split(",") if m.strip())
        views = tuple(int(v.strip()) for v in args.views.split(",") if v.strip())
        run_phase3_full_benchmark(
            args.out_dir,
            packs_dir=args.packs_dir,
            dora_dir=args.dora_dir,
            wphc_dir=args.wphc_dir,
            zs_dir=args.zs_dir,
            zs_weight=args.zs_weight,
            null_whiten_lam=args.null_whiten_lam,
            micro_v_tag_multi=args.micro_vtag,
            phot_cache_dir=None if args.no_cache else Path("runs/phase3/phot_cache"),
            modes=modes,
            views_list=views,
            safety_factor=args.safety_factor,
        )
    elif args.cmd == "eval-3d-consistency":
        from dino_relief.consistency_3d import evaluate_3d_multiview_consistency

        target_poses = tuple(int(p.strip()) for p in args.poses.split(",") if p.strip())
        rep = evaluate_3d_multiview_consistency(
            args.pred_pose0,
            args.pack_v16,
            args.out_json,
            target_poses=target_poses,
            pred_v1_npz=args.pred_v1,
            pred_v16_geo_npz=args.pred_v16_geo,
            covis_radius_mm=args.covis_radius_mm,
        )
        print(json.dumps(rep, indent=2))
    elif args.cmd == "eval-zeroshot":
        res = evaluate_zeroshot_run(
            args.packs_dir,
            args.feats_dir,
            args.out_dir,
            reg_mode=args.reg_mode,
            feat_suffix=args.feat_suffix,
            safety_factor=args.safety_factor,
            extra_feats_dir=args.extra_feats_dir,
            linkage_mode=args.linkage_mode,
        )
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Decoupage en super-regions compactes 2 mm (strictement aveugle a la couleur par defaut) et empaquetage F1-4.

Produit des paquets `.npz` compacts (~2 a 35 Mo par objet) prets a etre envoyes sur le Volume Modal
`matseg-dino-data` sans jamais transferer les gigaoctets d'images EXR brutes.
"""

from __future__ import annotations

import gc
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from hybride_unifie.microrelief.f14_microslope import (
    calibrate_led_gains,
    compute_multiscale_micro_descriptors,
    extract_f14_view,
)
from hybride_unifie.microrelief.guard import AUDIT_GUARD, assert_scene_allowed
from hybride_unifie.microrelief.io_scene import (
    FLAG_LED_EXCLUDED,
    FLAG_NL_NEG,
    FLAG_SATURATED,
    FLAG_SHADOW,
    FLAG_TURNTABLE_SHADOW,
    load_scene,
    measure_view_streaming,
    project_view_onto_target,
    raycast_view_pixels,
    select_farthest_poses,
)

CELL_OFFSET = 0.37


def project_labels_to_mask(
    labels_hit: np.ndarray,
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    mask: np.ndarray,
) -> np.ndarray:
    """Etend les etiquettes des pixels touches a 100 % du masque objet (Q16, -1 hors masque)."""
    out = np.full(mask.shape, -1, dtype=np.int32)
    if len(hit_y) == 0:
        out[mask] = 0
        return out
    touched = np.zeros(mask.shape, dtype=bool)
    touched[hit_y, hit_x] = True
    out[hit_y, hit_x] = labels_hit.astype(np.int32)
    missing = mask & ~touched
    if missing.any():
        nn_idx = ndimage.distance_transform_edt(~touched, return_indices=True)[1]
        out[missing] = out[nn_idx[0][missing], nn_idx[1][missing]]
    return out


def geometric_pixel_edges(
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    points: np.ndarray,
    normals: np.ndarray,
    shape: tuple[int, int],
    pas_mm: float,
    cos_min: float = 0.8191520442889918,  # cos(35 deg)
) -> np.ndarray:
    """Aretes 4-voisines entre pixels touches, coupees aux discontinuites de profondeur et de normale."""
    h, w = shape
    id_map = np.full((h, w), -1, dtype=np.int32)
    id_map[hit_y, hit_x] = np.arange(len(hit_y), dtype=np.int32)
    pairs = []
    uh, vh = id_map[:, :-1], id_map[:, 1:]
    ok_h = (uh >= 0) & (vh >= 0)
    if ok_h.any():
        pairs.append(np.column_stack((uh[ok_h], vh[ok_h])))
    uv, vv = id_map[:-1, :], id_map[1:, :]
    ok_v = (uv >= 0) & (vv >= 0)
    if ok_v.any():
        pairs.append(np.column_stack((uv[ok_v], vv[ok_v])))
    if not pairs:
        return np.zeros((0, 2), dtype=np.int32)
    edges = np.vstack(pairs).astype(np.int32)
    dist_max = max(3.5 * pas_mm, 2.5)
    dist = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)
    cos_n = (normals[edges[:, 0]] * normals[edges[:, 1]]).sum(axis=1)
    keep = (dist <= dist_max) & (cos_n >= cos_min)
    return edges[keep]


def _compact_slic_3d(
    coords_scaled: np.ndarray,
    extras: np.ndarray | None = None,
    n_iter: int = 8,
    k_neighbors: int = 9,
) -> np.ndarray:
    n = len(coords_scaled)
    if n == 0:
        return np.zeros(0, dtype=np.int32)
    cells = np.floor(coords_scaled + CELL_OFFSET).astype(np.int64)
    z = np.unique(cells, axis=0, return_inverse=True)[1].ravel()
    X = coords_scaled if extras is None else np.hstack([coords_scaled, extras])
    d = X.shape[1]
    for _ in range(n_iter):
        counts = np.bincount(z)
        active = counts > 0
        centers = np.stack([np.bincount(z, weights=X[:, j]) for j in range(d)], axis=1)[active] / counts[active, None]
        k = min(k_neighbors, len(centers))
        _, near = cKDTree(centers).query(X, k=k, workers=-1)
        near = near.reshape(n, k)
        d2 = ((X[:, None, :] - centers[near]) ** 2).sum(axis=-1)
        z = near[np.arange(n), d2.argmin(axis=1)]
    return z.astype(np.int32)


def _connected_labels(z: np.ndarray, edges: np.ndarray) -> np.ndarray:
    n = len(z)
    if len(edges) == 0:
        return np.arange(n, dtype=np.int32)
    a, b = edges[:, 0], edges[:, 1]
    same = z[a] == z[b]
    g = coo_matrix((np.ones(int(same.sum()), dtype=np.int8), (a[same], b[same])), shape=(n, n))
    return connected_components(g, directed=False)[1].astype(np.int32)


def _absorb_tiny_regions(comp: np.ndarray, edges: np.ndarray, min_px: int = 6) -> np.ndarray:
    if len(comp) == 0 or len(edges) == 0 or min_px <= 1:
        return comp.astype(np.int32)
    comp = comp.astype(np.int32).copy()
    for _ in range(4):
        n_reg = int(comp.max()) + 1
        sizes = np.bincount(comp, minlength=n_reg)
        is_small = (sizes > 0) & (sizes < min_px)
        if not is_small.any():
            break
        ra, rb = comp[edges[:, 0]], comp[edges[:, 1]]
        diff = ra != rb
        if not diff.any():
            break
        u, v = ra[diff], rb[diff]
        src = np.concatenate([u[is_small[u]], v[is_small[v]]])
        dst = np.concatenate([v[is_small[u]], u[is_small[v]]])
        if len(src) == 0:
            break
        keys = src.astype(np.int64) * n_reg + dst.astype(np.int64)
        uniq, cnts = np.unique(keys, return_counts=True)
        us, vs = uniq // n_reg, uniq % n_reg
        best: dict[int, tuple[tuple[int, int, int], int]] = {}
        for ui, vi, cnt in zip(us.tolist(), vs.tolist(), cnts.tolist()):
            score = (0 if is_small[vi] else 1, cnt, int(sizes[vi]))
            cur = best.get(ui)
            if cur is None or score > cur[0]:
                best[ui] = (score, vi)
        parent = np.arange(n_reg, dtype=np.int32)

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = int(parent[x])
            return x

        moved = False
        for ui, (_, vi) in best.items():
            ru, rv = find(ui), find(vi)
            if ru != rv:
                if sizes[rv] > sizes[ru] or (sizes[rv] == sizes[ru] and rv < ru):
                    parent[ru] = rv
                else:
                    parent[rv] = ru
                moved = True
        if not moved:
            break
        roots = np.array([find(i) for i in range(n_reg)], dtype=np.int32)
        comp = np.unique(roots[comp], return_inverse=True)[1].astype(np.int32)
    return comp


def build_compact_regions(
    geom: dict[str, Any],
    *,
    region_mm: float = 2.0,
    extra_features_hit: np.ndarray | None = None,
    extra_weight: float = 0.5,
    min_px: int = 6,
) -> dict[str, Any]:
    """Construit des super-regions compactes de taille `region_mm` et leur graphe RAG."""
    pts = geom["points"]
    n_mac = geom["normals_macro"]
    hy, hx = geom["hit_y"], geom["hit_x"]
    mask = geom["mask"]
    pas_mm = float(geom["pas_mm"])

    edges_px = geometric_pixel_edges(hy, hx, pts, n_mac, mask.shape, pas_mm)
    coords_s = pts / float(region_mm)
    extras = None
    if extra_features_hit is not None and len(extra_features_hit) == len(pts):
        f = np.asarray(extra_features_hit, dtype=np.float64)
        med = np.nanmedian(f, axis=0)
        mad = 1.4826 * np.nanmedian(np.abs(f - med), axis=0)
        f_norm = np.clip((f - med) / np.maximum(mad, 0.2), -4.0, 4.0)
        extras = float(extra_weight) * np.nan_to_num(f_norm, nan=0.0)

    z = _compact_slic_3d(coords_s, extras=extras)
    comp = _connected_labels(z, edges_px)
    comp = _absorb_tiny_regions(comp, edges_px, min_px=min_px)
    n_reg = int(comp.max()) + 1 if len(comp) else 0

    region_map = project_labels_to_mask(comp, hy, hx, mask)

    # Statistiques de region et graphe d'adjacence RAG
    S = csr_matrix((np.ones(len(comp)), (comp, np.arange(len(comp)))), shape=(n_reg, len(comp)))
    areas_hit = np.asarray(S.sum(axis=1)).ravel().astype(np.float64)
    centers_3d = np.asarray(S @ pts) / np.maximum(areas_hit[:, None], 1.0)
    nm = np.asarray(S @ n_mac)
    nrm = np.linalg.norm(nm, axis=1, keepdims=True)
    normals_reg = np.divide(nm, np.maximum(nrm, 1e-12))

    # Aire totale par region sur 100 % du masque
    valid_r = region_map[mask]
    areas_full = np.bincount(valid_r[valid_r >= 0], minlength=n_reg).astype(np.float64)

    # Aretes RAG depuis la carte complete (pour connectivite 100 % sur le masque)
    rag_pairs = []
    rh0, rh1 = region_map[:, :-1], region_map[:, 1:]
    oh = (rh0 >= 0) & (rh1 >= 0) & (rh0 != rh1)
    if oh.any():
        rag_pairs.append(np.column_stack((np.minimum(rh0[oh], rh1[oh]), np.maximum(rh0[oh], rh1[oh]))))
    rv0, rv1 = region_map[:-1, :], region_map[1:, :]
    ov = (rv0 >= 0) & (rv1 >= 0) & (rv0 != rv1)
    if ov.any():
        rag_pairs.append(np.column_stack((np.minimum(rv0[ov], rv1[ov]), np.maximum(rv0[ov], rv1[ov]))))
    if rag_pairs:
        all_p = np.vstack(rag_pairs)
        rag_edges, rag_len = np.unique(all_p, axis=0, return_counts=True)
    else:
        rag_edges = np.zeros((0, 2), dtype=np.int32)
        rag_len = np.zeros(0, dtype=np.float64)

    return {
        "n_regions": n_reg,
        "comp_hit": comp.astype(np.int32),
        "region_map": region_map.astype(np.int32),
        "areas_hit": areas_hit.astype(np.float32),
        "areas_full": areas_full.astype(np.float32),
        "centers_3d": centers_3d.astype(np.float32),
        "normals_reg": normals_reg.astype(np.float32),
        "rag_edges": rag_edges.astype(np.int32).reshape(-1, 2),
        "rag_lengths": rag_len.astype(np.float32),
    }


def _compute_spec_summary_target(
    obs: dict[str, Any],
    gains: np.ndarray,
    comp_hit: np.ndarray,
    n_regions: int,
) -> dict[str, np.ndarray]:
    """Resume angulaire speculaire + chromaticite Q14 par region (pour Phase 3, stocke dans le meme pack)."""
    rvb = np.asarray(obs["rvb"], dtype=np.float64) / np.asarray(gains, dtype=np.float64)[None, :, None]
    E = np.asarray(obs["E"], dtype=np.float64)
    nl = np.asarray(obs["nl"], dtype=np.float64)
    nv = np.asarray(obs["nv"], dtype=np.float64)
    th = np.asarray(obs["theta_h"], dtype=np.float64)
    flags = np.asarray(obs["flags"], dtype=np.uint8)

    bad_no_sat = FLAG_SHADOW | FLAG_NL_NEG | FLAG_LED_EXCLUDED | FLAG_TURNTABLE_SHADOW
    ok_geom = ((flags & bad_no_sat) == 0) & (nl >= 0.20) & (nv[:, None] >= 0.15) & (E > 1e-12)
    sat = (flags & FLAG_SATURATED) != 0
    ok_ns = ok_geom & ~sat
    off = ok_ns & (th >= 25.0)

    # Albedo diffus RVB par pixel
    y_e = np.where(ok_ns[..., None], rvb / np.maximum(E[..., None], 1e-12), np.nan)
    ratio = np.where(off[..., None], y_e / np.maximum(nl[..., None], 1e-6), np.nan)
    has_off = off.sum(axis=1) >= 3
    rho_rgb = np.zeros((len(rvb), 3), dtype=np.float64)
    if has_off.any():
        rho_rgb[has_off] = np.nanmedian(ratio[has_off], axis=1)
    rho_ok = has_off & np.isfinite(rho_rgb).all(axis=1)
    rho_rgb = np.where(rho_ok[:, None], np.maximum(rho_rgb, 0.0), 0.0)

    # Exces speculaire geometrique (y/E - rho*nl)*nv par tranches de theta_h
    bins = [(0.0, 6.0), (6.0, 12.0), (12.0, 20.0), (20.0, 32.0), (32.0, 55.0)]
    n_bins = len(bins)
    x_spec = (np.nan_to_num(y_e, nan=0.0) - rho_rgb[:, None, :] * nl[..., None]) * nv[:, None, None]

    spec_sum = np.zeros((n_regions, n_bins, 3), dtype=np.float64)
    spec_cnt = np.zeros((n_regions, n_bins), dtype=np.float64)
    sat_cnt = np.zeros((n_regions, n_bins), dtype=np.float64)
    tot_cnt = np.zeros((n_regions, n_bins), dtype=np.float64)

    for b, (lo, hi) in enumerate(bins):
        in_b = (th >= lo) & (th < hi)
        m_ns = ok_ns & in_b & rho_ok[:, None]
        if m_ns.any():
            ii, jj = np.nonzero(m_ns)
            rr = comp_hit[ii]
            np.add.at(spec_cnt[:, b], rr, 1.0)
            for c in range(3):
                np.add.at(spec_sum[:, b, c], rr, x_spec[ii, jj, c])
        m_g = ok_geom & in_b
        if m_g.any():
            ii, jj = np.nonzero(m_g)
            rr = comp_hit[ii]
            np.add.at(tot_cnt[:, b], rr, 1.0)
            s_here = sat[ii, jj]
            if s_here.any():
                np.add.at(sat_cnt[:, b], rr[s_here], 1.0)

    spec_mean = np.divide(
        spec_sum,
        np.maximum(spec_cnt[..., None], 1.0),
        out=np.full_like(spec_sum, np.nan),
        where=spec_cnt[..., None] > 0,
    )
    sat_rate = np.divide(sat_cnt, np.maximum(tot_cnt, 1.0))

    # Albedo moyen par region
    rho_reg = np.zeros((n_regions, 3), dtype=np.float64)
    rho_cnt = np.zeros(n_regions, dtype=np.float64)
    ok_idx = np.flatnonzero(rho_ok)
    if len(ok_idx):
        rr = comp_hit[ok_idx]
        np.add.at(rho_cnt, rr, 1.0)
        for c in range(3):
            np.add.at(rho_reg[:, c], rr, rho_rgb[ok_idx, c])
    rho_reg = np.divide(rho_reg, np.maximum(rho_cnt[:, None], 1.0))

    # Chromaticite speculaire Q14 (log(R/G), log(B/G) sur exces positifs < 15 deg)
    chi_sum = np.zeros((n_regions, 2), dtype=np.float64)
    chi_w = np.zeros(n_regions, dtype=np.float64)
    m_chi = ok_ns & rho_ok[:, None] & (th < 15.0) & (x_spec > 1e-4).all(axis=-1)
    if m_chi.any():
        ii, jj = np.nonzero(m_chi)
        ex = x_spec[ii, jj]
        w = np.minimum(ex.min(axis=1) * 1e3, 20.0)
        rr = comp_hit[ii]
        np.add.at(chi_sum[:, 0], rr, w * np.log(ex[:, 0] / ex[:, 1]))
        np.add.at(chi_sum[:, 1], rr, w * np.log(ex[:, 2] / ex[:, 1]))
        np.add.at(chi_w, rr, w)
    chi_reg = np.divide(chi_sum, np.maximum(chi_w[:, None], 1e-12), out=np.full_like(chi_sum, np.nan), where=chi_w[:, None] > 0)

    return {
        "spec_mean": spec_mean.astype(np.float32),
        "spec_cnt": spec_cnt.astype(np.float32),
        "sat_rate": sat_rate.astype(np.float32),
        "rho_reg": rho_reg.astype(np.float32),
        "chi_reg": chi_reg.astype(np.float32),
        "chi_w": chi_w.astype(np.float32),
    }


def extract_scene_f14_pack(
    dataset: str,
    name: str,
    tier: str,
    out_path: Path,
    *,
    target_pose: int = 0,
    n_views: int = 8,
    region_mm: float = 2.0,
    sigma_mm: float = 1.0,
    macro_sigma_mm: float = 1.5,
) -> dict[str, Any]:
    """Extrait en flux vue par vue les cartes F1-4 (`M_micro`) + super-regions + projections 3D multi-vues.

    Execute integralement sous `AUDIT_GUARD` (`verite_open_count == 0`).
    """
    assert_scene_allowed(name)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    with AUDIT_GUARD:
        scene = load_scene(name=name, dataset=dataset, tier=tier, load_mesh=True)
        poses = select_farthest_poses(scene.C, target_pose=target_pose, n_views=n_views)
        print(f"[extract] {dataset}/{name} ({tier}) V={len(poses)} poses={poses} n_leds={scene.n_leds}", flush=True)

        # Passe 1 : raycast de la pose cible 0 (seule gardee en memoire) + calibration des gains LED sur pose 0
        # (et un echantillon rapide de 3 autres poses si V > 1, sans jamais accumuler les geometries completes en RAM !)
        g0 = raycast_view_pixels(scene, poses[0], macro_sigma_mm=macro_sigma_mm)
        print(
            f"  raycast pose {poses[0]:02d} (1/{len(poses)}): "
            f"bbox={g0['bbox']} hits={len(g0['points'])} pas_mm={g0['pas_mm']:.3f}",
            flush=True,
        )
        cal_samples: list[dict[str, Any]] = []
        cal_poses = poses[:1] if len(poses) == 1 else [poses[0], poses[len(poses) // 3], poses[(2 * len(poses)) // 3]]
        for pk_c in cal_poses:
            g_c = g0 if pk_c == poses[0] else raycast_view_pixels(scene, pk_c, macro_sigma_mm=macro_sigma_mm)
            n_pts = len(g_c["points"])
            step = max(1, n_pts // 5000)
            sub_geom = {
                "points": g_c["points"][::step],
                "normals_macro": g_c["normals_macro"][::step],
                "normals_geo": g_c["normals_geo"][::step],
                "full_y": g_c["full_y"][::step],
                "full_x": g_c["full_x"][::step],
            }
            cal_samples.append(measure_view_streaming(scene, pk_c, sub_geom, normal_key="normals_macro"))
            if pk_c != poses[0]:
                del g_c
                gc.collect()
        gains = calibrate_led_gains(cal_samples, scene.n_leds)
        del cal_samples
        gc.collect()
        print(
            f"  gains LED calibres (P8, M={scene.n_leds}): min={gains.min():.3f} max={gains.max():.3f} std={gains.std():.3f}",
            flush=True,
        )

        # Passe 2 : extraction F1-4 strictement en flux 1 vue a la fois (memoire minimale sur d4 28 M faces)
        payload: dict[str, Any] = {
            "poses": np.array(poses, dtype=np.int32),
            "gains": gains.astype(np.float32),
            "shape_full": np.array(g0["shape_full"], dtype=np.int32),
            "bbox_0": np.array(g0["bbox"], dtype=np.int32),
            "mask_full_0": g0["mask_full"].astype(np.uint8),
            "mask_0": g0["mask"].astype(np.uint8),
            "hit_y_0": g0["hit_y"].astype(np.int32),
            "hit_x_0": g0["hit_x"].astype(np.int32),
            "pas_mm_0": np.array(g0["pas_mm"], dtype=np.float32),
        }

        for rank, pk in enumerate(poses):
            if rank == 0:
                g_k = g0
            else:
                g_k = raycast_view_pixels(scene, pk, macro_sigma_mm=macro_sigma_mm)
                print(
                    f"  raycast pose {pk:02d} ({rank + 1}/{len(poses)}): "
                    f"bbox={g_k['bbox']} hits={len(g_k['points'])} pas_mm={g_k['pas_mm']:.3f}",
                    flush=True,
                )

            obs_k = measure_view_streaming(scene, pk, g_k, normal_key="normals_macro")
            f14_k = extract_f14_view(obs_k, g_k, gains, normal_key="normals_macro", sigma_mm=sigma_mm)

            mask_k = g_k["mask"]
            m_micro_pad = f14_k["m_micro"].copy()
            if (~mask_k).any() and mask_k.any():
                nn_idx = ndimage.distance_transform_edt(~mask_k, return_indices=True)[1]
                for c in range(3):
                    ch = m_micro_pad[..., c]
                    ch[~mask_k] = ch[nn_idx[0][~mask_k], nn_idx[1][~mask_k]]
                    m_micro_pad[..., c] = ch

            payload[f"v{rank}_pose"] = np.array(pk, dtype=np.int32)
            payload[f"v{rank}_bbox"] = np.array(g_k["bbox"], dtype=np.int32)
            payload[f"v{rank}_mask"] = mask_k.astype(np.uint8)
            payload[f"v{rank}_pas_mm"] = np.array(g_k["pas_mm"], dtype=np.float32)
            payload[f"v{rank}_g1"] = f14_k["g1"].astype(np.float16)
            payload[f"v{rank}_g2"] = f14_k["g2"].astype(np.float16)
            payload[f"v{rank}_shadow"] = f14_k["s_shadow"].astype(np.float16)
            payload[f"v{rank}_m_micro_pad"] = np.clip(np.rint(m_micro_pad * 255.0), 0, 255).astype(np.uint8)

            g_rms = float(np.sqrt(np.mean(f14_k["g1"][mask_k] ** 2 + f14_k["g2"][mask_k] ** 2)))
            s_med = float(np.median(f14_k["s_shadow"][mask_k]))
            print(
                f"  F1-4 pose {pk:02d} ({rank + 1}/{len(poses)}): "
                f"g_rms={g_rms:.4f} s_med={s_med:.4f} valid={f14_k['valid_f14'][mask_k].mean():.3f}",
                flush=True,
            )

            if rank == 0:
                nv0 = obs_k["nv"]
                payload["v0_vis"] = np.ones(len(g0["points"]), dtype=np.uint8)
                payload["v0_py"] = g0["hit_y"].astype(np.float32)
                payload["v0_px"] = g0["hit_x"].astype(np.float32)
                payload["v0_pw"] = (np.clip(nv0, 0.0, 1.0) ** 2).astype(np.float32)

                # Super-regions 2 mm + descripteurs analytiques + resume speculaire calcules immediatement puis obs_0 libere !
                micro_desc_map = compute_multiscale_micro_descriptors(
                    f14_k["g1"], f14_k["g2"], f14_k["s_shadow"], g0["mask"], g0["pas_mm"]
                )
                micro_desc_hit = micro_desc_map[g0["hit_y"], g0["hit_x"]]
                reg_geo = build_compact_regions(g0, region_mm=region_mm, extra_features_hit=None)
                reg_micro = build_compact_regions(
                    g0, region_mm=region_mm, extra_features_hit=micro_desc_hit[:, :6], extra_weight=0.35
                )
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

                spec_info = _compute_spec_summary_target(
                    obs_k, gains, reg_micro["comp_hit"], reg_micro["n_regions"]
                )
                for k, arr in spec_info.items():
                    payload[f"spec_{k}"] = arr
                del micro_desc_map, micro_desc_hit, reg_geo, reg_micro, spec_info
            else:
                vis_k, py_k, px_k, pw_k = project_view_onto_target(
                    scene,
                    pk,
                    g0["points"],
                    g0["normals_macro"],
                    g0["normals_geo"],
                    mask_k,
                    g_k["bbox"],
                )
                payload[f"v{rank}_vis"] = vis_k.astype(np.uint8)
                payload[f"v{rank}_py"] = py_k.astype(np.float16)
                payload[f"v{rank}_px"] = px_k.astype(np.float16)
                payload[f"v{rank}_pw"] = pw_k.astype(np.float16)
                del g_k

            del obs_k, f14_k, m_micro_pad
            gc.collect()

        del scene, g0
        gc.collect()

        verite_count = AUDIT_GUARD.verite_open_count

    np.savez_compressed(out_path, **payload)
    meta = {
        "dataset": dataset,
        "name": name,
        "tier": tier,
        "poses": [int(p) for p in poses],
        "n_views": len(poses),
        "n_leds": int(len(gains)),
        "pas_mm_0": float(payload["pas_mm_0"]),
        "n_regions_geo": int(payload["reg_geo_n"]),
        "n_regions_geomicro": int(payload["reg_geomicro_n"]),
        "size_mb": round(out_path.stat().st_size / (1024 * 1024), 2),
        "duration_s": round(time.perf_counter() - t0, 2),
        "verite_open_count": int(verite_count),
    }
    out_path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[extract] saved {out_path} ({meta['size_mb']} MB, {meta['duration_s']} s, verite_open={verite_count})", flush=True)
    return meta

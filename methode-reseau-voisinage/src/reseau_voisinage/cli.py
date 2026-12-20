"""Interface en ligne de commande pour `reseau-voisinage` (Blueprint 1 V1).

Sous-commandes :
- smoke-t0  : controles physiques CPU T0 (eps_D, gains LED, oracle D^2, Lemme F1-4, multi-rebonds, P8)
- smoke-t4  : garde d'albedo en 2 temps + Multicut CPU T4 (Theoremes 1-4, bois, bande 3 mm, recoloration)
- overfit   : sur-apprentissage sur 1 mini-lot CPU (verification gradients et convergence)
- bench-sim : debit et VRAM pic du micro-simulateur GPU F2
- train     : entrainement V1 reprenable avec graine fixee et garde anti-fuite banc
- smoke-gpu : smoke test GPU borne (debit F2 + mini-entrainement + T1/T2/T3)
- dry-run   : lecture et inference bout-en-bout sur objet reel MARTINE ou banc (zero lecture verite/)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import signal
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import torch

from .evaluation import (
    binary_roc_auc,
    evaluate_jcu_metrics,
    evaluate_recoloration_stability,
    evaluate_segmentation,
)
from .types import (
    BarrierConfig,
    ChartBatch,
    GuardConfig,
    LABEL_C,
    LABEL_IGNORE,
    LABEL_J,
    LABEL_U,
    ModelConfig,
    NOISE_A_DEFAULT,
    NOISE_B_DEFAULT,
    NUM_GROUPS,
)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, torch.Tensor):
        return obj.detach().cpu().tolist()
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError(f"Non serialisable JSON: {type(obj)}")


def _save_json(payload: dict[str, Any], out_path: str | None) -> None:
    if out_path is None:
        return
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default), encoding="utf-8")


def _atomic_torch_save(payload: dict[str, Any], path: Path) -> None:
    """Ecriture atomique de checkpoint pour eviter toute troncature sous SIGTERM/SIGUSR1."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    torch.save(payload, tmp_path)
    os.replace(tmp_path, path)


def _set_seed(seed: int) -> None:
    torch.manual_seed(seed)
    np.random.seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _build_martine_like_geometry(
    n_views: int = 12, n_leds: int = 30, seed: int = 0
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, list[int]]:
    """Geometrie multi-vues a 3 anneaux (18, 32, 44 deg) pour le controle T0."""
    rng = np.random.default_rng(seed)
    n_vec = np.array([math.cos(math.radians(60.0)), 0.0, math.sin(math.radians(60.0))], dtype=np.float64)
    n_vec /= np.linalg.norm(n_vec)

    views = []
    for _ in range(n_views * 8):
        elev = rng.uniform(20.0, 75.0)
        az = rng.uniform(0.0, 360.0)
        v = np.array([
            math.cos(math.radians(elev)) * math.cos(math.radians(az)),
            math.cos(math.radians(elev)) * math.sin(math.radians(az)),
            math.sin(math.radians(elev)),
        ])
        if float(v @ n_vec) > 0.35:
            views.append(v)
        if len(views) >= n_views:
            break

    lights_all = []
    views_all = []
    view_indices: list[int] = []
    ring_angles = [18.0, 32.0, 44.0]
    leds_per_ring = max(1, n_leds // 3)
    for v_idx, v in enumerate(views):
        up = np.array([0.0, 0.0, 1.0]) if abs(v[2]) < 0.95 else np.array([1.0, 0.0, 0.0])
        tx = np.cross(up, v)
        tx /= np.linalg.norm(tx)
        ty = np.cross(v, tx)
        for ring_deg in ring_angles:
            th = math.radians(ring_deg)
            for j in range(leds_per_ring):
                phi = 2.0 * math.pi * j / leds_per_ring
                l_dir = math.cos(th) * v + math.sin(th) * (math.cos(phi) * tx + math.sin(phi) * ty)
                l_dir /= np.linalg.norm(l_dir)
                if float(l_dir @ n_vec) > 0.15:
                    lights_all.append(l_dir)
                    views_all.append(v)
                    view_indices.append(v_idx)

    return (
        torch.tensor(n_vec, dtype=torch.float32),
        torch.tensor(np.asarray(lights_all), dtype=torch.float32),
        torch.tensor(np.asarray(views_all), dtype=torch.float32),
        torch.ones(len(lights_all), dtype=torch.float32),
        view_indices,
    )


def _build_random_p8_geometry(
    n_views: int = 8, n_leds: int = 45, seed: int = 123
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """Dispositif aleatoire proche (P8, non-MARTINE, attenuation 1/d^2) pour T0."""
    rng = np.random.default_rng(seed)
    n_vec = np.array([0.2, -0.3, 0.9327379], dtype=np.float64)
    n_vec /= np.linalg.norm(n_vec)

    lights_all, views_all, irr_all = [], [], []
    for _ in range(n_views):
        v = rng.normal(size=3)
        v[2] = abs(v[2]) + 0.35
        v /= np.linalg.norm(v)
        if float(v @ n_vec) < 0.30:
            v = n_vec + 0.3 * v
            v /= np.linalg.norm(v)
        for _ in range(n_leds):
            pos = rng.normal(size=3)
            pos[2] = abs(pos[2]) + 0.25
            dist = rng.uniform(450.0, 950.0)
            l_dir = pos / np.linalg.norm(pos)
            if float(l_dir @ n_vec) > 0.15:
                lights_all.append(l_dir)
                views_all.append(v)
                irr_all.append(1e5 / (dist * dist))

    return (
        torch.tensor(n_vec, dtype=torch.float32),
        torch.tensor(np.asarray(lights_all), dtype=torch.float32),
        torch.tensor(np.asarray(views_all), dtype=torch.float32),
        torch.tensor(np.asarray(irr_all), dtype=torch.float32),
    )


def run_smoke_t0(out_path: str | None = None, seed: int = 0) -> dict[str, Any]:
    """Execute tous les controles CPU T0 du Blueprint 1 (incluant P8 hors MARTINE)."""
    from .barrier import (
        calibrate_led_gains,
        compute_barrier_diagnostics,
        extract_micro_slope,
    )
    from .simulator import GPUMicroSimulator, MicroSimulatorConfig

    _set_seed(seed)
    cfg = BarrierConfig()
    sim = GPUMicroSimulator(MicroSimulatorConfig(k_obs=32), device="cpu", seed=seed)

    # 1) Diagnostic eps_D / kappa_D en multi-vues (MARTINE-like + dispositif aleatoire P8 45 LED)
    n_t, l_t, v_t, e_t, view_indices = _build_martine_like_geometry(n_views=12, n_leds=30, seed=seed)

    def _to_spatial(
        nv: torch.Tensor, lv: torch.Tensor, vv: torch.Tensor, ev: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        return (
            nv.view(1, 3, 1, 1),
            lv.unsqueeze(0).unsqueeze(-1).unsqueeze(-1),
            vv.unsqueeze(0).unsqueeze(-1).unsqueeze(-1),
            ev.unsqueeze(0).unsqueeze(-1).unsqueeze(-1),
        )

    diag_mv = compute_barrier_diagnostics(
        *_to_spatial(n_t, l_t, v_t, e_t), single_view=False, use_fallback_4th_col=False, cfg=cfg
    )
    sv_idx = [i for i, vi in enumerate(view_indices) if vi == 0]
    diag_sv = compute_barrier_diagnostics(
        *_to_spatial(n_t, l_t[sv_idx], v_t[sv_idx], e_t[sv_idx]),
        single_view=True,
        use_fallback_4th_col=False,
        cfg=cfg,
    )
    n_p8, l_p8, v_p8, e_p8 = _build_random_p8_geometry(n_views=8, n_leds=45, seed=seed + 10)
    diag_p8 = compute_barrier_diagnostics(
        *_to_spatial(n_p8, l_p8, v_p8, e_p8), single_view=False, use_fallback_4th_col=False, cfg=cfg
    )
    check_eps_d = bool(
        diag_mv["eps_d_nominal"] <= 0.005
        and diag_mv["kappa_d"] >= 0.30
        and diag_p8["eps_d_nominal"] <= 0.005
        and diag_p8["kappa_d"] >= 0.30
    )

    # 2) Calibration globale des gains LED (+/- 20 % -> erreur <= 2 % sur LED observees)
    batch_gain = sim.sample_batch(batch_size=2, k_obs=45, scenario="t0_gain_calibration", seed=seed + 1)
    _, gains_hat, _ = calibrate_led_gains(
        batch_gain.radiance,
        batch_gain.irradiance,
        batch_gain.light_dirs,
        batch_gain.normals_mesh,
        batch_gain.valid_mask,
        batch_gain.led_ids,
        cfg=cfg,
        view_ids=batch_gain.view_ids,
    )
    true_gains = batch_gain.meta.get("true_gains")
    if true_gains is not None:
        tg = torch.as_tensor(true_gains, dtype=torch.float32)
        if tg.ndim == 1:
            tg = tg.unsqueeze(0).expand(gains_hat.shape[0], -1)
        rel_errs = []
        for b_i in range(gains_hat.shape[0]):
            ids_b = batch_gain.led_ids[b_i]
            pres = torch.unique(ids_b[ids_b >= 0])
            pres = pres[pres < min(tg.shape[-1], gains_hat.shape[-1])]
            if pres.numel() == 0:
                continue
            tg_b = tg[b_i, pres]
            gh_b = gains_hat[b_i, pres]
            tg_norm = tg_b / torch.exp(torch.log(tg_b.clamp_min(1e-6)).mean())
            gh_norm = gh_b / torch.exp(torch.log(gh_b.clamp_min(1e-6)).mean())
            rel_errs.append((gh_norm - tg_norm).abs() / tg_norm)
        if rel_errs:
            all_err = torch.cat(rel_errs)
            gain_rel_err = float(all_err.max().item())
            gain_med_err = float(all_err.median().item())
        else:
            gain_rel_err = float("nan")
            gain_med_err = float("nan")
    else:
        gain_rel_err = float("nan")
        gain_med_err = float("nan")
    check_gains = bool(math.isfinite(gain_rel_err) and gain_rel_err <= 0.02)

    # 3) Oracle D^2 unifie : zero etiquette double, classes non vides, disjointness stricte
    batch_mix = sim.sample_batch(batch_size=12, k_obs=32, scenario="mixed", seed=seed + 2)
    labels_np = batch_mix.edge_labels.detach().cpu().numpy()
    d2_np = batch_mix.edge_d2_ref.detach().cpu().numpy()
    valid_set = {LABEL_IGNORE, LABEL_J, LABEL_C, LABEL_U}
    all_valid_vals = set(np.unique(labels_np).tolist()).issubset(valid_set)
    cnt_j = int((labels_np == LABEL_J).sum())
    cnt_c = int((labels_np == LABEL_C).sum())
    cnt_u = int((labels_np == LABEL_U).sum())
    non_empty_classes = bool(cnt_j > 0 and cnt_c > 0 and cnt_u > 0)
    u_consistent = bool(np.all(labels_np[d2_np < 9.0] == LABEL_U)) if np.any(d2_np < 9.0) else False
    ign_consistent = (
        bool(np.all(labels_np[(d2_np >= 9.0) & (d2_np < 16.0)] == LABEL_IGNORE))
        if np.any((d2_np >= 9.0) & (d2_np < 16.0))
        else True
    )
    jc_observable = bool(np.all(d2_np[(labels_np == LABEL_J) | (labels_np == LABEL_C)] >= 16.0))
    check_oracle = bool(all_valid_vals and non_empty_classes and u_consistent and ign_consistent and jc_observable)

    # 4) Lemme F1-4 : faux relief imprime verni < 5 % d'un tissage 10 deg (et tissage non nul !)
    batch_f14 = sim.sample_batch(batch_size=2, k_obs=30, scenario="t0_glossy_print_vs_weave", seed=seed + 3)
    g_hat, _, m_valid = extract_micro_slope(
        batch_f14.radiance,
        batch_f14.irradiance,
        batch_f14.light_dirs,
        batch_f14.normals_mesh,
        batch_f14.valid_mask,
        pixel_size_mm=batch_f14.pixel_size_mm,
        tangent_u=batch_f14.tangent_u,
        tangent_v=batch_f14.tangent_v,
        cfg=cfg,
    )
    idx_print = int(batch_f14.meta.get("print_index", 0))
    idx_weave = int(batch_f14.meta.get("weave_index", 1))
    margin = 8
    g_inner = g_hat[:, :, margin:-margin, margin:-margin]
    v_inner = m_valid[:, 0, margin:-margin, margin:-margin] > 0.5
    g_norm = torch.linalg.norm(g_inner, dim=1)
    print_rms = (
        float(torch.sqrt((g_norm[idx_print][v_inner[idx_print]] ** 2).mean()).item())
        if v_inner[idx_print].any()
        else float("nan")
    )
    weave_rms = (
        float(torch.sqrt((g_norm[idx_weave][v_inner[idx_weave]] ** 2).mean()).item())
        if v_inner[idx_weave].any()
        else float("nan")
    )
    tan_10 = math.tan(math.radians(10.0))  # ~0.1763
    f14_ratio = float(print_rms / max(weave_rms, 1e-8))
    weave_non_trivial = bool(math.isfinite(weave_rms) and (0.25 * tan_10 <= weave_rms <= 2.5 * tan_10))
    check_f14 = bool(math.isfinite(f14_ratio) and f14_ratio < 0.05 and weave_non_trivial)

    # 5) Multi-rebonds intra-trame noir (0.1) vs blanc (0.9)
    batch_mb = sim.sample_batch(batch_size=2, k_obs=30, scenario="t0_multibounce_bw", seed=seed + 4)
    idx_blk = int(batch_mb.meta.get("black_index", 0))
    idx_wht = int(batch_mb.meta.get("white_index", 1))
    rad_mb = batch_mb.radiance.mean(dim=2)
    c_black = float(
        (
            rad_mb[idx_blk, :, margin:-margin, margin:-margin].std(dim=(-2, -1))
            / rad_mb[idx_blk, :, margin:-margin, margin:-margin].mean(dim=(-2, -1)).clamp_min(1e-6)
        )
        .mean()
        .item()
    )
    c_white = float(
        (
            rad_mb[idx_wht, :, margin:-margin, margin:-margin].std(dim=(-2, -1))
            / rad_mb[idx_wht, :, margin:-margin, margin:-margin].mean(dim=(-2, -1)).clamp_min(1e-6)
        )
        .mean()
        .item()
    )
    mb_ratio = float(c_black / max(c_white, 1e-8))
    check_mb = bool(1.15 <= mb_ratio <= 2.5)

    passed = bool(check_eps_d and check_gains and check_oracle and check_f14 and check_mb)
    result = {
        "passed": passed,
        "checks": {
            "eps_d_le_0_5pct_martine_and_p8": check_eps_d,
            "led_gains_le_2pct": check_gains,
            "oracle_d2_disjoint": check_oracle,
            "lemma_f14_lt_5pct": check_f14,
            "multibounce_damping": check_mb,
        },
        "metrics": {
            "barrier_multiview": diag_mv,
            "barrier_singleview": diag_sv,
            "barrier_p8_45leds": diag_p8,
            "gain_max_rel_err": gain_rel_err,
            "gain_med_rel_err": gain_med_err,
            "f14_print_rms": print_rms,
            "f14_weave_rms": weave_rms,
            "f14_weave_non_trivial": weave_non_trivial,
            "f14_print_to_weave_ratio": f14_ratio,
            "multibounce_black_contrast": c_black,
            "multibounce_white_contrast": c_white,
            "multibounce_black_to_white_ratio": mb_ratio,
            "oracle_label_counts": {
                "J": cnt_j,
                "C": cnt_c,
                "U": cnt_u,
                "IGNORE": int((labels_np == LABEL_IGNORE).sum()),
            },
        },
    }
    _save_json(result, out_path)
    return result


def _grid_graph(h: int, w: int, step_mm: float = 0.5) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Construit un graphe grille 4-voisin (edges_uv, edge_lengths, node_coords_mm)."""
    edges = []
    for y in range(h):
        for x in range(w):
            u = y * w + x
            if x + 1 < w:
                edges.append((u, u + 1))
            if y + 1 < h:
                edges.append((u, u + w))
    edges_uv = np.asarray(edges, dtype=np.int64)
    edge_lengths = np.full(len(edges_uv), step_mm, dtype=np.float64)
    yy, xx = np.meshgrid(np.arange(h) * step_mm, np.arange(w) * step_mm, indexing="ij")
    coords = np.stack([yy.ravel(), xx.ravel()], axis=1).astype(np.float64)
    return edges_uv, edge_lengths, coords


def run_smoke_t4(
    trials: int = 10,
    brute_force_trials: int = 200,
    out_path: str | None = None,
    seed: int = 0,
) -> dict[str, Any]:
    """Execute le test CPU T4 : Theoremes 1-4 (couts + solveur), bois, bande 3 mm, recoloration."""
    from .multicut import compute_edge_costs, segment_with_albedo_guard, solve_multicut

    rng = np.random.default_rng(seed)
    cfg = GuardConfig()

    # 1) Force brute 3x3 (21 147 partitions) : Theoremes 1-3 + verification solveur Multicut
    edges_3, lengths_3, coords_3 = _grid_graph(3, 3, step_mm=1.0)
    parts_list: list[tuple[int, ...]] = []
    lab = [0] * 9

    def _gen_parts(i: int, m: int) -> None:
        if i == 9:
            parts_list.append(tuple(lab))
            return
        for k in range(m + 1):
            lab[i] = k
            _gen_parts(i + 1, max(m, k + 1))

    _gen_parts(1, 1)
    parts = np.asarray(parts_list, dtype=np.int8)
    cut_mat = parts[:, edges_3[:, 0]] != parts[:, edges_3[:, 1]]
    n_cut = cut_mat.sum(axis=1)

    bf_violations = 0
    bf_solver_violations = 0
    bf_min_margin = float("inf")
    solver_opt_gaps: list[float] = []
    for t_idx in range(brute_force_trials):
        p = rng.dirichlet([0.7, 0.7, 0.7], size=len(edges_3))
        a = rng.uniform(0.0, 1.0, size=len(edges_3))
        cert = (p[:, LABEL_J] >= cfg.tau_j) & (p[:, LABEL_U] <= cfg.tau_u)
        folded = rng.uniform(0.0, cfg.s_max, size=len(edges_3)) * cert
        costs = compute_edge_costs(p, cert, lengths_3, a, folded_support=folded, cfg=cfg)
        no_cert = (~(cut_mat & cert[None, :]).any(axis=1)) & (n_cut > 0)
        if np.any(no_cert):
            part_costs = cut_mat[no_cert] @ costs
            if np.any(part_costs <= 0.0):
                bf_violations += 1
            bf_min_margin = min(bf_min_margin, float((part_costs / n_cut[no_cert]).min()))
        # Verification du solveur Multicut contre l'optimum exact sur 40 tirages
        if t_idx < min(40, brute_force_trials):
            pred_lab, _ = solve_multicut(9, edges_3, costs)
            pred_cut = pred_lab[edges_3[:, 0]] != pred_lab[edges_3[:, 1]]
            pred_cost = float(costs[pred_cut].sum())
            opt_cost = float((cut_mat @ costs).min())
            solver_opt_gaps.append(pred_cost - opt_cost)
            if pred_cut.any() and not (pred_cut & cert).any():
                bf_solver_violations += 1

    # 2) Cas bois (rampe continue avec veines proches du seuil tau_j mais non certifiees par budget/veto ou isolees)
    h_w, w_w = 16, 16
    edges_w, lengths_w, coords_w = _grid_graph(h_w, w_w, step_mm=1.0)
    wood_splits = 0
    for _ in range(trials):
        probs = np.zeros((len(edges_w), 3), dtype=np.float64)
        # Veines douces : quelques aretes montent jusqu'a 0.50-0.72 mais restent sous le budget ou non fermees
        probs[:, LABEL_J] = rng.uniform(0.02, 0.20, size=len(edges_w))
        vein_idx = rng.choice(len(edges_w), size=max(1, len(edges_w) // 12), replace=False)
        probs[vein_idx, LABEL_J] = rng.uniform(0.50, 0.72, size=len(vein_idx))
        probs[:, LABEL_U] = rng.uniform(0.05, 0.20, size=len(edges_w))
        probs[:, LABEL_C] = np.clip(1.0 - probs[:, LABEL_J] - probs[:, LABEL_U], 0.01, 1.0)
        probs /= probs.sum(axis=1, keepdims=True)
        delta_e = rng.uniform(0.0, 0.012, size=len(edges_w))
        albedo_c = rng.uniform(0.0, 0.8, size=len(edges_w))
        sigma_e = np.full(len(edges_w), 0.008)
        ramp = coords_w[:, 1:2] / max(w_w, 1)
        desc = np.concatenate([ramp, rng.normal(0.0, 0.05, size=(h_w * w_w, 7))], axis=1)
        res = segment_with_albedo_guard(
            probs_jcu=probs,
            edges_uv=edges_w,
            edge_lengths=lengths_w,
            node_coords_mm=coords_w,
            descriptors=desc,
            delta_e=delta_e,
            albedo_contrast=albedo_c,
            sigma_e=sigma_e,
            eps_tot=0.01,
            n_nodes=h_w * w_w,
            grid_shape=(h_w, w_w),
            cfg=cfg,
        )
        if res.k_final > 1:
            wood_splits += 1

    # 3) Cas bande etroite 3 mm + Theoreme 4 (recoloration incluant aretes certifiees et proches du seuil)
    h_b, w_b = 16, 24
    edges_b, lengths_b, coords_b = _grid_graph(h_b, w_b, step_mm=0.5)
    gt_band = np.zeros((h_b, w_b), dtype=np.int64)
    gt_band[:, 9:15] = 1  # 6 sites * 0.5 mm = 3.0 mm
    gt_flat = gt_band.ravel()
    is_band_edge = gt_flat[edges_b[:, 0]] != gt_flat[edges_b[:, 1]]

    band_ious: list[float] = []
    recol_k_mismatches = 0
    recol_min_ari = 1.0
    th4_violations = 0
    for _ in range(trials):
        probs = np.zeros((len(edges_b), 3), dtype=np.float64)
        probs[is_band_edge, LABEL_J] = rng.uniform(0.82, 0.96, size=int(is_band_edge.sum()))
        probs[is_band_edge, LABEL_U] = rng.uniform(0.01, 0.05, size=int(is_band_edge.sum()))
        probs[is_band_edge, LABEL_C] = 1.0 - probs[is_band_edge, LABEL_J] - probs[is_band_edge, LABEL_U]

        n_in = int((~is_band_edge).sum())
        probs[~is_band_edge, LABEL_J] = rng.uniform(0.01, 0.15, size=n_in)
        probs[~is_band_edge, LABEL_U] = rng.uniform(0.05, 0.25, size=n_in)
        probs[~is_band_edge, LABEL_C] = 1.0 - probs[~is_band_edge, LABEL_J] - probs[~is_band_edge, LABEL_U]

        # Saut franc > 2 * B_e + z * sigma sur la bande
        delta_e = np.where(is_band_edge, rng.uniform(0.18, 0.28, size=len(edges_b)), rng.uniform(0.0, 0.005, size=len(edges_b)))
        sigma_e = np.full(len(edges_b), 0.005)
        desc = np.zeros((h_b * w_b, 8), dtype=np.float64)
        desc[gt_flat == 0] = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        desc[gt_flat == 1] = np.array([0.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        desc += rng.normal(0.0, 0.08, size=desc.shape)

        # Jumeau 0 : a = 0 ; Jumeau 1 : contraste fort orthogonal + sur frontiere certifiee
        albedo_0 = np.zeros(len(edges_b), dtype=np.float64)
        color_zone = (np.arange(h_b)[:, None] >= h_b // 2).astype(np.int64) * np.ones((1, w_b), dtype=np.int64)
        cf = color_zone.ravel()
        albedo_1 = np.where((cf[edges_b[:, 0]] != cf[edges_b[:, 1]]) | is_band_edge, 0.95, 0.15)

        res0 = segment_with_albedo_guard(
            probs_jcu=probs,
            edges_uv=edges_b,
            edge_lengths=lengths_b,
            node_coords_mm=coords_b,
            descriptors=desc,
            delta_e=delta_e,
            albedo_contrast=albedo_0,
            sigma_e=sigma_e,
            eps_tot=0.01,
            n_nodes=h_b * w_b,
            grid_shape=(h_b, w_b),
            cfg=cfg,
        )
        res1 = segment_with_albedo_guard(
            probs_jcu=probs,
            edges_uv=edges_b,
            edge_lengths=lengths_b,
            node_coords_mm=coords_b,
            descriptors=desc,
            delta_e=delta_e,
            albedo_contrast=albedo_1,
            sigma_e=sigma_e,
            eps_tot=0.01,
            n_nodes=h_b * w_b,
            grid_shape=(h_b, w_b),
            cfg=cfg,
        )
        # Theoreme 4 : K_stage2 == K_stage1 pour chaque jumeau
        if len(np.unique(res0.labels_stage2)) != res0.k_stage1 or len(np.unique(res1.labels_stage2)) != res1.k_stage1:
            th4_violations += 1
        ev = evaluate_segmentation(res0.labels_final, gt_band)
        band_ious.append(ev["iou_per_class"].get(1, 0.0))
        stab = evaluate_recoloration_stability(res0.labels_final, res1.labels_final)
        recol_min_ari = min(recol_min_ari, stab["ari_twins"])
        if not stab["k_identical"] or res0.k_stage1 != res1.k_stage1:
            recol_k_mismatches += 1

    band_low_iou_count = sum(1 for v in band_ious if v < 0.70)
    check_bf = bool(bf_violations == 0 and bf_solver_violations == 0 and bf_min_margin >= cfg.m0 - 1e-9)
    check_th4 = bool(th4_violations == 0)
    check_wood = bool(wood_splits <= max(1, trials // 10))
    check_band = bool(band_low_iou_count == 0 and float(np.mean(band_ious)) >= 0.90)
    check_recol = bool(recol_k_mismatches == 0 and recol_min_ari >= 0.95)
    passed = bool(check_bf and check_th4 and check_wood and check_band and check_recol)

    result = {
        "passed": passed,
        "checks": {
            "theorems_1_3_brute_force_and_solver": check_bf,
            "theorem_4_two_stage_guard": check_th4,
            "wood_not_split": check_wood,
            "narrow_band_3mm_preserved": check_band,
            "recoloration_twins_invariant": check_recol,
        },
        "metrics": {
            "brute_force_trials": brute_force_trials,
            "brute_force_violations": bf_violations,
            "solver_uncertified_cut_violations": bf_solver_violations,
            "solver_mean_opt_gap": float(np.mean(solver_opt_gaps)) if solver_opt_gaps else 0.0,
            "brute_force_min_margin": bf_min_margin,
            "theorem_4_violations": th4_violations,
            "wood_splits": wood_splits,
            "wood_trials": trials,
            "band_mean_iou": float(np.mean(band_ious)),
            "band_min_iou": float(np.min(band_ious)),
            "band_low_iou_count": band_low_iou_count,
            "recoloration_k_mismatches": recol_k_mismatches,
            "recoloration_min_ari": recol_min_ari,
        },
    }
    _save_json(result, out_path)
    return result


def run_overfit(
    steps: int = 40,
    batch_size: int = 4,
    k_obs: int = 16,
    lr: float = 3e-3,
    seed: int = 42,
    out_path: str | None = None,
) -> dict[str, Any]:
    """Overfit sur 1 mini-lot CPU (loss qui descend, gradients propres sans NaN)."""
    from .barrier import PhysicalBarrier
    from .donnees_io import training_path_guard
    from .model import SharedPyrStencilNet, compute_training_loss
    from .simulator import GPUMicroSimulator, MicroSimulatorConfig

    _set_seed(seed)
    t0 = time.perf_counter()
    with training_path_guard():
        sim = GPUMicroSimulator(MicroSimulatorConfig(k_obs=k_obs), device="cpu", seed=seed)
        batch = sim.sample_batch(batch_size=batch_size, k_obs=k_obs, scenario="mixed", seed=seed)

        barrier = PhysicalBarrier(BarrierConfig())
        with torch.no_grad():
            b_out = barrier(batch, use_recol=False, apply_gain_calibration=False)
            b_out_recol = (
                barrier(
                    batch,
                    use_recol=True,
                    apply_gain_calibration=False,
                    frozen_gains=b_out.gains_hat,
                    frozen_normals=b_out.normal_hat,
                )
                if batch.radiance_recol is not None
                else None
            )

        model = SharedPyrStencilNet(ModelConfig())
        optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
        losses: list[float] = []
        nan_detected = False
        max_grad_norm = 0.0

        for _ in range(steps):
            optimizer.zero_grad(set_to_none=True)
            pred = model(
                features=b_out.features,
                valid_mask=batch.valid_mask,
                geom_film=batch.geom_film,
                edge_coords=batch.edge_coords,
                pixel_size_mm=batch.pixel_size_mm,
                compute_predictive=True,
            )
            pred_recol = None
            if b_out_recol is not None:
                pred_recol = model(
                    features=b_out_recol.features,
                    valid_mask=batch.valid_mask,
                    geom_film=batch.geom_film,
                    edge_coords=batch.edge_coords,
                    pixel_size_mm=batch.pixel_size_mm,
                    compute_predictive=False,
                )
            loss, _ = compute_training_loss(pred, batch, b_out, pred_recol=pred_recol)
            if not torch.isfinite(loss):
                nan_detected = True
                break
            loss.backward()
            grad_norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=5.0).item())
            if not math.isfinite(grad_norm):
                nan_detected = True
                break
            max_grad_norm = max(max_grad_norm, grad_norm)
            optimizer.step()
            losses.append(float(loss.item()))

    elapsed = time.perf_counter() - t0
    loss_init = losses[0] if losses else float("nan")
    loss_final = losses[-1] if losses else float("nan")
    passed = bool(not nan_detected and len(losses) == steps and loss_final < 0.65 * loss_init)
    result = {
        "passed": passed,
        "steps": steps,
        "batch_size": batch_size,
        "k_obs": k_obs,
        "loss_init": loss_init,
        "loss_final": loss_final,
        "loss_ratio": float(loss_final / max(loss_init, 1e-8)),
        "nan_detected": nan_detected,
        "max_grad_norm": max_grad_norm,
        "elapsed_s": elapsed,
    }
    _save_json(result, out_path)
    return result


def run_bench_sim(
    device: str = "cpu",
    batch_size: int = 16,
    k_obs: int = 32,
    steps: int = 20,
    seed: int = 0,
    out_path: str | None = None,
) -> dict[str, Any]:
    """Mesure le debit reel du micro-simulateur F2 (chartes/s) et la VRAM pic."""
    from .barrier import PhysicalBarrier
    from .donnees_io import training_path_guard
    from .simulator import GPUMicroSimulator, MicroSimulatorConfig

    dev = torch.device(device)
    _set_seed(seed)
    with training_path_guard():
        sim = GPUMicroSimulator(MicroSimulatorConfig(k_obs=k_obs), device=dev, seed=seed)
        barrier = PhysicalBarrier(BarrierConfig()).to(dev)

        if dev.type == "cuda":
            torch.cuda.reset_peak_memory_stats(dev)

        # Warmup
        _ = sim.sample_batch(batch_size=batch_size, k_obs=k_obs, scenario="mixed")
        if dev.type == "cuda":
            torch.cuda.synchronize(dev)

        # 1) Simulateur seul
        t0 = time.perf_counter()
        for _ in range(steps):
            batch = sim.sample_batch(batch_size=batch_size, k_obs=k_obs, scenario="mixed")
        if dev.type == "cuda":
            torch.cuda.synchronize(dev)
        t_sim = time.perf_counter() - t0

        # 2) Simulateur + barriere F1
        t1 = time.perf_counter()
        with torch.no_grad():
            for _ in range(steps):
                batch = sim.sample_batch(batch_size=batch_size, k_obs=k_obs, scenario="mixed")
                _ = barrier(batch, use_recol=False, apply_gain_calibration=False)
        if dev.type == "cuda":
            torch.cuda.synchronize(dev)
        t_sim_f1 = time.perf_counter() - t1

    total_charts = batch_size * steps
    peak_vram_mb = (
        float(torch.cuda.max_memory_allocated(dev) / (1024 ** 2))
        if dev.type == "cuda"
        else 0.0
    )
    result = {
        "device": str(dev),
        "gpu_name": torch.cuda.get_device_name(dev) if dev.type == "cuda" else "cpu",
        "batch_size": batch_size,
        "k_obs": k_obs,
        "steps": steps,
        "total_charts": total_charts,
        "sim_elapsed_s": t_sim,
        "sim_charts_per_s": float(total_charts / max(t_sim, 1e-9)),
        "sim_plus_f1_elapsed_s": t_sim_f1,
        "sim_plus_f1_charts_per_s": float(total_charts / max(t_sim_f1, 1e-9)),
        "peak_vram_mb": peak_vram_mb,
    }
    _save_json(result, out_path)
    return result


@torch.no_grad()
def evaluate_smoke_scenarios(
    model: torch.nn.Module,
    barrier: torch.nn.Module,
    sim: Any,
    device: torch.device,
    eval_batches: int = 16,
    batch_size: int = 8,
    k_obs: int = 32,
    amp: bool = False,
    seed: int = 1000,
    guard_cfg: GuardConfig | None = None,
) -> dict[str, Any]:
    """Evalue le modele sur T1 (veines vs marche), T2 (imprimes vernis & trame N/B), T3 (bande aveugle)."""
    from .model import adjust_logits_for_prior
    from .simulator import ARCH_BW, ARCH_PRINT

    g_cfg = guard_cfg or GuardConfig()
    model.eval()
    out: dict[str, Any] = {}
    amp_enabled = bool(amp and device.type == "cuda")
    amp_dtype = torch.bfloat16 if (amp_enabled and torch.cuda.is_bf16_supported()) else torch.float16

    for tag, scenario in (
        ("T1_veins_vs_step", "t1_veins_vs_step"),
        ("T2_glossy_and_bw_weave", "t2_glossy_prints_and_bw_weave"),
        ("T3_blind_band_single_view", "t3_blind_band_single_view"),
    ):
        all_probs = []
        all_labels = []
        sub_probs: dict[int, list[np.ndarray]] = {ARCH_PRINT: [], ARCH_BW: []}
        sub_labels: dict[int, list[np.ndarray]] = {ARCH_PRINT: [], ARCH_BW: []}
        for i in range(eval_batches):
            batch = sim.sample_batch(batch_size=batch_size, k_obs=k_obs, scenario=scenario, seed=seed + i)
            b_out = barrier(batch, use_recol=False, apply_gain_calibration=False)
            with torch.amp.autocast(device_type=device.type, dtype=amp_dtype, enabled=amp_enabled):
                pred = model(
                    features=b_out.features,
                    valid_mask=batch.valid_mask,
                    geom_film=batch.geom_film,
                    edge_coords=batch.edge_coords,
                    pixel_size_mm=batch.pixel_size_mm,
                    compute_predictive=False,
                )
            adj_probs = torch.softmax(adjust_logits_for_prior(pred.logits_jcu.detach().float()), dim=-1)
            probs_np = adj_probs.cpu().numpy()
            labels_np = batch.edge_labels.detach().cpu().numpy()
            all_probs.append(probs_np.reshape(-1, 3))
            all_labels.append(labels_np.reshape(-1))
            if tag == "T2_glossy_and_bw_weave" and batch.group_ids is not None:
                gids = batch.group_ids.detach().cpu().numpy()
                for gid in (ARCH_PRINT, ARCH_BW):
                    sel = gids == gid
                    if np.any(sel):
                        sub_probs[gid].append(probs_np[sel].reshape(-1, 3))
                        sub_labels[gid].append(labels_np[sel].reshape(-1))
        probs_cat = np.concatenate(all_probs, axis=0)
        labels_cat = np.concatenate(all_labels, axis=0)
        out[tag] = evaluate_jcu_metrics(probs_cat, labels_cat, guard_cfg=g_cfg)
        if tag == "T2_glossy_and_bw_weave":
            for sub_name, gid in (("T2_print", ARCH_PRINT), ("T2_bw", ARCH_BW)):
                if sub_probs[gid]:
                    out[sub_name] = evaluate_jcu_metrics(
                        np.concatenate(sub_probs[gid], axis=0),
                        np.concatenate(sub_labels[gid], axis=0),
                        guard_cfg=g_cfg,
                    )

    t1_auc = out["T1_veins_vs_step"].get("auc_j_vs_c", float("nan"))
    t2_false_j = out["T2_glossy_and_bw_weave"].get("false_j_on_c", float("nan"))
    t2_false_cert = out["T2_glossy_and_bw_weave"].get("false_cert_on_c", float("nan"))
    t2_print_false_j = out.get("T2_print", {}).get("false_j_on_c", float("nan"))
    t2_print_false_cert = out.get("T2_print", {}).get("false_cert_on_c", float("nan"))
    t2_bw_false_j = out.get("T2_bw", {}).get("false_j_on_c", float("nan"))
    t2_bw_false_cert = out.get("T2_bw", {}).get("false_cert_on_c", float("nan"))
    t3_false_jc = out["T3_blind_band_single_view"].get("false_jc_high_conf_on_u", float("nan"))
    t3_false_cert = out["T3_blind_band_single_view"].get("false_cert_on_u", float("nan"))
    composite = float("nan")
    if math.isfinite(t1_auc) and math.isfinite(t2_false_j) and math.isfinite(t2_false_cert) and math.isfinite(t3_false_cert):
        composite = float(
            t1_auc
            - 0.5 * max(0.0, t2_false_j - 0.05)
            - 0.5 * max(0.0, t2_false_cert - 0.05)
            - 1.0 * t3_false_cert
        )
    out["gates"] = {
        "T1_auc_gt_0_85": bool(math.isfinite(t1_auc) and t1_auc > 0.85),
        "T2_false_j_lt_0_10": bool(math.isfinite(t2_false_j) and t2_false_j < 0.10 and t2_false_cert < 0.10),
        "T3_false_jc_lt_0_05": bool(math.isfinite(t3_false_jc) and t3_false_jc < 0.05 and t3_false_cert < 0.05),
        "t1_auc": t1_auc,
        "t2_false_j": t2_false_j,
        "t2_false_cert": t2_false_cert,
        "t2_print_false_j": t2_print_false_j,
        "t2_print_false_cert": t2_print_false_cert,
        "t2_bw_false_j": t2_bw_false_j,
        "t2_bw_false_cert": t2_bw_false_cert,
        "t3_false_jc_high_conf": t3_false_jc,
        "t3_false_cert": t3_false_cert,
        "composite_score": composite,
    }
    model.train()
    return out


def _cast_pred_float(pred: Any) -> Any:
    """Convertit les tenseurs d'EdgePrediction en float32 avant calcul de la perte hors autocast."""
    from .types import EdgePrediction

    return EdgePrediction(
        logits_jcu=pred.logits_jcu.float(),
        probs_jcu=pred.probs_jcu.float(),
        jump_pred=pred.jump_pred.float(),
        slope_pred=pred.slope_pred.float(),
        site_descriptors=pred.site_descriptors.float(),
        pred_mean=pred.pred_mean.float() if pred.pred_mean is not None else None,
        pred_scale=pred.pred_scale.float() if pred.pred_scale is not None else None,
        pred_mask=pred.pred_mask,
    )


def run_train(
    device: str = "cpu",
    steps: int = 500,
    batch_size: int = 16,
    k_obs: int = 32,
    random_k: bool = True,
    lr: float = 3e-4,
    seed: int = 42,
    amp: bool = False,
    checkpoint_every: int = 200,
    eval_every: int | None = None,
    resume: str = "auto",
    out_dir: str = "runs/train_v1",
    eval_batches: int = 16,
    max_minutes: float | None = None,
) -> dict[str, Any]:
    """Entrainement V1 reprenable sur F2 (P8 K variable, perte en float32, checkpoints atomiques)."""
    from .barrier import PhysicalBarrier
    from .donnees_io import training_path_guard
    from .model import SharedPyrStencilNet, compute_training_loss
    from .simulator import ARCH_BW, ARCH_PRINT, GPUMicroSimulator, MicroSimulatorConfig

    dev = torch.device(device)
    _set_seed(seed)
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    ckpt_last = out_p / "checkpoint_last.pt"
    ckpt_best = out_p / "checkpoint_best.pt"
    metrics_jsonl = out_p / "metrics_history.jsonl"
    eval_interval = max(1, int(eval_every)) if eval_every is not None else max(1, int(checkpoint_every))

    b_cfg = BarrierConfig()
    m_cfg = ModelConfig()
    s_cfg = MicroSimulatorConfig(k_obs=k_obs)

    barrier = PhysicalBarrier(b_cfg).to(dev)
    model = SharedPyrStencilNet(m_cfg).to(dev)
    if dev.type == "cuda":
        model.set_grad_checkpointing(True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(steps, 1), eta_min=lr * 0.05)
    group_weights = torch.full((NUM_GROUPS,), 1.0 / NUM_GROUPS, device=dev)

    amp_enabled = bool(amp and dev.type == "cuda")
    amp_dtype = torch.bfloat16 if (amp_enabled and torch.cuda.is_bf16_supported()) else torch.float16
    use_scaler = bool(amp_enabled and amp_dtype == torch.float16)
    scaler = torch.amp.GradScaler("cuda", enabled=use_scaler)

    start_step = 0
    best_t1_auc = -1.0
    best_score = -1e9

    resume_path: Path | None = None
    if resume == "auto":
        if ckpt_last.exists():
            resume_path = ckpt_last
    elif resume not in ("none", ""):
        rp = Path(resume)
        if not rp.exists():
            raise FileNotFoundError(f"Checkpoint de reprise introuvable : {rp}")
        resume_path = rp

    if resume_path is not None:
        state = torch.load(resume_path, map_location=dev, weights_only=False)
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        start_step = int(state.get("step", 0))
        if "scheduler" in state and state["scheduler"].get("T_max", 0) > start_step:
            scheduler.load_state_dict(state["scheduler"])
        else:
            for pg in optimizer.param_groups:
                pg["lr"] = lr
                pg["initial_lr"] = lr
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
                optimizer, T_max=max(steps - start_step, 1), eta_min=lr * 0.05
            )
        if "scaler" in state and state["scaler"] is not None and use_scaler:
            scaler.load_state_dict(state["scaler"])
        if "group_weights" in state:
            group_weights = state["group_weights"].to(dev)
        best_t1_auc = float(state.get("best_t1_auc", -1.0))
        best_score = float(state.get("best_score", -1e9))

    stop_requested = False

    def _handle_stop(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, _handle_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_stop)

    def _save_ckpt(path: Path, step_done: int) -> None:
        payload: dict[str, Any] = {
            "step": step_done,
            "model": model.state_dict(),
            "optimizer": optimizer.state_dict(),
            "scheduler": scheduler.state_dict(),
            "scaler": scaler.state_dict() if use_scaler else None,
            "group_weights": group_weights.detach().cpu(),
            "best_t1_auc": best_t1_auc,
            "best_score": best_score,
            "seed": seed,
            "torch_rng": torch.get_rng_state(),
            "barrier_cfg": asdict(b_cfg),
            "model_cfg": asdict(m_cfg),
            "sim_cfg": asdict(s_cfg),
        }
        _atomic_torch_save(payload, path)

    def _record_eval(step_done: int, ev: dict[str, Any]) -> None:
        nonlocal best_t1_auc, best_score
        g = ev["gates"]
        t1 = float(g.get("t1_auc", float("nan")))
        sc = float(g.get("composite_score", float("nan")))
        if math.isfinite(t1) and t1 > best_t1_auc:
            best_t1_auc = t1
        if math.isfinite(sc) and sc > best_score:
            best_score = sc
            _save_ckpt(ckpt_best, step_done)
        elif not ckpt_best.exists() and math.isfinite(t1):
            _save_ckpt(ckpt_best, step_done)
        entry = {
            "step": step_done,
            "elapsed_s": float(time.perf_counter() - t_start),
            "lr": float(scheduler.get_last_lr()[0]),
            "gates": g,
            "t1_ece": ev["T1_veins_vs_step"].get("ece", float("nan")),
            "t2_ece": ev["T2_glossy_and_bw_weave"].get("ece", float("nan")),
            "t3_acc": ev["T3_blind_band_single_view"].get("accuracy", float("nan")),
        }
        with metrics_jsonl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=_json_default) + "\n")
            fh.flush()
        print(
            f"[eval step {step_done:5d}] T1_auc={t1:.4f} | "
            f"T2={g['t2_false_j']*100:.1f}%(cert {g['t2_false_cert']*100:.1f}%) "
            f"[print={g['t2_print_false_j']*100:.1f}% bw={g['t2_bw_false_j']*100:.1f}%] | "
            f"T3_cert={g['t3_false_cert']*100:.2f}% | score={sc:.4f}",
            flush=True,
        )

    history: list[dict[str, Any]] = []
    t_start = time.perf_counter()
    if dev.type == "cuda":
        torch.cuda.reset_peak_memory_stats(dev)

    k_rng = np.random.default_rng(seed + 777 + start_step)
    k_choices = [12, 16, 24, 32, 48]
    last_done = start_step

    with training_path_guard():
        sim = GPUMicroSimulator(s_cfg, device=dev, seed=seed + start_step)
        model.train()
        for step in range(start_step, steps):
            if stop_requested:
                _save_ckpt(ckpt_last, last_done)
                break
            if max_minutes is not None and (time.perf_counter() - t_start) >= max_minutes * 60.0:
                _save_ckpt(ckpt_last, last_done)
                break

            k_cur = int(k_rng.choice(k_choices)) if random_k else k_obs
            batch = sim.sample_batch(batch_size=batch_size, k_obs=k_cur, scenario="mixed")
            # Priorise ARCH_BW (trame N/B) et ARCH_PRINT (imprimes vernis) dans les 6 jumeaux de L_inv
            recol_idx: torch.Tensor | None = None
            if batch.radiance_recol is not None and batch.is_recolor_positive is not None:
                pos_idx = torch.nonzero(batch.is_recolor_positive, as_tuple=False).flatten()
                if pos_idx.numel() > 0:
                    max_twins = min(6, int(pos_idx.numel()))
                    if batch.group_ids is not None:
                        g_pos = batch.group_ids[pos_idx]
                        is_hard = (g_pos == ARCH_BW) | (g_pos == ARCH_PRINT)
                        ordered = torch.cat([pos_idx[is_hard], pos_idx[~is_hard]], dim=0)
                    else:
                        ordered = pos_idx
                    recol_idx = ordered[:max_twins]
            with torch.no_grad():
                b_out = barrier(batch, use_recol=False, apply_gain_calibration=False)
                b_out_recol = (
                    barrier(
                        batch,
                        use_recol=True,
                        apply_gain_calibration=False,
                        frozen_gains=b_out.gains_hat,
                        frozen_normals=b_out.normal_hat,
                    )
                    if recol_idx is not None
                    else None
                )

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=dev.type, dtype=amp_dtype, enabled=amp_enabled):
                pred = model(
                    features=b_out.features,
                    valid_mask=batch.valid_mask,
                    geom_film=batch.geom_film,
                    edge_coords=batch.edge_coords,
                    pixel_size_mm=batch.pixel_size_mm,
                    compute_predictive=True,
                )
                pred_recol_sub = None
                if b_out_recol is not None and recol_idx is not None:
                    # Applique le meme masque d'observations tenues a part que `pred` pour isoler l'albedo pur
                    recol_valid_mask = batch.valid_mask[recol_idx]
                    if pred.pred_mask is not None:
                        hold_sub = pred.pred_mask[recol_idx]
                        keep_obs = torch.ones(
                            (int(recol_idx.numel()), int(batch.valid_mask.shape[1])),
                            dtype=torch.bool,
                            device=dev,
                        )
                        keep_obs.scatter_(1, hold_sub, False)
                        recol_valid_mask = recol_valid_mask & keep_obs[:, :, None, None]
                    pred_recol_sub = model(
                        features=b_out_recol.features[recol_idx],
                        valid_mask=recol_valid_mask,
                        geom_film=batch.geom_film[recol_idx],
                        edge_coords=batch.edge_coords[recol_idx],
                        pixel_size_mm=batch.pixel_size_mm,
                        compute_predictive=False,
                    )

            pred_f = _cast_pred_float(pred)
            loss, loss_info = compute_training_loss(
                pred_f,
                batch,
                b_out,
                pred_recol=None,
                group_weights=group_weights,
                cfg=m_cfg,
            )
            if pred_recol_sub is not None and recol_idx is not None:
                p_orig = pred_f.probs_jcu[recol_idx].clamp_min(1e-8)
                p_rec = pred_recol_sub.probs_jcu.float().clamp_min(1e-8)
                m_mix = 0.5 * (p_orig + p_rec)
                l_inv_sub = (
                    0.5
                    * (
                        (p_orig * (p_orig.log() - m_mix.log())).sum(-1)
                        + (p_rec * (p_rec.log() - m_mix.log())).sum(-1)
                    ).mean()
                )
                loss = loss + 0.5 * l_inv_sub
                loss_info["loss_inv"] = float(l_inv_sub.detach())
                loss_info["loss_total"] = float(loss.detach())

            if not torch.isfinite(loss):
                raise RuntimeError(f"Perte non finie au pas {step}: {loss_info}")

            if use_scaler:
                scaler.scale(loss).backward()
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
                scaler.step(optimizer)
                scaler.update()
            else:
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
                optimizer.step()
            scheduler.step()
            last_done = step + 1

            if last_done % max(1, min(50, checkpoint_every)) == 0 or last_done == start_step + 1:
                elapsed = time.perf_counter() - t_start
                charts_done = (last_done - start_step) * batch_size
                rec = {
                    "step": last_done,
                    "loss": float(loss.item()),
                    "lr": float(scheduler.get_last_lr()[0]),
                    "k_obs": k_cur,
                    "charts_per_s": float(charts_done / max(elapsed, 1e-6)),
                    **{k: v for k, v in loss_info.items() if isinstance(v, (int, float))},
                }
                history.append(rec)
                print(
                    f"[step {last_done:5d}/{steps}] loss={rec['loss']:.4f} "
                    f"jcu={rec.get('loss_jcu', float('nan')):.4f} "
                    f"inv={rec.get('loss_inv', 0.0):.4f} "
                    f"K={k_cur:2d} charts/s={rec['charts_per_s']:.1f}",
                    flush=True,
                )

            if last_done % checkpoint_every == 0 or last_done == steps:
                _save_ckpt(ckpt_last, last_done)
            if eval_batches > 0 and last_done < steps and (last_done % eval_interval == 0):
                ev_mid = evaluate_smoke_scenarios(
                    model, barrier, sim, dev,
                    eval_batches=max(4, eval_batches // 2),
                    batch_size=min(batch_size, 16),
                    k_obs=k_obs, amp=amp, seed=seed + 10000,
                )
                _record_eval(last_done, ev_mid)

        _save_ckpt(ckpt_last, last_done)

        eval_res = evaluate_smoke_scenarios(
            model,
            barrier,
            sim,
            dev,
            eval_batches=eval_batches,
            batch_size=min(batch_size, 16),
            k_obs=k_obs,
            amp=amp,
            seed=seed + 10000,
        )
        _record_eval(last_done, eval_res)

    elapsed_total = time.perf_counter() - t_start
    peak_vram_mb = (
        float(torch.cuda.max_memory_allocated(dev) / (1024 ** 2))
        if dev.type == "cuda"
        else 0.0
    )
    summary = {
        "device": str(dev),
        "gpu_name": torch.cuda.get_device_name(dev) if dev.type == "cuda" else "cpu",
        "steps_completed": last_done,
        "batch_size": batch_size,
        "k_obs_default": k_obs,
        "random_k": random_k,
        "elapsed_s": elapsed_total,
        "effective_charts_per_s": float(((last_done - start_step) * batch_size) / max(elapsed_total, 1e-6)),
        "peak_vram_mb": peak_vram_mb,
        "best_t1_auc": best_t1_auc,
        "best_score": best_score,
        "history_tail": history[-10:],
        "eval": eval_res,
        "checkpoint_last": str(ckpt_last),
        "checkpoint_best": str(ckpt_best),
        "metrics_history_jsonl": str(metrics_jsonl),
    }
    _save_json(summary, str(out_p / "summary.json"))
    return summary


def run_dry_run(
    jeu: str,
    objet: str,
    tier: str = "d8",
    pose: int = 0,
    patch_size: int = 64,
    stride: int = 2,
    checkpoint: str | None = None,
    out_path: str | None = None,
) -> dict[str, Any]:
    """Dry-run reel sur un objet MARTINE ou du banc (audit strict ZERO lecture verite/)."""
    from .barrier import PhysicalBarrier
    from .donnees_io import load_view_patch
    from .model import SharedPyrStencilNet, adjust_logits_for_prior, build_grid_edge_coords
    from .multicut import segment_with_albedo_guard

    t0 = time.perf_counter()

    # Audit runtime des ouvertures de fichiers : interdiction stricte de tout acces `verite`
    verite_opens: list[str] = []
    audit_active = True

    def _audit_verite(event: str, args: tuple[Any, ...]) -> None:
        if not audit_active:
            return
        if event == "open" and args:
            target = str(args[0]).replace("\\", "/").lower()
            if "/verite/" in target or target.endswith("/verite"):
                verite_opens.append(target)

    sys.addaudithook(_audit_verite)
    try:
        batch = load_view_patch(
            jeu=jeu,
            objet=objet,
            pose_idx=pose,
            tier=tier,
            patch_size=patch_size,
            auto_download=False,
        )
    finally:
        audit_active = False

    if verite_opens:
        raise RuntimeError(f"Fuite verite/ detectee lors de load_view_patch : {verite_opens}")
    if batch.site_material_ids is not None or batch.edge_labels is not None:
        raise RuntimeError("Fuite verite/ : site_material_ids ou edge_labels non nul en inference")

    b_cfg = BarrierConfig()
    m_cfg = ModelConfig()
    g_cfg = GuardConfig()
    barrier = PhysicalBarrier(b_cfg)
    model = SharedPyrStencilNet(m_cfg)
    checkpoint_loaded = False
    if checkpoint is not None:
        ckpt_p = Path(checkpoint)
        if not ckpt_p.exists():
            raise FileNotFoundError(f"Checkpoint introuvable : {ckpt_p}")
        state = torch.load(ckpt_p, map_location="cpu", weights_only=False)
        model.load_state_dict(state["model"])
        checkpoint_loaded = True
    model.eval()

    _, _, _, h, w = batch.radiance.shape
    edge_coords, edges_uv, edge_lengths = build_grid_edge_coords(h, w, stride=stride, device=batch.radiance.device)
    edge_lengths_mm = edge_lengths * batch.pixel_size_mm * stride

    with torch.no_grad():
        b_out = barrier(batch, use_recol=False, apply_gain_calibration=True)
        pred = model(
            features=b_out.features,
            valid_mask=batch.valid_mask,
            geom_film=batch.geom_film,
            edge_coords=edge_coords,
            pixel_size_mm=batch.pixel_size_mm,
            compute_predictive=True,
        )

    if not torch.isfinite(b_out.features).all():
        raise RuntimeError("NaN/Inf detecte dans la sortie de la barriere F1")
    if not torch.isfinite(pred.probs_jcu).all():
        raise RuntimeError("NaN/Inf detecte dans les probabilites JCU")

    # Extraction des grandeurs par site et propagation physique du bruit a + b*I
    hs, ws = (h + stride - 1) // stride, (w + stride - 1) // stride
    desc_sub = pred.site_descriptors[0, :, ::stride, ::stride].permute(1, 2, 0).reshape(-1, m_cfg.descriptor_dim).cpu().numpy()
    albedo_sub = b_out.albedo_hat[0, :, ::stride, ::stride].permute(1, 2, 0).reshape(-1, 3).cpu().numpy()
    res_sub = b_out.residual[0, :, :, ::stride, ::stride].cpu().numpy()  # [K, 3, hs, ws]
    rad_sub = batch.radiance[0, :, :, ::stride, ::stride].cpu().numpy()  # [K, 3, hs, ws]
    vmask_sub = batch.valid_mask[0, :, ::stride, ::stride].cpu().numpy()  # [K, hs, ws]

    k_dim = res_sub.shape[0]
    res_flat = res_sub.reshape(k_dim, 3, -1)       # [K, 3, N]
    rad_flat = rad_sub.reshape(k_dim, 3, -1)       # [K, 3, N]
    vmask_flat = vmask_sub.reshape(k_dim, -1)      # [K, N]
    d_sub = (
        batch.irradiance[0, :, ::stride, ::stride]
        * (batch.light_dirs[0, :, :, ::stride, ::stride] * b_out.normal_hat[0, None, :, ::stride, ::stride]).sum(dim=1).clamp_min(0.0)
    ).cpu().numpy().reshape(k_dim, -1)             # [K, N]

    noise_a = np.asarray(NOISE_A_DEFAULT, dtype=np.float64)[None, :, None]
    noise_b = np.asarray(NOISE_B_DEFAULT, dtype=np.float64)[None, :, None]
    # Le residu R = P W^{1/2} Y~ est deja blanchi en unites de bruit sigma_bar -> variance ~ 1 par obs valide
    w_geom = 1.0 / np.maximum(noise_a.mean() + noise_b.mean() * 0.5 * d_sub, 1e-12)  # [K, N]
    var_obs = np.maximum(noise_a + noise_b * np.maximum(rad_flat, 0.0), 1e-12)       # [K, 3, N]
    var_whitened = var_obs * w_geom[:, None, :]                                      # [K, 3, N]

    u_idx, v_idx = edges_uv[:, 0], edges_uv[:, 1]
    joint_valid = vmask_flat[:, u_idx] & vmask_flat[:, v_idx]  # [K, E]
    n_joint = np.maximum(joint_valid.sum(axis=0), 1)           # [E]

    # Ecart delta_e et bruit sigma_e normalises par ||W^{1/2} d||
    d_norm_e = np.sqrt(
        np.maximum(
            ((w_geom[:, u_idx] * d_sub[:, u_idx] ** 2 + w_geom[:, v_idx] * d_sub[:, v_idx] ** 2) * 0.5 * joint_valid).sum(axis=0),
            1e-12,
        )
    )
    diff_sq = (((res_flat[:, :, u_idx] - res_flat[:, :, v_idx]) ** 2) * joint_valid[:, None, :]).sum(axis=(0, 1))
    delta_e = np.sqrt(np.maximum(diff_sq, 0.0)) / d_norm_e
    var_diff = ((var_whitened[:, :, u_idx] + var_whitened[:, :, v_idx]) * joint_valid[:, None, :]).sum(axis=(0, 1))
    sigma_e = np.sqrt(np.maximum(var_diff, 1e-12)) / d_norm_e

    albedo_contrast = np.linalg.norm(albedo_sub[u_idx] - albedo_sub[v_idx], axis=1)
    albedo_norm = np.clip(albedo_contrast / np.maximum(np.linalg.norm(0.5 * (albedo_sub[u_idx] + albedo_sub[v_idx]), axis=1) + 0.1, 0.1), 0.0, 1.0)

    yy, xx = np.meshgrid(
        np.arange(hs) * batch.pixel_size_mm * stride,
        np.arange(ws) * batch.pixel_size_mm * stride,
        indexing="ij",
    )
    node_coords_mm = np.stack([yy.ravel(), xx.ravel()], axis=1).astype(np.float64)
    probs_np = (
        torch.softmax(adjust_logits_for_prior(pred.logits_jcu[0].float()), dim=-1).cpu().numpy()
        if checkpoint_loaded
        else pred.probs_jcu[0].cpu().numpy()
    )

    seg = segment_with_albedo_guard(
        probs_jcu=probs_np,
        edges_uv=edges_uv,
        edge_lengths=edge_lengths_mm,
        node_coords_mm=node_coords_mm,
        descriptors=desc_sub,
        delta_e=delta_e,
        albedo_contrast=albedo_norm,
        sigma_e=sigma_e,
        eps_tot=0.02,
        n_nodes=hs * ws,
        grid_shape=(hs, ws),
        cfg=g_cfg,
    )

    elapsed = time.perf_counter() - t0
    led_ids_valid = batch.led_ids[0][batch.led_ids[0] >= 0]
    n_unique_leds = int(torch.unique(led_ids_valid).numel()) if led_ids_valid.numel() > 0 else 0
    result = {
        "jeu": jeu,
        "objet": objet,
        "tier": tier,
        "pose": pose,
        "checkpoint_loaded": checkpoint_loaded,
        "radiance_shape": list(batch.radiance.shape),
        "n_obs_k": int(batch.radiance.shape[1]),
        "n_unique_leds": n_unique_leds,
        "pixel_size_mm": float(batch.pixel_size_mm),
        "basis_cols": int(b_out.basis_cols[0].item()) if b_out.basis_cols is not None else -1,
        "micro_slope_rms": float(torch.linalg.norm(b_out.micro_slope, dim=1).pow(2).mean().sqrt().item()),
        "valid_frac": float(batch.valid_mask.float().mean().item()),
        "mean_joint_obs_per_edge": float(n_joint.mean()),
        "k_stage1": seg.k_stage1,
        "k_final": seg.k_final,
        "certified_edge_frac": float(seg.certified_edges.mean()),
        "mean_p_u": float(probs_np[:, LABEL_U].mean()),
        "solver_used": seg.solver_used,
        "elapsed_s": elapsed,
        "verite_open_count": len(verite_opens),
    }
    _save_json(result, out_path)
    return result


def _slice_chart_batch(
    batch: ChartBatch, y0: int, y1: int, x0: int, x1: int, device: torch.device
) -> ChartBatch:
    """Decoupe spatialement un ChartBatch [B=1, ...] sur la tuile [y0:y1, x0:x1] et recalcule geom_film local."""
    from .merl import compute_geom_film

    rad = batch.radiance[:, :, :, y0:y1, x0:x1].to(device)
    irr = batch.irradiance[:, :, y0:y1, x0:x1].to(device)
    ld = batch.light_dirs[:, :, :, y0:y1, x0:x1].to(device)
    vd = batch.view_dirs[:, :, :, y0:y1, x0:x1].to(device)
    nm = batch.normals_mesh[:, :, y0:y1, x0:x1].to(device)
    vm = batch.valid_mask[:, :, y0:y1, x0:x1].to(device)
    kappa = batch.kappa.to(device)
    vids = batch.view_ids.to(device)
    is_single = 1.0 if int(torch.unique(vids[vids >= 0]).numel()) <= 1 else 0.0
    obs_valid = vm.any(dim=(-2, -1))
    # Moyenne locale ponderee par valid_mask pour les objets courbes (evite de moyenner la normale sur toute la sphere)
    w_px = vm.any(dim=1, keepdim=True).to(nm.dtype)  # [1, 1, th, tw]
    if float(w_px.sum()) > 0:
        nm_local = nm * w_px
    else:
        nm_local = nm
    geom_local = compute_geom_film(ld, vd, nm_local, irr, is_single, kappa, obs_valid=obs_valid)
    return ChartBatch(
        radiance=rad,
        irradiance=irr,
        light_dirs=ld,
        view_dirs=vd,
        normals_mesh=nm,
        valid_mask=vm,
        led_ids=batch.led_ids.to(device),
        view_ids=vids,
        geom_film=geom_local,
        kappa=kappa,
        pixel_size_mm=batch.pixel_size_mm,
        tangent_u=batch.tangent_u[:, :, y0:y1, x0:x1].to(device) if batch.tangent_u is not None else None,
        tangent_v=batch.tangent_v[:, :, y0:y1, x0:x1].to(device) if batch.tangent_v is not None else None,
        noise_a=batch.noise_a.to(device) if batch.noise_a is not None else None,
        noise_b=batch.noise_b.to(device) if batch.noise_b is not None else None,
        meta=batch.meta,
    )


def _save_eval_figure(
    out_png: Path,
    objet: str,
    tier: str,
    pose: int,
    mean_rgb: np.ndarray,
    fg_mask: np.ndarray,
    pj_map: np.ndarray,
    pu_map: np.ndarray,
    pred_roi: np.ndarray,
    gt_roi: np.ndarray | None,
    micro_map: np.ndarray,
    summary: dict[str, Any],
) -> None:
    """Genere une figure diagnostique 5 panneaux (RGB, p_J, p_U, prediction, GT ou micro-pente)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rgb = mean_rgb.astype(np.float32).copy()
    scale = float(np.percentile(rgb[fg_mask], 99.0)) if fg_mask.any() else 1.0
    rgb = np.clip(rgb / max(scale, 1e-6), 0.0, 1.0) ** (1.0 / 2.2)
    rgb[~fg_mask] = 0.0

    fig, axes = plt.subplots(1, 5, figsize=(20, 4.2), dpi=130)
    axes[0].imshow(rgb)
    axes[0].set_title(f"{objet} ({tier}, p{pose:02d}, V={summary['n_views_used']})")

    im1 = axes[1].imshow(np.where(fg_mask, pj_map, np.nan), vmin=0.0, vmax=1.0, cmap="inferno")
    axes[1].set_title(f"p_J (cert={summary['certified_edge_frac']*100:.1f}%)")
    fig.colorbar(im1, ax=axes[1], fraction=0.046, pad=0.04)

    im2 = axes[2].imshow(np.where(fg_mask, pu_map, np.nan), vmin=0.0, vmax=1.0, cmap="viridis")
    axes[2].set_title(f"p_U (moy={summary['mean_p_u']:.2f}, k={summary['kappa_obj']:.2f})")
    fig.colorbar(im2, ax=axes[2], fraction=0.046, pad=0.04)

    axes[3].imshow(np.where(fg_mask, pred_roi.astype(np.int64), -1), cmap="tab20", interpolation="nearest")
    axes[3].set_title(f"Pred K={summary['k_final']} (et1={summary['k_stage1']})")

    if gt_roi is not None and "gt_metrics" in summary:
        gm = summary["gt_metrics"]
        axes[4].imshow(np.where(fg_mask & (gt_roi > 0), gt_roi.astype(np.int64), -1), cmap="tab20", interpolation="nearest")
        axes[4].set_title(f"GT K={gm['k_gt']} | mIoU={gm['miou']:.3f} ARI={gm['ari']:.3f}")
    else:
        axes[4].imshow(np.where(fg_mask, micro_map, np.nan), cmap="magma")
        axes[4].set_title(f"Micro-pente RMS={summary['micro_slope_rms']:.3f}")

    for ax in axes:
        ax.set_xticks([])
        ax.set_yticks([])
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)


def run_eval_scene(
    jeu: str,
    objet: str,
    tier: str = "d8",
    pose: int = 0,
    n_views: int = 1,
    stride: int = 0,
    tile_size: int = 64,
    checkpoint: str | None = None,
    device: str = "cpu",
    amp: bool = False,
    with_gt: bool = True,
    max_leds_per_view: int | None = None,
    out_dir: str = "runs/eval_scene",
) -> dict[str, Any]:
    """Inference tuilee sur toute la ROI avant-plan d'une vue (mono ou multi-vues) et evaluation post-inference.

    L'audit `sys.addaudithook` garantit 0 lecture de `verite/` pendant toute la phase de chargement et d'inference.
    La verite terrain n'est lue qu'apres la fin de la segmentation pour calculer les metriques du socle.
    """
    from scipy.ndimage import distance_transform_edt

    from .barrier import PhysicalBarrier
    from .donnees_io import load_eval_ground_truth_view, load_view_roi
    from .model import SharedPyrStencilNet, adjust_logits_for_prior
    from .multicut import segment_with_albedo_guard

    t0 = time.perf_counter()
    dev = torch.device(device)
    amp_enabled = bool(amp and dev.type == "cuda")
    amp_dtype = torch.bfloat16 if (amp_enabled and torch.cuda.is_bf16_supported()) else torch.float16

    verite_opens: list[str] = []
    audit_active = True

    def _audit_verite(event: str, args: tuple[Any, ...]) -> None:
        if not audit_active:
            return
        if event == "open" and args:
            target = str(args[0]).replace("\\", "/").lower()
            if "/verite/" in target or target.endswith("/verite"):
                verite_opens.append(target)

    sys.addaudithook(_audit_verite)
    try:
        batch, roi_meta = load_view_roi(
            jeu=jeu,
            objet=objet,
            pose_idx=pose,
            tier=tier,
            n_views=n_views,
            max_leds_per_view=max_leds_per_view,
            auto_download=False,
        )
        b_cfg = BarrierConfig()
        m_cfg = ModelConfig()
        g_cfg = GuardConfig()
        barrier = PhysicalBarrier(b_cfg).to(dev)
        model = SharedPyrStencilNet(m_cfg).to(dev)
        checkpoint_loaded = False
        if checkpoint is not None:
            cp = Path(checkpoint)
            if not cp.exists():
                raise FileNotFoundError(f"Checkpoint introuvable pour eval-scene : {cp}")
            state = torch.load(cp, map_location=dev, weights_only=False)
            model.load_state_dict(state["model"])
            checkpoint_loaded = True
        model.eval()

        h, w = int(roi_meta["h"]), int(roi_meta["w"])
        fg_mask = np.asarray(roi_meta["fg_mask"], dtype=bool)
        eff_stride = int(stride) if int(stride) > 0 else (2 if max(h, w) <= 360 else 4)

        ys = np.arange(0, h, eff_stride, dtype=np.int64)
        xs = np.arange(0, w, eff_stride, dtype=np.int64)
        ny_g, nx_g = len(ys), len(xs)
        fg_sub = fg_mask[np.ix_(ys, xs)]
        node_id_grid = np.full((ny_g, nx_g), -1, dtype=np.int64)
        fg_iy, fg_ix = np.nonzero(fg_sub)
        n_fg = int(fg_iy.size)
        if n_fg < 2:
            raise RuntimeError(f"Trop peu de noeuds avant-plan ({n_fg}) sur {objet} pose {pose}")
        node_id_grid[fg_iy, fg_ix] = np.arange(n_fg, dtype=np.int64)
        node_y = ys[fg_iy]
        node_x = xs[fg_ix]

        edges_u: list[np.ndarray] = []
        edges_v: list[np.ndarray] = []
        mid_y: list[np.ndarray] = []
        mid_x: list[np.ndarray] = []
        dir_y: list[np.ndarray] = []
        dir_x: list[np.ndarray] = []

        h_eid = np.full((ny_g, max(nx_g - 1, 0)), -1, dtype=np.int64)
        v_eid = np.full((max(ny_g - 1, 0), nx_g), -1, dtype=np.int64)

        hu = node_id_grid[:, :-1]
        hv = node_id_grid[:, 1:]
        hm = (hu >= 0) & (hv >= 0)
        n_h_edges = 0
        if hm.any():
            hy_i, hx_i = np.nonzero(hm)
            n_h_edges = int(hy_i.size)
            h_eid[hy_i, hx_i] = np.arange(n_h_edges, dtype=np.int64)
            edges_u.append(hu[hy_i, hx_i])
            edges_v.append(hv[hy_i, hx_i])
            mid_y.append(ys[hy_i].astype(np.float64))
            mid_x.append(0.5 * (xs[hx_i] + xs[hx_i + 1]))
            dir_y.append(np.zeros(hy_i.size, dtype=np.float64))
            dir_x.append(np.ones(hy_i.size, dtype=np.float64))

        vu = node_id_grid[:-1, :]
        vv = node_id_grid[1:, :]
        vm = (vu >= 0) & (vv >= 0)
        if vm.any():
            vy_i, vx_i = np.nonzero(vm)
            v_eid[vy_i, vx_i] = np.arange(n_h_edges, n_h_edges + int(vy_i.size), dtype=np.int64)
            edges_u.append(vu[vy_i, vx_i])
            edges_v.append(vv[vy_i, vx_i])
            mid_y.append(0.5 * (ys[vy_i] + ys[vy_i + 1]))
            mid_x.append(xs[vx_i].astype(np.float64))
            dir_y.append(np.ones(vy_i.size, dtype=np.float64))
            dir_x.append(np.zeros(vy_i.size, dtype=np.float64))

        if not edges_u:
            raise RuntimeError(f"Aucune arete avant-plan sur {objet} pose {pose}")
        e_u = np.concatenate(edges_u)
        e_v = np.concatenate(edges_v)
        edges_uv = np.stack([e_u, e_v], axis=-1).astype(np.int64)
        e_my = np.concatenate(mid_y)
        e_mx = np.concatenate(mid_x)
        e_ny = np.concatenate(dir_y)
        e_nx = np.concatenate(dir_x)
        n_edges = int(edges_uv.shape[0])
        edge_lengths = np.full(n_edges, float(eff_stride * batch.pixel_size_mm), dtype=np.float64)

        # Tuiles chevauchantes a 50 % (ponderation pyramidale lisse -> zero couture carree dans p_U / p_J)
        t_sz = max(32, (int(tile_size) // 4) * 4)
        t_step = max(16, ((t_sz // 2) // 4) * 4)

        def _axis_tiles(size: int) -> list[tuple[int, int]]:
            if size <= t_sz:
                return [(0, size)]
            starts = list(range(0, size - t_sz + 1, t_step))
            last_s = ((size - t_sz) // 4) * 4
            if not starts or starts[-1] < last_s:
                starts.append(last_s)
            return [(s, min(size, s + t_sz)) for s in starts]

        y_tiles = _axis_tiles(h)
        x_tiles = _axis_tiles(w)

        logits_sum = np.zeros((n_edges, 3), dtype=np.float64)
        delta_sum = np.zeros(n_edges, dtype=np.float64)
        sigma_sum = np.zeros(n_edges, dtype=np.float64)
        albedo_c_sum = np.zeros(n_edges, dtype=np.float64)
        edge_w_sum = np.zeros(n_edges, dtype=np.float64)

        desc_sum = np.zeros((n_fg, m_cfg.descriptor_dim), dtype=np.float64)
        micro_sum = np.zeros(n_fg, dtype=np.float64)
        node_w_sum = np.zeros(n_fg, dtype=np.float64)

        z2_samples: list[np.ndarray] = []
        basis_cols_seen = -1
        n_tiles_run = 0

        na = np.asarray(NOISE_A_DEFAULT, dtype=np.float64).reshape(1, 3, 1)
        nb = np.asarray(NOISE_B_DEFAULT, dtype=np.float64).reshape(1, 3, 1)

        def _tent_weights(py: np.ndarray, px: np.ndarray, ty0: int, ty1: int, tx0: int, tx1: int) -> np.ndarray:
            dy0 = (py - ty0) if ty0 > 0 else np.full_like(py, float(t_sz), dtype=np.float64)
            dy1 = ((ty1 - 1) - py) if ty1 < h else np.full_like(py, float(t_sz), dtype=np.float64)
            dx0 = (px - tx0) if tx0 > 0 else np.full_like(px, float(t_sz), dtype=np.float64)
            dx1 = ((tx1 - 1) - px) if tx1 < w else np.full_like(px, float(t_sz), dtype=np.float64)
            d = np.minimum(np.minimum(dy0, dy1), np.minimum(dx0, dx1))
            return np.clip(d, 0.5, 16.0).astype(np.float64)

        e_uy, e_ux = node_y[e_u], node_x[e_u]
        e_vy, e_vx = node_y[e_v], node_x[e_v]

        with torch.no_grad():
            for tr, (ty0, ty1) in enumerate(y_tiles):
                for tc, (tx0, tx1) in enumerate(x_tiles):
                    n_idx = np.flatnonzero(
                        (node_y >= ty0) & (node_y < ty1) & (node_x >= tx0) & (node_x < tx1)
                    )
                    e_idx = np.flatnonzero(
                        (e_uy >= ty0) & (e_uy < ty1) & (e_ux >= tx0) & (e_ux < tx1)
                        & (e_vy >= ty0) & (e_vy < ty1) & (e_vx >= tx0) & (e_vx < tx1)
                    )
                    if n_idx.size == 0 and e_idx.size == 0:
                        continue
                    th, tw = ty1 - ty0, tx1 - tx0

                    tile_batch = _slice_chart_batch(batch, ty0, ty1, tx0, tx1, dev)
                    b_out = barrier(tile_batch, use_recol=False, apply_gain_calibration=False)
                    if b_out.basis_cols is not None and basis_cols_seen < 0:
                        basis_cols_seen = int(b_out.basis_cols[0].item())

                    if e_idx.size > 0:
                        ec_loc = np.stack(
                            [e_my[e_idx] - ty0, e_mx[e_idx] - tx0, e_ny[e_idx], e_nx[e_idx]], axis=-1
                        ).astype(np.float32)
                        ec_t = torch.from_numpy(ec_loc)[None].to(dev)
                    else:
                        ec_t = torch.tensor([[[th * 0.5, tw * 0.5, 0.0, 1.0]]], dtype=torch.float32, device=dev)

                    with torch.amp.autocast(device_type=dev.type, dtype=amp_dtype, enabled=amp_enabled):
                        pred = model(
                            features=b_out.features,
                            valid_mask=tile_batch.valid_mask,
                            geom_film=tile_batch.geom_film,
                            edge_coords=ec_t,
                            pixel_size_mm=tile_batch.pixel_size_mm,
                            compute_predictive=True,
                            holdout_seed=pose + tr * 31 + tc,
                        )
                    n_tiles_run += 1

                    if pred.pred_mean is not None and pred.pred_scale is not None and pred.pred_mask is not None:
                        hidx = pred.pred_mask.long()
                        kh = hidx.shape[1]
                        gidx = hidx.view(1, kh, 1, 1, 1).expand(-1, -1, b_out.features.shape[2], th, tw)
                        held = torch.gather(b_out.features, 1, gidx)
                        tgt = held[:, :, 0:3].float()
                        vm_h = (held[:, :, 4:5] > 0.5).expand_as(tgt)
                        z = (tgt - pred.pred_mean.float()) / pred.pred_scale.float().clamp_min(1e-6)
                        z2 = (z * z)[vm_h & torch.isfinite(z)]
                        if z2.numel() > 0:
                            z2_np = z2.cpu().numpy()
                            if z2_np.size > 4096:
                                z2_np = z2_np[:: max(1, z2_np.size // 4096)]
                            z2_samples.append(z2_np)

                    if n_idx.size > 0:
                        ny_loc = np.clip(node_y[n_idx] - ty0, 0, th - 1)
                        nx_loc = np.clip(node_x[n_idx] - tx0, 0, tw - 1)
                        wn = _tent_weights(node_y[n_idx].astype(np.float64), node_x[n_idx].astype(np.float64), ty0, ty1, tx0, tx1)
                        desc_tile = pred.site_descriptors[0].float().cpu().numpy()
                        desc_sum[n_idx] += wn[:, None] * desc_tile[:, ny_loc, nx_loc].T
                        ms_tile = torch.linalg.norm(b_out.micro_slope[0].float(), dim=0).cpu().numpy()
                        micro_sum[n_idx] += wn * ms_tile[ny_loc, nx_loc]
                        node_w_sum[n_idx] += wn

                    if e_idx.size > 0:
                        we = _tent_weights(e_my[e_idx], e_mx[e_idx], ty0, ty1, tx0, tx1)
                        adj_l = adjust_logits_for_prior(pred.logits_jcu[0].float()).cpu().numpy()
                        logits_sum[e_idx] += we[:, None] * adj_l

                        uy = np.clip(e_uy[e_idx] - ty0, 0, th - 1)
                        ux = np.clip(e_ux[e_idx] - tx0, 0, tw - 1)
                        vy = np.clip(e_vy[e_idx] - ty0, 0, th - 1)
                        vx = np.clip(e_vx[e_idx] - tx0, 0, tw - 1)

                        res_tile = b_out.residual[0].float().cpu().numpy()
                        rad_tile = tile_batch.radiance[0].float().cpu().numpy()
                        vm_tile = tile_batch.valid_mask[0].bool().cpu().numpy()
                        alb_tile = b_out.albedo_hat[0].float().cpu().numpy()

                        joint = vm_tile[:, uy, ux] & vm_tile[:, vy, vx]
                        n_j = np.maximum(joint.sum(axis=0), 1).astype(np.float64)
                        diff = (res_tile[:, :, uy, ux] - res_tile[:, :, vy, vx]) * joint[:, None, :]
                        d_tile = np.sqrt((diff ** 2).sum(axis=(0, 1)) / (3.0 * n_j))

                        var_u = (na + nb * np.maximum(rad_tile[:, :, uy, ux], 0.0)) ** 2
                        var_v = (na + nb * np.maximum(rad_tile[:, :, vy, vx], 0.0)) ** 2
                        var_diff = (var_u + var_v) * joint[:, None, :]
                        s_tile = np.maximum(np.sqrt(var_diff.sum(axis=(0, 1)) / (3.0 * n_j)), 1e-6)

                        alb_u = alb_tile[:, uy, ux]
                        alb_v = alb_tile[:, vy, vx]
                        ac_tile = np.linalg.norm(alb_u - alb_v, axis=0) / np.maximum(
                            np.linalg.norm(alb_u, axis=0) + np.linalg.norm(alb_v, axis=0), 1e-4
                        )

                        delta_sum[e_idx] += we * d_tile
                        sigma_sum[e_idx] += we * s_tile
                        albedo_c_sum[e_idx] += we * ac_tile
                        edge_w_sum[e_idx] += we

        ew = np.maximum(edge_w_sum, 1e-9)
        nw = np.maximum(node_w_sum, 1e-9)
        logits_all = logits_sum / ew[:, None]
        logits_shift = logits_all - logits_all.max(axis=-1, keepdims=True)
        exp_l = np.exp(logits_shift)
        probs_all = exp_l / np.maximum(exp_l.sum(axis=-1, keepdims=True), 1e-12)
        delta_all = delta_sum / ew
        sigma_base_all = np.maximum(sigma_sum / ew, 1e-6)
        albedo_c_all = albedo_c_sum / ew
        desc_all = desc_sum / nw[:, None]
        desc_all /= np.maximum(np.linalg.norm(desc_all, axis=-1, keepdims=True), 1e-6)
        micro_node = micro_sum / nw

        if z2_samples:
            z2_all = np.concatenate(z2_samples)
            kappa_obj = float(max(1.0, math.sqrt(max(float(np.median(z2_all)), 0.0))))
        else:
            kappa_obj = 1.0

        node_coords_mm = np.stack([node_y, node_x], axis=-1).astype(np.float64) * float(batch.pixel_size_mm)
        eps_tot_eff = g_cfg.eps_tot_multiview if basis_cols_seen >= 3 else g_cfg.eps_tot_singleview
        sigma_eff = kappa_obj * sigma_base_all

        # Soutien longue portee replie S_e sur chemins rectilignes horizontaux/verticaux traversant une arete certifiee
        from dataclasses import replace as dc_replace
        from .multicut import certify_edges

        g_cfg_eval = dc_replace(g_cfg, min_speck_nodes=3 if n_fg >= 200 else 0)
        cert_pre = certify_edges(probs_all, delta_all, albedo_c_all, sigma_eff, eps_tot_eff, g_cfg_eval)
        lp_list: list[tuple[int, int]] = []
        pp_list: list[list[int]] = []
        if cert_pre.any():
            for span in (3, 6, 10):
                if nx_g > span:
                    for iy in range(ny_g):
                        row_e = h_eid[iy]
                        for ix in range(0, nx_g - span):
                            seg_e = row_e[ix : ix + span]
                            if (seg_e >= 0).all() and cert_pre[seg_e].any():
                                lp_list.append((int(node_id_grid[iy, ix]), int(node_id_grid[iy, ix + span])))
                                pp_list.append(seg_e.tolist())
                if ny_g > span:
                    for ix in range(nx_g):
                        col_e = v_eid[:, ix]
                        for iy in range(0, ny_g - span):
                            seg_e = col_e[iy : iy + span]
                            if (seg_e >= 0).all() and cert_pre[seg_e].any():
                                lp_list.append((int(node_id_grid[iy, ix]), int(node_id_grid[iy + span, ix])))
                                pp_list.append(seg_e.tolist())
        long_pairs_arr = np.array(lp_list, dtype=np.int64) if lp_list else None

        seg = segment_with_albedo_guard(
            probs_jcu=probs_all,
            edges_uv=edges_uv,
            edge_lengths=edge_lengths,
            node_coords_mm=node_coords_mm,
            descriptors=desc_all,
            delta_e=delta_all,
            albedo_contrast=albedo_c_all,
            sigma_e=sigma_eff,
            eps_tot=eps_tot_eff,
            long_pairs=long_pairs_arr,
            pair_paths=pp_list if lp_list else None,
            n_nodes=n_fg,
            cfg=g_cfg_eval,
        )

        seed_mask = np.zeros((h, w), dtype=bool)
        seed_mask[node_y, node_x] = True
        seed_lab = np.full((h, w), -1, dtype=np.int64)
        seed_lab[node_y, node_x] = seg.labels_final
        _, nearest_idx = distance_transform_edt(~seed_mask, return_indices=True)
        pred_roi = np.where(fg_mask, seed_lab[nearest_idx[0], nearest_idx[1]], -1)

        pj_node = np.zeros(n_fg, dtype=np.float64)
        pu_node = np.zeros(n_fg, dtype=np.float64)
        deg_node = np.zeros(n_fg, dtype=np.float64)
        np.add.at(pj_node, e_u, probs_all[:, LABEL_J])
        np.add.at(pj_node, e_v, probs_all[:, LABEL_J])
        np.add.at(pu_node, e_u, probs_all[:, LABEL_U])
        np.add.at(pu_node, e_v, probs_all[:, LABEL_U])
        np.add.at(deg_node, e_u, 1.0)
        np.add.at(deg_node, e_v, 1.0)
        pj_node /= np.maximum(deg_node, 1.0)
        pu_node /= np.maximum(deg_node, 1.0)

        pj_seed = np.zeros((h, w), dtype=np.float64)
        pu_seed = np.zeros((h, w), dtype=np.float64)
        ms_seed = np.zeros((h, w), dtype=np.float64)
        pj_seed[node_y, node_x] = pj_node
        pu_seed[node_y, node_x] = pu_node
        ms_seed[node_y, node_x] = micro_node
        pj_map = pj_seed[nearest_idx[0], nearest_idx[1]]
        pu_map = pu_seed[nearest_idx[0], nearest_idx[1]]
        micro_map = ms_seed[nearest_idx[0], nearest_idx[1]]

        verite_count_inference = len(verite_opens)
        if verite_count_inference > 0:
            raise RuntimeError(f"Fuite verite/ detectee pendant eval-scene : {verite_opens}")
    finally:
        audit_active = False

    elapsed = time.perf_counter() - t0
    result: dict[str, Any] = {
        "jeu": jeu,
        "objet": objet,
        "tier": tier,
        "pose": pose,
        "n_views_requested": n_views,
        "n_views_used": len(roi_meta["poses_used"]),
        "poses_used": roi_meta["poses_used"],
        "checkpoint_loaded": checkpoint_loaded,
        "roi_shape": [h, w],
        "stride": eff_stride,
        "n_tiles": n_tiles_run,
        "n_fg_nodes": n_fg,
        "n_fg_edges": n_edges,
        "n_obs_k": int(batch.radiance.shape[1]),
        "pixel_size_mm": float(batch.pixel_size_mm),
        "basis_cols": basis_cols_seen,
        "kappa_obj": kappa_obj,
        "micro_slope_rms": float(np.sqrt(np.mean(micro_node ** 2))),
        "k_stage1": seg.k_stage1,
        "k_final": seg.k_final,
        "certified_edge_frac": float(seg.certified_edges.mean()),
        "mean_p_j": float(probs_all[:, LABEL_J].mean()),
        "mean_p_c": float(probs_all[:, LABEL_C].mean()),
        "mean_p_u": float(probs_all[:, LABEL_U].mean()),
        "solver_used": seg.solver_used,
        "elapsed_s": elapsed,
        "verite_open_count": verite_count_inference,
    }

    gt_roi: np.ndarray | None = None
    if with_gt:
        try:
            mat_full, pure_full = load_eval_ground_truth_view(jeu=jeu, objet=objet, pose_idx=pose, tier=tier)
            y0, x0 = int(roi_meta["y0"]), int(roi_meta["x0"])
            gt_roi = mat_full[y0 : y0 + h, x0 : x0 + w]
            pure_roi = pure_full[y0 : y0 + h, x0 : x0 + w]
            eval_mask = fg_mask & pure_roi & (gt_roi > 0)
            if eval_mask.any():
                seg_ev = evaluate_segmentation(pred_roi, gt_roi, valid_mask=eval_mask, boundary_tol_px=2)
                # Metriques d'aretes sur tous les pixels etiquetes (gt_roi > 0) pour couvrir aussi les frontieres d8
                gt_valid = fg_mask & (gt_roi > 0)
                both_valid = gt_valid[node_y[e_u], node_x[e_u]] & gt_valid[node_y[e_v], node_x[e_v]]
                gt_bnd = gt_roi[node_y[e_u], node_x[e_u]] != gt_roi[node_y[e_v], node_x[e_v]]
                eb = both_valid & gt_bnd
                ei = both_valid & ~gt_bnd
                edge_auc = (
                    binary_roc_auc(probs_all[both_valid, LABEL_J], gt_bnd[both_valid])
                    if (eb.any() and ei.any())
                    else float("nan")
                )
                budget_e = eps_tot_eff * np.abs(albedo_c_all) + g_cfg.z_alpha * sigma_eff
                result["gt_metrics"] = {
                    **seg_ev,
                    "k_gt": seg_ev["k_true"],
                    "n_eval_px": int(eval_mask.sum()),
                    "n_gt_boundary_edges": int(eb.sum()),
                    "n_gt_interior_edges": int(ei.sum()),
                    "real_edge_auc": edge_auc,
                    "real_cert_recall": float(seg.certified_edges[eb].mean()) if eb.any() else float("nan"),
                    "real_cert_fpr": float(seg.certified_edges[ei].mean()) if ei.any() else float("nan"),
                    "real_mean_pj_on_bnd": float(probs_all[eb, LABEL_J].mean()) if eb.any() else float("nan"),
                    "real_mean_pj_on_int": float(probs_all[ei, LABEL_J].mean()) if ei.any() else float("nan"),
                    "real_frac_pj_ok_on_bnd": float((probs_all[eb, LABEL_J] >= g_cfg.tau_j).mean()) if eb.any() else float("nan"),
                    "real_frac_pu_ok_on_bnd": float((probs_all[eb, LABEL_U] <= g_cfg.tau_u).mean()) if eb.any() else float("nan"),
                    "real_frac_delta_ok_on_bnd": float((delta_all[eb] > budget_e[eb]).mean()) if eb.any() else float("nan"),
                    "n_long_pairs": len(lp_list),
                    "folded_support_total": float(seg.diagnostics.get("support_total", 0.0)),
                }
        except FileNotFoundError:
            result["gt_available"] = False

    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    stem = f"{objet}_{tier}_p{pose:02d}_v{result['n_views_used']}"
    _save_json(result, str(out_p / f"{stem}.json"))
    _save_eval_figure(
        out_png=out_p / f"{stem}.png",
        objet=objet,
        tier=tier,
        pose=pose,
        mean_rgb=roi_meta["mean_rgb"],
        fg_mask=fg_mask,
        pj_map=pj_map,
        pu_map=pu_map,
        pred_roi=pred_roi,
        gt_roi=gt_roi,
        micro_map=micro_map,
        summary=result,
    )
    result["figure_path"] = str(out_p / f"{stem}.png")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reseau-voisinage", description="CLI V1 Shared-PyrStencil-Multicut")
    sub = parser.add_subparsers(dest="command", required=True)

    p_t0 = sub.add_parser("smoke-t0", help="Controles physiques CPU T0")
    p_t0.add_argument("--seed", type=int, default=0)
    p_t0.add_argument("--out", type=str, default=None)

    p_t4 = sub.add_parser("smoke-t4", help="Garde d'albedo en 2 temps et Multicut CPU T4")
    p_t4.add_argument("--trials", type=int, default=10)
    p_t4.add_argument("--brute-force-trials", type=int, default=200)
    p_t4.add_argument("--seed", type=int, default=0)
    p_t4.add_argument("--out", type=str, default=None)

    p_ov = sub.add_parser("overfit", help="Overfit sur 1 mini-lot CPU")
    p_ov.add_argument("--steps", type=int, default=40)
    p_ov.add_argument("--batch-size", type=int, default=4)
    p_ov.add_argument("--k-obs", type=int, default=16)
    p_ov.add_argument("--lr", type=float, default=3e-3)
    p_ov.add_argument("--seed", type=int, default=42)
    p_ov.add_argument("--out", type=str, default=None)

    p_bs = sub.add_parser("bench-sim", help="Benchmark debit et VRAM du micro-simulateur F2")
    p_bs.add_argument("--device", type=str, default="cpu")
    p_bs.add_argument("--batch-size", type=int, default=16)
    p_bs.add_argument("--k-obs", type=int, default=32)
    p_bs.add_argument("--steps", type=int, default=20)
    p_bs.add_argument("--seed", type=int, default=0)
    p_bs.add_argument("--out", type=str, default=None)

    p_tr = sub.add_parser("train", help="Entrainement V1 reprenable sur F2")
    p_tr.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu")
    p_tr.add_argument("--steps", type=int, default=1000)
    p_tr.add_argument("--batch-size", type=int, default=16)
    p_tr.add_argument("--k-obs", type=int, default=32)
    p_tr.add_argument("--no-random-k", action="store_true", help="Fixe K=k_obs au lieu de tirer K aleatoirement (P8)")
    p_tr.add_argument("--lr", type=float, default=3e-4)
    p_tr.add_argument("--seed", type=int, default=42)
    p_tr.add_argument("--amp", action="store_true")
    p_tr.add_argument("--checkpoint-every", type=int, default=200)
    p_tr.add_argument("--eval-every", type=int, default=None)
    p_tr.add_argument("--resume", type=str, default="auto")
    p_tr.add_argument("--eval-batches", type=int, default=16)
    p_tr.add_argument("--max-minutes", type=float, default=None)
    p_tr.add_argument("--out-dir", type=str, default="runs/train_v1")

    p_sg = sub.add_parser("smoke-gpu", help="Smoke test GPU borne (debit F2 + mini-entrainement + T1/T2/T3)")
    p_sg.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu")
    p_sg.add_argument("--steps", type=int, default=400)
    p_sg.add_argument("--batch-size", type=int, default=16)
    p_sg.add_argument("--k-obs", type=int, default=32)
    p_sg.add_argument("--no-random-k", action="store_true")
    p_sg.add_argument("--lr", type=float, default=5e-4)
    p_sg.add_argument("--eval-batches", type=int, default=24)
    p_sg.add_argument("--seed", type=int, default=42)
    p_sg.add_argument("--amp", action="store_true")
    p_sg.add_argument("--max-minutes", type=float, default=18.0)
    p_sg.add_argument("--out-dir", type=str, default="runs/smoke_gpu")

    p_dr = sub.add_parser("dry-run", help="Dry-run reel sur un objet MARTINE ou du banc")
    p_dr.add_argument("--jeu", type=str, required=True)
    p_dr.add_argument("--objet", type=str, required=True)
    p_dr.add_argument("--tier", type=str, default="d8")
    p_dr.add_argument("--pose", type=int, default=0)
    p_dr.add_argument("--patch-size", type=int, default=64)
    p_dr.add_argument("--stride", type=int, default=2)
    p_dr.add_argument("--checkpoint", type=str, default=None)
    p_dr.add_argument("--out", type=str, default=None)

    p_es = sub.add_parser("eval-scene", help="Inference ROI complete (mono/multi-vues) et evaluation sur scene reelle/banc")
    p_es.add_argument("--jeu", type=str, required=True)
    p_es.add_argument("--objet", type=str, required=True)
    p_es.add_argument("--tier", type=str, default="d8")
    p_es.add_argument("--pose", type=int, default=0)
    p_es.add_argument("--n-views", type=int, default=1)
    p_es.add_argument("--stride", type=int, default=0, help="0 = auto (2 en d8, 4 en d4)")
    p_es.add_argument("--tile-size", type=int, default=64)
    p_es.add_argument("--checkpoint", type=str, default=None)
    p_es.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu")
    p_es.add_argument("--amp", action="store_true")
    p_es.add_argument("--no-gt", action="store_true")
    p_es.add_argument("--max-leds-per-view", type=int, default=None)
    p_es.add_argument("--out-dir", type=str, default="runs/eval_scene")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "smoke-t0":
        res = run_smoke_t0(out_path=args.out, seed=args.seed)
        print(json.dumps(res, indent=2, ensure_ascii=False, default=_json_default))
        return 0 if res["passed"] else 1

    if args.command == "smoke-t4":
        res = run_smoke_t4(
            trials=args.trials,
            brute_force_trials=args.brute_force_trials,
            out_path=args.out,
            seed=args.seed,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False, default=_json_default))
        return 0 if res["passed"] else 1

    if args.command == "overfit":
        res = run_overfit(
            steps=args.steps,
            batch_size=args.batch_size,
            k_obs=args.k_obs,
            lr=args.lr,
            seed=args.seed,
            out_path=args.out,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False, default=_json_default))
        return 0 if res["passed"] else 1

    if args.command == "bench-sim":
        res = run_bench_sim(
            device=args.device,
            batch_size=args.batch_size,
            k_obs=args.k_obs,
            steps=args.steps,
            seed=args.seed,
            out_path=args.out,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False, default=_json_default))
        return 0

    if args.command == "train":
        res = run_train(
            device=args.device,
            steps=args.steps,
            batch_size=args.batch_size,
            k_obs=args.k_obs,
            random_k=not args.no_random_k,
            lr=args.lr,
            seed=args.seed,
            amp=args.amp,
            checkpoint_every=args.checkpoint_every,
            eval_every=args.eval_every,
            resume=args.resume,
            out_dir=args.out_dir,
            eval_batches=args.eval_batches,
            max_minutes=args.max_minutes,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False, default=_json_default))
        return 0

    if args.command == "smoke-gpu":
        bench = run_bench_sim(
            device=args.device,
            batch_size=args.batch_size,
            k_obs=args.k_obs,
            steps=20,
            seed=args.seed,
            out_path=str(Path(args.out_dir) / "bench_sim.json"),
        )
        train_res = run_train(
            device=args.device,
            steps=args.steps,
            batch_size=args.batch_size,
            k_obs=args.k_obs,
            random_k=not args.no_random_k,
            lr=args.lr,
            seed=args.seed,
            amp=args.amp,
            checkpoint_every=max(100, args.steps // 2),
            resume="none",
            out_dir=args.out_dir,
            eval_batches=args.eval_batches,
            max_minutes=args.max_minutes,
        )
        combined = {"bench_sim": bench, "train_and_eval": train_res}
        _save_json(combined, str(Path(args.out_dir) / "smoke_gpu_report.json"))
        print(json.dumps(combined, indent=2, ensure_ascii=False, default=_json_default))
        gates = train_res["eval"]["gates"]
        ok = bool(gates["T1_auc_gt_0_85"] and gates["T2_false_j_lt_0_10"] and gates["T3_false_jc_lt_0_05"])
        return 0 if ok else 2

    if args.command == "dry-run":
        res = run_dry_run(
            jeu=args.jeu,
            objet=args.objet,
            tier=args.tier,
            pose=args.pose,
            patch_size=args.patch_size,
            stride=args.stride,
            checkpoint=args.checkpoint,
            out_path=args.out,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False, default=_json_default))
        return 0

    if args.command == "eval-scene":
        res = run_eval_scene(
            jeu=args.jeu,
            objet=args.objet,
            tier=args.tier,
            pose=args.pose,
            n_views=args.n_views,
            stride=args.stride,
            tile_size=args.tile_size,
            checkpoint=args.checkpoint,
            device=args.device,
            amp=args.amp,
            with_gt=not args.no_gt,
            max_leds_per_view=args.max_leds_per_view,
            out_dir=args.out_dir,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False, default=_json_default))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

"""Interface en ligne de commande pour `reseau-voisinage` (Blueprint 1 V1).

Sous-commandes :
- smoke-t0  : controles physiques CPU T0 (eps_D, gains LED, oracle D^2, Lemme F1-4, multi-rebonds)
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
    GuardConfig,
    LABEL_C,
    LABEL_IGNORE,
    LABEL_J,
    LABEL_U,
    ModelConfig,
    NUM_GROUPS,
)


def _save_json(payload: dict[str, Any], out_path: str | None) -> None:
    if out_path is None:
        return
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _set_seed(seed: int) -> None:
    torch.manual_seed(seed)
    np.random.seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _build_martine_like_geometry(n_views: int = 12, n_leds: int = 30, seed: int = 0) -> tuple[
    torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor
]:
    """Geometrie simplifiee multi-vues a 3 anneaux (18, 32, 44 deg) pour le controle T0."""
    rng = np.random.default_rng(seed)
    n_vec = np.array([math.cos(math.radians(60.0)), 0.0, math.sin(math.radians(60.0))], dtype=np.float64)
    n_vec /= np.linalg.norm(n_vec)

    # Vues sur la calotte superieure visibles par la normale
    views = []
    for _ in range(n_views * 6):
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
    ring_angles = [18.0, 32.0, 44.0]
    leds_per_ring = max(1, n_leds // 3)
    for v in views:
        # Repere camera autour de v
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

    l_t = torch.tensor(np.asarray(lights_all), dtype=torch.float32)
    v_t = torch.tensor(np.asarray(views_all), dtype=torch.float32)
    n_t = torch.tensor(n_vec, dtype=torch.float32)
    e_t = torch.ones(len(lights_all), dtype=torch.float32)
    return n_t, l_t, v_t, e_t


def run_smoke_t0(out_path: str | None = None, seed: int = 0) -> dict[str, Any]:
    """Execute tous les controles CPU T0 du Blueprint 1."""
    from .barrier import (
        calibrate_led_gains,
        compute_barrier_diagnostics,
        extract_micro_slope,
    )
    from .simulator import GPUMicroSimulator, MicroSimulatorConfig

    _set_seed(seed)
    cfg = BarrierConfig()
    sim = GPUMicroSimulator(MicroSimulatorConfig(k_obs=32), device="cpu", seed=seed)

    # 1) Diagnostic eps_D / kappa_D en multi-vues (base 3 colonnes)
    n_t, l_t, v_t, e_t = _build_martine_like_geometry(n_views=12, n_leds=30, seed=seed)
    diag_mv = compute_barrier_diagnostics(
        n_t, l_t, v_t, e_t, single_view=False, use_fallback_4th_col=False, cfg=cfg
    )
    diag_sv = compute_barrier_diagnostics(
        n_t, l_t[:25], v_t[:25], e_t[:25], single_view=True, use_fallback_4th_col=False, cfg=cfg
    )
    check_eps_d = bool(diag_mv["eps_d_nominal"] <= 0.005 and diag_mv["kappa_d"] >= 0.30)

    # 2) Calibration globale des gains LED (+/- 20 % -> erreur <= 2 %)
    batch_gain = sim.sample_batch(batch_size=2, k_obs=30, scenario="t0_gain_calibration", seed=seed + 1)
    _, gains_hat, _ = calibrate_led_gains(
        batch_gain.radiance,
        batch_gain.irradiance,
        batch_gain.light_dirs,
        batch_gain.normals_mesh,
        batch_gain.valid_mask,
        batch_gain.led_ids,
        cfg=cfg,
    )
    true_gains = batch_gain.meta.get("true_gains")
    if true_gains is not None:
        tg = torch.as_tensor(true_gains, dtype=torch.float32)
        if tg.ndim == 1:
            tg = tg.unsqueeze(0).expand_as(gains_hat)
        # Normalise par moyenne geometrique pour comparer sur la meme echelle
        tg_norm = tg / torch.exp(torch.log(tg.clamp_min(1e-6)).mean(dim=-1, keepdim=True))
        gh_norm = gains_hat / torch.exp(torch.log(gains_hat.clamp_min(1e-6)).mean(dim=-1, keepdim=True))
        m_min = min(tg_norm.shape[-1], gh_norm.shape[-1])
        gain_rel_err = float(((gh_norm[..., :m_min] - tg_norm[..., :m_min]).abs() / tg_norm[..., :m_min]).max().item())
        gain_med_err = float(((gh_norm[..., :m_min] - tg_norm[..., :m_min]).abs() / tg_norm[..., :m_min]).median().item())
    else:
        gain_rel_err = float("nan")
        gain_med_err = float("nan")
    check_gains = bool(math.isfinite(gain_rel_err) and gain_rel_err <= 0.02)

    # 3) Oracle D^2 unifie : zero etiquette double et disjointness stricte
    batch_mix = sim.sample_batch(batch_size=8, k_obs=32, scenario="mixed", seed=seed + 2)
    labels_np = batch_mix.edge_labels.detach().cpu().numpy()
    d2_np = batch_mix.edge_d2_ref.detach().cpu().numpy()
    valid_set = {LABEL_IGNORE, LABEL_J, LABEL_C, LABEL_U}
    all_valid_vals = set(np.unique(labels_np).tolist()).issubset(valid_set)
    u_consistent = bool(np.all(labels_np[d2_np < 9.0] == LABEL_U)) if np.any(d2_np < 9.0) else True
    ign_consistent = (
        bool(np.all(labels_np[(d2_np >= 9.0) & (d2_np < 16.0)] == LABEL_IGNORE))
        if np.any((d2_np >= 9.0) & (d2_np < 16.0))
        else True
    )
    jc_observable = (
        bool(np.all(d2_np[(labels_np == LABEL_J) | (labels_np == LABEL_C)] >= 16.0))
        if np.any((labels_np == LABEL_J) | (labels_np == LABEL_C))
        else True
    )
    check_oracle = bool(all_valid_vals and u_consistent and ign_consistent and jc_observable)

    # 4) Lemme F1-4 : faux relief imprime verni < 5 % d'un tissage 10 deg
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
    # Evaluer au coeur interieur (marge 8 px pour eviter effets de bord du filtre 2 mm)
    margin = 8
    g_inner = g_hat[:, :, margin:-margin, margin:-margin]
    v_inner = m_valid[:, 0, margin:-margin, margin:-margin] > 0.5
    g_norm = torch.linalg.norm(g_inner, dim=1)
    print_rms = float(torch.sqrt((g_norm[0][v_inner[0]] ** 2).mean()).item()) if v_inner[0].any() else float("nan")
    weave_rms = float(torch.sqrt((g_norm[1][v_inner[1]] ** 2).mean()).item()) if v_inner[1].any() else float("nan")
    f14_ratio = float(print_rms / max(weave_rms, 1e-8))
    check_f14 = bool(math.isfinite(f14_ratio) and f14_ratio < 0.05)

    # 5) Multi-rebonds intra-trame noir (0.1) vs blanc (0.9)
    batch_mb = sim.sample_batch(batch_size=2, k_obs=30, scenario="t0_multibounce_bw", seed=seed + 4)
    rad_mb = batch_mb.radiance.mean(dim=2)  # [2, K, H, W]
    # Contraste relatif intra-patch sur le coeur
    c_black = float((rad_mb[0, :, margin:-margin, margin:-margin].std(dim=(-2, -1)) /
                     rad_mb[0, :, margin:-margin, margin:-margin].mean(dim=(-2, -1)).clamp_min(1e-6)).mean().item())
    c_white = float((rad_mb[1, :, margin:-margin, margin:-margin].std(dim=(-2, -1)) /
                     rad_mb[1, :, margin:-margin, margin:-margin].mean(dim=(-2, -1)).clamp_min(1e-6)).mean().item())
    mb_ratio = float(c_black / max(c_white, 1e-8))
    check_mb = bool(1.15 <= mb_ratio <= 2.5)

    passed = bool(check_eps_d and check_gains and check_oracle and check_f14 and check_mb)
    result = {
        "passed": passed,
        "checks": {
            "eps_d_le_0_5pct": check_eps_d,
            "led_gains_le_2pct": check_gains,
            "oracle_d2_disjoint": check_oracle,
            "lemma_f14_lt_5pct": check_f14,
            "multibounce_damping": check_mb,
        },
        "metrics": {
            "barrier_multiview": diag_mv,
            "barrier_singleview": diag_sv,
            "gain_max_rel_err": gain_rel_err,
            "gain_med_rel_err": gain_med_err,
            "f14_print_rms": print_rms,
            "f14_weave_rms": weave_rms,
            "f14_print_to_weave_ratio": f14_ratio,
            "multibounce_black_contrast": c_black,
            "multibounce_white_contrast": c_white,
            "multibounce_black_to_white_ratio": mb_ratio,
            "oracle_label_counts": {
                "J": int((labels_np == LABEL_J).sum()),
                "C": int((labels_np == LABEL_C).sum()),
                "U": int((labels_np == LABEL_U).sum()),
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
    """Execute le test CPU T4 : Theoremes 1-4, bois, bande 3 mm, jumeaux recolories."""
    from .multicut import compute_edge_costs, segment_with_albedo_guard

    rng = np.random.default_rng(seed)
    cfg = GuardConfig()

    # 1) Force brute 3x3 (21 147 partitions) pour Theoremes 1, 2, 3
    edges_3, lengths_3, _ = _grid_graph(3, 3, step_mm=1.0)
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
    bf_min_margin = float("inf")
    for _ in range(brute_force_trials):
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

    # 2) Cas bois (rampe continue) sur grille 16x16 (step 1 mm)
    h_w, w_w = 16, 16
    edges_w, lengths_w, coords_w = _grid_graph(h_w, w_w, step_mm=1.0)
    wood_splits = 0
    for _ in range(trials):
        probs = np.zeros((len(edges_w), 3), dtype=np.float64)
        probs[:, LABEL_J] = rng.uniform(0.01, 0.15, size=len(edges_w))
        probs[:, LABEL_U] = rng.uniform(0.05, 0.25, size=len(edges_w))
        probs[:, LABEL_C] = 1.0 - probs[:, LABEL_J] - probs[:, LABEL_U]
        delta_e = rng.uniform(0.0, 0.008, size=len(edges_w))
        albedo_c = rng.uniform(0.0, 0.8, size=len(edges_w))
        sigma_e = np.full(len(edges_w), 0.005)
        # Descripteur rampe lisse + bruit faible
        ramp = coords_w[:, 1:2] / max(w_w, 1)
        desc = np.concatenate(
            [ramp, rng.normal(0.0, 0.05, size=(h_w * w_w, 7))], axis=1
        )
        res = segment_with_albedo_guard(
            h_w * w_w,
            edges_w,
            lengths_w,
            probs,
            delta_e,
            albedo_c,
            sigma_e,
            eps_tot=0.01,
            descriptors=desc,
            node_coords_mm=coords_w,
            cfg=cfg,
            grid_shape=(h_w, w_w),
        )
        if res.k_final > 1:
            wood_splits += 1

    # 3) Cas bande etroite 3 mm (6 sites de large a 0.5 mm/site sur grille 16x24)
    h_b, w_b = 16, 24
    edges_b, lengths_b, coords_b = _grid_graph(h_b, w_b, step_mm=0.5)
    gt_band = np.zeros((h_b, w_b), dtype=np.int64)
    gt_band[:, 9:15] = 1  # 6 sites * 0.5 mm = 3.0 mm
    gt_flat = gt_band.ravel()
    is_band_edge = gt_flat[edges_b[:, 0]] != gt_flat[edges_b[:, 1]]

    band_ious = []
    recol_k_mismatches = 0
    for _ in range(trials):
        probs = np.zeros((len(edges_b), 3), dtype=np.float64)
        # Aretes de frontiere de la bande : J franc
        probs[is_band_edge, LABEL_J] = rng.uniform(0.82, 0.96, size=int(is_band_edge.sum()))
        probs[is_band_edge, LABEL_U] = rng.uniform(0.01, 0.05, size=int(is_band_edge.sum()))
        probs[is_band_edge, LABEL_C] = 1.0 - probs[is_band_edge, LABEL_J] - probs[is_band_edge, LABEL_U]
        # Aretes interieures : C
        n_in = int((~is_band_edge).sum())
        probs[~is_band_edge, LABEL_J] = rng.uniform(0.01, 0.12, size=n_in)
        probs[~is_band_edge, LABEL_U] = rng.uniform(0.02, 0.18, size=n_in)
        probs[~is_band_edge, LABEL_C] = 1.0 - probs[~is_band_edge, LABEL_J] - probs[~is_band_edge, LABEL_U]

        delta_e = np.where(is_band_edge, rng.uniform(0.15, 0.25, size=len(edges_b)), rng.uniform(0.0, 0.005, size=len(edges_b)))
        sigma_e = np.full(len(edges_b), 0.005)
        # Descripteurs distincts entre bande et fond (les 2 cotes du fond partagent le meme descripteur -> fusion non locale !)
        desc = np.zeros((h_b * w_b, 8), dtype=np.float64)
        desc[gt_flat == 0] = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        desc[gt_flat == 1] = np.array([0.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        desc += rng.normal(0.0, 0.08, size=desc.shape)

        # Jumeau 1 : contraste d'albedo nul ; Jumeau 2 : contraste d'albedo orthogonal fort
        albedo_0 = np.zeros(len(edges_b), dtype=np.float64)
        color_zone = (np.arange(h_b)[:, None] >= h_b // 2).astype(np.int64) * np.ones((1, w_b), dtype=np.int64)
        cf = color_zone.ravel()
        albedo_1 = np.where(cf[edges_b[:, 0]] != cf[edges_b[:, 1]], 0.9, 0.05)

        res0 = segment_with_albedo_guard(
            h_b * w_b, edges_b, lengths_b, probs, delta_e, albedo_0, sigma_e,
            eps_tot=0.01, descriptors=desc, node_coords_mm=coords_b, cfg=cfg, grid_shape=(h_b, w_b),
        )
        res1 = segment_with_albedo_guard(
            h_b * w_b, edges_b, lengths_b, probs, delta_e, albedo_1, sigma_e,
            eps_tot=0.01, descriptors=desc, node_coords_mm=coords_b, cfg=cfg, grid_shape=(h_b, w_b),
        )
        ev = evaluate_segmentation(res0.labels_final, gt_band)
        band_ious.append(ev["iou_per_class"].get(1, 0.0))
        stab = evaluate_recoloration_stability(res0.labels_final, res1.labels_final)
        if not stab["k_identical"] or res0.k_stage1 != res1.k_stage1:
            recol_k_mismatches += 1

    band_low_iou_count = sum(1 for v in band_ious if v < 0.70)
    check_bf = bool(bf_violations == 0 and bf_min_margin >= cfg.m0 - 1e-9)
    check_wood = bool(wood_splits <= max(1, trials // 10))
    check_band = bool(band_low_iou_count <= max(2, trials // 5))
    check_recol = bool(recol_k_mismatches == 0)
    passed = bool(check_bf and check_wood and check_band and check_recol)

    result = {
        "passed": passed,
        "checks": {
            "brute_force_theorems_1_3": check_bf,
            "wood_not_split": check_wood,
            "narrow_band_3mm_preserved": check_band,
            "recoloration_k_identical": check_recol,
        },
        "metrics": {
            "brute_force_trials": brute_force_trials,
            "brute_force_violations": bf_violations,
            "brute_force_min_margin": bf_min_margin,
            "wood_splits": wood_splits,
            "wood_trials": trials,
            "band_mean_iou": float(np.mean(band_ious)),
            "band_min_iou": float(np.min(band_ious)),
            "band_low_iou_count": band_low_iou_count,
            "recoloration_k_mismatches": recol_k_mismatches,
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

        for step in range(steps):
            optimizer.zero_grad(set_to_none=True)
            pred = model(
                b_out.features,
                batch.geom_film,
                batch.valid_mask,
                batch.edge_coords,
                pixel_size_mm=batch.pixel_size_mm,
                compute_predictive=True,
            )
            pred_recol = None
            if b_out_recol is not None:
                pred_recol = model(
                    b_out_recol.features,
                    batch.geom_film,
                    batch.valid_mask,
                    batch.edge_coords,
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
    from .simulator import GPUMicroSimulator, MicroSimulatorConfig

    dev = torch.device(device)
    _set_seed(seed)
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
) -> dict[str, Any]:
    """Evalue le modele sur T1 (veines vs marche), T2 (imprimes vernis & trame N/B), T3 (bande aveugle)."""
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
        for i in range(eval_batches):
            batch = sim.sample_batch(batch_size=batch_size, k_obs=k_obs, scenario=scenario, seed=seed + i)
            b_out = barrier(batch, use_recol=False, apply_gain_calibration=False)
            with torch.amp.autocast(device_type=device.type, dtype=amp_dtype, enabled=amp_enabled):
                pred = model(
                    b_out.features,
                    batch.geom_film,
                    batch.valid_mask,
                    batch.edge_coords,
                    pixel_size_mm=batch.pixel_size_mm,
                    compute_predictive=False,
                )
            all_probs.append(pred.probs_jcu.detach().float().cpu().numpy().reshape(-1, 3))
            all_labels.append(batch.edge_labels.detach().cpu().numpy().reshape(-1))
        probs_cat = np.concatenate(all_probs, axis=0)
        labels_cat = np.concatenate(all_labels, axis=0)
        out[tag] = evaluate_jcu_metrics(probs_cat, labels_cat)

    # Verdict synthétique des seuils KILL du Blueprint 1
    t1_auc = out["T1_veins_vs_step"].get("auc_j_vs_c", float("nan"))
    t2_false_j = out["T2_glossy_and_bw_weave"].get("false_j_on_c", float("nan"))
    t3_false_jc = out["T3_blind_band_single_view"].get("false_jc_high_conf_on_u", float("nan"))
    out["gates"] = {
        "T1_auc_gt_0_85": bool(math.isfinite(t1_auc) and t1_auc > 0.85),
        "T2_false_j_lt_0_10": bool(math.isfinite(t2_false_j) and t2_false_j < 0.10),
        "T3_false_jc_lt_0_05": bool(math.isfinite(t3_false_jc) and t3_false_jc < 0.05),
        "t1_auc": t1_auc,
        "t2_false_j": t2_false_j,
        "t3_false_jc_high_conf": t3_false_jc,
    }
    model.train()
    return out


def run_train(
    device: str = "cpu",
    steps: int = 500,
    batch_size: int = 16,
    k_obs: int = 32,
    lr: float = 3e-4,
    seed: int = 42,
    amp: bool = False,
    checkpoint_every: int = 200,
    resume: str = "auto",
    out_dir: str = "runs/train_v1",
    eval_batches: int = 16,
    max_minutes: float | None = None,
) -> dict[str, Any]:
    """Entrainement V1 reprenable sur F2 (garde anti-fuite banc activee)."""
    from .barrier import PhysicalBarrier
    from .donnees_io import training_path_guard
    from .model import SharedPyrStencilNet, compute_training_loss
    from .simulator import GPUMicroSimulator, MicroSimulatorConfig

    dev = torch.device(device)
    _set_seed(seed)
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    ckpt_last = out_p / "checkpoint_last.pt"
    ckpt_best = out_p / "checkpoint_best.pt"

    b_cfg = BarrierConfig()
    m_cfg = ModelConfig()
    s_cfg = MicroSimulatorConfig(k_obs=k_obs)

    barrier = PhysicalBarrier(b_cfg).to(dev)
    model = SharedPyrStencilNet(m_cfg).to(dev)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(steps, 1), eta_min=lr * 0.05)
    group_weights = torch.full((NUM_GROUPS,), 1.0 / NUM_GROUPS, device=dev)

    amp_enabled = bool(amp and dev.type == "cuda")
    amp_dtype = torch.bfloat16 if (amp_enabled and torch.cuda.is_bf16_supported()) else torch.float16
    use_scaler = bool(amp_enabled and amp_dtype == torch.float16)
    scaler = torch.amp.GradScaler("cuda", enabled=use_scaler)

    start_step = 0
    best_t1_auc = -1.0

    # Reprise de checkpoint
    resume_path: Path | None = None
    if resume == "auto" and ckpt_last.exists():
        resume_path = ckpt_last
    elif resume not in ("auto", "none", "") and Path(resume).exists():
        resume_path = Path(resume)

    if resume_path is not None:
        state = torch.load(resume_path, map_location=dev, weights_only=False)
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        if "scheduler" in state:
            scheduler.load_state_dict(state["scheduler"])
        if "group_weights" in state:
            group_weights = state["group_weights"].to(dev)
        start_step = int(state.get("step", 0))
        best_t1_auc = float(state.get("best_t1_auc", -1.0))

    stop_requested = False

    def _handle_sigusr1(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, _handle_sigusr1)

    def _save_ckpt(path: Path, step_idx: int) -> None:
        torch.save(
            {
                "step": step_idx,
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "scheduler": scheduler.state_dict(),
                "group_weights": group_weights.detach().cpu(),
                "best_t1_auc": best_t1_auc,
                "seed": seed,
                "barrier_cfg": asdict(b_cfg),
                "model_cfg": asdict(m_cfg),
                "sim_cfg": asdict(s_cfg),
            },
            path,
        )

    history: list[dict[str, Any]] = []
    t_start = time.perf_counter()
    if dev.type == "cuda":
        torch.cuda.reset_peak_memory_stats(dev)

    with training_path_guard():
        sim = GPUMicroSimulator(s_cfg, device=dev, seed=seed + start_step)
        model.train()
        for step in range(start_step, steps):
            if stop_requested:
                _save_ckpt(ckpt_last, step)
                break
            if max_minutes is not None and (time.perf_counter() - t_start) >= max_minutes * 60.0:
                _save_ckpt(ckpt_last, step)
                break

            batch = sim.sample_batch(batch_size=batch_size, k_obs=k_obs, scenario="mixed")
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

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=dev.type, dtype=amp_dtype, enabled=amp_enabled):
                pred = model(
                    b_out.features,
                    batch.geom_film,
                    batch.valid_mask,
                    batch.edge_coords,
                    pixel_size_mm=batch.pixel_size_mm,
                    compute_predictive=True,
                )
                pred_recol = None
                if b_out_recol is not None:
                    pred_recol = model(
                        b_out_recol.features,
                        batch.geom_film,
                        batch.valid_mask,
                        batch.edge_coords,
                        pixel_size_mm=batch.pixel_size_mm,
                        compute_predictive=False,
                    )
                loss, loss_info = compute_training_loss(
                    pred,
                    batch,
                    b_out,
                    pred_recol=pred_recol,
                    group_weights=group_weights,
                    cfg=m_cfg,
                )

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

            if (step + 1) % max(1, min(50, checkpoint_every)) == 0 or step == start_step:
                elapsed = time.perf_counter() - t_start
                charts_done = (step - start_step + 1) * batch_size
                rec = {
                    "step": step + 1,
                    "loss": float(loss.item()),
                    "lr": float(scheduler.get_last_lr()[0]),
                    "charts_per_s": float(charts_done / max(elapsed, 1e-6)),
                    **loss_info,
                }
                history.append(rec)
                print(
                    f"[step {step + 1:5d}/{steps}] loss={rec['loss']:.4f} "
                    f"jcu={rec.get('loss_jcu', float('nan')):.4f} "
                    f"charts/s={rec['charts_per_s']:.1f}",
                    flush=True,
                )

            if (step + 1) % checkpoint_every == 0 or (step + 1) == steps:
                _save_ckpt(ckpt_last, step + 1)

        final_step = step + 1 if steps > start_step else start_step
        _save_ckpt(ckpt_last, final_step)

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
        t1_auc = eval_res["gates"]["t1_auc"]
        if math.isfinite(t1_auc) and t1_auc > best_t1_auc:
            best_t1_auc = t1_auc
            _save_ckpt(ckpt_best, final_step)

    elapsed_total = time.perf_counter() - t_start
    peak_vram_mb = (
        float(torch.cuda.max_memory_allocated(dev) / (1024 ** 2))
        if dev.type == "cuda"
        else 0.0
    )
    summary = {
        "device": str(dev),
        "gpu_name": torch.cuda.get_device_name(dev) if dev.type == "cuda" else "cpu",
        "steps_completed": final_step,
        "batch_size": batch_size,
        "k_obs": k_obs,
        "elapsed_s": elapsed_total,
        "effective_charts_per_s": float(((final_step - start_step) * batch_size) / max(elapsed_total, 1e-6)),
        "peak_vram_mb": peak_vram_mb,
        "history_tail": history[-10:],
        "eval": eval_res,
        "checkpoint_last": str(ckpt_last),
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
    """Dry-run reel sur un objet MARTINE ou du banc (ZERO lecture de verite/)."""
    from .barrier import PhysicalBarrier
    from .donnees_io import load_view_patch
    from .model import SharedPyrStencilNet, build_grid_edge_coords
    from .multicut import segment_with_albedo_guard

    t0 = time.perf_counter()
    batch = load_view_patch(
        jeu=jeu,
        objet=objet,
        pose_idx=pose,
        tier=tier,
        patch_size=patch_size,
        auto_download=False,
    )
    assert batch.site_material_ids is None and batch.edge_labels is None, "Fuite verite/ detectee !"

    b_cfg = BarrierConfig()
    m_cfg = ModelConfig()
    g_cfg = GuardConfig()
    barrier = PhysicalBarrier(b_cfg)
    model = SharedPyrStencilNet(m_cfg)
    if checkpoint is not None and Path(checkpoint).exists():
        state = torch.load(checkpoint, map_location="cpu", weights_only=False)
        model.load_state_dict(state["model"])
    model.eval()

    _, _, _, h, w = batch.radiance.shape
    edge_coords, edges_uv, edge_lengths = build_grid_edge_coords(h, w, stride=stride, device=batch.radiance.device)
    edge_lengths_mm = edge_lengths * batch.pixel_size_mm * stride

    with torch.no_grad():
        b_out = barrier(batch, use_recol=False, apply_gain_calibration=True)
        pred = model(
            b_out.features,
            batch.geom_film,
            batch.valid_mask,
            edge_coords,
            pixel_size_mm=batch.pixel_size_mm,
            compute_predictive=True,
        )

    assert torch.isfinite(b_out.features).all(), "NaN/Inf dans sortie barriere F1"
    assert torch.isfinite(pred.probs_jcu).all(), "NaN/Inf dans probabilites JCU"

    # Extraction des grandeurs par site sur la grille sous-echantillonnee par `stride`
    hs, ws = (h + stride - 1) // stride, (w + stride - 1) // stride
    desc_sub = pred.site_descriptors[0, :, ::stride, ::stride].permute(1, 2, 0).reshape(-1, m_cfg.descriptor_dim).cpu().numpy()
    albedo_sub = b_out.albedo_hat[0, :, ::stride, ::stride].permute(1, 2, 0).reshape(-1, 3).cpu().numpy()
    res_sub = b_out.residual[0, :, :, ::stride, ::stride].cpu().numpy()  # [K, 3, hs, ws]
    res_flat = res_sub.reshape(res_sub.shape[0] * 3, -1).T  # [N, 3K]

    # Mesures par arete sans reseau (delta_e, contraste d'albedo, sigma_e)
    u_idx, v_idx = edges_uv[:, 0], edges_uv[:, 1]
    res_diff = np.linalg.norm(res_flat[u_idx] - res_flat[v_idx], axis=1)
    d_scale = float(np.median(np.linalg.norm(res_flat, axis=1)) + 1e-6)
    delta_e = res_diff / max(d_scale, 1e-6)
    albedo_contrast = np.linalg.norm(albedo_sub[u_idx] - albedo_sub[v_idx], axis=1)
    albedo_norm = np.clip(albedo_contrast / max(float(np.percentile(albedo_contrast, 95)) + 1e-6, 1e-6), 0.0, 1.0)
    sigma_e = np.full(len(edges_uv), float(np.median(delta_e) * 0.5 + 1e-4), dtype=np.float64)

    yy, xx = np.meshgrid(
        np.arange(hs) * batch.pixel_size_mm * stride,
        np.arange(ws) * batch.pixel_size_mm * stride,
        indexing="ij",
    )
    node_coords_mm = np.stack([yy.ravel(), xx.ravel()], axis=1).astype(np.float64)
    probs_np = pred.probs_jcu[0].cpu().numpy()

    seg = segment_with_albedo_guard(
        n_nodes=hs * ws,
        edges_uv=edges_uv,
        edge_lengths=edge_lengths_mm,
        probs_jcu=probs_np,
        delta_e=delta_e,
        albedo_contrast=albedo_norm,
        sigma_e=sigma_e,
        eps_tot=0.02,
        descriptors=desc_sub,
        node_coords_mm=node_coords_mm,
        cfg=g_cfg,
        grid_shape=(hs, ws),
    )

    elapsed = time.perf_counter() - t0
    result = {
        "jeu": jeu,
        "objet": objet,
        "tier": tier,
        "pose": pose,
        "radiance_shape": list(batch.radiance.shape),
        "n_leds_valid": int(batch.radiance.shape[1]),
        "pixel_size_mm": float(batch.pixel_size_mm),
        "basis_cols": int(b_out.basis_cols[0].item()) if b_out.basis_cols is not None else -1,
        "micro_slope_rms": float(torch.linalg.norm(b_out.micro_slope, dim=1).pow(2).mean().sqrt().item()),
        "valid_frac": float(batch.valid_mask.float().mean().item()),
        "k_stage1": seg.k_stage1,
        "k_final": seg.k_final,
        "certified_edge_frac": float(seg.certified_edges.mean()),
        "mean_p_u": float(probs_np[:, LABEL_U].mean()),
        "solver_used": seg.solver_used,
        "elapsed_s": elapsed,
        "zero_verite_read": True,
    }
    _save_json(result, out_path)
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
    p_tr.add_argument("--lr", type=float, default=3e-4)
    p_tr.add_argument("--seed", type=int, default=42)
    p_tr.add_argument("--amp", action="store_true")
    p_tr.add_argument("--checkpoint-every", type=int, default=200)
    p_tr.add_argument("--resume", type=str, default="auto")
    p_tr.add_argument("--eval-batches", type=int, default=16)
    p_tr.add_argument("--max-minutes", type=float, default=None)
    p_tr.add_argument("--out-dir", type=str, default="runs/train_v1")

    p_sg = sub.add_parser("smoke-gpu", help="Smoke test GPU borne (debit F2 + mini-entrainement + T1/T2/T3)")
    p_sg.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu")
    p_sg.add_argument("--steps", type=int, default=400)
    p_sg.add_argument("--batch-size", type=int, default=16)
    p_sg.add_argument("--k-obs", type=int, default=32)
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

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "smoke-t0":
        res = run_smoke_t0(out_path=args.out, seed=args.seed)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["passed"] else 1

    if args.command == "smoke-t4":
        res = run_smoke_t4(
            trials=args.trials,
            brute_force_trials=args.brute_force_trials,
            out_path=args.out,
            seed=args.seed,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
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
        print(json.dumps(res, indent=2, ensure_ascii=False))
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
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.command == "train":
        res = run_train(
            device=args.device,
            steps=args.steps,
            batch_size=args.batch_size,
            k_obs=args.k_obs,
            lr=args.lr,
            seed=args.seed,
            amp=args.amp,
            checkpoint_every=args.checkpoint_every,
            resume=args.resume,
            out_dir=args.out_dir,
            eval_batches=args.eval_batches,
            max_minutes=args.max_minutes,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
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
        print(json.dumps(combined, indent=2, ensure_ascii=False))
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
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

"""Boucle d'entrainement GPU de `RegionPhysGNN` sur le simulateur a la volee (`0 Go` EXR, reprise auto & `SIGUSR1`).

Pertes combinees :
1. BCE ponderee par classe + focal sur `edge_diff` (frontieres franches contre meme materiau / derive continue).
2. BCE auxiliaires sur `edge_drift` (veines/rampe continue) et `edge_blind` (bande aveugle).
3. Supervised Multi-Positive InfoNCE sur `z` et `z_loc` (rapproche le meme materiau meme a travers des couleurs
   diffuses differentes ou des morceaux deconnectes comme `s02c`).
4. Coherence par recoloration exacte P1 (`1 - cos(z, z_recol)` + divergence symetrique `JS(p_diff || p_diff_recol)`).
5. Supervision auxiliaire des parametres BRDF physiques (`log10(alpha)`, `is_metal`, `F0_rgb`, `has_relief`).
6. BCE sur la tete non locale `nonlocal_head` (RAG-2).
"""

from __future__ import annotations

import json
import math
import signal
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from reseau_regions.modele import RegionPhysGNN, calculer_features_paires
from reseau_regions.simulateur import generer_graphe_entrainement


def _supcon_loss(z: torch.Tensor, mat_id: torch.Tensor, temp: float = 0.12) -> torch.Tensor:
    """Perte contrastive multi-positifs supervisee sur les noeuds d'un graphe."""
    R = z.shape[0]
    if R < 4:
        return torch.tensor(0.0, device=z.device)
    sim = (z @ z.T) / temp  # [R, R]
    eye = torch.eye(R, device=z.device, dtype=torch.bool)
    pos = (mat_id.unsqueeze(1) == mat_id.unsqueeze(0)) & (~eye)
    has_pos = pos.any(dim=1)
    has_neg = ((mat_id.unsqueeze(1) != mat_id.unsqueeze(0)) & (~eye)).any(dim=1)
    valid = has_pos & has_neg
    if not valid.any():
        return torch.tensor(0.0, device=z.device)
    sim = sim.masked_fill(eye, -1e9)
    log_prob = sim - torch.logsumexp(sim, dim=1, keepdim=True)
    mean_log_pos = (log_prob * pos.to(z.dtype)).sum(dim=1) / pos.sum(dim=1).clamp_min(1).to(z.dtype)
    return (-mean_log_pos[valid]).mean()


def _focal_bce_with_logits(
    logits: torch.Tensor,
    targets: torch.Tensor,
    pos_weight: float = 2.0,
    gamma: float = 1.5,
) -> torch.Tensor:
    if logits.numel() == 0:
        return torch.tensor(0.0, device=logits.device)
    pw = torch.tensor(pos_weight, device=logits.device, dtype=logits.dtype)
    bce = F.binary_cross_entropy_with_logits(logits, targets, pos_weight=pw, reduction="none")
    p = torch.sigmoid(logits)
    pt = torch.where(targets > 0.5, p, 1.0 - p)
    mod = (1.0 - pt).clamp_min(1e-4).pow(gamma)
    return (mod * bce).mean()


def _js_bernoulli(logits_a: torch.Tensor, logits_b: torch.Tensor) -> torch.Tensor:
    if logits_a.numel() == 0:
        return torch.tensor(0.0, device=logits_a.device)
    pa = torch.sigmoid(logits_a).clamp(1e-5, 1.0 - 1e-5)
    pb = torch.sigmoid(logits_b).clamp(1e-5, 1.0 - 1e-5)
    pm = 0.5 * (pa + pb)
    kl_a = pa * torch.log(pa / pm) + (1.0 - pa) * torch.log((1.0 - pa) / (1.0 - pm))
    kl_b = pb * torch.log(pb / pm) + (1.0 - pb) * torch.log((1.0 - pb) / (1.0 - pm))
    return 0.5 * (kl_a + kl_b).mean()


def calculer_perte_graphe(
    modele: RegionPhysGNN,
    g: dict[str, Any],
) -> tuple[torch.Tensor, dict[str, float]]:
    """Calcule la perte multi-taches totale sur un graphe simule (et son jumeau recolore)."""
    out = modele(g["entrees"])
    edge_diff = g["edge_diff"]
    edge_drift = g["edge_drift"]
    edge_blind = g["edge_blind"]
    mat_id = g["mat_id"]

    # Poids plus fort sur les aretes en derive continue (faux positifs interdits sur s06b !)
    pw = 2.2
    if edge_diff.numel() > 0:
        l_edge_raw = F.binary_cross_entropy_with_logits(
            out["logit_diff"], edge_diff, pos_weight=torch.tensor(pw, device=edge_diff.device), reduction="none"
        )
        p = torch.sigmoid(out["logit_diff"])
        pt = torch.where(edge_diff > 0.5, p, 1.0 - p)
        w_e = (1.0 - pt).clamp_min(1e-4).pow(1.5) * (1.0 + 1.5 * edge_drift)
        # Reduire la penalite sur les aretes strictement aveugles
        w_e = w_e * (1.0 - 0.5 * edge_blind)
        l_diff = (w_e * l_edge_raw).mean()
        l_drift = F.binary_cross_entropy_with_logits(out["logit_drift"], edge_drift)
        l_blind = F.binary_cross_entropy_with_logits(out["logit_blind"], edge_blind)
    else:
        l_diff = l_drift = l_blind = torch.tensor(0.0, device=mat_id.device)

    # Contraste supervise (meme materiau rassemble a travers couleurs & morceaux deconnectes)
    l_con = _supcon_loss(out["z"], mat_id, temp=0.12) + 0.5 * _supcon_loss(out["z_loc"], mat_id, temp=0.15)

    # Tete non locale RAG-2
    nl_u, nl_v, nl_diff = g["nl_u"], g["nl_v"], g["nl_diff"]
    if nl_u.numel() > 0:
        phys_nl = calculer_features_paires(g["entrees"]["stats"], nl_u, nl_v, inclure_geo=False)
        logit_nl = modele.scorer_paires_non_locales(
            out["h0"][nl_u], out["z_loc"][nl_u], out["h0"][nl_v], out["z_loc"][nl_v], phys_nl
        )
        l_nl = _focal_bce_with_logits(logit_nl, nl_diff, pos_weight=1.5, gamma=1.0)
    else:
        l_nl = torch.tensor(0.0, device=mat_id.device)

    # Auxiliaire physique BRDF (ancrage de l'espace latent)
    ptgt = g["phys_target"]
    pout = out["phys_aux"]
    l_phys = (
        F.smooth_l1_loss(pout[:, 0], ptgt[:, 0])
        + F.binary_cross_entropy_with_logits(pout[:, 1], ptgt[:, 1])
        + F.smooth_l1_loss(torch.sigmoid(pout[:, 2:5]), ptgt[:, 2:5])
        + 0.5 * F.binary_cross_entropy_with_logits(pout[:, 5], ptgt[:, 5])
    )

    # Coherence exacte par recoloration diffuse P1
    l_recol = torch.tensor(0.0, device=mat_id.device)
    if g["entrees_recol"] is not None:
        out_r = modele(g["entrees_recol"])
        l_recol_z = (1.0 - (out["z"] * out_r["z"]).sum(dim=-1)).mean() + 0.5 * (1.0 - (out["z_loc"] * out_r["z_loc"]).sum(dim=-1)).mean()
        l_recol_e = _js_bernoulli(out["logit_diff"], out_r["logit_diff"])
        l_recol = l_recol_z + 2.0 * l_recol_e

    loss = 1.5 * l_diff + 0.25 * l_drift + 0.20 * l_blind + 0.65 * l_con + 0.80 * l_nl + 0.20 * l_phys + 0.80 * l_recol
    logs = {
        "loss": float(loss.detach().item()),
        "l_diff": float(l_diff.detach().item()),
        "l_con": float(l_con.detach().item()),
        "l_nl": float(l_nl.detach().item()),
        "l_recol": float(l_recol.detach().item()),
        "l_phys": float(l_phys.detach().item()),
    }
    return loss, logs


def _auc_rapide(scores: np.ndarray, labels: np.ndarray) -> float:
    pos = labels > 0.5
    neg = ~pos
    n_pos, n_neg = int(pos.sum()), int(neg.sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ordre = np.argsort(scores)
    rangs = np.empty_like(ordre, dtype=np.float64)
    rangs[ordre] = np.arange(1, len(scores) + 1, dtype=np.float64)
    return float((rangs[pos].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


@torch.no_grad()
def evaluer_validation_synthetique(
    modele: RegionPhysGNN,
    device: torch.device,
    n_graphes: int = 24,
    graine: int = 9999,
) -> dict[str, float]:
    """Validation strictement hors banc sur un jeu fixe de graphes simules (multi, drift, bande, recoloration)."""
    modele.eval()
    gen = torch.Generator(device=device).manual_seed(graine)
    all_s, all_y = [], []
    drift_fp = []
    recol_deltas = []
    nl_s, nl_y = [], []

    for i in range(n_graphes):
        sc = i % 5
        g = generer_graphe_entrainement(device=device, R=280, scenario=sc, avec_recoloration=(sc in (0, 1, 4)), gen=gen)
        out = modele(g["entrees"])
        pd = torch.sigmoid(out["logit_diff"]).cpu().numpy()
        ey = g["edge_diff"].cpu().numpy()
        all_s.append(pd)
        all_y.append(ey)
        if sc == 1 and len(pd):
            drift_fp.append(float((pd > 0.5).mean()))
        if g["entrees_recol"] is not None and len(pd):
            out_r = modele(g["entrees_recol"])
            pd_r = torch.sigmoid(out_r["logit_diff"]).cpu().numpy()
            recol_deltas.append(float(np.abs(pd - pd_r).mean()))
        if g["nl_u"].numel() > 0:
            phys_nl = calculer_features_paires(g["entrees"]["stats"], g["nl_u"], g["nl_v"], inclure_geo=False)
            p_nl = torch.sigmoid(modele.scorer_paires_non_locales(
                out["h0"][g["nl_u"]], out["z_loc"][g["nl_u"]], out["h0"][g["nl_v"]], out["z_loc"][g["nl_v"]], phys_nl
            )).cpu().numpy()
            nl_s.append(p_nl)
            nl_y.append(g["nl_diff"].cpu().numpy())

    auc_edge = _auc_rapide(np.concatenate(all_s), np.concatenate(all_y))
    auc_nl = _auc_rapide(np.concatenate(nl_s), np.concatenate(nl_y)) if nl_s else float("nan")
    return {
        "val_edge_auc": auc_edge,
        "val_nl_auc": auc_nl,
        "val_drift_fp50": float(np.mean(drift_fp)) if drift_fp else 0.0,
        "val_recol_mae": float(np.mean(recol_deltas)) if recol_deltas else 0.0,
    }


def entrainer_modele(
    out_dir: Path,
    steps: int = 2500,
    graphs_per_step: int = 4,
    lr: float = 4e-4,
    seed: int = 42,
    device_str: str = "cuda",
    amp: bool = True,
    max_minutes: float = 25.0,
    eval_every: int = 250,
    resume: bool = True,
) -> dict[str, Any]:
    """Entraine `RegionPhysGNN` sur le simulateur GPU avec sauvegarde atomique et reprise sur SIGUSR1."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device(device_str if (device_str == "cpu" or torch.cuda.is_available()) else "cpu")
    torch.manual_seed(seed)
    np.random.seed(seed)

    modele = RegionPhysGNN().to(device)
    optim = torch.optim.AdamW(modele.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(optim, T_max=max(steps, 1), eta_min=lr * 0.03)
    use_amp = amp and device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    scaler = torch.amp.GradScaler("cuda", enabled=(use_amp and amp_dtype == torch.float16))

    start_step = 0
    best_score = -1e9
    ckpt_last = out_dir / "last.pt"
    ckpt_best = out_dir / "best.pt"
    if resume and ckpt_last.is_file():
        st = torch.load(ckpt_last, map_location=device, weights_only=False)
        modele.load_state_dict(st["model"])
        optim.load_state_dict(st["optim"])
        sched.load_state_dict(st["sched"])
        start_step = int(st.get("step", 0))
        best_score = float(st.get("best_score", -1e9))
        print(f"[resume] step={start_step}, best_score={best_score:.4f}", flush=True)

    stop_flag = {"stop": False}

    def _handle_sig(*_: Any) -> None:
        stop_flag["stop"] = True

    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    t0 = time.perf_counter()
    gen = torch.Generator(device=device).manual_seed(seed + 1000 * start_step)
    historique: list[dict[str, Any]] = []
    acc_logs: dict[str, float] = {}
    acc_n = 0

    def _sauver(chemin: Path, step_i: int, score_i: float, val_info: dict[str, float] | None = None) -> None:
        tmp = chemin.with_suffix(".tmp.pt")
        torch.save({
            "step": step_i,
            "best_score": score_i,
            "model": modele.state_dict(),
            "optim": optim.state_dict(),
            "sched": sched.state_dict(),
            "val": val_info or {},
            "seed": seed,
        }, tmp)
        tmp.replace(chemin)

    n_params = sum(p.numel() for p in modele.parameters())
    print(f"[train] device={device} amp={use_amp} ({amp_dtype}) params={n_params:,} steps={steps} g/step={graphs_per_step}", flush=True)

    step = start_step
    for step in range(start_step + 1, steps + 1):
        modele.train()
        optim.zero_grad(set_to_none=True)
        step_loss_val = 0.0
        for g_i in range(graphs_per_step):
            R_sim = 256 if (g_i % 2 == 0) else 320
            avec_rec = (g_i == 0)
            g = generer_graphe_entrainement(device=device, R=R_sim, avec_recoloration=avec_rec, gen=gen)
            with torch.amp.autocast("cuda", enabled=use_amp, dtype=amp_dtype):
                loss, logs = calculer_perte_graphe(modele, g)
                loss_scaled = loss / float(graphs_per_step)
            if scaler.is_enabled():
                scaler.scale(loss_scaled).backward()
            else:
                loss_scaled.backward()
            step_loss_val += logs["loss"] / float(graphs_per_step)
            for k_l, v_l in logs.items():
                acc_logs[k_l] = acc_logs.get(k_l, 0.0) + v_l
            acc_n += 1

        if scaler.is_enabled():
            scaler.unscale_(optim)
            torch.nn.utils.clip_grad_norm_(modele.parameters(), 2.0)
            scaler.step(optim)
            scaler.update()
        else:
            torch.nn.utils.clip_grad_norm_(modele.parameters(), 2.0)
            optim.step()
        sched.step()

        elapsed_min = (time.perf_counter() - t0) / 60.0
        if step % 50 == 0 or step == 1:
            avg = {k: v / max(acc_n, 1) for k, v in acc_logs.items()}
            print(
                f"step {step:5d}/{steps} | {elapsed_min:5.2f}m | loss={avg.get('loss', 0):.4f} "
                f"diff={avg.get('l_diff', 0):.4f} con={avg.get('l_con', 0):.4f} "
                f"nl={avg.get('l_nl', 0):.4f} recol={avg.get('l_recol', 0):.4f} lr={sched.get_last_lr()[0]:.2e}",
                flush=True,
            )
            acc_logs.clear()
            acc_n = 0

        if step % eval_every == 0 or step == steps or elapsed_min >= max_minutes or stop_flag["stop"]:
            val = evaluer_validation_synthetique(modele, device=device, n_graphes=25, graine=9999)
            score = 0.5 * val["val_edge_auc"] + 0.5 * val["val_nl_auc"] - 0.5 * val["val_drift_fp50"] - val["val_recol_mae"]
            entry = {"step": step, "elapsed_min": round(elapsed_min, 2), "score": round(score, 4), **val}
            historique.append(entry)
            print(
                f"[val] step {step:5d} | edge_auc={val['val_edge_auc']:.4f} nl_auc={val['val_nl_auc']:.4f} "
                f"drift_fp50={val['val_drift_fp50']:.4f} recol_mae={val['val_recol_mae']:.4f} score={score:.4f}",
                flush=True,
            )
            _sauver(ckpt_last, step, best_score, val)
            if score > best_score:
                best_score = score
                _sauver(ckpt_best, step, best_score, val)
            (out_dir / "historique.json").write_text(json.dumps(historique, indent=2), encoding="utf-8")
            if elapsed_min >= max_minutes or stop_flag["stop"]:
                print(f"[stop] arret propre a step={step} ({elapsed_min:.2f} min)", flush=True)
                break

    return {
        "steps_done": step,
        "elapsed_min": (time.perf_counter() - t0) / 60.0,
        "best_score": best_score,
        "ckpt_best": str(ckpt_best),
        "historique": historique,
    }

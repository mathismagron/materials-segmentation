# Provenance : vendore en autonomie depuis `methode/reseau-regions` (commit ac55f86 sur base V4.5 7994485, audit PASS).
# Import interne reecrit vers `hybride_unifie.gnn`, garde anti-fuite partagee (`hybride_unifie.garde`).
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

from hybride_unifie.gnn.modele import RegionPhysGNN, calculer_features_paires, preparer_entrees_graphe_torch
from hybride_unifie.gnn.simulateur import generer_graphe_entrainement


def _pairwise_cosine_loss(z: torch.Tensor, mat_id: torch.Tensor, scale: float = 8.0, bias: float = 0.45) -> torch.Tensor:
    """Perte contrastive equilibree 50/50 sur `cos(z_i, z_j)` (plancher exact 0, calibre directement d_emb)."""
    R = z.shape[0]
    if R < 4:
        return torch.tensor(0.0, device=z.device)
    cos_m = z @ z.T  # [R, R]
    eye = torch.eye(R, device=z.device, dtype=torch.bool)
    same = (mat_id.unsqueeze(1) == mat_id.unsqueeze(0)) & (~eye)
    diff = (mat_id.unsqueeze(1) != mat_id.unsqueeze(0)) & (~eye)
    # Logit de "meme materiau" : +inf quand cos -> 1, -inf quand cos < bias
    logits = scale * (cos_m - bias)
    loss_same = F.softplus(-logits[same]).mean() if same.any() else torch.tensor(0.0, device=z.device)
    loss_diff = F.softplus(logits[diff]).mean() if diff.any() else torch.tensor(0.0, device=z.device)
    if same.any() and diff.any():
        return 0.5 * (loss_same + loss_diff)
    return loss_same + loss_diff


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


def _construire_superclusters_entrainement(
    raw: dict[str, Any],
    mat_id: torch.Tensor,
) -> tuple[dict[str, torch.Tensor], torch.Tensor] | None:
    """Regroupe les regions en sous-clusters spatiaux + paires d'observation partielle (calotte saturee vs bord aveugle)."""
    device = mat_id.device
    pts = raw["centres_3d"]
    w = raw["poids_ang"]  # [R, 2, B]
    s = raw["compte_sature"]  # [R, 2, B]
    etroit = raw["tranches_centres_deg"] < 15.0
    has_nar_r = ((w[:, :, etroit].sum(dim=(1, 2)) > 0) | (s[:, :, etroit].sum(dim=(1, 2)) > 0))

    uniq_m = torch.unique(mat_id)
    group_ids: list[torch.Tensor] = []
    group_mats: list[int] = []
    group_drop_nar: list[bool] = []
    for m in uniq_m.tolist():
        idx_m = torch.nonzero(mat_id == m, as_tuple=False).ravel()
        if len(idx_m) < 6:
            if len(idx_m) >= 2:
                group_ids.append(idx_m)
                group_mats.append(int(m))
                group_drop_nar.append(False)
            continue
        # 1. Decoupe spatiale en 2 moities (reproduit les 2 moities de s02c ou poignee/bouton de moka_pot)
        p_m = pts[idx_m]
        axe = F.normalize(torch.randn(3, device=device), dim=-1)
        proj = p_m @ axe
        med = proj.median()
        g1 = idx_m[proj <= med]
        g2 = idx_m[proj > med]
        if len(g1) >= 2:
            group_ids.append(g1)
            group_mats.append(int(m))
            group_drop_nar.append(False)
        if len(g2) >= 2:
            group_ids.append(g2)
            group_mats.append(int(m))
            group_drop_nar.append(False)
        # 2. Paire d'observation partielle (calotte speculaire/saturee vs bord rasant aveugle du MEME materiau !)
        # Indispensable pour que `spheres__specular` (V = 8 et V = 1) et `moka_pot` alu restent K = 1 !
        obs_m = idx_m[has_nar_r[idx_m]]
        bli_m = idx_m[~has_nar_r[idx_m]]
        if len(obs_m) >= 3 and len(bli_m) >= 3:
            group_ids.append(obs_m)
            group_mats.append(int(m))
            group_drop_nar.append(False)
            group_ids.append(bli_m)
            group_mats.append(int(m))
            group_drop_nar.append(False)
        elif len(g2) >= 3 and float(torch.rand(1, device=device).item()) < 0.45:
            # Masquage synthetique des tranches etroites sur un sous-cluster du meme materiau (simule un bord aveugle V = 1)
            group_ids.append(g2)
            group_mats.append(int(m))
            group_drop_nar.append(True)

    G = len(group_ids)
    if G < 2:
        return None

    R = mat_id.shape[0]
    # Matrice d'incidence [G, R]
    M_inc = torch.zeros((G, R), device=device, dtype=torch.float32)
    for gi, idx_g in enumerate(group_ids):
        M_inc[gi, idx_g] = 1.0

    ppx = M_inc @ raw["poids_px"]  # [G]
    centres = (M_inc @ (raw["centres_3d"] * raw["poids_px"][:, None])) / ppx.clamp_min(1.0)[:, None]
    nm = M_inc @ (raw["normales_moy"] * raw["poids_px"][:, None])
    normales = F.normalize(nm, dim=-1)
    courb = (M_inc @ (raw["courbure_locale"] * raw["poids_px"])) / ppx.clamp_min(1.0)

    w_g = torch.einsum("gr,rfb->gfb", M_inc, w)
    ex_bg = torch.einsum("gr,rfbc->gfbc", M_inc, raw["exces_brut_rvb"] * w.unsqueeze(-1)) / w_g.clamp_min(1e-6).unsqueeze(-1)
    ex_ng = torch.einsum("gr,rfbc->gfbc", M_inc, raw["exces_rvb"] * w.unsqueeze(-1)) / w_g.clamp_min(1e-6).unsqueeze(-1)
    c_ag = torch.einsum("gr,rfb->gfb", M_inc, raw["compte_ang"])
    c_sg = torch.einsum("gr,rfb->gfb", M_inc, s)
    ct = raw["compte_ang"] + s
    ct_g = c_ag + c_sg
    ts_g = torch.einsum("gr,rfb->gfb", M_inc, raw["taux_sature"] * ct) / ct_g.clamp_min(1.0)

    pchi = raw["poids_chi"]
    pchi_g = torch.einsum("gr,rf->gf", M_inc, pchi)
    chi_g = torch.einsum("gr,rfc->gfc", M_inc, raw["chi_spec"] * pchi.unsqueeze(-1)) / pchi_g.clamp_min(1e-6).unsqueeze(-1)

    # Appliquer le masquage d'observation partielle (tranches etroites coupees) sur les sous-clusters marques
    drop_mask = torch.tensor(group_drop_nar, device=device, dtype=torch.bool)
    if drop_mask.any():
        nar_m = etroit.view(1, 1, -1) & drop_mask.view(-1, 1, 1)
        w_g = torch.where(nar_m, torch.zeros_like(w_g), w_g)
        c_ag = torch.where(nar_m, torch.zeros_like(c_ag), c_ag)
        c_sg = torch.where(nar_m, torch.zeros_like(c_sg), c_sg)
        ts_g = torch.where(nar_m, torch.zeros_like(ts_g), ts_g)
        ex_bg = torch.where(nar_m.unsqueeze(-1), torch.zeros_like(ex_bg), ex_bg)
        ex_ng = torch.where(nar_m.unsqueeze(-1), torch.zeros_like(ex_ng), ex_ng)
        pchi_g = torch.where(drop_mask.view(-1, 1), torch.zeros_like(pchi_g), pchi_g)
        chi_g = torch.where(drop_mask.view(-1, 1, 1), torch.zeros_like(chi_g), chi_g)

    mr_g = None
    if raw["micro_relief"] is not None:
        mr = raw["micro_relief"]
        mr_g = (M_inc @ (mr * raw["poids_px"][:, None])) / ppx.clamp_min(1.0)[:, None]

    # Mise a l'echelle canonique identique a `_regrouper_donnees_clusters(..., cap_px=30.0)` en inference RAG-2 !
    sc = (30.0 / ppx.clamp_min(1.0)).clamp_max(1.0)
    ppx_c = ppx * sc
    w_gc = w_g * sc[:, None, None]
    c_agc = torch.where(c_ag > 0, (c_ag * sc[:, None, None]).clamp_min(1.0), torch.zeros_like(c_ag))
    c_sgc = c_sg * sc[:, None, None]
    pchi_gc = pchi_g * sc[:, None]

    entrees_g = preparer_entrees_graphe_torch(
        exces_brut_rvb=ex_bg,
        exces_rvb=ex_ng,
        poids_ang=w_gc,
        compte_ang=c_agc,
        compte_sature=c_sgc,
        taux_sature=ts_g,
        chi_spec=chi_g,
        poids_chi=pchi_gc,
        tranches_centres_deg=raw["tranches_centres_deg"],
        poids_px=ppx_c,
        centres_3d=centres,
        normales_moy=normales,
        courbure_locale=courb,
        aretes=torch.zeros((0, 2), device=device, dtype=torch.long),
        longueurs_aretes=torch.zeros(0, device=device),
        sigma_diffus=raw["sigma_diffus"],
        seuil_sature_brut=raw["seuil_sature_brut"],
        micro_relief=mr_g,
    )
    return entrees_g, torch.tensor(group_mats, device=device, dtype=torch.long)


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

    # Perte d'aretes strictement equilibree 50/50 (plein poids sur tranches etroites ET moyennes < 30 deg pour V = 1 !)
    edge_mid = g.get("edge_mid_obs")
    if edge_diff.numel() > 0:
        bce_raw = F.binary_cross_entropy_with_logits(out["logit_diff"], edge_diff, reduction="none")
        if edge_mid is not None:
            # Plein poids (1,0) sur toute arete avec tranche < 30 deg (Bins 0..4) ou micro-relief ; 0,55 sur vrai fond aveugle (>= 30 deg)
            w_vis = 0.55 + 0.45 * edge_mid
        else:
            w_vis = 1.0 - 0.35 * edge_blind
        pos_m = edge_diff > 0.5
        neg_m = ~pos_m
        if pos_m.any() and neg_m.any():
            l_pos = (bce_raw[pos_m] * w_vis[pos_m]).sum() / w_vis[pos_m].sum().clamp_min(1e-6)
            # Hard-positive mining pondere par visibilite (evite toute hallucination geometrique en vrai fond aveugle)
            k_hpos = max(1, int(0.25 * int(pos_m.sum().item())))
            l_hpos = torch.topk(bce_raw[pos_m] * w_vis[pos_m], k=k_hpos).values.mean()
            w_neg = w_vis[neg_m] * (1.0 + 2.0 * edge_drift[neg_m])
            l_neg = (bce_raw[neg_m] * w_neg).sum() / w_neg.sum().clamp_min(1e-6)
            # Hard-negative mining sur faux positifs (facettes, derive finition metal, rocher micro-relief)
            k_hard = max(1, int(0.15 * int(neg_m.sum().item())))
            l_hard = torch.topk(bce_raw[neg_m], k=k_hard).values.mean()
            l_diff = 0.35 * l_pos + 0.15 * l_hpos + 0.35 * l_neg + 0.15 * l_hard
        elif neg_m.any():
            w_neg = w_vis[neg_m] * (1.0 + 2.0 * edge_drift[neg_m])
            l_neg = (bce_raw[neg_m] * w_neg).sum() / w_neg.sum().clamp_min(1e-6)
            k_hard = max(1, int(0.15 * int(neg_m.sum().item())))
            l_hard = torch.topk(bce_raw[neg_m], k=k_hard).values.mean()
            l_diff = 0.65 * l_neg + 0.35 * l_hard
        else:
            l_diff = bce_raw.mean()
        l_drift = F.binary_cross_entropy_with_logits(out["logit_drift"], edge_drift)
        l_blind = F.binary_cross_entropy_with_logits(out["logit_blind"], edge_blind)
    else:
        l_diff = l_drift = l_blind = torch.tensor(0.0, device=mat_id.device)

    # Contraste cosinus equilibre (meme materiau -> cos ~ 1, different -> cos < 0.2)
    l_con = _pairwise_cosine_loss(out["z"], mat_id, scale=8.0, bias=0.45) + 0.5 * _pairwise_cosine_loss(out["z_loc"], mat_id, scale=8.0, bias=0.45)

    # Tete non locale RAG-2 equilibree 50/50 (paires de regions + paires de super-clusters regroupes haute SNR !)
    nl_u, nl_v, nl_diff = g["nl_u"], g["nl_v"], g["nl_diff"]
    l_nl = torch.tensor(0.0, device=mat_id.device)
    if nl_u.numel() > 0:
        phys_nl = calculer_features_paires(g["entrees"]["stats"], nl_u, nl_v, inclure_geo=False)
        logit_nl = modele.scorer_paires_non_locales(
            out["h0"][nl_u], out["z_loc"][nl_u], out["h0"][nl_v], out["z_loc"][nl_v], phys_nl
        )
        bce_nl = F.binary_cross_entropy_with_logits(logit_nl, nl_diff, reduction="none")
        p_nl_m = nl_diff > 0.5
        n_nl_m = ~p_nl_m
        l_nl = 0.5 * (bce_nl[p_nl_m].mean() + bce_nl[n_nl_m].mean()) if (p_nl_m.any() and n_nl_m.any()) else bce_nl.mean()

    raw_pool = g["entrees"].get("raw_pool")
    # Ne jamais regrouper deux moities opposees d'une rampe continue +/-0,55 dex (scenario == 1) dans nonlocal_head !
    if raw_pool is not None and int(g.get("scenario", -1)) != 1:
        sc_res = _construire_superclusters_entrainement(raw_pool, mat_id)
        if sc_res is not None:
            eg, g_mats = sc_res
            G = len(g_mats)
            h_g, z_g = modele.encoder_local(eg["bin_feat"], eg["bin_obs"], eg["reg_feat"])
            pa, pb = torch.triu_indices(G, G, offset=1, device=mat_id.device)
            if pa.numel() > 0:
                pf_g = calculer_features_paires(eg["stats"], pa, pb, inclure_geo=False)
                logit_g = modele.scorer_paires_non_locales(h_g[pa], z_g[pa], h_g[pb], z_g[pb], pf_g)
                tgt_g = (g_mats[pa] != g_mats[pb]).to(torch.float32)
                bce_g = F.binary_cross_entropy_with_logits(logit_g, tgt_g, reduction="none")
                pg_m, ng_m = tgt_g > 0.5, tgt_g <= 0.5
                l_nl_g = 0.5 * (bce_g[pg_m].mean() + bce_g[ng_m].mean()) if (pg_m.any() and ng_m.any()) else bce_g.mean()
                l_nl = 0.5 * l_nl + 0.5 * l_nl_g

    # Auxiliaire physique BRDF (ancrage de l'espace latent)
    ptgt = g["phys_target"]
    pout = out["phys_aux"]
    l_phys = (
        F.smooth_l1_loss(pout[:, 0], ptgt[:, 0])
        + F.binary_cross_entropy_with_logits(pout[:, 1], ptgt[:, 1])
        + F.smooth_l1_loss(torch.sigmoid(pout[:, 2:5]), ptgt[:, 2:5])
        + 0.5 * F.binary_cross_entropy_with_logits(pout[:, 5], ptgt[:, 5])
    )

    # Coherence exacte par recoloration diffuse P1 (inclut aussi nonlocal_head pour invariance RAG-2 !)
    l_recol = torch.tensor(0.0, device=mat_id.device)
    if g["entrees_recol"] is not None:
        out_r = modele(g["entrees_recol"])
        l_recol_z = (1.0 - (out["z"] * out_r["z"]).sum(dim=-1)).mean() + 0.5 * (1.0 - (out["z_loc"] * out_r["z_loc"]).sum(dim=-1)).mean()
        l_recol_e = _js_bernoulli(out["logit_diff"], out_r["logit_diff"])
        l_recol_nl = torch.tensor(0.0, device=mat_id.device)
        if nl_u.numel() > 0:
            phys_nl_r = calculer_features_paires(g["entrees_recol"]["stats"], nl_u, nl_v, inclure_geo=False)
            logit_nl_r = modele.scorer_paires_non_locales(
                out_r["h0"][nl_u], out_r["z_loc"][nl_u], out_r["h0"][nl_v], out_r["z_loc"][nl_v], phys_nl_r
            )
            l_recol_nl = _js_bernoulli(logit_nl, logit_nl_r)
        l_recol = l_recol_z + 2.0 * l_recol_e + 1.5 * l_recol_nl

    loss = 1.8 * l_diff + 0.25 * l_drift + 0.20 * l_blind + 1.0 * l_con + 1.2 * l_nl + 0.35 * l_phys + 0.45 * l_recol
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
    n_graphes: int = 30,
    graine: int = 9999,
) -> dict[str, float]:
    """Validation strictement hors banc sur un jeu fixe de graphes simules larges (multi, V=1, drift, relief, recoloration)."""
    modele.eval()
    gen = torch.Generator(device=device).manual_seed(graine)
    all_s, all_y = [], []
    drift_fp = []
    recol_deltas = []
    nl_s, nl_y = [], []

    for i in range(n_graphes):
        sc = i % 6
        v_force = 1 if (i % 3 == 0) else None
        g = generer_graphe_entrainement(
            device=device, R=280, scenario=sc, force_n_vues=v_force, avec_recoloration=(sc in (0, 1, 4, 5)), gen=gen,
        )
        out = modele(g["entrees"])
        pd = torch.sigmoid(out["logit_diff"]).cpu().numpy()
        ey = g["edge_diff"].cpu().numpy()
        all_s.append(pd)
        all_y.append(ey)
        if sc in (0, 1) and len(pd):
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
    init_ckpt: Path | None = None,
) -> dict[str, Any]:
    """Entraine `RegionPhysGNN` sur le simulateur GPU avec sauvegarde atomique et reprise sur SIGUSR1."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device(device_str if (device_str == "cpu" or torch.cuda.is_available()) else "cpu")
    torch.manual_seed(seed)
    np.random.seed(seed)

    if device.type == "cuda":
        torch.set_float32_matmul_precision("high")
    modele = RegionPhysGNN().to(device)
    optim = torch.optim.AdamW(modele.parameters(), lr=lr, weight_decay=1e-4)
    warmup_steps = min(100, max(10, steps // 20))

    def _lr_lambda(s: int) -> float:
        if s < warmup_steps:
            return float(s + 1) / float(warmup_steps)
        prog = float(s - warmup_steps) / float(max(steps - warmup_steps, 1))
        return 0.03 + 0.97 * 0.5 * (1.0 + math.cos(math.pi * min(prog, 1.0)))

    sched = torch.optim.lr_scheduler.LambdaLR(optim, lr_lambda=_lr_lambda)
    # fp32 + TF32 sur L40S : 2,7M params tient en < 2 Go VRAM et elimine tout debordement bf16/fp16 dans GAT/attention
    use_amp = False
    amp_dtype = torch.float32
    scaler = torch.amp.GradScaler("cuda", enabled=False)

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
    elif init_ckpt is not None and Path(init_ckpt).is_file():
        st = torch.load(init_ckpt, map_location=device, weights_only=False)
        modele.load_state_dict(st["model"])
        print(f"[init_ckpt] poids charges depuis {init_ckpt} (step source={st.get('step', '?')})", flush=True)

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
        n_ok_g = 0
        for g_i in range(graphs_per_step):
            R_sim = 256 if (g_i % 2 == 0) else 320
            avec_rec = (g_i == 0)
            g = generer_graphe_entrainement(device=device, R=R_sim, avec_recoloration=avec_rec, gen=gen)
            with torch.amp.autocast("cuda", enabled=use_amp, dtype=amp_dtype):
                loss, logs = calculer_perte_graphe(modele, g)
                loss_scaled = loss / float(graphs_per_step)
            if not torch.isfinite(loss):
                continue
            loss_scaled.backward()
            n_ok_g += 1
            for k_l, v_l in logs.items():
                acc_logs[k_l] = acc_logs.get(k_l, 0.0) + v_l
            acc_n += 1

        if n_ok_g > 0:
            grad_ok = all((p.grad is None or torch.isfinite(p.grad).all()) for p in modele.parameters())
            if grad_ok:
                torch.nn.utils.clip_grad_norm_(modele.parameters(), 1.5)
                optim.step()
            else:
                optim.zero_grad(set_to_none=True)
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
            val = evaluer_validation_synthetique(modele, device=device, n_graphes=30, graine=9999)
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

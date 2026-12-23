"""Architecture neuronale `RegionPhysGNN` (encodeur par tranches + GNN d'aretes sur RAG + tete non locale).

Proprietes structurelles garanties :
- Aveuglement strict a l'albedo diffus (aucune entree `albedo_rvb` ni `albedo_lab` dans le reseau).
- Independance au dispositif P8 (indexe par angles physiques `theta_h`, aucune constante 30 LED).
- Symetrie exacte des aretes : `p_diff(i, j) == p_diff(j, i)` par construction.
- Aucun `torch.linalg.eigvalsh` (compatibilite totale L40S CUDA 13 / Vulcan).
- Aucun dropout actif en inference (`model.eval()` sans masque aleatoire).
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from reseau_regions.types import DonneesRegions

DIM_BIN = 30
DIM_REG = 41
DIM_EDGE_PHYS = 52
DIM_EDGE_GEO = 4
DIM_EDGE = DIM_EDGE_PHYS + DIM_EDGE_GEO  # 56


def _signed_log1p(x: torch.Tensor, scale: float) -> torch.Tensor:
    return torch.sign(x) * torch.log1p(torch.abs(x) / scale)


def preparer_entrees_graphe_torch(
    exces_brut_rvb: torch.Tensor,  # [R, 2, B, 3]
    exces_rvb: torch.Tensor,  # [R, 2, B, 3]
    poids_ang: torch.Tensor,  # [R, 2, B]
    compte_ang: torch.Tensor,  # [R, 2, B]
    compte_sature: torch.Tensor,  # [R, 2, B]
    taux_sature: torch.Tensor,  # [R, 2, B]
    chi_spec: torch.Tensor,  # [R, 2, 2]
    poids_chi: torch.Tensor,  # [R, 2]
    tranches_centres_deg: torch.Tensor,  # [B]
    poids_px: torch.Tensor,  # [R]
    centres_3d: torch.Tensor,  # [R, 3]
    normales_moy: torch.Tensor,  # [R, 3]
    courbure_locale: torch.Tensor,  # [R]
    aretes: torch.Tensor,  # [E, 2] long
    longueurs_aretes: torch.Tensor,  # [E]
    sigma_diffus: float | torch.Tensor,
    seuil_sature_brut: float | torch.Tensor,
    micro_relief: torch.Tensor | None = None,  # [R, 8] ou None
) -> dict[str, torch.Tensor]:
    """Construit les tenseurs normalises sans NaN ni albedo diffus, partages entre simulateur GPU et inference reelle."""
    device = exces_brut_rvb.device
    dtype = torch.float32
    R, _, B, _ = exces_brut_rvb.shape

    ex_b = torch.nan_to_num(exces_brut_rvb.to(dtype), nan=0.0, posinf=0.0, neginf=0.0)
    ex_n = torch.nan_to_num(exces_rvb.to(dtype), nan=0.0, posinf=0.0, neginf=0.0)
    w = torch.nan_to_num(poids_ang.to(dtype), nan=0.0, posinf=0.0, neginf=0.0).clamp_min(0.0)
    c_ang = torch.nan_to_num(compte_ang.to(dtype), nan=0.0).clamp_min(0.0)
    c_sat = torch.nan_to_num(compte_sature.to(dtype), nan=0.0).clamp_min(0.0)
    t_sat = torch.nan_to_num(taux_sature.to(dtype), nan=0.0).clamp(0.0, 1.0)
    chi = torch.nan_to_num(chi_spec.to(dtype), nan=0.0, posinf=0.0, neginf=0.0).clamp(-2.5, 2.5)
    pchi = torch.nan_to_num(poids_chi.to(dtype), nan=0.0, posinf=0.0, neginf=0.0).clamp_min(0.0)
    th = tranches_centres_deg.to(device=device, dtype=dtype)  # [B]
    etroit = th < 15.0  # [B]

    w0, w1 = w[:, 0, :], w[:, 1, :]
    w_tot = w0 + w1  # [R, B]
    c_tot = c_ang.sum(dim=1)  # [R, B]
    s_tot = c_sat.sum(dim=1)  # [R, B]
    ct_f = c_ang + c_sat  # [R, 2, B]
    ct_tot = ct_f.sum(dim=1)  # [R, B]

    has_ns = w_tot > 0.0
    has_sat_b = s_tot > 0.0
    # Un bin 100 % sature (metal miroir / vernis brillant) EST observe ! Jamais masque dans le Transformer.
    obs_mask = has_ns | has_sat_b
    both_folds = (w0 > 0.0) & (w1 > 0.0)
    denom_w = w_tot.clamp_min(1e-6).unsqueeze(-1)
    y_phys = (ex_b[:, 0] * w0.unsqueeze(-1) + ex_b[:, 1] * w1.unsqueeze(-1)) / denom_w  # [R, B, 3]
    y_norm = (ex_n[:, 0] * w0.unsqueeze(-1) + ex_n[:, 1] * w1.unsqueeze(-1)) / denom_w  # [R, B, 3]
    y_phys = torch.where(has_ns.unsqueeze(-1), y_phys, torch.zeros_like(y_phys))
    y_norm = torch.where(has_ns.unsqueeze(-1), y_norm, torch.zeros_like(y_norm))

    sat_mean = torch.where(
        ct_tot > 0,
        (t_sat * ct_f).sum(dim=1) / ct_tot.clamp_min(1.0),
        torch.zeros_like(ct_tot),
    )
    sat_diff = (t_sat[:, 0] - t_sat[:, 1]).abs() * ((ct_f[:, 0] > 0) & (ct_f[:, 1] > 0)).to(dtype)
    has_sat = has_sat_b.to(dtype)

    # Plancher physique de censure pour les tranches partiellement ou totalement saturees (metaux / miroirs)
    ss_val = seuil_sature_brut if isinstance(seuil_sature_brut, torch.Tensor) else torch.tensor(float(seuil_sature_brut), device=device, dtype=dtype)
    plancher_sat = ss_val.clamp_min(0.25)
    y_phys_cens = (1.0 - sat_mean.unsqueeze(-1)) * y_phys + sat_mean.unsqueeze(-1) * torch.maximum(y_phys, plancher_sat)
    y_phys_cens = torch.where(obs_mask.unsqueeze(-1), y_phys_cens, torch.zeros_like(y_phys_cens))

    # Profil normalise en forme (invariance d'echelle globale P8)
    max_abs = y_phys_cens.abs().amax(dim=(1, 2), keepdim=True).clamp_min(0.03)  # [R, 1, 1]
    y_shape = (y_phys_cens / max_abs).clamp(-2.0, 2.0)

    y_phys_log = _signed_log1p(y_phys, 0.03)  # [R, B, 3]
    y_cens_log = _signed_log1p(y_phys_cens, 0.03)  # [R, B, 3]
    y_f0_log = _signed_log1p(ex_b[:, 0].mean(dim=-1), 0.03) * (w0 > 0).to(dtype)
    y_f1_log = _signed_log1p(ex_b[:, 1].mean(dim=-1), 0.03) * (w1 > 0).to(dtype)
    fold_diff = ((ex_n[:, 0] - ex_n[:, 1]).pow(2).mean(dim=-1) + 1e-8).sqrt()
    fold_std = (1.0 / w0.clamp_min(1e-3) + 1.0 / w1.clamp_min(1e-3) + 0.25).sqrt()
    fold_z = torch.where(both_folds, (fold_diff / fold_std).clamp(0.0, 10.0) / 10.0, torch.zeros_like(fold_diff))
    snr_log = _signed_log1p(y_norm.mean(dim=-1), 2.0) * has_ns.to(dtype)

    # Chromaticite par tranche sur les tranches a pic positif clair (Q14)
    pos_chroma = has_ns & (y_phys > 0.015).all(dim=-1)
    y_pos = y_phys.clamp_min(1e-4)
    bin_chi_r = torch.where(pos_chroma, torch.log(y_pos[..., 0] / y_pos[..., 1]).clamp(-1.5, 1.5), torch.zeros_like(w_tot))
    bin_chi_b = torch.where(pos_chroma, torch.log(y_pos[..., 2] / y_pos[..., 1]).clamp(-1.5, 1.5), torch.zeros_like(w_tot))

    th_rad = th * (math.pi / 180.0)
    pe = torch.stack([
        th / 60.0,
        torch.log1p(th) / 4.0,
        torch.cos(th_rad),
        torch.sin(th_rad),
        etroit.to(dtype),
    ], dim=-1).unsqueeze(0).expand(R, B, 5)

    bin_feat = torch.cat([
        y_phys_log,  # 3
        y_cens_log,  # 3 (inclut les pics 100 % satures !)
        y_shape,  # 3
        y_f0_log.unsqueeze(-1),  # 1
        y_f1_log.unsqueeze(-1),  # 1
        fold_z.unsqueeze(-1),  # 1
        snr_log.unsqueeze(-1),  # 1
        (torch.log1p(w_tot).clamp_max(9.0) / 6.0).unsqueeze(-1),  # 1 (borne contre hors-distribution RAG-2)
        (torch.log1p(c_tot).clamp_max(9.0) / 6.0).unsqueeze(-1),  # 1
        has_ns.to(dtype).unsqueeze(-1),  # 1
        obs_mask.to(dtype).unsqueeze(-1),  # 1
        both_folds.to(dtype).unsqueeze(-1),  # 1
        sat_mean.unsqueeze(-1),  # 1
        sat_diff.unsqueeze(-1),  # 1
        (torch.log1p(s_tot).clamp_max(7.5) / 5.0).unsqueeze(-1),  # 1
        has_sat.unsqueeze(-1),  # 1
        bin_chi_r.unsqueeze(-1),  # 1
        bin_chi_b.unsqueeze(-1),  # 1
        pos_chroma.to(dtype).unsqueeze(-1),  # 1
        pe,  # 5
    ], dim=-1)  # [R, B, 30]

    # Resume global par region [R, 34] avec canaux explicites NON DILUES pour Bin 0 ([0,3.5]), Bin 1 ([3.5,7]), Bin 2 ([7,12]) !
    pchi_tot = pchi.sum(dim=1)  # [R]
    has_chi = (pchi_tot > 4.0).to(dtype)
    chi_mean = torch.where(
        (pchi_tot > 0).unsqueeze(-1),
        (chi * pchi.unsqueeze(-1)).sum(dim=1) / pchi_tot.clamp_min(1e-6).unsqueeze(-1),
        torch.zeros((R, 2), device=device, dtype=dtype),
    ).clamp(-1.5, 1.5)
    chi_diff = (chi[:, 0] - chi[:, 1]).abs() * ((pchi[:, 0] > 2.0) & (pchi[:, 1] > 2.0)).to(dtype).unsqueeze(-1)

    b0_rgb = y_cens_log[:, 0, :]  # [R, 3]
    b0_obs = obs_mask[:, 0].to(dtype).unsqueeze(-1)
    b0_sat = sat_mean[:, 0].unsqueeze(-1)
    b1_rgb = y_cens_log[:, 1, :] if B > 1 else torch.zeros((R, 3), device=device, dtype=dtype)
    b1_obs = obs_mask[:, 1].to(dtype).unsqueeze(-1) if B > 1 else torch.zeros((R, 1), device=device, dtype=dtype)
    b1_sat = sat_mean[:, 1].unsqueeze(-1) if B > 1 else torch.zeros((R, 1), device=device, dtype=dtype)
    b2_g = y_cens_log[:, 2, :].mean(dim=-1, keepdim=True) if B > 2 else torch.zeros((R, 1), device=device, dtype=dtype)
    b2_obs = obs_mask[:, 2].to(dtype).unsqueeze(-1) if B > 2 else torch.zeros((R, 1), device=device, dtype=dtype)
    # Canaux larges explicites (Bin 3 [19,29], Bin 4 [29,44], Bin 5 [44,65] + pente large) indispensables en V = 1 !
    b3_g = y_cens_log[:, 3, :].mean(dim=-1, keepdim=True) if B > 3 else torch.zeros((R, 1), device=device, dtype=dtype)
    b3_obs = obs_mask[:, 3].to(dtype).unsqueeze(-1) if B > 3 else torch.zeros((R, 1), device=device, dtype=dtype)
    b4_g = y_cens_log[:, 4, :].mean(dim=-1, keepdim=True) if B > 4 else torch.zeros((R, 1), device=device, dtype=dtype)
    b4_obs = obs_mask[:, 4].to(dtype).unsqueeze(-1) if B > 4 else torch.zeros((R, 1), device=device, dtype=dtype)
    b5_g = y_cens_log[:, 5, :].mean(dim=-1, keepdim=True) if B > 5 else torch.zeros((R, 1), device=device, dtype=dtype)
    b5_obs = obs_mask[:, 5].to(dtype).unsqueeze(-1) if B > 5 else torch.zeros((R, 1), device=device, dtype=dtype)
    b3_b5_slope = (b3_g - b5_g) * (b3_obs * b5_obs)

    m_wid = (obs_mask & (~etroit).unsqueeze(0) & (th.unsqueeze(0) < 35.0)).to(dtype)
    w_wid = (w_tot + s_tot) * m_wid
    wid_gray = (y_cens_log.mean(dim=-1) * w_wid).sum(dim=1) / w_wid.sum(dim=1).clamp_min(1e-6)
    wid_gray = wid_gray * (w_wid.sum(dim=1) > 0).to(dtype)
    ct_nar = ct_tot * etroit.to(dtype).unsqueeze(0)
    nar_sat = (sat_mean * ct_nar).sum(dim=1) / ct_nar.sum(dim=1).clamp_min(1.0)
    n_nar_bins = float(etroit.sum().item()) if etroit.any() else 1.0
    frac_nar = (obs_mask & etroit.unsqueeze(0)).to(dtype).sum(dim=1) / n_nar_bins
    frac_all = obs_mask.to(dtype).sum(dim=1) / float(max(B, 1))

    if micro_relief is not None:
        mr_raw = micro_relief.to(device=device, dtype=dtype)
        mr_ok = torch.isfinite(mr_raw).all(dim=-1)
        mr = torch.nan_to_num(mr_raw, nan=0.0, posinf=0.0, neginf=0.0)
        mr_feat = torch.stack([
            torch.log1p(mr[:, 0].clamp_min(0.0)),
            torch.log1p(mr[:, 1].clamp_min(0.0)),
            mr[:, 2].clamp(0.0, 1.0),
            torch.log1p(mr[:, 3].clamp_min(0.0)),
            torch.log1p(mr[:, 4].clamp_min(0.0)),
            mr[:, 5].clamp(0.0, 1.0),
            torch.log1p(mr[:, 6].clamp_min(0.0)),
            torch.log1p(mr[:, 7].clamp_min(0.0)).clamp(0.0, 3.0),
            mr_ok.to(dtype),
        ], dim=-1)
        mr_feat = mr_feat * mr_ok.to(dtype).unsqueeze(-1)
    else:
        mr_feat = torch.zeros((R, 9), device=device, dtype=dtype)
        mr_ok = torch.zeros(R, device=device, dtype=torch.bool)

    sd_val = sigma_diffus if isinstance(sigma_diffus, torch.Tensor) else torch.tensor(float(sigma_diffus), device=device, dtype=dtype)
    sd_col = torch.log1p(sd_val.clamp_min(0.0) * 10.0).expand(R, 1)
    ss_col = torch.log1p(ss_val.clamp_min(0.0) / 0.1).expand(R, 1)

    reg_feat = torch.cat([
        chi_mean,  # 2
        chi_diff,  # 2
        (torch.log1p(pchi_tot).clamp_max(9.0) / 6.0).unsqueeze(-1),  # 1
        has_chi.unsqueeze(-1),  # 1
        b0_rgb, b0_obs, b0_sat,  # 5 (Bin 0 non dilue !)
        b1_rgb, b1_obs, b1_sat,  # 5 (Bin 1 non dilue !)
        b2_g, b2_obs,  # 2 (Bin 2)
        b3_g, b3_obs, b4_g, b4_obs, b5_g, b5_obs, b3_b5_slope,  # 7 (Tranches larges V = 1 !)
        wid_gray.unsqueeze(-1),  # 1
        nar_sat.unsqueeze(-1),  # 1
        frac_nar.unsqueeze(-1),  # 1
        frac_all.unsqueeze(-1),  # 1
        mr_feat,  # 9
        (torch.log1p(poids_px.to(dtype).clamp_min(0.0)).clamp_max(5.0) / 5.0).unsqueeze(-1),  # 1
        (courbure_locale.to(dtype).clamp(0.0, 1.0) * 5.0).unsqueeze(-1),  # 1
        sd_col,  # 1
    ], dim=-1)  # [R, 41] (6 + 12 + 7 + 4 + 9 + 3 = 41)

    stats = {
        "y_phys_log": y_phys_log,
        "y_cens_log": y_cens_log,
        "y_norm": y_norm,
        "y_shape": y_shape,
        "w_tot": w_tot,
        "has_ns": has_ns,
        "obs_mask": obs_mask,
        "sat_mean": sat_mean,
        "ct_tot": ct_tot,
        "chi_mean": chi_mean,
        "pchi_tot": pchi_tot,
        "mr_feat": mr_feat[:, :8],
        "mr_ok": mr_ok,
        "etroit": etroit,
        "centres_3d": centres_3d.to(dtype),
        "normales_moy": normales_moy.to(dtype),
        "courbure_locale": courbure_locale.to(dtype),
    }

    edge_feat = calculer_features_paires(stats, aretes[:, 0], aretes[:, 1], longueurs_aretes=longueurs_aretes, inclure_geo=True)
    bin_feat = torch.nan_to_num(bin_feat, nan=0.0, posinf=0.0, neginf=0.0).clamp(-20.0, 20.0)
    reg_feat = torch.nan_to_num(reg_feat, nan=0.0, posinf=0.0, neginf=0.0).clamp(-20.0, 20.0)
    edge_feat = torch.nan_to_num(edge_feat, nan=0.0, posinf=0.0, neginf=0.0).clamp(-20.0, 20.0)
    return {
        "bin_feat": bin_feat,
        "bin_obs": obs_mask,
        "reg_feat": reg_feat,
        "edge_index": aretes.to(torch.long),
        "edge_feat": edge_feat,
        "stats": stats,
    }


def calculer_features_paires(
    stats: dict[str, torch.Tensor],
    u: torch.Tensor,
    v: torch.Tensor,
    longueurs_aretes: torch.Tensor | None = None,
    inclure_geo: bool = True,
) -> torch.Tensor:
    """Features strictement symetriques entre paires `(u, v)` sur tranches mutuellement observees."""
    device = stats["w_tot"].device
    dtype = torch.float32
    E = len(u)
    dim_out = DIM_EDGE if inclure_geo else DIM_EDGE_PHYS
    if E == 0:
        return torch.zeros((0, dim_out), device=device, dtype=dtype)

    etroit = stats["etroit"]  # [B]
    B = int(etroit.shape[0])
    n_nar = float(etroit.sum().item()) if etroit.any() else 1.0

    obs_u = stats["obs_mask"][u]  # [E, B] (inclut les tranches 100 % saturees !)
    obs_v = stats["obs_mask"][v]
    comm = obs_u & obs_v  # [E, B]
    comm_f = comm.to(dtype)
    n_comm = comm_f.sum(dim=1)  # [E]
    comm_nar = (comm & etroit.unsqueeze(0)).to(dtype)
    comm_wid = (comm & (~etroit).unsqueeze(0)).to(dtype)
    n_comm_nar = comm_nar.sum(dim=1)
    n_comm_wid = comm_wid.sum(dim=1)

    # Differences sur tranches censurees (inclut les metaux miroirs 100 % satures !)
    d_log_rgb = (stats["y_cens_log"][u] - stats["y_cens_log"][v]).abs()  # [E, B, 3]
    d_log_g = d_log_rgb.mean(dim=-1)  # [E, B]
    d_log_mean = (d_log_g * comm_f).sum(dim=1) / n_comm.clamp_min(1.0)
    d_log_max = (d_log_g * comm_f).amax(dim=1)
    d_log_nar = (d_log_g * comm_nar).sum(dim=1) / n_comm_nar.clamp_min(1.0)
    d_log_wid = (d_log_g * comm_wid).sum(dim=1) / n_comm_wid.clamp_min(1.0)
    d_log_nar_rgb = (d_log_rgb * comm_nar.unsqueeze(-1)).sum(dim=1) / n_comm_nar.clamp_min(1.0).unsqueeze(-1)  # [E, 3]

    # Canaux explicites NON DILUES pour Bin 0 ([0,3.5]), Bin 1 ([3.5,7]) et Bin 2 ([7,12]) !
    comm_0 = comm_f[:, 0]
    d_b0 = d_log_g[:, 0] * comm_0
    d_b0_rgb = d_log_rgb[:, 0, :] * comm_0.unsqueeze(-1)
    comm_1 = comm_f[:, 1] if B > 1 else torch.zeros(E, device=device, dtype=dtype)
    d_b1 = (d_log_g[:, 1] * comm_1) if B > 1 else torch.zeros(E, device=device, dtype=dtype)
    comm_2 = comm_f[:, 2] if B > 2 else torch.zeros(E, device=device, dtype=dtype)
    d_b2 = (d_log_g[:, 2] * comm_2) if B > 2 else torch.zeros(E, device=device, dtype=dtype)
    comm_3 = comm_f[:, 3] if B > 3 else torch.zeros(E, device=device, dtype=dtype)
    d_b3 = (d_log_g[:, 3] * comm_3) if B > 3 else torch.zeros(E, device=device, dtype=dtype)
    comm_4 = comm_f[:, 4] if B > 4 else torch.zeros(E, device=device, dtype=dtype)
    d_b4 = (d_log_g[:, 4] * comm_4) if B > 4 else torch.zeros(E, device=device, dtype=dtype)
    # Fraction de tranches etroites observees d'UN SEUL cote (cle d'invariance d'observation partielle V = 1 / sphere_specular)
    asym_obs_nar = (obs_u[:, etroit] ^ obs_v[:, etroit]).to(dtype).mean(dim=1)

    # Divergence Student-t4 sur tranches mutuellement observees non saturees (robustesse bruit heterogene)
    comm_ns = (stats["has_ns"][u] & stats["has_ns"][v]).to(dtype)
    n_comm_ns = comm_ns.sum(dim=1)
    yn_u, yn_v = stats["y_norm"][u], stats["y_norm"][v]
    diff2 = (yn_u - yn_v).pow(2).mean(dim=-1)  # [E, B]
    amp2 = 0.5 * (yn_u.pow(2).mean(dim=-1) + yn_v.pow(2).mean(dim=-1))
    rel = torch.where(etroit, torch.tensor(0.15, device=device), torch.tensor(0.05, device=device))
    var_e = (
        1.0 / stats["w_tot"][u].clamp_min(1e-4)
        + 1.0 / stats["w_tot"][v].clamp_min(1e-4)
        + 0.35
        + (rel.unsqueeze(0) ** 2) * amp2
    )
    st4 = 2.5 * torch.log1p(diff2 / (4.0 * var_e.clamp_min(1e-6))) * comm_ns
    st4_mean = st4.sum(dim=1) / n_comm_ns.clamp_min(1.0)
    st4_max = st4.amax(dim=1)
    st4_b0 = st4[:, 0]
    st4_b1 = st4[:, 1] if B > 1 else torch.zeros(E, device=device, dtype=dtype)
    st4_nar = (st4 * (comm_ns * etroit.to(dtype).unsqueeze(0))).sum(dim=1) / (comm_ns * etroit.to(dtype).unsqueeze(0)).sum(dim=1).clamp_min(1.0)
    st4_wid = (st4 * (comm_ns * (~etroit).to(dtype).unsqueeze(0))).sum(dim=1) / (comm_ns * (~etroit).to(dtype).unsqueeze(0)).sum(dim=1).clamp_min(1.0)

    d_shp = (stats["y_shape"][u] - stats["y_shape"][v]).abs().mean(dim=-1)
    d_shp_mean = (d_shp * comm_f).sum(dim=1) / n_comm.clamp_min(1.0)
    d_shp_nar = (d_shp * comm_nar).sum(dim=1) / n_comm_nar.clamp_min(1.0)

    # Saturation sur tranches etroites
    su_n = stats["sat_mean"][u][:, etroit]
    sv_n = stats["sat_mean"][v][:, etroit]
    cu_n = stats["ct_tot"][u][:, etroit]
    cv_n = stats["ct_tot"][v][:, etroit]
    ok_sn = ((cu_n > 0) & (cv_n > 0)).to(dtype)
    n_sn = ok_sn.sum(dim=1)
    d_sat = (su_n - sv_n).abs() * ok_sn
    d_sat_mean = d_sat.sum(dim=1) / n_sn.clamp_min(1.0)
    d_sat_max = d_sat.amax(dim=1)
    s_sat_mean = (0.5 * (su_n + sv_n) * ok_sn).sum(dim=1) / n_sn.clamp_min(1.0)
    p_bar = 0.5 * (su_n + sv_n)
    v_sat = p_bar * (1.0 - p_bar) * (1.0 / cu_n.clamp_min(1.0) + 1.0 / cv_n.clamp_min(1.0)) + 0.03**2
    z_sat = (2.0 * torch.log1p((su_n - sv_n).pow(2) / (4.0 * v_sat)) * ok_sn).sum(dim=1) / n_sn.clamp_min(1.0)

    # Chromaticite speculaire Q14 (diff = annulation exacte de la teinte LED !)
    pu_c, pv_c = stats["pchi_tot"][u], stats["pchi_tot"][v]
    both_chi = ((pu_c > 4.0) & (pv_c > 4.0)).to(dtype)
    d_chi = (stats["chi_mean"][u] - stats["chi_mean"][v]).abs() * both_chi.unsqueeze(-1)  # [E, 2]
    d_chi_l2 = (d_chi.pow(2).sum(dim=-1) + 1e-8).sqrt()
    min_pchi = torch.log1p(torch.minimum(pu_c, pv_c)) / 6.0

    # Micro-relief Q15 complet (8 canaux explicites + norme L2 + distance cosinus invariante a l'amortissement multi-rebonds !)
    both_rel = (stats["mr_ok"][u] & stats["mr_ok"][v]).to(dtype)
    mr_u = stats["mr_feat"][u]
    mr_v = stats["mr_feat"][v]
    d_rel_vec = (mr_u - mr_v).abs() * both_rel.unsqueeze(-1)  # [E, 8]
    d_rel_l2 = (d_rel_vec.pow(2).sum(dim=-1) + 1e-8).sqrt() * both_rel
    mr_u_n = F.normalize(mr_u, dim=-1, eps=1e-4)
    mr_v_n = F.normalize(mr_v, dim=-1, eps=1e-4)
    d_rel_cos = (1.0 - (mr_u_n * mr_v_n).sum(dim=-1)).clamp(0.0, 2.0) * both_rel

    phys = torch.cat([
        d_log_mean.unsqueeze(-1),  # 1
        d_log_max.unsqueeze(-1),  # 1
        d_log_nar.unsqueeze(-1),  # 1
        d_log_wid.unsqueeze(-1),  # 1
        d_log_nar_rgb,  # 3
        d_b0.unsqueeze(-1),  # 1 (Bin 0 non dilue !)
        d_b0_rgb,  # 3
        comm_0.unsqueeze(-1),  # 1
        d_b1.unsqueeze(-1),  # 1 (Bin 1 non dilue !)
        comm_1.unsqueeze(-1),  # 1
        d_b2.unsqueeze(-1),  # 1 (Bin 2)
        comm_2.unsqueeze(-1),  # 1
        d_b3.unsqueeze(-1),  # 1 (Bin 3 V = 1)
        comm_3.unsqueeze(-1),  # 1
        d_b4.unsqueeze(-1),  # 1 (Bin 4 V = 1)
        comm_4.unsqueeze(-1),  # 1
        asym_obs_nar.unsqueeze(-1),  # 1 (invariance observation partielle)
        (st4_b0 / 5.0).unsqueeze(-1),  # 1
        (st4_b1 / 5.0).unsqueeze(-1),  # 1
        (st4_mean / 5.0).unsqueeze(-1),  # 1
        (st4_max / 5.0).unsqueeze(-1),  # 1
        (st4_nar / 5.0).unsqueeze(-1),  # 1
        (st4_wid / 5.0).unsqueeze(-1),  # 1
        d_shp_mean.unsqueeze(-1),  # 1
        d_shp_nar.unsqueeze(-1),  # 1
        (n_comm / float(max(B, 1))).unsqueeze(-1),  # 1
        (n_comm_nar / n_nar).unsqueeze(-1),  # 1
        (n_comm_nar > 0).to(dtype).unsqueeze(-1),  # 1
        d_sat_mean.unsqueeze(-1),  # 1
        d_sat_max.unsqueeze(-1),  # 1
        s_sat_mean.unsqueeze(-1),  # 1
        (z_sat / 5.0).unsqueeze(-1),  # 1
        d_chi,  # 2
        d_chi_l2.unsqueeze(-1),  # 1
        min_pchi.unsqueeze(-1),  # 1
        both_chi.unsqueeze(-1),  # 1
        d_rel_vec,  # 8 (l1_max, l1_min, a1, l2_max, l2_min, a2, shadow, ratio_ec !)
        d_rel_l2.unsqueeze(-1),  # 1
        d_rel_cos.unsqueeze(-1),  # 1 (invariant amortissement noir/blanc !)
        both_rel.unsqueeze(-1),  # 1
    ], dim=-1)  # [E, 52] (39 + 5 + 8 = 52)

    if not inclure_geo:
        return torch.nan_to_num(phys, nan=0.0, posinf=0.0, neginf=0.0).clamp(-20.0, 20.0)

    dist_3d = (stats["centres_3d"][u] - stats["centres_3d"][v]).norm(dim=-1) / 5.0
    cos_n = (stats["normales_moy"][u] * stats["normales_moy"][v]).sum(dim=-1).clamp(-1.0, 1.0)
    ang_n = 1.0 - cos_n
    lg = (
        torch.log1p(longueurs_aretes.to(device=device, dtype=dtype).clamp_min(0.0)) / 4.0
        if longueurs_aretes is not None
        else torch.zeros(E, device=device, dtype=dtype)
    )
    max_curv = torch.maximum(stats["courbure_locale"][u], stats["courbure_locale"][v]) * 5.0
    geo = torch.stack([dist_3d.clamp(0.0, 5.0), ang_n, lg, max_curv.clamp(0.0, 5.0)], dim=-1)  # [E, 4]
    return torch.nan_to_num(torch.cat([phys, geo], dim=-1), nan=0.0, posinf=0.0, neginf=0.0).clamp(-20.0, 20.0)


def masquer_tranches(d: DonneesRegions, garder: np.ndarray) -> DonneesRegions:
    """Masque [région, tranche] identique pour les deux plis de l'inférence locale."""
    if garder.shape != (d.n_regions, d.n_tranches) or garder.dtype != np.bool_:
        raise ValueError("Masque booléen par région et par tranche attendu")
    ok = garder[:, None, :]
    return replace(
        d, compte_ang=np.where(ok, d.compte_ang, 0), compte_sature=np.where(ok, d.compte_sature, 0),
        taux_sature=np.where(ok, d.taux_sature, 0), poids_ang=np.where(ok, d.poids_ang, 0),
        exces_rvb=np.where(ok[..., None], d.exces_rvb, 0),
        exces_brut_rvb=np.where(ok[..., None], d.exces_brut_rvb, 0),
    )


def sous_angle(vues: DonneesRegions, borne: float) -> DonneesRegions:
    """Conserve les tranches entièrement contenues sous la borne en degrés."""
    garder = vues.tranches_bornes_deg[:, 1] <= borne
    return masquer_tranches(vues, np.broadcast_to(garder, (vues.n_regions, vues.n_tranches)))


def donnees_vers_entrees_torch(donnees: DonneesRegions, device: torch.device | str = "cpu") -> dict[str, torch.Tensor]:
    """Convertit un `DonneesRegions` numpy en tenseurs normalises sur `device` (zero albedo diffus)."""
    dev = torch.device(device)
    return preparer_entrees_graphe_torch(
        exces_brut_rvb=torch.from_numpy(np.asarray(donnees.exces_brut_rvb, dtype=np.float32)).to(dev),
        exces_rvb=torch.from_numpy(np.asarray(donnees.exces_rvb, dtype=np.float32)).to(dev),
        poids_ang=torch.from_numpy(np.asarray(donnees.poids_ang, dtype=np.float32)).to(dev),
        compte_ang=torch.from_numpy(np.asarray(donnees.compte_ang, dtype=np.float32)).to(dev),
        compte_sature=torch.from_numpy(np.asarray(donnees.compte_sature, dtype=np.float32)).to(dev),
        taux_sature=torch.from_numpy(np.asarray(donnees.taux_sature, dtype=np.float32)).to(dev),
        chi_spec=torch.from_numpy(np.asarray(donnees.chi_spec, dtype=np.float32)).to(dev),
        poids_chi=torch.from_numpy(np.asarray(donnees.poids_chi, dtype=np.float32)).to(dev),
        tranches_centres_deg=torch.from_numpy(np.asarray(donnees.tranches_centres_deg, dtype=np.float32)).to(dev),
        poids_px=torch.from_numpy(np.asarray(donnees.poids_px, dtype=np.float32)).to(dev),
        centres_3d=torch.from_numpy(np.asarray(donnees.centres_3d, dtype=np.float32)).to(dev),
        normales_moy=torch.from_numpy(np.asarray(donnees.normales_moy, dtype=np.float32)).to(dev),
        courbure_locale=torch.from_numpy(np.asarray(donnees.courbure_locale, dtype=np.float32)).to(dev),
        aretes=torch.from_numpy(np.asarray(donnees.aretes, dtype=np.int64).reshape(-1, 2)).to(dev),
        longueurs_aretes=torch.from_numpy(np.asarray(donnees.longueurs_aretes, dtype=np.float32)).to(dev),
        sigma_diffus=float(donnees.sigma_diffus),
        seuil_sature_brut=float(donnees.meta.get("seuil_sature_brut", 0.0)),
        micro_relief=(
            torch.from_numpy(np.asarray(donnees.micro_relief, dtype=np.float32)).to(dev)
            if donnees.micro_relief is not None
            else None
        ),
    )


# ---------------------------------------------------------------- blocs neuronaux

class BinSetEncoder(nn.Module):
    """Encodeur de profil angulaire par attention sur les tranches `theta_h` + fusion du resume global."""

    def __init__(self, d_bin: int = DIM_BIN, d_reg: int = DIM_REG, d_model: int = 128, d_out: int = 192, n_heads: int = 4) -> None:
        super().__init__()
        self.bin_proj = nn.Sequential(
            nn.Linear(d_bin, d_model),
            nn.LayerNorm(d_model),
            nn.GELU(),
            nn.Linear(d_model, d_model),
        )
        self.attn_blocks = nn.ModuleList([
            nn.TransformerEncoderLayer(
                d_model=d_model,
                nhead=n_heads,
                dim_feedforward=d_model * 2,
                dropout=0.0,
                activation="gelu",
                batch_first=True,
                norm_first=True,
            )
            for _ in range(2)
        ])
        self.pool_queries = nn.Parameter(torch.randn(1, 2, d_model) * 0.02)
        self.pool_attn = nn.MultiheadAttention(d_model, n_heads, dropout=0.0, batch_first=True)
        self.reg_proj = nn.Sequential(
            nn.Linear(d_reg, d_model),
            nn.LayerNorm(d_model),
            nn.GELU(),
        )
        self.fuse = nn.Sequential(
            nn.Linear(d_model * 3, d_out),
            nn.LayerNorm(d_out),
            nn.GELU(),
            nn.Linear(d_out, d_out),
            nn.LayerNorm(d_out),
        )

    def forward(self, bin_feat: torch.Tensor, bin_obs: torch.Tensor, reg_feat: torch.Tensor) -> torch.Tensor:
        R = bin_feat.shape[0]
        if R == 0:
            return torch.zeros((0, self.fuse[-1].normalized_shape[0]), device=bin_feat.device, dtype=bin_feat.dtype)
        x = self.bin_proj(bin_feat)  # [R, B, d_model]
        # Si une region n'a aucune tranche observee, eviter un masque entierement True (NaN dans softmax)
        any_obs = bin_obs.any(dim=1, keepdim=True)
        pad_mask = torch.where(any_obs, ~bin_obs, torch.zeros_like(bin_obs))
        for blk in self.attn_blocks:
            x = blk(x, src_key_padding_mask=pad_mask)
        q = self.pool_queries.expand(R, -1, -1)
        pooled, _ = self.pool_attn(q, x, x, key_padding_mask=pad_mask, need_weights=False)  # [R, 2, d_model]
        pooled = pooled.reshape(R, -1) * any_obs.to(x.dtype)
        r = self.reg_proj(reg_feat)
        return self.fuse(torch.cat([pooled, r], dim=-1))


class EdgeUpdatedGATLayer(nn.Module):
    """Couche GNN a attention d'aretes et mise a jour explicite de l'etat des aretes (symetrique)."""

    def __init__(self, d_node: int = 192, d_edge: int = 128, n_heads: int = 4) -> None:
        super().__init__()
        self.d_node = d_node
        self.n_heads = n_heads
        self.d_head = d_node // n_heads
        self.norm_n = nn.LayerNorm(d_node)
        self.norm_e = nn.LayerNorm(d_edge)

        self.q_proj = nn.Linear(d_node, d_node)
        self.k_proj = nn.Linear(d_node, d_node)
        self.v_proj = nn.Linear(d_node, d_node)
        self.e_bias = nn.Linear(d_edge, n_heads)
        self.e_val = nn.Linear(d_edge, d_node)
        self.out_proj = nn.Linear(d_node, d_node)
        self.ffn_n = nn.Sequential(
            nn.LayerNorm(d_node),
            nn.Linear(d_node, d_node * 2),
            nn.GELU(),
            nn.Linear(d_node * 2, d_node),
        )
        # Mise a jour strictement symetrique des aretes (h_u + h_v, |h_u - h_v|, e_uv)
        self.edge_upd = nn.Sequential(
            nn.Linear(d_node * 2 + d_edge, d_edge * 2),
            nn.GELU(),
            nn.Linear(d_edge * 2, d_edge),
        )

    def forward(self, h: torch.Tensor, e: torch.Tensor, edge_index: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        R = h.shape[0]
        E = edge_index.shape[0]
        if E == 0 or R == 0:
            return h + self.ffn_n(h), e

        hn = self.norm_n(h)
        en = self.norm_e(e)
        u, v = edge_index[:, 0], edge_index[:, 1]
        # Arete bidirectionnelle pour le passage de messages
        src = torch.cat([u, v], dim=0)
        dst = torch.cat([v, u], dim=0)
        en_bi = torch.cat([en, en], dim=0)  # [2E, d_edge]

        q = self.q_proj(hn).view(R, self.n_heads, self.d_head)
        k = self.k_proj(hn).view(R, self.n_heads, self.d_head)
        val = self.v_proj(hn).view(R, self.n_heads, self.d_head)

        logits = (q[dst] * k[src]).sum(dim=-1) / math.sqrt(self.d_head) + self.e_bias(en_bi)  # [2E, H]
        # Softmax segmente par noeud destinataire (stabilite numerique exacte)
        max_l = torch.full((R, self.n_heads), -1e9, device=h.device, dtype=logits.dtype)
        max_l.scatter_reduce_(0, dst.unsqueeze(-1).expand(-1, self.n_heads), logits, reduce="amax", include_self=True)
        exp_l = torch.exp((logits - max_l[dst]).clamp(-20.0, 0.0))
        sum_l = torch.zeros((R, self.n_heads), device=h.device, dtype=logits.dtype)
        sum_l.scatter_add_(0, dst.unsqueeze(-1).expand(-1, self.n_heads), exp_l)
        alpha = exp_l / sum_l[dst].clamp_min(1e-9)  # [2E, H]

        msg = (val[src] + self.e_val(en_bi).view(2 * E, self.n_heads, self.d_head)) * alpha.unsqueeze(-1)
        agg = torch.zeros((R, self.n_heads, self.d_head), device=h.device, dtype=msg.dtype)
        agg.scatter_add_(0, dst.view(-1, 1, 1).expand(-1, self.n_heads, self.d_head), msg)
        h = h + self.out_proj(agg.reshape(R, self.d_node))
        h = h + self.ffn_n(h)

        # Mise a jour symetrique des aretes non orientees [E, d_edge]
        hn2 = self.norm_n(h)
        e_in = torch.cat([hn2[u] + hn2[v], (hn2[u] - hn2[v]).abs(), en], dim=-1)
        e = e + self.edge_upd(e_in)
        return h, e


class RegionPhysGNN(nn.Module):
    """Modele complet : encodeur angulaire + GNN 4 couches sur RAG + plongements intrinseques + tete non locale."""

    def __init__(
        self,
        d_bin: int = DIM_BIN,
        d_reg: int = DIM_REG,
        d_edge: int = DIM_EDGE,
        d_node: int = 192,
        d_edge_hid: int = 128,
        d_emb: int = 64,
        n_layers: int = 8,
        n_heads: int = 4,
    ) -> None:
        super().__init__()
        self.d_node = d_node
        self.d_emb = d_emb
        self.bin_encoder = BinSetEncoder(d_bin=d_bin, d_reg=d_reg, d_model=128, d_out=d_node, n_heads=n_heads)
        self.edge_in = nn.Sequential(
            nn.Linear(d_edge, d_edge_hid),
            nn.LayerNorm(d_edge_hid),
            nn.GELU(),
            nn.Linear(d_edge_hid, d_edge_hid),
        )
        self.gnn_layers = nn.ModuleList([
            EdgeUpdatedGATLayer(d_node=d_node, d_edge=d_edge_hid, n_heads=n_heads)
            for _ in range(n_layers)
        ])

        # Plongement intrinseque L2-normalise (invariant a l'albedo diffus)
        self.emb_loc_head = nn.Sequential(nn.Linear(d_node, d_node), nn.GELU(), nn.Linear(d_node, d_emb))
        self.emb_gnn_head = nn.Sequential(nn.Linear(d_node, d_node), nn.GELU(), nn.Linear(d_node, d_emb))

        # Tetes auxiliaires physiques (regularisent l'espace latent vers la physique BRDF)
        # [log_alpha, logit_metal, f0_r, f0_g, f0_b, logit_has_relief]
        self.phys_aux_head = nn.Sequential(nn.Linear(d_node, 96), nn.GELU(), nn.Linear(96, 6))

        # Tete d'aretes locales RAG (strictement symetrique) : [logit_diff, logit_drift, logit_blind]
        self.edge_head = nn.Sequential(
            nn.LayerNorm(d_edge_hid + d_node * 2 + 1),
            nn.Linear(d_edge_hid + d_node * 2 + 1, 192),
            nn.GELU(),
            nn.Linear(192, 96),
            nn.GELU(),
            nn.Linear(96, 3),
        )

        # Tete non locale pour RAG-2 (paires quelconques de regions ou de super-clusters regroupes)
        self.nonlocal_head = nn.Sequential(
            nn.LayerNorm(d_node * 2 + DIM_EDGE_PHYS + 1),
            nn.Linear(d_node * 2 + DIM_EDGE_PHYS + 1, 192),
            nn.GELU(),
            nn.Linear(192, 96),
            nn.GELU(),
            nn.Linear(96, 1),
        )

    def encoder_local(self, bin_feat: torch.Tensor, bin_obs: torch.Tensor, reg_feat: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Encode chaque region independamment (utilise aussi sur les super-clusters regroupes en RAG-2)."""
        h0 = self.bin_encoder(bin_feat, bin_obs, reg_feat)
        z0 = F.normalize(self.emb_loc_head(h0), p=2, dim=-1, eps=1e-6)
        return h0, z0

    def scorer_paires_non_locales(
        self,
        h_a: torch.Tensor,
        z_a: torch.Tensor,
        h_b: torch.Tensor,
        z_b: torch.Tensor,
        phys_pair_feat: torch.Tensor,
    ) -> torch.Tensor:
        """Logit `diff` strictement symetrique pour des paires arbitraires (RAG-2 non local)."""
        cos_sim = (z_a * z_b).sum(dim=-1, keepdim=True)
        x = torch.cat([h_a + h_b, (h_a - h_b).abs(), phys_pair_feat, cos_sim], dim=-1)
        return self.nonlocal_head(x).squeeze(-1)

    def forward(self, entrees: dict[str, torch.Tensor]) -> dict[str, torch.Tensor]:
        h0, z_loc = self.encoder_local(entrees["bin_feat"], entrees["bin_obs"], entrees["reg_feat"])
        edge_index = entrees["edge_index"]
        e = self.edge_in(entrees["edge_feat"])
        h = h0
        for layer in self.gnn_layers:
            h, e = layer(h, e, edge_index)
        z = F.normalize(self.emb_gnn_head(h), p=2, dim=-1, eps=1e-6)
        phys_aux = self.phys_aux_head(h0)

        if edge_index.shape[0] > 0:
            u, v = edge_index[:, 0], edge_index[:, 1]
            cos_uv = (z[u] * z[v]).sum(dim=-1, keepdim=True)
            e_in = torch.cat([e, h[u] + h[v], (h[u] - h[v]).abs(), cos_uv], dim=-1)
            edge_logits = self.edge_head(e_in)  # [E, 3]
        else:
            edge_logits = torch.zeros((0, 3), device=h.device, dtype=h.dtype)

        return {
            "h0": h0,
            "h": h,
            "z_loc": z_loc,
            "z": z,
            "phys_aux": phys_aux,
            "logit_diff": edge_logits[:, 0],
            "logit_drift": edge_logits[:, 1],
            "logit_blind": edge_logits[:, 2],
        }

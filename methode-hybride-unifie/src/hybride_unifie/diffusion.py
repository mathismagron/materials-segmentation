"""Solveur de diffusion harmonique certifiee par profils angulaires apparies (V=1 bande aveugle et V=8).

Architecture mathematique (zero jeu d'entrainement, strictement P8, invariance algebrique P1) :
1. **Profils d'exces speculaire par tranches angulaires `theta_h` appariees (`[0,2,4,7,11,16,22,29,37] deg`)** :
   - Soustraction analytique du diffus Lambertien hors-reflet (`rho_dir * nl`, avec repli pole avant
     en `V = 1` sans biais) et compensation douce de raccourcissement (`0,5 + 0,5 * nv`).
   - Transformation logarithmique au genou capteur (`log1p(exc / 0,015)`), plafond dynamique uniforme
     (`1,00`), statistique chromatique speculaire Q14 strictement non saturee (`I_max < 0,80`,
     `sat_frac <= 0,001`, `exc < 0,75`) et symetrique en `(R, V, B)` (`||chroma||_2`, 100 % P1).
   - Garde de coherence multi-LED (`cc / n >= 1,30`) eliminant les aberrations chromatiques sur
     une seule LED tout en preservant l'or (`s06a`) et la valve en laiton (`moka_pot`).
2. **Etape 1 : Decouverte certifiee des coeurs photometriques (RAG spatial + consolidation rigide)** :
   - Fusion agglomerative spatiale sur tranches angulaires partagees (`distance_regions_crisp`,
     sans biais d'angle de vue ni d'albedo), avec filtre des plis geometriques (`dg > 0,045`).
   - Consolidation macroscopique en deux passes (meme surface lisse `dg < 0,073` d'abord, puis
     globale) par **decalage angulaire rigide 1D** (`+-1,9 deg`, absorbant la discretisation de
     normale des facettes `s04` et surfaces courbes `s06a`) et **test de continuite de frontiere**
     sur bande 2-3 anneaux exigeant l'observation de la tranche discriminante `b_star` (absorbe les
     gradients continus `sphere_lambertian` et veines `s06b` en `K = 1` sans jamais effacer un
     saut discret de materiaux).
3. **Etape 2 : Diffusion harmonique de Dirichlet exacte dans la bande aveugle (`gamma == 0`)** :
   - Resout `(L_W + diag(gamma + 1e-7)) U = diag(gamma + 1e-7) P_anc` avec ancrage fort
     (`gamma = 40`) sur les coeurs photometriques certifies et **`gamma == 0` strictement** dans
     la bande aveugle `[22 deg, 46 deg]` (longueur d'ecran de Yukawa infinie, propagation exacte
     `L_W U = 0` jusqu'aux frontieres geometriques et de contraste P1 symetrique en RVB).
   - Garde de diffusion pour les coeurs minoritaires purement chromatiques (`moka_pot` laiton) :
     les surfels non chromatises suivent `L_W` et respectent les plis geometriques a 90 deg.
4. **Hooks de fusion externe (Part B)** : `ext_edge_prob` (probabilites d'aretes `RegionPhysGNN`
   ou affinites `dino_relief.api`) et `ext_anchor_logits` injectables sans couplage circulaire.
"""

from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix, csr_matrix, diags
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import LinearOperator, cg, spsolve

EDGES_DEG_DEFAUT: tuple[float, ...] = (0.0, 2.0, 4.0, 7.0, 11.0, 16.0, 22.0, 29.0, 37.0)
BIN_W_DEFAUT: tuple[float, ...] = (2.8, 2.5, 2.2, 1.8, 1.4, 1.0, 0.5, 0.25)


@dataclass(frozen=True)
class ConfigDiffusion:
    """Hyperparametres physiques du solveur hybride (zero reglage sur les 6 scenes d'evaluation)."""

    # Tranches angulaires `theta_h` (en degres, 100 % P8)
    edges_deg: tuple[float, ...] = EDGES_DEG_DEFAUT
    bin_weights: tuple[float, ...] = BIN_W_DEFAUT
    nl_min: float = 0.22
    nv_min: float = 0.22
    cos_td_min: float = 0.45
    sat_threshold: float = 0.05
    exc_cap: float = 1.00
    log_knee: float = 0.015
    energie_capteur: bool = False
    # Distance photometrique et chromatique Q14 (100 % P1)
    var_weight: float = 0.30
    var_floor: float = 0.55
    weber_slope: float = 0.35
    max_shift_deg: float = 1.90
    chroma_i_max: float = 0.80
    chroma_sat_max: float = 0.001
    chroma_exc_max: float = 0.75
    chroma_exc_min: float = 0.045
    chroma_rho_ratio: float = 1.50
    chroma_deadzone: float = 0.24
    chroma_scale: float = 3.20
    chroma_core_norm: float = 0.55
    chroma_multi_led_ratio: float = 1.30
    # Geometrie des plis et coeurs
    crease_dg_thr: float = 0.045
    smooth_dg_thr: float = 0.073
    min_core_abs: int = 20
    min_core_frac: float = 0.004
    # Preuve exigée à l'intérieur d'un groupe ajouté au réseau par la physique, 0 pour le comportement d'E004.
    tau_ajout: float = 0.0
    min_chroma_core: int = 6
    # Seuil de fusion calibre STRICTEMENT hors banc (`rock`, `sphere_lambertian`, `sphere_specular`)
    tau_merge: float = 0.52
    # Diffusion harmonique de Dirichlet (Stage 2)
    beta_geom: float = 14.0
    beta_alb: float = 2.5
    alb_cap: float = 1.6
    gamma_core: float = 40.0
    gamma_soft: float = 12.0
    soft_margin: float = 0.35
    min_component_surfels: int = 6
    # Hooks optionnels de fusion externe (Part B : RegionPhysGNN / SpecFreeDINOv2DoRA)
    ext_anchor_weight: float = 0.0
    ext_edge_weight: float = 0.0


def _preparer_tenseurs_physiques(
    cache: dict[str, Any],
    c_illum_prior: np.ndarray | None,
    cfg: ConfigDiffusion,
) -> dict[str, Any]:
    """Normalise les mesures `R_obs = (I_cal / E) / c_illum`, estime `rho_dir` et `c_illum` (100 % P8, P1)."""
    I_cal = np.asarray(cache["I_cal"], dtype=np.float32)
    E = np.maximum(np.asarray(cache["E"], dtype=np.float32), 1e-6)
    nl = np.clip(np.asarray(cache["nl"], dtype=np.float32), 0.0, 1.0)
    nv = np.clip(np.asarray(cache["nv"], dtype=np.float32), 0.0, 1.0)
    cos_th = np.clip(np.asarray(cache["cos_th"], dtype=np.float32), 0.0, 1.0)
    cos_td = np.clip(np.asarray(cache["cos_td"], dtype=np.float32), 0.0, 1.0)
    valid = np.asarray(cache["valid"], dtype=bool)
    fit_mask = np.asarray(cache["fit_mask"], dtype=bool)
    sat_frac = np.asarray(cache["sat_frac"], dtype=np.float32)
    sat_mask = sat_frac >= cfg.sat_threshold
    sat_floor = np.asarray(cache["sat_floor"], dtype=np.float32)

    n_surf, n_t = nl.shape
    y_raw = np.where(valid[:, :, None], I_cal / E[:, :, None], 0.0).astype(np.float32)

    # Poids purement geometriques (100 % P8, 100 % P1 invariant!)
    e_vals = E[valid]
    e_med = float(np.median(e_vals)) if len(e_vals) else 1.0
    w_e = np.sqrt(np.clip(E / max(e_med, 1e-6), 0.05, 8.0)) * np.sqrt(np.clip(nv, 0.15, 1.0))
    w_ang = np.ones_like(cos_th)
    w_ang = np.where(cos_th >= math.cos(math.radians(25.0)), 1.5, w_ang)
    w_ang = np.where(cos_th >= math.cos(math.radians(14.0)), 2.5, w_ang)
    w_ang = np.where(cos_th >= math.cos(math.radians(6.0)), 4.0, w_ang)
    w_geom = np.where(valid, np.clip(w_e * w_ang, 0.25, 6.0), 0.0).astype(np.float32)

    # Estimation hors-reflet brute sur D_fit (pour raffinement de teinte LED uniquement)
    cos25 = math.cos(math.radians(25.0))
    fit_unsat = valid & fit_mask & (~sat_mask)
    off_fit = fit_unsat & (cos_th <= cos25) & (nl >= cfg.nl_min)
    has_off_fit = off_fit.sum(axis=1) >= 2
    w2_of = (w_geom * w_geom) * off_fit
    den_of = np.maximum((w2_of * nl * nl).sum(axis=1), 1e-6)
    rho_raw = np.maximum(((w2_of * nl)[:, :, None] * y_raw).sum(axis=1) / den_of[:, None], 0.0).astype(np.float32)

    # Illuminant P8 : echelle de calibration + raffinement de teinte neutre sur surfels `has_off_fit` uniquement
    if c_illum_prior is not None:
        c_illum = np.asarray(c_illum_prior, dtype=np.float32).copy()
    else:
        if has_off_fit.any():
            q90 = np.quantile(np.maximum(rho_raw[has_off_fit], 1e-4), 0.90, axis=0)
            c_illum = np.clip(math.pi * q90 / 0.55, 0.2, 20.0).astype(np.float32)
        else:
            c_illum = np.ones(3, dtype=np.float32) * 4.0
    c_scale = float(c_illum.mean())

    cos12 = math.cos(math.radians(12.0))
    sp = fit_unsat & (cos_th >= cos12) & has_off_fit[:, None]
    exc_raw = y_raw - rho_raw[:, None, :] * nl[:, :, None]
    sp_lum = np.where(sp, exc_raw.mean(axis=-1), -1e9)
    bt_r = sp_lum.argmax(axis=1)
    pmax_r = sp_lum[np.arange(n_surf), bt_r]
    has_sp = pmax_r > (0.020 * c_scale)
    if int(has_sp.sum()) >= 30 and float(np.quantile(pmax_r, 0.99)) > (0.030 * c_scale):
        q50 = float(np.quantile(pmax_r[has_sp], 0.50))
        sel = np.flatnonzero(pmax_r >= max(0.020 * c_scale, q50))
        if len(sel) >= 25:
            cols = np.maximum(exc_raw[sel, bt_r[sel]], 1e-5)
            cn = cols / np.maximum(cols.max(axis=-1, keepdims=True), 1e-5)
            tint_med = np.median(cn, axis=0)
            tint_norm = tint_med / max(float(tint_med.mean()), 1e-5)
            if float(tint_norm.min()) >= 0.50 and float(tint_norm.max()) <= 1.65:
                c_illum = np.clip(tint_norm * c_scale, 0.1, 30.0).astype(np.float32)

    R_obs = (y_raw / c_illum[None, None, :]).astype(np.float32)
    sat_floor_norm = (sat_floor / max(float(c_illum.mean()), 1e-4)).astype(np.float32)

    # Albedo diffus direct `rho_dir` (phi = nl pur, sans sur-soustraction cavite) sur tous rayons hors-reflet valides
    off_all = valid & (~sat_mask) & (cos_th <= cos25) & (nl >= cfg.nl_min)
    has_off = off_all.sum(axis=1) >= 2
    w2_off = (w_geom * w_geom) * off_all
    den_off = np.maximum((w2_off * nl * nl).sum(axis=1), 1e-6)
    rho_dir = np.maximum(((w2_off * nl)[:, :, None] * R_obs).sum(axis=1) / den_off[:, None], 0.0).astype(np.float32)

    # Repli propre au pole avant en V=1 (aucune LED a theta_h > 25 deg!) : moitie la plus eloignee du miroir
    no_off = (~has_off) & ((valid & (~sat_mask) & (nl >= 0.15)).sum(axis=1) >= 2)
    if no_off.any():
        for ri in np.flatnonzero(no_off):
            mv = valid[ri] & (~sat_mask[ri]) & (nl[ri] >= 0.15)
            thr = float(np.median(cos_th[ri, mv]))
            ml = mv & (cos_th[ri] <= thr + 1e-5)
            nll = nl[ri, ml]
            rho_dir[ri] = np.maximum(
                (nll[:, None] * R_obs[ri, ml]).sum(axis=0) / max(float((nll * nll).sum()), 1e-6),
                0.0,
            )

    return {
        "n_surf": n_surf,
        "n_t": n_t,
        "I_cal": I_cal,
        "R_obs": R_obs,
        "rho_dir": rho_dir,
        "nl": nl,
        "nv": nv,
        "cos_th": cos_th,
        "cos_td": cos_td,
        "w_geom": w_geom,
        "valid": valid,
        "sat_frac": sat_frac,
        "sat_mask": sat_mask,
        "sat_floor_norm": sat_floor_norm,
        "c_illum": c_illum,
    }


def extraire_stats_angulaires(
    cache: dict[str, Any],
    c_illum_prior: np.ndarray | None,
    cfg: ConfigDiffusion,
) -> dict[str, Any]:
    """Extrait statistiques suffisantes par tranches `theta_h`, chroma Q14 P1-invariante, plis et surfaces lisses."""
    p = _preparer_tenseurs_physiques(cache, c_illum_prior, cfg)
    r = p["n_surf"]
    edges = np.asarray(cfg.edges_deg, dtype=np.float32)
    n_bins = len(edges) - 1

    valid = p["valid"] & (p["nl"] >= cfg.nl_min) & (p["nv"] >= cfg.nv_min) & (p["cos_td"] >= cfg.cos_td_min)
    th_deg = np.degrees(np.arccos(np.clip(p["cos_th"], 0.0, 1.0))).astype(np.float32)
    bin_id = np.digitize(th_deg, edges[1:]).astype(np.int32)

    # Compensation douce de raccourcissement (0,5 + 0,5 * nv) : evite l'attenuation x4 aux bords rasants!
    nv_eff = (0.5 + 0.5 * np.clip(p["nv"], 0.0, 1.0)).astype(np.float32)
    diff_base = p["rho_dir"][:, None, :] * p["nl"][:, :, None]
    exc = (p["R_obs"] - diff_base) * nv_eff[:, :, None]
    exc_sat = np.minimum(
        np.maximum(p["sat_floor_norm"][:, :, None] - diff_base, 0.0) * nv_eff[:, :, None],
        cfg.exc_cap,
    )
    exc_all = np.where(p["sat_mask"][:, :, None], np.maximum(np.minimum(exc, cfg.exc_cap), exc_sat), exc)
    if cfg.energie_capteur:
        # Annule la balance des blancs pour la seule énergie angulaire.
        # La chromaticité des reflets reste dans le repère équilibré.
        poids = p["c_illum"] / p["c_illum"].sum()
        exc_lum = np.clip(exc_all @ poids, 0.0, cfg.exc_cap)
    else:
        exc_lum = np.clip(exc_all.mean(axis=-1), 0.0, cfg.exc_cap)
    g_lum = np.log1p(exc_lum / cfg.log_knee).astype(np.float64)

    s1 = np.zeros((r, n_bins), dtype=np.float64)
    s2 = np.zeros((r, n_bins), dtype=np.float64)
    cnt = np.zeros((r, n_bins), dtype=np.float64)
    for b in range(n_bins):
        wb = (valid & (bin_id == b)).astype(np.float64)
        cnt[:, b] = wb.sum(axis=1)
        s1[:, b] = (g_lum * wb).sum(axis=1)
        s2[:, b] = (g_lum * g_lum * wb).sum(axis=1)

    # Chromaticite speculaire Q14 strictement non saturee et P1-invariante (`log((exc+eps)/(mean(exc)+eps))`)
    I_max = p["I_cal"].max(axis=-1)
    unclip = (I_max < cfg.chroma_i_max) & (p["sat_frac"] <= cfg.chroma_sat_max) & (exc_lum < cfg.chroma_exc_max)
    rho_lum = p["rho_dir"].mean(axis=-1)[:, None]
    sp_br = valid & unclip & (bin_id < 6) & (exc_lum > np.maximum(cfg.chroma_exc_min, cfg.chroma_rho_ratio * rho_lum))
    exc_pos = np.maximum(exc, 0.0)
    el_u = np.maximum(exc_pos.mean(axis=-1, keepdims=True), 1e-5)
    chroma = np.log((exc_pos + cfg.log_knee) / (el_u + cfg.log_knee)).astype(np.float64)
    wc = sp_br.astype(np.float64)
    ccnt = wc.sum(axis=1)
    cs1 = (chroma * wc[:, :, None]).sum(axis=1)
    cs2 = ((chroma * chroma) * wc[:, :, None]).sum(axis=1)

    aretes = np.asarray(cache["aretes"], dtype=np.int32).reshape(-1, 2)
    is_crease = np.zeros(r, dtype=bool)
    surf_comp = np.zeros(r, dtype=np.int32)
    smooth_edges = np.zeros((0, 2), dtype=np.int32)
    if len(aretes) > 0:
        nrm = np.asarray(cache["normales"], dtype=np.float64)
        nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        dg = np.clip(1.0 - (nrm[aretes[:, 0]] * nrm[aretes[:, 1]]).sum(axis=1), 0.0, 1.0)
        sum_dg = np.zeros(r, dtype=np.float64)
        cnt_dg = np.zeros(r, dtype=np.float64)
        np.add.at(sum_dg, aretes[:, 0], dg)
        np.add.at(cnt_dg, aretes[:, 0], 1.0)
        np.add.at(sum_dg, aretes[:, 1], dg)
        np.add.at(cnt_dg, aretes[:, 1], 1.0)
        is_crease = ((sum_dg / np.maximum(cnt_dg, 1.0)) > cfg.crease_dg_thr) & (ccnt < 1.0)
        smooth_e = dg < cfg.smooth_dg_thr
        smooth_edges = aretes[smooth_e]
        g_sm = coo_matrix(
            (np.ones(int(smooth_e.sum()), dtype=np.int8), (smooth_edges[:, 0], smooth_edges[:, 1])),
            shape=(r, r),
        )
        _, surf_comp = connected_components(g_sm, directed=False)

    is_obs = (cnt[:, :6].sum(axis=1) > 0) & (~is_crease)
    return {
        "phys": p,
        "rho_dir": p["rho_dir"],
        "s1": s1,
        "s2": s2,
        "cnt": cnt,
        "cs1": cs1,
        "cs2": cs2,
        "ccnt": ccnt,
        "is_obs": is_obs,
        "surf_comp": surf_comp,
        "smooth_edges": smooth_edges,
    }


def _distance_chroma_q14(
    cs1_a: np.ndarray,
    cs2_a: np.ndarray,
    cc_a: float,
    cs1_b: np.ndarray,
    cs2_b: np.ndarray,
    cc_b: float,
    n_a: int,
    n_b: int,
    min_core: int,
    cfg: ConfigDiffusion,
) -> float:
    """Distance chromatique speculaire Q14 (100 % P1 symetrique RVB, garde de coherence multi-LED)."""
    min_c = 4.0 if min(n_a, n_b) >= min_core else 2.0
    if cc_a < min_c or cc_b < min_c:
        return 0.0
    mca = cs1_a / cc_a
    mcb = cs1_b / cc_b
    na_norm = float(np.linalg.norm(mca))
    nb_norm = float(np.linalg.norm(mcb))
    # Rejette une aberration chromatique sur 1 seule LED (`cc / n ~ 1,0`) tout en preservant or/laiton (`cc / n >= 1,7`)
    if na_norm >= nb_norm:
        if n_a >= 3 and (cc_a / n_a) < cfg.chroma_multi_led_ratio and na_norm > 0.25:
            return 0.0
    else:
        if n_b >= 3 and (cc_b / n_b) < cfg.chroma_multi_led_ratio and nb_norm > 0.25:
            return 0.0

    vca = np.maximum(cs2_a / cc_a - mca * mca, 0.0)
    vcb = np.maximum(cs2_b / cc_b - mcb * mcb, 0.0)
    diff_c = math.sqrt(float(((mca - mcb) ** 2).sum()))
    se_c = math.sqrt(float((vca / cc_a + vcb / cc_b + 0.012 * (1.0 / cc_a + 1.0 / cc_b)).sum()))
    z_c = diff_c / max(se_c, 1e-4)
    return float(
        cfg.chroma_scale
        * max(0.0, diff_c - cfg.chroma_deadzone)
        * min(1.0, z_c / 3.0)
        * min(1.0, math.sqrt(min(n_a, n_b) / 4.0))
    )


def distance_regions_crisp(
    s1_a: np.ndarray,
    s2_a: np.ndarray,
    c_a: np.ndarray,
    cs1_a: np.ndarray,
    cs2_a: np.ndarray,
    cc_a: float,
    s1_b: np.ndarray,
    s2_b: np.ndarray,
    c_b: np.ndarray,
    cs1_b: np.ndarray,
    cs2_b: np.ndarray,
    cc_b: float,
    n_a: int,
    n_b: int,
    min_core: int,
    cfg: ConfigDiffusion,
    bin_w: np.ndarray,
) -> tuple[float, int, bool]:
    """Distance nette par tranches angulaires partagees pour le RAG spatial (Stage 1)."""
    min_r = 2.0 if min(n_a, n_b) >= min_core else 1.0
    shared = (c_a >= min_r) & (c_b >= min_r)
    if not shared.any():
        shared = (c_a >= 1.0) & (c_b >= 1.0)
    if not shared.any():
        return 1e6, -1, False

    ca = c_a[shared]
    cb = c_b[shared]
    ma = s1_a[shared] / ca
    mb = s1_b[shared] / cb
    va = np.maximum(s2_a[shared] / ca - ma * ma, 0.0)
    vb = np.maximum(s2_b[shared] / cb - mb * mb, 0.0)
    n_harm = (ca * cb) / (ca + cb)

    scale_b = np.sqrt(cfg.var_weight * (va + vb) + cfg.var_floor) * (1.0 + cfg.weber_slope * np.minimum(ma, mb))
    diff = np.abs(ma - mb)
    delta_b = diff / scale_b
    se_b = np.sqrt(va / ca + vb / cb + 0.03 * (1.0 / ca + 1.0 / cb))
    z_b = diff / np.maximum(se_b, 1e-4)
    d_b = delta_b * np.minimum(1.0, z_b / 3.0)

    wb = bin_w[shared] * np.minimum(n_harm, 35.0)
    d_rms = math.sqrt(float((wb * d_b * d_b).sum() / max(float(wb.sum()), 1e-9)))
    i_max = int(np.argmax(d_b))
    b_star = int(np.flatnonzero(shared)[i_max])
    d_max = float(d_b[i_max])
    d_lum = (0.50 * d_rms + 0.50 * d_max) * min(1.0, math.sqrt(min(n_a, n_b) / 10.0))
    d_chr = _distance_chroma_q14(cs1_a, cs2_a, cc_a, cs1_b, cs2_b, cc_b, n_a, n_b, min_core, cfg)
    if d_chr > d_lum:
        return d_chr, -2, True
    return d_lum, b_star, True


def distance_regions_shift(
    s1_a: np.ndarray,
    s2_a: np.ndarray,
    c_a: np.ndarray,
    cs1_a: np.ndarray,
    cs2_a: np.ndarray,
    cc_a: float,
    s1_b: np.ndarray,
    s2_b: np.ndarray,
    c_b: np.ndarray,
    cs1_b: np.ndarray,
    cs2_b: np.ndarray,
    cc_b: float,
    n_a: int,
    n_b: int,
    min_core: int,
    cfg: ConfigDiffusion,
    bin_w: np.ndarray,
    centers_deg: np.ndarray,
) -> tuple[float, int, bool]:
    """Distance a decalage angulaire rigide 1D (`+-max_shift_deg`) sur toutes les tranches partagees."""
    d0, b_star0, ok0 = distance_regions_crisp(
        s1_a, s2_a, c_a, cs1_a, cs2_a, cc_a,
        s1_b, s2_b, c_b, cs1_b, cs2_b, cc_b,
        n_a, n_b, min_core, cfg, bin_w,
    )
    if not ok0:
        return 1e6, -1, False
    d_chr = _distance_chroma_q14(cs1_a, cs2_a, cc_a, cs1_b, cs2_b, cc_b, n_a, n_b, min_core, cfg)

    min_r = 2.0 if min(n_a, n_b) >= min_core else 1.0
    ha = c_a >= min_r
    hb = c_b >= min_r
    shared = ha & hb
    if not shared.any():
        ha = c_a >= 1.0
        hb = c_b >= 1.0
        shared = ha & hb
    if int(ha.sum()) < 2 or int(hb.sum()) < 2 or not shared.any():
        return d0, b_star0, True

    xa = centers_deg[ha]
    ma_h = s1_a[ha] / c_a[ha]
    va_h = np.maximum(s2_a[ha] / c_a[ha] - ma_h * ma_h, 0.0)
    xb = centers_deg[hb]
    mb_h = s1_b[hb] / c_b[hb]
    vb_h = np.maximum(s2_b[hb] / c_b[hb] - mb_h * mb_h, 0.0)
    x_sh = centers_deg[shared]
    sh_idx = np.flatnonzero(shared)
    ca_sh = c_a[shared]
    cb_sh = c_b[shared]
    bw_sh = bin_w[shared]

    best_lum = d0
    best_b = b_star0
    ms = cfg.max_shift_deg
    shifts = (-ms, -0.63 * ms, -0.32 * ms, 0.32 * ms, 0.63 * ms, ms) if ms > 0.0 else ()
    for dt in shifts:
        qa = np.clip(x_sh - 0.5 * dt, xa[0], xa[-1])
        qb = np.clip(x_sh + 0.5 * dt, xb[0], xb[-1])
        ma_q = np.interp(qa, xa, ma_h)
        va_q = np.interp(qa, xa, va_h)
        mb_q = np.interp(qb, xb, mb_h)
        vb_q = np.interp(qb, xb, vb_h)

        n_harm = (ca_sh * cb_sh) / (ca_sh + cb_sh)
        scale_b = np.sqrt(cfg.var_weight * (va_q + vb_q) + cfg.var_floor) * (1.0 + cfg.weber_slope * np.minimum(ma_q, mb_q))
        diff = np.abs(ma_q - mb_q)
        delta_b = diff / scale_b
        se_b = np.sqrt(va_q / ca_sh + vb_q / cb_sh + 0.03 * (1.0 / ca_sh + 1.0 / cb_sh))
        z_b = diff / np.maximum(se_b, 1e-4)
        d_b = delta_b * np.minimum(1.0, z_b / 3.0)
        wb = bw_sh * np.minimum(n_harm, 35.0)
        d_rms = math.sqrt(float((wb * d_b * d_b).sum() / max(float(wb.sum()), 1e-9)))
        i_max = int(np.argmax(d_b))
        d_max = float(d_b[i_max])
        dl = (0.50 * d_rms + 0.50 * d_max) * min(1.0, math.sqrt(min(n_a, n_b) / 10.0))
        if dl < best_lum:
            best_lum = dl
            best_b = int(sh_idx[i_max])
    if d_chr > best_lum:
        return d_chr, -2, True
    return best_lum, best_b, True


def _distance_saut_frontiere(
    members_a: list[int],
    members_b: list[int],
    b_star: int,
    sm_adj: list[list[int]],
    s1: np.ndarray,
    s2: np.ndarray,
    cnt: np.ndarray,
    cs1: np.ndarray,
    cs2: np.ndarray,
    ccnt: np.ndarray,
    min_core: int,
    cfg: ConfigDiffusion,
    bin_w: np.ndarray,
    centers_deg: np.ndarray,
) -> tuple[float, bool]:
    """Distance sur bande lisse de 2-3 anneaux a la frontiere (exige l'observation de `b_star` des deux cotes!)."""
    if b_star < 0 or len(members_a) < 25 or len(members_b) < 25:
        return 1e6, False
    set_a = set(members_a)
    set_b = set(members_b)
    b1_a: set[int] = set()
    b1_b: set[int] = set()
    for u in members_a:
        for nb in sm_adj[u]:
            if nb in set_b:
                b1_a.add(u)
                b1_b.add(nb)
    if len(b1_a) < 5 or len(b1_b) < 5:
        return 1e6, False
    st_a = set(b1_a)
    st_b = set(b1_b)
    for u in b1_a:
        for nb in sm_adj[u]:
            if nb in set_a:
                st_a.add(nb)
    for u in b1_b:
        for nb in sm_adj[u]:
            if nb in set_b:
                st_b.add(nb)
    if len(st_a) < 10 or len(st_b) < 10:
        return 1e6, False
    ia = np.fromiter(st_a, dtype=np.int32)
    ib = np.fromiter(st_b, dtype=np.int32)
    ca = cnt[ia].sum(axis=0)
    cb = cnt[ib].sum(axis=0)
    if ca[b_star] < 2.0 or cb[b_star] < 2.0:
        for u in list(st_a):
            for nb in sm_adj[u]:
                if nb in set_a:
                    st_a.add(nb)
        for u in list(st_b):
            for nb in sm_adj[u]:
                if nb in set_b:
                    st_b.add(nb)
        ia = np.fromiter(st_a, dtype=np.int32)
        ib = np.fromiter(st_b, dtype=np.int32)
        ca = cnt[ia].sum(axis=0)
        cb = cnt[ib].sum(axis=0)
    if ca[b_star] < 2.0 or cb[b_star] < 2.0:
        return 1e6, False
    ds, _, oks = distance_regions_shift(
        s1[ia].sum(axis=0), s2[ia].sum(axis=0), ca, cs1[ia].sum(axis=0), cs2[ia].sum(axis=0), float(ccnt[ia].sum()),
        s1[ib].sum(axis=0), s2[ib].sum(axis=0), cb, cs1[ib].sum(axis=0), cs2[ib].sum(axis=0), float(ccnt[ib].sum()),
        len(ia), len(ib), min_core, cfg, bin_w, centers_deg,
    )
    return ds, oks


def _construire_laplacien_conductance(
    cache: dict[str, Any],
    rho_off: np.ndarray,
    cfg: ConfigDiffusion,
    ext_edge_prob: np.ndarray | None = None,
) -> csr_matrix:
    """Construit le Laplacien `L_W` a conductances geometriques + albedo P1 borne et symetrique RVB."""
    r = len(cache["centres_3d"])
    aretes = np.asarray(cache["aretes"], dtype=np.int32).reshape(-1, 2)
    longueurs = np.asarray(cache["longueurs_aretes"], dtype=np.float64).reshape(-1)
    if r == 0 or len(aretes) == 0:
        return csr_matrix((r, r), dtype=np.float64)

    u, v = aretes[:, 0], aretes[:, 1]
    nrm = np.asarray(cache["normales"], dtype=np.float64)
    nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)

    d_geom = np.clip(1.0 - (nrm[u] * nrm[v]).sum(axis=1), 0.0, 1.0)
    log_rho = np.log(np.maximum(rho_off.astype(np.float64), 0.012))
    d_alb2 = np.minimum(((log_rho[u] - log_rho[v]) ** 2).sum(axis=1), cfg.alb_cap * cfg.alb_cap)

    w_base = longueurs / max(float(np.median(longueurs)), 1e-6)
    w_ij = w_base * np.exp(-cfg.beta_geom * d_geom - cfg.beta_alb * d_alb2)

    if ext_edge_prob is not None and cfg.ext_edge_weight > 0.0 and len(ext_edge_prob) == len(aretes):
        p_same = np.clip(np.asarray(ext_edge_prob, dtype=np.float64), 0.02, 1.0)
        w_ij = w_ij * (p_same ** cfg.ext_edge_weight)

    w_ij = np.maximum(w_ij, 1e-4)

    rows = np.concatenate([u, v])
    cols = np.concatenate([v, u])
    vals = np.concatenate([-w_ij, -w_ij])
    deg = np.zeros(r, dtype=np.float64)
    np.add.at(deg, u, w_ij)
    np.add.at(deg, v, w_ij)
    rows = np.concatenate([rows, np.arange(r, dtype=np.int32)])
    cols = np.concatenate([cols, np.arange(r, dtype=np.int32)])
    vals = np.concatenate([vals, deg])
    return csr_matrix((vals, (rows, cols)), shape=(r, r))


def _diffuser_harmonique_dirichlet(
    L_W: csr_matrix,
    P_anc: np.ndarray,
    gamma: np.ndarray,
    aretes: np.ndarray,
    min_comp: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Diffusion harmonique exacte `(L_W + diag(gamma + 1e-7)) U = diag(gamma + 1e-7) P_anc` (zero Yukawa!)."""
    r, k_n = P_anc.shape
    if k_n <= 1:
        return np.zeros(r, dtype=np.int32), np.ones((r, 1), dtype=np.float32)

    gamma_eff = np.maximum(np.asarray(gamma, dtype=np.float64), 0.0) + 1e-7
    A_csr = (L_W + diags(gamma_eff, format="csr")).tocsr()
    rhs = gamma_eff[:, None] * P_anc
    if r <= 14000:
        U = spsolve(A_csr.tocsc(), rhs)
        if U.ndim == 1:
            U = U[:, None]
    else:
        inv_d = 1.0 / np.maximum(A_csr.diagonal(), 1e-8)
        M_op = LinearOperator((r, r), matvec=lambda vec: inv_d * vec, dtype=np.float64)
        U = np.empty((r, k_n), dtype=np.float64)
        for kk in range(k_n - 1):
            U[:, kk], _ = cg(A_csr, rhs[:, kk], x0=P_anc[:, kk], M=M_op, rtol=1e-5, maxiter=500)
        U[:, k_n - 1] = np.clip(1.0 - U[:, : k_n - 1].sum(axis=1), 0.0, 1.0)

    U = np.clip(U, 0.0, 1.0)
    U /= np.maximum(U.sum(axis=1, keepdims=True), 1e-12)
    labels = np.argmax(U, axis=1).astype(np.int32)

    if len(aretes) > 0 and min_comp > 1 and len(np.unique(labels)) > 1:
        a, b = aretes[:, 0], aretes[:, 1]
        meme = labels[a] == labels[b]
        g = coo_matrix((np.ones(int(meme.sum()), dtype=np.int8), (a[meme], b[meme])), shape=(r, r))
        n_c, comp = connected_components(g, directed=False)
        tailles = np.bincount(comp, minlength=n_c)
        petits = np.flatnonzero(tailles < min_comp)
        if len(petits) > 0:
            ca, cb = comp[a], comp[b]
            diff = ca != cb
            if diff.any():
                ua, ub = ca[diff], cb[diff]
                est_p = tailles < min_comp
                for ci in petits:
                    vois = np.concatenate([ub[ua == ci], ua[ub == ci]])
                    if len(vois) == 0:
                        continue
                    grands = vois[~est_p[vois]]
                    cibles = grands if len(grands) else vois
                    idx_ci = np.flatnonzero(comp == ci)
                    cand_cls = np.unique(labels[np.isin(comp, cibles)])
                    cand_cls = cand_cls[cand_cls != labels[idx_ci[0]]]
                    if len(cand_cls):
                        best_k = int(cand_cls[np.argmax([float(U[idx_ci, kk].mean()) for kk in cand_cls])])
                        labels[idx_ci] = best_k

    # Renumeroter proprement `0..K_eff-1`
    uniques = np.unique(labels)
    if len(uniques) < k_n:
        remap = {int(old): idx for idx, old in enumerate(uniques)}
        labels = np.asarray([remap[int(x)] for x in labels], dtype=np.int32)
        U = U[:, uniques]
        U /= np.maximum(U.sum(axis=1, keepdims=True), 1e-12)
    return labels, U.astype(np.float32)


def _projeter_carte_q16(
    labels_surfels: np.ndarray,
    confiance_surfels: np.ndarray,
    carte_surfels: np.ndarray,
    masque: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Projette les etiquettes sur la carte pixel pose 0 avec couverture Q16 strictement 100 % sur `masque`."""
    masque_b = np.asarray(masque, dtype=bool)
    cs = np.asarray(carte_surfels, dtype=np.int32)
    carte = np.full(masque_b.shape, -1, dtype=np.int32)
    conf = np.zeros(masque_b.shape, dtype=np.float32)
    ok = masque_b & (cs >= 0) & (cs < len(labels_surfels))
    carte[ok] = labels_surfels[cs[ok]]
    conf[ok] = confiance_surfels[cs[ok]]
    manq = masque_b & (~ok)
    if manq.any() and ok.any():
        _, (iy, ix) = ndimage.distance_transform_edt(~ok, return_indices=True)
        carte[manq] = carte[iy[manq], ix[manq]]
        conf[manq] = conf[iy[manq], ix[manq]]
    elif manq.any():
        carte[manq] = 0
        conf[manq] = 1.0
    return carte, conf


def resoudre_diffusion_certifiee(
    cache: dict[str, Any],
    cfg: ConfigDiffusion | None = None,
    c_illum_prior: np.ndarray | None = None,
    ext_edge_prob: np.ndarray | None = None,
    ext_anchor_logits: np.ndarray | None = None,
    mode_sonde_nul: bool = False,
) -> dict[str, Any]:
    """Execute le solveur en deux etapes : decouverte de coeurs angulaires + diffusion harmonique de Dirichlet."""
    t0 = time.perf_counter()
    c = cfg or ConfigDiffusion()
    edges = np.asarray(c.edges_deg, dtype=np.float64)
    centers_deg = 0.5 * (edges[:-1] + edges[1:])
    bin_w = np.asarray(c.bin_weights, dtype=np.float64)
    n_bins = len(bin_w)

    st = extraire_stats_angulaires(cache, c_illum_prior, c)
    p = st["phys"]
    rho_dir = st["rho_dir"]
    s1, s2, cnt = st["s1"], st["s2"], st["cnt"]
    cs1, cs2, ccnt = st["cs1"], st["cs2"], st["ccnt"]
    is_obs = st["is_obs"]
    surf_comp = st["surf_comp"]
    smooth_edges = st["smooth_edges"]

    r = p["n_surf"]
    n_obs = int(is_obs.sum())
    min_core = max(c.min_core_abs, int(c.min_core_frac * n_obs))
    aretes = np.asarray(cache["aretes"], dtype=np.int32).reshape(-1, 2)

    adj: list[set[int]] = [set() for _ in range(r)]
    for u, v in aretes:
        if is_obs[u] and is_obs[v]:
            ui, vi = int(u), int(v)
            adj[ui].add(vi)
            adj[vi].add(ui)
    sm_adj: list[list[int]] = [[] for _ in range(r)]
    for u, v in smooth_edges:
        if is_obs[u] and is_obs[v]:
            ui, vi = int(u), int(v)
            sm_adj[ui].append(vi)
            sm_adj[vi].append(ui)

    parent = np.arange(r, dtype=np.int32)
    size = np.ones(r, dtype=np.int32)
    members: list[list[int]] = [[i] if is_obs[i] else [] for i in range(r)]
    alive = is_obs.copy()
    rs1 = s1.copy()
    rs2 = s2.copy()
    rcnt = cnt.copy()
    rcs1 = cs1.copy()
    rcs2 = cs2.copy()
    rccnt = ccnt.copy()
    ver = np.zeros(r, dtype=np.int32)

    heap: list[tuple[float, int, int, int, int]] = []
    for u in np.flatnonzero(is_obs):
        ui = int(u)
        for vi in adj[ui]:
            if ui < vi:
                d, _, ok = distance_regions_crisp(
                    rs1[ui], rs2[ui], rcnt[ui], rcs1[ui], rcs2[ui], float(rccnt[ui]),
                    rs1[vi], rs2[vi], rcnt[vi], rcs1[vi], rcs2[vi], float(rccnt[vi]),
                    1, 1, min_core, c, bin_w,
                )
                if ok:
                    heapq.heappush(heap, (d, ui, vi, 0, 0))

    max_merge_seen = 0.0
    limit = 1e9 if mode_sonde_nul else c.tau_merge
    while heap:
        d, u, v, vu, vv = heapq.heappop(heap)
        if not (alive[u] and alive[v]) or ver[u] != vu or ver[v] != vv or u == v:
            continue
        if d > limit:
            break
        if (
            mode_sonde_nul
            and min(size[u], size[v]) >= min_core
            and rcnt[u, :5].sum() >= 5.0
            and rcnt[v, :5].sum() >= 5.0
        ):
            ds, bs, oks = distance_regions_shift(
                rs1[u], rs2[u], rcnt[u], rcs1[u], rcs2[u], float(rccnt[u]),
                rs1[v], rs2[v], rcnt[v], rcs1[v], rcs2[v], float(rccnt[v]),
                int(size[u]), int(size[v]), min_core, c, bin_w, centers_deg,
            )
            if oks:
                db, okb = _distance_saut_frontiere(
                    members[u], members[v], bs, sm_adj, s1, s2, cnt, cs1, cs2, ccnt, min_core, c, bin_w, centers_deg,
                )
                d_eff = min(ds, db) if okb else ds
                if d_eff > max_merge_seen:
                    max_merge_seen = d_eff

        if size[u] < size[v]:
            u, v = v, u
        rs1[u] += rs1[v]
        rs2[u] += rs2[v]
        rcnt[u] += rcnt[v]
        rcs1[u] += rcs1[v]
        rcs2[u] += rcs2[v]
        rccnt[u] += rccnt[v]
        size[u] += size[v]
        members[u].extend(members[v])
        members[v] = []
        alive[v] = False
        parent[v] = u
        ver[u] += 1
        adj[u].discard(v)
        for nb in list(adj[v]):
            adj[nb].discard(v)
            if nb != u and alive[nb]:
                adj[u].add(nb)
                adj[nb].add(u)
        adj[v].clear()
        for nb in adj[u]:
            if alive[nb]:
                dn, _, ok = distance_regions_crisp(
                    rs1[u], rs2[u], rcnt[u], rcs1[u], rcs2[u], float(rccnt[u]),
                    rs1[nb], rs2[nb], rcnt[nb], rcs1[nb], rcs2[nb], float(rccnt[nb]),
                    int(size[u]), int(size[nb]), min_core, c, bin_w,
                )
                if ok:
                    heapq.heappush(heap, (dn, u, nb, int(ver[u]), int(ver[nb])))

    if mode_sonde_nul:
        roots_n = [int(x) for x in np.flatnonzero(alive) if size[x] >= min_core and rcnt[x, :5].sum() >= 5.0]
        for i in range(len(roots_n)):
            for j in range(i + 1, len(roots_n)):
                ri, rj = roots_n[i], roots_n[j]
                ds, bs, oks = distance_regions_shift(
                    rs1[ri], rs2[ri], rcnt[ri], rcs1[ri], rcs2[ri], float(rccnt[ri]),
                    rs1[rj], rs2[rj], rcnt[rj], rcs1[rj], rcs2[rj], float(rccnt[rj]),
                    int(size[ri]), int(size[rj]), min_core, c, bin_w, centers_deg,
                )
                if oks:
                    db, okb = _distance_saut_frontiere(
                        members[ri], members[rj], bs, sm_adj, s1, s2, cnt, cs1, cs2, ccnt, min_core, c, bin_w, centers_deg,
                    )
                    d_eff = min(ds, db) if okb else ds
                    if d_eff > max_merge_seen:
                        max_merge_seen = d_eff
        return {
            "max_merge_nul": float(max_merge_seen),
            "stats_globales": {
                "s1": s1[is_obs].sum(axis=0),
                "s2": s2[is_obs].sum(axis=0),
                "cnt": cnt[is_obs].sum(axis=0),
                "cs1": cs1[is_obs].sum(axis=0),
                "cs2": cs2[is_obs].sum(axis=0),
                "ccnt": float(ccnt[is_obs].sum()),
                "n": int(n_obs),
            },
            "c_illum": [float(x) for x in p["c_illum"].tolist()],
            "duree_s": float(time.perf_counter() - t0),
        }

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = int(parent[x])
        return x

    def _est_coeur_chroma(x: int) -> bool:
        return bool(
            size[x] >= c.min_chroma_core
            and rccnt[x] >= max(8.0, 1.35 * float(size[x]))
            and float(np.linalg.norm(rcs1[x] / rccnt[x])) > c.chroma_core_norm
        )

    def _est_racine_valide(x: int) -> bool:
        if size[x] >= min_core and rcnt[x, :5].sum() >= 5.0:
            return True
        return _est_coeur_chroma(x)

    main_roots = [int(x) for x in np.flatnonzero(alive) if _est_racine_valide(int(x))]
    sub_roots = [
        int(x)
        for x in np.flatnonzero(alive)
        if 5 <= size[x] < min_core and rcnt[x, :5].sum() >= 3.0 and not _est_racine_valide(int(x))
    ]
    for sr in sub_roots:
        best_mr, best_d = -1, c.tau_merge
        for mr in main_roots:
            if surf_comp[sr] != surf_comp[mr]:
                continue
            d, _, ok = distance_regions_shift(
                rs1[sr], rs2[sr], rcnt[sr], rcs1[sr], rcs2[sr], float(rccnt[sr]),
                rs1[mr], rs2[mr], rcnt[mr], rcs1[mr], rcs2[mr], float(rccnt[mr]),
                int(size[sr]), int(size[mr]), min_core, c, bin_w, centers_deg,
            )
            if ok and d <= best_d:
                best_d, best_mr = d, mr
        if best_mr >= 0:
            rs1[best_mr] += rs1[sr]
            rs2[best_mr] += rs2[sr]
            rcnt[best_mr] += rcnt[sr]
            rcs1[best_mr] += rcs1[sr]
            rcs2[best_mr] += rcs2[sr]
            rccnt[best_mr] += rccnt[sr]
            size[best_mr] += size[sr]
            members[best_mr].extend(members[sr])
            members[sr] = []
            parent[sr] = best_mr

    roots = sorted(main_roots, key=lambda x: -int(size[x]))
    if len(roots) > 1:
        for same_surf_only in (True, False):
            while len(roots) > 1:
                best_d, bi, bj = 1e9, -1, -1
                for i in range(len(roots)):
                    for j in range(i + 1, len(roots)):
                        ri, rj = roots[i], roots[j]
                        if same_surf_only and surf_comp[ri] != surf_comp[rj]:
                            continue
                        ds, bs, oks = distance_regions_shift(
                            rs1[ri], rs2[ri], rcnt[ri], rcs1[ri], rcs2[ri], float(rccnt[ri]),
                            rs1[rj], rs2[rj], rcnt[rj], rcs1[rj], rcs2[rj], float(rccnt[rj]),
                            int(size[ri]), int(size[rj]), min_core, c, bin_w, centers_deg,
                        )
                        if not oks:
                            continue
                        d_eff = ds
                        if surf_comp[ri] == surf_comp[rj]:
                            db, okb = _distance_saut_frontiere(
                                members[ri], members[rj], bs, sm_adj, s1, s2, cnt, cs1, cs2, ccnt,
                                min_core, c, bin_w, centers_deg,
                            )
                            if okb and db < d_eff:
                                d_eff = db
                        if d_eff < best_d:
                            best_d, bi, bj = d_eff, i, j
                if best_d > c.tau_merge:
                    break
                ri, rj = roots[bi], roots[bj]
                rs1[ri] += rs1[rj]
                rs2[ri] += rs2[rj]
                rcnt[ri] += rcnt[rj]
                rcs1[ri] += rcs1[rj]
                rcs2[ri] += rcs2[rj]
                rccnt[ri] += rccnt[rj]
                size[ri] += size[rj]
                members[ri].extend(members[rj])
                members[rj] = []
                parent[rj] = ri
                roots.pop(bj)

    k_n = len(roots)
    if k_n <= 1:
        labels = np.zeros(r, dtype=np.int32)
        conf_s = np.ones(r, dtype=np.float32)
        carte, conf_px = _projeter_carte_q16(labels, conf_s, cache["carte_surfels"], cache["masque"])
        return {
            "k_pred": 1,
            "labels_surfels": labels,
            "carte_labels": carte,
            "confiance": conf_px,
            "diagnostics": {
                "tag_final": "k1_homogene",
                "n_protos_chroma": 0,
                "n_obs_surfels": n_obs,
                "min_core": min_core,
                "tau_merge": float(c.tau_merge),
                "c_illum": [float(x) for x in p["c_illum"].tolist()],
                "protos": [],
                "duree_s": float(time.perf_counter() - t0),
            },
        }

    # Construction des prototypes finaux + Diffusion harmonique de Dirichlet exacte (`gamma == 0` en bande aveugle!)
    root_to_k = {rt: idx for idx, rt in enumerate(roots)}
    proto_mu = np.zeros((k_n, n_bins), dtype=np.float64)
    proto_var = np.zeros((k_n, n_bins), dtype=np.float64)
    proto_ok = np.zeros((k_n, n_bins), dtype=bool)
    proto_ch = np.zeros((k_n, 3), dtype=np.float64)
    proto_ch_ok = np.zeros(k_n, dtype=bool)
    proto_is_minor_ch = np.zeros(k_n, dtype=bool)
    protos_meta: list[dict[str, Any]] = []
    n_protos_chroma = 0

    for kk, rt in enumerate(roots):
        ok_b = rcnt[rt] >= 2.0
        proto_ok[kk] = ok_b
        proto_mu[kk, ok_b] = rs1[rt, ok_b] / rcnt[rt, ok_b]
        proto_var[kk, ok_b] = np.maximum(rs2[rt, ok_b] / rcnt[rt, ok_b] - proto_mu[kk, ok_b] ** 2, 0.0) + 0.18
        ch_norm = 0.0
        if rccnt[rt] >= 4.0:
            proto_ch_ok[kk] = True
            proto_ch[kk] = rcs1[rt] / rccnt[rt]
            ch_norm = float(np.linalg.norm(proto_ch[kk]))
            if ch_norm > c.chroma_core_norm and rccnt[rt] >= max(8.0, 1.35 * float(size[rt])):
                n_protos_chroma += 1
                if size[rt] < min_core:
                    proto_is_minor_ch[kk] = True
        protos_meta.append({
            "k_idx": kk,
            "n_surfels_coeur": int(size[rt]),
            "chroma_norm": ch_norm,
            "est_chroma_minoritaire": bool(proto_is_minor_ch[kk]),
            "mu_bins": [round(float(x), 3) for x in proto_mu[kk, :6].tolist()],
        })

    L_W = _construire_laplacien_conductance(cache, rho_dir, c, ext_edge_prob=ext_edge_prob)
    P_anc = np.zeros((r, k_n), dtype=np.float64)
    gamma = np.zeros(r, dtype=np.float64)
    for i in np.flatnonzero(is_obs):
        ii = int(i)
        rt = _find(ii)
        if rt in root_to_k:
            P_anc[ii, root_to_k[rt]] = 1.0
            gamma[ii] = c.gamma_core
        else:
            ci = cnt[ii]
            has_b = ci > 0.5
            if has_b.any():
                mi = np.divide(s1[ii], ci, out=np.zeros(n_bins), where=has_b)
                scores = np.full(k_n, 1e6, dtype=np.float64)
                for kk in range(k_n):
                    if proto_is_minor_ch[kk] and ccnt[ii] < 2.0:
                        continue
                    sh = has_b & proto_ok[kk]
                    if sh.any():
                        w_s = bin_w[sh] * ci[sh]
                        scores[kk] = float(
                            (w_s * ((mi[sh] - proto_mu[kk, sh]) ** 2) / proto_var[kk, sh]).sum()
                            / max(float(w_s.sum()), 1e-6)
                        )
                        if ccnt[ii] >= 2.0 and proto_ch_ok[kk]:
                            ch_i = cs1[ii] / ccnt[ii]
                            scores[kk] += 3.5 * float(((ch_i - proto_ch[kk]) ** 2).sum())
                order = np.argsort(scores)
                if scores[order[0]] < 1e5 and (scores[order[1]] - scores[order[0]] > c.soft_margin):
                    P_anc[ii, int(order[0])] = 1.0
                    gamma[ii] = c.gamma_soft

    # Hook optionnel Part B : logits externes par surfel (alignes sur K si fournis)
    if (
        ext_anchor_logits is not None
        and c.ext_anchor_weight > 0.0
        and ext_anchor_logits.shape == (r, k_n)
    ):
        ext_s = ext_anchor_logits - ext_anchor_logits.max(axis=1, keepdims=True)
        ext_p = np.exp(np.clip(ext_s, -30.0, 0.0))
        ext_p /= np.maximum(ext_p.sum(axis=1, keepdims=True), 1e-12)
        w_ext = float(c.ext_anchor_weight)
        P_anc = (gamma[:, None] * P_anc + w_ext * ext_p) / np.maximum(gamma[:, None] + w_ext, 1e-9)
        gamma = gamma + w_ext

    labels, U = _diffuser_harmonique_dirichlet(L_W, P_anc, gamma, aretes, min_comp=c.min_component_surfels)
    k_eff = int(len(np.unique(labels)))
    conf_s = U.max(axis=1).astype(np.float32)
    carte, conf_px = _projeter_carte_q16(labels, conf_s, cache["carte_surfels"], cache["masque"])

    return {
        "k_pred": k_eff,
        "labels_surfels": labels,
        "carte_labels": carte,
        "confiance": conf_px,
        "diagnostics": {
            "tag_final": f"k{k_eff}_rag_dirichlet",
            "n_protos_chroma": n_protos_chroma,
            "n_obs_surfels": n_obs,
            "min_core": min_core,
            "tau_merge": float(c.tau_merge),
            "c_illum": [float(x) for x in p["c_illum"].tolist()],
            "protos": protos_meta,
            "duree_s": float(time.perf_counter() - t0),
        },
    }

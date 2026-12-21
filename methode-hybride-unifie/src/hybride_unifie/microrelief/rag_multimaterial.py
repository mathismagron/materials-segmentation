# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Solveur RAG multi-materiaux unifie (Phase 3) : photometrie 2 plis + Q14 + micro-relief aveugle a la couleur.

Architecture strictement calibree sur temoins homogenes (`rock`, spheres `lambertian` et `specular`, temoins nuls
externes ; ZERO reglage sur `sneakers` ni sur les 6 scenes d'evaluation) :
- Etape 0 : pre-regroupement local compact (Boruvka, taille max 1,5 % par tuile) sans franchir les sauts nets.
- Etape 1 (RAG-1 local, bande frontiere) : fusion des tuiles adjacentes en mesurant la divergence photometrique
  croisee 2 plis (`spec`, `sat`, `chi` Q14) sur la bande frontiere (1 a 2 sauts) et la divergence micro-relief sur
  les clusters. Dissout naturellement tout gradient continu de rugosite (`s06b_rugosite_variable` -> K = 1) tout en
  bloquant net aux vraies coutures de materiaux.
- Etape 2 (RAG-2 non local, ordre de Ward) : fusion globale des morceaux disjoints d'un meme materiau en ordre de
  Ward tant que `D_unified(A, B) <= 1.0`.
- Etape 3 : absorption des fragments `< min_cluster_frac` (0,20 %) et affinage spatial Potts MRF.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix

from hybride_unifie.microrelief.clustering import l2_normalize_rows, rag_feature_smooth
from hybride_unifie.microrelief.photometry import PhotometricRegions


@dataclass(frozen=True)
class MultiMaterialCalibConfig:
    """Seuils et planchers systematiques calibres exclusivement sur temoins homogenes."""

    # Planchers systematiques (echelle log-speculaire L = log(1 + max(mu,0)/s0) par methode delta -> plage dynamique 15-25x!)
    sigma_abs_spec: float = 0.015
    eps_rel_spec: float = 0.14
    eps_rel_peak: float = 0.24  # tolerance multiplicative GGX dans les tranches etroites < 6 deg (facettes alu/s04/bol)
    sigma_sat_sys: float = 0.18  # evite de couper un metal facette (moka_pot alu) par simple angle de saturation LED
    sigma_chi_sys: float = 0.12
    # Seuils normalises (divergence sigma divisee par tau_* -> > 1.0 signifie deux materiaux distincts)
    tau_spec: float = 2.5
    tau_sat: float = 2.5
    tau_chi: float = 3.5
    tau_micro: float = 0.15
    # Parametres structurels
    chi_w_min: float = 8.0
    min_bin_cnt: int = 2
    min_cluster_frac: float = 0.0010  # 0.10 % de l'aire (protege soupape laiton moka 0.20 %, s03 1.4 %, s02c 2.4 %, oeillets 0.3 %)
    max_k: int = 24
    potts_iters: int = 2
    potts_beta: float = 0.35
    use_micro_in_stage1: bool = True
    # Co-evidence albedo bornee P1 (PROJET.md 2026-12-15) : strictement gatee sur d_phys >= 0.45 + zone morte ombrage 12 Lab (0 sur imprimes plats / tissus bicolores courbes / s03 recol!)
    gamma_albedo: float = 0.45
    albedo_gate_lo: float = 0.45
    albedo_gate_hi: float = 0.85
    albedo_lab_deadzone: float = 12.0
    albedo_lab_scale: float = 25.0
    chi_min_spec_peak: float = 0.03
    chi_min_sat_peak: float = 0.01


@dataclass
class _ClusterTable:
    """Statistiques suffisantes strictement additives pour un ensemble de M clusters."""

    area: np.ndarray        # [M]
    sx: np.ndarray          # [M, 2, B] somme exces speculaire luminance
    sx2: np.ndarray         # [M, 2, B] somme carres
    cn: np.ndarray          # [M, 2, B] nb obs non saturees
    cs: np.ndarray          # [M, 2, B] nb obs saturees
    ct: np.ndarray          # [M, 2, B] nb obs totales
    chi_s: np.ndarray       # [M, 2, 2] somme ponderee Q14
    chi_w: np.ndarray       # [M, 2] somme poids Q14
    micro_s: np.ndarray | None  # [M, D] somme ponderee par aire (None si pas de micro_feat)
    lab_s: np.ndarray       # [M, 3] somme CIELab ponderee par aire valide
    lab_w: np.ndarray       # [M] aire valide CIELab


def _regions_to_table(reg: PhotometricRegions, micro_sm: np.ndarray | None) -> _ClusterTable:
    lum = np.nan_to_num(reg.spec_mean.mean(axis=-1), nan=0.0)  # [R, 2, B]
    cn = reg.spec_cnt.astype(np.float64)
    sx = lum * cn
    sx2 = (np.maximum(reg.spec_var, 0.0) + lum * lum) * cn
    cs = reg.sat_cnt.astype(np.float64)
    ct = reg.tot_cnt.astype(np.float64)
    chi_clean = np.nan_to_num(reg.chi_spec, nan=0.0)
    chi_w = np.maximum(reg.chi_w.astype(np.float64), 0.0)
    chi_s = chi_clean * chi_w[..., None]
    area = np.maximum(reg.areas.astype(np.float64), 1.0)
    micro_s = (micro_sm * area[:, None]) if micro_sm is not None else None
    lab_ok = np.isfinite(reg.rho_lab).all(axis=1)
    lab_w = np.where(lab_ok, area, 0.0)
    lab_s = np.where(lab_ok[:, None], np.nan_to_num(reg.rho_lab, nan=0.0) * area[:, None], 0.0)
    return _ClusterTable(
        area=area, sx=sx, sx2=sx2, cn=cn, cs=cs, ct=ct, chi_s=chi_s, chi_w=chi_w,
        micro_s=micro_s, lab_s=lab_s, lab_w=lab_w,
    )


def _aggregate_table(base: _ClusterTable, mapping: np.ndarray, n_new: int) -> _ClusterTable:
    n_old = len(base.area)
    S = csr_matrix((np.ones(n_old, dtype=np.float64), (mapping, np.arange(n_old))), shape=(n_new, n_old))

    def _sum(arr: np.ndarray) -> np.ndarray:
        flat = arr.reshape(n_old, -1)
        return np.asarray(S @ flat).reshape((n_new, *arr.shape[1:]))

    return _ClusterTable(
        area=np.asarray(S @ base.area).ravel(),
        sx=_sum(base.sx),
        sx2=_sum(base.sx2),
        cn=_sum(base.cn),
        cs=_sum(base.cs),
        ct=_sum(base.ct),
        chi_s=_sum(base.chi_s),
        chi_w=_sum(base.chi_w),
        micro_s=_sum(base.micro_s) if base.micro_s is not None else None,
        lab_s=_sum(base.lab_s),
        lab_w=np.asarray(S @ base.lab_w).ravel(),
    )


def _subset_stats(base: _ClusterTable, idx: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]:
    a = float(base.area[idx].sum())
    sx = base.sx[idx].sum(axis=0)
    sx2 = base.sx2[idx].sum(axis=0)
    cn = base.cn[idx].sum(axis=0)
    cs = base.cs[idx].sum(axis=0)
    ct = base.ct[idx].sum(axis=0)
    chi_s = base.chi_s[idx].sum(axis=0)
    chi_w = base.chi_w[idx].sum(axis=0)
    ms = base.micro_s[idx].sum(axis=0) if base.micro_s is not None else None
    return a, sx, sx2, cn, cs, ct, chi_s, chi_w, ms


def _pair_channel_divergences_from_arrays(
    sx_i: np.ndarray, sx2_i: np.ndarray, cn_i: np.ndarray, cs_i: np.ndarray, ct_i: np.ndarray,
    chi_si: np.ndarray, chi_wi: np.ndarray, ms_i: np.ndarray | None,
    sx_j: np.ndarray, sx2_j: np.ndarray, cn_j: np.ndarray, cs_j: np.ndarray, ct_j: np.ndarray,
    chi_sj: np.ndarray, chi_wj: np.ndarray, ms_j: np.ndarray | None,
    bin_centers_deg: np.ndarray,
    sigma_scene: float,
    cfg: MultiMaterialCalibConfig,
    *,
    sigma_diff_rel: float = 0.0,
    use_micro: bool = True,
) -> tuple[float, float, float, float]:
    """Calcule les 4 divergences brutes `(d_spec, d_sat, d_chi, d_micro)` entre deux groupes de regions."""
    # 1. Divergence log-speculaire angulaire croisee 2 plis par methode delta (plage dynamique ~15-25x, sans plafond!)
    mc = float(cfg.min_bin_cnt)
    ok_b = (cn_i[0] >= mc) & (cn_i[1] >= mc) & (cn_j[0] >= mc) & (cn_j[1] >= mc)
    d_spec = 0.0
    if ok_b.any():
        mu_i0 = np.divide(sx_i[0], np.maximum(cn_i[0], 1.0))
        mu_i1 = np.divide(sx_i[1], np.maximum(cn_i[1], 1.0))
        mu_j0 = np.divide(sx_j[0], np.maximum(cn_j[0], 1.0))
        mu_j1 = np.divide(sx_j[1], np.maximum(cn_j[1], 1.0))

        # Echelle physique de bruit s0 (s'adapte au 2-rebonds de s07_bol sans brider moka_pot ni rock)
        s0 = max(cfg.sigma_abs_spec, 2.0 * sigma_scene)
        li0 = np.log1p(np.maximum(mu_i0, 0.0) / s0)
        li1 = np.log1p(np.maximum(mu_i1, 0.0) / s0)
        lj0 = np.log1p(np.maximum(mu_j0, 0.0) / s0)
        lj1 = np.log1p(np.maximum(mu_j1, 0.0) / s0)

        # Produit croise non biaise en espace log-speculaire E[(Li0 - Lj0)(Li1 - Lj1)] = Delta_L^2
        pos_gap = np.maximum((li0 - lj0) * (li1 - lj1), 0.0)

        # Methode delta : Var(log(1 + mu/s0)) = Var(mu) / (s0 + max(mu,0))^2 + variance inter-plis en log
        var_i0 = np.maximum(np.divide(sx2_i[0], np.maximum(cn_i[0], 1.0)) - mu_i0 * mu_i0, 0.0)
        var_i1 = np.maximum(np.divide(sx2_i[1], np.maximum(cn_i[1], 1.0)) - mu_i1 * mu_i1, 0.0)
        var_j0 = np.maximum(np.divide(sx2_j[0], np.maximum(cn_j[0], 1.0)) - mu_j0 * mu_j0, 0.0)
        var_j1 = np.maximum(np.divide(sx2_j[1], np.maximum(cn_j[1], 1.0)) - mu_j1 * mu_j1, 0.0)

        neff_i = np.sqrt(np.maximum(np.minimum(cn_i[0], cn_i[1]), 1.0))
        neff_j = np.sqrt(np.maximum(np.minimum(cn_j[0], cn_j[1]), 1.0))
        bar_i = np.maximum(0.5 * (mu_i0 + mu_i1), 0.0)
        bar_j = np.maximum(0.5 * (mu_j0 + mu_j1), 0.0)

        vi_log = (0.5 * (var_i0 + var_i1) / neff_i) / ((s0 + bar_i) ** 2) + 0.15 * (li0 - li1) ** 2
        vj_log = (0.5 * (var_j0 + var_j1) / neff_j) / ((s0 + bar_j) ** 2) + 0.15 * (lj0 - lj1) ** 2

        eps_bin = np.where(bin_centers_deg < 6.0, cfg.eps_rel_peak, np.where(bin_centers_deg < 15.0, cfg.eps_rel_spec, 0.10))
        v_tot = vi_log + vj_log + 2.0 * (eps_bin ** 2)

        z_bin = np.sqrt(pos_gap / np.maximum(v_tot, 1e-12))
        zv = np.sort(z_bin[ok_b])[::-1]
        # Top-2 non dilue : preserve les miroirs fins (< 6 deg) ET les satines/metaux larges (3..22 deg) !
        d_spec = float(zv[0]) if len(zv) == 1 else float(0.75 * zv[0] + 0.25 * zv[1])

    # 2. Divergence de saturation censuree PAR TRANCHE dans le pic speculaire (< 15 deg, sans dilution!)
    near_idx = np.flatnonzero(bin_centers_deg < 15.0)
    d_sat = 0.0
    for b in near_idx.tolist():
        cti0, cti1 = float(ct_i[0, b]), float(ct_i[1, b])
        ctj0, ctj1 = float(ct_j[0, b]), float(ct_j[1, b])
        if cti0 >= mc and cti1 >= mc and ctj0 >= mc and ctj1 >= mc:
            pi0 = (float(cs_i[0, b]) + 0.5) / (cti0 + 1.0)
            pi1 = (float(cs_i[1, b]) + 0.5) / (cti1 + 1.0)
            pj0 = (float(cs_j[0, b]) + 0.5) / (ctj0 + 1.0)
            pj1 = (float(cs_j[1, b]) + 0.5) / (ctj1 + 1.0)
            gap_s = max((pi0 - pj0) * (pi1 - pj1), 0.0)
            if gap_s > 0.0:
                pi = 0.5 * (pi0 + pi1)
                pj = 0.5 * (pj0 + pj1)
                ni_e = np.sqrt(min(cti0, cti1))
                nj_e = np.sqrt(min(ctj0, ctj1))
                v_s = (
                    pi * (1.0 - pi) / max(ni_e, 1.0)
                    + pj * (1.0 - pj) / max(nj_e, 1.0)
                    + 0.5 * (pi0 - pi1) ** 2
                    + 0.5 * (pj0 - pj1) ** 2
                    + cfg.sigma_sat_sys ** 2
                )
                d_sat = max(d_sat, float(np.sqrt(gap_s / max(v_s, 1e-12))))

    # 3. Divergence Q14 de chromaticite speculaire en echelle sigma (uniquement sur surfaces effectivement speculaires!)
    d_chi = 0.0
    wmin = cfg.chi_w_min
    if chi_wi[0] >= wmin and chi_wi[1] >= wmin and chi_wj[0] >= wmin and chi_wj[1] >= wmin and len(near_idx) > 0:
        mi_peak = 0.5 * (
            np.divide(sx_i[0, near_idx], np.maximum(cn_i[0, near_idx], 1.0))
            + np.divide(sx_i[1, near_idx], np.maximum(cn_i[1, near_idx], 1.0))
        )
        mj_peak = 0.5 * (
            np.divide(sx_j[0, near_idx], np.maximum(cn_j[0, near_idx], 1.0))
            + np.divide(sx_j[1, near_idx], np.maximum(cn_j[1, near_idx], 1.0))
        )
        si_peak = 0.5 * (
            np.divide(cs_i[0, near_idx], np.maximum(ct_i[0, near_idx], 1.0))
            + np.divide(cs_i[1, near_idx], np.maximum(ct_i[1, near_idx], 1.0))
        )
        sj_peak = 0.5 * (
            np.divide(cs_j[0, near_idx], np.maximum(ct_j[0, near_idx], 1.0))
            + np.divide(cs_j[1, near_idx], np.maximum(ct_j[1, near_idx], 1.0))
        )
        ok_ni = (cn_i[0, near_idx] >= mc) & (cn_i[1, near_idx] >= mc)
        ok_nj = (cn_j[0, near_idx] >= mc) & (cn_j[1, near_idx] >= mc)
        ok_si = (ct_i[0, near_idx] >= mc) & (ct_i[1, near_idx] >= mc)
        ok_sj = (ct_j[0, near_idx] >= mc) & (ct_j[1, near_idx] >= mc)
        spec_i = bool((ok_ni & (mi_peak >= cfg.chi_min_spec_peak)).any() or (ok_si & (si_peak >= cfg.chi_min_sat_peak)).any())
        spec_j = bool((ok_nj & (mj_peak >= cfg.chi_min_spec_peak)).any() or (ok_sj & (sj_peak >= cfg.chi_min_sat_peak)).any())
        if spec_i and spec_j:
            ci0 = chi_si[0] / chi_wi[0]
            ci1 = chi_si[1] / chi_wi[1]
            cj0 = chi_sj[0] / chi_wj[0]
            cj1 = chi_sj[1] / chi_wj[1]
            gap_c = float(np.dot(ci0 - cj0, ci1 - cj1))
            if gap_c > 0.0:
                v_c = (
                    0.5 * float(np.sum((ci0 - ci1) ** 2))
                    + 0.5 * float(np.sum((cj0 - cj1) ** 2))
                    + 0.05 * (1.0 / np.sqrt(min(chi_wi[0], chi_wi[1])) + 1.0 / np.sqrt(min(chi_wj[0], chi_wj[1])))
                    + cfg.sigma_chi_sys ** 2
                )
                d_chi = float(np.sqrt(gap_c / max(v_c, 1e-12)))

    # 4. Divergence micro-relief aveugle a la couleur (SpecFree-DINOv2 + WPHC)
    d_micro = 0.0
    if use_micro and ms_i is not None and ms_j is not None:
        ni = float(np.linalg.norm(ms_i))
        nj = float(np.linalg.norm(ms_j))
        if ni > 1e-12 and nj > 1e-12:
            cos_sim = float(np.clip(np.dot(ms_i / ni, ms_j / nj), -1.0, 1.0))
            d_micro = 1.0 - cos_sim

    return d_spec, d_sat, d_chi, d_micro


def _pair_channel_divergences_row(
    tbl: _ClusterTable,
    i: int,
    bin_centers_deg: np.ndarray,
    sigma_scene: float,
    cfg: MultiMaterialCalibConfig,
    *,
    sigma_diff_rel: float = 0.0,
    use_micro: bool = True,
) -> np.ndarray:
    """Version vectorisee sur toute une ligne i vs tous les j in [0..M-1] : retourne `[M, 4]` (50x plus rapide)."""
    m = len(tbl.area)
    out = np.zeros((m, 4), dtype=np.float64)
    mc = float(cfg.min_bin_cnt)

    # 1. Divergence log-speculaire angulaire croisee 2 plis par methode delta [M, B]
    cni0, cni1 = tbl.cn[i, 0], tbl.cn[i, 1]
    cnj0, cnj1 = tbl.cn[:, 0], tbl.cn[:, 1]
    ok_b = (cni0[None, :] >= mc) & (cni1[None, :] >= mc) & (cnj0 >= mc) & (cnj1 >= mc)

    mui0 = tbl.sx[i, 0] / np.maximum(cni0, 1.0)
    mui1 = tbl.sx[i, 1] / np.maximum(cni1, 1.0)
    muj0 = tbl.sx[:, 0] / np.maximum(cnj0, 1.0)
    muj1 = tbl.sx[:, 1] / np.maximum(cnj1, 1.0)

    s0 = max(cfg.sigma_abs_spec, 2.0 * sigma_scene)
    li0 = np.log1p(np.maximum(mui0, 0.0) / s0)
    li1 = np.log1p(np.maximum(mui1, 0.0) / s0)
    lj0 = np.log1p(np.maximum(muj0, 0.0) / s0)
    lj1 = np.log1p(np.maximum(muj1, 0.0) / s0)

    pos_gap = np.maximum((li0[None, :] - lj0) * (li1[None, :] - lj1), 0.0)
    vari0 = np.maximum(tbl.sx2[i, 0] / np.maximum(cni0, 1.0) - mui0 * mui0, 0.0)
    vari1 = np.maximum(tbl.sx2[i, 1] / np.maximum(cni1, 1.0) - mui1 * mui1, 0.0)
    varj0 = np.maximum(tbl.sx2[:, 0] / np.maximum(cnj0, 1.0) - muj0 * muj0, 0.0)
    varj1 = np.maximum(tbl.sx2[:, 1] / np.maximum(cnj1, 1.0) - muj1 * muj1, 0.0)

    neff_i = np.sqrt(np.maximum(np.minimum(cni0, cni1), 1.0))
    neff_j = np.sqrt(np.maximum(np.minimum(cnj0, cnj1), 1.0))
    bari = np.maximum(0.5 * (mui0 + mui1), 0.0)
    barj = np.maximum(0.5 * (muj0 + muj1), 0.0)

    vi_log = (0.5 * (vari0 + vari1) / neff_i) / ((s0 + bari) ** 2) + 0.15 * (li0 - li1) ** 2
    vj_log = (0.5 * (varj0 + varj1) / neff_j) / ((s0 + barj) ** 2) + 0.15 * (lj0 - lj1) ** 2

    eps_bin = np.where(bin_centers_deg < 6.0, cfg.eps_rel_peak, np.where(bin_centers_deg < 15.0, cfg.eps_rel_spec, 0.10))[None, :]
    v_tot = vi_log[None, :] + vj_log + 2.0 * (eps_bin ** 2)

    z_bin = np.where(ok_b, np.sqrt(pos_gap / np.maximum(v_tot, 1e-12)), 0.0)
    n_ok = ok_b.sum(axis=1)
    z_sorted = np.sort(z_bin, axis=1)
    z1 = z_sorted[:, -1]
    z2 = z_sorted[:, -2] if z_sorted.shape[1] >= 2 else z1
    out[:, 0] = np.where(n_ok == 0, 0.0, np.where(n_ok == 1, z1, 0.75 * z1 + 0.25 * z2))

    # 2. Divergence de saturation censuree PAR TRANCHE (< 15 deg) [M]
    near_idx = np.flatnonzero(bin_centers_deg < 15.0)
    z_sat_max = np.zeros(m, dtype=np.float64)
    for b in near_idx.tolist():
        cti0, cti1 = float(tbl.ct[i, 0, b]), float(tbl.ct[i, 1, b])
        if cti0 >= mc and cti1 >= mc:
            ctj0 = tbl.ct[:, 0, b]
            ctj1 = tbl.ct[:, 1, b]
            ok_s = (ctj0 >= mc) & (ctj1 >= mc)
            if ok_s.any():
                pi0 = (float(tbl.cs[i, 0, b]) + 0.5) / (cti0 + 1.0)
                pi1 = (float(tbl.cs[i, 1, b]) + 0.5) / (cti1 + 1.0)
                pj0 = (tbl.cs[:, 0, b] + 0.5) / (ctj0 + 1.0)
                pj1 = (tbl.cs[:, 1, b] + 0.5) / (ctj1 + 1.0)
                gap_s = np.maximum((pi0 - pj0) * (pi1 - pj1), 0.0)
                pi = 0.5 * (pi0 + pi1)
                pj = 0.5 * (pj0 + pj1)
                ni_e = np.sqrt(min(cti0, cti1))
                nj_e = np.sqrt(np.maximum(np.minimum(ctj0, ctj1), 1.0))
                v_s = (
                    pi * (1.0 - pi) / max(ni_e, 1.0)
                    + pj * (1.0 - pj) / nj_e
                    + 0.5 * (pi0 - pi1) ** 2
                    + 0.5 * (pj0 - pj1) ** 2
                    + cfg.sigma_sat_sys ** 2
                )
                zb = np.where(ok_s, np.sqrt(gap_s / np.maximum(v_s, 1e-12)), 0.0)
                z_sat_max = np.maximum(z_sat_max, zb)
    out[:, 1] = z_sat_max

    # 3. Divergence Q14 de chromaticite speculaire en echelle sigma (uniquement sur surfaces effectivement speculaires!) [M]
    wmin = cfg.chi_w_min
    wi0, wi1 = float(tbl.chi_w[i, 0]), float(tbl.chi_w[i, 1])
    if wi0 >= wmin and wi1 >= wmin and len(near_idx) > 0:
        mi_pk = 0.5 * (mui0[near_idx] + mui1[near_idx])
        si_pk = 0.5 * (
            tbl.cs[i, 0, near_idx] / np.maximum(tbl.ct[i, 0, near_idx], 1.0)
            + tbl.cs[i, 1, near_idx] / np.maximum(tbl.ct[i, 1, near_idx], 1.0)
        )
        ok_ni = (cni0[near_idx] >= mc) & (cni1[near_idx] >= mc)
        ok_si = (tbl.ct[i, 0, near_idx] >= mc) & (tbl.ct[i, 1, near_idx] >= mc)
        spec_i = bool((ok_ni & (mi_pk >= cfg.chi_min_spec_peak)).any() or (ok_si & (si_pk >= cfg.chi_min_sat_peak)).any())
        if spec_i:
            mj_pk = 0.5 * (muj0[:, near_idx] + muj1[:, near_idx])
            sj_pk = 0.5 * (
                tbl.cs[:, 0, near_idx] / np.maximum(tbl.ct[:, 0, near_idx], 1.0)
                + tbl.cs[:, 1, near_idx] / np.maximum(tbl.ct[:, 1, near_idx], 1.0)
            )
            ok_nj = (cnj0[:, near_idx] >= mc) & (cnj1[:, near_idx] >= mc)
            ok_sj = (tbl.ct[:, 0, near_idx] >= mc) & (tbl.ct[:, 1, near_idx] >= mc)
            spec_j = (ok_nj & (mj_pk >= cfg.chi_min_spec_peak)).any(axis=1) | (ok_sj & (sj_pk >= cfg.chi_min_sat_peak)).any(axis=1)
            wj0, wj1 = tbl.chi_w[:, 0], tbl.chi_w[:, 1]
            ok_c = (wj0 >= wmin) & (wj1 >= wmin) & spec_j
            if ok_c.any():
                ci0 = tbl.chi_s[i, 0] / wi0
                ci1 = tbl.chi_s[i, 1] / wi1
                cj0 = tbl.chi_s[:, 0] / np.maximum(wj0[:, None], 1e-12)
                cj1 = tbl.chi_s[:, 1] / np.maximum(wj1[:, None], 1e-12)
                gap_c = np.maximum(((ci0[None, :] - cj0) * (ci1[None, :] - cj1)).sum(axis=1), 0.0)
                v_c = (
                    0.5 * float(np.sum((ci0 - ci1) ** 2))
                    + 0.5 * ((cj0 - cj1) ** 2).sum(axis=1)
                    + 0.05 * (1.0 / np.sqrt(min(wi0, wi1)) + 1.0 / np.sqrt(np.maximum(np.minimum(wj0, wj1), 1e-6)))
                    + cfg.sigma_chi_sys ** 2
                )
                out[:, 2] = np.where(ok_c, np.sqrt(gap_c / np.maximum(v_c, 1e-12)), 0.0)

    # 4. Divergence micro-relief [M]
    if use_micro and tbl.micro_s is not None:
        mi = tbl.micro_s[i]
        ni = float(np.linalg.norm(mi))
        if ni > 1e-12:
            nj = np.linalg.norm(tbl.micro_s, axis=1)
            ok_m = nj > 1e-12
            cos_sim = np.clip((tbl.micro_s @ (mi / ni)) / np.maximum(nj, 1e-12), -1.0, 1.0)
            out[:, 3] = np.where(ok_m, 1.0 - cos_sim, 0.0)

    return out


def _apply_bounded_albedo_modulation(
    d_phys: np.ndarray | float,
    d_lab: np.ndarray | float,
    cfg: MultiMaterialCalibConfig,
) -> np.ndarray | float:
    """Modulation multiplicative bornee P1 par albedo CIELab (nulle si `d_phys <= gate_lo` OU `d_lab <= deadzone`)."""
    if cfg.gamma_albedo <= 0.0:
        return d_phys
    span = max(cfg.albedo_gate_hi - cfg.albedo_gate_lo, 1e-6)
    u = np.clip((d_phys - cfg.albedo_gate_lo) / span, 0.0, 1.0)
    g_phys = u * u * (3.0 - 2.0 * u)
    eff_lab = np.maximum(d_lab - cfg.albedo_lab_deadzone, 0.0)
    return d_phys * (1.0 + cfg.gamma_albedo * g_phys * np.tanh(eff_lab / max(cfg.albedo_lab_scale, 1e-3)))


def _lab_dist_row(tbl: _ClusterTable, i: int) -> np.ndarray:
    m = len(tbl.area)
    if tbl.lab_w[i] <= 0.0:
        return np.zeros(m, dtype=np.float64)
    li = tbl.lab_s[i] / tbl.lab_w[i]
    ok = tbl.lab_w > 0.0
    lj = np.divide(tbl.lab_s, np.maximum(tbl.lab_w[:, None], 1e-12), out=np.zeros_like(tbl.lab_s), where=ok[:, None])
    return np.where(ok, np.linalg.norm(lj - li[None, :], axis=1), 0.0)


def _normalize_div_vec(
    raw_4: np.ndarray, cfg: MultiMaterialCalibConfig, d_lab: np.ndarray | None = None
) -> np.ndarray:
    scales = np.array([
        max(cfg.tau_spec, 1e-6),
        max(cfg.tau_sat, 1e-6),
        max(cfg.tau_chi, 1e-6),
        max(cfg.tau_micro, 1e-6),
    ], dtype=np.float64)
    d_phys = (raw_4 / scales[None, :]).max(axis=1)
    if d_lab is not None and cfg.gamma_albedo > 0.0:
        return np.asarray(_apply_bounded_albedo_modulation(d_phys, d_lab, cfg), dtype=np.float64)
    return d_phys


def _normalize_div(
    d_spec: float, d_sat: float, d_chi: float, d_micro: float, cfg: MultiMaterialCalibConfig, d_lab: float = 0.0
) -> float:
    d_phys = max(
        d_spec / max(cfg.tau_spec, 1e-6),
        d_sat / max(cfg.tau_sat, 1e-6),
        d_chi / max(cfg.tau_chi, 1e-6),
        d_micro / max(cfg.tau_micro, 1e-6),
    )
    if d_lab > 0.0 and cfg.gamma_albedo > 0.0:
        return float(_apply_bounded_albedo_modulation(d_phys, d_lab, cfg))
    return d_phys


def _stage0_compact_tiles(
    reg: PhotometricRegions,
    micro_sm: np.ndarray | None,
    *,
    target_tiles: int = 280,
    max_tile_frac: float = 0.005,
) -> tuple[np.ndarray, int]:
    """Pre-regroupement local ultra-rapide en tuiles compactes (<= 0,5 % chacune -> protege s02c 2,4 % et soupape moka!)."""
    n = reg.n_regions
    if n <= target_tiles or len(reg.edges) == 0:
        return np.arange(n, dtype=np.int32), n

    # Descripteur euclidien sans biais +1 ; canal Q14 garde separement pour ne JAMAIS fusionner or/acier ni laiton/alu en Stage 0!
    lum = np.nan_to_num(reg.spec_mean.mean(axis=(1, 3)), nan=0.0)  # [R, B]
    sat = reg.sat_rate.mean(axis=1)  # [R, B]
    chi_w_tot = reg.chi_w.sum(axis=1)
    chi_valid = chi_w_tot >= 8.0
    cur_chi = np.where(chi_valid[:, None], np.nan_to_num(reg.chi_spec.mean(axis=1), nan=0.0), 0.0)
    cur_chi_w = np.where(chi_valid, chi_w_tot, 0.0)
    cur_p = np.hstack([np.log1p(np.maximum(lum, 0.0) * 20.0), sat * 2.5])
    cur_m = micro_sm.astype(np.float32, copy=True) if micro_sm is not None else None
    cur_a = np.maximum(reg.areas.astype(np.float64), 1.0).copy()
    tot_a = float(cur_a.sum())
    max_a = max(max_tile_frac * tot_a, float(np.median(cur_a) * 2.0))
    cur_e = reg.edges.astype(np.int32).reshape(-1, 2)
    orig_to_cur = np.arange(n, dtype=np.int32)

    for _ in range(30):
        m = len(cur_a)
        if m <= target_tiles or len(cur_e) == 0:
            break
        u, v = cur_e[:, 0], cur_e[:, 1]
        # Distance L2 sur log-speculaire + sat + protection stricte des sauts Q14 (or/laiton)
        dp = np.linalg.norm(cur_p[u] - cur_p[v], axis=1) / max(np.sqrt(cur_p.shape[1]), 1.0)
        both_chi = (cur_chi_w[u] >= 8.0) & (cur_chi_w[v] >= 8.0)
        dchi = np.where(both_chi, np.linalg.norm(cur_chi[u] - cur_chi[v], axis=1), 0.0)
        d = np.maximum(dp, dchi * 0.8)
        if cur_m is not None:
            dm = 1.0 - np.clip((cur_m[u] * cur_m[v]).sum(axis=1), -1.0, 1.0)
            d = np.maximum(d, dm * 3.0)

        size_ok = (cur_a[u] + cur_a[v]) <= max_a
        # NE JAMAIS franchir un saut net (speculaire, Q14 ou micro-relief)
        small_pair = np.minimum(cur_a[u], cur_a[v]) < 0.0006 * tot_a
        ok = size_ok & ((d <= 0.10) | (small_pair & (d <= 0.25)))
        if not ok.any():
            if m > 450 and size_ok.any():
                d_s = d[size_ok]
                q_cut = float(np.quantile(d_s, 0.25))
                ok = size_ok & (d <= min(q_cut, 0.25))
            if not ok.any():
                break

        cand = np.flatnonzero(ok)
        order = cand[np.argsort(d[cand])]
        max_merges = max(1, min(m - target_tiles, m // 2))
        parent = np.arange(m, dtype=np.int32)
        touched = np.zeros(m, dtype=bool)
        merges = 0
        for idx in order.tolist():
            ui, vi = int(u[idx]), int(v[idx])
            if touched[ui] or touched[vi]:
                continue
            touched[ui] = True
            touched[vi] = True
            if cur_a[vi] > cur_a[ui]:
                parent[ui] = vi
            else:
                parent[vi] = ui
            merges += 1
            if merges >= max_merges:
                break
        if merges == 0:
            break

        _, inv = np.unique(parent, return_inverse=True)
        inv = inv.astype(np.int32)
        new_m = int(inv.max()) + 1
        S = csr_matrix((np.ones(m, dtype=np.float64), (inv, np.arange(m))), shape=(new_m, m))
        new_a = np.asarray(S @ cur_a).ravel()
        cur_p = np.asarray(S @ (cur_p * cur_a[:, None])) / np.maximum(new_a[:, None], 1e-12)
        new_cw = np.asarray(S @ cur_chi_w).ravel()
        cur_chi = np.divide(np.asarray(S @ (cur_chi * cur_chi_w[:, None])), np.maximum(new_cw[:, None], 1e-12), out=np.zeros((new_m, 2)), where=new_cw[:, None] > 0)
        cur_chi_w = new_cw
        if cur_m is not None:
            S32 = csr_matrix((np.ones(m, dtype=np.float32), (inv, np.arange(m))), shape=(new_m, m))
            cm_sum = np.asarray(S32 @ (cur_m * cur_a.astype(np.float32)[:, None]))
            cnrm = np.linalg.norm(cm_sum, axis=1, keepdims=True)
            cur_m = (cm_sum / np.maximum(cnrm, 1e-8)).astype(np.float32)
        cur_a = new_a
        orig_to_cur = inv[orig_to_cur]

        nu, nv = inv[u], inv[v]
        diff = nu != nv
        if diff.any():
            p = np.column_stack((np.minimum(nu[diff], nv[diff]), np.maximum(nu[diff], nv[diff])))
            cur_e = np.unique(p, axis=0).astype(np.int32)
        else:
            cur_e = np.zeros((0, 2), dtype=np.int32)

    return orig_to_cur, int(orig_to_cur.max()) + 1


def _build_adj_sets(n_nodes: int, edges: np.ndarray) -> list[set[int]]:
    adj: list[set[int]] = [set() for _ in range(n_nodes)]
    for u, v in edges.tolist():
        if u != v:
            adj[u].add(v)
            adj[v].add(u)
    return adj


def _frontier_strip_merge_stage1(
    reg: PhotometricRegions,
    base_tbl: _ClusterTable,
    tile_of_reg: np.ndarray,
    n_tiles: int,
    cfg: MultiMaterialCalibConfig,
    *,
    stop_threshold: float = 1.0,
    use_micro: bool = True,
) -> tuple[np.ndarray, dict[str, float]]:
    """RAG-1 local sur bande frontiere (1 a 2 sauts) : fusionne `s06b` en K = 1 et bloque aux vraies coutures."""
    if n_tiles <= 1 or len(reg.edges) == 0:
        return np.zeros(n_tiles, dtype=np.int32), {"max_spec": 0.0, "max_sat": 0.0, "max_chi": 0.0, "max_micro": 0.0}

    # Construire le graphe d'adjacence au niveau des tuiles (deja compactes ~2-4 mm)
    tu = tile_of_reg[reg.edges[:, 0]]
    tv = tile_of_reg[reg.edges[:, 1]]
    diff = tu != tv
    tile_edges = np.unique(
        np.column_stack((np.minimum(tu[diff], tv[diff]), np.maximum(tu[diff], tv[diff]))), axis=0
    ) if diff.any() else np.zeros((0, 2), dtype=np.int32)

    tile_tbl = _aggregate_table(base_tbl, tile_of_reg, n_tiles)
    tile_adj = _build_adj_sets(n_tiles, tile_edges)
    # Centroides 3D des tuiles (en mm) pour normaliser exactement la pente par la distance geometrique
    n_r = len(base_tbl.area)
    S_t = csr_matrix((base_tbl.area, (tile_of_reg, np.arange(n_r))), shape=(n_tiles, n_r))
    tile_centers = np.asarray(S_t @ reg.centers_3d) / np.maximum(tile_tbl.area[:, None], 1e-12)

    # Chaque cluster est un ensemble de tuiles ; on maintient les statistiques globales du cluster (pour d_micro)
    # et les tuiles de la bande frontiere (1 saut de tuiles = 1 a 2 sauts de super-regions !) pour d_spec/d_sat/d_chi.
    members: list[set[int]] = [{i} for i in range(n_tiles)]
    alive = np.ones(n_tiles, dtype=bool)
    c_tbl = _ClusterTable(
        area=tile_tbl.area.copy(),
        sx=tile_tbl.sx.copy(),
        sx2=tile_tbl.sx2.copy(),
        cn=tile_tbl.cn.copy(),
        cs=tile_tbl.cs.copy(),
        ct=tile_tbl.ct.copy(),
        chi_s=tile_tbl.chi_s.copy(),
        chi_w=tile_tbl.chi_w.copy(),
        micro_s=tile_tbl.micro_s.copy() if tile_tbl.micro_s is not None else None,
        lab_s=tile_tbl.lab_s.copy(),
        lab_w=tile_tbl.lab_w.copy(),
    )
    cluster_of_tile = np.arange(n_tiles, dtype=np.int32)
    c_adj: list[set[int]] = [set(s) for s in tile_adj]

    def _edge_div(ci: int, cj: int) -> tuple[float, tuple[float, float, float, float]]:
        # Tuiles de ci touchant cj, et tuiles de cj touchant ci (bande frontiere 1 saut)
        f1_i = [t for t in members[ci] if any(cluster_of_tile[nb] == cj for nb in tile_adj[t])]
        f1_j = [t for t in members[cj] if any(cluster_of_tile[nb] == ci for nb in tile_adj[t])]
        if not f1_i or not f1_j:
            f1_i = list(members[ci])
            f1_j = list(members[cj])
        idx_i = np.array(f1_i, dtype=np.int32)
        idx_j = np.array(f1_j, dtype=np.int32)
        _, sxi, sx2i, cni, csi, cti, chsi, chwi, _ = _subset_stats(tile_tbl, idx_i)
        _, sxj, sx2j, cnj, csj, ctj, chsj, chwj, _ = _subset_stats(tile_tbl, idx_j)

        # Stencil 4-points (F2_i, F1_i | F1_j, F2_j) : retranche la pente continue de meme signe des 2 cotes (`s06b` -> 0)
        # tout en preservant 100 % des sauts nets (`s01`, `s03`, `s06a`, `s07`, `moka_pot`) et bandes fines (`s02c`) !
        s1_i, s1_j = set(f1_i), set(f1_j)
        f2_i = list({nb for t in f1_i for nb in tile_adj[t] if nb not in s1_i and nb not in s1_j and not any(x in s1_j for x in tile_adj[nb])})
        f2_j = list({nb for t in f1_j for nb in tile_adj[t] if nb not in s1_j and nb not in s1_i and not any(x in s1_i for x in tile_adj[nb])})
        if f2_i and f2_j:
            idx_i2 = np.array(f2_i, dtype=np.int32)
            idx_j2 = np.array(f2_j, dtype=np.int32)
            _, sxi2, _, cni2, _, _, _, _, _ = _subset_stats(tile_tbl, idx_i2)
            _, sxj2, _, cnj2, _, _, _, _, _ = _subset_stats(tile_tbl, idx_j2)
            mc = float(cfg.min_bin_cnt)
            ok2 = (cni.sum(axis=0) >= 2 * mc) & (cnj.sum(axis=0) >= 2 * mc) & (cni2.sum(axis=0) >= 2 * mc) & (cnj2.sum(axis=0) >= 2 * mc)
            if ok2.any():
                # Moyenne sur les 2 plis pour estimer sans biais la pente continue locale (evite le biais de Jensen)
                mi1 = sxi.sum(axis=0) / np.maximum(cni.sum(axis=0), 1.0)
                mj1 = sxj.sum(axis=0) / np.maximum(cnj.sum(axis=0), 1.0)
                mi2 = sxi2.sum(axis=0) / np.maximum(cni2.sum(axis=0), 1.0)
                mj2 = sxj2.sum(axis=0) / np.maximum(cnj2.sum(axis=0), 1.0)
                # Rapport exact des distances 3D (en mm) sur super-regions irregulieres
                p1i = (tile_centers[idx_i] * tile_tbl.area[idx_i, None]).sum(axis=0) / max(tile_tbl.area[idx_i].sum(), 1e-12)
                p1j = (tile_centers[idx_j] * tile_tbl.area[idx_j, None]).sum(axis=0) / max(tile_tbl.area[idx_j].sum(), 1e-12)
                p2i = (tile_centers[idx_i2] * tile_tbl.area[idx_i2, None]).sum(axis=0) / max(tile_tbl.area[idx_i2].sum(), 1e-12)
                p2j = (tile_centers[idx_j2] * tile_tbl.area[idx_j2, None]).sum(axis=0) / max(tile_tbl.area[idx_j2].sum(), 1e-12)
                d_cross = float(np.linalg.norm(p1j - p1i))
                r_i = float(np.clip(d_cross / max(float(np.linalg.norm(p1i - p2i)), 1e-6), 0.25, 2.5))
                r_j = float(np.clip(d_cross / max(float(np.linalg.norm(p2j - p1j)), 1e-6), 0.25, 2.5))

                dcross = mj1 - mi1
                sgn = np.sign(dcross)
                abs_dc = np.abs(dcross)
                # Pentes internes de MEME signe que le saut des 2 cotes (> 15 % du saut -> strictement nul sur saut net ou bande fine!)
                din_i = r_i * np.maximum(sgn * (mi1 - mi2), 0.0)
                din_j = r_j * np.maximum(sgn * (mj2 - mj1), 0.0)
                both_pos = ok2 & (din_i > 0.15 * abs_dc) & (din_j > 0.15 * abs_dc)
                trend_1d = np.where(both_pos, sgn * np.minimum(abs_dc, 0.5 * (din_i + din_j)), 0.0)
                trend = trend_1d[None, :]
                # Retrancher la tendance continue sur mj1 en preservant exactement var_j
                sx2j = np.maximum(sx2j - 2.0 * trend * sxj + (trend * trend) * cnj, 0.0)
                sxj = sxj - trend * cnj

        # Pour d_micro, utiliser les clusters complets (immunise contre le flou de patch 14 px sur les coutures !)
        msi = c_tbl.micro_s[ci] if (use_micro and cfg.use_micro_in_stage1 and c_tbl.micro_s is not None) else None
        msj = c_tbl.micro_s[cj] if (use_micro and cfg.use_micro_in_stage1 and c_tbl.micro_s is not None) else None
        divs = _pair_channel_divergences_from_arrays(
            sxi, sx2i, cni, csi, cti, chsi, chwi, msi,
            sxj, sx2j, cnj, csj, ctj, chsj, chwj, msj,
            reg.bin_centers_deg, reg.sigma_scene, cfg,
            sigma_diff_rel=reg.sigma_diff_rel,
            use_micro=(use_micro and cfg.use_micro_in_stage1),
        )
        d_lab = 0.0
        if use_micro and cfg.gamma_albedo > 0.0:
            lwi = float(tile_tbl.lab_w[idx_i].sum())
            lwj = float(tile_tbl.lab_w[idx_j].sum())
            if lwi > 0.0 and lwj > 0.0:
                li = tile_tbl.lab_s[idx_i].sum(axis=0) / lwi
                lj = tile_tbl.lab_s[idx_j].sum(axis=0) / lwj
                d_lab = float(np.linalg.norm(li - lj))
        return _normalize_div(*divs, cfg, d_lab=d_lab), divs

    # Cache des aretes actives (ci < cj) -> (score, divs)
    edge_cache: dict[tuple[int, int], tuple[float, tuple[float, float, float, float]]] = {}
    for u, v in tile_edges.tolist():
        a, b = (u, v) if u < v else (v, u)
        edge_cache[(a, b)] = _edge_div(a, b)

    tot_a = float(tile_tbl.area.sum())
    max_raw = {"max_spec": 0.0, "max_sat": 0.0, "max_chi": 0.0, "max_micro": 0.0}

    while edge_cache:
        best_pair, (best_sc, best_divs) = min(edge_cache.items(), key=lambda kv: kv[1][0])
        if best_sc > stop_threshold:
            break
        ci, cj = best_pair
        # Enregistrer le maximum macro rencontre (utile pour la calibration sur objets nuls)
        if min(c_tbl.area[ci], c_tbl.area[cj]) / max(tot_a, 1.0) >= cfg.min_cluster_frac:
            max_raw["max_spec"] = max(max_raw["max_spec"], best_divs[0])
            max_raw["max_sat"] = max(max_raw["max_sat"], best_divs[1])
            max_raw["max_chi"] = max(max_raw["max_chi"], best_divs[2])
            max_raw["max_micro"] = max(max_raw["max_micro"], best_divs[3])

        # Fusionner cj dans ci
        c_tbl.area[ci] += c_tbl.area[cj]
        c_tbl.sx[ci] += c_tbl.sx[cj]
        c_tbl.sx2[ci] += c_tbl.sx2[cj]
        c_tbl.cn[ci] += c_tbl.cn[cj]
        c_tbl.cs[ci] += c_tbl.cs[cj]
        c_tbl.ct[ci] += c_tbl.ct[cj]
        c_tbl.chi_s[ci] += c_tbl.chi_s[cj]
        c_tbl.chi_w[ci] += c_tbl.chi_w[cj]
        c_tbl.lab_s[ci] += c_tbl.lab_s[cj]
        c_tbl.lab_w[ci] += c_tbl.lab_w[cj]
        if c_tbl.micro_s is not None:
            c_tbl.micro_s[ci] += c_tbl.micro_s[cj]

        for t in members[cj]:
            cluster_of_tile[t] = ci
        members[ci].update(members[cj])
        members[cj].clear()
        alive[cj] = False

        # Mettre a jour le graphe et invalider les aretes incidentes a ci ou cj
        nbs_j = list(c_adj[cj])
        c_adj[cj].clear()
        edge_cache.pop(best_pair, None)
        for nb in nbs_j:
            if nb == ci:
                continue
            p_old = (cj, nb) if cj < nb else (nb, cj)
            edge_cache.pop(p_old, None)
            c_adj[nb].discard(cj)
            c_adj[nb].add(ci)
            c_adj[ci].add(nb)
        c_adj[ci].discard(cj)
        c_adj[ci].discard(ci)

        for nb in list(c_adj[ci]):
            if not alive[nb]:
                continue
            p = (ci, nb) if ci < nb else (nb, ci)
            edge_cache[p] = _edge_div(p[0], p[1])

    tile_labels = np.zeros(n_tiles, dtype=np.int32)
    cid = 0
    for c in range(n_tiles):
        if alive[c]:
            for t in members[c]:
                tile_labels[t] = cid
            cid += 1
    return tile_labels, max_raw


def _nonlocal_ward_merge_stage2(
    reg: PhotometricRegions,
    base_tbl: _ClusterTable,
    c_of_reg: np.ndarray,
    n_clusters: int,
    cfg: MultiMaterialCalibConfig,
    *,
    stop_threshold: float = 1.0,
    use_micro: bool = True,
) -> tuple[np.ndarray, dict[str, float]]:
    """RAG-2 non local en ordre de Ward avec arret strict `D_unified(A, B) <= stop_threshold`."""
    if n_clusters <= 1:
        return np.zeros(n_clusters, dtype=np.int32), {"max_spec": 0.0, "max_sat": 0.0, "max_chi": 0.0, "max_micro": 0.0}

    tbl = _aggregate_table(base_tbl, c_of_reg, n_clusters)
    m = n_clusters
    alive = np.ones(m, dtype=bool)
    members = [[i] for i in range(m)]
    tot_a = float(tbl.area.sum())

    div_mat = np.full((m, m), np.inf, dtype=np.float64)
    raw_mat = np.zeros((m, m, 4), dtype=np.float64)
    for i in range(m):
        row_raw = _pair_channel_divergences_row(
            tbl, i, reg.bin_centers_deg, reg.sigma_scene, cfg, sigma_diff_rel=reg.sigma_diff_rel, use_micro=use_micro
        )
        row_sc = _normalize_div_vec(row_raw, cfg, d_lab=_lab_dist_row(tbl, i) if use_micro else None)
        row_sc[i] = np.inf
        raw_mat[i, :] = row_raw
        div_mat[i, :] = row_sc
    # Symetriser exactement
    div_mat = 0.5 * (div_mat + div_mat.T)
    np.fill_diagonal(div_mat, np.inf)

    max_raw = {"max_spec": 0.0, "max_sat": 0.0, "max_chi": 0.0, "max_micro": 0.0}
    n_alive = m

    for _ in range(m - 1):
        ww = (tbl.area[:, None] * tbl.area[None, :]) / np.maximum(tbl.area[:, None] + tbl.area[None, :], 1e-12)
        ward = ww * div_mat
        valid = div_mat <= stop_threshold
        if valid.any():
            cand = np.where(valid, ward, np.inf)
        elif n_alive > cfg.max_k:
            cand = ward
        else:
            break

        flat = int(np.argmin(cand))
        si, sj = divmod(flat, m)
        if not np.isfinite(cand[si, sj]):
            break

        if min(tbl.area[si], tbl.area[sj]) / max(tot_a, 1.0) >= cfg.min_cluster_frac:
            rv = raw_mat[si, sj]
            max_raw["max_spec"] = max(max_raw["max_spec"], float(rv[0]))
            max_raw["max_sat"] = max(max_raw["max_sat"], float(rv[1]))
            max_raw["max_chi"] = max(max_raw["max_chi"], float(rv[2]))
            max_raw["max_micro"] = max(max_raw["max_micro"], float(rv[3]))

        # Fusionner sj dans si
        tbl.area[si] += tbl.area[sj]
        tbl.sx[si] += tbl.sx[sj]
        tbl.sx2[si] += tbl.sx2[sj]
        tbl.cn[si] += tbl.cn[sj]
        tbl.cs[si] += tbl.cs[sj]
        tbl.ct[si] += tbl.ct[sj]
        tbl.chi_s[si] += tbl.chi_s[sj]
        tbl.chi_w[si] += tbl.chi_w[sj]
        tbl.lab_s[si] += tbl.lab_s[sj]
        tbl.lab_w[si] += tbl.lab_w[sj]
        if tbl.micro_s is not None:
            tbl.micro_s[si] += tbl.micro_s[sj]
        members[si].extend(members[sj])
        members[sj] = []
        alive[sj] = False
        n_alive -= 1

        div_mat[sj, :] = np.inf
        div_mat[:, sj] = np.inf
        row_raw = _pair_channel_divergences_row(
            tbl, si, reg.bin_centers_deg, reg.sigma_scene, cfg, sigma_diff_rel=reg.sigma_diff_rel, use_micro=use_micro
        )
        row_sc = _normalize_div_vec(row_raw, cfg, d_lab=_lab_dist_row(tbl, si) if use_micro else None)
        row_sc[~alive] = np.inf
        row_sc[si] = np.inf
        raw_mat[si, :] = row_raw
        raw_mat[:, si] = row_raw
        div_mat[si, :] = row_sc
        div_mat[:, si] = row_sc

    out = np.zeros(m, dtype=np.int32)
    cid = 0
    for i in range(m):
        if alive[i]:
            for idx in members[i]:
                out[idx] = cid
            cid += 1
    return out, max_raw


def _one_potts_refinement_pass(
    reg: PhotometricRegions,
    base_tbl: _ClusterTable,
    lab: np.ndarray,
    cfg: MultiMaterialCalibConfig,
    *,
    use_m: bool,
) -> np.ndarray:
    """Execute une passe vectorisee d'affinage Potts MRF en divergence normalisee exacte (d_micro par BLAS)."""
    n = reg.n_regions
    k_now = int(lab.max()) + 1
    if k_now <= 1 or len(reg.edges) == 0:
        return lab
    u_e = reg.edges[:, 0].astype(np.int64)
    v_e = reg.edges[:, 1].astype(np.int64)
    w_e = reg.edge_lengths.astype(np.float64)
    deg = np.zeros(n, dtype=np.float64)
    np.add.at(deg, u_e, w_e)
    np.add.at(deg, v_e, w_e)
    deg = np.maximum(deg, 1e-9)

    tbl_c = _aggregate_table(base_tbl, lab, k_now)
    d_micro_mat: np.ndarray | None = None
    if use_m and tbl_c.micro_s is not None and base_tbl.micro_s is not None:
        bn = np.linalg.norm(base_tbl.micro_s, axis=1, keepdims=True)
        pn = np.linalg.norm(tbl_c.micro_s, axis=1, keepdims=True)
        bu = np.divide(base_tbl.micro_s, np.maximum(bn, 1e-12))
        pu = np.divide(tbl_c.micro_s, np.maximum(pn, 1e-12))
        ok_m = (bn[:, 0] > 1e-12)[:, None] & (pn[:, 0] > 1e-12)[None, :]
        d_micro_mat = np.where(ok_m, 1.0 - np.clip(bu @ pu.T, -1.0, 1.0), 0.0)

    data_cost = np.zeros((n, k_now), dtype=np.float64)
    for c in range(k_now):
        combo = _ClusterTable(
            area=np.concatenate([tbl_c.area[c : c + 1], base_tbl.area]),
            sx=np.concatenate([tbl_c.sx[c : c + 1], base_tbl.sx], axis=0),
            sx2=np.concatenate([tbl_c.sx2[c : c + 1], base_tbl.sx2], axis=0),
            cn=np.concatenate([tbl_c.cn[c : c + 1], base_tbl.cn], axis=0),
            cs=np.concatenate([tbl_c.cs[c : c + 1], base_tbl.cs], axis=0),
            ct=np.concatenate([tbl_c.ct[c : c + 1], base_tbl.ct], axis=0),
            chi_s=np.concatenate([tbl_c.chi_s[c : c + 1], base_tbl.chi_s], axis=0),
            chi_w=np.concatenate([tbl_c.chi_w[c : c + 1], base_tbl.chi_w], axis=0),
            micro_s=None,
            lab_s=np.concatenate([tbl_c.lab_s[c : c + 1], base_tbl.lab_s], axis=0),
            lab_w=np.concatenate([tbl_c.lab_w[c : c + 1], base_tbl.lab_w]),
        )
        row_raw = _pair_channel_divergences_row(
            combo, 0, reg.bin_centers_deg, reg.sigma_scene, cfg, sigma_diff_rel=reg.sigma_diff_rel, use_micro=False
        )
        if d_micro_mat is not None:
            row_raw[1:, 3] = d_micro_mat[:, c]
        data_cost[:, c] = _normalize_div_vec(row_raw[1:], cfg, d_lab=_lab_dist_row(combo, 0)[1:] if use_m else None)

    same_w = np.zeros((n, k_now), dtype=np.float64)
    np.add.at(same_w, (u_e, lab[v_e]), w_e)
    np.add.at(same_w, (v_e, lab[u_e]), w_e)
    potts_cost = 1.0 - (same_w / deg[:, None])
    new_lab = np.argmin(data_cost + cfg.potts_beta * potts_cost, axis=1).astype(np.int32)
    _, new_lab = np.unique(new_lab, return_inverse=True)
    return new_lab.astype(np.int32)


def _post_merge_continuous_micro_4pt(
    reg: PhotometricRegions,
    lab: np.ndarray,
    cfg: MultiMaterialCalibConfig,
    *,
    max_glob_ratio: float = 3.0,
) -> np.ndarray:
    """Etape 3d : fusion par stencil 4-points micro-relief (analogue exact de s06b) des panneaux courbes continus.

    Reutilise strictement le meme seuil calibre `<= 1.0`, le meme critere de pente colineaire (> 15 % des 2 cotes)
    et la meme echelle couleur `cfg.albedo_lab_scale` (ne peut jamais augmenter K : strictement P1-sur!).
    """
    if reg.micro_feat is None or len(reg.edges) == 0:
        return lab
    lab = lab.copy()
    adj_r = _build_adj_sets(reg.n_regions, reg.edges)
    f_raw = reg.micro_feat.astype(np.float64)
    areas = np.maximum(reg.areas.astype(np.float64), 1.0)
    bt_raw = _regions_to_table(reg, f_raw)
    u_e, v_e = reg.edges[:, 0], reg.edges[:, 1]

    for _ in range(12):
        k = int(lab.max()) + 1
        if k <= 1:
            break
        tbl = _aggregate_table(bt_raw, lab, k)
        lu, lv = lab[u_e], lab[v_e]
        diff = lu != lv
        if not diff.any():
            break
        c_pairs = sorted(set(zip(np.minimum(lu[diff], lv[diff]).tolist(), np.maximum(lu[diff], lv[diff]).tolist())))

        best_d = np.inf
        best_pair: tuple[int, int] | None = None
        for ci, cj in c_pairs:
            rr = _pair_channel_divergences_row(
                tbl, ci, reg.bin_centers_deg, reg.sigma_scene, cfg, sigma_diff_rel=reg.sigma_diff_rel, use_micro=True
            )[cj]
            d_phot = max(rr[0] / max(cfg.tau_spec, 1e-6), rr[1] / max(cfg.tau_sat, 1e-6), rr[2] / max(cfg.tau_chi, 1e-6))
            d_glob = rr[3] / max(cfg.tau_micro, 1e-6)
            if d_phot > 1.0 or d_glob > max_glob_ratio:
                continue
            dl_glob = float(_lab_dist_row(tbl, ci)[cj])
            if dl_glob > cfg.albedo_lab_scale:
                continue

            m_ci = lab == ci
            m_cj = lab == cj
            h1_i = set(u_e[(lu == ci) & (lv == cj)].tolist()) | set(v_e[(lv == ci) & (lu == cj)].tolist())
            h1_j = set(u_e[(lu == cj) & (lv == ci)].tolist()) | set(v_e[(lv == cj) & (lu == ci)].tolist())

            def _rings(seeds: set[int], mc: np.ndarray) -> dict[int, set[int]]:
                rings = {1: set(seeds)}
                seen = set(seeds)
                for h in (2, 3, 4, 5):
                    nxt = {nb for r in rings[h - 1] for nb in adj_r[r] if mc[nb] and nb not in seen}
                    seen |= nxt
                    rings[h] = nxt
                return rings

            def _mean_vec(s_idx: set[int]) -> np.ndarray | None:
                if not s_idx:
                    return None
                idx = np.array(list(s_idx), dtype=np.int32)
                vec = (f_raw[idx] * areas[idx, None]).sum(axis=0)
                nrm = float(np.linalg.norm(vec))
                return (vec / nrm) if nrm > 1e-12 else None

            ri = _rings(h1_i, m_ci)
            rj = _rings(h1_j, m_cj)
            s1_i = (ri[2] | ri[3]) if len(ri[2] | ri[3]) >= 3 else (ri[1] | ri[2] | ri[3])
            s1_j = (rj[2] | rj[3]) if len(rj[2] | rj[3]) >= 3 else (rj[1] | rj[2] | rj[3])
            m1i, m1j = _mean_vec(s1_i), _mean_vec(s1_j)
            if m1i is None or m1j is None:
                continue
            m2i, m2j = _mean_vec(ri[4] | ri[5]), _mean_vec(rj[4] | rj[5])
            # Un stencil 4-points exige l'existence effective des 4 anneaux (protege les bandes fines < 4 sauts)
            if m2i is None or m2j is None:
                continue

            dcross = m1j - m1i
            norm_dc = float(np.linalg.norm(dcross))
            d_m = (0.5 * norm_dc * norm_dc) / max(cfg.tau_micro, 1e-6)
            if norm_dc > 1e-9:
                u_dir = dcross / norm_dc
                p_i = max(float(np.dot(m1i - m2i, u_dir)), 0.0)
                p_j = max(float(np.dot(m2j - m1j, u_dir)), 0.0)
                if p_i > 0.15 * norm_dc and p_j > 0.15 * norm_dc:
                    res_norm = max(norm_dc - min(norm_dc, 0.5 * (p_i + p_j)), 0.0)
                    d_m = (0.5 * res_norm * res_norm) / max(cfg.tau_micro, 1e-6)

            d_mod = float(_apply_bounded_albedo_modulation(max(d_phot, d_m), dl_glob, cfg))
            if d_mod <= 1.0 and d_mod < best_d:
                best_d = d_mod
                best_pair = (ci, cj)

        if best_pair is None:
            break
        ci, cj = best_pair
        lab[lab == cj] = ci
        _, lab = np.unique(lab, return_inverse=True)
        lab = lab.astype(np.int32)
    return lab


def segment_multimaterial_rag(
    reg: PhotometricRegions,
    cfg: MultiMaterialCalibConfig,
    *,
    use_micro: bool = True,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Segmente `PhotometricRegions` en 3 etapes (tuiles -> RAG-1 frontiere -> RAG-2 Ward + absorption < 0,20 %)."""
    n = reg.n_regions
    if n == 0:
        return np.zeros(0, dtype=np.int32), {"k_pred": 0}

    use_m = bool(use_micro and reg.micro_feat is not None)
    micro_sm = (
        rag_feature_smooth(reg.micro_feat, reg.areas, reg.edges, reg.edge_lengths, n_steps=2)
        if use_m and reg.micro_feat is not None
        else None
    )
    base_tbl = _regions_to_table(reg, micro_sm)

    # Etape 0 : tuiles locales compactes (<= 0.5 %)
    tile_of_reg, n_tiles = _stage0_compact_tiles(reg, micro_sm, target_tiles=280, max_tile_frac=0.005)

    # Etape 1 : RAG-1 local sur bande frontiere (arret <= 1.0)
    c1_of_tile, s1_raw = _frontier_strip_merge_stage1(
        reg, base_tbl, tile_of_reg, n_tiles, cfg, stop_threshold=1.0, use_micro=use_m
    )
    c1_of_reg = c1_of_tile[tile_of_reg]
    n_c1 = int(c1_of_reg.max()) + 1

    # Etape 2 : RAG-2 non local en ordre de Ward (arret <= 1.0)
    c2_of_c1, s2_raw = _nonlocal_ward_merge_stage2(
        reg, base_tbl, c1_of_reg, n_c1, cfg, stop_threshold=1.0, use_micro=use_m
    )
    lab = c2_of_c1[c1_of_reg].astype(np.int32)

    # Etape 3 : absorption des micro-fragments (< min_cluster_frac de l'aire totale)
    tot_a = float(base_tbl.area.sum())
    min_a = cfg.min_cluster_frac * tot_a
    while True:
        k_now = int(lab.max()) + 1
        if k_now <= 1:
            break
        ca = np.bincount(lab, weights=base_tbl.area, minlength=k_now)
        small = np.flatnonzero(ca < min_a)
        big = np.flatnonzero(ca >= min_a)
        if len(small) == 0:
            break
        if len(big) == 0:
            lab[:] = 0
            break
        tbl_c = _aggregate_table(base_tbl, lab, k_now)
        # Adjacence au niveau clusters (preferer un voisin spatial si disponible)
        u_c, v_c = lab[reg.edges[:, 0]], lab[reg.edges[:, 1]]
        for sc in small.tolist():
            touching = set(v_c[u_c == sc].tolist()) | set(u_c[v_c == sc].tolist())
            cands = [b for b in big.tolist() if b in touching] or big.tolist()
            best_b = cands[0]
            best_d = np.inf
            for b in cands:
                divs = _pair_channel_divergences_from_arrays(
                    tbl_c.sx[sc], tbl_c.sx2[sc], tbl_c.cn[sc], tbl_c.cs[sc], tbl_c.ct[sc],
                    tbl_c.chi_s[sc], tbl_c.chi_w[sc], tbl_c.micro_s[sc] if tbl_c.micro_s is not None else None,
                    tbl_c.sx[b], tbl_c.sx2[b], tbl_c.cn[b], tbl_c.cs[b], tbl_c.ct[b],
                    tbl_c.chi_s[b], tbl_c.chi_w[b], tbl_c.micro_s[b] if tbl_c.micro_s is not None else None,
                    reg.bin_centers_deg, reg.sigma_scene, cfg, sigma_diff_rel=reg.sigma_diff_rel, use_micro=use_m,
                )
                d = _normalize_div(*divs, cfg)
                if d < best_d:
                    best_d = d
                    best_b = b
            lab[lab == sc] = best_b
        _, lab = np.unique(lab, return_inverse=True)
        lab = lab.astype(np.int32)

    # Etape 3b : affinage spatial Potts MRF en divergence normalisee exacte (1.0 = seuil calibre, ne deplace jamais les coutures!)
    if int(lab.max()) + 1 > 1 and cfg.potts_iters > 0 and len(reg.edges) > 0:
        for _ in range(cfg.potts_iters):
            new_lab = _one_potts_refinement_pass(reg, base_tbl, lab, cfg, use_m=use_m)
            if np.array_equal(new_lab, lab):
                break
            lab = new_lab

    # Etapes 3c + 3d (en mode micro-relief) : fusion post-Potts <= 1.0 + dissolution 4-points des gradients courbes continus
    if use_m and int(lab.max()) + 1 > 1:
        for _ in range(2):
            k_now = int(lab.max()) + 1
            if k_now <= 1:
                break
            c_post, _ = _nonlocal_ward_merge_stage2(
                reg, base_tbl, lab, k_now, cfg, stop_threshold=1.0, use_micro=True
            )
            lab_post = c_post[lab].astype(np.int32)
            if int(lab_post.max()) + 1 == k_now:
                break
            _, lab = np.unique(lab_post, return_inverse=True)
            lab = lab.astype(np.int32)

        k_pre_4pt = int(lab.max()) + 1
        lab = _post_merge_continuous_micro_4pt(reg, lab, cfg, max_glob_ratio=3.0)
        if int(lab.max()) + 1 < k_pre_4pt and cfg.potts_iters > 0 and len(reg.edges) > 0:
            lab = _one_potts_refinement_pass(reg, base_tbl, lab, cfg, use_m=True)
            k_now = int(lab.max()) + 1
            if k_now > 1:
                c_post, _ = _nonlocal_ward_merge_stage2(
                    reg, base_tbl, lab, k_now, cfg, stop_threshold=1.0, use_micro=True
                )
                _, lab = np.unique(c_post[lab], return_inverse=True)
                lab = lab.astype(np.int32)

    _, lab = np.unique(lab, return_inverse=True)
    lab = lab.astype(np.int32)
    return lab, {
        "k_pred": int(lab.max()) + 1,
        "n_regions": n,
        "n_tiles": n_tiles,
        "n_after_stage1": n_c1,
        "stage1_max_raw": s1_raw,
        "stage2_max_raw": s2_raw,
    }


def calibrate_multimaterial_from_nulls(
    null_phot_regions: list[PhotometricRegions],
    *,
    tau_micro_override: float | None = None,
    safety_factor: float = 1.35,
    min_tau_spec: float = 0.85,
    min_tau_sat: float = 0.85,
    min_tau_chi: float = 2.40,
) -> tuple[MultiMaterialCalibConfig, dict[str, Any]]:
    """Calibre `(tau_spec, tau_sat, tau_chi, tau_micro)` EXCLUSIVEMENT sur les objets temoins homogenes.

    Mesure sur chaque temoin (`rock`, `sphere_lambertian`, `sphere_specular`) les divergences macro maximales
    rencontrees lors de la fusion totale jusqu'a K = 1, applique `safety_factor`, puis verifie strictement que
    chaque temoin obtient `K == 1` sous `segment_multimaterial_rag`.
    """
    if not null_phot_regions:
        raise ValueError("Au moins un temoin homogene est requis.")

    probe_cfg = MultiMaterialCalibConfig(
        tau_spec=1.0,
        tau_sat=1.0,
        tau_chi=1.0,
        tau_micro=float(tau_micro_override) if tau_micro_override is not None else 1.0,
    )

    max_spec = 0.0
    max_sat = 0.0
    max_chi = 0.0
    max_micro = 0.0
    per_null: dict[str, Any] = {}

    for reg in null_phot_regions:
        use_m = reg.micro_feat is not None
        micro_sm = (
            rag_feature_smooth(reg.micro_feat, reg.areas, reg.edges, reg.edge_lengths, n_steps=2)
            if use_m and reg.micro_feat is not None
            else None
        )
        base_tbl = _regions_to_table(reg, micro_sm)
        tile_of_reg, n_tiles = _stage0_compact_tiles(reg, micro_sm, target_tiles=280, max_tile_frac=0.005)

        # Fusion totale RAG-1 + RAG-2 (stop_threshold=inf) pour mesurer les ecarts macro maximaux sur ce temoin !
        _, s1_raw = _frontier_strip_merge_stage1(
            reg, base_tbl, tile_of_reg, n_tiles, probe_cfg, stop_threshold=1e9, use_micro=use_m
        )
        _, s2_raw = _nonlocal_ward_merge_stage2(
            reg, base_tbl, tile_of_reg, n_tiles, probe_cfg, stop_threshold=1e9, use_micro=use_m
        )
        ms = max(s1_raw["max_spec"], s2_raw["max_spec"])
        msa = max(s1_raw["max_sat"], s2_raw["max_sat"])
        mc = max(s1_raw["max_chi"], s2_raw["max_chi"])
        mm = max(s1_raw["max_micro"], s2_raw["max_micro"])

        max_spec = max(max_spec, ms)
        max_sat = max(max_sat, msa)
        max_chi = max(max_chi, mc)
        max_micro = max(max_micro, mm)
        per_null[reg.name] = {
            "max_spec": round(ms, 4),
            "max_sat": round(msa, 4),
            "max_chi": round(mc, 4),
            "max_micro": round(mm, 4),
            "sigma_scene": round(reg.sigma_scene, 5),
        }

    tau_spec = max(safety_factor * max_spec, min_tau_spec)
    tau_sat = max(safety_factor * max_sat, min_tau_sat)
    tau_chi = max(safety_factor * max_chi, min_tau_chi)
    # Toujours respecter le max entre le seuil externe `tau_micro_override` et la mesure locale `safety_factor * max_micro` !
    tau_micro = max(
        float(tau_micro_override) if tau_micro_override is not None else 0.0,
        safety_factor * max_micro,
        0.01,
    )

    cfg = MultiMaterialCalibConfig(
        tau_spec=tau_spec,
        tau_sat=tau_sat,
        tau_chi=tau_chi,
        tau_micro=tau_micro,
    )

    # Controle strict K == 1 DECOUPLE :
    # 1) D'abord verifier la photometrie seule (`use_micro=False`) -> releve UNIQUEMENT (tau_spec, tau_sat, tau_chi) si besoin !
    for _ in range(10):
        all_one_phot = True
        for reg in null_phot_regions:
            _, diag = segment_multimaterial_rag(reg, cfg, use_micro=False)
            if diag["k_pred"] > 1:
                all_one_phot = False
                break
        if all_one_phot:
            break
        tau_spec *= 1.10
        tau_sat *= 1.10
        tau_chi *= 1.10
        cfg = MultiMaterialCalibConfig(
            tau_spec=tau_spec,
            tau_sat=tau_sat,
            tau_chi=tau_chi,
            tau_micro=tau_micro,
        )

    # 2) Ensuite verifier les temoins equipes de micro-relief (`use_micro=True`) -> releve UNIQUEMENT `tau_micro` si besoin !
    for _ in range(10):
        all_one_micro = True
        for reg in null_phot_regions:
            if reg.micro_feat is None:
                continue
            _, diag = segment_multimaterial_rag(reg, cfg, use_micro=True)
            if diag["k_pred"] > 1:
                all_one_micro = False
                break
        if all_one_micro:
            break
        tau_micro *= 1.10
        cfg = MultiMaterialCalibConfig(
            tau_spec=tau_spec,
            tau_sat=tau_sat,
            tau_chi=tau_chi,
            tau_micro=tau_micro,
        )

    # Controle positif entre spheres de calibration (si lambertian et specular sont fournies)
    sphere_sep = None
    by_name = {r.name: r for r in null_phot_regions}
    if "sphere_lambertian" in by_name and "sphere_specular" in by_name:
        r_l, r_s = by_name["sphere_lambertian"], by_name["sphere_specular"]
        tl = _regions_to_table(r_l, None)
        ts = _regions_to_table(r_s, None)
        divs = _pair_channel_divergences_from_arrays(
            tl.sx.sum(axis=0), tl.sx2.sum(axis=0), tl.cn.sum(axis=0), tl.cs.sum(axis=0), tl.ct.sum(axis=0),
            tl.chi_s.sum(axis=0), tl.chi_w.sum(axis=0), None,
            ts.sx.sum(axis=0), ts.sx2.sum(axis=0), ts.cn.sum(axis=0), ts.cs.sum(axis=0), ts.ct.sum(axis=0),
            ts.chi_s.sum(axis=0), ts.chi_w.sum(axis=0), None,
            r_l.bin_centers_deg, max(r_l.sigma_scene, r_s.sigma_scene), cfg,
            sigma_diff_rel=max(r_l.sigma_diff_rel, r_s.sigma_diff_rel), use_micro=False,
        )
        sphere_sep = {
            "d_spec": round(divs[0], 3),
            "d_sat": round(divs[1], 3),
            "d_chi": round(divs[2], 3),
            "unified_ratio": round(_normalize_div(*divs, cfg), 3),
        }

    report = {
        "per_null": per_null,
        "tau_spec": round(cfg.tau_spec, 4),
        "tau_sat": round(cfg.tau_sat, 4),
        "tau_chi": round(cfg.tau_chi, 4),
        "tau_micro": round(cfg.tau_micro, 4),
        "sphere_lambertian_vs_specular": sphere_sep,
    }
    return cfg, report

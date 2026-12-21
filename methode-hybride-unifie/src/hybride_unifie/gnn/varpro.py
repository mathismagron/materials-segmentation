# Provenance : vendore en autonomie depuis `methode/reseau-regions` (commit ac55f86 sur base V4.5 7994485, audit PASS).
# Import interne reecrit vers `hybride_unifie.gnn`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Divergence physique analytique VarPro / Student-t4 (pour l'ablation pur neuronal contre hybride neuronal+VarPro).

Ne lit jamais l'albedo diffus ni `verite/`. P8 strict : aucune constante de nombre de LED.
"""

from __future__ import annotations

import math
import numpy as np

from hybride_unifie.gnn.types import DonneesRegions

PLANCHER_ABS = 0.25
PLANCHER_REL_ETROIT = 0.15
PLANCHER_REL_LARGE = 0.05
SEUIL_ETROIT_DEG = 16.0
PLANCHER_SAT = 0.03
PLANCHER_CHI = 0.04


def estimer_surdispersion_scene(donnees: DonneesRegions) -> tuple[np.ndarray, float]:
    """Estime la surdispersion additive `lam[b]` par tranche a partir des paires intra-plis (plis 0 vs 1)."""
    ex = np.asarray(donnees.exces_rvb, dtype=np.float64)  # [R, 2, B, 3]
    w = np.asarray(donnees.poids_ang, dtype=np.float64)  # [R, 2, B]
    n_b = donnees.n_tranches
    lam = np.full(n_b, PLANCHER_ABS, dtype=np.float64)
    for b in range(n_b):
        ok = np.isfinite(ex[:, 0, b]).all(-1) & np.isfinite(ex[:, 1, b]).all(-1) & (w[:, 0, b] > 0) & (w[:, 1, b] > 0)
        if ok.sum() < 10:
            continue
        diff2 = ((ex[ok, 0, b] - ex[ok, 1, b]) ** 2).mean(axis=-1)
        var_stat = 1.0 / w[ok, 0, b] + 1.0 / w[ok, 1, b]
        # Estimation robuste de la surdispersion sur la moitie calme
        q50 = float(np.median(diff2))
        lam[b] = max(PLANCHER_ABS, q50 - float(np.median(var_stat)))

    chi = np.asarray(donnees.chi_spec, dtype=np.float64)  # [R, 2, 2]
    pchi = np.asarray(donnees.poids_chi, dtype=np.float64)  # [R, 2]
    ok_c = np.isfinite(chi[:, 0]).all(-1) & np.isfinite(chi[:, 1]).all(-1) & (pchi[:, 0] > 4.0) & (pchi[:, 1] > 4.0)
    if ok_c.sum() >= 10:
        dc2 = ((chi[ok_c, 0] - chi[ok_c, 1]) ** 2).mean(axis=-1)
        s2_chi = max(PLANCHER_CHI**2, 0.5 * float(np.median(dc2)))
    else:
        s2_chi = PLANCHER_CHI**2
    return lam, s2_chi


def divergence_varpro_paires(
    donnees: DonneesRegions,
    u: np.ndarray,
    v: np.ndarray,
    lam: np.ndarray | None = None,
    s2_chi: float | None = None,
) -> np.ndarray:
    """Divergence physique sans albedo entre paires de regions `(u, v)` : angulaire Student-t4 + saturation + Q14 + relief."""
    u = np.asarray(u, dtype=np.int64)
    v = np.asarray(v, dtype=np.int64)
    if len(u) == 0:
        return np.zeros(0, dtype=np.float64)
    if lam is None or s2_chi is None:
        lam, s2_chi = estimer_surdispersion_scene(donnees)

    ex = np.asarray(donnees.exces_rvb, dtype=np.float64)  # [R, 2, B, 3]
    w = np.asarray(donnees.poids_ang, dtype=np.float64)  # [R, 2, B]
    ts = np.asarray(donnees.taux_sature, dtype=np.float64)  # [R, 2, B]
    ct = np.asarray(donnees.compte_ang, dtype=np.float64) + np.asarray(donnees.compte_sature, dtype=np.float64)
    centres = np.asarray(donnees.tranches_centres_deg, dtype=np.float64)
    etroit = centres < SEUIL_ETROIT_DEG
    rel = np.where(etroit, PLANCHER_REL_ETROIT, PLANCHER_REL_LARGE)

    # Moyenne ponderee sur les 2 plis pour chaque region
    w_tot = np.maximum(w.sum(axis=1), 0.0)  # [R, B]
    ex_0 = np.nan_to_num(ex, nan=0.0)
    mu = np.divide((ex_0 * w[..., None]).sum(axis=1), np.maximum(w_tot, 1e-12)[..., None])  # [R, B, 3]
    ok_r = w_tot > 0

    # Terme angulaire croise robuste (Student-t4 sur tranches mutuellement observees)
    comm = ok_r[u] & ok_r[v]  # [E, B]
    diff2 = ((mu[u] - mu[v]) ** 2).mean(axis=-1)  # [E, B]
    amp2 = 0.5 * ((mu[u] ** 2).mean(axis=-1) + (mu[v] ** 2).mean(axis=-1))
    var_e = (
        np.divide(1.0, np.maximum(w_tot[u], 1e-12))
        + np.divide(1.0, np.maximum(w_tot[v], 1e-12))
        + lam[None, :]
        + (rel[None, :] ** 2) * amp2
    )
    z2 = np.where(comm, diff2 / np.maximum(var_e, 1e-12), 0.0)
    # Perte Student-t4 (nu = 4) bornee contre un seul bin aberrant
    st4 = 2.5 * np.log1p(z2 / 4.0)
    n_comm = comm.sum(axis=1)
    d_ang = np.divide(st4.sum(axis=1), np.maximum(n_comm, 1), out=np.zeros(len(u)), where=n_comm > 0)

    # Terme saturation dans les tranches etroites (metaux / miroirs)
    ct_sum = ct.sum(axis=1)  # [R, B]
    ts_mean = np.divide((ts * ct).sum(axis=1), np.maximum(ct_sum, 1.0))  # [R, B]
    ok_s = (ct_sum[u][:, etroit] > 0) & (ct_sum[v][:, etroit] > 0)
    ds = np.abs(ts_mean[u][:, etroit] - ts_mean[v][:, etroit])
    p_bar = 0.5 * (ts_mean[u][:, etroit] + ts_mean[v][:, etroit])
    v_s = p_bar * (1.0 - p_bar) * (
        1.0 / np.maximum(ct_sum[u][:, etroit], 1.0) + 1.0 / np.maximum(ct_sum[v][:, etroit], 1.0)
    ) + PLANCHER_SAT**2
    zs2 = np.where(ok_s, (ds**2) / np.maximum(v_s, 1e-12), 0.0)
    n_s = ok_s.sum(axis=1)
    d_sat = np.divide((2.0 * np.log1p(zs2 / 4.0)).sum(axis=1), np.maximum(n_s, 1), out=np.zeros(len(u)), where=n_s > 0)

    # Terme chromaticite speculaire Q14 (annule exactement la teinte LED globale)
    chi = np.asarray(donnees.chi_spec, dtype=np.float64)
    pchi = np.asarray(donnees.poids_chi, dtype=np.float64)
    pchi_sum = pchi.sum(axis=1)
    chi_0 = np.nan_to_num(chi, nan=0.0)
    chi_m = np.divide((chi_0 * pchi[..., None]).sum(axis=1), np.maximum(pchi_sum, 1e-12)[:, None])
    ok_chi = (pchi_sum[u] > 4.0) & (pchi_sum[v] > 4.0)
    dchi2 = ((chi_m[u] - chi_m[v]) ** 2).sum(axis=-1)
    v_chi = 2.0 * s2_chi + 1.0 / np.maximum(pchi_sum[u], 1.0) + 1.0 / np.maximum(pchi_sum[v], 1.0)
    d_chi = np.where(ok_chi, 2.5 * np.log1p(dchi2 / (4.0 * np.maximum(v_chi, 1e-12))), 0.0)

    # Terme micro-relief Q15 si present
    d_rel = np.zeros(len(u), dtype=np.float64)
    if donnees.micro_relief is not None:
        mr = np.asarray(donnees.micro_relief, dtype=np.float64)
        ok_m = np.isfinite(mr[u]).all(axis=1) & np.isfinite(mr[v]).all(axis=1)
        if ok_m.any():
            med = np.nanmedian(mr, axis=0)
            mad = 1.4826 * np.nanmedian(np.abs(mr - med), axis=0)
            sc = np.maximum(mad, 0.05)
            dm2 = (((mr[u] - mr[v]) / sc[None, :]) ** 2).mean(axis=1)
            d_rel = np.where(ok_m, 2.0 * np.log1p(dm2 / 4.0), 0.0)

    return d_ang + 1.2 * d_sat + 1.5 * d_chi + 0.8 * d_rel

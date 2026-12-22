"""Representation physique unifiee E002 : exces speculaire en tranches theta_h, Q14 et micro-relief 2,5D.

100 % CPU, 0 reseau neuronal, 0 VFM, 100 % P8 (zero constante liee au nombre ou a la
position des LED, tout est exprime en angles physiques theta_h, theta_d, n.l, n.v et cycles/mm).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage

from spectral_physique.types import DescripteursRegions, ResultatDecoupage

# Tranches physiques non parametriques en theta_h (degres, B = 8 bins, 100 % P8)
EDGES_THETA_H_DEG: tuple[float, ...] = (0.0, 2.0, 4.0, 7.0, 11.0, 16.0, 22.0, 29.0, 37.0)
CENTRES_THETA_H_DEG: tuple[float, ...] = tuple(
    0.5 * (EDGES_THETA_H_DEG[i] + EDGES_THETA_H_DEG[i + 1]) for i in range(len(EDGES_THETA_H_DEG) - 1)
)
BIN_W: tuple[float, ...] = (2.8, 2.5, 2.2, 1.8, 1.4, 1.0, 0.5, 0.25)
N_BINS_THETA_H: int = len(BIN_W)

# Bandes radiales physiques en cycles/mm pour le micro-relief 2,5D
BANDES_CYCLES_MM_DEFAUT: tuple[tuple[float, float], ...] = (
    (0.15, 0.35),
    (0.35, 0.80),
    (0.80, 1.80),
    (1.80, 4.00),
)

# Seuils physiques E002 (independants de la scene et du dispositif)
NL_MIN_E002: float = 0.22
NV_MIN_E002: float = 0.22
COS_TD_MIN_E002: float = 0.45
THETA_H_DIFF_DEG: float = 25.0
SEUIL_SAT_PROFIL: float = 0.90
SEUIL_SAT_Q14: float = 0.80
EXC_CAP: float = 1.0
KNEE_SCALE: float = 0.015
Q14_EXC_MIN: float = 0.055
Q14_EXC_MAX: float = 0.75
Q14_DIFF_RATIO: float = 1.80
Q14_SAT_FRAC_MAX: float = 0.001
Q14_COH_PX_RATIO: float = 1.30
Q14_MIN_LEDS: int = 3
CHROMA_DEADZONE: float = 0.45
DG_CREASE_THRESH: float = 0.12
DG_CREASE_MAX_THRESH: float = 0.22
DG_SMOOTH_EDGE: float = 0.073
NV_RIM_MIN: float = 0.28
CAV_RIM_MAX: float = 0.50
TINT_EXC_MIN: float = 0.08
TINT_MIN_SAMPLES: int = 25
TINT_MAX_RESERVOIR: int = 20_000
CHUNK_RELIEF_PX: int = 50_000


@dataclass
class ObservationVue:
    """Entrees physiques d'une vue multi-eclairages pour l'extraction de descripteurs."""

    images: np.ndarray  # (L, H, W, 3) float32 lineaire apres soustraction image noire
    masque: np.ndarray  # (H, W) bool
    normales: np.ndarray  # (H, W, 3) float32 unitaires dans le repere camera
    positions_3d: np.ndarray  # (H, W, 3) float32 en mm dans le repere camera
    dirs_led: np.ndarray  # (L, H, W, 3) ou (L, 3) float32 unitaires surface -> LED
    dirs_vue: np.ndarray  # (H, W, 3) ou (3,) float32 unitaires surface -> camera
    irradiances: np.ndarray | None = None  # (L, H, W) ou (L,) float32
    visibilite: np.ndarray | None = None  # (L, H, W) bool (ombres propres/portees)
    valides_led: np.ndarray | None = None  # (L,) bool (exclusions mvps_led_exclusions.json)
    echelle_mm_par_px: np.ndarray | float | None = None  # mm/pixel
    pose_id: int | str = 0
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConfigDescripteurs:
    """Parametres physiques de l'extraction de descripteurs E002."""

    bandes_cycles_mm: tuple[tuple[float, float], ...] = BANDES_CYCLES_MM_DEFAUT
    edges_theta_h_deg: tuple[float, ...] = EDGES_THETA_H_DEG
    bin_w: tuple[float, ...] = BIN_W
    nl_min: float = NL_MIN_E002
    nv_min: float = NV_MIN_E002
    cos_td_min: float = COS_TD_MIN_E002
    theta_h_diff_deg: float = THETA_H_DIFF_DEG
    seuil_saturation: float = SEUIL_SAT_PROFIL
    seuil_sat_q14: float = SEUIL_SAT_Q14
    exc_cap: float = EXC_CAP
    knee_scale: float = KNEE_SCALE
    chroma_deadzone: float = CHROMA_DEADZONE
    c_illum_rig: tuple[float, float, float] = (1.0, 1.0, 1.0)
    c_scale_rig: float = 1.0
    echelle_f0: float = 1.0
    plancher_bruit_spec: float = 0.004
    plancher_bruit_relief: float = 0.012
    plancher_bandes_relief: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0)


@dataclass
class AccumulateurDescripteurs:
    """Accumulateurs de statistiques suffisantes E002 pour streaming multi-vues (faible RAM)."""

    n_regions: int
    cfg: ConfigDescripteurs
    # Profil d'exces speculaire compresse par genou capteur g_lum (R, B)
    cnt: np.ndarray  # (R, B) int64
    s1: np.ndarray  # (R, B) float64
    s2: np.ndarray  # (R, B) float64
    # Chromaticite speculaire Q14 (R, 3) et garde multi-LED
    ccnt: np.ndarray  # (R,) int64
    cs1: np.ndarray  # (R, 3) float64
    cs2: np.ndarray  # (R, 3) float64
    c_sat_cnt: np.ndarray  # (R,) int64
    c_tot_b6: np.ndarray  # (R,) int64
    c_led_sets: list[set[int]]
    # Estimation illuminant de scene `S_3`-equivariante (mediane des reflets brillants non satures)
    illum_sum: np.ndarray  # (3,) float64
    illum_cnt: int
    tint_samples: list[np.ndarray]
    # Micro-relief 2,5D O(2) sans albedo
    acc_relief_sum: np.ndarray  # (R, D_rel) float64
    acc_relief_e_sum: np.ndarray  # (R,) float64
    acc_relief_w: np.ndarray  # (R,) float64
    # Fiabilite / ombres / cavites / couronne rasante / echelle radiometrique
    acc_px_count: np.ndarray  # (R,) int64
    acc_occ_sum: np.ndarray  # (R,) float64
    acc_graz_sum: np.ndarray  # (R,) float64
    acc_nv_sum: np.ndarray  # (R,) float64
    acc_rho_raw_sum: np.ndarray  # (R,) float64
    acc_rho_raw_cnt: np.ndarray  # (R,) int64
    acc_spec_rms_sum: np.ndarray  # (R,) float64
    acc_spec_rms_cnt: np.ndarray  # (R,) int64
    # Geometrie / plis issus du decoupage
    mean_dg: np.ndarray  # (R,) float32
    max_dg: np.ndarray  # (R,) float32
    dg_edges: np.ndarray  # (E,) float32
    surf_comp: np.ndarray  # (R,) int32
    n_vues: int = 0


def _normaliser_vecteurs(v: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    out = np.zeros_like(v, dtype=np.float64)
    np.divide(v, np.maximum(n, eps), out=out, where=n > eps)
    return out


def _estimer_echelle_mm_par_px(positions_3d: np.ndarray, masque: np.ndarray) -> float:
    """Estime l'echelle spatiale mediane (mm/pixel) depuis les positions 3D voisines."""
    p = np.asarray(positions_3d, dtype=np.float64)
    dists: list[np.ndarray] = []
    mx = masque[:, 1:] & masque[:, :-1]
    if mx.any():
        dx = np.linalg.norm(p[:, 1:] - p[:, :-1], axis=-1)[mx]
        dx = dx[np.isfinite(dx) & (dx > 1e-6)]
        if dx.size:
            dists.append(dx)
    my = masque[1:, :] & masque[:-1, :]
    if my.any():
        dy = np.linalg.norm(p[1:, :] - p[:-1, :], axis=-1)[my]
        dy = dy[np.isfinite(dy) & (dy > 1e-6)]
        if dy.size:
            dists.append(dy)
    if not dists:
        return 1.0
    med = float(np.median(np.concatenate(dists)))
    return med if np.isfinite(med) and med > 1e-6 else 1.0


def _calculer_geometrie_plis(decoupage: ResultatDecoupage) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Calcule (mean_dg, max_dg, dg_edges, surf_comp) depuis les normales 3D et le RAG du decoupage."""
    R = int(decoupage.n_regions)
    aretes = np.asarray(decoupage.aretes, dtype=np.int32)
    longueurs = np.maximum(np.asarray(decoupage.longueurs_frontiere, dtype=np.float64), 1.0)
    norm_r = _normaliser_vecteurs(np.asarray(decoupage.normales_3d, dtype=np.float64))

    if aretes.shape[0] == 0 or R == 0:
        return (
            np.zeros(R, dtype=np.float32),
            np.zeros(R, dtype=np.float32),
            np.zeros(0, dtype=np.float32),
            np.arange(R, dtype=np.int32),
        )

    i = aretes[:, 0]
    j = aretes[:, 1]
    dots = np.clip(np.sum(norm_r[i] * norm_r[j], axis=-1), -1.0, 1.0)
    dg_edges = np.clip(1.0 - dots, 0.0, 2.0)

    num = np.zeros(R, dtype=np.float64)
    den = np.zeros(R, dtype=np.float64)
    max_dg = np.zeros(R, dtype=np.float64)
    np.add.at(num, i, longueurs * dg_edges)
    np.add.at(num, j, longueurs * dg_edges)
    np.add.at(den, i, longueurs)
    np.add.at(den, j, longueurs)
    np.maximum.at(max_dg, i, dg_edges)
    np.maximum.at(max_dg, j, dg_edges)
    mean_dg = np.divide(num, np.maximum(den, 1e-12), out=np.zeros(R, dtype=np.float64), where=den > 0.0)

    # Composantes connexes lisses `surf_comp` (dg < DG_SMOOTH_EDGE)
    parent = list(range(R))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    smooth_idx = np.nonzero(dg_edges < DG_SMOOTH_EDGE)[0]
    for e in smooth_idx:
        ra = find(int(i[e]))
        rb = find(int(j[e]))
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    roots: dict[int, int] = {}
    surf_comp = np.empty(R, dtype=np.int32)
    nxt = 0
    for r in range(R):
        rt = find(r)
        if rt not in roots:
            roots[rt] = nxt
            nxt += 1
        surf_comp[r] = roots[rt]

    return mean_dg.astype(np.float32), max_dg.astype(np.float32), dg_edges.astype(np.float32), surf_comp


def _calculer_base_tangente(normales: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Construit une base orthonormee (t, b) locale orthogonale a chaque normale unitaire."""
    n = _normaliser_vecteurs(normales)
    ref = np.zeros_like(n)
    use_z = np.abs(n[..., 2]) < 0.9
    ref[use_z, 2] = 1.0
    ref[~use_z, 0] = 1.0
    t = _normaliser_vecteurs(np.cross(ref, n))
    b = _normaliser_vecteurs(np.cross(n, t))
    return t, b


def _estimer_micro_pentes_compact_chunked(
    rvb: np.ndarray,
    E: np.ndarray,
    l_dirs: np.ndarray,
    n_geo: np.ndarray,
    theta_h_deg: np.ndarray,
    ok_base: np.ndarray,
    masque_shape: tuple[int, int],
    hy: np.ndarray,
    hx: np.ndarray,
    theta_h_min_deg: float = THETA_H_DIFF_DEG,
    chunk_size: int = CHUNK_RELIEF_PX,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Micro-pentes tangentielles (p, q) sans albedo par chunks de 50k px (supporte s10/sneakers d4)."""
    H, W = masque_shape
    p_map = np.zeros((H, W), dtype=np.float32)
    q_map = np.zeros((H, W), dtype=np.float32)
    mask_diff = np.zeros((H, W), dtype=bool)
    K, L, _ = rvb.shape
    if K == 0 or L < 4:
        return p_map, q_map, mask_diff

    ridge = np.eye(3, dtype=np.float64)[None, :, :] * 1e-4

    for start in range(0, K, int(chunk_size)):
        end = min(start + int(chunk_size), K)
        Kc = end - start
        rvb_c = np.asarray(rvb[start:end], dtype=np.float64)
        E_c = np.maximum(np.asarray(E[start:end], dtype=np.float64), 1e-6)
        l_c = np.asarray(l_dirs[start:end], dtype=np.float64)
        n_v = _normaliser_vecteurs(np.asarray(n_geo[start:end], dtype=np.float64))
        t_v, b_v = _calculer_base_tangente(n_v)
        th_c = np.asarray(theta_h_deg[start:end], dtype=np.float64)
        ok_b = np.asarray(ok_base[start:end], dtype=bool)

        ok_hs = ok_b & (th_c >= theta_h_min_deg)
        use_hs = ok_hs.sum(axis=1) >= 4
        ok = np.where(use_hs[:, None], ok_hs, ok_b)

        lum = np.mean(np.maximum(rvb_c, 0.0), axis=-1)
        y_norm = lum / E_c
        nl = np.sum(l_c * n_v[:, None, :], axis=-1)
        tl = np.sum(l_c * t_v[:, None, :], axis=-1)
        bl = np.sum(l_c * b_v[:, None, :], axis=-1)

        A = np.stack([nl, tl, bl], axis=-1)
        w = ok.astype(np.float64)
        suff = w.sum(axis=1) >= 4.0
        sol = np.zeros((Kc, 3), dtype=np.float64)

        for it in range(2):
            Aw = A * w[:, :, None]
            ATA = np.einsum("kli,klj->kij", Aw, A) + ridge
            ATy = np.einsum("kli,kl->ki", Aw, y_norm)
            ok_sys = suff & (np.abs(np.linalg.det(ATA)) > 1e-12)
            if not ok_sys.any():
                break
            sol_it = np.zeros_like(sol)
            sol_it[ok_sys] = np.linalg.solve(ATA[ok_sys], ATy[ok_sys, :, None])[..., 0]
            sol = sol_it
            if it == 0 and suff.any():
                pred = np.einsum("kli,ki->kl", A, sol)
                resid = y_norm - pred
                med = np.zeros(Kc, dtype=np.float64)
                med[suff] = np.nanmedian(np.where(ok[suff], np.abs(resid[suff]), np.nan), axis=1)
                med = np.nan_to_num(med, nan=1e-3, posinf=1e-3, neginf=1e-3)
                scale = np.maximum(1.4826 * med[:, None], 1e-4)
                u = resid / scale
                hw = np.where(
                    u > 1.5,
                    1.0 / (1.0 + (u - 1.5) ** 2),
                    np.where(np.abs(u) <= 2.5, 1.0, 2.5 / np.maximum(np.abs(u), 1e-6)),
                )
                w = ok.astype(np.float64) * hw

        a_est = sol[:, 0]
        pred_f = np.einsum("kli,ki->kl", A, sol)
        res_f = np.where(ok, y_norm - pred_f, np.nan)
        rms_f = np.zeros(Kc, dtype=np.float64)
        if suff.any():
            rms_f[suff] = np.sqrt(np.nanmean(res_f[suff] ** 2, axis=1))
        rel_rms = rms_f / np.maximum(np.abs(a_est), 1e-4)
        val_a = suff & (a_est > 0.04) & (rel_rms < 0.14)

        p_vals = np.zeros(Kc, dtype=np.float32)
        q_vals = np.zeros(Kc, dtype=np.float32)
        p_vals[val_a] = np.clip(sol[val_a, 1] / a_est[val_a], -1.5, 1.5).astype(np.float32)
        q_vals[val_a] = np.clip(sol[val_a, 2] / a_est[val_a], -1.5, 1.5).astype(np.float32)

        hy_c = hy[start:end]
        hx_c = hx[start:end]
        p_map[hy_c, hx_c] = p_vals
        q_map[hy_c, hx_c] = q_vals
        mask_diff[hy_c, hx_c] = val_a

    # Passe-haut erodé 1 px pour supprimer la courbure macro sans halo aux frontieres
    m_core = ndimage.binary_erosion(mask_diff, iterations=1)
    w_low = (m_core if m_core.sum() >= 4 else mask_diff).astype(np.float64)
    denom_s = ndimage.gaussian_filter(w_low, sigma=3.0)
    ok_s = denom_s > 1e-5
    p_low = np.zeros((H, W), dtype=np.float64)
    q_low = np.zeros((H, W), dtype=np.float64)
    p_low[ok_s] = ndimage.gaussian_filter(p_map.astype(np.float64) * w_low, sigma=3.0)[ok_s] / denom_s[ok_s]
    q_low[ok_s] = ndimage.gaussian_filter(q_map.astype(np.float64) * w_low, sigma=3.0)[ok_s] / denom_s[ok_s]
    p_hp = np.where(mask_diff, p_map.astype(np.float64) - p_low, 0.0).astype(np.float32)
    q_hp = np.where(mask_diff, q_map.astype(np.float64) - q_low, 0.0).astype(np.float32)
    return p_hp, q_hp, mask_diff


def _extraire_relief_region(
    p_patch: np.ndarray,
    q_patch: np.ndarray,
    m_patch: np.ndarray,
    echelle_mm_px: float,
    bandes_cycles_mm: tuple[tuple[float, float], ...],
    plancher_bruit_relief: float,
    plancher_bandes: tuple[float, ...],
) -> tuple[np.ndarray, float]:
    """Descripteurs O(2)-invariants de micro-relief 2,5D (spectre radial cycles/mm + tenseur structure + FFT)."""
    n_bandes = len(bandes_cycles_mm)
    d_rel = n_bandes + 3
    feat = np.zeros(d_rel, dtype=np.float32)
    if int(m_patch.sum()) < 4:
        return feat, 0.0

    pv = p_patch[m_patch].astype(np.float64)
    qv = q_patch[m_patch].astype(np.float64)
    p_c = pv - np.median(pv)
    q_c = qv - np.median(qv)
    p_mad = 1.4826 * float(np.median(np.abs(p_c)))
    q_mad = 1.4826 * float(np.median(np.abs(q_c)))
    trace_rob = p_mad * p_mad + q_mad * q_mad
    if trace_rob > 1e-10:
        cap_p = max(3.5 * p_mad, 0.05)
        cap_q = max(3.5 * q_mad, 0.05)
        pv_r = np.clip(p_c, -cap_p, cap_p)
        qv_r = np.clip(q_c, -cap_q, cap_q)
    else:
        return feat, 0.0

    j_pp = float(np.mean(pv_r * pv_r))
    j_qq = float(np.mean(qv_r * qv_r))
    j_pq = float(np.mean(pv_r * qv_r))
    trace = j_pp + j_qq
    disc = np.sqrt(max(0.0, (j_pp - j_qq) ** 2 + 4.0 * j_pq * j_pq))
    lam1 = 0.5 * (trace + disc)
    lam2 = max(0.0, 0.5 * (trace - disc))
    energie_brute = float(np.sqrt(max(0.0, trace)))
    energie_nette = float(max(0.0, energie_brute - plancher_bruit_relief))
    if energie_nette <= 1e-6 or trace_rob <= (0.5 * plancher_bruit_relief) ** 2:
        return feat, 0.0

    coherence = float((lam1 - lam2) / max(trace, 1e-12))

    # Spectre radial FFT 2D pondere par le masque centre
    h, w = p_patch.shape
    nh = max(16, int(1 << int(np.ceil(np.log2(max(h, 16))))))
    nw = max(16, int(1 << int(np.ceil(np.log2(max(w, 16))))))
    p_z = np.zeros((nh, nw), dtype=np.float64)
    q_z = np.zeros((nh, nw), dtype=np.float64)
    win = np.outer(np.hanning(max(h, 2)), np.hanning(max(w, 2)))
    m_f = m_patch.astype(np.float64) * win
    norm_w = float(np.sqrt(np.sum(m_f * m_f)))
    if norm_w <= 1e-9:
        return feat, energie_nette

    p_z[:h, :w] = (p_patch.astype(np.float64) * m_f) / norm_w
    q_z[:h, :w] = (q_patch.astype(np.float64) * m_f) / norm_w
    pwr = (np.abs(np.fft.fftshift(np.fft.fft2(p_z))) ** 2 + np.abs(np.fft.fftshift(np.fft.fft2(q_z))) ** 2) / float(nh * nw)

    fy = np.fft.fftshift(np.fft.fftfreq(nh, d=max(echelle_mm_px, 1e-5)))
    fx = np.fft.fftshift(np.fft.fftfreq(nw, d=max(echelle_mm_px, 1e-5)))
    FX, FY = np.meshgrid(fx, fy)
    freq_r = np.sqrt(FX * FX + FY * FY)
    angle = np.mod(np.arctan2(FY, FX), np.pi)
    f_nyq = 0.5 / max(echelle_mm_px, 1e-5)

    energies_b = np.zeros(n_bandes, dtype=np.float64)
    for b_idx, (f_lo, f_hi) in enumerate(bandes_cycles_mm):
        if f_lo >= f_nyq:
            continue
        sel = (freq_r >= f_lo) & (freq_r < min(f_hi, f_nyq))
        if sel.any():
            bruit_b = float(plancher_bandes[b_idx]) if b_idx < len(plancher_bandes) else 0.0
            energies_b[b_idx] = max(0.0, float(np.mean(pwr[sel])) - bruit_b)

    somme_b = float(energies_b.sum())
    if somme_b <= 1e-12 and energie_nette > 0.0:
        fracs = ((0.05, 0.15), (0.15, 0.30), (0.30, 0.60), (0.60, 1.00))
        for b_idx in range(min(n_bandes, len(fracs))):
            sel = (freq_r >= fracs[b_idx][0] * f_nyq) & (freq_r < fracs[b_idx][1] * f_nyq)
            if sel.any():
                bruit_b = float(plancher_bandes[b_idx]) if b_idx < len(plancher_bandes) else 0.0
                energies_b[b_idx] = max(0.0, float(np.mean(pwr[sel])) - bruit_b)
        somme_b = float(energies_b.sum())
    if somme_b > 1e-12:
        feat[:n_bandes] = (energies_b / somme_b).astype(np.float32)

    hf_mask = (freq_r >= 0.08 * f_nyq) & (freq_r <= 0.95 * f_nyq)
    if hf_mask.any():
        p_hf = pwr[hf_mask]
        pic_ratio = float(np.tanh((float(np.max(p_hf)) / max(float(np.median(p_hf)), 1e-12) - 1.0) / 8.0))
        hist, _ = np.histogram(angle[hf_mask], bins=12, range=(0.0, np.pi), weights=p_hf)
        sh = float(hist.sum())
        if sh > 1e-12:
            pr = hist / sh
            aniso_ang = float(np.clip(1.0 + float(np.sum(pr * np.log(np.maximum(pr, 1e-12)))) / np.log(12.0), 0.0, 1.0))
        else:
            aniso_ang = 0.0
    else:
        pic_ratio = 0.0
        aniso_ang = 0.0

    fiab_rel = float(np.clip(energie_nette / max(energie_brute, 1e-9), 0.0, 1.0))
    feat[n_bandes] = float(coherence * fiab_rel)
    feat[n_bandes + 1] = float(pic_ratio * fiab_rel)
    feat[n_bandes + 2] = float(aniso_ang * fiab_rel)
    return feat, energie_nette


def creer_accumulateurs_descripteurs(
    decoupage: ResultatDecoupage,
    config: ConfigDescripteurs | None = None,
) -> AccumulateurDescripteurs:
    """Initialise les accumulateurs compacts E002 (par region uniquement)."""
    cfg = config if config is not None else ConfigDescripteurs()
    R = int(decoupage.n_regions)
    B = len(cfg.bin_w)
    D_rel = len(cfg.bandes_cycles_mm) + 3
    mean_dg, max_dg, dg_edges, surf_comp = _calculer_geometrie_plis(decoupage)
    return AccumulateurDescripteurs(
        n_regions=R,
        cfg=cfg,
        cnt=np.zeros((R, B), dtype=np.int64),
        s1=np.zeros((R, B), dtype=np.float64),
        s2=np.zeros((R, B), dtype=np.float64),
        ccnt=np.zeros((R,), dtype=np.int64),
        cs1=np.zeros((R, 3), dtype=np.float64),
        cs2=np.zeros((R, 3), dtype=np.float64),
        c_sat_cnt=np.zeros((R,), dtype=np.int64),
        c_tot_b6=np.zeros((R,), dtype=np.int64),
        c_led_sets=[set() for _ in range(R)],
        illum_sum=np.zeros((3,), dtype=np.float64),
        illum_cnt=0,
        tint_samples=[],
        acc_relief_sum=np.zeros((R, D_rel), dtype=np.float64),
        acc_relief_e_sum=np.zeros((R,), dtype=np.float64),
        acc_relief_w=np.zeros((R,), dtype=np.float64),
        acc_px_count=np.zeros((R,), dtype=np.int64),
        acc_occ_sum=np.zeros((R,), dtype=np.float64),
        acc_graz_sum=np.zeros((R,), dtype=np.float64),
        acc_nv_sum=np.zeros((R,), dtype=np.float64),
        acc_rho_raw_sum=np.zeros((R,), dtype=np.float64),
        acc_rho_raw_cnt=np.zeros((R,), dtype=np.int64),
        acc_spec_rms_sum=np.zeros((R,), dtype=np.float64),
        acc_spec_rms_cnt=np.zeros((R,), dtype=np.int64),
        mean_dg=mean_dg,
        max_dg=max_dg,
        dg_edges=dg_edges,
        surf_comp=surf_comp,
        n_vues=0,
    )


def _estimer_diffus_et_exces_chunk(
    rvb_c: np.ndarray,
    E_c: np.ndarray,
    nl_c: np.ndarray,
    nv_c: np.ndarray,
    th_deg_c: np.ndarray,
    td_cos_c: np.ndarray,
    valid_geom_c: np.ndarray,
    sat_prof_c: np.ndarray,
    cfg: ConfigDescripteurs,
    c_illum: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Calcule (rho_dir, exc, g_lum, bin_idx) par pixel et LED (soustraction hors reflet >= 25 deg).

    Args:
        rvb_c: (C, L, 3) float64 lineaire apres soustraction noir.
        E_c: (C, L) float64 irradiance LED.
        nl_c: (C, L) float64 cos(n, l).
        nv_c: (C, 1) float64 cos(n, v).
        th_deg_c: (C, L) float64 theta_h en degres.
        td_cos_c: (C, L) float64 cos(theta_d).
        valid_geom_c: (C, L) bool (non occulte, non exclu, fini, nl >= nl_min, nv >= nv_min).
        sat_prof_c: (C, L) bool (sature >= seuil_saturation).

    Returns:
        rho_dir: (C, 3) float64 albedo diffus estime hors reflet (en unites `R_obs`).
        exc: (C, L, 3) float64 exces speculaire compense par raccourcissement `nv_eff`.
        g_lum: (C, L) float64 exces comprime par genou capteur `log1p(clip(exc_lum,0,cap)/knee)`.
        bin_idx: (C, L) int32 indice de tranche `0..B-1`, ou `-1` hors tranches.
    """
    C, L, _ = rvb_c.shape
    E_safe = np.maximum(E_c, 1e-6)
    # Normalisation radiometrique SCALAIRE `c_scale_rig` (strictement symetrique S_3 sous `iso`!)
    c_sc = max(float(cfg.c_scale_rig), 1e-4)
    R_obs = (rvb_c / E_safe[..., None]) / c_sc

    # LEDs utilisables pour estimer le diffus hors reflet
    ok_d = valid_geom_c & (~sat_prof_c)
    ok_hs = ok_d & (th_deg_c >= cfg.theta_h_diff_deg)
    has_hs = ok_hs.sum(axis=1) >= 2

    # Repli propre V=1 : moitie des LED valides les plus eloignees du reflet miroir
    w_d = np.where(ok_hs, np.sqrt(np.maximum(nl_c, 0.0)), 0.0)
    need_fb = (~has_hs) & (ok_d.sum(axis=1) >= 2)
    if need_fb.any():
        th_masked = np.where(ok_d[need_fb], th_deg_c[need_fb], -1.0)
        med_th = np.nanmedian(np.where(ok_d[need_fb], th_deg_c[need_fb], np.nan), axis=1)
        med_th = np.nan_to_num(med_th, nan=0.0)
        fb_mask = ok_d[need_fb] & (th_masked >= med_th[:, None])
        w_d[need_fb] = np.where(fb_mask, np.sqrt(np.maximum(nl_c[need_fb], 0.0)), 0.0)

    # Si encore < 2 LED (ex. zone quasi-totalement saturee), prend toutes les LED non saturees
    still_empty = (w_d.sum(axis=1) <= 1e-9) & (ok_d.sum(axis=1) >= 1)
    if still_empty.any():
        w_d[still_empty] = np.where(ok_d[still_empty], np.sqrt(np.maximum(nl_c[still_empty], 0.0)), 0.0)

    w2 = w_d * w_d
    denom = np.sum(w2 * nl_c * nl_c, axis=1)  # (C,)
    num = np.sum((w2 * nl_c)[..., None] * R_obs, axis=1)  # (C, 3)
    rho_dir = np.zeros((C, 3), dtype=np.float64)
    ok_rho = denom > 1e-12
    rho_dir[ok_rho] = np.maximum(0.0, num[ok_rho] / denom[ok_rho, None])

    # Exces speculaire compense en raccourcissement (nv_eff)
    nv_eff = 0.5 + 0.5 * np.clip(nv_c, 0.0, 1.0)  # (C, 1)
    exc = (R_obs - rho_dir[:, None, :] * nl_c[..., None]) * nv_eff[..., None]

    # Borne inferieure propre pour les pixels satures (ne jette pas les pics de reflet)
    if sat_prof_c.any():
        sat_floor = (float(cfg.seuil_saturation) / E_safe[..., None]) / c_sc
        exc_sat = (sat_floor - rho_dir[:, None, :] * nl_c[..., None]) * nv_eff[..., None]
        exc = np.where(sat_prof_c[..., None], np.maximum(exc, exc_sat), exc)

    exc_lum = np.clip(np.mean(exc, axis=-1), 0.0, float(cfg.exc_cap))
    g_lum = np.log1p(exc_lum / float(cfg.knee_scale))

    edges = np.asarray(cfg.edges_theta_h_deg, dtype=np.float64)
    B = len(cfg.bin_w)
    bin_idx = np.searchsorted(edges, th_deg_c, side="right").astype(np.int32) - 1
    in_range = (
        valid_geom_c
        & (td_cos_c >= cfg.cos_td_min)
        & (th_deg_c >= edges[0])
        & (th_deg_c < edges[-1])
        & (bin_idx >= 0)
        & (bin_idx < B)
    )
    bin_idx = np.where(in_range, bin_idx, -1)
    return rho_dir, exc, g_lum, bin_idx


def _accumuler_bloc_compact(
    accum: AccumulateurDescripteurs,
    regs_all: np.ndarray,
    rvb_raw: np.ndarray,
    E_all: np.ndarray,
    nl_all: np.ndarray,
    nv_all: np.ndarray,
    th_deg_all: np.ndarray,
    td_cos_all: np.ndarray,
    drap: np.ndarray,
    led_ids: np.ndarray,
    chunk_pixels: int = 4096,
) -> None:
    """Accumule un bloc compact (K, L, 3) dans les tranches theta_h et Q14."""
    cfg = accum.cfg
    R = accum.n_regions
    B = len(cfg.bin_w)
    c_illum = np.maximum(np.asarray(cfg.c_illum_rig, dtype=np.float64), 1e-4)

    flag_ombre = 1
    flag_nl_neg = 2
    flag_sat = 4
    flag_excl = 8

    in_reg = (regs_all >= 0) & (regs_all < R)
    idx_actifs = np.nonzero(in_reg)[0]
    if idx_actifs.size == 0:
        return

    for start in range(0, idx_actifs.size, chunk_pixels):
        sel = idx_actifs[start : start + chunk_pixels]
        regs_c = regs_all[sel]
        rvb_c = np.asarray(rvb_raw[sel], dtype=np.float64)
        E_c = np.asarray(E_all[sel], dtype=np.float64)
        nl_c = np.asarray(nl_all[sel], dtype=np.float64)
        nv_c = np.asarray(nv_all[sel], dtype=np.float64)[:, None]
        th_c = np.asarray(th_deg_all[sel], dtype=np.float64)
        td_c = np.asarray(td_cos_all[sel], dtype=np.float64)
        drap_c = np.asarray(drap[sel], dtype=np.uint8)

        excl_c = (drap_c & flag_excl) != 0
        val_led_c = ~excl_c
        occ_c = val_led_c & ((drap_c & flag_ombre) != 0)
        graz_c = val_led_c & ((nl_c < cfg.nl_min) | (nv_c < cfg.nv_min))
        fin_c = np.all(np.isfinite(rvb_c), axis=-1) & np.isfinite(E_c) & (E_c > 1e-6)
        i_max = np.max(rvb_c, axis=-1)
        sat_prof_c = ((drap_c & flag_sat) != 0) | (i_max >= cfg.seuil_saturation)
        sat_q14_c = ((drap_c & flag_sat) != 0) | (i_max >= cfg.seuil_sat_q14)

        valid_geom_c = (
            val_led_c
            & ((drap_c & (flag_ombre | flag_nl_neg)) == 0)
            & fin_c
            & (nl_c >= cfg.nl_min)
            & (nv_c >= cfg.nv_min)
        )

        n_vl = np.maximum(val_led_c.sum(axis=1), 1).astype(np.float64)
        np.add.at(accum.acc_px_count, regs_c, 1)
        np.add.at(accum.acc_occ_sum, regs_c, occ_c.sum(axis=1).astype(np.float64) / n_vl)
        np.add.at(accum.acc_graz_sum, regs_c, graz_c.sum(axis=1).astype(np.float64) / n_vl)
        np.add.at(accum.acc_nv_sum, regs_c, np.clip(nv_c[:, 0], 0.0, 1.0))

        rho_dir, exc, g_lum, bin_idx = _estimer_diffus_et_exces_chunk(
            rvb_c=rvb_c,
            E_c=E_c,
            nl_c=nl_c,
            nv_c=nv_c,
            th_deg_c=th_c,
            td_cos_c=td_c,
            valid_geom_c=valid_geom_c,
            sat_prof_c=sat_prof_c,
            cfg=cfg,
            c_illum=c_illum,
        )

        # Accumule `rho_raw_lum` (avant division `c_scale_rig`) pour calibrer `c_scale_rig` hors banc
        rho_lum_scaled = np.mean(rho_dir, axis=-1) * max(float(cfg.c_scale_rig), 1e-4)
        ok_rr = rho_lum_scaled > 1e-4
        if ok_rr.any():
            np.add.at(accum.acc_rho_raw_sum, regs_c[ok_rr], rho_lum_scaled[ok_rr])
            np.add.at(accum.acc_rho_raw_cnt, regs_c[ok_rr], 1)

        # Accumulation (cnt, s1, s2) sur les tranches theta_h valides
        ok_p, ok_l = np.nonzero(bin_idx >= 0)
        if ok_p.size > 0:
            rr = regs_c[ok_p]
            bb = bin_idx[ok_p, ok_l]
            gv = g_lum[ok_p, ok_l]
            np.add.at(accum.cnt, (rr, bb), 1)
            np.add.at(accum.s1, (rr, bb), gv)
            np.add.at(accum.s2, (rr, bb), gv * gv)

            # RMS du residu speculaire (pour plancher_bruit_spec hors banc sur rock/lambertian)
            exc_l_raw = np.mean(exc[ok_p, ok_l], axis=-1)
            np.add.at(accum.acc_spec_rms_sum, rr, exc_l_raw * exc_l_raw)
            np.add.at(accum.acc_spec_rms_cnt, rr, 1)

            # Suivi du taux de saturation dans les tranches speculaires b < 6 (theta_h < 22 deg)
            m_b6 = bb < 6
            if m_b6.any():
                rr6 = rr[m_b6]
                ll6 = ok_l[m_b6]
                pp6 = ok_p[m_b6]
                np.add.at(accum.c_tot_b6, rr6, 1)
                sat6 = sat_q14_c[pp6, ll6]
                if sat6.any():
                    np.add.at(accum.c_sat_cnt, rr6[sat6], 1)

                # Chromaticite speculaire Q14 strictement non saturee (ZERO gating sur a_lum!)
                exc6 = exc[pp6, ll6]
                exc_lum6 = np.mean(exc6, axis=-1)
                rho_lum6 = np.mean(rho_dir[pp6], axis=-1)
                # Accumulation S_3-equivariante de l'exces speculaire brillant non sature pour `c_tint_scene`
                ill_ok = (~sat6) & (bb[m_b6] < 5) & (exc_lum6 > TINT_EXC_MIN)
                if ill_ok.any():
                    ex_ill = np.maximum(exc6[ill_ok], 0.0)
                    ex_n = ex_ill / np.maximum(np.mean(ex_ill, axis=-1, keepdims=True), 1e-6)
                    accum.illum_sum += np.sum(ex_n, axis=0)
                    accum.illum_cnt += int(ex_n.shape[0])
                    if sum(len(a) for a in accum.tint_samples) < TINT_MAX_RESERVOIR:
                        step = max(1, ex_n.shape[0] // 256)
                        accum.tint_samples.append(ex_n[::step].astype(np.float32))
                q14_ok = (
                    (~sat6)
                    & (exc_lum6 < Q14_EXC_MAX)
                    & (exc_lum6 > np.maximum(Q14_EXC_MIN, Q14_DIFF_RATIO * rho_lum6))
                )
                if q14_ok.any():
                    rrq = rr6[q14_ok]
                    llq = ll6[q14_ok]
                    # Q14 strictement S_3-equivariant (neutralise ensuite par `c_tint_scene`!)
                    ex_pos = np.maximum(exc6[q14_ok], 0.0)
                    ex_m = np.mean(ex_pos, axis=-1, keepdims=True)
                    chroma_v = np.log((ex_pos + 0.015) / (ex_m + 0.015))
                    np.add.at(accum.ccnt, rrq, 1)
                    np.add.at(accum.cs1, rrq, chroma_v)
                    np.add.at(accum.cs2, rrq, chroma_v * chroma_v)
                    # Compteur de LED distinctes (garde de coherence multi-LED)
                    lids_q = led_ids[llq] if led_ids.ndim == 1 else llq
                    for r_u, lid_u in zip(rrq.tolist(), lids_q.tolist()):
                        s_r = accum.c_led_sets[r_u]
                        if len(s_r) < 8:
                            s_r.add(int(lid_u))


def accumuler_depuis_tab_pose(
    accum: AccumulateurDescripteurs,
    decoupage: ResultatDecoupage,
    tab: dict[str, np.ndarray],
    n_geo: np.ndarray,
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    *,
    pas_mm: float = 0.5,
    chunk_pixels: int = 4096,
) -> None:
    """Accumule une vue issue de `io_scene.mesures_pose_depuis_pile` (faible RAM meme sur s10/sneakers d4)."""
    rvb_raw = tab["rvb"]
    K, L = rvb_raw.shape[:2]
    if K == 0 or L == 0:
        accum.n_vues += 1
        return

    cfg = accum.cfg
    R = accum.n_regions
    reg_map = np.asarray(decoupage.labels_regions, dtype=np.int32)
    hy = np.asarray(hit_y, dtype=np.int32)
    hx = np.asarray(hit_x, dtype=np.int32)
    regs_all = reg_map[hy, hx]

    drap = np.asarray(tab["drapeaux"], dtype=np.uint8)
    E_all = np.asarray(tab["E"], dtype=np.float32)
    nl_all = np.asarray(tab["nl"], dtype=np.float32)
    nv_all = np.asarray(tab["nv"], dtype=np.float32)
    th_deg_all = np.asarray(tab["theta_h"], dtype=np.float32)
    if "theta_d" in tab:
        td_cos_all = np.cos(np.deg2rad(np.clip(np.asarray(tab["theta_d"], dtype=np.float32), 0.0, 90.0)))
    else:
        td_cos_all = np.ones_like(th_deg_all)
    l_dirs_all = np.asarray(tab["l"], dtype=np.float32)
    led_ids = np.asarray(tab.get("led_ids", np.arange(L, dtype=np.int32)), dtype=np.int32)

    # 1) Micro-relief 2,5D O(2) par chunks de 50k px (AUCUN plafond 250k -> s10/sneakers d4 actifs!)
    ok_all_rel = (
        ((drap & 15) == 0)
        & (nl_all > 0.08)
        & np.all(np.isfinite(rvb_raw), axis=-1)
        & (np.max(rvb_raw, axis=-1) < cfg.seuil_saturation)
    )
    p_hp, q_hp, mask_diff = _estimer_micro_pentes_compact_chunked(
        rvb=rvb_raw,
        E=E_all,
        l_dirs=l_dirs_all,
        n_geo=np.asarray(n_geo, dtype=np.float32),
        theta_h_deg=th_deg_all,
        ok_base=ok_all_rel,
        masque_shape=reg_map.shape,
        hy=hy,
        hx=hx,
        chunk_size=CHUNK_RELIEF_PX,
    )
    slices = ndimage.find_objects(np.where(reg_map >= 0, reg_map + 1, 0))
    echelle_mm = float(pas_mm) if pas_mm > 1e-6 else 0.5
    for r in range(R):
        sl = slices[r] if r < len(slices) else None
        if sl is None:
            continue
        sub_m = (reg_map[sl] == r) & mask_diff[sl]
        if int(sub_m.sum()) >= 4:
            feat_r, e_r = _extraire_relief_region(
                p_patch=p_hp[sl],
                q_patch=q_hp[sl],
                m_patch=sub_m,
                echelle_mm_px=echelle_mm,
                bandes_cycles_mm=cfg.bandes_cycles_mm,
                plancher_bruit_relief=cfg.plancher_bruit_relief,
                plancher_bandes=cfg.plancher_bandes_relief,
            )
            w_r = float(sub_m.sum())
            accum.acc_relief_sum[r] += w_r * feat_r
            accum.acc_relief_e_sum[r] += w_r * e_r
            accum.acc_relief_w[r] += w_r

    # 2) Tranches theta_h non parametriques + chromaticite Q14
    _accumuler_bloc_compact(
        accum=accum,
        regs_all=regs_all,
        rvb_raw=rvb_raw,
        E_all=E_all,
        nl_all=nl_all,
        nv_all=nv_all,
        th_deg_all=th_deg_all,
        td_cos_all=td_cos_all,
        drap=drap,
        led_ids=led_ids,
        chunk_pixels=chunk_pixels,
    )
    accum.n_vues += 1


def _accumuler_observation_vue(
    accum: AccumulateurDescripteurs,
    obs: ObservationVue,
    decoupage: ResultatDecoupage,
) -> None:
    """Convertit un `ObservationVue` (tests synthetiques) dans le meme pipeline exact E002."""
    images = np.asarray(obs.images, dtype=np.float32)
    L, H, W, _ = images.shape
    masque = np.asarray(obs.masque, dtype=bool) & np.asarray(decoupage.masque, dtype=bool)
    reg_map = np.asarray(decoupage.labels_regions, dtype=np.int32)
    ys, xs = np.nonzero(masque & (reg_map >= 0) & (reg_map < accum.n_regions))
    if ys.size == 0:
        accum.n_vues += 1
        return

    normales = _normaliser_vecteurs(np.asarray(obs.normales, dtype=np.float64))[ys, xs]
    dirs_v = np.asarray(obs.dirs_vue, dtype=np.float64)
    if dirs_v.ndim == 1:
        v_px = _normaliser_vecteurs(np.broadcast_to(dirs_v[None, :], (ys.size, 3)))
    else:
        v_px = _normaliser_vecteurs(dirs_v[ys, xs])
    dirs_l = np.asarray(obs.dirs_led, dtype=np.float64)
    if dirs_l.ndim == 2:
        l_px = np.broadcast_to(_normaliser_vecteurs(dirs_l)[None, :, :], (ys.size, L, 3))
    else:
        l_px = np.transpose(_normaliser_vecteurs(dirs_l[:, ys, xs, :]), (1, 0, 2))
    if obs.irradiances is None:
        E_px = np.ones((ys.size, L), dtype=np.float32)
    else:
        irr = np.asarray(obs.irradiances, dtype=np.float32)
        E_px = np.broadcast_to(irr[None, :], (ys.size, L)) if irr.ndim == 1 else irr[:, ys, xs].T
    if obs.visibilite is None:
        vis_px = np.ones((ys.size, L), dtype=bool)
    else:
        vis_px = np.asarray(obs.visibilite, dtype=bool)[:, ys, xs].T
    if obs.valides_led is None:
        val_led = np.ones(L, dtype=bool)
    else:
        val_led = np.asarray(obs.valides_led, dtype=bool)

    nl = np.sum(l_px * normales[:, None, :], axis=-1)
    nv = np.sum(v_px * normales, axis=-1)
    h_vec = _normaliser_vecteurs(l_px + v_px[:, None, :])
    cos_th = np.clip(np.sum(h_vec * normales[:, None, :], axis=-1), 0.0, 1.0)
    cos_td = np.clip(np.sum(h_vec * l_px, axis=-1), 0.0, 1.0)
    theta_h_deg = np.degrees(np.arccos(cos_th)).astype(np.float32)

    rvb_px = np.transpose(images[:, ys, xs, :], (1, 0, 2))  # (K, L, 3)
    drap = np.zeros((ys.size, L), dtype=np.uint8)
    drap[~vis_px] |= 1
    drap[nl <= 0.0] |= 2
    drap[np.max(rvb_px, axis=-1) >= accum.cfg.seuil_saturation] |= 4
    drap[:, ~val_led] |= 8

    if obs.echelle_mm_par_px is None:
        ech = _estimer_echelle_mm_par_px(obs.positions_3d, masque)
    elif np.ndim(obs.echelle_mm_par_px) == 0:
        ech = float(obs.echelle_mm_par_px)
    else:
        ea = np.asarray(obs.echelle_mm_par_px, dtype=np.float64)
        vals = ea[masque & np.isfinite(ea) & (ea > 1e-6)]
        ech = float(np.median(vals)) if vals.size else 0.5

    tab = {
        "rvb": rvb_px,
        "E": np.asarray(E_px, dtype=np.float32),
        "nl": nl.astype(np.float32),
        "nv": nv.astype(np.float32),
        "theta_h": theta_h_deg,
        "theta_d": np.degrees(np.arccos(cos_td)).astype(np.float32),
        "l": l_px.astype(np.float32),
        "drapeaux": drap,
        "led_ids": np.arange(L, dtype=np.int32),
    }
    accumuler_depuis_tab_pose(accum, decoupage, tab, normales.astype(np.float32), ys, xs, pas_mm=ech)


def finaliser_descripteurs_regions(accum: AccumulateurDescripteurs) -> DescripteursRegions:
    """Finalise les descripteurs E002 (tranches theta_h, Q14, micro-relief, is_crease, is_obs, surf_comp)."""
    cfg = accum.cfg
    R = accum.n_regions
    B = len(cfg.bin_w)
    D_rel = len(cfg.bandes_cycles_mm) + 3
    centres = np.asarray(CENTRES_THETA_H_DEG, dtype=np.float64)
    bin_w = np.asarray(cfg.bin_w, dtype=np.float64)

    cnt = accum.cnt
    s1 = accum.s1
    s2 = accum.s2
    profil = np.divide(s1, np.maximum(cnt, 1), out=np.zeros_like(s1), where=cnt > 0).astype(np.float32)

    # Energie speculaire et rugosite effective lues directement sur les tranches physiques b < 6
    w_b6 = bin_w[:6][None, :] * (cnt[:, :6] > 0)
    w_b6_sum = np.sum(w_b6, axis=1)
    energie_spec = np.divide(
        np.sum(w_b6 * profil[:, :6], axis=1),
        np.maximum(w_b6_sum, 1e-12),
        out=np.zeros(R, dtype=np.float64),
        where=w_b6_sum > 0.0,
    ).astype(np.float32)

    # Centroide angulaire normalise (0.04..0.65)
    p_pos = np.maximum(profil, 0.0) * (cnt > 0)
    ps_sum = np.sum(p_pos, axis=1)
    ang_moy = np.divide(
        np.sum(p_pos * centres[None, :], axis=1),
        np.maximum(ps_sum, 1e-12),
        out=np.full(R, 30.0, dtype=np.float64),
        where=ps_sum > 1e-6,
    )
    rugosite_eff = np.clip(0.04 + (ang_moy / 37.0) * 0.61, 0.04, 0.65).astype(np.float32)

    # Teinte de l'illuminant de scene `c_tint_scene` S_3-equivariante (mediane des reflets brillants)
    # Sous toute permutation P des canaux RVB : c_tint_scene(P(I)) == P(c_tint_scene(I)) EXACTEMENT !
    if accum.tint_samples:
        ts_all = np.concatenate(accum.tint_samples, axis=0).astype(np.float64)
        if ts_all.shape[0] >= TINT_MIN_SAMPLES:
            t_med = np.median(ts_all, axis=0)
            t_med = np.maximum(t_med, 1e-3)
            t_med /= float(np.mean(t_med))
            t_med = np.clip(t_med, 0.55, 1.60)
            t_med /= float(np.mean(t_med))
            c_tint_scene = t_med
        else:
            c_tint_scene = np.ones(3, dtype=np.float64)
    else:
        c_tint_scene = np.ones(3, dtype=np.float64)
    log_tint = np.log(np.maximum(c_tint_scene, 1e-6))
    log_tint = log_tint - float(np.mean(log_tint))

    # Chromaticite speculaire Q14 (ZERO gating sur albedo diffus a_lum_r, strictement S_3-invariante!)
    ccnt = accum.ccnt
    cs1_centered = np.where(
        (ccnt > 0)[:, None],
        accum.cs1 - ccnt[:, None].astype(np.float64) * log_tint[None, :],
        0.0,
    )
    chroma_spec = np.divide(
        cs1_centered,
        np.maximum(ccnt, 1)[:, None],
        out=np.zeros((R, 3), dtype=np.float64),
        where=(ccnt > 0)[:, None],
    ).astype(np.float32)
    c_norm = np.linalg.norm(chroma_spec, axis=1)
    sat_frac = np.divide(
        accum.c_sat_cnt.astype(np.float64),
        np.maximum(accum.c_tot_b6, 1).astype(np.float64),
    )
    c_n_leds = np.array([len(s) for s in accum.c_led_sets], dtype=np.int32)
    px_c = np.maximum(accum.acc_px_count, 1).astype(np.float64)
    q14_coh = (ccnt.astype(np.float64) / px_c >= Q14_COH_PX_RATIO) | (c_n_leds >= Q14_MIN_LEDS)
    chroma_valid_q14 = (ccnt >= 2) & (sat_frac <= Q14_SAT_FRAC_MAX) & q14_coh

    # Score metallique base uniquement sur (intensite speculaire g_lum, chromaticite Q14)
    s_spec = 1.0 / (1.0 + np.exp(-(energie_spec - 1.9) / 0.45))
    s_chr = np.where(chroma_valid_q14, 1.0 / (1.0 + np.exp(-(c_norm - cfg.chroma_deadzone) / 0.08)), 0.0)
    score_metal = np.clip(np.maximum(s_spec * 0.90, s_chr * 0.95), 0.0, 1.0).astype(np.float32)

    # Micro-relief 2,5D O(2) agrege sur les vues (distingue explicitement `relief absent` vs `lisse`)
    relief_spec = np.zeros((R, D_rel), dtype=np.float32)
    energie_relief = np.zeros((R,), dtype=np.float32)
    has_relief_obs = np.zeros((R,), dtype=np.int8)
    for r in range(R):
        if accum.acc_relief_w[r] > 0.0:
            frac_diff = float(accum.acc_relief_w[r]) / float(max(accum.acc_px_count[r], 1))
            if frac_diff >= 0.35:
                relief_spec[r] = (accum.acc_relief_sum[r] / accum.acc_relief_w[r]).astype(np.float32)
                energie_relief[r] = float(accum.acc_relief_e_sum[r] / accum.acc_relief_w[r])
                has_relief_obs[r] = 1
            # Sur metal nu tres speculaire, la queue GGX pollue les pentes lambertiennes
            if energie_spec[r] > 2.8 and score_metal[r] > 0.70:
                atten = float(np.clip((3.5 - float(energie_spec[r])) / 0.7, 0.0, 1.0))
                energie_relief[r] *= atten
                relief_spec[r] *= atten
                if atten <= 0.1:
                    has_relief_obs[r] = 0

    # Observabilite scalaire [0, 1], score cavite et angle de vue moyen `nv_mean`
    occ_r = np.clip(accum.acc_occ_sum / px_c, 0.0, 1.0)
    graz_r = np.clip(accum.acc_graz_sum / px_c, 0.0, 1.0)
    nv_mean = np.clip(accum.acc_nv_sum / px_c, 0.0, 1.0).astype(np.float32)
    score_cavite = np.clip(0.6 * occ_r + 0.4 * graz_r, 0.0, 1.0).astype(np.float32)
    rho_raw_lum = np.divide(
        accum.acc_rho_raw_sum,
        np.maximum(accum.acc_rho_raw_cnt, 1),
        out=np.zeros(R, dtype=np.float64),
        where=accum.acc_rho_raw_cnt > 0,
    ).astype(np.float32)

    # Plis diedres vifs `is_crease` (preseve la poignee courbe de `moka_pot`!) + exclusion couronne rasante
    cnt_b6_sum = cnt[:, :6].sum(axis=1)
    is_crease = (
        ((accum.mean_dg > DG_CREASE_THRESH) & (ccnt < 1))
        | ((accum.max_dg > DG_CREASE_MAX_THRESH) & (cnt_b6_sum < 12) & (ccnt < 1))
    )
    est_couronne_rasante = (nv_mean < NV_RIM_MIN) | (score_cavite > CAV_RIM_MAX)
    has_spec_b6 = cnt_b6_sum > 0
    has_relief = energie_relief > float(cfg.plancher_bruit_relief)
    is_obs = (has_spec_b6 | has_relief) & (~is_crease) & (~est_couronne_rasante)

    bins_obs = np.count_nonzero(cnt[:, :6], axis=1).astype(np.float64) / 6.0
    observabilite = np.where(
        is_crease | est_couronne_rasante,
        0.0,
        np.clip((0.30 + 0.70 * bins_obs) * (1.0 - 0.5 * occ_r) * (1.0 - 0.3 * graz_r), 0.0, 1.0),
    ).astype(np.float32)

    spec_rms = np.sqrt(
        np.divide(accum.acc_spec_rms_sum, np.maximum(accum.acc_spec_rms_cnt, 1), out=np.zeros(R), where=accum.acc_spec_rms_cnt > 0)
    ).astype(np.float32)

    # Illuminant estime brut sur sphere speculaire (uniquement utilise par calibration.py)
    if accum.illum_cnt > 0:
        im = accum.illum_sum / float(accum.illum_cnt)
        im_n = im / max(float(np.mean(im)), 1e-6)
        c_illum_est = im_n.astype(np.float32)
    else:
        c_illum_est = np.asarray(cfg.c_illum_rig, dtype=np.float32)

    diagnostics: dict[str, Any] = {
        "mode": "e002_theta_h_bins",
        "n_vues": int(accum.n_vues),
        "edges_theta_h_deg": list(cfg.edges_theta_h_deg),
        "bin_w": list(cfg.bin_w),
        "bandes_cycles_mm": [list(b) for b in cfg.bandes_cycles_mm],
        "s1": s1.astype(np.float32),
        "s2": s2.astype(np.float32),
        "cnt": cnt.astype(np.int32),
        "cs1": cs1_centered.astype(np.float32),
        "cs1_centered": True,
        "cs2": accum.cs2.astype(np.float32),
        "ccnt": ccnt.astype(np.int32),
        "chroma_valid_q14": chroma_valid_q14.astype(np.int8),
        "c_sat_cnt": accum.c_sat_cnt.astype(np.int32),
        "c_tot_b6": accum.c_tot_b6.astype(np.int32),
        "c_n_leds": c_n_leds,
        "is_crease": is_crease.astype(np.int8),
        "is_obs": is_obs.astype(np.int8),
        "has_relief_obs": has_relief_obs,
        "surf_comp": accum.surf_comp.astype(np.int32),
        "mean_dg": accum.mean_dg.astype(np.float32),
        "max_dg": accum.max_dg.astype(np.float32),
        "dg_edges": accum.dg_edges.astype(np.float32),
        "nv_mean": nv_mean,
        "rho_raw_lum": rho_raw_lum,
        "spec_resid_rms": spec_rms,
        "c_scale_rig": float(cfg.c_scale_rig),
        "c_tint_scene": c_tint_scene.astype(np.float32),
        "c_illum": np.asarray(cfg.c_illum_rig, dtype=np.float32),
        "c_illum_est": c_illum_est,
        "c_illum_cnt": int(accum.illum_cnt),
        "plancher_bruit_spec": float(cfg.plancher_bruit_spec),
        "plancher_bruit_relief": float(cfg.plancher_bruit_relief),
    }
    return DescripteursRegions(
        n_regions=R,
        profil_speculaire=profil,
        energie_speculaire=energie_spec,
        rugosite_effective=rugosite_eff,
        chroma_speculaire=chroma_spec,
        score_metallique=score_metal,
        relief_spectral=relief_spec,
        energie_relief=energie_relief,
        observabilite=observabilite,
        score_cavite=score_cavite,
        diagnostics=diagnostics,
    )


def calculer_descripteurs_regions(
    observations: ObservationVue | list[ObservationVue],
    decoupage: ResultatDecoupage,
    config: ConfigDescripteurs | None = None,
) -> DescripteursRegions:
    """Calcule la representation unifiee E002 par region (multi-vues V>=1)."""
    obs_list = [observations] if isinstance(observations, ObservationVue) else list(observations)
    if not obs_list:
        raise ValueError("observations ne peut pas etre vide")
    accum = creer_accumulateurs_descripteurs(decoupage, config)
    for obs in obs_list:
        _accumuler_observation_vue(accum, obs, decoupage)
    return finaliser_descripteurs_regions(accum)


def sauvegarder_cache_descripteurs(chemin: str | Path, desc: DescripteursRegions) -> Path:
    """Sauvegarde atomique compacte (.npz) des descripteurs E002."""
    cible = Path(chemin)
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_suffix(cible.suffix + ".tmp.npz")

    meta: dict[str, Any] = {}
    extra_arrays: dict[str, np.ndarray] = {}
    for k, v in desc.diagnostics.items():
        if isinstance(v, np.ndarray):
            if v.dtype == np.bool_:
                extra_arrays[f"diag__{k}"] = v.astype(np.int8)
            elif np.issubdtype(v.dtype, np.integer):
                extra_arrays[f"diag__{k}"] = v.astype(np.int32, copy=False)
            else:
                extra_arrays[f"diag__{k}"] = v.astype(np.float32, copy=False)
        else:
            meta[k] = v

    np.savez_compressed(
        tmp,
        n_regions=np.array([desc.n_regions], dtype=np.int32),
        profil_speculaire=desc.profil_speculaire.astype(np.float32, copy=False),
        energie_speculaire=desc.energie_speculaire.astype(np.float32, copy=False),
        rugosite_effective=desc.rugosite_effective.astype(np.float32, copy=False),
        chroma_speculaire=desc.chroma_speculaire.astype(np.float32, copy=False),
        score_metallique=desc.score_metallique.astype(np.float32, copy=False),
        relief_spectral=desc.relief_spectral.astype(np.float32, copy=False),
        energie_relief=desc.energie_relief.astype(np.float32, copy=False),
        observabilite=desc.observabilite.astype(np.float32, copy=False),
        score_cavite=desc.score_cavite.astype(np.float32, copy=False),
        meta_json=np.array([json.dumps(meta)], dtype=str),
        **extra_arrays,
    )
    tmp.replace(cible)
    return cible


def charger_cache_descripteurs(chemin: str | Path) -> DescripteursRegions:
    """Charge un cache compact (.npz) de descripteurs E002."""
    with np.load(Path(chemin), allow_pickle=False) as data:
        meta = json.loads(str(data["meta_json"][0]))
        diagnostics: dict[str, Any] = dict(meta)
        for k in data.files:
            if k.startswith("diag__"):
                diagnostics[k[6:]] = data[k]
        return DescripteursRegions(
            n_regions=int(data["n_regions"][0]),
            profil_speculaire=data["profil_speculaire"].astype(np.float32, copy=False),
            energie_speculaire=data["energie_speculaire"].astype(np.float32, copy=False),
            rugosite_effective=data["rugosite_effective"].astype(np.float32, copy=False),
            chroma_speculaire=data["chroma_speculaire"].astype(np.float32, copy=False),
            score_metallique=data["score_metallique"].astype(np.float32, copy=False),
            relief_spectral=data["relief_spectral"].astype(np.float32, copy=False),
            energie_relief=data["energie_relief"].astype(np.float32, copy=False),
            observabilite=data["observabilite"].astype(np.float32, copy=False),
            score_cavite=data["score_cavite"].astype(np.float32, copy=False),
            diagnostics=diagnostics,
        )

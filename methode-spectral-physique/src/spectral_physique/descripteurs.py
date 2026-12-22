"""Representation physique unifiee : factorisation BRDF angulaire, Q14 et micro-relief 2,5D.

100 % CPU, 0 reseau neuronal, 0 VFM, 100 % P8 (zero constante liee au nombre ou a la
position des LED, tout est exprime en angles physiques theta_h, theta_d, n.l, n.v et cycles/mm).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage, optimize

from spectral_physique.types import DescripteursRegions, ResultatDecoupage

# Banque analytique fixe de rugosites GGX en espace physique (100 % P8)
ALPHAS_GGX_DEFAUT: tuple[float, ...] = (0.04, 0.08, 0.14, 0.24, 0.40, 0.65)
# Bandes radiales physiques en cycles/mm pour le micro-relief 2,5D
BANDES_CYCLES_MM_DEFAUT: tuple[tuple[float, float], ...] = (
    (0.15, 0.35),
    (0.35, 0.80),
    (0.80, 1.80),
    (1.80, 4.00),
)
# Seuils physiques generiques (independants de la scene et du dispositif)
COS_MIN_DEFAUT: float = 0.08
SEUIL_SATURATION_DEFAUT: float = 0.96
SEUIL_OBS_COULEUR: float = 1e-5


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
    """Parametres physiques de l'extraction de descripteurs."""

    alphas_ggx: tuple[float, ...] = ALPHAS_GGX_DEFAUT
    bandes_cycles_mm: tuple[tuple[float, float], ...] = BANDES_CYCLES_MM_DEFAUT
    cos_min: float = COS_MIN_DEFAUT
    seuil_saturation: float = SEUIL_SATURATION_DEFAUT
    ridge_nnls: float = 1e-3
    n_bins_theta_h: int = 8
    n_iter_irls: int = 3
    echelle_f0: float = 1.0
    plancher_bruit_spec: float = 0.004
    plancher_bruit_relief: float = 0.005
    plancher_bandes_relief: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0)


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
    tout = np.concatenate(dists)
    med = float(np.median(tout))
    return med if np.isfinite(med) and med > 1e-6 else 1.0


def _evaluer_base_ggx(
    nl: np.ndarray,
    nv: np.ndarray,
    cos_th: np.ndarray,
    cos_td: np.ndarray,
    alphas: tuple[float, ...],
) -> np.ndarray:
    """Evalue la base analytique de lobes GGX + terme de Fresnel rasant.

    Args:
        nl: (...,) cosinus incidence n.l dans [0, 1].
        nv: (...,) cosinus vue n.v dans [0, 1].
        cos_th: (...,) cos(theta_h) = n.h dans [0, 1].
        cos_td: (...,) cos(theta_d) = h.l dans [0, 1].
        alphas: rugosites GGX log-espacees.

    Returns:
        Tableau (..., M + 1) avec M lobes GGX calibres en reflectance et 1 terme sheen/Fresnel.
    """
    nl_c = np.clip(nl, 1e-4, 1.0)
    nv_c = np.clip(nv, 1e-4, 1.0)
    cth2 = np.clip(cos_th, 0.0, 1.0) ** 2
    schlick = np.power(np.clip(1.0 - np.clip(cos_td, 0.0, 1.0), 0.0, 1.0), 5.0)

    M = len(alphas)
    base = np.empty((*nl.shape, M + 1), dtype=np.float64)
    inv_4nv = 1.0 / (4.0 * np.maximum(nv_c, 0.08))
    for m, alpha in enumerate(alphas):
        a2 = float(alpha) ** 2
        denom = cth2 * (a2 - 1.0) + 1.0
        ndf = a2 / (np.pi * np.maximum(denom * denom, 1e-12))
        g1_l = (2.0 * nl_c) / (nl_c + np.sqrt(a2 + (1.0 - a2) * nl_c * nl_c))
        g1_v = (2.0 * nv_c) / (nv_c + np.sqrt(a2 + (1.0 - a2) * nv_c * nv_c))
        # Lobe BRDF multiplie par n.l (divise par 4*n.l*n.v -> 1/(4*n.v))
        base[..., m] = ndf * g1_l * g1_v * inv_4nv
    # Terme rasant Fresnel/sheen (velours, tissus rasants, revetements)
    base[..., M] = schlick * nl_c
    return base


def _projeter_orthogonal_diffus_offset(
    y: np.ndarray,
    g: np.ndarray,
    w: np.ndarray,
) -> np.ndarray:
    """Projette chaque serie y (L, ...) orthogonalement a span(g, 1) sous poids w (L,).

    Theoreme de Frisch-Waugh-Lovell : elimine exactement et simultanement l'albedo diffus
    `a_c * g(l)` et tout offset constant / inter-reflexion / plafond `exr_v1` `b_c` par pixel
    et par canal, sans biais sur les lobes speculaires larges.
    """
    ws = np.maximum(w, 0.0)
    sw = float(ws.sum())
    if sw <= 1e-12:
        return np.zeros_like(y)
    # Orthogonalisation Gram-Schmidt ponderee de [1, g]
    u0 = np.ones_like(g)
    # Soustraction de la composante constante ponderee
    if y.ndim == 1:
        y_m = float((ws * y).sum()) / sw
        y1 = y - y_m
    else:
        y_m = np.tensordot(ws, y, axes=([0], [0])) / sw
        y1 = y - y_m[None, ...]
    g_m = float((ws * g).sum()) / sw
    g1 = g - g_m
    ng2 = float((ws * g1 * g1).sum())
    if ng2 <= 1e-12:
        return y1
    if y.ndim == 1:
        coef = float((ws * g1 * y1).sum()) / ng2
        return y1 - coef * g1
    coef = np.tensordot(ws * g1, y1, axes=([0], [0])) / ng2
    return y1 - g1[(slice(None),) + (None,) * (y.ndim - 1)] * coef[None, ...]


def _estimer_albedo_diffus_robuste_pixel(
    img_px: np.ndarray,
    g_px: np.ndarray,
    ok_px: np.ndarray,
    n_iter: int = 3,
) -> tuple[np.ndarray, np.ndarray]:
    """Estime (albedo_rgb, poids_irls) par pixel via IRLS de Huber/Tukey rejetant les pics speculaires.

    Returns:
        albedo_rgb: (3,) albedo diffus lineaire robuste.
        w_inlier: (L,) poids d'inliers diffus dans [0, 1].
    """
    L = img_px.shape[0]
    w = ok_px.astype(np.float64)
    albedo = np.zeros(3, dtype=np.float64)
    if w.sum() < 2.0:
        return albedo, w

    lum = np.mean(np.maximum(img_px, 0.0), axis=-1)
    # Initialisation par ratio inferieur (immunise aux reflets speculaires)
    ratios = lum / np.maximum(g_px, 1e-6)
    r_ok = ratios[ok_px & (g_px > 1e-5)]
    if r_ok.size == 0:
        return albedo, w
    a_lum = float(np.percentile(r_ok, 40.0))

    for _ in range(max(1, n_iter)):
        resid = lum - a_lum * g_px
        res_ok = resid[ok_px]
        if res_ok.size == 0:
            break
        mad = float(np.median(np.abs(res_ok - np.median(res_ok))))
        echelle = max(1.4826 * mad, 0.05 * max(abs(a_lum) * float(np.median(g_px[ok_px])), 1e-4), 1e-5)
        # Penalisation asymetrique : rejette fortement les exces speculaires positifs
        u = resid / echelle
        poids_h = np.where(u > 1.5, 1.0 / (1.0 + (u - 1.5) ** 2), np.where(np.abs(u) <= 2.5, 1.0, 2.5 / np.maximum(np.abs(u), 1e-6)))
        w_it = ok_px.astype(np.float64) * poids_h
        denom = float((w_it * g_px * g_px).sum())
        if denom <= 1e-12:
            break
        a_lum = max(0.0, float((w_it * g_px * lum).sum()) / denom)
        w = w_it

    denom_f = float((w * g_px * g_px).sum())
    if denom_f > 1e-12:
        albedo = np.maximum(0.0, (w[:, None] * g_px[:, None] * img_px).sum(axis=0) / denom_f)
    return albedo, w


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


def _estimer_micro_pentes_sans_albedo(
    images: np.ndarray,
    masque: np.ndarray,
    normales: np.ndarray,
    dirs_led: np.ndarray,
    dirs_vue: np.ndarray,
    irradiances: np.ndarray,
    visibilite: np.ndarray,
    valides_led: np.ndarray,
    cos_min: float,
    seuil_sat: float,
    theta_h_min_rad: float = np.deg2rad(25.0),
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Estime les micro-pentes tangentielles (p, q) independantes de l'albedo via IRLS.

    Hors zone speculaire (`theta_h >= 25 deg` quand >= 4 LED restent disponibles, cf. F1-4),
    resout par pixel `I_lum(l) / E(l) = a * (n.l) + (a*p) * (t.l) + (a*q) * (b.l)` puis
    divise par `a` pour eliminer tout albedo diffus ou motif peint.
    Retourne aussi le masque des pixels diffus fiables pour eviter de polluer les metaux purs.
    """
    L, H, W, _ = images.shape
    p_map = np.zeros((H, W), dtype=np.float32)
    q_map = np.zeros((H, W), dtype=np.float32)
    mask_diff = np.zeros((H, W), dtype=bool)

    ys, xs = np.nonzero(masque)
    n_px = ys.size
    if n_px == 0 or L < 4:
        return p_map, q_map, mask_diff

    n_px_vec = _normaliser_vecteurs(normales[ys, xs])  # (N, 3)
    t_vec, b_vec = _calculer_base_tangente(n_px_vec)  # (N, 3)

    if dirs_led.ndim == 2:
        l_vec = _normaliser_vecteurs(dirs_led)[:, None, :]  # (L, 1, 3)
    else:
        l_vec = _normaliser_vecteurs(dirs_led[:, ys, xs, :])  # (L, N, 3)

    if dirs_vue.ndim == 1:
        v_vec = _normaliser_vecteurs(np.broadcast_to(dirs_vue[None, :], (n_px, 3)))
    else:
        v_vec = _normaliser_vecteurs(dirs_vue[ys, xs])

    if irradiances.ndim == 1:
        irr = np.maximum(irradiances[:, None], 1e-6)
    else:
        irr = np.maximum(irradiances[:, ys, xs], 1e-6)

    img_px = images[:, ys, xs, :]  # (L, N, 3)
    lum = np.mean(np.maximum(img_px, 0.0), axis=-1)  # (L, N)
    y_norm = lum / irr  # (L, N)

    nl = np.sum(l_vec * n_px_vec[None, :, :], axis=-1)
    tl = np.sum(l_vec * t_vec[None, :, :], axis=-1)
    bl = np.sum(l_vec * b_vec[None, :, :], axis=-1)

    h_vec = _normaliser_vecteurs(l_vec + v_vec[None, :, :])
    cos_th = np.clip(np.sum(h_vec * n_px_vec[None, :, :], axis=-1), 0.0, 1.0)
    theta_h = np.arccos(cos_th)

    vis_px = visibilite[:, ys, xs] if visibilite.ndim == 3 else np.ones((L, n_px), dtype=bool)
    sat_px = np.max(img_px, axis=-1) >= seuil_sat
    ok_base = (
        valides_led[:, None]
        & vis_px
        & (~sat_px)
        & (nl > cos_min)
        & np.isfinite(y_norm)
    )
    # Rejet speculaire geometrique (theta_h >= 25 deg) avec repli doux si trop peu de LED restent
    ok_hors_spec = ok_base & (theta_h >= theta_h_min_rad)
    utiliser_hors_spec = ok_hors_spec.sum(axis=0) >= 4
    ok = np.where(utiliser_hors_spec[None, :], ok_hors_spec, ok_base)

    # Resolution vectorisee par pixel avec 2 passes IRLS (rejet speculaire residuel)
    A_all = np.stack([nl, tl, bl], axis=-1)  # (L, N, 3)
    A_t = np.transpose(A_all, (1, 0, 2))
    y_t = y_norm.T  # (N, L)
    w_t = ok.T.astype(np.float64)  # (N, L)

    n_ok = w_t.sum(axis=1)
    suffisant = n_ok >= 4.0

    ridge = np.eye(3, dtype=np.float64)[None, :, :] * 1e-4
    sol = np.zeros((n_px, 3), dtype=np.float64)
    for it in range(2):
        Aw = A_t * w_t[:, :, None]
        ATA = np.einsum("nli,nlj->nij", Aw, A_t) + ridge
        ATy = np.einsum("nli,nl->ni", Aw, y_t)
        ok_sys = suffisant & (np.abs(np.linalg.det(ATA)) > 1e-12)
        if not ok_sys.any():
            break
        sol_it = np.zeros_like(sol)
        sol_it[ok_sys] = np.linalg.solve(ATA[ok_sys], ATy[ok_sys, :, None])[..., 0]
        sol = sol_it
        if it == 0:
            pred = np.einsum("nli,ni->nl", A_t, sol)
            resid = y_t - pred
            med = np.zeros(n_px, dtype=np.float64)
            if suffisant.any():
                med[suffisant] = np.nanmedian(
                    np.where(ok.T[suffisant], np.abs(resid[suffisant]), np.nan), axis=1
                )
            med = np.nan_to_num(med, nan=1e-3, posinf=1e-3, neginf=1e-3)
            scale = np.maximum(1.4826 * med[:, None], 1e-4)
            u = resid / scale
            hw = np.where(u > 1.5, 1.0 / (1.0 + (u - 1.5) ** 2), np.where(np.abs(u) <= 2.5, 1.0, 2.5 / np.maximum(np.abs(u), 1e-6)))
            w_t = ok.T.astype(np.float64) * hw

    a_est = sol[:, 0]
    # Un pixel quasi-noir/metal pur n'a pas de composante lambertienne fiable pour estimer p, q
    val_a = suffisant & (a_est > 0.04)
    p_vals = np.zeros(n_px, dtype=np.float64)
    q_vals = np.zeros(n_px, dtype=np.float64)
    p_vals[val_a] = np.clip(sol[val_a, 1] / a_est[val_a], -1.5, 1.5)
    q_vals[val_a] = np.clip(sol[val_a, 2] / a_est[val_a], -1.5, 1.5)

    p_map[ys, xs] = p_vals.astype(np.float32)
    q_map[ys, xs] = q_vals.astype(np.float32)
    mask_diff[ys, xs] = val_a

    # Passe-haut pour supprimer la courbure macroscopique / derives lentes
    m_f = mask_diff.astype(np.float64)
    denom_s = ndimage.gaussian_filter(m_f, sigma=3.0)
    ok_s = denom_s > 1e-5
    p_low = np.zeros((H, W), dtype=np.float64)
    q_low = np.zeros((H, W), dtype=np.float64)
    p_low[ok_s] = ndimage.gaussian_filter(p_map.astype(np.float64) * m_f, sigma=3.0)[ok_s] / denom_s[ok_s]
    q_low[ok_s] = ndimage.gaussian_filter(q_map.astype(np.float64) * m_f, sigma=3.0)[ok_s] / denom_s[ok_s]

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
    d_rel = n_bandes + 3  # bandes radiales + coherence + pic spectral + anisotropie angulaire
    feat = np.zeros(d_rel, dtype=np.float32)
    n_px = int(m_patch.sum())
    if n_px < 4:
        return feat, 0.0

    pv = p_patch[m_patch].astype(np.float64)
    qv = q_patch[m_patch].astype(np.float64)

    # Tenseur de structure robuste invariant O(2) sur (p, q) (immunise aux pixels de bordure isoles)
    p_c = pv - np.median(pv)
    q_c = qv - np.median(qv)
    p_mad = 1.4826 * float(np.median(np.abs(p_c)))
    q_mad = 1.4826 * float(np.median(np.abs(q_c)))
    trace_rob = p_mad * p_mad + q_mad * q_mad
    # Ecrase les pixels aberrants isoles au-dela de 3.5*sigma tout en preservant le relief periodique
    if trace_rob > 1e-10:
        cap_p = max(3.5 * p_mad, 0.05)
        cap_q = max(3.5 * q_mad, 0.05)
        pv_r = np.clip(p_c, -cap_p, cap_p)
        qv_r = np.clip(q_c, -cap_q, cap_q)
    else:
        pv_r = np.zeros_like(pv)
        qv_r = np.zeros_like(qv)
    j_pp = float(np.mean(pv_r * pv_r))
    j_qq = float(np.mean(qv_r * qv_r))
    j_pq = float(np.mean(pv_r * qv_r))
    trace = j_pp + j_qq
    disc = np.sqrt(max(0.0, (j_pp - j_qq) ** 2 + 4.0 * j_pq * j_pq))
    lam1 = 0.5 * (trace + disc)
    lam2 = max(0.0, 0.5 * (trace - disc))
    energie_brute = float(np.sqrt(max(0.0, trace)))
    # Shrinkage doux (soft-thresholding) sur le plancher de bruit calibre hors banc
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
    win_y = np.hanning(max(h, 2))
    win_x = np.hanning(max(w, 2))
    win = np.outer(win_y, win_x)
    m_f = m_patch.astype(np.float64) * win
    norm_w = float(np.sqrt(np.sum(m_f * m_f)))
    if norm_w <= 1e-9:
        return feat, energie_nette

    p_z[:h, :w] = (p_patch.astype(np.float64) * m_f) / norm_w
    q_z[:h, :w] = (q_patch.astype(np.float64) * m_f) / norm_w
    fft_p = np.fft.fftshift(np.fft.fft2(p_z))
    fft_q = np.fft.fftshift(np.fft.fft2(q_z))
    pwr = (np.abs(fft_p) ** 2 + np.abs(fft_q) ** 2) / float(nh * nw)

    fy = np.fft.fftshift(np.fft.fftfreq(nh, d=max(echelle_mm_px, 1e-5)))
    fx = np.fft.fftshift(np.fft.fftfreq(nw, d=max(echelle_mm_px, 1e-5)))
    FX, FY = np.meshgrid(fx, fy)
    freq_r = np.sqrt(FX * FX + FY * FY)
    angle = np.mod(np.arctan2(FY, FX), np.pi)

    f_nyq = 0.5 / max(echelle_mm_px, 1e-5)
    energies_b = np.zeros(n_bandes, dtype=np.float64)
    for b_idx, (f_lo, f_hi) in enumerate(bandes_cycles_mm):
        # Si l'echelle est telle que la bande depasse Nyquist, on la laisse a 0 (strictement P8 cycles/mm)
        if f_lo >= f_nyq:
            continue
        sel = (freq_r >= f_lo) & (freq_r < min(f_hi, f_nyq))
        if sel.any():
            val_b = float(np.mean(pwr[sel]))
            bruit_b = float(plancher_bandes[b_idx]) if b_idx < len(plancher_bandes) else 0.0
            energies_b[b_idx] = max(0.0, val_b - bruit_b)

    # Fallback normalise si les bandes physiques absolues tombent hors resolution (ex. image basse res)
    somme_b = float(energies_b.sum())
    if somme_b <= 1e-12 and energie_nette > 0.0:
        # Bandes relatives a Nyquist [0.05..0.15, 0.15..0.3, 0.3..0.6, 0.6..1.0] * f_nyq
        fracs = ((0.05, 0.15), (0.15, 0.30), (0.30, 0.60), (0.60, 1.00))
        for b_idx in range(min(n_bandes, len(fracs))):
            fl, fh = fracs[b_idx][0] * f_nyq, fracs[b_idx][1] * f_nyq
            sel = (freq_r >= fl) & (freq_r < fh)
            if sel.any():
                bruit_b = float(plancher_bandes[b_idx]) if b_idx < len(plancher_bandes) else 0.0
                energies_b[b_idx] = max(0.0, float(np.mean(pwr[sel])) - bruit_b)
        somme_b = float(energies_b.sum())

    if somme_b > 1e-12:
        feat[:n_bandes] = (energies_b / somme_b).astype(np.float32)

    # Energie directionnelle / periodicite FFT (O(2)-invariante)
    hf_mask = (freq_r >= 0.08 * f_nyq) & (freq_r <= 0.95 * f_nyq)
    if hf_mask.any():
        p_hf = pwr[hf_mask]
        med_p = float(np.median(p_hf))
        max_p = float(np.max(p_hf))
        pic_ratio = float(np.tanh((max_p / max(med_p, 1e-12) - 1.0) / 8.0))
        ang_hf = angle[hf_mask]
        n_ang = 12
        hist, _ = np.histogram(ang_hf, bins=n_ang, range=(0.0, np.pi), weights=p_hf)
        sh = float(hist.sum())
        if sh > 1e-12:
            pr = hist / sh
            ent = -float(np.sum(pr * np.log(np.maximum(pr, 1e-12))))
            aniso_ang = float(np.clip(1.0 - ent / np.log(float(n_ang)), 0.0, 1.0))
        else:
            aniso_ang = 0.0
    else:
        pic_ratio = 0.0
        aniso_ang = 0.0

    # Shrinkage doux des ratios directionnels si l'energie nette est faible par rapport au bruit
    fiab_rel = float(np.clip(energie_nette / max(energie_brute, 1e-9), 0.0, 1.0))
    feat[n_bandes] = float(coherence * fiab_rel)
    feat[n_bandes + 1] = float(pic_ratio * fiab_rel)
    feat[n_bandes + 2] = float(aniso_ang * fiab_rel)
    return feat, energie_nette


def _sigmoid(x: float) -> float:
    x_c = float(np.clip(x, -30.0, 30.0))
    return 1.0 / (1.0 + float(np.exp(-x_c)))


def _normaliser_chroma(rgb: np.ndarray) -> np.ndarray:
    c = np.maximum(np.asarray(rgb, dtype=np.float64), 0.0)
    s = float(c.sum())
    if s <= 1e-12:
        return np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0], dtype=np.float32)
    return (c / s).astype(np.float32)


def _projeter_orth_chunk(
    y: np.ndarray,
    g: np.ndarray,
    w: np.ndarray,
) -> np.ndarray:
    """Projette y (L, C, ...) orthogonalement a span(g, 1) sous poids w (L, C), vectorise."""
    sw = np.maximum(w.sum(axis=0), 1e-12)  # (C,)
    extra = (None,) * (y.ndim - 2)
    w_ex = w[(slice(None), slice(None)) + extra]
    sw_ex = sw[(None, slice(None)) + extra]

    y_mean = np.sum(w_ex * y, axis=0, keepdims=True) / sw_ex
    y1 = y - y_mean
    g_mean = np.sum(w * g, axis=0, keepdims=True) / sw[None, :]
    g1 = g - g_mean
    ng2 = np.sum(w * g1 * g1, axis=0)  # (C,)
    g1_ex = g1[(slice(None), slice(None)) + extra]
    coef = np.sum(w_ex * g1_ex * y1, axis=0, keepdims=True) / np.maximum(ng2, 1e-12)[(None, slice(None)) + extra]
    actif = (ng2 > 1e-12)[(None, slice(None)) + extra]
    return np.where(actif, y1 - coef * g1_ex, y1)


def _estimer_albedo_lum_robuste_chunk(
    img_c: np.ndarray,
    g_c: np.ndarray,
    ok_c: np.ndarray,
    n_iter: int = 3,
) -> np.ndarray:
    """Estime la luminance d'albedo diffus robuste (C,) par chunk via IRLS asymetrique."""
    lum = np.mean(np.maximum(img_c, 0.0), axis=-1)  # (L, C)
    ratios = np.where(ok_c & (g_c > 1e-5), lum / np.maximum(g_c, 1e-6), np.nan)
    has_ok = np.any(ok_c & (g_c > 1e-5), axis=0)
    a_lum = np.zeros(img_c.shape[1], dtype=np.float64)
    if not has_ok.any():
        return a_lum
    a_lum[has_ok] = np.nanpercentile(ratios[:, has_ok], 40.0, axis=0)
    g_med = np.zeros(img_c.shape[1], dtype=np.float64)
    g_med[has_ok] = np.nanmedian(np.where(ok_c[:, has_ok], g_c[:, has_ok], np.nan), axis=0)

    ok_f = ok_c.astype(np.float64)
    for _ in range(max(1, n_iter)):
        resid = lum - a_lum[None, :] * g_c
        res_m = np.where(ok_c, resid, np.nan)
        r_med = np.zeros(img_c.shape[1], dtype=np.float64)
        mad = np.zeros(img_c.shape[1], dtype=np.float64)
        r_med[has_ok] = np.nanmedian(res_m[:, has_ok], axis=0)
        mad[has_ok] = np.nanmedian(np.abs(res_m[:, has_ok] - r_med[None, has_ok]), axis=0)
        echelle = np.maximum(1.4826 * mad, np.maximum(0.05 * np.abs(a_lum) * g_med, 1e-5))
        u = resid / echelle[None, :]
        poids_h = np.where(
            u > 1.5,
            1.0 / (1.0 + (u - 1.5) ** 2),
            np.where(np.abs(u) <= 2.5, 1.0, 2.5 / np.maximum(np.abs(u), 1e-6)),
        )
        w_it = ok_f * poids_h
        denom = np.sum(w_it * g_c * g_c, axis=0)
        upd = has_ok & (denom > 1e-12)
        a_lum[upd] = np.maximum(0.0, np.sum(w_it[:, upd] * g_c[:, upd] * lum[:, upd], axis=0) / denom[upd])
    return a_lum


def _agrementer_accumulateurs_region(
    obs: ObservationVue,
    decoupage: ResultatDecoupage,
    cfg: ConfigDescripteurs,
    acc_ata: np.ndarray,
    acc_aty_lum: np.ndarray,
    acc_y2_lum: np.ndarray,
    acc_a_lum_sum: np.ndarray,
    acc_n_obs: np.ndarray,
    acc_occ_sum: np.ndarray,
    acc_graz_sum: np.ndarray,
    acc_th_bins: np.ndarray,
    acc_px_count: np.ndarray,
    acc_diag_l: np.ndarray,
    acc_relief_sum: np.ndarray,
    acc_relief_e_sum: np.ndarray,
    acc_relief_w: np.ndarray,
    chunk_pixels: int = 4096,
) -> None:
    """Accumule les statistiques suffisantes Frisch-Waugh-Lovell d'une vue par chunks vectorises."""
    images = np.asarray(obs.images, dtype=np.float64)
    if images.ndim != 4 or images.shape[-1] != 3:
        raise ValueError(f"images doit etre (L, H, W, 3), recu {images.shape}")
    L, H, W, _ = images.shape
    masque = np.asarray(obs.masque, dtype=bool) & np.asarray(decoupage.masque, dtype=bool)
    reg_map = np.asarray(decoupage.labels_regions, dtype=np.int32)
    normales = np.asarray(obs.normales, dtype=np.float64)

    if obs.valides_led is None:
        valides_led = np.ones(L, dtype=bool)
    else:
        valides_led = np.asarray(obs.valides_led, dtype=bool)
        if valides_led.shape != (L,):
            raise ValueError(f"valides_led doit etre ({L},), recu {valides_led.shape}")

    if obs.irradiances is None:
        irradiances = np.ones((L,), dtype=np.float64)
    else:
        irradiances = np.asarray(obs.irradiances, dtype=np.float64)

    if obs.visibilite is None:
        visibilite = np.ones((L, H, W), dtype=bool)
    else:
        visibilite = np.asarray(obs.visibilite, dtype=bool)

    if obs.echelle_mm_par_px is None:
        echelle_mm_px = _estimer_echelle_mm_par_px(obs.positions_3d, masque)
    elif np.ndim(obs.echelle_mm_par_px) == 0:
        echelle_mm_px = float(obs.echelle_mm_par_px)
    else:
        ech_arr = np.asarray(obs.echelle_mm_par_px, dtype=np.float64)
        vals = ech_arr[masque & np.isfinite(ech_arr) & (ech_arr > 1e-6)]
        echelle_mm_px = float(np.median(vals)) if vals.size else 1.0

    # Micro-relief 2,5D sans albedo sur la vue courante (hors reflet theta_h >= 25 deg)
    p_hp, q_hp, mask_diff = _estimer_micro_pentes_sans_albedo(
        images=images,
        masque=masque,
        normales=normales,
        dirs_led=np.asarray(obs.dirs_led, dtype=np.float64),
        dirs_vue=np.asarray(obs.dirs_vue, dtype=np.float64),
        irradiances=irradiances,
        visibilite=visibilite,
        valides_led=valides_led,
        cos_min=cfg.cos_min,
        seuil_sat=cfg.seuil_saturation,
    )

    R = decoupage.n_regions
    slices = ndimage.find_objects(np.where(reg_map >= 0, reg_map + 1, 0))
    for r in range(R):
        sl = slices[r] if r < len(slices) else None
        if sl is None:
            continue
        sub_m = (reg_map[sl] == r) & mask_diff[sl]
        if sub_m.sum() >= 4:
            feat_r, e_r = _extraire_relief_region(
                p_patch=p_hp[sl],
                q_patch=q_hp[sl],
                m_patch=sub_m,
                echelle_mm_px=echelle_mm_px,
                bandes_cycles_mm=cfg.bandes_cycles_mm,
                plancher_bruit_relief=cfg.plancher_bruit_relief,
                plancher_bandes=cfg.plancher_bandes_relief,
            )
            w_r = float(sub_m.sum())
            acc_relief_sum[r] += w_r * feat_r
            acc_relief_e_sum[r] += w_r * e_r
            acc_relief_w[r] += w_r

    # Traitement vectorise par chunks de pixels (faible empreinte RAM sur d4)
    ys, xs = np.nonzero(masque & (reg_map >= 0) & (reg_map < R))
    n_tot = ys.size
    if n_tot == 0:
        return

    dirs_v = np.asarray(obs.dirs_vue, dtype=np.float64)
    dirs_l = np.asarray(obs.dirs_led, dtype=np.float64)
    n_valid_led = max(1, int(valides_led.sum()))

    for start in range(0, n_tot, chunk_pixels):
        end = min(start + chunk_pixels, n_tot)
        yc = ys[start:end]
        xc = xs[start:end]
        C = end - start
        regs_c = reg_map[yc, xc]

        n_c = _normaliser_vecteurs(normales[yc, xc])  # (C, 3)
        if dirs_v.ndim == 1:
            v_c = _normaliser_vecteurs(np.broadcast_to(dirs_v[None, :], (C, 3)))
        else:
            v_c = _normaliser_vecteurs(dirs_v[yc, xc])
        if dirs_l.ndim == 2:
            l_c = _normaliser_vecteurs(dirs_l)[:, None, :]  # (L, 1, 3)
        else:
            l_c = _normaliser_vecteurs(dirs_l[:, yc, xc, :])  # (L, C, 3)
        if irradiances.ndim == 1:
            irr_c = np.maximum(irradiances[:, None], 1e-6)
        else:
            irr_c = np.maximum(irradiances[:, yc, xc], 1e-6)

        vis_c = visibilite[:, yc, xc] if visibilite.ndim == 3 else np.ones((L, C), dtype=bool)
        img_c = images[:, yc, xc, :]  # (L, C, 3)

        nl = np.sum(l_c * n_c[None, :, :], axis=-1)
        nv = np.sum(v_c * n_c, axis=-1)[None, :]
        h_vec = _normaliser_vecteurs(l_c + v_c[None, :, :])
        cos_th = np.clip(np.sum(h_vec * n_c[None, :, :], axis=-1), 0.0, 1.0)
        cos_td = np.clip(np.sum(h_vec * l_c, axis=-1), 0.0, 1.0)
        theta_h = np.arccos(cos_th)

        sat_c = np.max(img_c, axis=-1) >= cfg.seuil_saturation
        fin_c = np.all(np.isfinite(img_c), axis=-1)
        ok_c = (
            valides_led[:, None]
            & vis_c
            & fin_c
            & (~sat_c)
            & (nl > cfg.cos_min)
            & (nv > cfg.cos_min)
        )
        graz_c = valides_led[:, None] & ((nl < 0.25) | (nv < 0.25))
        occ_c = valides_led[:, None] & (~vis_c)

        np.add.at(acc_px_count, regs_c, 1)
        np.add.at(acc_occ_sum, regs_c, occ_c.sum(axis=0).astype(np.float64) / float(n_valid_led))
        np.add.at(acc_graz_sum, regs_c, graz_c.sum(axis=0).astype(np.float64) / float(n_valid_led))

        n_ok_c = ok_c.sum(axis=0)
        val_px = n_ok_c >= 3
        if not val_px.any():
            continue

        # Couverture angulaire en theta_h (100 % P8)
        bins_c = np.clip((theta_h / (0.5 * np.pi) * cfg.n_bins_theta_h).astype(int), 0, cfg.n_bins_theta_h - 1)
        ok_l, ok_p = np.nonzero(ok_c & val_px[None, :])
        np.add.at(acc_th_bins, (regs_c[ok_p], bins_c[ok_l, ok_p]), 1)

        # Sous-selection des pixels ayant >= 3 LED valides
        regs_v = regs_c[val_px]
        img_v = img_c[:, val_px, :]
        ok_v = ok_c[:, val_px]
        w_v = ok_v.astype(np.float64)
        g_v = irr_c[:, val_px] * np.maximum(nl[:, val_px], 0.0) if irr_c.shape[1] > 1 else irr_c * np.maximum(nl[:, val_px], 0.0)
        nv_v = np.broadcast_to(nv[:, val_px], nl[:, val_px].shape)
        irr_v = irr_c[:, val_px] if irr_c.shape[1] > 1 else irr_c
        base_v = irr_v[..., None] * _evaluer_base_ggx(nl[:, val_px], nv_v, cos_th[:, val_px], cos_td[:, val_px], cfg.alphas_ggx)

        # 1) Albedo diffus robuste par pixel (pour le ratio metallique / diffus)
        a_lum_v = _estimer_albedo_lum_robuste_chunk(img_v, g_v, ok_v, n_iter=cfg.n_iter_irls)
        np.add.at(acc_a_lum_sum, regs_v, a_lum_v)
        np.add.at(acc_n_obs, regs_v, n_ok_c[val_px])

        # 2) Projection orthogonale exacte Frisch-Waugh-Lovell contre span(g, 1) par pixel et par canal
        tilde_rgb = _projeter_orth_chunk(img_v, g_v, w_v)  # (L, Cv, 3)
        tilde_lum = np.mean(tilde_rgb, axis=-1)  # (L, Cv)
        tilde_phi = _projeter_orth_chunk(base_v, g_v, w_v)  # (L, Cv, B)

        # 3) Accumulation exacte des equations normales par region
        tp_w = tilde_phi * w_v[..., None]
        ata_v = np.einsum("lci,lcj->cij", tp_w, tilde_phi)
        aty_v = np.einsum("lci,lc->ci", tp_w, tilde_lum)
        y2_v = np.sum(w_v * tilde_lum * tilde_lum, axis=0)
        diag_v = np.einsum("lci,lck->cik", tp_w, tilde_rgb)

        np.add.at(acc_ata, regs_v, ata_v)
        np.add.at(acc_aty_lum, regs_v, aty_v)
        np.add.at(acc_y2_lum, regs_v, y2_v)
        np.add.at(acc_diag_l, regs_v, diag_v)


@dataclass
class AccumulateurDescripteurs:
    """Accumulateurs de statistiques suffisantes Frisch-Waugh-Lovell pour streaming multi-vues (faible RAM)."""

    n_regions: int
    cfg: ConfigDescripteurs
    acc_ata: np.ndarray
    acc_aty_lum: np.ndarray
    acc_y2_lum: np.ndarray
    acc_diag_l: np.ndarray
    acc_a_lum_sum: np.ndarray
    acc_n_obs: np.ndarray
    acc_occ_sum: np.ndarray
    acc_graz_sum: np.ndarray
    acc_th_bins: np.ndarray
    acc_px_count: np.ndarray
    acc_relief_sum: np.ndarray
    acc_relief_e_sum: np.ndarray
    acc_relief_w: np.ndarray
    n_vues: int = 0


def creer_accumulateurs_descripteurs(
    decoupage: ResultatDecoupage,
    config: ConfigDescripteurs | None = None,
) -> AccumulateurDescripteurs:
    """Initialise les accumulateurs compacts (par region uniquement, zero copie dense par vue)."""
    cfg = config if config is not None else ConfigDescripteurs()
    R = int(decoupage.n_regions)
    B = len(cfg.alphas_ggx) + 1
    D_rel = len(cfg.bandes_cycles_mm) + 3
    return AccumulateurDescripteurs(
        n_regions=R,
        cfg=cfg,
        acc_ata=np.zeros((R, B, B), dtype=np.float64),
        acc_aty_lum=np.zeros((R, B), dtype=np.float64),
        acc_y2_lum=np.zeros((R,), dtype=np.float64),
        acc_diag_l=np.zeros((R, B, 3), dtype=np.float64),
        acc_a_lum_sum=np.zeros((R,), dtype=np.float64),
        acc_n_obs=np.zeros((R,), dtype=np.int64),
        acc_occ_sum=np.zeros((R,), dtype=np.float64),
        acc_graz_sum=np.zeros((R,), dtype=np.float64),
        acc_th_bins=np.zeros((R, cfg.n_bins_theta_h), dtype=np.int64),
        acc_px_count=np.zeros((R,), dtype=np.int64),
        acc_relief_sum=np.zeros((R, D_rel), dtype=np.float64),
        acc_relief_e_sum=np.zeros((R,), dtype=np.float64),
        acc_relief_w=np.zeros((R,), dtype=np.float64),
        n_vues=0,
    )


def _estimer_micro_pentes_compact(
    rvb: np.ndarray,
    E: np.ndarray,
    l_dirs: np.ndarray,
    n_geo: np.ndarray,
    theta_h_rad: np.ndarray,
    ok_base: np.ndarray,
    masque_shape: tuple[int, int],
    hy: np.ndarray,
    hx: np.ndarray,
    theta_h_min_rad: float = np.deg2rad(25.0),
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Micro-pentes tangentielles (p, q) sans albedo sur tableau compact (K, L, 3), faible RAM."""
    H, W = masque_shape
    p_map = np.zeros((H, W), dtype=np.float32)
    q_map = np.zeros((H, W), dtype=np.float32)
    mask_diff = np.zeros((H, W), dtype=bool)
    K, L, _ = rvb.shape
    if K == 0 or L < 4:
        return p_map, q_map, mask_diff

    n_v = _normaliser_vecteurs(n_geo)
    t_v, b_v = _calculer_base_tangente(n_v)

    ok_hs = ok_base & (theta_h_rad >= theta_h_min_rad)
    use_hs = ok_hs.sum(axis=1) >= 4
    ok = np.where(use_hs[:, None], ok_hs, ok_base)

    lum = np.mean(np.maximum(rvb, 0.0), axis=-1)
    y_norm = lum / np.maximum(E, 1e-6)
    nl = np.sum(l_dirs * n_v[:, None, :], axis=-1)
    tl = np.sum(l_dirs * t_v[:, None, :], axis=-1)
    bl = np.sum(l_dirs * b_v[:, None, :], axis=-1)

    A = np.stack([nl, tl, bl], axis=-1)  # (K, L, 3)
    w = ok.astype(np.float64)
    suff = w.sum(axis=1) >= 4.0
    ridge = np.eye(3, dtype=np.float64)[None, :, :] * 1e-4
    sol = np.zeros((K, 3), dtype=np.float64)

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
            med = np.zeros(K, dtype=np.float64)
            med[suff] = np.nanmedian(np.where(ok[suff], np.abs(resid[suff]), np.nan), axis=1)
            med = np.nan_to_num(med, nan=1e-3, posinf=1e-3, neginf=1e-3)
            scale = np.maximum(1.4826 * med[:, None], 1e-4)
            u = resid / scale
            hw = np.where(u > 1.5, 1.0 / (1.0 + (u - 1.5) ** 2), np.where(np.abs(u) <= 2.5, 1.0, 2.5 / np.maximum(np.abs(u), 1e-6)))
            w = ok.astype(np.float64) * hw

    a_est = sol[:, 0]
    # Rejette les metaux purs (a_est <= 0.04) et les pixels mal expliques (bordures / fuites speculaires)
    pred_f = np.einsum("kli,ki->kl", A, sol)
    res_f = np.where(ok, y_norm - pred_f, np.nan)
    rms_f = np.zeros(K, dtype=np.float64)
    if suff.any():
        rms_f[suff] = np.sqrt(np.nanmean(res_f[suff] ** 2, axis=1))
    rel_rms = rms_f / np.maximum(np.abs(a_est), 1e-4)
    val_a = suff & (a_est > 0.04) & (rel_rms < 0.12)
    p_vals = np.zeros(K, dtype=np.float64)
    q_vals = np.zeros(K, dtype=np.float64)
    p_vals[val_a] = np.clip(sol[val_a, 1] / a_est[val_a], -1.5, 1.5)
    q_vals[val_a] = np.clip(sol[val_a, 2] / a_est[val_a], -1.5, 1.5)

    p_map[hy, hx] = p_vals.astype(np.float32)
    q_map[hy, hx] = q_vals.astype(np.float32)
    mask_diff[hy, hx] = val_a

    # Passe-haut erodé (evite le halo gaussien des pixels de frontiere/metal vers le voisinage plat)
    m_f = mask_diff.astype(np.float64)
    # Erode 1 px pour le noyau basse frequence uniquement (si possible) afin de couper les halos de bordure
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
    """Accumule une vue issue de `io_scene.mesures_pose_depuis_pile` sans copie dense (L, H, W, 3).

    Compatible avec `V=1` et `V=8` sur `d4` (faible empreinte RAM meme sur `s09`/`s10`).
    """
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
    in_reg = (regs_all >= 0) & (regs_all < R)
    if not in_reg.any():
        accum.n_vues += 1
        return

    # Drapeaux io_scene : OMBRE=1, NL_NEGATIF=2, SATURE=4, LED_EXCLUE=8
    flag_ombre = 1
    flag_nl_neg = 2
    flag_sat = 4
    flag_excl = 8

    drap = np.asarray(tab["drapeaux"], dtype=np.uint8)
    E_all = np.asarray(tab["E"], dtype=np.float64)
    nl_all = np.asarray(tab["nl"], dtype=np.float64)
    nv_all = np.asarray(tab["nv"], dtype=np.float64)
    th_rad_all = np.deg2rad(np.clip(np.asarray(tab["theta_h"], dtype=np.float64), 0.0, 90.0))
    td_rad_all = np.deg2rad(np.clip(np.asarray(tab["theta_d"], dtype=np.float64), 0.0, 90.0))
    l_dirs_all = np.asarray(tab["l"], dtype=np.float64)
    n_geo_all = np.asarray(n_geo, dtype=np.float64)

    # 1) Micro-relief 2,5D sans albedo sur la vue courante (par chunks memoire pour s10 d4)
    ok_all_rel = (
        ((drap & (flag_ombre | flag_nl_neg | flag_sat | flag_excl)) == 0)
        & (nl_all > cfg.cos_min)
        & np.all(np.isfinite(rvb_raw), axis=-1)
        & (np.max(rvb_raw, axis=-1) < cfg.seuil_saturation)
    )
    # Limite la memoire d'un coup sur des masques > 200k px en passant en float64 uniquement sur les regions actives
    if K <= 250_000:
        p_hp, q_hp, mask_diff = _estimer_micro_pentes_compact(
            rvb=rvb_raw.astype(np.float64),
            E=E_all,
            l_dirs=l_dirs_all,
            n_geo=n_geo_all,
            theta_h_rad=th_rad_all,
            ok_base=ok_all_rel,
            masque_shape=reg_map.shape,
            hy=hy,
            hx=hx,
        )
        slices = ndimage.find_objects(np.where(reg_map >= 0, reg_map + 1, 0))
        echelle_mm = float(pas_mm) if pas_mm > 1e-6 else 0.5
        for r in range(R):
            sl = slices[r] if r < len(slices) else None
            if sl is None:
                continue
            sub_m = (reg_map[sl] == r) & mask_diff[sl]
            if sub_m.sum() >= 4:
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

    # 2) Accumulation FWL exacte par chunks de pixels (K -> chunks de 4096)
    idx_actifs = np.nonzero(in_reg)[0]
    for start in range(0, idx_actifs.size, chunk_pixels):
        sel = idx_actifs[start : start + chunk_pixels]
        regs_c = regs_all[sel]
        rvb_c = rvb_raw[sel].astype(np.float64)  # (C, L, 3)
        E_c = np.maximum(E_all[sel], 1e-6)  # (C, L)
        nl_c = nl_all[sel]  # (C, L)
        nv_c = nv_all[sel][:, None]  # (C, 1)
        th_c = th_rad_all[sel]  # (C, L)
        td_c = td_rad_all[sel]  # (C, L)
        drap_c = drap[sel]  # (C, L)

        excl_c = (drap_c & flag_excl) != 0
        val_led_c = ~excl_c
        occ_c = val_led_c & ((drap_c & flag_ombre) != 0)
        graz_c = val_led_c & ((nl_c < 0.25) | (nv_c < 0.25))
        sat_c = ((drap_c & flag_sat) != 0) | (np.max(rvb_c, axis=-1) >= cfg.seuil_saturation)
        fin_c = np.all(np.isfinite(rvb_c), axis=-1)
        ok_c = (
            val_led_c
            & ((drap_c & (flag_ombre | flag_nl_neg)) == 0)
            & fin_c
            & (~sat_c)
            & (nl_c > cfg.cos_min)
            & (nv_c > cfg.cos_min)
        )

        n_vl = np.maximum(val_led_c.sum(axis=1), 1).astype(np.float64)
        np.add.at(accum.acc_px_count, regs_c, 1)
        np.add.at(accum.acc_occ_sum, regs_c, occ_c.sum(axis=1).astype(np.float64) / n_vl)
        np.add.at(accum.acc_graz_sum, regs_c, graz_c.sum(axis=1).astype(np.float64) / n_vl)

        n_ok_c = ok_c.sum(axis=1)
        val_px = n_ok_c >= 3
        if not val_px.any():
            continue

        # Transposition locale (L, Cv, ...) pour reutiliser directement les helpers vectorises
        regs_v = regs_c[val_px]
        img_v = np.transpose(rvb_c[val_px], (1, 0, 2))  # (L, Cv, 3)
        ok_v = ok_c[val_px].T  # (L, Cv)
        w_v = ok_v.astype(np.float64)
        E_v = E_c[val_px].T  # (L, Cv)
        nl_v = nl_c[val_px].T  # (L, Cv)
        nv_v = np.broadcast_to(nv_c[val_px].T, nl_v.shape)
        th_v = th_c[val_px].T
        td_v = td_c[val_px].T
        g_v = E_v * np.maximum(nl_v, 0.0)

        bins_v = np.clip((th_v / (0.5 * np.pi) * cfg.n_bins_theta_h).astype(int), 0, cfg.n_bins_theta_h - 1)
        ok_l, ok_p = np.nonzero(ok_v)
        np.add.at(accum.acc_th_bins, (regs_v[ok_p], bins_v[ok_l, ok_p]), 1)

        base_v = E_v[..., None] * _evaluer_base_ggx(nl_v, nv_v, np.cos(th_v), np.cos(td_v), cfg.alphas_ggx)
        a_lum_v = _estimer_albedo_lum_robuste_chunk(img_v, g_v, ok_v, n_iter=cfg.n_iter_irls)
        np.add.at(accum.acc_a_lum_sum, regs_v, a_lum_v)
        np.add.at(accum.acc_n_obs, regs_v, n_ok_c[val_px])

        tilde_rgb = _projeter_orth_chunk(img_v, g_v, w_v)
        tilde_lum = np.mean(tilde_rgb, axis=-1)
        tilde_phi = _projeter_orth_chunk(base_v, g_v, w_v)

        tp_w = tilde_phi * w_v[..., None]
        np.add.at(accum.acc_ata, regs_v, np.einsum("lci,lcj->cij", tp_w, tilde_phi))
        np.add.at(accum.acc_aty_lum, regs_v, np.einsum("lci,lc->ci", tp_w, tilde_lum))
        np.add.at(accum.acc_y2_lum, regs_v, np.sum(w_v * tilde_lum * tilde_lum, axis=0))
        np.add.at(accum.acc_diag_l, regs_v, np.einsum("lci,lck->cik", tp_w, tilde_rgb))

    accum.n_vues += 1


def finaliser_descripteurs_regions(accum: AccumulateurDescripteurs) -> DescripteursRegions:
    """Finalise les descripteurs physiques (NNLS GGX, Q14, micro-relief, garde cavites) depuis l'accumulateur."""
    cfg = accum.cfg
    R = accum.n_regions
    M = len(cfg.alphas_ggx)
    B = M + 1
    D_spec = M + 3
    D_rel = len(cfg.bandes_cycles_mm) + 3
    acc_ata = accum.acc_ata
    acc_aty_lum = accum.acc_aty_lum
    acc_y2_lum = accum.acc_y2_lum
    acc_diag_l = accum.acc_diag_l
    acc_a_lum_sum = accum.acc_a_lum_sum
    acc_n_obs = accum.acc_n_obs
    acc_occ_sum = accum.acc_occ_sum
    acc_graz_sum = accum.acc_graz_sum
    acc_th_bins = accum.acc_th_bins
    acc_px_count = accum.acc_px_count
    acc_relief_sum = accum.acc_relief_sum
    acc_relief_e_sum = accum.acc_relief_e_sum
    acc_relief_w = accum.acc_relief_w
    n_vues = accum.n_vues

    alphas_arr = np.asarray(cfg.alphas_ggx, dtype=np.float64)
    log_alphas = np.log(alphas_arr)

    profil_spec = np.zeros((R, D_spec), dtype=np.float32)
    energie_spec = np.zeros((R,), dtype=np.float32)
    rugosite_eff = np.full((R,), float(np.median(alphas_arr)), dtype=np.float32)
    chroma_spec = np.full((R, 3), 1.0 / 3.0, dtype=np.float32)
    score_metal = np.zeros((R,), dtype=np.float32)
    relief_spec = np.zeros((R, D_rel), dtype=np.float32)
    energie_relief = np.zeros((R,), dtype=np.float32)
    observabilite = np.zeros((R,), dtype=np.float32)
    score_cavite = np.zeros((R,), dtype=np.float32)
    r2_spec_all = np.zeros((R,), dtype=np.float32)
    chroma_conf_all = np.zeros((R,), dtype=np.float32)
    albedo_lum_all = np.zeros((R,), dtype=np.float32)
    spec_resid_all = np.zeros((R,), dtype=np.float32)

    for r in range(R):
        px_c = max(int(acc_px_count[r]), 1)
        occ_r = float(np.clip(acc_occ_sum[r] / px_c, 0.0, 1.0))
        graz_r = float(np.clip(acc_graz_sum[r] / px_c, 0.0, 1.0))
        bins_actifs = float(np.count_nonzero(acc_th_bins[r])) / float(cfg.n_bins_theta_h)
        n_obs_r = float(acc_n_obs[r])
        obs_r = float(
            np.clip(
                (0.35 + 0.65 * bins_actifs)
                * (1.0 - 0.6 * occ_r)
                * (1.0 - 0.4 * graz_r)
                * np.sqrt(min(n_obs_r / 20.0, 1.0)),
                0.0,
                1.0,
            )
        )
        cav_r = float(np.clip(0.6 * occ_r + 0.4 * graz_r, 0.0, 1.0))
        observabilite[r] = obs_r
        score_cavite[r] = cav_r

        # Micro-relief 2,5D agrege sur les vues (neutre sur metaux purs sans diffus fiable)
        if acc_relief_w[r] > 0.0:
            # Si tres peu de pixels diffus valides dans la region, on ne garde pas de bruit de relief
            frac_diff = float(acc_relief_w[r]) / float(max(acc_px_count[r], 1))
            if frac_diff >= 0.35:
                relief_spec[r] = (acc_relief_sum[r] / acc_relief_w[r]).astype(np.float32)
                energie_relief[r] = float(acc_relief_e_sum[r] / acc_relief_w[r])

        if n_obs_r < 3:
            continue

        a_lum_r = float(acc_a_lum_sum[r] / float(max(acc_px_count[r], 1)))
        albedo_lum_all[r] = a_lum_r

        # Factorisation BRDF non parametrique par NNLS sur les equations normales Frisch-Waugh-Lovell
        ata = acc_ata[r]
        aty = acc_aty_lum[r]
        y2 = float(acc_y2_lum[r])
        spec_rms = float(np.sqrt(max(0.0, y2) / max(n_obs_r, 1.0)))
        spec_resid_all[r] = spec_rms

        # Resolution NNLS via Cholesky/SVD sur la matrice normale regularisee (B x B, tres petit)
        diag_scale = float(np.max(np.diag(ata)))
        if diag_scale <= 1e-12:
            continue
        reg = cfg.ridge_nnls * diag_scale
        ata_reg = 0.5 * (ata + ata.T) + reg * np.eye(B, dtype=np.float64)
        try:
            L_chol = np.linalg.cholesky(ata_reg)
            rhs_chol = np.linalg.solve(L_chol, aty)
            w_sol, _ = optimize.nnls(L_chol.T, rhs_chol)
        except np.linalg.LinAlgError:
            evals, evecs = np.linalg.eigh(ata_reg)
            evals = np.maximum(evals, 1e-12)
            A_sqrt = (evecs * np.sqrt(evals)[None, :]).T
            b_sqrt = (evecs.T @ aty) / np.sqrt(evals)
            w_sol, _ = optimize.nnls(A_sqrt, b_sqrt)

        # Qualite d'ajustement R^2 du modele speculaire sans albedo
        sse = max(0.0, y2 - 2.0 * float(w_sol @ aty) + float(w_sol @ ata @ w_sol))
        r2 = float(np.clip(1.0 - sse / max(y2, 1e-12), 0.0, 1.0)) if y2 > 1e-10 else 0.0
        # Shrinkage sur le plancher de bruit calibre hors banc (rock + sphere mate)
        if spec_rms < cfg.plancher_bruit_spec or r2 < 0.08:
            w_ggx = np.zeros(M, dtype=np.float64)
            w_sheen = 0.0
            r2_eff = 0.0
        else:
            # Attenuation douce pres du plancher de bruit
            shrink = float(np.clip((spec_rms - cfg.plancher_bruit_spec) / max(cfg.plancher_bruit_spec, 1e-6), 0.0, 1.0))
            w_ggx = w_sol[:M] * shrink
            w_sheen = float(w_sol[M]) * shrink
            r2_eff = r2 * shrink

        f0_ggx = float(w_ggx.sum()) * float(cfg.echelle_f0)
        f0_tot = (float(w_ggx.sum()) + w_sheen) * float(cfg.echelle_f0)
        energie_spec[r] = float(max(0.0, f0_tot))
        r2_spec_all[r] = float(r2_eff)

        if f0_ggx > 1e-6:
            w_norm = w_ggx / float(w_ggx.sum())
            profil_spec[r, :M] = w_norm.astype(np.float32)
            alpha_eff = float(np.exp(np.dot(w_norm, log_alphas)))
            rugosite_eff[r] = float(np.clip(alpha_eff, alphas_arr[0], alphas_arr[-1]))
        else:
            rugosite_eff[r] = float(alphas_arr[-1])

        sheen_ratio = float(w_sheen * cfg.echelle_f0 / max(f0_tot, 1e-6)) if f0_tot > 1e-6 else 0.0
        profil_spec[r, M] = float(np.log1p(f0_tot / 0.05))
        profil_spec[r, M + 1] = float(r2_eff)
        profil_spec[r, M + 2] = sheen_ratio

        # Chromaticite speculaire Q14 : pente exacte `s_c = <tilde_I_c, p_hat> / <p_hat, p_hat>`
        # sur le lobe speculaire projete (immunisee a l'albedo diffus ET aux offsets constants!)
        p_norm2 = float(w_sol @ ata @ w_sol)
        if f0_tot > 0.01 and r2_eff > 0.15 and p_norm2 > 1e-10:
            s_rgb = np.maximum(0.0, (w_sol @ acc_diag_l[r]) / p_norm2)
            # Verification de la fiabilite chromatique (energie speculaire significative)
            chroma_r = _normaliser_chroma(s_rgb)
            chroma_spec[r] = chroma_r
            chroma_conf = float(np.clip(r2_eff * min(f0_tot / 0.05, 1.0), 0.0, 1.0))
            chroma_conf_all[r] = chroma_conf

            # Score metallique Q14 : combine F0 eleve, faible diffus relatif et teinte speculaire non blanche
            s_f0 = _sigmoid((f0_tot - 0.18) / 0.06)
            s_f0_soft = _sigmoid((f0_tot - 0.06) / 0.025)
            ratio_d = a_lum_r / max(f0_tot, 1e-4)
            s_nodiff = _sigmoid((0.35 - ratio_d) / 0.15)
            blanc = np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0])
            sat_spec = float(np.linalg.norm(chroma_r.astype(np.float64) - blanc) * np.sqrt(1.5))
            s_chr = _sigmoid((sat_spec - 0.09) / 0.04)
            score_m = max(s_f0 * (0.45 + 0.55 * s_nodiff), 0.85 * s_chr * s_f0_soft * s_nodiff)
            score_metal[r] = float(np.clip(score_m * np.sqrt(max(r2_eff, 0.0)), 0.0, 1.0))
        else:
            chroma_spec[r] = np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0], dtype=np.float32)
            chroma_conf_all[r] = 0.0
            score_metal[r] = 0.0

        # Sur un metal nu (score_metal eleve), la queue GGX pollue les pentes lambertiennes (theta_h >= 25 deg)
        if score_metal[r] > 0.35:
            atten_rel = float(np.clip((0.55 - score_metal[r]) / 0.20, 0.0, 1.0))
            energie_relief[r] *= atten_rel
            relief_spec[r] *= atten_rel

    diagnostics: dict[str, Any] = {
        "n_vues": int(n_vues),
        "alphas_ggx": list(cfg.alphas_ggx),
        "bandes_cycles_mm": [list(b) for b in cfg.bandes_cycles_mm],
        "r2_spec": r2_spec_all,
        "chroma_conf": chroma_conf_all,
        "albedo_lum": albedo_lum_all,
        "spec_resid_rms": spec_resid_all,
        "plancher_bruit_spec": cfg.plancher_bruit_spec,
        "plancher_bruit_relief": cfg.plancher_bruit_relief,
    }
    return DescripteursRegions(
        n_regions=R,
        profil_speculaire=profil_spec,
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
    """Calcule la representation unifiee BRDF + Q14 + micro-relief 2,5D par region (multi-vues V>=1)."""
    obs_list = [observations] if isinstance(observations, ObservationVue) else list(observations)
    if not obs_list:
        raise ValueError("observations ne peut pas etre vide")
    accum = creer_accumulateurs_descripteurs(decoupage, config)
    for obs in obs_list:
        _agrementer_accumulateurs_region(
            obs=obs,
            decoupage=decoupage,
            cfg=accum.cfg,
            acc_ata=accum.acc_ata,
            acc_aty_lum=accum.acc_aty_lum,
            acc_y2_lum=accum.acc_y2_lum,
            acc_a_lum_sum=accum.acc_a_lum_sum,
            acc_n_obs=accum.acc_n_obs,
            acc_occ_sum=accum.acc_occ_sum,
            acc_graz_sum=accum.acc_graz_sum,
            acc_th_bins=accum.acc_th_bins,
            acc_px_count=accum.acc_px_count,
            acc_diag_l=accum.acc_diag_l,
            acc_relief_sum=accum.acc_relief_sum,
            acc_relief_e_sum=accum.acc_relief_e_sum,
            acc_relief_w=accum.acc_relief_w,
        )
        accum.n_vues += 1
    return finaliser_descripteurs_regions(accum)


def sauvegarder_cache_descripteurs(chemin: str | Path, desc: DescripteursRegions) -> Path:
    """Sauvegarde atomique compacte (.npz) des descripteurs de regions."""
    cible = Path(chemin)
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_suffix(cible.suffix + ".tmp.npz")

    meta: dict[str, Any] = {}
    extra_arrays: dict[str, np.ndarray] = {}
    for k, v in desc.diagnostics.items():
        if isinstance(v, np.ndarray):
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
    """Charge un cache compact (.npz) de descripteurs de regions."""
    with np.load(Path(chemin), allow_pickle=False) as data:
        meta = json.loads(str(data["meta_json"][0]))
        diagnostics: dict[str, Any] = dict(meta)
        for k in data.files:
            if k.startswith("diag__"):
                diagnostics[k[6:]] = data[k].astype(np.float32, copy=False)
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

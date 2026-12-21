# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Statistiques de phase d'ondelettes orientees (WPHC) invariantes en rotation sur `M_micro` (0 parametre, 100 % aveugle couleur).

Separe des micro-reliefs de meme variance RMS de pentes :
- tissage / maille croisee : forte harmonique angulaire m=4 (symetrie 90 deg)
- caoutchouc nervure / lacet : forte harmonique m=2 (anisotropie uniaxiale) + forte coherence inter-echelles
- cuir graine / daim : isotrope (m=0 dominant, m=2 et m=4 faibles)
- caoutchouc lisse / plastique / imprime plat : energie quasi nulle a toutes les echelles
"""

from __future__ import annotations

import math

import numpy as np
from scipy import ndimage


def _morlet_kernel_2d(sigma: float, theta: float, freq: float) -> np.ndarray:
    rad = int(max(3, math.ceil(3.0 * sigma)))
    yy, xx = np.mgrid[-rad : rad + 1, -rad : rad + 1].astype(np.float64)
    xr = xx * math.cos(theta) + yy * math.sin(theta)
    yr = -xx * math.sin(theta) + yy * math.cos(theta)
    env = np.exp(-0.5 * (xr * xr + (0.75 * yr) ** 2) / max(sigma * sigma, 1e-6))
    wave = np.exp(1j * 2.0 * math.pi * freq * xr)
    # Soustraction de la moyenne complexe pour admissibilite exacte (zero reponse sur champ constant)
    c_dc = (env * wave).sum() / max(env.sum(), 1e-12)
    psi = env * (wave - c_dc)
    psi /= max(float(np.sum(np.abs(psi))), 1e-12)
    return psi


def _fft_convolve_2d(img: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Convolution 2D complexe rapide par FFT (O(HW log HW))."""
    h, w = img.shape
    kh, kw = kernel.shape
    ph = 1 << (h + kh - 1).bit_length()
    pw = 1 << (w + kw - 1).bit_length()
    F_img = np.fft.rfft2(img, s=(ph, pw)) if not np.iscomplexobj(img) else np.fft.fft2(img, s=(ph, pw))
    if not np.iscomplexobj(img):
        # Kernel est complexe : utiliser fft2 complete
        F_img = np.fft.fft2(img, s=(ph, pw))
    F_ker = np.fft.fft2(kernel, s=(ph, pw))
    conv = np.fft.ifft2(F_img * F_ker)
    oy, ox = kh // 2, kw // 2
    return conv[oy : oy + h, ox : ox + w]


def _smooth_masked(img: np.ndarray, mask_f: np.ndarray, den_cache: np.ndarray, sigma: float) -> np.ndarray:
    num = ndimage.gaussian_filter(img * mask_f, sigma=sigma, mode="constant", cval=0.0)
    return np.divide(num, den_cache, out=np.zeros_like(num), where=den_cache > 1e-9)


def extract_wphc_descriptors(
    g1: np.ndarray,
    g2: np.ndarray,
    s_shadow: np.ndarray,
    mask: np.ndarray,
    pas_mm: float,
    *,
    scales_mm: tuple[float, ...] = (0.45, 0.90, 1.80, 3.60),
    n_orient: int = 12,
    pool_sigma_mm: float = 2.0,
) -> np.ndarray:
    """Calcule une carte dense `[H, W, D_wphc]` d'invariants d'ondelettes orientees + harmoniques de phase.

    Entrees : `(g1, g2, s_shadow)` issus de F1-4 (strictement sans couleur).
    Invariance en rotation 2D garantie par transformation de Fourier angulaire (harmoniques m = 0, 2, 4).
    """
    mask_b = np.asarray(mask, dtype=bool)
    mask_f = mask_b.astype(np.float64)
    # Champ complexe intrinseque de pente + divergence/magnitude + ombre
    g1_c = np.where(mask_b, np.asarray(g1, dtype=np.float64), 0.0)
    g2_c = np.where(mask_b, np.asarray(g2, dtype=np.float64), 0.0)
    sh_c = np.where(mask_b, np.asarray(s_shadow, dtype=np.float64), 0.0)

    # Signal scalaire de pente normale-equivalente et magnitude de gradient
    g_mag = np.hypot(g1_c, g2_c)
    pool_sig = max(2.0, float(pool_sigma_mm) / max(float(pas_mm), 1e-4))
    den_pool = ndimage.gaussian_filter(mask_f, sigma=pool_sig, mode="constant", cval=0.0)

    thetas = np.linspace(0.0, math.pi, n_orient, endpoint=False)
    h, w = mask_b.shape
    feats: list[np.ndarray] = []

    # Pour la convolution FFT, on pre-calcule les FFT des champs scalaires (g1, g2, g_mag, sh)
    # En fait : projetons le champ vectoriel (g1, g2) le long de chaque direction theta : g_theta = g1 cos(t) + g2 sin(t) !
    # C'est exactement la derivee directionnelle de la micro-hauteur h dans la direction theta !
    # Et la derivee perpendiculaire : g_perp = -g1 sin(t) + g2 cos(t).
    # C'est 100% EQUIVARIANT en rotation 2D : tourner l'image de delta_theta decale simplement l'indice theta !
    prev_mod: np.ndarray | None = None
    prev_wav: np.ndarray | None = None

    for j, smm in enumerate(scales_mm):
        sig_px = max(1.2, float(smm) / max(float(pas_mm), 1e-4))
        freq = 0.35 / sig_px  # ondelette de Morlet accordee a la periode ~2.85 * sigma
        # Enveloppe FFT partagee pour cette echelle
        rad = int(max(3, math.ceil(3.0 * sig_px)))
        kh = kw = 2 * rad + 1
        ph = 1 << (h + kh - 1).bit_length()
        pw = 1 << (w + kw - 1).bit_length()
        F_g1 = np.fft.fft2(g1_c, s=(ph, pw))
        F_g2 = np.fft.fft2(g2_c, s=(ph, pw))
        F_sh = np.fft.fft2(sh_c, s=(ph, pw))
        oy, ox = kh // 2, kw // 2

        mod_o = np.empty((n_orient, h, w), dtype=np.float64)
        mod_sh_o = np.empty((n_orient, h, w), dtype=np.float64)
        wav_o = np.empty((n_orient, h, w), dtype=np.complex128)

        for oi, th in enumerate(thetas):
            psi = _morlet_kernel_2d(sig_px, th, freq)
            F_psi = np.fft.fft2(psi, s=(ph, pw))
            # Derivee directionnelle g_theta = g1 cos(th) + g2 sin(th) filtree par Morlet orientee th
            F_gt = math.cos(th) * F_g1 + math.sin(th) * F_g2
            w_gt = np.fft.ifft2(F_gt * F_psi)[oy : oy + h, ox : ox + w]
            w_sh = np.fft.ifft2(F_sh * F_psi)[oy : oy + h, ox : ox + w]
            wav_o[oi] = w_gt
            mod_o[oi] = np.abs(w_gt)
            mod_sh_o[oi] = np.abs(w_sh)

        # Puissance locale par orientation
        e_o = np.stack([_smooth_masked(mod_o[oi], mask_f, den_pool, pool_sig) for oi in range(n_orient)], axis=0)
        e2_o = np.stack([_smooth_masked(mod_o[oi] ** 2, mask_f, den_pool, pool_sig) for oi in range(n_orient)], axis=0)
        esh_o = np.stack([_smooth_masked(mod_sh_o[oi], mask_f, den_pool, pool_sig) for oi in range(n_orient)], axis=0)

        # Harmoniques angulaires invariantes en rotation (m=0 isotrope, m=2 uniaxial, m=4 maille croisee 90 deg)
        # Note : thetas couvre [0, pi) -> exp(i * 2 * k * theta) avec k=1 donne m=2 (periode pi), k=2 donne m=4 (periode pi/2)
        c0 = e_o.mean(axis=0)
        c0_sq = np.sqrt(np.maximum(e2_o.mean(axis=0), 0.0))
        ang_m2 = np.abs((e_o * np.exp(2j * thetas)[:, None, None]).mean(axis=0))
        ang_m4 = np.abs((e_o * np.exp(4j * thetas)[:, None, None]).mean(axis=0))
        rel_m2 = ang_m2 / (c0 + 0.02)
        rel_m4 = ang_m4 / (c0 + 0.02)

        sh_m0 = esh_o.mean(axis=0)
        sh_m2 = np.abs((esh_o * np.exp(2j * thetas)[:, None, None]).mean(axis=0)) / (sh_m0 + 0.02)

        # Kurtosis / spikiness locale : rapport L2/L1 (separe motif periodique lisse vs creux aigus/coutures)
        spikiness = c0_sq / (c0 + 0.02)

        feats.extend([
            np.log1p(20.0 * c0),
            np.log1p(20.0 * c0_sq),
            rel_m2,
            rel_m4,
            np.log1p(20.0 * sh_m0),
            sh_m2,
            np.clip(spikiness, 0.0, 4.0) / 4.0,
        ])

        # Harmoniques de phase inter-echelles (WPHC) : covariance entre |W_{j-1, th}| et W_{j, th} (et |W_{j, th}|)
        if prev_mod is not None and prev_wav is not None:
            cross_mod = np.empty((n_orient, h, w), dtype=np.float64)
            cross_ph = np.empty((n_orient, h, w), dtype=np.float64)
            for oi in range(n_orient):
                # Covariance d'enveloppe inter-echelles (texture structuree vs bruit gaussien)
                m_prev = _smooth_masked(prev_mod[oi], mask_f, den_pool, pool_sig)
                m_cur = e_o[oi]
                cov_m = _smooth_masked((prev_mod[oi] - m_prev) * (mod_o[oi] - m_cur), mask_f, den_pool, pool_sig)
                s_prev = np.sqrt(np.maximum(_smooth_masked((prev_mod[oi] - m_prev) ** 2, mask_f, den_pool, pool_sig), 1e-10))
                s_cur = np.sqrt(np.maximum(_smooth_masked((mod_o[oi] - m_cur) ** 2, mask_f, den_pool, pool_sig), 1e-10))
                cross_mod[oi] = cov_m / (s_prev * s_cur + 2e-3)
                # Harmonique de phase Re< |W_{j-1}|, W_j > normalisee (detecte les aretes/nervures asymetriques)
                ph_cov = _smooth_masked(prev_mod[oi] * np.real(wav_o[oi]), mask_f, den_pool, pool_sig)
                cross_ph[oi] = ph_cov / (s_prev * s_cur + 2e-3)

            feats.extend([
                cross_mod.mean(axis=0),
                np.abs((cross_mod * np.exp(2j * thetas)[:, None, None]).mean(axis=0)),
                np.abs(cross_ph).mean(axis=0),
            ])

        prev_mod = mod_o
        prev_wav = wav_o

    # Ajout des statistiques de base de s_shadow et |g|
    feats.extend([
        np.log1p(10.0 * _smooth_masked(g_mag, mask_f, den_pool, pool_sig)),
        np.log1p(15.0 * _smooth_masked(sh_c, mask_f, den_pool, pool_sig)),
    ])

    out = np.stack(feats, axis=-1).astype(np.float32)
    out[~mask_b] = 0.0
    return out

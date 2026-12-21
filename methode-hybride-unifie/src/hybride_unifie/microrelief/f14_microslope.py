# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Extracteur lineaire hors-speculaire de micro-pentes et ombres (Lemme F1-4, strictement aveugle a la couleur).

Points mathematiques garantis et testes (D0) :
1. Calibration globale robuste Huber / mediane alternee des M gains LED par (site, vue), stricte P8.
2. Estimation de l'albedo diffus `rho_v(x)` par (pixel, vue) hors reflet (quartile Q40).
3. Regression lineaire 3x3 fermee (sans LAPACK ni cuSOLVER) sur la base non normalisee `[nl, l1, l2]` :
   `y_o = alpha * nl + G1 * l1 + G2 * l2`, ou `G = rho * g_micro + G_spec + rho * g_mesh_err`.
4. Soustraction de la composante lisse affine locale `[1, rho_v]` a echelle `sigma_mm = 1.0 mm` (FWHM 2.35 mm)
   AVANT toute division par `rho_v(x)` : annule exactement tout faux micro-relief sur un imprime plat
   mat, satine ou brillant meme avec une erreur de normale de maillage de 5 a 10 deg et un contraste 100:1.
5. Meme soustraction affine `[1, rho_v]` sur le residu lineaire `r_o(x)` avant calcul de `s_shadow = MAD_o`.
6. Repere tangent aligne sur la camera `(t1, t2)` (sans singularite de pole sur surface courbe) +
   descripteurs locaux multi-echelles invariants en rotation (valeurs propres du tenseur de structure + energie orientee).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import ndimage

from hybride_unifie.microrelief.io_scene import (
    FLAG_LED_EXCLUDED,
    FLAG_NL_NEG,
    FLAG_SATURATED,
    FLAG_SHADOW,
    FLAG_TURNTABLE_SHADOW,
    normalize_rows,
)

SEUIL_OFF_SPEC_DEG = 15.0
SEUIL_CALIB_OFF_SPEC_DEG = 20.0
GAIN_BOUNDS = (0.35, 2.80)
KAPPA_SLOPE_DEFAULT = 3.0
KAPPA_SHADOW_DEFAULT = 8.0


def _nanquantile_axis1(arr: np.ndarray, q: float) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float64)
    fini = np.isfinite(a)
    n = fini.sum(axis=1)
    sorted_a = np.sort(np.where(fini, a, np.inf), axis=1)
    pos = float(q) * np.maximum(n - 1, 0)
    lo = np.floor(pos).astype(np.int64)
    hi = np.ceil(pos).astype(np.int64)
    frac = pos - lo
    idx0 = np.arange(a.shape[0])
    with np.errstate(invalid="ignore"):
        v_lo = sorted_a[idx0, lo]
        v_hi = sorted_a[idx0, hi]
        return np.where(n > 0, v_lo + frac * (v_hi - v_lo), np.nan)


def _solve_3x3_closed(A: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Solveur 3x3 symetrique ferme par cofacteurs (zero LAPACK / zero cuSOLVER)."""
    a00, a01, a02 = A[:, 0, 0], A[:, 0, 1], A[:, 0, 2]
    a11, a12, a22 = A[:, 1, 1], A[:, 1, 2], A[:, 2, 2]
    c00 = a11 * a22 - a12 * a12
    c01 = a02 * a12 - a01 * a22
    c02 = a01 * a12 - a02 * a11
    c11 = a00 * a22 - a02 * a02
    c12 = a01 * a02 - a00 * a12
    c22 = a00 * a11 - a01 * a01
    det = a00 * c00 + a01 * c01 + a02 * c02
    trace = a00 + a11 + a22
    well = np.isfinite(det) & (det > 1e-9 * np.maximum(trace, 1e-30) ** 3)
    inv_det = np.where(well, 1.0 / np.where(well, det, 1.0), np.nan)
    x = np.stack([
        c00 * b[:, 0] + c01 * b[:, 1] + c02 * b[:, 2],
        c01 * b[:, 0] + c11 * b[:, 1] + c12 * b[:, 2],
        c02 * b[:, 0] + c12 * b[:, 1] + c22 * b[:, 2],
    ], axis=1) * inv_det[:, None]
    return x, well


def _gaussian_smooth_masked(img: np.ndarray, mask: np.ndarray, sigma_px: float) -> np.ndarray:
    """Lissage gaussien normalise ignorant strictement les pixels hors `mask` (zero fuite de bord)."""
    m = mask.astype(np.float64)
    val = np.where(mask, img, 0.0).astype(np.float64)
    num = ndimage.gaussian_filter(val, sigma=sigma_px, mode="constant", cval=0.0)
    den = ndimage.gaussian_filter(m, sigma=sigma_px, mode="constant", cval=0.0)
    return np.divide(num, den, out=np.zeros_like(num), where=den > 1e-9)


def _schur_huber_gains(
    y: np.ndarray,
    mask: np.ndarray,
    u_init: np.ndarray,
    a_init: np.ndarray,
    huber_delta: float = 0.08,
    n_irls: int = 5,
) -> tuple[np.ndarray, np.ndarray]:
    """Moindres carres ponderes Huber (complement de Schur) pour `y_{i,m} = u_m + a_i`."""
    n_rows, n_leds = y.shape
    u = u_init.copy()
    a = a_init.copy()
    y0 = np.where(mask, y, 0.0)

    for _ in range(n_irls):
        res = np.where(mask, y0 - u[None, :] - a[:, None], 0.0)
        abs_r = np.abs(res)
        w = np.where(mask, np.where(abs_r <= huber_delta, 1.0, huber_delta / np.maximum(abs_r, 1e-12)), 0.0)
        w_row = w.sum(axis=1)
        active = w_row > 1e-9
        if not active.any():
            break
        w_a = w[active]
        y_a = y0[active]
        wr = w_row[active]

        # Elimination de a_i : a_i = (sum_m w_im (y_im - u_m)) / wr_i
        # Systeme normal sur u : (diag(sum_i w_im) - W^T diag(1/wr) W) u = sum_i w_im (y_im - mean_y_i)
        mean_y = (w_a * y_a).sum(axis=1) / wr
        w_col = w_a.sum(axis=0)
        ws = w_a / np.sqrt(wr)[:, None]
        K = np.diag(w_col) - ws.T @ ws
        rhs = (w_a * (y_a - mean_y[:, None])).sum(axis=0)

        # Contrainte sum(u) = 0 sur les LED observees
        seen = w_col > 1e-9
        if seen.sum() < 2:
            break
        K_s = K[np.ix_(seen, seen)]
        rhs_s = rhs[seen]
        # Petite regularisation sur le noyau constant [1, ..., 1]
        reg = 1e-6 * float(np.trace(K_s)) / max(int(seen.sum()), 1)
        K_s = K_s + reg * np.ones_like(K_s)
        u_s = np.linalg.solve(K_s, rhs_s)
        u_s -= u_s.mean()
        u = np.zeros(n_leds, dtype=np.float64)
        u[seen] = u_s
        a = np.zeros(n_rows, dtype=np.float64)
        a[active] = mean_y - (w_a @ u) / wr

    return u, a


def calibrate_led_gains(
    obs_list: list[dict[str, Any]],
    n_leds: int,
    *,
    off_spec_deg: float = SEUIL_CALIB_OFF_SPEC_DEG,
    seuil_nl: float = 0.25,
    seuil_nv: float = 0.20,
    max_rows_per_view: int = 8000,
    huber_delta: float = 0.08,
) -> np.ndarray:
    """Calibre les M gains relatifs des LED sur une liste d'observations de vues (P8 strict, par (site, vue))."""
    n_leds = int(n_leds)
    gains_one = np.ones(n_leds, dtype=np.float64)
    chunks_y, chunks_ok = [], []
    bad_bits = FLAG_SHADOW | FLAG_NL_NEG | FLAG_SATURATED | FLAG_LED_EXCLUDED | FLAG_TURNTABLE_SHADOW

    for ob in obs_list:
        rvb = np.asarray(ob["rvb"], dtype=np.float64)
        n_pts = len(rvb)
        if n_pts == 0:
            continue
        step = max(1, int(math.ceil(n_pts / max_rows_per_view)))
        sl = slice(0, n_pts, step)
        lum = rvb[sl].mean(axis=-1)
        E = np.asarray(ob["E"][sl], dtype=np.float64)
        nl = np.asarray(ob["nl"][sl], dtype=np.float64)
        nv = np.asarray(ob["nv"][sl], dtype=np.float64)
        th = np.asarray(ob["theta_h"][sl], dtype=np.float64)
        flags = np.asarray(ob["flags"][sl], dtype=np.uint8)

        ok = (
            ((flags & bad_bits) == 0)
            & (th >= off_spec_deg)
            & (nl >= seuil_nl)
            & (nv[:, None] >= seuil_nv)
            & (E > 0.0)
            & (lum > 3e-4)
            & np.isfinite(lum)
            & np.isfinite(E)
            & np.isfinite(nl)
        )
        rows = ok.sum(axis=1) >= 4
        if not rows.any():
            continue
        ok_r = ok[rows]
        with np.errstate(divide="ignore", invalid="ignore"):
            y_r = np.where(ok_r, np.log(lum[rows] / (E[rows] * nl[rows])), np.nan)
        chunks_y.append(y_r)
        chunks_ok.append(ok_r)

    if not chunks_y:
        return gains_one

    y = np.concatenate(chunks_y, axis=0)
    ok = np.concatenate(chunks_ok, axis=0)
    if len(y) > 25_000:
        st = int(math.ceil(len(y) / 25_000))
        y, ok = y[::st], ok[::st]

    u = np.zeros(n_leds, dtype=np.float64)
    a = np.zeros(len(y), dtype=np.float64)

    # 3 passes de mediane alternee sur toutes les observations valides hors reflet (jamais de suppression d'une LED)
    for _ in range(3):
        a = _nanquantile_axis1(np.where(ok, y - u[None, :], np.nan), 0.45)
        a = np.where(np.isfinite(a), a, 0.0)
        rem = y - a[:, None]
        for m in range(n_leds):
            km = ok[:, m]
            if km.any():
                u[m] = float(np.median(rem[km, m]))
        seen = ok.sum(axis=0) > 0
        if not seen.any():
            return gains_one
        u[seen] -= u[seen].mean()
        u[~seen] = 0.0

    # Troncature douce uniquement pour les vrais outliers (queues speculaires > +0.06 ou ombres < -0.06)
    res = np.where(ok, y - u[None, :] - a[:, None], np.nan)
    q15 = np.minimum(_nanquantile_axis1(res, 0.15), -0.06)
    q75 = np.maximum(_nanquantile_axis1(res, 0.75), 0.06)
    with np.errstate(invalid="ignore"):
        keep = ok & (res >= q15[:, None]) & (res <= q75[:, None])
    # Garantir qu'aucune LED observee n'est videe par la troncature
    for m in range(n_leds):
        if ok[:, m].any() and not keep[:, m].any():
            keep[:, m] = ok[:, m]
    too_few = keep.sum(axis=1) < 3
    keep[too_few] = ok[too_few]

    # Raffinement Huber IRLS exact sur le masque robuste
    u, _ = _schur_huber_gains(y, keep, u, a, huber_delta=huber_delta, n_irls=6)
    return np.clip(np.exp(u), GAIN_BOUNDS[0], GAIN_BOUNDS[1]).astype(np.float64)


def camera_aligned_tangent_frame(normals: np.ndarray, R_cam: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Repere tangent `(t1, t2)` aligne sur l'axe horizontal de la camera (zero singularite de pole)."""
    ex = np.asarray(R_cam[:, 0], dtype=np.float64)  # droite camera dans le repere maillage
    ey = np.asarray(R_cam[:, 1], dtype=np.float64)  # bas camera dans le repere maillage
    proj_x = ex[None, :] - (normals @ ex)[:, None] * normals
    nrm_x = np.linalg.norm(proj_x, axis=1, keepdims=True)
    # Secours extremement rare (si normale parallele a ex) : projeter ey
    fallback = ey[None, :] - (normals @ ey)[:, None] * normals
    t1 = np.where(nrm_x > 1e-3, proj_x, fallback)
    t1 = normalize_rows(t1)
    t2 = np.cross(normals, t1)
    # Orienter t2 vers le bas de l'image (+ey) pour une convention image coherente
    flip = (t2 @ ey) < 0.0
    t2[flip] *= -1.0
    return t1, t2


def extract_f14_view(
    obs: dict[str, Any],
    geom: dict[str, Any],
    gains: np.ndarray,
    *,
    normal_key: str = "normals_macro",
    off_spec_deg: float = SEUIL_OFF_SPEC_DEG,
    seuil_nl: float = 0.20,
    seuil_nv: float = 0.15,
    sigma_mm: float = 1.0,
    drop_top_quartile: bool = True,
    kappa_slope: float = KAPPA_SLOPE_DEFAULT,
    kappa_shadow: float = KAPPA_SHADOW_DEFAULT,
) -> dict[str, Any]:
    """Extrait les cartes 2D aveugles a la couleur `(g1, g2, s_shadow)` et `M_micro` d'une vue (Lemme F1-4).

    Retourne sur la boite englobante `(Hb, Wb)` :
    - `g1`, `g2`: `[Hb, Wb]` float32 (micro-pentes sans couleur, tangentes alignees camera)
    - `s_shadow`: `[Hb, Wb]` float32 (MAD relatif des residus d'ombres/crevasses hors-speculaires)
    - `m_micro`: `[Hb, Wb, 3]` float32 dans `[0, 1]` pret pour DINOv2/CNN :
        `[0.5 + 0.5*tanh(k_g*g1), 0.5 + 0.5*tanh(k_g*g2), tanh(k_s*s_shadow)]`
    - `valid_f14`: `[Hb, Wb]` bool
    - `rho_v`: `[Hb, Wb]` float32 (albedo diffus estime par vue, utilise uniquement pour diagnostic / P1, jamais dans `m_micro`)
    - `t1`, `t2`: `[N_hit, 3]` repere tangent pour fusion multi-vues 3D
    """
    # Eviter de dupliquer rvb [N, M, 3] en float64 (~360 Mo sur sneakers d4) : luminance directe en float32 puis float64
    gains_f = np.asarray(gains, dtype=np.float32)
    lum = np.asarray(obs["rvb"], dtype=np.float32).mean(axis=-1) / gains_f[None, :]
    E = np.asarray(obs["E"], dtype=np.float32)
    l_dir = np.asarray(obs["l"], dtype=np.float32)
    nl = np.asarray(obs["nl"], dtype=np.float32)
    nv = np.asarray(obs["nv"], dtype=np.float32)
    th = np.asarray(obs["theta_h"], dtype=np.float32)
    flags = np.asarray(obs["flags"], dtype=np.uint8)
    normals = np.asarray(geom[normal_key], dtype=np.float64)
    R_cam = np.asarray(obs["R_cam"], dtype=np.float64)

    n_pts, n_leds = E.shape
    hb, wb = geom["mask"].shape
    hy, hx = geom["hit_y"], geom["hit_x"]
    pas_mm = float(geom["pas_mm"])

    bad_bits = FLAG_SHADOW | FLAG_NL_NEG | FLAG_SATURATED | FLAG_LED_EXCLUDED | FLAG_TURNTABLE_SHADOW
    ok_geom = (
        ((flags & bad_bits) == 0)
        & (nl >= max(seuil_nl - 0.05, 0.05))
        & (nv[:, None] >= seuil_nv)
        & (E > 1e-12)
        & np.isfinite(lum)
        & np.isfinite(nl)
    )

    # Poids geometriques lisses C^2 en theta_h et n.l : suppriment totalement les fausses marches d'iso-theta_h
    # sur les surfaces courbes/satinees et garantissent que le masque de LED ne depend jamais de l'albedo rho !
    def _smoothstep(u: np.ndarray) -> np.ndarray:
        t = np.clip(u, 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)

    th_lo = max(off_spec_deg - 3.0, 8.0)   # 12 deg par defaut
    th_hi = off_spec_deg + 13.0            # 28 deg par defaut
    w_th = _smoothstep((th - th_lo) / max(th_hi - th_lo, 1.0)) ** 2
    w_nl = _smoothstep((nl - max(seuil_nl - 0.05, 0.05)) / 0.15)
    w_led = np.where(ok_geom, w_th * w_nl, np.float32(0.0)).astype(np.float32)

    # Repli doux uniquement si un pixel a une somme de poids quasi nulle (toutes LED dans le cone speculaire)
    weak = (w_led > 1e-4).sum(axis=1) < 4
    if weak.any():
        w_th_fb = _smoothstep((th[weak] - 6.0) / 14.0) ** 2
        w_led[weak] = np.where(ok_geom[weak], w_th_fb * w_nl[weak], np.float32(0.0)).astype(np.float32)

    ok_off = w_led > 1e-4
    y_irrad = np.where(ok_off, lum / np.maximum(E, np.float32(1e-12)), np.float32(0.0))

    # Repere tangent aligne camera
    t1, t2 = camera_aligned_tangent_frame(normals, R_cam)
    t1_f, t2_f = t1.astype(np.float32), t2.astype(np.float32)
    l1 = (l_dir * t1_f[:, None, :]).sum(axis=-1)
    l2 = (l_dir * t2_f[:, None, :]).sum(axis=-1)

    # Regression lineaire ponderee 3x3 NON NORMALISEE par accumulation directe (evite de materialiser B_raw [N, M, 3])
    b0 = np.where(ok_off, nl, np.float32(0.0))
    b1 = np.where(ok_off, l1, np.float32(0.0))
    b2 = np.where(ok_off, l2, np.float32(0.0))
    ATA = np.empty((n_pts, 3, 3), dtype=np.float64)
    ATA[:, 0, 0] = (w_led * b0 * b0).sum(axis=1, dtype=np.float64)
    ATA[:, 0, 1] = ATA[:, 1, 0] = (w_led * b0 * b1).sum(axis=1, dtype=np.float64)
    ATA[:, 0, 2] = ATA[:, 2, 0] = (w_led * b0 * b2).sum(axis=1, dtype=np.float64)
    ATA[:, 1, 1] = (w_led * b1 * b1).sum(axis=1, dtype=np.float64)
    ATA[:, 1, 2] = ATA[:, 2, 1] = (w_led * b1 * b2).sum(axis=1, dtype=np.float64)
    ATA[:, 2, 2] = (w_led * b2 * b2).sum(axis=1, dtype=np.float64)
    ATy = np.stack([
        (w_led * b0 * y_irrad).sum(axis=1, dtype=np.float64),
        (w_led * b1 * y_irrad).sum(axis=1, dtype=np.float64),
        (w_led * b2 * y_irrad).sum(axis=1, dtype=np.float64),
    ], axis=1)
    coef, well = _solve_3x3_closed(ATA, ATy)
    well &= (ok_off.sum(axis=1) >= 4) & np.isfinite(coef).all(axis=1) & (coef[:, 0] > 0.0)

    alpha = np.where(well, coef[:, 0], 0.0)  # albedo diffus par (pixel, vue)
    G1 = np.where(well, coef[:, 1], 0.0)
    G2 = np.where(well, coef[:, 2], 0.0)

    # Residu lineaire non normalise par LED en float32
    c0_f = alpha.astype(np.float32)[:, None]
    c1_f = G1.astype(np.float32)[:, None]
    c2_f = G2.astype(np.float32)[:, None]
    res_led = np.where(ok_off & well[:, None], y_irrad - (c0_f * b0 + c1_f * b1 + c2_f * b2), np.float32(0.0))

    # Placement sur la grille 2D (Hb, Wb) pour soustraction affine locale [1, rho_v] a sigma_mm
    valid_map = np.zeros((hb, wb), dtype=bool)
    rho_map = np.zeros((hb, wb), dtype=np.float64)
    G1_map = np.zeros((hb, wb), dtype=np.float64)
    G2_map = np.zeros((hb, wb), dtype=np.float64)
    valid_map[hy[well], hx[well]] = True
    rho_map[hy[well], hx[well]] = alpha[well]
    G1_map[hy[well], hx[well]] = G1[well]
    G2_map[hy[well], hx[well]] = G2[well]

    sigma_px = max(1.5, float(sigma_mm) / max(pas_mm, 1e-4))
    rho_med = float(np.median(alpha[well])) if well.any() else 1.0
    eps_rho = max(0.03 * rho_med, 1e-6)
    reg_var = 1e-10 * (max(rho_med, 1e-6) ** 2)

    mu_rho = _gaussian_smooth_masked(rho_map, valid_map, sigma_px)
    drho = np.where(valid_map, rho_map - mu_rho, 0.0)
    var_rho = _gaussian_smooth_masked(drho * drho, valid_map, sigma_px)

    def _affine_hp_2d(field: np.ndarray, f_mask: np.ndarray) -> np.ndarray:
        mu_f = _gaussian_smooth_masked(field, f_mask, sigma_px)
        df = np.where(f_mask, field - mu_f, 0.0)
        cov = _gaussian_smooth_masked(df * drho, f_mask, sigma_px)
        beta = np.where(f_mask, cov / (var_rho + reg_var), 0.0)
        return np.where(f_mask, df - beta * drho, 0.0)

    G1_hp = _affine_hp_2d(G1_map, valid_map)
    G2_hp = _affine_hp_2d(G2_map, valid_map)

    denom_map = rho_map + eps_rho
    g1_map = np.where(valid_map, G1_hp / denom_map, 0.0)
    g2_map = np.where(valid_map, G2_hp / denom_map, 0.0)

    # Canal s_shadow : soustraction affine [1, rho_v] sur chaque residu LED AVANT division par rho_v * nl
    rel_res_abs = np.full((n_pts, n_leds), np.nan, dtype=np.float64)
    r_grid = np.zeros((hb, wb), dtype=np.float64)
    m_grid = np.zeros((hb, wb), dtype=bool)
    for m in range(n_leds):
        ok_m = ok_off[:, m] & well
        if not ok_m.any():
            continue
        r_grid.fill(0.0)
        m_grid.fill(False)
        r_grid[hy[ok_m], hx[ok_m]] = res_led[ok_m, m]
        m_grid[hy[ok_m], hx[ok_m]] = True
        r_hp = _affine_hp_2d(r_grid, m_grid)
        vals = r_hp[hy[ok_m], hx[ok_m]]
        scale_m = alpha[ok_m] * nl[ok_m, m] + eps_rho
        rel_res_abs[ok_m, m] = np.abs(vals) / scale_m

    mad_pts = 1.4826 * _nanquantile_axis1(rel_res_abs, 0.50)
    mad_pts = np.where(well & np.isfinite(mad_pts), mad_pts, 0.0)
    s_map = np.zeros((hb, wb), dtype=np.float64)
    s_map[hy[well], hx[well]] = mad_pts[well]

    # Remplissage propre des pixels du masque sans hit ou sans F1-4 valide (pour eviter les bords noirs dans DINOv2)
    mask_obj = geom["mask"]
    fill_needed = mask_obj & ~valid_map
    if fill_needed.any() and valid_map.any():
        nn_idx = ndimage.distance_transform_edt(~valid_map, return_indices=True)[1]
        g1_map[fill_needed] = g1_map[nn_idx[0][fill_needed], nn_idx[1][fill_needed]]
        g2_map[fill_needed] = g2_map[nn_idx[0][fill_needed], nn_idx[1][fill_needed]]
        s_map[fill_needed] = s_map[nn_idx[0][fill_needed], nn_idx[1][fill_needed]]

    # Carte 3 canaux dans [0, 1] strictement aveugle a la couleur (fond neutre = [0.5, 0.5, 0.0])
    m_micro = np.zeros((hb, wb, 3), dtype=np.float32)
    m_micro[..., 0] = np.where(mask_obj, 0.5 + 0.5 * np.tanh(kappa_slope * g1_map), 0.5)
    m_micro[..., 1] = np.where(mask_obj, 0.5 + 0.5 * np.tanh(kappa_slope * g2_map), 0.5)
    m_micro[..., 2] = np.where(mask_obj, np.tanh(kappa_shadow * s_map), 0.0)

    return {
        "g1": g1_map.astype(np.float32),
        "g2": g2_map.astype(np.float32),
        "s_shadow": s_map.astype(np.float32),
        "m_micro": m_micro,
        "valid_f14": valid_map,
        "rho_v": rho_map.astype(np.float32),
        "t1": t1.astype(np.float32),
        "t2": t2.astype(np.float32),
        "pas_mm": pas_mm,
        "sigma_px": sigma_px,
    }


def compute_multiscale_micro_descriptors(
    g1: np.ndarray,
    g2: np.ndarray,
    s_shadow: np.ndarray,
    mask: np.ndarray,
    pas_mm: float,
    scales_mm: tuple[float, ...] = (0.5, 1.2, 2.5),
) -> np.ndarray:
    """Descripteurs analytiques invariants en rotation de micro-relief (0 parametre, 100% aveugle couleur).

    A chaque echelle `s` (mm), sur la grille 2D masquee :
    - `sqrt(lambda_max)`, `sqrt(lambda_min)` du tenseur de covariance 2x2 de `(g1, g2)`
    - anisotropie `(lambda_max - lambda_min) / (lambda_max + lambda_min + eps)`
    - moyenne et ecart-type local de `s_shadow`
    - contraste local passe-bande de `|g|` (texture haute frequence vs lisse)
    Retourne `[H, W, 6 * len(scales_mm)]` float32.
    """
    g1_f = np.where(mask, g1.astype(np.float64), 0.0)
    g2_f = np.where(mask, g2.astype(np.float64), 0.0)
    s_f = np.where(mask, s_shadow.astype(np.float64), 0.0)
    g_mag = np.hypot(g1_f, g2_f)

    feats: list[np.ndarray] = []
    for smm in scales_mm:
        sig = max(1.0, float(smm) / max(pas_mm, 1e-4))
        m1 = _gaussian_smooth_masked(g1_f, mask, sig)
        m2 = _gaussian_smooth_masked(g2_f, mask, sig)
        d1 = np.where(mask, g1_f - m1, 0.0)
        d2 = np.where(mask, g2_f - m2, 0.0)
        cxx = _gaussian_smooth_masked(d1 * d1, mask, sig)
        cyy = _gaussian_smooth_masked(d2 * d2, mask, sig)
        cxy = _gaussian_smooth_masked(d1 * d2, mask, sig)
        tr = cxx + cyy
        disc = np.sqrt(np.maximum((cxx - cyy) ** 2 + 4.0 * cxy * cxy, 0.0))
        lmax = np.sqrt(np.maximum(0.5 * (tr + disc), 0.0))
        lmin = np.sqrt(np.maximum(0.5 * (tr - disc), 0.0))
        aniso = disc / (tr + 1e-6)

        ms = _gaussian_smooth_masked(s_f, mask, sig)
        ds = np.where(mask, s_f - ms, 0.0)
        std_s = np.sqrt(np.maximum(_gaussian_smooth_masked(ds * ds, mask, sig), 0.0))

        mg = _gaussian_smooth_masked(g_mag, mask, sig)
        dg = np.where(mask, g_mag - mg, 0.0)
        std_g = np.sqrt(np.maximum(_gaussian_smooth_masked(dg * dg, mask, sig), 0.0))

        feats.extend([
            np.log1p(10.0 * lmax),
            np.log1p(10.0 * lmin),
            aniso,
            np.log1p(10.0 * ms),
            np.log1p(10.0 * std_s),
            np.log1p(10.0 * std_g),
        ])

    out = np.stack(feats, axis=-1).astype(np.float32)
    out[~mask] = 0.0
    return out

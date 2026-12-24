"""Extraction photometrique dense corrigee et regions compactes (E080, contrat `matseg.types_regions`).

Corrige les defauts photometriques reveles par E083 :
- gains des LED calibres sur les images (P8, `M` arbitraire) au lieu d'etre supposes egaux a 1
- excedent speculaire normalise par le bruit `sqrt(a + b I)`, sans fuite d'albedo entre facettes claires et sombres
- pics satures comptes (et non jetes) pour ne pas effacer les metaux
- log-chromaticite speculaire (Q14, or contre acier)

Rien ici ne depend du nombre ni de la position des LED (P8) : `M` vient des donnees. Aucune lecture de `verite/`.
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
import re
import time
import warnings
import zipfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from matseg.mesures import LED_EXCLUE, NL_NEGATIF, OMBRE, SATURE
from matseg.types_regions import GARDE_VERITE, ConfigPhotometrie, DonneesRegions

SEUIL_HORS_REFLET_DEG = 25.0
SEUIL_CHI_DEG = 15.0
BORNES_GAINS = (0.4, 2.5)
DECALAGE_CELLULE = 0.37
SIGMA_MIN_LAB = 5.0
SIGMA_MIN_SPEC = 0.05
MAX_SNR_CHI = 20.0


def _sans_alerte(fonction, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return fonction(*args, **kwargs)


def _nanquantile_axis1(arr: np.ndarray, q: float) -> np.ndarray:
    """Quantile vectorise le long de l'axe 1 en ignorant les NaN (sans boucle interne sur N)."""
    a = np.asarray(arr, dtype=np.float64)
    fini = np.isfinite(a)
    n = fini.sum(axis=1)
    trie = np.sort(np.where(fini, a, np.inf), axis=1)
    pos = float(q) * np.maximum(n - 1, 0)
    lo = np.floor(pos).astype(np.int64)
    hi = np.ceil(pos).astype(np.int64)
    frac = pos - lo
    with np.errstate(invalid="ignore"):
        if a.ndim == 2:
            idx0 = np.arange(a.shape[0])
            v_lo = trie[idx0, lo]
            v_hi = trie[idx0, hi]
            return np.where(n > 0, v_lo + frac * (v_hi - v_lo), np.nan)
        if a.ndim == 3:
            idx0 = np.arange(a.shape[0])[:, None]
            idx2 = np.arange(a.shape[2])[None, :]
            v_lo = trie[idx0, lo, idx2]
            v_hi = trie[idx0, hi, idx2]
            return np.where(n > 0, v_lo + frac * (v_hi - v_lo), np.nan)
    return _sans_alerte(np.nanquantile, a, q, axis=1)


# ---------------------------------------------------------------- calibration des gains LED (P8)

def calibrer_gains_led(
    radiances: np.ndarray,
    irradiances: np.ndarray,
    nl: np.ndarray,
    theta_h: np.ndarray,
    valide: np.ndarray,
    ids_vues: np.ndarray,
    ids_led: np.ndarray,
    n_leds: int,
    n_passes: int = 5,
    *,
    bruit_a: float = 0.0,
    seuil_diffus_deg: float = SEUIL_HORS_REFLET_DEG,
) -> np.ndarray:
    """Gain relatif de chaque LED, par regression alternee robuste sur `log(I / (E nl)) = u_m + a_(site, vue)`.

    Chaque ligne des tableaux `[N, M']` est un couple (site, vue) et porte sa propre base diffuse `a`, ce qui
    elimine l'albedo et le biais de Fresnel entre vues rasantes et frontales. `ids_led` est `[M']` (colonnes
    communes) ou `[N, M']`. `ids_vues [N]` identifie la vue de chaque ligne (controle de forme, pas de poids).
    Seules les observations valides hors reflet (`theta_h >= 25 deg`) comptent. Apres la passe d'amorce, chaque
    ligne ne garde que les residus entre ses quantiles Q20 et Q70, ce qui ecarte les queues de reflet et les
    inter-reflexions. Les gains sont centres (`sum(u) = 0`) puis bornes. Repli sur des gains egaux a 1 si moins de
    10 % des observations valides sont utilisables (metal pur sans diffus).
    """
    n_leds = int(n_leds)
    gains_un = np.ones(n_leds, dtype=np.float64)
    rad = np.asarray(radiances, dtype=np.float64)
    if rad.ndim == 3:
        rad = rad.mean(axis=-1)
    if rad.size == 0:
        return gains_un
    E = np.broadcast_to(np.asarray(irradiances, dtype=np.float64), rad.shape)
    cos_nl = np.broadcast_to(np.asarray(nl, dtype=np.float64), rad.shape)
    th = np.broadcast_to(np.asarray(theta_h, dtype=np.float64), rad.shape)
    ok_valide = np.broadcast_to(np.asarray(valide, dtype=bool), rad.shape)
    led = np.broadcast_to(np.asarray(ids_led, dtype=np.int64), rad.shape)
    if np.asarray(ids_vues).shape[:1] != rad.shape[:1]:
        raise ValueError("ids_vues doit avoir une entree par ligne de radiances")

    n_valides = int(ok_valide.sum())
    if n_valides == 0:
        return gains_un
    seuil_rad = max(3e-4, 5.0 * math.sqrt(max(float(bruit_a), 0.0)))
    with np.errstate(invalid="ignore"):
        util = ok_valide & (th >= float(seuil_diffus_deg)) & (rad > seuil_rad) & (E > 0) & (cos_nl > 0)
    util &= np.isfinite(rad) & np.isfinite(E) & np.isfinite(cos_nl) & (led >= 0) & (led < n_leds)
    if util.sum() < 0.10 * n_valides:
        return gains_un

    lignes = np.flatnonzero(util.sum(axis=1) >= 3)
    if len(lignes) == 0:
        return gains_un
    if len(lignes) > 30000:
        lignes = lignes[:: int(np.ceil(len(lignes) / 30000))]
    util, led = util[lignes], led[lignes]
    with np.errstate(divide="ignore", invalid="ignore"):
        y = np.where(util, np.log(rad[lignes] / (E[lignes] * cos_nl[lignes])), np.nan)

    led_i = np.clip(led, 0, n_leds - 1)
    u = np.zeros(n_leds, dtype=np.float64)
    garde = util.copy()
    a = np.zeros(len(lignes))
    n_passes = max(1, int(n_passes))
    for passe in range(n_passes + 3):
        if passe >= 1:
            residu = np.where(util, y - u[led_i] - a[:, None], np.nan)
            q20 = _nanquantile_axis1(residu, 0.20)
            q70 = _nanquantile_axis1(residu, 0.70)
            with np.errstate(invalid="ignore"):
                garde = util & (residu >= q20[:, None] - 1e-12) & (residu <= q70[:, None] + 1e-12)
            trop_peu = garde.sum(axis=1) < 3
            garde[trop_peu] = util[trop_peu]
        compte = np.bincount(led_i[garde], minlength=n_leds)
        if not (compte > 0).any():
            return gains_un
        if passe < n_passes:
            # amorce robuste : medianes alternees (insensibles aux queues de reflet)
            a = _nanquantile_axis1(np.where(garde, y - u[led_i], np.nan), 0.5)
            a = np.where(np.isfinite(a), a, 0.0)
            reste = y - a[:, None]
            for m in np.flatnonzero(compte):
                u[m] = float(np.median(reste[garde & (led_i == m)]))
        else:
            # raffinement : moindres carres exacts sur les observations gardees (convergence rapide)
            u, a = _moindres_carres_gains(y, garde, led_i, n_leds)
        avec = compte > 0
        u[avec] -= u[avec].mean()
        u[~avec] = 0.0

    return np.clip(np.exp(u), BORNES_GAINS[0], BORNES_GAINS[1]).astype(np.float64)


def _moindres_carres_gains(y: np.ndarray, garde: np.ndarray, led: np.ndarray, n_leds: int) -> tuple[np.ndarray, np.ndarray]:
    """Moindres carres de `y = u[led] + a[ligne]` sur les observations gardees, `a` elimine (complement de Schur)."""
    k = garde.astype(np.float64)
    n_l = k.sum(axis=1)
    lignes = n_l > 0
    k, y0, n_l = k[lignes], np.where(garde[lignes], y[lignes], 0.0), n_l[lignes]
    onehot = np.zeros((len(k), n_leds))
    rr, cc = np.nonzero(garde[lignes])
    onehot[rr, led[lignes][rr, cc]] = 1.0
    moy = y0.sum(axis=1) / n_l
    s_led = onehot / np.sqrt(n_l)[:, None]
    K = np.diag(onehot.sum(axis=0)) - s_led.T @ s_led
    rhs = np.zeros(n_leds)
    np.add.at(rhs, led[lignes][rr, cc], (y0 - moy[:, None])[rr, cc])
    vals, vecs = np.linalg.eigh(K)
    inv = np.where(vals > 1e-9 * max(vals.max(), 1.0), 1.0 / np.where(vals > 0, vals, 1.0), 0.0)
    u = vecs @ (inv * (vecs.T @ rhs))
    a = np.zeros(len(y))
    a[lignes] = moy - (onehot * u[None]).sum(axis=1) / n_l
    return u, a


# ---------------------------------------------------------------- couleur

def rgb_vers_cielab(rvb: np.ndarray) -> np.ndarray:
    """RVB lineaire (primaires sRGB) vers CIELab D65. `NaN` conserve, valeurs negatives ramenees a 0."""
    rvb = np.asarray(rvb, dtype=np.float64)
    fini = np.isfinite(rvb).all(axis=-1)
    c = np.maximum(np.where(np.isfinite(rvb), rvb, 0.0), 0.0)
    m = np.array([
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ])
    blanc = np.array([0.95047, 1.0, 1.08883])
    t = (c @ m.T) / blanc
    eps, kappa = 216.0 / 24389.0, 24389.0 / 27.0
    f = np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)
    lab = np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], axis=-1)
    lab[..., 0] = np.clip(lab[..., 0], 0.0, 100.0)
    lab[~fini] = np.nan
    return lab


# ---------------------------------------------------------------- micro-pentes hors reflet (lemme F1-4)

def _resoudre_3x3(A: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Resolution par adjointe de `N` systemes 3x3 (sans LAPACK). Renvoie `(x [N, 3], bien_pose [N])`."""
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
    bien_pose = np.isfinite(det) & (det > 1e-9 * np.maximum(trace, 1e-30) ** 3)
    inv_det = np.where(bien_pose, 1.0 / np.where(bien_pose, det, 1.0), np.nan)
    x = np.stack([
        (c00 * b[:, 0] + c01 * b[:, 1] + c02 * b[:, 2]),
        (c01 * b[:, 0] + c11 * b[:, 1] + c12 * b[:, 2]),
        (c02 * b[:, 0] + c12 * b[:, 1] + c22 * b[:, 2]),
    ], axis=1) * inv_det[:, None]
    return x, bien_pose


def _lisser_normalise(valeurs: np.ndarray, ys: np.ndarray, xs: np.ndarray, forme: tuple[int, int],
                      sigma: float) -> np.ndarray:
    """Gaussienne normalisee (ignore les `NaN` et les trous) evaluee aux pixels `(ys, xs)`."""
    ok = np.isfinite(valeurs)
    num = np.zeros(forme)
    den = np.zeros(forme)
    num[ys[ok], xs[ok]] = valeurs[ok]
    den[ys[ok], xs[ok]] = 1.0
    num = ndimage.gaussian_filter(num, sigma, mode="constant")
    den = ndimage.gaussian_filter(den, sigma, mode="constant")
    lisse = np.divide(num, den, out=np.full(forme, np.nan), where=den > 1e-9)
    return lisse[ys, xs]


def extraire_micro_pentes_f14(
    radiances: np.ndarray,
    irradiances: np.ndarray,
    light_dirs: np.ndarray,
    normals: np.ndarray,
    theta_h: np.ndarray,
    valide: np.ndarray,
    albedo_hat: np.ndarray,
    carte_ids: np.ndarray,
    pas_mm: float,
    *,
    seuil_diffus_deg: float = SEUIL_HORS_REFLET_DEG,
) -> tuple[np.ndarray, np.ndarray]:
    """Micro-pentes de surface d'une vue, hors reflet (lemme F1-4). Renvoie `(micro_slope [N, 2], shadow_mad [N])`.

    Hors reflet, une facette lambertienne de normale `n + g1 t1 + g2 t2` donne `I / E = rho (n.l + g1 t1.l + g2 t2.l)`.
    Avec l'albedo estime `rho_hat`, le residu `I/E - rho_hat n.l` est lineaire en `(delta_rho, g1, g2)` (base
    `[n.l, rho_hat t1.l, rho_hat t2.l]`). Une erreur d'albedo, ou un motif imprime plat et verni, ne produit que du
    `delta_rho n.l` : elle est absorbee par le terme libre et ne fait pas de relief.
    Les pentes sont ensuite filtrees passe-haut (soustraction d'un lissage gaussien de l'ordre de 2 mm sur la grille
    `carte_ids`), ce qui retire l'erreur lente de normale, puis compensees par une regression affine locale sur
    `[1, rho_hat filtre]` pour retirer ce qui suit encore les bords d'albedo. `shadow_mad` est l'ecart absolu median
    relatif du residu de l'ajustement (ombres propres et inter-reflexions non modelisees).
    Tangentes : repere global fixe (`t1` = axe x projete, ou y si la normale est proche de x), donc comparable entre
    sites et entre vues. `NaN` si moins de 4 LED hors reflet sont valides.
    """
    rad = np.asarray(radiances, dtype=np.float64)
    if rad.ndim == 3:
        rad = rad.mean(axis=-1)
    n_pts, n_led = rad.shape
    E = np.broadcast_to(np.asarray(irradiances, dtype=np.float64), rad.shape)
    ld = np.asarray(light_dirs, dtype=np.float64)
    n = np.asarray(normals, dtype=np.float64)
    th = np.broadcast_to(np.asarray(theta_h, dtype=np.float64), rad.shape)
    rho = np.asarray(albedo_hat, dtype=np.float64)
    if rho.ndim == 2:
        rho = rho.mean(axis=-1)
    carte_ids = np.asarray(carte_ids)

    axe = np.where(np.abs(n[:, :1]) < 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    t1 = axe - (axe * n).sum(axis=1, keepdims=True) * n
    t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1e-12)
    t2 = np.cross(n, t1)
    cos_nl = (ld * n[:, None]).sum(axis=-1)
    l1 = (ld * t1[:, None]).sum(axis=-1)
    l2 = (ld * t2[:, None]).sum(axis=-1)

    with np.errstate(invalid="ignore", divide="ignore"):
        ok = (np.asarray(valide, dtype=bool) & (th >= float(seuil_diffus_deg)) & (E > 0) & (rho[:, None] > 0)
              & np.isfinite(rad) & np.isfinite(cos_nl) & np.isfinite(E))
    r = np.where(ok, rad / np.maximum(E, 1e-12), 0.0)
    rho_c = np.where(np.isfinite(rho), rho, 0.0)[:, None]
    e = np.where(ok, r - rho_c * cos_nl, 0.0)
    base = np.stack([cos_nl, rho_c * l1, rho_c * l2], axis=-1)
    base = np.where(ok[..., None], base, 0.0)
    A = np.einsum("nmi,nmj->nij", base, base)
    b = np.einsum("nmi,nm->ni", base, e)
    coef, bien_pose = _resoudre_3x3(A, b)
    bien_pose &= ok.sum(axis=1) >= 4

    residu = np.abs(e - np.einsum("nmi,ni->nm", base, np.where(bien_pose[:, None], coef, 0.0)))
    med = _nanquantile_axis1(np.where(ok, residu, np.nan), 0.5)
    cos_med = _nanquantile_axis1(np.where(ok, cos_nl, np.nan), 0.5)
    echelle = np.maximum(np.where(np.isfinite(rho), rho, 0.0) * np.where(np.isfinite(cos_med), cos_med, 0.0), 1e-6)
    shadow_mad = np.where(bien_pose, 1.4826 * med / echelle, np.nan)

    pente = np.where(bien_pose[:, None], coef[:, 1:3], np.nan)

    forme = carte_ids.shape
    ys, xs = np.nonzero(carte_ids >= 0)
    ids = carte_ids[ys, xs].astype(np.int64)
    dans = ids < n_pts
    ys, xs, ids = ys[dans], xs[dans], ids[dans]
    sigma = max(1.0, 1.0 / max(float(pas_mm), 1e-6))
    sortie = pente.copy()
    if len(ids):
        hf = np.empty((len(ids), 2))
        for k in range(2):
            val = pente[ids, k]
            hf[:, k] = val - _lisser_normalise(val, ys, xs, forme, sigma)
        rho_site = np.where(np.isfinite(rho) & (rho > 0), rho, np.nan)[ids]
        rho_hf = rho_site - _lisser_normalise(rho_site, ys, xs, forme, sigma)
        rho_hf0 = np.where(np.isfinite(rho_hf), rho_hf, 0.0)
        m_rho = float(np.nanmean(rho_site)) if np.isfinite(rho_site).any() else 1.0
        reg = (0.02 * m_rho) ** 2
        var = _lisser_normalise(np.where(np.isfinite(rho_hf), rho_hf0**2, np.nan), ys, xs, forme, sigma)
        for k in range(2):
            croise = np.where(np.isfinite(hf[:, k]) & np.isfinite(rho_hf), hf[:, k] * rho_hf0, np.nan)
            cov = _lisser_normalise(croise, ys, xs, forme, sigma)
            beta = np.where(np.isfinite(cov) & np.isfinite(var), cov / (var + reg), 0.0)
            hf[:, k] = hf[:, k] - beta * rho_hf0
        # un site peut couvrir plusieurs pixels de la carte : le dernier ecrit gagne, comme pour le lissage
        sortie[ids] = hf
    return sortie, shadow_mad


def _descripteurs_micro_relief_vue(
    pente: np.ndarray,
    carte_ids: np.ndarray,
    pas_mm: float,
) -> dict[str, np.ndarray]:
    """Descripteurs multi-echelles et harmoniques O(2) (m = 0, 2, 4) + courbure div(g) des micro-pentes F1-4.

    Calcule 3 bandes physiques passe-bande (`0.6 mm`, `0.6..1.8 mm`, `1.8..4.0 mm`) par gaussiennes normalisees
    sur la grille `carte_ids`, puis les statistiques suffisantes invariantes par rotation 2D :
    - tenseurs de structure 2x2 (`gxx`, `gyy`, `gxy`) par bande (energie isotrope + anisotropie 2-plis),
    - harmonique d'ordre 4 (`(g1 + i g2)^4`, sensible aux trames orthogonales 90 deg ou l'ordre 2 s'annule),
    - divergence locale `div(g) = dg1/dx + dg2/dy` au carre (courbure de micro-relief).
    """
    n_pts = len(pente)
    forme = carte_ids.shape
    ys, xs = np.nonzero(carte_ids >= 0)
    ids = carte_ids[ys, xs].astype(np.int64)
    dans = ids < n_pts
    ys, xs, ids = ys[dans], xs[dans], ids[dans]

    pas = max(float(pas_mm), 1e-6)
    # 3 echelles physiques (pixels) : fine 0.6 mm, moyenne 1.8 mm, large 4.0 mm
    sigmas = (max(0.8, 0.6 / pas), max(1.6, 1.8 / pas), max(3.0, 4.0 / pas))
    bandes = np.full((3, n_pts, 2), np.nan, dtype=np.float64)
    curv2 = np.zeros(n_pts, dtype=np.float64)

    if len(ids):
        lisses = np.empty((3, len(ids), 2), dtype=np.float64)
        brut = pente[ids]
        for s_idx, sig in enumerate(sigmas):
            for k in range(2):
                lisses[s_idx, :, k] = _lisser_normalise(brut[:, k], ys, xs, forme, sig)
        b0 = brut - lisses[0]
        b1 = lisses[0] - lisses[1]
        b2 = lisses[1] - lisses[2]
        bandes[0, ids] = b0
        bandes[1, ids] = b1
        bandes[2, ids] = b2

        # Courbure locale div(g) sur les bandes fine + moyenne (grille 2D)
        g_fm = b0 + b1
        grille_g1 = np.zeros(forme, dtype=np.float64)
        grille_g2 = np.zeros(forme, dtype=np.float64)
        val_g = np.isfinite(g_fm).all(axis=1)
        grille_g1[ys[val_g], xs[val_g]] = g_fm[val_g, 0]
        grille_g2[ys[val_g], xs[val_g]] = g_fm[val_g, 1]
        m_val = np.zeros(forme, dtype=bool)
        m_val[ys[val_g], xs[val_g]] = True
        # Differences centrees uniquement sur pixels interieurs valides (pas de faux saut au bord du masque)
        dg1_dx = 0.5 * (np.roll(grille_g1, -1, axis=1) - np.roll(grille_g1, 1, axis=1))
        dg2_dy = 0.5 * (np.roll(grille_g2, -1, axis=0) - np.roll(grille_g2, 1, axis=0))
        ok_dx = np.roll(m_val, -1, axis=1) & np.roll(m_val, 1, axis=1)
        ok_dy = np.roll(m_val, -1, axis=0) & np.roll(m_val, 1, axis=0)
        div_g = np.where(ok_dx & ok_dy, (dg1_dx + dg2_dy) / max(pas, 0.25), 0.0)
        curv2[ids] = div_g[ys, xs] ** 2

    # Harmonique 4-plis (g1 + i g2)^4 sur fine + moyenne (detecte les mailles/trames orthogonales)
    g_w = bandes[0] + bandes[1]
    bon_w = np.isfinite(g_w).all(axis=1)
    g1w = np.where(bon_w, g_w[:, 0], 0.0)
    g2w = np.where(bon_w, g_w[:, 1], 0.0)
    g1_2, g2_2 = g1w * g1w, g2w * g2w
    re4 = g1_2 * g1_2 - 6.0 * g1_2 * g2_2 + g2_2 * g2_2
    im4 = 4.0 * g1w * g2w * (g1_2 - g2_2)
    den4 = (g1_2 + g2_2) ** 2
    return {
        "bandes": bandes,  # [3, N, 2]
        "re4": re4,
        "im4": im4,
        "den4": den4,
        "curv2": curv2,
    }


# ---------------------------------------------------------------- hash de configuration

def hash_config_photometrie(cfg: ConfigPhotometrie, jeu: str, objet: str, tier: str, poses: list[int]) -> str:
    """Hash SHA-256 court (16 hex) de tout ce qui change le resultat : champs de `cfg`, jeu, objet, tier, poses."""
    charge = {
        "cfg": asdict(cfg),
        "jeu": str(jeu),
        "objet": str(objet),
        "tier": str(tier),
        "poses": [int(p) for p in poses],
    }
    texte = json.dumps(charge, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- decoupage en regions compactes

def _kmeans_compact(coords: np.ndarray, extras: np.ndarray | None, n_iter: int = 10, k_voisins: int = 9) -> np.ndarray:
    """k-moyennes compactes : grille de depart decalee de 0,37, 10 iterations, voisinage des 9 centres les plus proches."""
    n = len(coords)
    cellules = np.floor(coords + DECALAGE_CELLULE).astype(np.int64)
    z = np.unique(cellules, axis=0, return_inverse=True)[1].ravel()
    X = coords if extras is None else np.hstack([coords, extras])
    d = X.shape[1]
    for _ in range(n_iter):
        comptes = np.bincount(z)
        actifs = comptes > 0
        centres = np.stack([np.bincount(z, weights=X[:, j]) for j in range(d)], axis=1)[actifs] / comptes[actifs, None]
        k = min(k_voisins, len(centres))
        _, proches = cKDTree(centres).query(X, k=k, workers=-1)
        proches = proches.reshape(n, k)
        d2 = ((X[:, None, :] - centres[proches]) ** 2).sum(axis=-1)
        z = proches[np.arange(n), d2.argmin(axis=1)]
    return z


def _composantes(z: np.ndarray, aretes: np.ndarray) -> np.ndarray:
    n = len(z)
    if len(aretes) == 0:
        return np.arange(n, dtype=np.int32)
    a, b = aretes[:, 0], aretes[:, 1]
    meme = z[a] == z[b]
    g = coo_matrix((np.ones(int(meme.sum()), dtype=np.int8), (a[meme], b[meme])), shape=(n, n))
    return connected_components(g, directed=False)[1].astype(np.int32)


def _absorber_petits_eclats(
    comp: np.ndarray,
    aretes_px: np.ndarray,
    min_px: int = 4,
    couleur_pt: np.ndarray | None = None,
) -> np.ndarray:
    """Fusionne les eclats connexes de moins de `min_px` pixels dans le voisin adjacent le plus proche (SLIC).

    Elimine les fragments d'un pixel dus au bruit de maillage ou de couleur sans fusionner les points isoles
    sans aretes (tests unitaires) ni les vraies regions >= `min_px`.
    """
    n = len(comp)
    if n == 0 or len(aretes_px) == 0 or min_px <= 1:
        return comp.astype(np.int32)
    comp = comp.astype(np.int32).copy()
    for _ in range(4):
        n_reg = int(comp.max()) + 1
        tailles = np.bincount(comp, minlength=n_reg)
        petits = np.flatnonzero((tailles > 0) & (tailles < min_px))
        if len(petits) == 0:
            break
        ra, rb = comp[aretes_px[:, 0]], comp[aretes_px[:, 1]]
        diff = ra != rb
        if not diff.any():
            break
        u, v = ra[diff], rb[diff]
        est_petit = (tailles > 0) & (tailles < min_px)
        # Même espace couleur que le découpage pour départager les voisins.
        couleur_reg = None
        if couleur_pt is not None:
            fini = np.isfinite(couleur_pt).all(axis=1)
            cnt_l = np.bincount(comp[fini], minlength=n_reg).astype(np.float64)
            couleur_reg = np.full((n_reg, 3), np.nan, dtype=np.float64)
            ok_l = cnt_l > 0
            for c in range(3):
                s_c = np.bincount(comp[fini], weights=couleur_pt[fini, c], minlength=n_reg)
                couleur_reg[ok_l, c] = s_c[ok_l] / cnt_l[ok_l]

        # Collecte des voisins adjacents pour chaque petit eclat (u -> v et v -> u)
        src = np.concatenate([u[est_petit[u]], v[est_petit[v]]])
        dst = np.concatenate([v[est_petit[u]], u[est_petit[v]]])
        if len(src) == 0:
            break
        cles = src.astype(np.int64) * n_reg + dst.astype(np.int64)
        uniq, cnts = np.unique(cles, return_counts=True)
        us, vs = uniq // n_reg, uniq % n_reg
        # Priorité aux grands voisins, puis à la couleur et à la longueur du bord.
        meilleur: dict[int, tuple[tuple[int, float, int, int], int]] = {}
        for ui, vi, cnt in zip(us.tolist(), vs.tolist(), cnts.tolist()):
            grand = 1 if not est_petit[vi] else 0
            if couleur_reg is not None and np.isfinite(couleur_reg[[ui, vi]]).all():
                dlab = -float(np.linalg.norm(couleur_reg[ui] - couleur_reg[vi]))
            else:
                dlab = 0.0
            score = (grand, dlab, cnt, int(tailles[vi]))
            cur = meilleur.get(ui)
            if cur is None or score > cur[0]:
                meilleur[ui] = (score, vi)

        # Union-find pour appliquer toutes les fusions de la passe sans cycle
        parent = np.arange(n_reg, dtype=np.int32)

        def trouver(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = int(parent[x])
            return x

        bouge = False
        for ui, (_, vi) in meilleur.items():
            ru, rv = trouver(ui), trouver(vi)
            if ru != rv:
                # La grande composante (ou l'indice le plus bas) reste racine
                if tailles[rv] > tailles[ru] or (tailles[rv] == tailles[ru] and rv < ru):
                    parent[ru] = rv
                else:
                    parent[rv] = ru
                bouge = True
        if not bouge:
            break
        racines = np.array([trouver(i) for i in range(n_reg)], dtype=np.int32)
        comp = np.unique(racines[comp], return_inverse=True)[1].astype(np.int32)
    return comp.astype(np.int32)


def _couleur_rvb_symetrique(rho: np.ndarray) -> np.ndarray:
    """E086. Même compression sur chaque canal du diffus, avant balance des blancs.

    Une permutation globale des canaux permute les colonnes. Elle conserve donc
    les distances, y compris après la normalisation robuste colonne par colonne.
    """
    valides = np.isfinite(rho).all(axis=1)
    couleur = np.full_like(rho, np.nan, dtype=np.float64)
    if valides.any():
        valeurs = rho[valides]
        blanc = float(np.quantile(valeurs.max(axis=1), 0.98))
        couleur[valides] = 100.0 * np.cbrt(np.clip(valeurs / (blanc if blanc > 0 else 1.0), 0.0, 1.0))
    return couleur


def _normaliser_robuste(x: np.ndarray, plancher: float) -> np.ndarray:
    """Centre sur la mediane, divise par l'ecart-type robuste (MAD), borne par `plancher` contre l'explosion des surfaces unies."""
    x = np.where(np.isfinite(x), x, np.nan)
    if not np.isfinite(x).any():
        return np.zeros_like(x)
    med = _sans_alerte(np.nanmedian, x, axis=0)
    sigma = 1.4826 * _sans_alerte(np.nanmedian, np.abs(x - med), axis=0)
    return np.where(np.isfinite(x), (x - med) / np.maximum(sigma, plancher), 0.0)


# ---------------------------------------------------------------- accumulation par vue

def _masques_vue(ob: dict[str, Any], cfg: ConfigPhotometrie) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    drap = np.asarray(ob["drapeaux"])
    nl = np.asarray(ob["nl"], dtype=np.float64)
    nv = np.asarray(ob["nv"], dtype=np.float64)
    E = np.asarray(ob["E"], dtype=np.float64)
    with np.errstate(invalid="ignore"):
        ok_geom = (
            ((drap & (OMBRE | NL_NEGATIF | LED_EXCLUE)) == 0)
            & (nl >= cfg.seuil_nl)
            & (nv[:, None] >= cfg.seuil_nv)
            & (E > 0)
        )
    ok_geom &= np.isfinite(np.asarray(ob["rvb"], dtype=np.float64)).all(axis=-1)
    sature = (drap & SATURE) != 0
    return ok_geom, ok_geom & ~sature, ok_geom & sature


def _collecter_calibration(obs_par_vue: list[dict[str, Any]], cfg: ConfigPhotometrie, n_leds: int,
                           max_lignes: int = 8000) -> dict[str, np.ndarray]:
    """Lignes (site, vue) sur `n_leds` colonnes (RVB et gris), regroupees pour `calibrer_gains_led`."""
    morceaux: dict[str, list[np.ndarray]] = {k: [] for k in ("rad", "rad_rvb", "E", "nl", "th", "ok", "vue")}
    for rang, ob in enumerate(obs_par_vue):
        n_vis = len(ob["idx"])
        if n_vis == 0:
            continue
        pas = int(np.ceil(n_vis / max_lignes))
        sel = np.arange(0, n_vis, pas)
        _, valide_ns, _ = _masques_vue(ob, cfg)
        cols = np.asarray(ob["led_ids"], dtype=np.int64)
        rvb_s = np.asarray(ob["rvb"], dtype=np.float64)[sel]
        gris = rvb_s.mean(axis=-1)

        def pleine(src: np.ndarray, vide: Any, dtype: Any) -> np.ndarray:
            out = np.full((len(sel), n_leds, *src.shape[2:]), vide, dtype=dtype)
            out[:, cols] = src
            return out

        morceaux["rad"].append(pleine(gris, np.nan, np.float64))
        morceaux["rad_rvb"].append(pleine(rvb_s, np.nan, np.float64))
        morceaux["E"].append(pleine(np.asarray(ob["E"], dtype=np.float64)[sel], 0.0, np.float64))
        morceaux["nl"].append(pleine(np.asarray(ob["nl"], dtype=np.float64)[sel], 0.0, np.float64))
        morceaux["th"].append(pleine(np.asarray(ob["theta_h"], dtype=np.float64)[sel], 0.0, np.float64))
        morceaux["ok"].append(pleine(valide_ns[sel], False, bool))
        morceaux["vue"].append(np.full(len(sel), rang, dtype=np.int32))
    if not morceaux["rad"]:
        return {}
    return {k: np.concatenate(v) for k, v in morceaux.items()}


def _calibrer_gains_led_rvb(cal: dict[str, np.ndarray], cfg: ConfigPhotometrie, n_leds: int) -> tuple[np.ndarray, np.ndarray]:
    """Gains scalaires `[M]` et gains equilibres par canal `[M, 3]` (annule la derive chromatique par LED, ex. LED 24)."""
    ids = np.arange(n_leds)
    gains_g = calibrer_gains_led(
        cal["rad"], cal["E"], cal["nl"], cal["th"], cal["ok"], cal["vue"],
        ids, n_leds, bruit_a=cfg.bruit_a, seuil_diffus_deg=cfg.seuil_diffus_deg,
    )
    if not cfg.calibrer_gains_couleur or "rad_rvb" not in cal:
        return gains_g, np.repeat(gains_g[:, None], 3, axis=1)
    gains_c = np.empty((n_leds, 3), dtype=np.float64)
    for c in range(3):
        gc_i = calibrer_gains_led(
            cal["rad_rvb"][..., c], cal["E"], cal["nl"], cal["th"], cal["ok"], cal["vue"],
            ids, n_leds, bruit_a=cfg.bruit_a, seuil_diffus_deg=cfg.seuil_diffus_deg,
        )
        # Normalise par la moyenne geometrique pour preserver la balance globale des blancs de la scene
        gm = float(np.exp(np.mean(np.log(np.maximum(gc_i, 1e-6)))))
        gains_c[:, c] = np.clip(gc_i / max(gm, 1e-6), BORNES_GAINS[0], BORNES_GAINS[1])
    # Aligne la moyenne des 3 canaux sur le gain scalaire global
    gains_s = np.clip(gains_c.mean(axis=1), BORNES_GAINS[0], BORNES_GAINS[1])
    return gains_s, gains_c


def _estimer_diffus_et_rebond(
    rvb_sur_E: np.ndarray,
    nl: np.ndarray,
    loin_mask: np.ndarray,
    min_led: int,
    corriger_rebond: bool,
    sig_g2: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Estime `(rho [N, 3], b0 [N, 3], ok [N])` pour `I/E = rho * nl + b0` (`b0 >= 0` absorbe le rebond de cavite).

    Le partage median en `nl` (moitie basse contre moitie haute) est robuste aux valeurs aberrantes et 100 % vectorise.
    Une queue speculaire (plus forte a grand `nl`) produirait `b0 < 0` : le verrou `b0 >= 0` retombe alors exactement
    sur la mediane lambertienne `rho = median(I / (E * nl)), b0 = 0`. Un test statistique `b0 > 3.5 * se(b0)` evite
    tout faux declenchement sur du bruit capteur pur (invariance a l'albedo preservee).
    """
    n_pts = rvb_sur_E.shape[0]
    rho = np.full((n_pts, 3), np.nan, dtype=np.float64)
    b0 = np.zeros((n_pts, 3), dtype=np.float64)
    cnt = loin_mask.sum(axis=1)
    assez = cnt >= int(min_led)
    if not assez.any():
        return rho, b0, np.zeros(n_pts, dtype=bool)
    ratio = rvb_sur_E / np.maximum(nl[..., None], 1e-6)
    rho_med = _nanquantile_axis1(np.where(loin_mask[assez][..., None], ratio[assez], np.nan), 0.5)
    rho_med = np.where(np.isfinite(rho_med).all(axis=1, keepdims=True), np.maximum(rho_med, 0.0), np.nan)
    rho[assez] = rho_med
    ok = np.isfinite(rho).all(axis=1)
    if not corriger_rebond:
        return rho, b0, ok

    # Estimation robuste du rebond additif b0 >= 0 sur les sites bien observes (>= 6 LED diffuses : n_lo >= 3 et n_hi >= 3)
    elig = ok & (cnt >= max(6, int(min_led)))
    if not elig.any():
        return rho, b0, ok
    idx_e = np.flatnonzero(elig)
    m_e = loin_mask[idx_e]
    nl_e = np.where(m_e, nl[idx_e], np.nan)
    nl_med = _nanquantile_axis1(nl_e, 0.5)
    lo_m = m_e & (nl[idx_e] <= nl_med[:, None])
    hi_m = m_e & (nl[idx_e] > nl_med[:, None])
    n_lo_all = lo_m.sum(axis=1)
    n_hi_all = hi_m.sum(axis=1)
    bon_split = (n_lo_all >= 3) & (n_hi_all >= 3)
    if not bon_split.any():
        return rho, b0, ok
    idx_s = idx_e[bon_split]
    lo_s, hi_s = lo_m[bon_split], hi_m[bon_split]
    m_s = m_e[bon_split]
    n_lo = n_lo_all[bon_split].astype(np.float64)
    n_hi = n_hi_all[bon_split].astype(np.float64)
    nl_s = nl[idx_s]
    y_s = rvb_sur_E[idx_s]
    nl_lo = _nanquantile_axis1(np.where(lo_s, nl_s, np.nan), 0.5)
    nl_hi = _nanquantile_axis1(np.where(hi_s, nl_s, np.nan), 0.5)
    dnl = nl_hi - nl_lo
    y_lo = _nanquantile_axis1(np.where(lo_s[..., None], y_s, np.nan), 0.5)
    y_hi = _nanquantile_axis1(np.where(hi_s[..., None], y_s, np.nan), 0.5)
    with np.errstate(divide="ignore", invalid="ignore"):
        rho_lin = (y_hi - y_lo) / np.maximum(dnl[:, None], 1e-6)
        b0_lin = y_lo - rho_lin * nl_lo[:, None]
        # Verification sur les residus observes (rejette les crevasses/micro-ombres de scans reels comme rock)
        y_g = y_s.mean(axis=-1)
        pred_lam_g = rho[idx_s].mean(axis=1)[:, None] * nl_s
        pred_aff_g = rho_lin.mean(axis=1)[:, None] * nl_s + b0_lin.mean(axis=1)[:, None]
        mad_lam = _nanquantile_axis1(np.where(m_s, np.abs(y_g - pred_lam_g), np.nan), 0.5)
        mad_aff = _nanquantile_axis1(np.where(m_s, np.abs(y_g - pred_aff_g), np.nan), 0.5)
        se_mad = 1.4826 * mad_aff * np.sqrt(
            (nl_hi * nl_hi / n_lo + nl_lo * nl_lo / n_hi) * (math.pi * 0.5)
        ) / np.maximum(dnl, 1e-6)
    b0_g = b0_lin.mean(axis=1)
    signif = (mad_lam > 0.0) & (mad_aff < 0.65 * mad_lam) & (b0_g > 2.5 * se_mad)
    if sig_g2 is not None:
        sg2_s = sig_g2[idx_s]
        var_lo = (np.where(lo_s, sg2_s, 0.0).sum(axis=1) / (n_lo * n_lo)) * (math.pi * 0.5)
        var_hi = (np.where(hi_s, sg2_s, 0.0).sum(axis=1) / (n_hi * n_hi)) * (math.pi * 0.5)
        se_b0_g = np.sqrt(np.maximum(nl_hi * nl_hi * var_lo + nl_lo * nl_lo * var_hi, 0.0)) / np.maximum(dnl, 1e-6)
        signif &= b0_g > 3.5 * se_b0_g
    # N'active le rebond que si rho_lin reste physique (>= 35% de rho_med), b0 > 4% de y_lo et l'ajustement affine divise nettement le residu
    actif = (
        (dnl >= 0.12)
        & signif
        & np.isfinite(rho_lin).all(axis=1)
        & np.isfinite(b0_lin).all(axis=1)
        & (rho_lin >= 0.35 * np.maximum(rho[idx_s], 0.0)).all(axis=1)
        & (b0_lin > 0.04 * np.maximum(y_lo, 1e-9)).all(axis=1)
    )
    if actif.any():
        ia = idx_s[actif]
        b0_cap = np.minimum(b0_lin[actif], 0.60 * np.maximum(y_lo[actif], 0.0))
        rho_adj = np.maximum((y_hi[actif] - b0_cap) / np.maximum(nl_hi[actif, None], 1e-6), 0.0)
        rho[ia] = rho_adj
        b0[ia] = b0_cap
    return rho, b0, ok


class _Accumulateurs:
    """Statistiques suffisantes par point, par pli et par tranche. Les regions les somment ensuite exactement."""

    def __init__(self, n: int, n_tr: int, micro: bool) -> None:
        self.n, self.n_tr = n, n_tr
        taille = n * 2 * n_tr
        self.somme_x = np.zeros((taille, 3))
        self.somme_sig2 = np.zeros(taille)
        self.compte = np.zeros(taille, dtype=np.int64)
        self.compte_ns_geom = np.zeros(taille, dtype=np.int64)
        self.sature = np.zeros(taille, dtype=np.int64)
        self.chi = np.zeros((n * 2, 2))
        self.poids_chi = np.zeros(n * 2)
        self.rho = np.zeros((n, 3))
        self.poids_rho = np.zeros(n)
        self.couvert_0_8 = np.zeros(n, dtype=bool)
        self.residus_diffus: list[np.ndarray] = []
        self.sigma_x2_samples: list[np.ndarray] = []
        self.sature_plancher_samples: list[np.ndarray] = []
        self.rgb_pose0: np.ndarray | None = None
        self.micro = micro
        if micro:
            # 3 bandes physiques (0.6, 1.8, 4.0 mm) : tenseurs 2x2 + harmonique O(2) d'ordre 4 + courbure + ombre
            self.pente_gxx = np.zeros((3, n))
            self.pente_gyy = np.zeros((3, n))
            self.pente_gxy = np.zeros((3, n))
            self.pente_re4 = np.zeros(n)
            self.pente_im4 = np.zeros(n)
            self.pente_den4 = np.zeros(n)
            self.pente_curv2 = np.zeros(n)
            self.pente_n = np.zeros(n)
            self.shadow = np.zeros(n)


def _accumuler_vue(ob: dict[str, Any], rang: int, gains_rvb: np.ndarray, cfg: ConfigPhotometrie,
                   bornes: np.ndarray, acc: _Accumulateurs, carte_ids: np.ndarray | None,
                   normales: np.ndarray, pas_mm: float) -> None:
    n_tr = acc.n_tr
    idx = np.asarray(ob["idx"], dtype=np.int64)
    if len(idx) == 0:
        return
    led_ids = np.asarray(ob["led_ids"], dtype=np.int64)
    if gains_rvb.ndim == 2:
        rvb = np.asarray(ob["rvb"], dtype=np.float64) / gains_rvb[led_ids][None, :, :]
    else:
        rvb = np.asarray(ob["rvb"], dtype=np.float64) / gains_rvb[led_ids][None, :, None]
    E = np.asarray(ob["E"], dtype=np.float64)
    nl = np.asarray(ob["nl"], dtype=np.float64)
    nv = np.asarray(ob["nv"], dtype=np.float64)
    th = np.asarray(ob["theta_h"], dtype=np.float64)
    ok_geom, valide_ns, pic = _masques_vue(ob, cfg)

    # Image moyenne RGB sur la pose cible (rang 0) pour visualisation 5 panneaux
    if rang == 0:
        v_vis = ok_geom & np.isfinite(rvb).all(axis=-1)
        cnt_v = v_vis.sum(axis=1)
        somme_v = np.where(v_vis[..., None], np.maximum(rvb, 0.0), 0.0).sum(axis=1)
        rgb0 = np.zeros((acc.n, 3), dtype=np.float32)
        ok_v = cnt_v > 0
        rgb0[idx[ok_v]] = (somme_v[ok_v] / cnt_v[ok_v, None]).astype(np.float32)
        acc.rgb_pose0 = rgb0

    pli = (rang + led_ids) % 2
    tr = np.full(th.shape, -1, dtype=np.int64)
    for b, (lo, hi) in enumerate(bornes):
        tr[(th >= lo) & (th < hi)] = b

    E_safe = np.maximum(E, 1e-6)
    rvb_sur_E = rvb / E_safe[..., None]
    loin = valide_ns & (th >= cfg.seuil_diffus_deg)
    gris_rvb = np.maximum(rvb.mean(axis=-1), 0.0)
    sig_g2 = (cfg.bruit_a + cfg.bruit_b * gris_rvb) / (3.0 * E_safe * E_safe)

    # Albedo diffus complet (pour Lab et micro-pentes) avec rebond additif b0 >= 0
    rho_all, b0_all, rho_ok_all = _estimer_diffus_et_rebond(
        rvb_sur_E, nl, loin, cfg.min_led_diffus, cfg.corriger_rebond_cavite, sig_g2=sig_g2
    )

    # couverture du lobe speculaire (pics satures inclus)
    cov = (ok_geom & (th < 8.0)).any(axis=1)
    acc.couvert_0_8[idx[cov]] = True

    # albedo diffus (accumule sur la vue complete)
    n_loin = loin.sum(axis=1)
    acc.rho[idx[rho_ok_all]] += rho_all[rho_ok_all] * n_loin[rho_ok_all, None]
    acc.poids_rho[idx[rho_ok_all]] += n_loin[rho_ok_all]

    # Comptage geometrique des observations valides non saturees (denominateur coherent de taux_sature)
    taille = acc.n * 2 * n_tr
    i_g, j_g = np.nonzero(valide_ns & (tr >= 0))
    if len(i_g):
        flat_g = (idx[i_g] * 2 + pli[j_g]) * n_tr + tr[i_g, j_g]
        acc.compte_ns_geom += np.bincount(flat_g, minlength=taille).astype(np.int64)

    # Variance geometrique scalaire de x_spec = (rvb / E - rho * nl - b0) * nv (moyenne non ponderee sans biais de pic)
    nv_col = nv[:, None]
    echelle_geom = nv_col / E_safe
    rho_all_g = np.where(rho_ok_all, np.nan_to_num(rho_all.mean(axis=1), nan=0.0), 0.0)
    b0_all_g = np.where(rho_ok_all, np.nan_to_num(b0_all.mean(axis=1), nan=0.0), 0.0)
    pred_diff_g = (rho_all_g[:, None] * nl + b0_all_g[:, None]) * E
    # Plancher du signal de bruit sur le diffus attendu : une ombre non modelisee (rvb=0) ne peut pas avoir un poids x100
    i_bruit = np.maximum(gris_rvb, pred_diff_g)
    sigma_x2 = np.maximum((cfg.bruit_a + cfg.bruit_b * i_bruit) * (echelle_geom ** 2), 1e-18)
    sigma_x_c = np.sqrt(cfg.bruit_a + cfg.bruit_b * np.maximum(np.maximum(rvb, pred_diff_g[..., None]), 0.0)) * echelle_geom[..., None]
    # Rejet des ombres non modelisees (support/plateau ou micro-crevasse sur scan reel) : rvb << diffus predit
    ombre_implicite = (pred_diff_g > max(1e-3, 10.0 * math.sqrt(max(cfg.bruit_a, 0.0)))) & (gris_rvb < 0.15 * pred_diff_g)

    # Estimation strictement disjointe de rho_0 (pli 0) et rho_1 (pli 1) pour eviter toute fuite inter-plis
    min_f = max(2, cfg.min_led_diffus // 2)
    for f in (0, 1):
        mask_f = pli[None, :] == f
        loin_f = loin & mask_f
        rho_f, b0_f, rho_ok_f = _estimer_diffus_et_rebond(
            rvb_sur_E, nl, loin_f, min_f, cfg.corriger_rebond_cavite, sig_g2=sig_g2
        )

        # Reflectance speculaire geometriquement corrigee : E[x_spec] = k * c_LED * F * D * G / 4
        x_spec_f = (rvb_sur_E - rho_f[:, None, :] * nl[..., None] - b0_f[:, None, :]) * nv_col[..., None]
        m_ex = valide_ns & ~ombre_implicite & mask_f & rho_ok_f[:, None] & (tr >= 0) & np.isfinite(x_spec_f).all(axis=-1)
        i_o, j_o = np.nonzero(m_ex)
        if len(i_o):
            flat = (idx[i_o] * 2 + f) * n_tr + tr[i_o, j_o]
            sx2 = sigma_x2[i_o, j_o]
            acc.somme_sig2 += np.bincount(flat, weights=sx2, minlength=taille)
            acc.compte += np.bincount(flat, minlength=taille).astype(np.int64)
            for c in range(3):
                acc.somme_x[:, c] += np.bincount(flat, weights=x_spec_f[i_o, j_o, c], minlength=taille)
            acc.sigma_x2_samples.append(sx2[:: max(1, len(sx2) // 50000)])

        # Log-chromaticite speculaire non saturee (Q14) : inclut un plancher de fuite diffuse (15 % du diffus)
        with np.errstate(invalid="ignore", divide="ignore"):
            pred_diff_x = np.maximum(
                (rho_f[:, None, :] * nl[..., None] + b0_f[:, None, :]) * nv_col[..., None], 0.0
            )
            sigma_chi_c = np.sqrt(sigma_x_c ** 2 + (0.15 * pred_diff_x) ** 2)
            m_chi = (
                valide_ns
                & ~ombre_implicite
                & mask_f
                & rho_ok_f[:, None]
                & (th < SEUIL_CHI_DEG)
                & (x_spec_f > 2.0 * sigma_chi_c).all(axis=-1)
            )
            i_c, j_c = np.nonzero(m_chi)
            if len(i_c):
                ex = x_spec_f[i_c, j_c]
                snr = np.clip((ex / np.maximum(sigma_chi_c[i_c, j_c], 1e-12)).min(axis=1), 0.0, MAX_SNR_CHI)
                w_chi = snr * snr
                chi = np.stack([np.log(ex[:, 0] / ex[:, 1]), np.log(ex[:, 2] / ex[:, 1])], axis=1)
                flat_c = idx[i_c] * 2 + f
                for k in range(2):
                    acc.chi[:, k] += np.bincount(flat_c, weights=w_chi * chi[:, k], minlength=acc.n * 2)
                acc.poids_chi += np.bincount(flat_c, weights=w_chi, minlength=acc.n * 2)

    # pics satures non ombres : comptes, jamais melanges a l'exces, plus plancher physique de censure
    i_s, j_s = np.nonzero(pic & (tr >= 0))
    if len(i_s):
        flat = (idx[i_s] * 2 + pli[j_s]) * n_tr + tr[i_s, j_s]
        acc.sature += np.bincount(flat, minlength=taille).astype(np.int64)
        rho_sat_g = np.where(rho_ok_all, np.nan_to_num(rho_all.mean(axis=1), nan=0.0), 0.0)[i_s]
        plancher = np.maximum(
            cfg.seuil_saturation / E_safe[i_s, j_s] - rho_sat_g * nl[i_s, j_s], 0.0
        ) * nv[i_s]
        pos_p = plancher[plancher > 0]
        if pos_p.size:
            acc.sature_plancher_samples.append(pos_p[:: max(1, len(pos_p) // 20000)])

    # echelle du bruit diffus relatif (sous-echantillon)
    m_res = loin & rho_ok_all[:, None]
    if m_res.any():
        exces_diff = (rvb_sur_E - b0_all[:, None, :]) / np.maximum(nl[..., None], 1e-6) - rho_all[:, None, :]
        rho_g = np.maximum(rho_all.mean(axis=1), 1e-3)
        rel = np.abs(exces_diff.mean(axis=-1)) / rho_g[:, None]
        vals = rel[m_res]
        acc.residus_diffus.append(vals[:: max(1, len(vals) // 100000)])

    # micro-pentes optionnelles (tenseur 2x2 invariant par rotation)
    if acc.micro and carte_ids is not None and ob.get("l") is not None:
        n_pts = acc.n
        m_led = rvb.shape[1]
        rad_p = np.zeros((n_pts, m_led, 3))
        E_p = np.zeros((n_pts, m_led))
        l_p = np.zeros((n_pts, m_led, 3))
        th_p = np.zeros((n_pts, m_led))
        ok_p = np.zeros((n_pts, m_led), dtype=bool)
        rho_p = np.full((n_pts, 3), np.nan)
        rad_p[idx] = rvb
        E_p[idx] = E
        l_p[idx] = np.asarray(ob["l"], dtype=np.float64)
        th_p[idx] = th
        ok_p[idx] = loin & rho_ok_all[:, None]
        rho_p[idx[rho_ok_all]] = rho_all[rho_ok_all]
        pente, shadow = extraire_micro_pentes_f14(
            rad_p, E_p, l_p, normales, th_p, ok_p, rho_p, carte_ids, pas_mm,
            seuil_diffus_deg=cfg.seuil_diffus_deg,
        )
        bon = np.isfinite(pente).all(axis=1)
        if bon.any():
            desc = _descripteurs_micro_relief_vue(pente, carte_ids, pas_mm)
            bandes = desc["bandes"]
            for s_idx in range(3):
                bs = bon & np.isfinite(bandes[s_idx]).all(axis=1)
                if bs.any():
                    acc.pente_gxx[s_idx, bs] += bandes[s_idx, bs, 0] ** 2
                    acc.pente_gyy[s_idx, bs] += bandes[s_idx, bs, 1] ** 2
                    acc.pente_gxy[s_idx, bs] += bandes[s_idx, bs, 0] * bandes[s_idx, bs, 1]
            acc.pente_re4[bon] += desc["re4"][bon]
            acc.pente_im4[bon] += desc["im4"][bon]
            acc.pente_den4[bon] += desc["den4"][bon]
            acc.pente_curv2[bon] += desc["curv2"][bon]
            acc.pente_n[bon] += 1.0
            acc.shadow[bon] += np.where(np.isfinite(shadow[bon]), shadow[bon], 0.0)


def _projeter_carte_masque(labels_hit: np.ndarray, hit_y: np.ndarray, hit_x: np.ndarray,
                           masque: np.ndarray) -> np.ndarray:
    """Etiquettes sur 100 % du masque (`-1` hors masque, Q16). Meme logique que `e083.projeter_carte_masque`.

    Recopiee ici pour ne pas importer E083, dont la chaine d'imports charge torch (une dizaine de secondes).
    """
    carte = np.full(masque.shape, -1, dtype=np.int32)
    if len(hit_y) == 0:
        carte[masque] = 0
        return carte
    touche = np.zeros(masque.shape, dtype=bool)
    touche[hit_y, hit_x] = True
    carte[hit_y, hit_x] = labels_hit
    manque = masque & ~touche
    if manque.any():
        idx = ndimage.distance_transform_edt(~touche, return_indices=True)[1]
        carte[manque] = carte[idx[0][manque], idx[1][manque]]
    return carte


# ---------------------------------------------------------------- point d'entree pur

def construire_regions_depuis_table(
    points: np.ndarray,
    normales: np.ndarray,
    aretes_px: np.ndarray,
    obs_par_vue: list[dict[str, Any]],
    n_leds: int,
    pas_mm: float,
    cfg: ConfigPhotometrie,
    hit_y: np.ndarray | None = None,
    hit_x: np.ndarray | None = None,
    masque_2d: np.ndarray | None = None,
    meta: dict[str, Any] | None = None,
    regions_fixes: np.ndarray | None = None,
) -> DonneesRegions:
    """Statistiques suffisantes a 2 plis par region compacte, a partir des observations de plusieurs vues.

    Chaque element de `obs_par_vue` : `pose`, `idx`, `rvb [N_vis, M_v, 3]` (noir deja soustrait), `E`, `nl`, `nv`,
    `theta_h` (deg), `drapeaux`, `led_ids [M_v]`, et `l [N_vis, M_v, 3]` pour les micro-pentes. Aucune hypothese sur
    `n_leds` (P8). Un pli est `(rang_vue + led) % 2` : les deux plis couvrent tous deux les anneaux et les vues.
    Les poids sont unitaires par observation, donc `exces_rvb * sqrt(poids_ang)` est centre et de variance 1.
    L'albedo en Lab est calcule apres division par le 98e centile du maximum des trois canaux.
    """
    if cfg.mode_decoupage not in ("geo", "geo_albedo", "geo_rvb"):
        raise ValueError(f"mode_decoupage inconnu : {cfg.mode_decoupage!r}")
    points = np.asarray(points, dtype=np.float64)
    normales = np.asarray(normales, dtype=np.float64)
    aretes_px = np.asarray(aretes_px, dtype=np.int64).reshape(-1, 2)
    n = len(points)
    n_leds = int(n_leds)
    bornes = np.asarray(cfg.tranches_theta_h, dtype=np.float64)
    n_tr = len(bornes)
    centres_deg = bornes.mean(axis=1)

    gains = np.ones(n_leds)
    gains_rvb = np.ones((n_leds, 3))
    if cfg.calibrer_gains:
        cal = _collecter_calibration(obs_par_vue, cfg, n_leds)
        if cal:
            gains, gains_rvb = _calibrer_gains_led_rvb(cal, cfg, n_leds)

    carte_ids = None
    if cfg.calculer_micro_pentes and hit_y is not None and hit_x is not None and masque_2d is not None:
        carte_ids = np.full(np.asarray(masque_2d).shape, -1, dtype=np.int64)
        carte_ids[np.asarray(hit_y), np.asarray(hit_x)] = np.arange(n)

    acc = _Accumulateurs(n, n_tr, carte_ids is not None)
    for rang, ob in enumerate(obs_par_vue):
        _accumuler_vue(ob, rang, gains_rvb, cfg, bornes, acc, carte_ids, normales, pas_mm)

    echelle_rvb = (
        np.asarray(cfg.echelle_rvb, dtype=np.float64)
        if cfg.echelle_rvb is not None
        else np.ones(3, dtype=np.float64)
    )
    sigma_scene2 = (
        float(np.median(np.concatenate(acc.sigma_x2_samples)))
        if acc.sigma_x2_samples
        else 1.0
    )
    sigma_scene2 = max(sigma_scene2, 1e-18)
    sigma_scene = math.sqrt(sigma_scene2)

    # ---- niveau point : albedo, speculaire, Lab (Q98 sur le canal max pour ne pas ecreter les couleurs vives)
    rho_pt = np.divide(acc.rho, acc.poids_rho[:, None], out=np.full((n, 3), np.nan), where=acc.poids_rho[:, None] > 0)
    rho_pt_phys = rho_pt * echelle_rvb[None, :]
    max_pt = np.where(np.isfinite(rho_pt_phys).all(axis=1), rho_pt_phys.max(axis=1), np.nan)
    echelle_lab = float(np.nanquantile(max_pt, 0.98)) if np.isfinite(max_pt).any() else 1.0
    echelle_lab = echelle_lab if echelle_lab > 0 else 1.0
    lab_pt = rgb_vers_cielab(np.clip(rho_pt_phys / echelle_lab, 0.0, 1.0))

    sx = acc.somme_x.reshape(n, 2, n_tr, 3)
    ss2 = acc.somme_sig2.reshape(n, 2, n_tr)
    cp = acc.compte.reshape(n, 2, n_tr)
    cg = acc.compte_ns_geom.reshape(n, 2, n_tr)
    sp = acc.sature.reshape(n, 2, n_tr)

    # ---- decoupage
    x3 = points / float(cfg.taille_region_mm)
    couleur_pt = None
    if regions_fixes is not None:
        # Contre-épreuve P1 uniquement. Les mesures sont réestimées sur les mêmes groupes de points.
        ids = np.asarray(regions_fixes)
        if ids.shape != (n,) or ids.dtype.kind not in "iu" or (ids < 0).any():
            raise ValueError("regions_fixes doit donner un identifiant entier positif ou nul par point")
        comp = np.unique(ids, return_inverse=True)[1].astype(np.int32)
    elif n == 0:
        z = np.zeros(0, dtype=np.int64)
    elif cfg.mode_decoupage == "geo":
        z = _kmeans_compact(x3, None)
    else:
        proche = centres_deg < 14.0
        n_proche = cp[:, :, proche].sum(axis=(1, 2)).astype(np.float64)
        exc = (sx[:, :, proche, :] * echelle_rvb[None, None, None, :]).sum(axis=(1, 2, 3)) / 3.0
        spec = np.maximum(np.divide(exc, n_proche, out=np.zeros(n), where=n_proche > 0), 0.0)
        n_sat = sp[:, :, proche].sum(axis=(1, 2))
        taux_sat = n_sat / np.maximum(n_sat + cg[:, :, proche].sum(axis=(1, 2)), 1)
        sigma_min_spec = max(SIGMA_MIN_SPEC * echelle_lab, 1e-4)
        positifs = spec[spec > 0]
        echelle_sat = float(np.quantile(positifs, 0.9)) if len(positifs) else sigma_min_spec
        spec = spec + taux_sat * max(echelle_sat, sigma_min_spec)
        couleur_pt = _couleur_rvb_symetrique(rho_pt) if cfg.mode_decoupage == "geo_rvb" else lab_pt
        couleur_norm = _normaliser_robuste(couleur_pt, SIGMA_MIN_LAB)
        spec_norm = np.log1p(np.maximum(_normaliser_robuste(spec[:, None], sigma_min_spec)[:, 0], 0.0))
        extras = np.hstack([cfg.poids_albedo_decoupage * couleur_norm, cfg.poids_spec_decoupage * spec_norm[:, None]])
        z = _kmeans_compact(x3, extras)
    if regions_fixes is None:
        comp = _composantes(z, aretes_px) if n else np.zeros(0, dtype=np.int32)
        if n and len(aretes_px):
            comp = _absorber_petits_eclats(comp, aretes_px, min_px=4, couleur_pt=couleur_pt)
    n_reg = int(comp.max()) + 1 if n else 0

    carte_regions = None
    masque = None
    rgb_moy = None
    if masque_2d is not None:
        masque = np.asarray(masque_2d, dtype=bool)
        if hit_y is not None and hit_x is not None:
            hy = np.asarray(hit_y)
            hx = np.asarray(hit_x)
            carte_regions = _projeter_carte_masque(comp.astype(np.int32), hy, hx, masque)
            if acc.rgb_pose0 is not None and len(hy) == n:
                rgb_moy = np.zeros((*masque.shape, 3), dtype=np.float32)
                rgb_moy[hy, hx] = acc.rgb_pose0 * echelle_rvb.astype(np.float32)[None, :]

    # ---- agregation exacte par region
    S = csr_matrix((np.ones(n), (comp, np.arange(n))), shape=(n_reg, n))

    def somme(a: np.ndarray) -> np.ndarray:
        a = np.asarray(a, dtype=np.float64)
        plat = a.reshape(n, -1)
        return np.asarray(S @ plat).reshape((n_reg, *a.shape[1:]))

    poids_px = np.asarray(S.sum(axis=1)).ravel().astype(np.float64)
    centres_3d = somme(points) / np.maximum(poids_px, 1.0)[:, None]
    nm = somme(normales)
    norme = np.linalg.norm(nm, axis=1, keepdims=True)
    premier = np.full(n_reg, 0, dtype=np.int64)
    premier[comp[::-1]] = np.arange(n)[::-1]
    normales_moy = np.where(norme > 1e-12, nm / np.maximum(norme, 1e-12), normales[premier] if n else nm)

    sx_r = somme(sx)
    ss2_r = somme(ss2)
    c_r = somme(cp)
    cg_r = somme(cg)
    s_r = somme(sp)
    plein = (c_r > 0) & (ss2_r > 0)
    x_bar_r = np.where(plein[..., None], sx_r / np.maximum(c_r, 1.0)[..., None], np.nan)
    exces_rvb = x_bar_r / sigma_scene
    exces_brut_rvb = x_bar_r * echelle_rvb[None, None, None, :]
    w_raw_r = np.where(plein, sigma_scene2 * (c_r ** 2) / np.maximum(ss2_r, 1e-300), 0.0)
    # Borne la precision effective par observation dans [0.25, 4.0] pour qu'une crevasse sombre ne domine jamais un bloc
    w_r = np.where(plein, np.clip(w_raw_r, 0.25 * c_r, 4.0 * c_r), 0.0)
    total_ang = cg_r + s_r
    taux_sature = np.divide(s_r, total_ang, out=np.zeros_like(s_r), where=total_ang > 0)

    pchi = somme(acc.poids_chi.reshape(n, 2))
    chi_r = somme(acc.chi.reshape(n, 2, 2))
    chi_spec = np.where((pchi > 0)[..., None], chi_r / np.maximum(pchi, 1e-300)[..., None], np.nan)
    if cfg.echelle_rvb is not None:
        chi_offset = np.array([math.log(echelle_rvb[0] / echelle_rvb[1]), math.log(echelle_rvb[2] / echelle_rvb[1])])
        chi_spec = np.where(np.isfinite(chi_spec), chi_spec + chi_offset[None, None, :], np.nan)

    p_rho = somme(acc.poids_rho)
    rho_r = somme(acc.rho)
    albedo_rvb = np.where((p_rho > 0)[:, None], rho_r / np.maximum(p_rho, 1e-300)[:, None], np.nan) * echelle_rvb[None, :]
    albedo_lab = rgb_vers_cielab(np.clip(albedo_rvb / echelle_lab, 0.0, 1.0))

    micro_relief = None
    if acc.micro:
        nn = somme(acc.pente_n)
        sh = somme(acc.shadow)
        ok = nn > 0
        cols_mr: list[np.ndarray] = []
        for s_idx in range(3):
            gxx = somme(acc.pente_gxx[s_idx])
            gyy = somme(acc.pente_gyy[s_idx])
            gxy = somme(acc.pente_gxy[s_idx])
            mxx = np.divide(gxx, nn, out=np.full(n_reg, np.nan), where=ok)
            myy = np.divide(gyy, nn, out=np.full(n_reg, np.nan), where=ok)
            mxy = np.divide(gxy, nn, out=np.full(n_reg, np.nan), where=ok)
            tr_g = mxx + myy
            disc = np.sqrt(np.maximum((mxx - myy) ** 2 + 4.0 * mxy ** 2, 0.0))
            l_max = np.sqrt(np.maximum(0.5 * (tr_g + disc), 0.0))
            l_min = np.sqrt(np.maximum(0.5 * (tr_g - disc), 0.0))
            aniso = np.divide(disc, tr_g + 1e-12, out=np.full(n_reg, np.nan), where=ok)
            cols_mr.extend([
                np.where(ok, np.log1p(l_max / 0.05), np.nan),
                np.where(ok, np.log1p(l_min / 0.05), np.nan),
                aniso,
            ])
        re4_r = somme(acc.pente_re4)
        im4_r = somme(acc.pente_im4)
        den4_r = somme(acc.pente_den4)
        h4 = np.divide(np.sqrt(re4_r ** 2 + im4_r ** 2), den4_r + 1e-12, out=np.full(n_reg, np.nan), where=ok)
        curv_r = somme(acc.pente_curv2)
        curv_rms = np.where(ok, np.log1p(np.sqrt(np.maximum(np.divide(curv_r, nn, out=np.zeros(n_reg), where=ok), 0.0)) / 0.1), np.nan)
        sh_m = np.where(ok, np.log1p(np.maximum(np.divide(sh, nn, out=np.zeros(n_reg), where=ok), 0.0) / 0.05), np.nan)
        cols_mr.extend([h4, curv_rms, sh_m])
        micro_relief = np.stack(cols_mr, axis=1)

    # ---- graphe d'adjacence
    if len(aretes_px):
        ra, rb = comp[aretes_px[:, 0]], comp[aretes_px[:, 1]]
        diff = ra != rb
        paires = np.column_stack((np.minimum(ra[diff], rb[diff]), np.maximum(ra[diff], rb[diff])))
        if len(paires):
            aretes, longueurs = np.unique(paires, axis=0, return_counts=True)
        else:
            aretes, longueurs = np.zeros((0, 2)), np.zeros(0)
    else:
        aretes, longueurs = np.zeros((0, 2)), np.zeros(0)

    sigma_diffus = 0.0
    if acc.residus_diffus:
        sigma_diffus = float(1.4826 * np.median(np.concatenate(acc.residus_diffus)))

    seuil_sature_brut = 0.0
    if acc.sature_plancher_samples:
        seuil_sature_brut = float(np.median(np.concatenate(acc.sature_plancher_samples))) * float(echelle_rvb.mean())

    cov_reg = somme(acc.couvert_0_8.astype(np.float64)) > 0
    total_sat, total_obs = float(s_r.sum()), float(cg_r.sum() + s_r.sum())
    meta_out: dict[str, Any] = dict(meta or {})
    meta_out.update({
        "n_leds": n_leds,
        "pas_mm": float(pas_mm),
        "n_points": int(n),
        "n_vues": len(obs_par_vue),
        "taux_couverture_0_8_px": float(acc.couvert_0_8.mean()) if n else 0.0,
        "taux_couverture_0_8_reg": float(cov_reg.mean()) if n_reg else 0.0,
        "taux_sature_global": total_sat / total_obs if total_obs else 0.0,
        "echelle_albedo_lab": echelle_lab,
        "sigma_scene": sigma_scene,
        "seuil_sature_brut": seuil_sature_brut,
        "echelle_rvb": echelle_rvb.tolist(),
        "tranches_bornes_deg": [[float(lo), float(hi)] for lo, hi in bornes],
    })

    # Resume compact par pixel touche pour affinage de frontieres post-fusion (optionnel, zero effet si K == 1)
    px_hit_y = None
    px_hit_x = None
    px_spec_etroit = None
    px_w_etroit = None
    px_taux_sat = None
    px_lab_out = None
    if hit_y is not None and hit_x is not None and n > 0:
        px_hit_y = np.asarray(hit_y, dtype=np.int32)
        px_hit_x = np.asarray(hit_x, dtype=np.int32)
        # Privilegie le coeur speculaire (< 8 deg) pour un contraste net sur les bandes fines (s02c), repli < 15 deg sinon
        coeur_px = centres_deg < 8.0
        etr_px = coeur_px if coeur_px.any() else (centres_deg < 15.0)
        if etr_px.any():
            c_etr = cp[:, :, etr_px].sum(axis=(1, 2)).astype(np.float64)
            s_etr = sx[:, :, etr_px, :].sum(axis=(1, 2))
            ss_etr = ss2[:, :, etr_px].sum(axis=(1, 2))
            cg_etr = cg[:, :, etr_px].sum(axis=(1, 2)).astype(np.float64)
            sp_etr = sp[:, :, etr_px].sum(axis=(1, 2)).astype(np.float64)
            ok_pe = (c_etr > 0) & (ss_etr > 0)
            px_spec_etroit = np.where(
                ok_pe[:, None], (s_etr / np.maximum(c_etr, 1.0)[:, None]) / sigma_scene, np.nan
            ).astype(np.float32)
            w_pe = np.where(ok_pe, sigma_scene2 * (c_etr ** 2) / np.maximum(ss_etr, 1e-300), 0.0)
            px_w_etroit = np.where(ok_pe, np.clip(w_pe, 0.25 * c_etr, 4.0 * c_etr), 0.0).astype(np.float32)
            px_taux_sat = np.divide(
                sp_etr, cg_etr + sp_etr, out=np.zeros(n, dtype=np.float64), where=(cg_etr + sp_etr) > 0
            ).astype(np.float32)
        else:
            px_spec_etroit = np.full((n, 3), np.nan, dtype=np.float32)
            px_w_etroit = np.zeros(n, dtype=np.float32)
            px_taux_sat = np.zeros(n, dtype=np.float32)
        px_lab_out = lab_pt.astype(np.float32)

    return DonneesRegions(
        n_regions=n_reg,
        n_tranches=n_tr,
        tranches_centres_deg=centres_deg.astype(np.float64),
        poids_px=poids_px,
        centres_3d=centres_3d,
        normales_moy=normales_moy,
        aretes=aretes.astype(np.int32).reshape(-1, 2),
        longueurs_aretes=longueurs.astype(np.float64),
        exces_rvb=exces_rvb,
        exces_brut_rvb=exces_brut_rvb,
        poids_ang=w_r,
        compte_ang=np.rint(c_r).astype(np.int32),
        compte_sature=np.rint(s_r).astype(np.int32),
        taux_sature=taux_sature,
        chi_spec=chi_spec,
        poids_chi=pchi,
        albedo_rvb=albedo_rvb,
        albedo_lab=albedo_lab,
        gains_led=gains.astype(np.float64),
        sigma_diffus=sigma_diffus,
        micro_relief=micro_relief,
        carte_regions=carte_regions,
        masque=masque,
        rgb_moy=rgb_moy,
        px_hit_y=px_hit_y,
        px_hit_x=px_hit_x,
        px_spec_etroit=px_spec_etroit,
        px_w_etroit=px_w_etroit,
        px_taux_sat=px_taux_sat,
        px_lab=px_lab_out,
        meta=meta_out,
    )


# ---------------------------------------------------------------- scene reelle ou synthetique, avec cache

_ARRAYS_CACHE = (
    "tranches_centres_deg", "poids_px", "centres_3d", "normales_moy", "aretes", "longueurs_aretes", "exces_rvb",
    "exces_brut_rvb", "poids_ang", "compte_ang", "compte_sature", "taux_sature", "chi_spec", "poids_chi",
    "albedo_rvb", "albedo_lab", "gains_led", "micro_relief", "carte_regions", "masque", "rgb_moy",
    "px_hit_y", "px_hit_x", "px_spec_etroit", "px_w_etroit", "px_taux_sat", "px_lab",
)
_ARRAYS_OPTIONNELS = frozenset({
    "micro_relief", "carte_regions", "masque", "rgb_moy",
    "px_hit_y", "px_hit_x", "px_spec_etroit", "px_w_etroit", "px_taux_sat", "px_lab",
})


def _ecrire_cache(donnees: DonneesRegions, chemin: Path, hash_cfg: str) -> None:
    arrays = {k: getattr(donnees, k) for k in _ARRAYS_CACHE if getattr(donnees, k) is not None}
    entete = {
        "hash_config": hash_cfg,
        "n_regions": int(donnees.n_regions),
        "n_tranches": int(donnees.n_tranches),
        "sigma_diffus": float(donnees.sigma_diffus),
        "meta": donnees.meta,
    }
    chemin.parent.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    tmp_npz = chemin.with_name(f"{chemin.name}.{pid}.tmp.npz")
    tmp_json = chemin.with_name(f"{chemin.name}.{pid}.tmp.json")
    np.savez_compressed(tmp_npz, **arrays)
    os.replace(tmp_npz, chemin.with_suffix(".npz"))
    tmp_json.write_text(json.dumps(entete, indent=1, default=str), encoding="utf-8")
    os.replace(tmp_json, chemin.with_suffix(".json"))


def _lire_cache(chemin: Path, hash_cfg: str) -> DonneesRegions | None:
    f_npz, f_json = chemin.with_suffix(".npz"), chemin.with_suffix(".json")
    if not (f_npz.exists() and f_json.exists()):
        return None
    try:
        entete = json.loads(f_json.read_text(encoding="utf-8"))
        if entete.get("hash_config") != hash_cfg:
            return None
        with np.load(f_npz) as z:
            arrays = {k: z[k] for k in z.files}
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, EOFError):
        return None
    if any(k not in arrays for k in _ARRAYS_CACHE if k not in _ARRAYS_OPTIONNELS):
        return None
    return DonneesRegions(
        n_regions=int(entete["n_regions"]),
        n_tranches=int(entete["n_tranches"]),
        sigma_diffus=float(entete["sigma_diffus"]),
        meta=entete["meta"],
        micro_relief=arrays.pop("micro_relief", None),
        carte_regions=arrays.pop("carte_regions", None),
        masque=arrays.pop("masque", None),
        rgb_moy=arrays.pop("rgb_moy", None),
        px_hit_y=arrays.pop("px_hit_y", None),
        px_hit_x=arrays.pop("px_hit_x", None),
        px_spec_etroit=arrays.pop("px_spec_etroit", None),
        px_w_etroit=arrays.pop("px_w_etroit", None),
        px_taux_sat=arrays.pop("px_taux_sat", None),
        px_lab=arrays.pop("px_lab", None),
        **arrays,
    )


def _aretes_pixels_geometriques(
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    points: np.ndarray,
    normales: np.ndarray,
    forme: tuple[int, int],
    pas_mm: float,
    cos_discontinuite: float,
) -> np.ndarray:
    """Aretes 4-voisines entre pixels touches, coupees aux discontinuites de profondeur ou de normale."""
    h, w = forme
    id_carte = np.full((h, w), -1, dtype=np.int32)
    id_carte[hit_y, hit_x] = np.arange(len(hit_y), dtype=np.int32)
    paires = []
    u_h, v_h = id_carte[:, :-1], id_carte[:, 1:]
    ok_h = (u_h >= 0) & (v_h >= 0)
    if ok_h.any():
        paires.append(np.column_stack((u_h[ok_h], v_h[ok_h])))
    u_v, v_v = id_carte[:-1, :], id_carte[1:, :]
    ok_v = (u_v >= 0) & (v_v >= 0)
    if ok_v.any():
        paires.append(np.column_stack((u_v[ok_v], v_v[ok_v])))
    if not paires:
        return np.zeros((0, 2), dtype=np.int32)
    aretes = np.vstack(paires).astype(np.int32)
    seuil_dist = max(3.5 * pas_mm, 2.5)
    dist = np.linalg.norm(points[aretes[:, 0]] - points[aretes[:, 1]], axis=1)
    cos_n = (normales[aretes[:, 0]] * normales[aretes[:, 1]]).sum(axis=1)
    garder = (dist <= seuil_dist) & (cos_n >= float(cos_discontinuite))
    return aretes[garder]


def _selectionner_poses_depuis_centres(centres_cam: np.ndarray, pose_cible: int = 0, n_vues: int = 8) -> list[int]:
    """Meme selection deterministe que `e083.selectionner_poses`, sans charger le maillage."""
    n_poses = len(centres_cam)
    if n_vues <= 1 or n_poses <= 1:
        return [int(pose_cible)]
    dirs = centres_cam / np.maximum(np.linalg.norm(centres_cam, axis=-1, keepdims=True), 1e-12)
    ang_cible = np.degrees(np.arccos(np.clip(dirs @ dirs[pose_cible], -1.0, 1.0)))
    ang_all = np.degrees(np.arccos(np.clip(dirs @ dirs.T, -1.0, 1.0)))
    pref = [i for i in range(n_poses) if i != pose_cible and 12.0 <= ang_cible[i] <= 62.0]
    sec = [i for i in range(n_poses) if i != pose_cible and i not in pref and ang_cible[i] <= 78.0]
    reste = [i for i in range(n_poses) if i != pose_cible and i not in pref and i not in sec]
    choisies = [int(pose_cible)]
    for pool in (pref, sec, reste):
        dispo = list(pool)
        while len(choisies) < n_vues and dispo:
            meilleur = max(
                dispo,
                key=lambda idx: (min(float(ang_all[idx, c]) for c in choisies), -abs(float(ang_cible[idx]) - 35.0)),
            )
            choisies.append(int(meilleur))
            dispo.remove(meilleur)
    return choisies


def _poses_rapides_sfm(jeu: str, objet: str, tier: str, pose_cible: int, n_vues: int) -> list[int] | None:
    """Calcule les poses depuis `sfm.json` seul pour consulter le cache avant de charger `gt.ply`."""
    if "MATERIALS_SEG_DATA" not in os.environ:
        return None
    sfm_path = Path(os.environ["MATERIALS_SEG_DATA"]) / jeu / objet / "mvps" / tier / "sfm.json"
    if not sfm_path.is_file():
        return None
    try:
        sfm = json.loads(sfm_path.read_text(encoding="utf-8"))
        transformations = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
        vues = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
        n_poses = len(vues)
        M = np.diag([1.0, -1.0, -1.0])
        C = np.stack([M @ np.array(transformations[vues[k]["poseId"]]["center"], float) for k in range(n_poses)])
        return _selectionner_poses_depuis_centres(C, pose_cible=pose_cible, n_vues=n_vues)
    except Exception:
        return None


def _lisser_normales_aretes(scene, points: np.ndarray, n_geo: np.ndarray, rayon: float = 0.25, cos_min: float = 0.85) -> np.ndarray:
    """Lisse les normales des maillages scannes dans un rayon de 0,25 mm sans casser les aretes vives (> 30 deg)."""
    if not hasattr(scene, "maillage") or not hasattr(scene, "arbre_faces"):
        return n_geo
    voisins = scene.arbre_faces.query_ball_point(points, rayon, workers=-1)
    nombre = np.fromiter(map(len, voisins), int, len(voisins))
    if nombre.sum() == 0:
        return n_geo
    i = np.repeat(np.arange(len(points)), nombre)
    j = np.concatenate(voisins).astype(int)
    nf = scene.maillage.face_normals[j]
    poids = scene.maillage.area_faces[j] * ((nf * n_geo[i]).sum(1) >= cos_min)
    n = np.zeros((len(points), 3), dtype=np.float64)
    np.add.at(n, i, nf * poids[:, None])
    norme = np.linalg.norm(n, axis=1, keepdims=True)
    bon = norme[:, 0] > 1e-12
    out = n_geo.copy()
    out[bon] = n[bon] / norme[bon]
    return out


def extraire_regions_scene(
    jeu: str,
    objet: str,
    tier: str = "d8",
    n_vues: int = 8,
    pose_cible: int = 0,
    cfg: ConfigPhotometrie | None = None,
    cache_dir: Path | None = None,
) -> DonneesRegions:
    """Charge une scene, mesure `n_vues` poses deterministes sous toutes les LED, puis construit les regions.

    Le cache (`.npz` et `.json`) est cle par `hash_config_photometrie` : changer un reglage, un objet ou les poses
    change le nom du fichier, et l'entete est reverifiee a la lecture. Rien n'est lu dans `verite/`.
    """
    cfg = cfg or ConfigPhotometrie()
    return extraire_regions_multi_modes(
        jeu=jeu,
        objet=objet,
        cfgs={cfg.mode_decoupage: cfg},
        tier=tier,
        n_vues=n_vues,
        pose_cible=pose_cible,
        cache_dir=cache_dir,
    )[cfg.mode_decoupage]


def extraire_regions_multi_modes(
    jeu: str,
    objet: str,
    cfgs: dict[str, ConfigPhotometrie],
    tier: str = "d8",
    n_vues: int = 8,
    pose_cible: int = 0,
    cache_dir: Path | None = None,
) -> dict[str, DonneesRegions]:
    """Extrait plusieurs modes de decoupage (ex. `geo` et `geo_albedo`) en une seule lecture des EXR et du maillage."""
    from matseg.e083_signatures_denses import (
        lancer_pixels_pose,
        selectionner_poses,
    )
    from matseg.mesures import charger_scene, mesures_pose

    t0 = time.perf_counter()
    resultats: dict[str, DonneesRegions] = {}
    manquants: dict[str, ConfigPhotometrie] = {}

    with GARDE_VERITE:
        # Consultation rapide du cache sous GARDE_VERITE avant de charger `gt.ply` et de construire Embree
        if cache_dir is not None:
            poses_rapides = _poses_rapides_sfm(jeu, objet, tier, pose_cible=pose_cible, n_vues=n_vues)
            if poses_rapides is not None:
                for cle, cfg in cfgs.items():
                    h_r = hash_config_photometrie(cfg, jeu, objet, tier, poses_rapides)
                    base_r = Path(cache_dir) / f"regions_{jeu}_{objet}_{tier}_{h_r}"
                    en_cache = _lire_cache(base_r, h_r)
                    if en_cache is not None:
                        resultats[cle] = en_cache
                    else:
                        manquants[cle] = cfg
                if not manquants:
                    return resultats
            else:
                manquants = dict(cfgs)
        else:
            manquants = dict(cfgs)

        scene = charger_scene(objet, tier=tier, jeu=jeu)
        poses = selectionner_poses(scene, pose_cible=pose_cible, n_vues=n_vues)
        hashes: dict[str, str] = {}
        bases: dict[str, Path | None] = {}
        a_calculer: dict[str, ConfigPhotometrie] = {}
        for cle, cfg in manquants.items():
            h = hash_config_photometrie(cfg, jeu, objet, tier, poses)
            hashes[cle] = h
            base = Path(cache_dir) / f"regions_{jeu}_{objet}_{tier}_{h}" if cache_dir is not None else None
            bases[cle] = base
            if base is not None:
                en_cache = _lire_cache(base, h)
                if en_cache is not None:
                    resultats[cle] = en_cache
                    continue
            a_calculer[cle] = cfg

        if not a_calculer:
            del scene
            gc.collect()
            return resultats

        n_leds = int(len(scene.led_pos))
        geom = lancer_pixels_pose(scene, pose=pose_cible)
        pts, n_geo = geom["points"], geom["normales"]
        n_lisse = _lisser_normales_aretes(scene, pts, n_geo, rayon=0.25, cos_min=0.85)
        besoin_l = any(c.calculer_micro_pentes for c in a_calculer.values())
        seuil_sat = next(iter(a_calculer.values())).seuil_saturation
        obs: list[dict[str, Any]] = []
        for k in poses:
            idx, tab = mesures_pose(scene, k, pts, n_lisse, n_geo, soustraire_noir=True,
                                    seuil_saturation=seuil_sat)
            obs.append({
                "pose": int(k),
                "idx": idx.astype(np.int32),
                "rvb": np.asarray(tab["rvb"], dtype=np.float32),
                "E": np.asarray(tab["E"], dtype=np.float32),
                "nl": np.asarray(tab["nl"], dtype=np.float32),
                "nv": np.asarray(tab["nv"], dtype=np.float32),
                "theta_h": np.degrees(np.arccos(np.clip(tab["nh"], -1.0, 1.0))).astype(np.float32),
                "drapeaux": np.asarray(tab["drapeaux"], dtype=np.uint8),
                "led_ids": np.arange(tab["rvb"].shape[1], dtype=np.int32),
                "l": np.asarray(tab["l"], dtype=np.float32) if besoin_l else None,
            })
        # Libere le maillage 3D et l'arbre Embree avant l'aggregation en regions (economie > 1 Go RAM)
        del scene
        gc.collect()

        for cle, cfg in a_calculer.items():
            aretes_px = _aretes_pixels_geometriques(
                geom["hit_y"], geom["hit_x"], pts, n_lisse, geom["masque"].shape,
                geom["pas_mm"], cos_discontinuite=cfg.cos_discontinuite,
            )
            donnees = construire_regions_depuis_table(
                pts, n_lisse, aretes_px, obs, n_leds, geom["pas_mm"], cfg,
                hit_y=geom["hit_y"], hit_x=geom["hit_x"], masque_2d=geom["masque"],
            )
            donnees.meta.update({
                "jeu": jeu,
                "objet": objet,
                "tier": tier,
                "poses": [int(p) for p in poses],
                "pas_mm": float(geom["pas_mm"]),
                "n_leds": n_leds,
                "hash_config": hashes[cle],
                "duree_s": float(time.perf_counter() - t0),
            })
            if bases[cle] is not None:
                _ecrire_cache(donnees, bases[cle], hashes[cle])
            resultats[cle] = donnees
        del obs
        gc.collect()
    return resultats


def extraire_regions_sphere_multi_modes(
    cas: str,
    cfgs: dict[str, ConfigPhotometrie],
    n_vues: int = 8,
    pose_cible: int = 0,
    cache_dir: Path | None = None,
) -> dict[str, DonneesRegions]:
    """Extrait les regions compactes d'une sphere de calibration (`lambertian` ou `specular`) sous GARDE_VERITE."""
    from matseg.e083_signatures_denses import lancer_pixels_pose, selectionner_poses
    from matseg.mesures import mesures_pose
    from matseg.spheres import charger_scene_sphere

    t0 = time.perf_counter()
    resultats: dict[str, DonneesRegions] = {}
    with GARDE_VERITE:
        scene = charger_scene_sphere(cas)
        poses = selectionner_poses(scene, pose_cible=pose_cible, n_vues=n_vues)
        a_calculer: dict[str, ConfigPhotometrie] = {}
        hashes: dict[str, str] = {}
        bases: dict[str, Path | None] = {}
        for cle, cfg in cfgs.items():
            h = hash_config_photometrie(cfg, "martine_spheres", f"sphere_{cas}", "d4", poses)
            hashes[cle] = h
            base = Path(cache_dir) / f"regions_sphere_{cas}_d4_{h}" if cache_dir is not None else None
            bases[cle] = base
            if base is not None:
                en_cache = _lire_cache(base, h)
                if en_cache is not None:
                    resultats[cle] = en_cache
                    continue
            a_calculer[cle] = cfg
        if not a_calculer:
            return resultats

        n_leds = int(len(scene.led_pos))
        geom = lancer_pixels_pose(scene, pose=pose_cible)
        pts = geom["points"]
        n_exact = pts - scene.centre[None, :]
        n_exact = n_exact / np.maximum(np.linalg.norm(n_exact, axis=1, keepdims=True), 1e-12)
        besoin_l = any(c.calculer_micro_pentes for c in a_calculer.values())
        seuil_sat = next(iter(a_calculer.values())).seuil_saturation
        obs: list[dict[str, Any]] = []
        for k in poses:
            idx, tab = mesures_pose(scene, k, pts, n_exact, n_exact, soustraire_noir=True, seuil_saturation=seuil_sat)
            obs.append({
                "pose": int(k),
                "idx": idx.astype(np.int32),
                "rvb": np.asarray(tab["rvb"], dtype=np.float32),
                "E": np.asarray(tab["E"], dtype=np.float32),
                "nl": np.asarray(tab["nl"], dtype=np.float32),
                "nv": np.asarray(tab["nv"], dtype=np.float32),
                "theta_h": np.degrees(np.arccos(np.clip(tab["nh"], -1.0, 1.0))).astype(np.float32),
                "drapeaux": np.asarray(tab["drapeaux"], dtype=np.uint8),
                "led_ids": np.arange(tab["rvb"].shape[1], dtype=np.int32),
                "l": np.asarray(tab["l"], dtype=np.float32) if besoin_l else None,
            })
        del scene
        gc.collect()
        for cle, cfg in a_calculer.items():
            aretes_px = _aretes_pixels_geometriques(
                geom["hit_y"], geom["hit_x"], pts, n_exact, geom["masque"].shape,
                geom["pas_mm"], cos_discontinuite=cfg.cos_discontinuite,
            )
            donnees = construire_regions_depuis_table(
                pts, n_exact, aretes_px, obs, n_leds, geom["pas_mm"], cfg,
                hit_y=geom["hit_y"], hit_x=geom["hit_x"], masque_2d=geom["masque"],
            )
            donnees.meta.update({
                "jeu": "martine_spheres",
                "objet": f"sphere_{cas}",
                "tier": "d4",
                "poses": [int(p) for p in poses],
                "pas_mm": float(geom["pas_mm"]),
                "n_leds": n_leds,
                "hash_config": hashes[cle],
                "duree_s": float(time.perf_counter() - t0),
            })
            if bases[cle] is not None:
                _ecrire_cache(donnees, bases[cle], hashes[cle])
            resultats[cle] = donnees
    return resultats


def calibrer_echelle_spheres(
    n_vues: int = 4,
    pose_cible: int = 0,
    albedo_rouge_ref: float = 0.75,
    cache_dir: Path | None = None,
) -> tuple[float, float, float]:
    """Calibre dynamiquement `echelle_rvb` (P8) depuis les spheres mate et brillante, sans constante MARTINE figee."""
    cfg_brut = ConfigPhotometrie(mode_decoupage="geo", echelle_rvb=None)
    d_lam = extraire_regions_sphere_multi_modes(
        "lambertian", {"geo": cfg_brut}, n_vues=n_vues, pose_cible=pose_cible, cache_dir=cache_dir
    )["geo"]
    alb_lam = d_lam.albedo_rvb[np.isfinite(d_lam.albedo_rvb).all(axis=1)]
    if len(alb_lam) == 0:
        return (1.0, 1.0, 1.0)
    # Convention `albedo_rvb = I / (E * nl) = rho / pi` -> echelle rouge = (albedo_rouge_ref / pi) / median(alb_lam_R)
    med_r = float(np.median(alb_lam[:, 0]))
    echelle_r = (float(albedo_rouge_ref) / math.pi) / max(med_r, 1e-6)
    # Couleur du reflet de la sphere brillante pour equilibrer R, V, B (reflet dielectrique achromatique)
    d_spc = extraire_regions_sphere_multi_modes(
        "specular", {"geo": cfg_brut}, n_vues=n_vues, pose_cible=pose_cible, cache_dir=cache_dir
    )["geo"]
    chi = d_spc.chi_spec
    w_chi = d_spc.poids_chi
    ok_c = np.isfinite(chi).all(axis=-1) & (w_chi > 0)
    if ok_c.any():
        w_tot = float(w_chi[ok_c].sum())
        chi_m = (chi[ok_c] * w_chi[ok_c, None]).sum(axis=0) / max(w_tot, 1e-12)
        c_led = np.array([math.exp(float(np.clip(chi_m[0], -2.0, 2.0))), 1.0, math.exp(float(np.clip(chi_m[1], -2.0, 2.0)))])
        ech = echelle_r * c_led[0] / np.maximum(c_led, 1e-3)
        return (float(ech[0]), float(ech[1]), float(ech[2]))
    return (float(echelle_r), float(echelle_r), float(echelle_r))

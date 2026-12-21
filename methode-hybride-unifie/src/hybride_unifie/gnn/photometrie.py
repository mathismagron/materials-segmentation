# Provenance : vendore en autonomie depuis `methode/reseau-regions` (commit ac55f86 sur base V4.5 7994485, audit PASS).
# Import interne reecrit vers `hybride_unifie.gnn`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Extraction photometrique dense 2 mm, calibration globale des gains LED (P8), micro-pentes F1-4 et cache `.npz`.

Respecte strictement :
- P8 : aucune constante de 30 LED ni d'echelle MARTINE codee en dur.
- Q14 : chromaticite speculaire ponderee `SNR^2` et exces physique RVB.
- Q15 : micro-pentes multi-echelles F1-4 (composante lisse soustraite avant division par l'albedo : 0 sur imprimes plats).
- P1 : test de recoloration diffuse reelle sur les observations brutes avant tout decoupage/calibration.
- Anti-fuite : toute lecture passe dans `GARDE_VERITE`.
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

from hybride_unifie.gnn.garde import GARDE_VERITE, racine_donnees, verifier_scene_autorisee
from hybride_unifie.gnn.geometrie import (
    LED_EXCLUE,
    NL_NEGATIF,
    OMBRE,
    SATURE,
    Scene,
    charger_scene,
    charger_scene_sphere,
    lancer_pixels_pose,
    lisser_normales_aretes,
    mesures_pose,
    selectionner_poses,
)
from hybride_unifie.gnn.types import ConfigPhotometrie, DonneesRegions
from hybride_unifie.recoloration import MODES_P1, VERSION_P1

SEUIL_HORS_REFLET_DEG = 25.0
SEUIL_CHI_DEG = 16.0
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
            return np.where(n > 0, trie[idx0, lo] + frac * (trie[idx0, hi] - trie[idx0, lo]), np.nan)
        if a.ndim == 3:
            idx0 = np.arange(a.shape[0])[:, None]
            idx2 = np.arange(a.shape[2])[None, :]
            return np.where(n > 0, trie[idx0, lo, idx2] + frac * (trie[idx0, hi, idx2] - trie[idx0, lo, idx2]), np.nan)
    return _sans_alerte(np.nanquantile, a, q, axis=1)


# ---------------------------------------------------------------- calibration globale robuste des gains LED (P8)

def _moindres_carres_gains_ponderes(
    y: np.ndarray,
    w: np.ndarray,
    led: np.ndarray,
    n_leds: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Moindres carres ponderes (IRLS Huber) de `y = u[led] + a[ligne]` avec elimination de `a` par Schur."""
    w = np.where(np.isfinite(y) & (w > 0), w, 0.0)
    w_l = w.sum(axis=1)
    lignes = w_l > 0
    if not lignes.any():
        return np.zeros(n_leds, dtype=np.float64), np.zeros(len(y), dtype=np.float64)
    wl = w[lignes]
    yl = np.where(wl > 0, y[lignes], 0.0)
    ll = led[lignes]
    sum_wl = w_l[lignes]
    moy = (wl * yl).sum(axis=1) / sum_wl

    # Matrice d'incidence ponderee par LED [n_lignes, n_leds]
    W_led = np.zeros((len(wl), n_leds), dtype=np.float64)
    rr, cc = np.nonzero(wl > 0)
    np.add.at(W_led, (rr, ll[rr, cc]), wl[rr, cc])
    s_led = W_led / np.sqrt(sum_wl)[:, None]
    K = np.diag(W_led.sum(axis=0)) - s_led.T @ s_led
    rhs = np.zeros(n_leds, dtype=np.float64)
    np.add.at(rhs, ll[rr, cc], wl[rr, cc] * (yl[rr, cc] - moy[rr]))

    vals, vecs = np.linalg.eigh(K)
    inv = np.where(vals > 1e-9 * max(float(vals.max()), 1.0), 1.0 / np.where(vals > 0, vals, 1.0), 0.0)
    u = vecs @ (inv * (vecs.T @ rhs))
    avec = W_led.sum(axis=0) > 0
    if avec.any():
        u[avec] -= u[avec].mean()
    u[~avec] = 0.0
    a = np.zeros(len(y), dtype=np.float64)
    a[lignes] = moy - (W_led * u[None, :]).sum(axis=1) / sum_wl
    return u, a


def calibrer_gains_led(
    radiances: np.ndarray,
    irradiances: np.ndarray,
    nl: np.ndarray,
    theta_h: np.ndarray,
    valide: np.ndarray,
    ids_vues: np.ndarray,
    ids_led: np.ndarray,
    n_leds: int,
    n_passes: int = 4,
    *,
    bruit_a: float = 0.0,
    seuil_diffus_deg: float = SEUIL_HORS_REFLET_DEG,
) -> np.ndarray:
    """Calibration globale robuste des gains LED par `(site, vue)` (amorce mediane + IRLS Huber, P8 `M` arbitraire)."""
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
        raise ValueError("ids_vues doit correspondre aux lignes de radiances")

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
    a = np.zeros(len(lignes), dtype=np.float64)
    compte_all = np.bincount(led_i[util], minlength=n_leds)
    if not (compte_all > 0).any():
        return gains_un

    # 1. Amorce robuste par medianes alternees (insensible aux reflets/ombres)
    for _ in range(max(2, int(n_passes))):
        a = _nanquantile_axis1(np.where(util, y - u[led_i], np.nan), 0.5)
        a = np.where(np.isfinite(a), a, 0.0)
        reste = y - a[:, None]
        for m in np.flatnonzero(compte_all):
            u[m] = float(np.median(reste[util & (led_i == m)]))
        avec = compte_all > 0
        u[avec] -= u[avec].mean()
        u[~avec] = 0.0

    # 2. Raffinement IRLS Huber/biweight (jamais de coupe dure pouvant effondrer une LED)
    for _ in range(5):
        res = np.where(util, y - u[led_i] - a[:, None], np.nan)
        abs_r = np.abs(res[util])
        mad = float(1.4826 * np.median(abs_r)) if abs_r.size else 0.05
        delta = max(2.0 * mad, 0.025)
        # Rejet doux asymetrique des queues speculaires positives (> 3.5 * delta) + poids Huber
        abs_res = np.where(util, np.abs(res), 0.0)
        w = np.where(util, np.minimum(1.0, delta / np.maximum(abs_res, 1e-12)), 0.0)
        w = np.where(util & (res > 3.5 * delta), w * 0.05, w)
        u, a = _moindres_carres_gains_ponderes(y, w, led_i, n_leds)

    return np.clip(np.exp(u), BORNES_GAINS[0], BORNES_GAINS[1]).astype(np.float64)


# ---------------------------------------------------------------- couleur et recoloration P1

def rgb_vers_cielab(rvb: np.ndarray) -> np.ndarray:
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


def appliquer_recoloration_diffuse(
    obs_par_vue: list[dict[str, Any]],
    n_points: int,
    cfg: ConfigPhotometrie,
    graine: int,
) -> list[dict[str, Any]]:
    """Permute/transforme la couleur diffuse par pixel sur les observations brutes (test P1 sans lire `verite/`).

    Pour chaque point, estime son albedo diffus median hors reflet, applique une permutation cyclique des canaux
    RVB et une modulation d'albedo deterministe par graine (renversant aussi la luminance entre zones), et remplace
    uniquement le terme diffus `rho * E * nl` en preservant strictement l'exces speculaire physique.
    """
    rng = np.random.default_rng(int(graine))
    rho_sum = np.zeros((n_points, 3), dtype=np.float64)
    rho_w = np.zeros(n_points, dtype=np.float64)
    for ob in obs_par_vue:
        idx = np.asarray(ob["idx"], dtype=np.int64)
        if len(idx) == 0:
            continue
        drap = np.asarray(ob["drapeaux"])
        nl = np.asarray(ob["nl"], dtype=np.float64)
        nv = np.asarray(ob["nv"], dtype=np.float64)
        E = np.asarray(ob["E"], dtype=np.float64)
        th = np.asarray(ob["theta_h"], dtype=np.float64)
        rvb = np.asarray(ob["rvb"], dtype=np.float64)
        ok = ((drap & (OMBRE | NL_NEGATIF | LED_EXCLUE | SATURE)) == 0) & (nl >= cfg.seuil_nl) & (nv[:, None] >= cfg.seuil_nv) & (E > 0) & (th >= cfg.seuil_diffus_deg)
        ratio = np.divide(rvb, np.maximum(E * nl, 1e-9)[..., None])
        cnt = ok.sum(axis=1)
        bon = cnt >= cfg.min_led_diffus
        if bon.any():
            med = _nanquantile_axis1(np.where(ok[bon, :, None], ratio[bon], np.nan), 0.5)
            fin = np.isfinite(med).all(axis=1)
            if fin.any():
                ii = idx[bon][fin]
                rho_sum[ii] += np.maximum(med[fin], 0.0) * cnt[bon][fin, None]
                rho_w[ii] += cnt[bon][fin]

    rho = np.divide(rho_sum, np.maximum(rho_w, 1.0)[:, None], out=np.zeros((n_points, 3)), where=rho_w[:, None] > 0)
    # Transformation non triviale de l'albedo : defaut ou non-isometrique 2,5x-3x (inversion de luminance forte)
    if getattr(cfg, "recoloration_mode", "defaut") == "non_isometrique_3x":
        from hybride_unifie.fusion import appliquer_recoloration_diffuse_non_isometrique

        rho_new = appliquer_recoloration_diffuse_non_isometrique(rho, graine=int(graine))
    else:
        perm = [1, 2, 0] if (int(graine) % 2 == 0) else [2, 0, 1]
        gains_c = rng.uniform(0.65, 1.35, size=(3,))
        rho_new = rho[:, perm] * gains_c[None, :]
    # Ne modifie pas les points purement sombres/conducteurs sans diffus mesurable
    has_diff = rho_w > 0
    delta_rho = np.where(has_diff[:, None], rho_new - rho, 0.0)

    out_obs: list[dict[str, Any]] = []
    for ob in obs_par_vue:
        ob_c = dict(ob)
        idx = np.asarray(ob["idx"], dtype=np.int64)
        if len(idx) > 0:
            drap = np.asarray(ob["drapeaux"])
            nl = np.asarray(ob["nl"], dtype=np.float64)
            E = np.asarray(ob["E"], dtype=np.float64)
            rvb = np.asarray(ob["rvb"], dtype=np.float64).copy()
            non_sat = ((drap & (OMBRE | NL_NEGATIF | LED_EXCLUE | SATURE)) == 0) & (nl > 0) & (E > 0)
            delta_i = delta_rho[idx][:, None, :] * (E * nl)[..., None]
            rvb = np.where(non_sat[..., None], np.maximum(rvb + delta_i, 0.0), rvb)
            ob_c["rvb"] = rvb.astype(np.float32)
        out_obs.append(ob_c)
    return out_obs


# ---------------------------------------------------------------- micro-pentes F1-4 multi-echelles (aveugles couleur)

def _resoudre_3x3(A: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Solveur 3x3 ferme par adjointe (jamais de cuSOLVER ni LAPACK par lots)."""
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
        c00 * b[:, 0] + c01 * b[:, 1] + c02 * b[:, 2],
        c01 * b[:, 0] + c11 * b[:, 1] + c12 * b[:, 2],
        c02 * b[:, 0] + c12 * b[:, 1] + c22 * b[:, 2],
    ], axis=1) * inv_det[:, None]
    return x, bien_pose


def _lisser_normalise(valeurs: np.ndarray, ys: np.ndarray, xs: np.ndarray, forme: tuple[int, int], sigma: float) -> np.ndarray:
    ok = np.isfinite(valeurs)
    num = np.zeros(forme)
    den = np.zeros(forme)
    num[ys[ok], xs[ok]] = valeurs[ok]
    den[ys[ok], xs[ok]] = 1.0
    num = ndimage.gaussian_filter(num, sigma, mode="constant")
    den = ndimage.gaussian_filter(den, sigma, mode="constant")
    lisse = np.divide(num, den, out=np.full(forme, np.nan), where=den > 1e-9)
    return lisse[ys, xs]


def extraire_micro_pentes_f14_multiechelle(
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
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Micro-pentes F1-4 a 2 echelles (`1 mm` et `2,5 mm`) + `shadow_mad`, strictement nul sur imprimes vernis plats.

    Suit le Lemme F1-4 (`DEEP_DIVE_BLUEPRINTS.md`) : la regression lineaire estime `G = rho * g`, la composante lisse
    est soustraite AVANT la division par `rho_hat` puis compensee lineairement sur `rho_hf`, annulant exactement tout
    faux relief sur les motifs imprimes plats (mats, satines ou brillants).
    """
    rad = np.asarray(radiances, dtype=np.float64)
    if rad.ndim == 3:
        rad = rad.mean(axis=-1)
    n_pts = rad.shape[0]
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
        ok = (
            np.asarray(valide, dtype=bool)
            & (th >= float(seuil_diffus_deg))
            & (E > 0)
            & (rho[:, None] > 1e-4)
            & np.isfinite(rad)
            & np.isfinite(cos_nl)
            & np.isfinite(E)
        )
    r = np.where(ok, rad / np.maximum(E, 1e-12), 0.0)
    rho_c = np.where(np.isfinite(rho), rho, 0.0)[:, None]
    e = np.where(ok, r - rho_c * cos_nl, 0.0)
    # Regression lineaire sur [n.l, l1, l2] donnant G = rho * g (composante lisse retiree AVANT division par rho !)
    base = np.stack([cos_nl, l1, l2], axis=-1)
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
    G_brut = np.where(bien_pose[:, None], coef[:, 1:3], np.nan)

    forme = carte_ids.shape
    ys, xs = np.nonzero(carte_ids >= 0)
    ids = carte_ids[ys, xs].astype(np.int64)
    dans = ids < n_pts
    ys, xs, ids = ys[dans], xs[dans], ids[dans]

    pente_s1 = np.full((n_pts, 2), np.nan, dtype=np.float64)
    pente_s2 = np.full((n_pts, 2), np.nan, dtype=np.float64)
    if len(ids):
        rho_site = np.where(np.isfinite(rho) & (rho > 1e-4), rho, np.nan)[ids]
        eps_rho = 0.05 * float(np.nanmedian(rho_site)) if np.isfinite(rho_site).any() else 1e-3
        for echelle_mm, dst in ((1.0, pente_s1), (2.5, pente_s2)):
            sigma = max(1.0, echelle_mm / max(float(pas_mm), 1e-6))
            hf = np.empty((len(ids), 2), dtype=np.float64)
            rho_hf = rho_site - _lisser_normalise(rho_site, ys, xs, forme, sigma)
            rho_hf0 = np.where(np.isfinite(rho_hf), rho_hf, 0.0)
            m_rho = float(np.nanmean(rho_site)) if np.isfinite(rho_site).any() else 1.0
            reg = (0.02 * m_rho) ** 2
            var = _lisser_normalise(np.where(np.isfinite(rho_hf), rho_hf0**2, np.nan), ys, xs, forme, sigma)
            for k in range(2):
                val_G = G_brut[ids, k]
                G_hf = val_G - _lisser_normalise(val_G, ys, xs, forme, sigma)
                g_k = G_hf / np.maximum(rho_site + eps_rho, 1e-6)
                croise = np.where(np.isfinite(g_k) & np.isfinite(rho_hf), g_k * rho_hf0, np.nan)
                cov = _lisser_normalise(croise, ys, xs, forme, sigma)
                beta = np.where(np.isfinite(cov) & np.isfinite(var), cov / (var + reg), 0.0)
                hf[:, k] = g_k - beta * rho_hf0
            dst[ids] = hf
    return pente_s1, pente_s2, shadow_mad


# ---------------------------------------------------------------- decoupage compact 2 mm

def _kmeans_compact(coords: np.ndarray, extras: np.ndarray | None, n_iter: int = 10, k_voisins: int = 9) -> np.ndarray:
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


def _absorber_petits_eclats(comp: np.ndarray, aretes_px: np.ndarray, min_px: int = 4, lab_pt: np.ndarray | None = None) -> np.ndarray:
    n = len(comp)
    if n == 0 or len(aretes_px) == 0 or min_px <= 1:
        return comp.astype(np.int32)
    comp = comp.astype(np.int32).copy()
    for _ in range(4):
        n_reg = int(comp.max()) + 1
        tailles = np.bincount(comp, minlength=n_reg)
        if not ((tailles > 0) & (tailles < min_px)).any():
            break
        ra, rb = comp[aretes_px[:, 0]], comp[aretes_px[:, 1]]
        diff = ra != rb
        if not diff.any():
            break
        u, v = ra[diff], rb[diff]
        est_petit = (tailles > 0) & (tailles < min_px)
        lab_reg = None
        if lab_pt is not None:
            fini = np.isfinite(lab_pt).all(axis=1)
            cnt_l = np.bincount(comp[fini], minlength=n_reg).astype(np.float64)
            lab_reg = np.full((n_reg, 3), np.nan, dtype=np.float64)
            ok_l = cnt_l > 0
            for c in range(3):
                lab_reg[ok_l, c] = np.bincount(comp[fini], weights=lab_pt[fini, c], minlength=n_reg)[ok_l] / cnt_l[ok_l]
        src = np.concatenate([u[est_petit[u]], v[est_petit[v]]])
        dst = np.concatenate([v[est_petit[u]], u[est_petit[v]]])
        if len(src) == 0:
            break
        cles = src.astype(np.int64) * n_reg + dst.astype(np.int64)
        uniq, cnts = np.unique(cles, return_counts=True)
        us, vs = uniq // n_reg, uniq % n_reg
        meilleur: dict[int, tuple[tuple[int, float, int, int], int]] = {}
        for ui, vi, cnt in zip(us.tolist(), vs.tolist(), cnts.tolist()):
            grand = 1 if not est_petit[vi] else 0
            dlab = -float(np.linalg.norm(lab_reg[ui] - lab_reg[vi])) if (lab_reg is not None and np.isfinite(lab_reg[ui]).all() and np.isfinite(lab_reg[vi]).all()) else 0.0
            score = (grand, dlab, cnt, int(tailles[vi]))
            cur = meilleur.get(ui)
            if cur is None or score > cur[0]:
                meilleur[ui] = (score, vi)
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


def _normaliser_robuste(x: np.ndarray, plancher: float) -> np.ndarray:
    x = np.where(np.isfinite(x), x, np.nan)
    if not np.isfinite(x).any():
        return np.zeros_like(x)
    med = _sans_alerte(np.nanmedian, x, axis=0)
    sigma = 1.4826 * _sans_alerte(np.nanmedian, np.abs(x - med), axis=0)
    return np.where(np.isfinite(x), (x - med) / np.maximum(sigma, plancher), 0.0)


# ---------------------------------------------------------------- accumulation des statistiques suffisantes

def _masques_vue(ob: dict[str, Any], cfg: ConfigPhotometrie) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    drap = np.asarray(ob["drapeaux"])
    nl = np.asarray(ob["nl"], dtype=np.float64)
    nv = np.asarray(ob["nv"], dtype=np.float64)
    E = np.asarray(ob["E"], dtype=np.float64)
    with np.errstate(invalid="ignore"):
        ok_geom = ((drap & (OMBRE | NL_NEGATIF | LED_EXCLUE)) == 0) & (nl >= cfg.seuil_nl) & (nv[:, None] >= cfg.seuil_nv) & (E > 0)
    ok_geom &= np.isfinite(np.asarray(ob["rvb"], dtype=np.float64)).all(axis=-1)
    sature = (drap & SATURE) != 0
    return ok_geom, ok_geom & ~sature, ok_geom & sature


def _collecter_calibration(obs_par_vue: list[dict[str, Any]], cfg: ConfigPhotometrie, n_leds: int, max_lignes: int = 8000) -> dict[str, np.ndarray]:
    morceaux: dict[str, list[np.ndarray]] = {k: [] for k in ("rad", "E", "nl", "th", "ok", "vue")}
    for rang, ob in enumerate(obs_par_vue):
        n_vis = len(ob["idx"])
        if n_vis == 0:
            continue
        pas = int(np.ceil(n_vis / max_lignes))
        sel = np.arange(0, n_vis, pas)
        _, valide_ns, _ = _masques_vue(ob, cfg)
        cols = np.asarray(ob["led_ids"], dtype=np.int64)
        gris = np.asarray(ob["rvb"], dtype=np.float64)[sel].mean(axis=-1)

        def pleine(src: np.ndarray, vide: Any, dtype: Any) -> np.ndarray:
            out = np.full((len(sel), n_leds), vide, dtype=dtype)
            out[:, cols] = src
            return out

        morceaux["rad"].append(pleine(gris, np.nan, np.float64))
        morceaux["E"].append(pleine(np.asarray(ob["E"], dtype=np.float64)[sel], 0.0, np.float64))
        morceaux["nl"].append(pleine(np.asarray(ob["nl"], dtype=np.float64)[sel], 0.0, np.float64))
        morceaux["th"].append(pleine(np.asarray(ob["theta_h"], dtype=np.float64)[sel], 0.0, np.float64))
        morceaux["ok"].append(pleine(valide_ns[sel], False, bool))
        morceaux["vue"].append(np.full(len(sel), rang, dtype=np.int32))
    if not morceaux["rad"]:
        return {}
    return {k: np.concatenate(v) for k, v in morceaux.items()}


class _Accumulateurs:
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
            self.s1_xx = np.zeros(n)
            self.s1_yy = np.zeros(n)
            self.s1_xy = np.zeros(n)
            self.s1_n = np.zeros(n)
            self.s2_xx = np.zeros(n)
            self.s2_yy = np.zeros(n)
            self.s2_xy = np.zeros(n)
            self.s2_n = np.zeros(n)
            self.shadow = np.zeros(n)


def _accumuler_vue(
    ob: dict[str, Any],
    rang: int,
    gains: np.ndarray,
    cfg: ConfigPhotometrie,
    bornes: np.ndarray,
    acc: _Accumulateurs,
    carte_ids: np.ndarray | None,
    normales: np.ndarray,
    pas_mm: float,
) -> None:
    n_tr = acc.n_tr
    idx = np.asarray(ob["idx"], dtype=np.int64)
    if len(idx) == 0:
        return
    led_ids = np.asarray(ob["led_ids"], dtype=np.int64)
    rvb = np.asarray(ob["rvb"], dtype=np.float64) / gains[led_ids][None, :, None]
    E = np.asarray(ob["E"], dtype=np.float64)
    nl = np.asarray(ob["nl"], dtype=np.float64)
    nv = np.asarray(ob["nv"], dtype=np.float64)
    th = np.asarray(ob["theta_h"], dtype=np.float64)
    ok_geom, valide_ns, pic = _masques_vue(ob, cfg)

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
    EN = np.maximum(E * nl, 1e-6)
    ratio = rvb / EN[..., None]
    loin = valide_ns & (th >= cfg.seuil_diffus_deg)

    assez_all = loin.sum(axis=1) >= cfg.min_led_diffus
    rho_all = np.full((len(idx), 3), np.nan)
    if assez_all.any():
        rho_all[assez_all] = _nanquantile_axis1(np.where(loin[assez_all][..., None], ratio[assez_all], np.nan), 0.5)
    rho_all = np.where(np.isfinite(rho_all).all(axis=1, keepdims=True), np.maximum(rho_all, 0.0), np.nan)
    rho_ok_all = np.isfinite(rho_all).all(axis=1)

    cov = (ok_geom & (th < 8.0)).any(axis=1)
    acc.couvert_0_8[idx[cov]] = True

    n_loin = loin.sum(axis=1)
    acc.rho[idx[rho_ok_all]] += rho_all[rho_ok_all] * n_loin[rho_ok_all, None]
    acc.poids_rho[idx[rho_ok_all]] += n_loin[rho_ok_all]

    taille = acc.n * 2 * n_tr
    i_g, j_g = np.nonzero(valide_ns & (tr >= 0))
    if len(i_g):
        flat_g = (idx[i_g] * 2 + pli[j_g]) * n_tr + tr[i_g, j_g]
        acc.compte_ns_geom += np.bincount(flat_g, minlength=taille).astype(np.int64)

    nv_col = nv[:, None]
    echelle_geom = nv_col / E_safe
    gris_rvb = np.maximum(rvb.mean(axis=-1), 0.0)
    rho_all_g = np.where(rho_ok_all, np.nan_to_num(rho_all.mean(axis=1), nan=0.0), 0.0)
    pred_diff_g = rho_all_g[:, None] * E * nl
    i_bruit = np.maximum(gris_rvb, pred_diff_g)
    sigma_x2 = np.maximum((cfg.bruit_a + cfg.bruit_b * i_bruit) * (echelle_geom**2), 1e-18)
    sigma_x_c = np.sqrt(cfg.bruit_a + cfg.bruit_b * np.maximum(np.maximum(rvb, pred_diff_g[..., None]), 0.0)) * echelle_geom[..., None]
    ombre_implicite = (pred_diff_g > max(1e-3, 10.0 * math.sqrt(max(cfg.bruit_a, 0.0)))) & (gris_rvb < 0.15 * pred_diff_g)

    min_f = max(2, cfg.min_led_diffus // 2)
    rvb_sur_E = rvb / E_safe[..., None]
    for f in (0, 1):
        mask_f = pli[None, :] == f
        loin_f = loin & mask_f
        assez_f = loin_f.sum(axis=1) >= min_f
        rho_f = np.full((len(idx), 3), np.nan)
        if assez_f.any():
            rho_f[assez_f] = _nanquantile_axis1(np.where(loin_f[assez_f][..., None], ratio[assez_f], np.nan), 0.5)
        rho_f = np.where(np.isfinite(rho_f).all(axis=1, keepdims=True), np.maximum(rho_f, 0.0), np.nan)
        rho_ok_f = np.isfinite(rho_f).all(axis=1)

        x_spec_f = (rvb_sur_E - rho_f[:, None, :] * nl[..., None]) * nv_col[..., None]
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

        with np.errstate(invalid="ignore", divide="ignore"):
            m_chi = (
                valide_ns
                & mask_f
                & rho_ok_f[:, None]
                & (th < SEUIL_CHI_DEG)
                & (x_spec_f > 2.0 * sigma_x_c).all(axis=-1)
            )
            i_c, j_c = np.nonzero(m_chi)
            if len(i_c):
                ex = x_spec_f[i_c, j_c]
                snr = np.clip((ex / np.maximum(sigma_x_c[i_c, j_c], 1e-12)).min(axis=1), 0.0, MAX_SNR_CHI)
                w_chi = snr * snr
                chi = np.stack([np.log(ex[:, 0] / ex[:, 1]), np.log(ex[:, 2] / ex[:, 1])], axis=1)
                flat_c = idx[i_c] * 2 + f
                for k_c in range(2):
                    acc.chi[:, k_c] += np.bincount(flat_c, weights=w_chi * chi[:, k_c], minlength=acc.n * 2)
                acc.poids_chi += np.bincount(flat_c, weights=w_chi, minlength=acc.n * 2)

    i_s, j_s = np.nonzero(pic & (tr >= 0))
    if len(i_s):
        flat = (idx[i_s] * 2 + pli[j_s]) * n_tr + tr[i_s, j_s]
        acc.sature += np.bincount(flat, minlength=taille).astype(np.int64)
        rho_sat_g = np.where(rho_ok_all, np.nan_to_num(rho_all.mean(axis=1), nan=0.0), 0.0)[i_s]
        plancher = np.maximum(cfg.seuil_saturation / E_safe[i_s, j_s] - rho_sat_g * nl[i_s, j_s], 0.0) * nv[i_s]
        pos_p = plancher[plancher > 0]
        if pos_p.size:
            acc.sature_plancher_samples.append(pos_p[:: max(1, len(pos_p) // 20000)])

    m_res = loin & rho_ok_all[:, None]
    if m_res.any():
        exces_diff = ratio - rho_all[:, None, :]
        rho_g = np.maximum(rho_all.mean(axis=1), 1e-3)
        rel = np.abs(exces_diff.mean(axis=-1)) / rho_g[:, None]
        vals = rel[m_res]
        acc.residus_diffus.append(vals[:: max(1, len(vals) // 100000)])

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
        p1, p2, shadow = extraire_micro_pentes_f14_multiechelle(
            rad_p, E_p, l_p, normales, th_p, ok_p, rho_p, carte_ids, pas_mm,
            seuil_diffus_deg=cfg.seuil_diffus_deg,
        )
        b1 = np.isfinite(p1).all(axis=1)
        acc.s1_xx[b1] += p1[b1, 0] ** 2
        acc.s1_yy[b1] += p1[b1, 1] ** 2
        acc.s1_xy[b1] += p1[b1, 0] * p1[b1, 1]
        acc.s1_n[b1] += 1.0
        b2 = np.isfinite(p2).all(axis=1)
        acc.s2_xx[b2] += p2[b2, 0] ** 2
        acc.s2_yy[b2] += p2[b2, 1] ** 2
        acc.s2_xy[b2] += p2[b2, 0] * p2[b2, 1]
        acc.s2_n[b2] += 1.0
        acc.shadow[b1] += np.where(np.isfinite(shadow[b1]), shadow[b1], 0.0)


def _projeter_carte_masque(labels_hit: np.ndarray, hit_y: np.ndarray, hit_x: np.ndarray, masque: np.ndarray) -> np.ndarray:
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


def _aretes_pixels_geometriques(
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    points: np.ndarray,
    normales: np.ndarray,
    forme: tuple[int, int],
    pas_mm: float,
    cos_discontinuite: float,
) -> np.ndarray:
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
    return aretes[(dist <= seuil_dist) & (cos_n >= float(cos_discontinuite))]


def _tenseur_micro_invariants(gxx: np.ndarray, gyy: np.ndarray, gxy: np.ndarray, nn: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ok = nn > 0
    mxx = np.divide(gxx, nn, out=np.full(len(nn), np.nan), where=ok)
    myy = np.divide(gyy, nn, out=np.full(len(nn), np.nan), where=ok)
    mxy = np.divide(gxy, nn, out=np.full(len(nn), np.nan), where=ok)
    tr_g = mxx + myy
    disc = np.sqrt(np.maximum((mxx - myy) ** 2 + 4.0 * mxy**2, 0.0))
    l_max = np.sqrt(np.maximum(0.5 * (tr_g + disc), 0.0))
    l_min = np.sqrt(np.maximum(0.5 * (tr_g - disc), 0.0))
    aniso = np.divide(disc, tr_g + 1e-12, out=np.full(len(nn), np.nan), where=ok)
    return np.where(ok, l_max, np.nan), np.where(ok, l_min, np.nan), aniso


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
) -> DonneesRegions:
    """Construit le graphe de super-regions compactes de 2 mm et ses statistiques suffisantes a 2 plis."""
    if cfg.mode_decoupage not in ("geo", "geo_albedo"):
        raise ValueError(f"mode_decoupage inconnu : {cfg.mode_decoupage!r}")
    points = np.asarray(points, dtype=np.float64)
    normales = np.asarray(normales, dtype=np.float64)
    aretes_px = np.asarray(aretes_px, dtype=np.int64).reshape(-1, 2)
    n = len(points)
    n_leds = int(n_leds)
    bornes = np.asarray(cfg.tranches_theta_h, dtype=np.float64)
    n_tr = len(bornes)
    centres_deg = bornes.mean(axis=1)

    if cfg.recoloration_graine is not None:
        obs_par_vue = appliquer_recoloration_diffuse(obs_par_vue, n, cfg, cfg.recoloration_graine)

    gains = np.ones(n_leds, dtype=np.float64)
    if cfg.calibrer_gains:
        cal = _collecter_calibration(obs_par_vue, cfg, n_leds)
        if cal:
            gains = calibrer_gains_led(
                cal["rad"], cal["E"], cal["nl"], cal["th"], cal["ok"], cal["vue"],
                np.arange(n_leds), n_leds,
                bruit_a=cfg.bruit_a, seuil_diffus_deg=cfg.seuil_diffus_deg,
            )

    carte_ids = None
    if cfg.calculer_micro_pentes and hit_y is not None and hit_x is not None and masque_2d is not None:
        carte_ids = np.full(np.asarray(masque_2d).shape, -1, dtype=np.int64)
        carte_ids[np.asarray(hit_y), np.asarray(hit_x)] = np.arange(n)

    acc = _Accumulateurs(n, n_tr, carte_ids is not None)
    for rang, ob in enumerate(obs_par_vue):
        _accumuler_vue(ob, rang, gains, cfg, bornes, acc, carte_ids, normales, pas_mm)

    echelle_rvb = np.asarray(cfg.echelle_rvb, dtype=np.float64) if cfg.echelle_rvb is not None else np.ones(3, dtype=np.float64)
    sigma_scene2 = max(float(np.median(np.concatenate(acc.sigma_x2_samples))) if acc.sigma_x2_samples else 1.0, 1e-18)
    sigma_scene = math.sqrt(sigma_scene2)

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

    x3 = points / float(cfg.taille_region_mm)
    if n == 0:
        z = np.zeros(0, dtype=np.int64)
    elif cfg.mode_decoupage == "geo":
        z = _kmeans_compact(x3, None)
    else:
        # Guidage speculaire bi-bande (< 8 deg pour pics brillants etroits s02c/s01/s06a + < 15 deg pour satines)
        proche = centres_deg < 15.0
        proche_fin = centres_deg < 8.0
        n_proche = cp[:, :, proche].sum(axis=(1, 2)).astype(np.float64)
        exc = (sx[:, :, proche, :] * echelle_rvb[None, None, None, :]).sum(axis=(1, 2, 3)) / 3.0
        spec = np.maximum(np.divide(exc, n_proche, out=np.zeros(n), where=n_proche > 0), 0.0)
        n_fin = cp[:, :, proche_fin].sum(axis=(1, 2)).astype(np.float64)
        exc_fin = (sx[:, :, proche_fin, :] * echelle_rvb[None, None, None, :]).sum(axis=(1, 2, 3)) / 3.0
        spec_fin = np.maximum(np.divide(exc_fin, n_fin, out=np.zeros(n), where=n_fin > 0), 0.0)
        n_sat = sp[:, :, proche].sum(axis=(1, 2))
        taux_sat = n_sat / np.maximum(n_sat + cg[:, :, proche].sum(axis=(1, 2)), 1)
        sigma_min_spec = max(SIGMA_MIN_SPEC * echelle_lab, 1e-4)
        positifs = spec[spec > 0]
        echelle_sat = float(np.quantile(positifs, 0.9)) if len(positifs) else sigma_min_spec
        spec = spec + taux_sat * max(echelle_sat, sigma_min_spec)
        pos_fin = spec_fin[spec_fin > 0]
        ech_sat_fin = float(np.quantile(pos_fin, 0.9)) if len(pos_fin) else sigma_min_spec
        spec_fin = spec_fin + taux_sat * max(ech_sat_fin, sigma_min_spec)
        lab_norm = _normaliser_robuste(lab_pt, SIGMA_MIN_LAB)
        spec_norm = np.log1p(np.maximum(_normaliser_robuste(spec[:, None], sigma_min_spec)[:, 0], 0.0))
        spec_fin_norm = np.log1p(np.maximum(_normaliser_robuste(spec_fin[:, None], sigma_min_spec)[:, 0], 0.0))
        extras = np.hstack([
            cfg.poids_albedo_decoupage * lab_norm,
            (0.65 * cfg.poids_spec_decoupage) * spec_norm[:, None],
            (0.95 * cfg.poids_spec_decoupage) * spec_fin_norm[:, None],
        ])
        z = _kmeans_compact(x3, extras)

    comp = _composantes(z, aretes_px) if n else np.zeros(0, dtype=np.int32)
    if n and len(aretes_px):
        min_px_abs = 3 if float(cfg.taille_region_mm) < 1.7 else 4
        comp = _absorber_petits_eclats(comp, aretes_px, min_px=min_px_abs, lab_pt=lab_pt if cfg.mode_decoupage == "geo_albedo" else None)
    n_reg = int(comp.max()) + 1 if n else 0

    carte_regions = None
    masque = None
    rgb_moy = None
    pix_phot = None
    pix_yx = None
    if masque_2d is not None:
        masque = np.asarray(masque_2d, dtype=bool)
        if hit_y is not None and hit_x is not None:
            hy, hx = np.asarray(hit_y), np.asarray(hit_x)
            carte_regions = _projeter_carte_masque(comp.astype(np.int32), hy, hx, masque)
            if acc.rgb_pose0 is not None and len(hy) == n:
                rgb_moy = np.zeros((*masque.shape, 3), dtype=np.float32)
                rgb_moy[hy, hx] = acc.rgb_pose0 * echelle_rvb.astype(np.float32)[None, :]
            if len(hy) == n and n > 0:
                # Carte photometrique pixel strictement aveugle a l'albedo (pour raffinement du corridor 3 mm)
                pix_yx = np.column_stack([hy, hx]).astype(np.int16)
                pp = np.full((n, 11), np.nan, dtype=np.float32)
                c_b_px = cp.sum(axis=1)  # [n, B]
                sx_g_px = (sx * echelle_rvb[None, None, None, :]).sum(axis=(1, 3)) / 3.0  # [n, B]
                for bi in range(min(4, n_tr)):
                    ok_bi = c_b_px[:, bi] > 0
                    ex_bi = np.divide(sx_g_px[:, bi], np.maximum(c_b_px[:, bi], 1.0), out=np.zeros(n), where=ok_bi)
                    pp[ok_bi, bi] = (np.sign(ex_bi[ok_bi]) * np.log1p(np.abs(ex_bi[ok_bi]) / 0.03)).astype(np.float32)
                s_b_px = sp.sum(axis=1)  # [n, B]
                t_b_px = s_b_px + cg.sum(axis=1)
                for bi in range(min(2, n_tr)):
                    ok_si = t_b_px[:, bi] > 0
                    pp[ok_si, 4 + bi] = np.divide(s_b_px[ok_si, bi], t_b_px[ok_si, bi]).astype(np.float32)
                pchi_px = acc.poids_chi.reshape(n, 2).sum(axis=1)  # [n]
                ok_chi_px = pchi_px > 4.0
                if ok_chi_px.any():
                    chi_px_v = acc.chi.reshape(n, 2, 2).sum(axis=1)[ok_chi_px] / pchi_px[ok_chi_px, None]
                    if cfg.echelle_rvb is not None:
                        chi_off = np.array([math.log(echelle_rvb[0] / echelle_rvb[1]), math.log(echelle_rvb[2] / echelle_rvb[1])])
                        chi_px_v = chi_px_v + chi_off[None, :]
                    pp[ok_chi_px, 6:8] = np.clip(chi_px_v, -2.5, 2.5).astype(np.float32)
                pp[:, 8:11] = normales.astype(np.float32)
                pix_phot = pp.astype(np.float16)

    S = csr_matrix((np.ones(n), (comp, np.arange(n))), shape=(n_reg, n))

    def somme(a: np.ndarray) -> np.ndarray:
        a = np.asarray(a, dtype=np.float64)
        return np.asarray(S @ a.reshape(n, -1)).reshape((n_reg, *a.shape[1:]))

    poids_px = np.asarray(S.sum(axis=1)).ravel().astype(np.float64)
    centres_3d = somme(points) / np.maximum(poids_px, 1.0)[:, None]
    nm = somme(normales)
    norme = np.linalg.norm(nm, axis=1, keepdims=True)
    premier = np.full(n_reg, 0, dtype=np.int64)
    if n:
        premier[comp[::-1]] = np.arange(n)[::-1]
    normales_moy = np.where(norme > 1e-12, nm / np.maximum(norme, 1e-12), normales[premier] if n else nm)
    courbure_locale = np.clip(1.0 - (norme[:, 0] / np.maximum(poids_px, 1.0)), 0.0, 1.0)

    sx_r = somme(sx)
    ss2_r = somme(ss2)
    c_r = somme(cp)
    cg_r = somme(cg)
    s_r = somme(sp)
    plein = (c_r > 0) & (ss2_r > 0)
    x_bar_r = np.where(plein[..., None], sx_r / np.maximum(c_r, 1.0)[..., None], np.nan)
    exces_rvb = x_bar_r / sigma_scene
    exces_brut_rvb = x_bar_r * echelle_rvb[None, None, None, :]
    w_raw_r = np.where(plein, sigma_scene2 * (c_r**2) / np.maximum(ss2_r, 1e-300), 0.0)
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
        l1_max, l1_min, a1 = _tenseur_micro_invariants(somme(acc.s1_xx), somme(acc.s1_yy), somme(acc.s1_xy), somme(acc.s1_n))
        l2_max, l2_min, a2 = _tenseur_micro_invariants(somme(acc.s2_xx), somme(acc.s2_yy), somme(acc.s2_xy), somme(acc.s2_n))
        nn1 = somme(acc.s1_n)
        sh = np.divide(somme(acc.shadow), nn1, out=np.full(n_reg, np.nan), where=nn1 > 0)
        ratio_echelle = np.divide(l1_max, np.maximum(l2_max, 1e-4), out=np.full(n_reg, np.nan), where=np.isfinite(l1_max) & np.isfinite(l2_max))
        micro_relief = np.stack([l1_max, l1_min, a1, l2_max, l2_min, a2, sh, ratio_echelle], axis=1)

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

    sigma_diffus = float(1.4826 * np.median(np.concatenate(acc.residus_diffus))) if acc.residus_diffus else 0.0
    seuil_sature_brut = (
        float(np.median(np.concatenate(acc.sature_plancher_samples))) * float(echelle_rvb.mean())
        if acc.sature_plancher_samples
        else 0.0
    )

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
        "recoloration_graine": cfg.recoloration_graine,
    })

    return DonneesRegions(
        n_regions=n_reg,
        n_tranches=n_tr,
        tranches_centres_deg=centres_deg.astype(np.float64),
        tranches_bornes_deg=bornes.astype(np.float64),
        poids_px=poids_px,
        centres_3d=centres_3d,
        normales_moy=normales_moy,
        courbure_locale=courbure_locale,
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
        pix_phot=pix_phot,
        pix_yx=pix_yx,
        meta=meta_out,
    )


# ---------------------------------------------------------------- cache .npz compact et extraction scene

_ARRAYS_CACHE = (
    "tranches_centres_deg", "tranches_bornes_deg", "poids_px", "centres_3d", "normales_moy", "courbure_locale",
    "aretes", "longueurs_aretes", "exces_rvb", "exces_brut_rvb", "poids_ang", "compte_ang", "compte_sature",
    "taux_sature", "chi_spec", "poids_chi", "albedo_rvb", "albedo_lab", "gains_led", "micro_relief",
    "carte_regions", "masque", "rgb_moy", "pix_phot", "pix_yx",
)
_ARRAYS_OPTIONNELS = frozenset({"micro_relief", "carte_regions", "masque", "rgb_moy", "pix_phot", "pix_yx"})


def hash_config_photometrie(cfg: ConfigPhotometrie, jeu: str, objet: str, tier: str, poses: list[int]) -> str:
    charge = {"cfg": asdict(cfg), "jeu": str(jeu), "objet": str(objet), "tier": str(tier), "poses": [int(p) for p in poses]}
    texte = json.dumps(charge, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16]


def sauver_regions_npz(donnees: DonneesRegions, chemin: Path, hash_cfg: str = "") -> None:
    """Sauvegarde atomique et compacte (float32 pour les gros tableaux) pour upload rapide sur Modal Volume."""
    arrays: dict[str, np.ndarray] = {}
    for k in _ARRAYS_CACHE:
        val = getattr(donnees, k)
        if val is None:
            continue
        arr = np.asarray(val)
        if arr.dtype == np.float64 and k not in ("tranches_centres_deg", "tranches_bornes_deg", "gains_led"):
            arr = arr.astype(np.float32)
        arrays[k] = arr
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


def charger_regions_npz(chemin: Path, hash_attendu: str | None = None) -> DonneesRegions | None:
    f_npz, f_json = chemin.with_suffix(".npz"), chemin.with_suffix(".json")
    GARDE_VERITE.verifier_chemin(f_npz)
    GARDE_VERITE.verifier_chemin(f_json)
    if not (f_npz.exists() and f_json.exists()):
        return None
    try:
        entete = json.loads(f_json.read_text(encoding="utf-8"))
        if hash_attendu is not None and entete.get("hash_config") != hash_attendu:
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
        pix_phot=arrays.pop("pix_phot", None),
        pix_yx=arrays.pop("pix_yx", None),
        **arrays,
    )


def extraire_regions_multi_vues_modes(
    jeu: str,
    objet: str,
    vues_liste: list[int] | tuple[int, ...],
    cfgs: dict[str, ConfigPhotometrie],
    tier: str = "d8",
    pose_cible: int = 0,
    cache_dir: Path | None = None,
    poses: list[int] | None = None,
) -> dict[tuple[int, str], DonneesRegions]:
    """Extrait plusieurs `(n_vues, mode)` en UNE SEULE lecture du maillage et des EXR (economie RAM/temps 2x)."""
    verifier_scene_autorisee(objet)
    t0 = time.perf_counter()
    vues_triees = sorted({int(v) for v in vues_liste}, reverse=True)
    # Une seule pile EXR est partagée par tous les découpages de cet appel.
    modes_exr = {
        c.recoloration_mode.removeprefix(VERSION_P1 + "_")
        if c.recoloration_mode.startswith(VERSION_P1 + "_") else None
        for c in cfgs.values()
    }
    if len(modes_exr) != 1:
        raise ValueError("Les découpages doivent partager la même transformation EXR")
    mode_exr = modes_exr.pop()
    if mode_exr is not None and (mode_exr not in MODES_P1 or any(c.recoloration_graine is not None for c in cfgs.values())):
        raise ValueError("Recoloration EXR invalide ou cumulée avec une recoloration des points")
    v_max = vues_triees[0]
    resultats: dict[tuple[int, str], DonneesRegions] = {}

    with GARDE_VERITE:
        if jeu == "spheres":
            scene: Scene = charger_scene_sphere(objet)
        else:
            scene = charger_scene(objet, tier=tier, jeu=jeu)
        if poses is None:
            poses_par_v = {v: selectionner_poses(scene, pose_cible=pose_cible, n_vues=v) for v in vues_triees}
        else:
            # Le choix glouton est emboîté, un budget réduit en garde le début.
            if len(poses) < v_max or len(set(poses)) != len(poses) or poses[0] != pose_cible:
                raise ValueError("Poses imposées incompatibles avec les vues ou la pose cible")
            poses_par_v = {v: [int(p) for p in poses[:v]] for v in vues_triees}
        # Union ordonnee des poses (les poses V=1 sont un prefixe de V=8)
        poses_union: list[int] = []
        for v in vues_triees:
            for p in poses_par_v[v]:
                if p not in poses_union:
                    poses_union.append(p)

        hashes: dict[tuple[int, str], str] = {}
        bases: dict[tuple[int, str], Path | None] = {}
        a_calculer: list[tuple[int, str, ConfigPhotometrie]] = []
        for v in vues_triees:
            for cle, cfg in cfgs.items():
                h = hash_config_photometrie(cfg, jeu, objet, tier, poses_par_v[v])
                hashes[(v, cle)] = h
                nom_cache = f"regions_{jeu}_{objet}_{tier}_v{v}_{cle}_{h}"
                base = Path(cache_dir) / nom_cache if cache_dir is not None else None
                bases[(v, cle)] = base
                if base is not None:
                    en_cache = charger_regions_npz(base, hash_attendu=h)
                    if en_cache is not None:
                        resultats[(v, cle)] = en_cache
                        continue
                a_calculer.append((v, cle, cfg))

        if not a_calculer:
            del scene
            gc.collect()
            return resultats

        poses_requises: list[int] = []
        for v, _, _ in a_calculer:
            for p in poses_par_v[v]:
                if p not in poses_requises:
                    poses_requises.append(p)

        n_leds = scene.n_leds
        geom = lancer_pixels_pose(scene, pose=pose_cible)
        pts, n_geo = geom["points"], geom["normales"]
        n_lisse = lisser_normales_aretes(scene, pts, n_geo, rayon=0.25, cos_min=0.85)
        besoin_l = any(c.calculer_micro_pentes for _, _, c in a_calculer)
        seuil_sat = a_calculer[0][2].seuil_saturation
        obs_par_pose: dict[int, dict[str, Any]] = {}
        for k in poses_requises:
            idx, tab = mesures_pose(scene, k, pts, n_lisse, n_geo, soustraire_noir=True,
                                    seuil_saturation=seuil_sat, recoloration_exr=mode_exr)
            obs_par_pose[k] = {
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
            }
        del scene
        gc.collect()

        aretes_cache: dict[float, np.ndarray] = {}
        for v, cle, cfg in a_calculer:
            cos_d = float(cfg.cos_discontinuite)
            if cos_d not in aretes_cache:
                aretes_cache[cos_d] = _aretes_pixels_geometriques(
                    geom["hit_y"], geom["hit_x"], pts, n_lisse, geom["masque"].shape,
                    geom["pas_mm"], cos_discontinuite=cos_d,
                )
            obs_v = [obs_par_pose[p] for p in poses_par_v[v]]
            donnees = construire_regions_depuis_table(
                pts, n_lisse, aretes_cache[cos_d], obs_v, n_leds, geom["pas_mm"], cfg,
                hit_y=geom["hit_y"], hit_x=geom["hit_x"], masque_2d=geom["masque"],
            )
            donnees.meta.update({
                "jeu": jeu,
                "objet": objet,
                "tier": tier,
                "poses": [int(p) for p in poses_par_v[v]],
                "pas_mm": float(geom["pas_mm"]),
                "n_leds": n_leds,
                "mode_cle": cle,
                "recoloration_exr": mode_exr,
                "hash_config": hashes[(v, cle)],
                "duree_s": float(time.perf_counter() - t0),
            })
            if bases[(v, cle)] is not None:
                sauver_regions_npz(donnees, bases[(v, cle)], hashes[(v, cle)])
            resultats[(v, cle)] = donnees
        del obs_par_pose
        gc.collect()

    return resultats


def extraire_regions_multi_modes(
    jeu: str,
    objet: str,
    cfgs: dict[str, ConfigPhotometrie],
    tier: str = "d8",
    n_vues: int = 8,
    pose_cible: int = 0,
    cache_dir: Path | None = None,
) -> dict[str, DonneesRegions]:
    """Extrait plusieurs configurations (ex. `geo`, `geo_albedo`, `recol`) en une seule passe EXR sous `GARDE_VERITE`."""
    res = extraire_regions_multi_vues_modes(
        jeu=jeu, objet=objet, vues_liste=[n_vues], cfgs=cfgs, tier=tier, pose_cible=pose_cible, cache_dir=cache_dir,
    )
    return {cle: res[(int(n_vues), cle)] for cle in cfgs}

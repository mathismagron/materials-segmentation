"""Brique autonome de decoupage en superpixels invariants a exr_v1 et sans albedo diffus (Pivot E002).

Principe physique (aligne sur la representation `descripteurs.py` E002 et P8) :
1. Soustraction diffuse analytique hors reflet (`theta_h >= 25 deg`, par pixel et par canal) :
   `R_obs = (rvb / E) / c_illum`, puis `rho_dir_c = sum(w * nl * R_obs_c) / sum(w * nl^2)`.
   Repli deterministe sur la moitie des LED les plus eloignees du miroir si `< 3` LED ont
   `theta_h >= 25 deg` (pole frontal).
   Zero estimation de mediane diffuse ni de `gains_led` par scene (elimine la derive sous `noniso3x`).
2. Exces speculaire compense en raccourcissement avec genou capteur :
   `nv_eff = 0.5 + 0.5 * clip(nv, 0, 1)`, `exc = (R_obs - rho_dir * nl) * nv_eff`,
   `g_lum = log1p(clip(exc.mean(-1), 0, 1) / 0.015) / log1p(1 / 0.015)`,
   projete sur les 8 tranches physiques d'angle bissecteur `theta_h` (`0..37 deg`, P8).
3. Micro-relief 2,5D sans albedo : normale unitaire en stereophotometrie de luminance
   estimee hors reflet (`theta_h >= 25 deg`, invariante a tout facteur scalaire par pixel),
   composante tangentielle `dn = n_ps - (n_ps . n_geo) n_geo` et energie locale 3x3.
4. Clustering SLIC local O(N) sur geometrie 3D `(p, n)`, profil speculaire `g_lum(theta_h)`
   et micro-relief sans albedo, suivi du forcage de connectivite, fusion des micro-composantes,
   comblement Q16 = 100 % du masque et calcul des `scores_frontiere` invariants le long du RAG.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from spectral_physique.io_scene import LED_EXCLUE, NL_NEGATIF, OMBRE, SATURE
from spectral_physique.types import ConfigDecoupage, ResultatDecoupage

# Tranches physiques theta_h en degres (alignees sur descripteurs.py E002, P8)
THETA_H_EDGES_DEG = np.array([0.0, 2.0, 4.0, 7.0, 11.0, 16.0, 22.0, 29.0, 37.0], dtype=np.float64)
THETA_H_CENTRES_DEG = 0.5 * (THETA_H_EDGES_DEG[:-1] + THETA_H_EDGES_DEG[1:])
THETA_H_SIGMA_DEG = np.maximum(0.65 * (THETA_H_EDGES_DEG[1:] - THETA_H_EDGES_DEG[:-1]), 2.0)

SEUIL_DIFFUS_THETA_H_DEG = 25.0
SEUIL_LUM_BRUIT = 5e-4
SEUIL_RATIO_ECRETAGE = 1.23
EXC_KNEE = 0.015
EXC_CAP = 1.0
KNEE_NORM = math.log1p(EXC_CAP / EXC_KNEE)
COS_DISCONTINUITE_DEFAUT = 0.65


def aretes_pixels_geometriques(
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    points: np.ndarray,
    normales: np.ndarray,
    forme: tuple[int, int],
    pas_mm: float,
    cos_discontinuite: float = COS_DISCONTINUITE_DEFAUT,
) -> np.ndarray:
    """Aretes 4-voisines entre pixels touches, coupees aux discontinuites geometriques."""
    h, w = forme
    id_carte = np.full((h, w), -1, dtype=np.int32)
    id_carte[hit_y, hit_x] = np.arange(len(hit_y), dtype=np.int32)
    paires: list[np.ndarray] = []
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
    seuil_dist = max(3.5 * float(pas_mm), 2.5)
    dist = np.linalg.norm(points[aretes[:, 0]] - points[aretes[:, 1]], axis=1)
    cos_n = (normales[aretes[:, 0]] * normales[aretes[:, 1]]).sum(axis=1)
    garder = (dist <= seuil_dist) & (cos_n >= float(cos_discontinuite))
    return aretes[garder]


def _mediane_masquee_lignes(valeurs: np.ndarray, masque: np.ndarray) -> np.ndarray:
    """Mediane rapide par ligne sur valeurs float64 en ignorant les entrees ou masque est False."""
    n = valeurs.shape[0]
    if n == 0:
        return np.zeros((0,), dtype=np.float64)
    cnt = masque.sum(axis=1)
    trie = np.sort(np.where(masque, valeurs, np.inf), axis=1)
    idx_lo = np.maximum((cnt - 1) // 2, 0)
    idx_hi = np.maximum(cnt // 2, 0)
    ar = np.arange(n)
    med = 0.5 * (trie[ar, idx_lo] + trie[ar, idx_hi])
    return np.where(cnt > 0, med, 0.0)


def _variance_locale_masquee(
    carte: np.ndarray,
    valide_2d: np.ndarray,
    rayon: int = 1,
) -> np.ndarray:
    """Ecart-type local dans une fenetre (2*rayon+1)^2 restreinte aux pixels du masque."""
    k = 2 * int(rayon) + 1
    w = valide_2d.astype(np.float64)
    x = np.where(valide_2d, carte.astype(np.float64), 0.0)
    somme_w = ndimage.uniform_filter(w, size=k, mode="constant", cval=0.0) * (k * k)
    somme_x = ndimage.uniform_filter(x, size=k, mode="constant", cval=0.0) * (k * k)
    somme_x2 = ndimage.uniform_filter(x * x, size=k, mode="constant", cval=0.0) * (k * k)
    inv_w = np.where(somme_w > 1e-6, 1.0 / np.maximum(somme_w, 1e-6), 0.0)
    moy = somme_x * inv_w
    var = np.maximum(somme_x2 * inv_w - moy * moy, 0.0)
    return np.sqrt(var)


def _masque_hors_reflet(
    theta_h: np.ndarray,
    valide_base: np.ndarray,
    seuil_deg: float = SEUIL_DIFFUS_THETA_H_DEG,
) -> np.ndarray:
    """Selectionne les LED hors reflet (`theta_h >= 25 deg`), repli moitie la plus lointaine."""
    off = valide_base & (theta_h >= float(seuil_deg))
    peu = off.sum(axis=1) < 3
    if not peu.any():
        return off
    out = off.copy()
    sub_idx = np.flatnonzero(peu)
    th_sub = np.where(valide_base[sub_idx], theta_h[sub_idx], -1.0)
    cnt_sub = valide_base[sub_idx].sum(axis=1)
    for loc_i, r_idx in enumerate(sub_idx):
        c = int(cnt_sub[loc_i])
        if c == 0:
            continue
        k_keep = max(1, (c + 1) // 2)
        ordre = np.argsort(th_sub[loc_i])[::-1][:k_keep]
        sel = np.zeros(theta_h.shape[1], dtype=bool)
        sel[ordre] = valide_base[r_idx, ordre]
        out[r_idx] = sel
    return out


def _normale_ps_luminance(
    lum: np.ndarray,
    E: np.ndarray,
    l_dirs: np.ndarray,
    normales_geo: np.ndarray,
    off_spec: np.ndarray,
    valide_base: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Estime la normale unitaire en luminance hors reflet (invariante a un scalaire par pixel)."""
    n_pts = lum.shape[0]
    if n_pts == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=bool)
    med_l = _mediane_masquee_lignes(lum, valide_base)
    ok_nc = off_spec & (lum < SEUIL_RATIO_ECRETAGE * np.maximum(med_l[:, None], SEUIL_LUM_BRUIT)) & (E > 0.0)
    ok_eff = np.where((ok_nc.sum(axis=1) >= 4)[:, None], ok_nc, off_spec & (E > 0.0))
    ok_final = ok_eff.sum(axis=1) >= 3

    y = np.where(ok_eff, lum / np.maximum(E, 1e-9), 0.0)
    w = ok_eff.astype(np.float64)
    wl = l_dirs * w[:, :, None]
    ata = np.einsum("nmi,nmj->nij", wl, l_dirs) + 1e-6 * np.eye(3)[None, :, :]
    atb = np.einsum("nmi,nm->ni", wl, y)

    n_ps = normales_geo.copy()
    if ok_final.any():
        ata_ok = ata[ok_final]
        # Rejeter les pixels mal conditionnes (bords rasants / LED concentrees -> bruit amplifie)
        eigvals = np.linalg.eigvalsh(ata_ok)
        cond_ok = (eigvals[:, 0] > 1e-2) & (eigvals[:, 2] / np.maximum(eigvals[:, 0], 1e-12) < 40.0)
        idx_cond = np.flatnonzero(ok_final)[cond_ok]
        if len(idx_cond) > 0:
            sol = np.linalg.solve(ata[idx_cond], atb[idx_cond, :, None])[..., 0]
            norm = np.linalg.norm(sol, axis=1, keepdims=True)
            bon = (norm[:, 0] > 1e-9) & np.isfinite(norm[:, 0])
            idx_ok = idx_cond[bon]
            if len(idx_ok) > 0:
                # Ponderation lisse par coherence lambertienne (evite les sauts discontinus 0 <-> 0.35)
                y_pred = np.einsum("nmi,ni->nm", l_dirs[idx_ok], sol[bon])
                w_ok = w[idx_ok]
                err2 = (w_ok * (y[idx_ok] - y_pred) ** 2).sum(axis=1)
                sig2 = (w_ok * y[idx_ok] ** 2).sum(axis=1)
                rel_err = np.sqrt(err2 / np.maximum(sig2, 1e-12))
                n_est = sol[bon] / norm[bon]
                flip = (n_est * normales_geo[idx_ok]).sum(axis=1) < 0.0
                n_est[flip] *= -1.0
                n_ps[idx_ok] = n_est
                fiab_lam = np.zeros(n_pts, dtype=np.float64)
                fiab_lam[idx_ok] = np.exp(-((rel_err / 0.10) ** 2))
                return n_ps, fiab_lam
    return n_ps, np.zeros(n_pts, dtype=np.float64)


def calculer_features_invariantes_exr_v1(
    rvb: np.ndarray,
    E: np.ndarray,
    nl: np.ndarray,
    theta_h: np.ndarray,
    drapeaux: np.ndarray,
    normales: np.ndarray,
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    forme: tuple[int, int],
    *,
    l_dirs: np.ndarray | None = None,
    nv: np.ndarray | None = None,
    c_illum: np.ndarray | None = None,
    seuil_ombre_cos: float = 0.08,
    normaliser_gains: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Calcule (f_photo, f_relief, res_ortho, gains_led) par soustraction diffuse hors reflet (E002).

    - `f_photo` : (N, 9) exces speculaire avec genou `log1p(clip(exc, 0, 1) / 0.015)` normalise
      en 8 tranches physiques `theta_h` (`0..37 deg`, P8) + RMS global d'exces.
    - `f_relief` : (N, 3) energie locale des micro-pentes sans albedo et haute frequence.
    - `res_ortho` : (N,) RMS global de l'exces speculaire normalise.
    - `gains_led` : (M,) vecteur unitaire (aucune estimation par scene qui derive sous `noniso3x`).
    """
    del normaliser_gains  # conserve pour compatibilite de signature, desactive en E002
    n_pts = rvb.shape[0]
    n_bins = len(THETA_H_CENTRES_DEG)
    n_leds = int(rvb.shape[1]) if rvb.ndim >= 2 else 0
    gains_un = np.ones((n_leds,), dtype=np.float64)
    if n_pts == 0:
        return (
            np.zeros((0, n_bins + 1), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
            gains_un,
        )

    c_eff = np.ones(3, dtype=np.float64) if c_illum is None else np.maximum(np.asarray(c_illum, dtype=np.float64).reshape(3), 1e-6)
    rvb64 = np.asarray(rvb, dtype=np.float64)
    E64 = np.maximum(np.asarray(E, dtype=np.float64), 0.0)
    nl64 = np.asarray(nl, dtype=np.float64)
    th64 = np.asarray(theta_h, dtype=np.float64)
    drap = np.asarray(drapeaux, dtype=np.uint8)
    n_geo = np.asarray(normales, dtype=np.float64)

    indisponible = (drap & (OMBRE | NL_NEGATIF | LED_EXCLUE)) != 0
    sature = (drap & SATURE) != 0
    lum = np.maximum(rvb64.mean(axis=-1), 0.0)
    valide_base = (~indisponible) & (~sature) & (E64 > 0.0) & (nl64 > float(seuil_ombre_cos)) & (lum > SEUIL_LUM_BRUIT)
    valide_sat = (~indisponible) & sature & (E64 > 0.0) & (nl64 > float(seuil_ombre_cos))
    valide_tot = valide_base | valide_sat

    # Reflectance observee normalisee par l'irradiance et l'illuminant fige hors banc
    R_obs = np.divide(rvb64, np.maximum(E64, 1e-9)[..., None], out=np.zeros_like(rvb64), where=E64[..., None] > 0.0)
    R_obs = R_obs / c_eff[None, None, :]

    # Soustraction diffuse analytique hors reflet (theta_h >= 25 deg, par pixel et par canal)
    off_spec = _masque_hors_reflet(th64, valide_base, seuil_deg=SEUIL_DIFFUS_THETA_H_DEG)
    w_off = off_spec.astype(np.float64)
    denom_rho = (w_off * nl64 * nl64).sum(axis=1)
    num_rho = (w_off[:, :, None] * nl64[:, :, None] * R_obs).sum(axis=1)
    rho_dir = np.where(
        (denom_rho > 1e-9)[:, None],
        np.maximum(num_rho / np.maximum(denom_rho[:, None], 1e-9), 0.0),
        0.0,
    )

    # Exces speculaire compense en raccourcissement + genou capteur
    if nv is None:
        nv_eff = np.ones((n_pts, 1), dtype=np.float64)
    else:
        nv_arr = np.asarray(nv, dtype=np.float64).reshape(-1)
        nv_eff = (0.5 + 0.5 * np.clip(nv_arr, 0.0, 1.0))[:, None]

    exc = (R_obs - rho_dir[:, None, :] * nl64[:, :, None]) * nv_eff[:, :, None]
    exc_lum = exc.mean(axis=-1)
    exc_lum = np.where(valide_sat, EXC_CAP, exc_lum)
    # Zone morte douce sous le plancher de bruit d'image noire
    g_lum = np.where(valide_tot, np.log1p(np.clip(exc_lum, 0.0, EXC_CAP) / EXC_KNEE) / KNEE_NORM, 0.0)

    # Attenuation lisse si tres peu d'observations valides ou signal sous le plancher de bruit
    cnt_tot = valide_tot.sum(axis=1)
    med_lum = _mediane_masquee_lignes(lum, valide_base)
    fiab = np.clip((cnt_tot - 2.0) / 4.0, 0.0, 1.0) * np.clip((med_lum - SEUIL_LUM_BRUIT) / 1e-3, 0.0, 1.0)

    res_ortho = np.sqrt(np.divide((g_lum * g_lum).sum(axis=1), np.maximum(cnt_tot, 1), out=np.zeros(n_pts), where=cnt_tot > 0))

    # Projection douce sur les 8 tranches physiques theta_h (P8 : independant du nombre/ordre des LED)
    diff_th = th64[:, :, None] - THETA_H_CENTRES_DEG[None, None, :]
    w_bins = np.exp(-0.5 * (diff_th / THETA_H_SIGMA_DEG[None, None, :]) ** 2) * valide_tot[:, :, None]
    denom_b = w_bins.sum(axis=1)
    num_b = (g_lum[:, :, None] * w_bins).sum(axis=1)
    profil_bins = np.divide(num_b, np.maximum(denom_b, 1e-6), out=np.zeros_like(num_b), where=denom_b > 1e-6)

    # Normalisation 1/sqrt(B) : echelle de distance independante du nombre de tranches theta_h (P8)
    # Sans renormalisation L2 par pixel qui amplifierait le bruit pres de exc ~ 0
    echelle_b = 1.0 / math.sqrt(max(float(n_bins), 1.0))
    f_photo = np.concatenate([profil_bins * echelle_b, 0.5 * res_ortho[:, None]], axis=1) * fiab[:, None]

    # Descripteurs de micro-relief 2,5D sans albedo ni couleur
    h, w = forme
    valide_2d = np.zeros((h, w), dtype=bool)
    valide_2d[hit_y, hit_x] = True

    carte_res = np.zeros((h, w), dtype=np.float64)
    carte_res[hit_y, hit_x] = res_ortho * fiab
    hp_res = _variance_locale_masquee(carte_res, valide_2d, rayon=1)[hit_y, hit_x]

    if l_dirs is not None:
        n_ps, fiab_lam = _normale_ps_luminance(
            lum,
            E64,
            np.asarray(l_dirs, dtype=np.float64),
            n_geo,
            off_spec,
            valide_base,
        )
        # Attenuer les pixels sombres ou proches du bruit et garder une echelle comparable a f_photo
        fiab_rel = fiab * fiab_lam * np.clip((med_lum - 2.5e-3) / 5e-3, 0.0, 1.0)
        proj = (n_ps * n_geo).sum(axis=1, keepdims=True)
        dn = n_ps - proj * n_geo
        mag_dn = np.clip(np.linalg.norm(dn, axis=1), 0.0, 0.25) * fiab_rel * 0.5
        carte_dn = np.zeros((h, w), dtype=np.float64)
        carte_dn[hit_y, hit_x] = mag_dn
        var_dn = _variance_locale_masquee(carte_dn, valide_2d, rayon=1)[hit_y, hit_x]
        carte_x = np.zeros((h, w), dtype=np.float64)
        carte_y = np.zeros((h, w), dtype=np.float64)
        carte_z = np.zeros((h, w), dtype=np.float64)
        carte_x[hit_y, hit_x] = dn[:, 0] * fiab_rel * 0.5
        carte_y[hit_y, hit_x] = dn[:, 1] * fiab_rel * 0.5
        carte_z[hit_y, hit_x] = dn[:, 2] * fiab_rel * 0.5
        grad_dn = np.sqrt(
            _variance_locale_masquee(carte_x, valide_2d, rayon=1)[hit_y, hit_x] ** 2
            + _variance_locale_masquee(carte_y, valide_2d, rayon=1)[hit_y, hit_x] ** 2
            + _variance_locale_masquee(carte_z, valide_2d, rayon=1)[hit_y, hit_x] ** 2
        )
        f_relief = np.column_stack([mag_dn, np.clip(var_dn + grad_dn, 0.0, 0.25), 0.5 * hp_res])
    else:
        f_relief = np.column_stack([np.zeros(n_pts, dtype=np.float64), hp_res, hp_res])

    return f_photo, f_relief, res_ortho * fiab, gains_un


def _initialiser_graines_slic(
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    gradient: np.ndarray,
    forme: tuple[int, int],
    pas_grille: int,
) -> np.ndarray:
    """Place des graines regulieres dans le masque, recalees sur le gradient invariant minimal 3x3."""
    h, w = forme
    id_carte = np.full((h, w), -1, dtype=np.int32)
    id_carte[hit_y, hit_x] = np.arange(len(hit_y), dtype=np.int32)
    grad_2d = np.full((h, w), np.inf, dtype=np.float64)
    grad_2d[hit_y, hit_x] = gradient

    s = max(2, int(pas_grille))
    graines: list[int] = []
    for cy in range(s // 2, h, s):
        y0, y1 = max(0, cy - s // 2), min(h, cy + (s + 1) // 2)
        for cx in range(s // 2, w, s):
            x0, x1 = max(0, cx - s // 2), min(w, cx + (s + 1) // 2)
            sub_id = id_carte[y0:y1, x0:x1]
            if not (sub_id >= 0).any():
                continue
            if id_carte[cy, cx] >= 0:
                gy0, gy1 = max(0, cy - 1), min(h, cy + 2)
                gx0, gx1 = max(0, cx - 1), min(w, cx + 2)
                loc_g = grad_2d[gy0:gy1, gx0:gx1]
                loc_i = id_carte[gy0:gy1, gx0:gx1]
                ry, rx = np.unravel_index(int(np.argmin(loc_g)), loc_g.shape)
                graines.append(int(loc_i[ry, rx]))
            else:
                loc_g = grad_2d[y0:y1, x0:x1]
                ry, rx = np.unravel_index(int(np.argmin(loc_g)), loc_g.shape)
                graines.append(int(sub_id[ry, rx]))
    if not graines and len(hit_y) > 0:
        graines.append(0)
    return np.unique(np.asarray(graines, dtype=np.int32))


def _slic_invariant_local(
    points: np.ndarray,
    normales: np.ndarray,
    f_photo: np.ndarray,
    f_relief: np.ndarray,
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    forme: tuple[int, int],
    pas_grille: int,
    echelle_mm: float,
    cfg: ConfigDecoupage,
) -> np.ndarray:
    """Clustering SLIC local O(N) deterministe sur descripteurs invariants a exr_v1."""
    n_pts = len(points)
    if n_pts == 0:
        return np.zeros((0,), dtype=np.int32)
    h, w = forme
    id_carte = np.full((h, w), -1, dtype=np.int32)
    id_carte[hit_y, hit_x] = np.arange(n_pts, dtype=np.int32)

    def _grad_norm(feats: np.ndarray) -> np.ndarray:
        if feats.shape[1] == 0:
            return np.zeros(n_pts, dtype=np.float64)
        g2 = np.zeros(n_pts, dtype=np.float64)
        for col in range(feats.shape[1]):
            c2d = np.zeros((h, w), dtype=np.float64)
            c2d[hit_y, hit_x] = feats[:, col]
            dx = np.zeros_like(c2d)
            dy = np.zeros_like(c2d)
            dx[:, 1:-1] = 0.5 * (c2d[:, 2:] - c2d[:, :-2])
            dy[1:-1, :] = 0.5 * (c2d[2:, :] - c2d[:-2, :])
            g2 += (dx * dx + dy * dy)[hit_y, hit_x]
        return np.sqrt(g2)

    # Recalage des graines sur le gradient geometrique pur (normales 3D) :
    # evite les aretes vives ET garantit une initialisation 100 % invariante a exr_v1 / albedo.
    # Les frontieres s'alignent ensuite sur les materiaux via f_photo et f_relief durant SLIC.
    grad = np.round(float(cfg.poids_normale) * _grad_norm(normales), 6)

    graines = _initialiser_graines_slic(hit_y, hit_x, grad, forme, pas_grille)
    k = len(graines)
    if k <= 1:
        return np.zeros(n_pts, dtype=np.int32)

    wx = float(cfg.poids_spatial) / max(float(echelle_mm) ** 2, 1e-6)
    wn = float(cfg.poids_normale)
    wp = float(cfg.poids_photometrie)
    wr = float(cfg.poids_relief)

    c_pos = points[graines].copy()
    c_n = normales[graines].copy()
    c_p = f_photo[graines].copy()
    c_r = f_relief[graines].copy()
    c_y = hit_y[graines].astype(np.float64)
    c_x = hit_x[graines].astype(np.float64)

    labels = np.full(n_pts, -1, dtype=np.int32)
    rayon = max(2, int(pas_grille))

    for _ in range(max(1, int(cfg.n_iterations))):
        best_d = np.full(n_pts, np.inf, dtype=np.float64)
        labels.fill(-1)
        for j in range(k):
            cy_i = int(round(c_y[j]))
            cx_i = int(round(c_x[j]))
            y0, y1 = max(0, cy_i - rayon), min(h, cy_i + rayon + 1)
            x0, x1 = max(0, cx_i - rayon), min(w, cx_i + rayon + 1)
            ids = id_carte[y0:y1, x0:x1]
            ids = ids[ids >= 0]
            if ids.size == 0:
                continue
            dp = points[ids] - c_pos[j]
            dn = normales[ids] - c_n[j]
            dfp = f_photo[ids] - c_p[j]
            dfr = f_relief[ids] - c_r[j]
            dist2 = (
                wx * (dp * dp).sum(axis=1)
                + wn * (dn * dn).sum(axis=1)
                + wp * (dfp * dfp).sum(axis=1)
                + wr * (dfr * dfr).sum(axis=1)
            )
            ameliore = dist2 < (best_d[ids] - 1e-9)
            if ameliore.any():
                idx_a = ids[ameliore]
                best_d[idx_a] = dist2[ameliore]
                labels[idx_a] = j

        orphelin = labels < 0
        if orphelin.any():
            oy = hit_y[orphelin, None].astype(np.float64)
            ox = hit_x[orphelin, None].astype(np.float64)
            d2_xy = (oy - c_y[None, :]) ** 2 + (ox - c_x[None, :]) ** 2
            labels[orphelin] = np.argmin(d2_xy, axis=1).astype(np.int32)

        cnt = np.bincount(labels, minlength=k).astype(np.float64)
        actif = cnt > 0
        if actif.any():
            inv = np.zeros(k, dtype=np.float64)
            inv[actif] = 1.0 / cnt[actif]
            for d_idx in range(3):
                c_pos[actif, d_idx] = np.bincount(labels, weights=points[:, d_idx], minlength=k)[actif] * inv[actif]
                c_n[actif, d_idx] = np.bincount(labels, weights=normales[:, d_idx], minlength=k)[actif] * inv[actif]
            n_norm = np.linalg.norm(c_n[actif], axis=1, keepdims=True)
            c_n[actif] = c_n[actif] / np.maximum(n_norm, 1e-12)
            for d_idx in range(f_photo.shape[1]):
                c_p[actif, d_idx] = np.bincount(labels, weights=f_photo[:, d_idx], minlength=k)[actif] * inv[actif]
            for d_idx in range(f_relief.shape[1]):
                c_r[actif, d_idx] = np.bincount(labels, weights=f_relief[:, d_idx], minlength=k)[actif] * inv[actif]
            c_y[actif] = np.bincount(labels, weights=hit_y.astype(np.float64), minlength=k)[actif] * inv[actif]
            c_x[actif] = np.bincount(labels, weights=hit_x.astype(np.float64), minlength=k)[actif] * inv[actif]

    return labels


def _forcer_connectivite_et_fusionner_petits(
    labels: np.ndarray,
    aretes_px: np.ndarray,
    normales: np.ndarray,
    f_photo: np.ndarray,
    f_relief: np.ndarray,
    min_pixels: int,
    cfg: ConfigDecoupage,
) -> np.ndarray:
    """Rend chaque region connexe sur le graphe geometrique et fusionne les micro-composantes."""
    n_pts = len(labels)
    if n_pts == 0:
        return np.zeros((0,), dtype=np.int32)
    if len(aretes_px) > 0:
        meme = labels[aretes_px[:, 0]] == labels[aretes_px[:, 1]]
        sub_e = aretes_px[meme]
        if len(sub_e) > 0:
            rows = np.concatenate([sub_e[:, 0], sub_e[:, 1]])
            cols = np.concatenate([sub_e[:, 1], sub_e[:, 0]])
            adj = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n_pts, n_pts))
            _, comp = connected_components(adj, directed=False)
        else:
            comp = np.arange(n_pts, dtype=np.int32)
    else:
        comp = np.arange(n_pts, dtype=np.int32)
    _, comp = np.unique(comp, return_inverse=True)
    comp = comp.astype(np.int32)

    if int(min_pixels) <= 1 or len(aretes_px) == 0:
        return comp

    n_reg = int(comp.max()) + 1
    cnt = np.bincount(comp, minlength=n_reg)
    petits = np.flatnonzero(cnt < int(min_pixels))
    if len(petits) == 0 or n_reg <= 1:
        return comp

    feats = np.concatenate(
        [
            math.sqrt(max(float(cfg.poids_photometrie), 0.0)) * f_photo,
            math.sqrt(max(float(cfg.poids_relief), 0.0)) * f_relief,
            math.sqrt(max(float(cfg.poids_normale), 0.0)) * normales,
        ],
        axis=1,
    )
    moy = np.zeros((n_reg, feats.shape[1]), dtype=np.float64)
    for d_idx in range(feats.shape[1]):
        moy[:, d_idx] = np.bincount(comp, weights=feats[:, d_idx], minlength=n_reg) / np.maximum(cnt, 1)

    u = comp[aretes_px[:, 0]]
    v = comp[aretes_px[:, 1]]
    inter = u != v
    voisins: list[set[int]] = [set() for _ in range(n_reg)]
    for a, b in zip(u[inter].tolist(), v[inter].tolist()):
        voisins[a].add(b)
        voisins[b].add(a)

    parent = np.arange(n_reg, dtype=np.int32)

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = int(parent[x])
        return x

    for r in petits[np.argsort(cnt[petits])]:
        rr = _find(int(r))
        if cnt[rr] >= int(min_pixels):
            continue
        cands = {_find(vv) for vv in voisins[int(r)] if _find(vv) != rr}
        if not cands:
            continue
        cible = min(cands, key=lambda c: float(np.sum((moy[rr] - moy[c]) ** 2)))
        total_cnt = cnt[rr] + cnt[cible]
        moy[cible] = (moy[rr] * cnt[rr] + moy[cible] * cnt[cible]) / max(total_cnt, 1)
        cnt[cible] = total_cnt
        parent[rr] = cible

    mapping = np.array([_find(i) for i in range(n_reg)], dtype=np.int32)
    comp = mapping[comp]
    _, comp = np.unique(comp, return_inverse=True)
    return comp.astype(np.int32)


def _construire_rag_et_scores(
    comp: np.ndarray,
    aretes_px: np.ndarray,
    normales: np.ndarray,
    f_photo: np.ndarray,
    f_relief: np.ndarray,
    n_reg: int,
    cfg: ConfigDecoupage,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Construit les aretes RAG (i < j), longueurs et contrastes invariants le long de la frontiere."""
    if n_reg <= 1 or len(aretes_px) == 0:
        return (
            np.zeros((0, 2), dtype=np.int32),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0,), dtype=np.float32),
        )
    u = comp[aretes_px[:, 0]]
    v = comp[aretes_px[:, 1]]
    inter = u != v
    if not inter.any():
        return (
            np.zeros((0, 2), dtype=np.int32),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0,), dtype=np.float32),
        )
    p0 = aretes_px[inter, 0]
    p1 = aretes_px[inter, 1]
    a = np.minimum(u[inter], v[inter]).astype(np.int64)
    b = np.maximum(u[inter], v[inter]).astype(np.int64)

    dp2 = ((f_photo[p0] - f_photo[p1]) ** 2).sum(axis=1)
    dr2 = ((f_relief[p0] - f_relief[p1]) ** 2).sum(axis=1)
    dn2 = ((normales[p0] - normales[p1]) ** 2).sum(axis=1)
    contraste_px = np.sqrt(
        max(float(cfg.poids_photometrie), 0.0) * dp2
        + max(float(cfg.poids_relief), 0.0) * dr2
        + 0.25 * max(float(cfg.poids_normale), 0.0) * dn2
    )

    cles = a * np.int64(n_reg) + b
    uniq, inv = np.unique(cles, return_inverse=True)
    aretes = np.column_stack([uniq // n_reg, uniq % n_reg]).astype(np.int32)
    longueurs = np.bincount(inv, minlength=len(uniq)).astype(np.float32)
    somme_c = np.bincount(inv, weights=contraste_px, minlength=len(uniq))
    scores = (somme_c / np.maximum(longueurs, 1.0)).astype(np.float32)
    return aretes, longueurs, scores


def decouper_superpixels(
    points: np.ndarray,
    normales: np.ndarray,
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    masque: np.ndarray,
    rvb: np.ndarray,
    E: np.ndarray,
    nl: np.ndarray,
    theta_h: np.ndarray,
    drapeaux: np.ndarray,
    *,
    l_dirs: np.ndarray | None = None,
    nv: np.ndarray | None = None,
    c_illum: np.ndarray | None = None,
    pas_mm: float | None = None,
    config: ConfigDecoupage | None = None,
    normaliser_gains: bool = False,
) -> ResultatDecoupage:
    """Decoupe une vue cible en superpixels invariants a exr_v1 et sans albedo diffus (E002).

    Respecte Q16 : 100 % des pixels ou `masque == True` recoivent un label dans `0..R-1`.
    """
    cfg = config if config is not None else ConfigDecoupage()
    m_bool = np.asarray(masque, dtype=bool)
    h, w = m_bool.shape
    hy = np.asarray(hit_y, dtype=np.int32)
    hx = np.asarray(hit_x, dtype=np.int32)
    pts = np.asarray(points, dtype=np.float64)
    n_geo = np.asarray(normales, dtype=np.float64)
    n_pts = len(pts)

    if not m_bool.any():
        return ResultatDecoupage(
            labels_regions=np.full((h, w), -1, dtype=np.int32),
            masque=m_bool,
            n_regions=0,
            aires_px=np.zeros((0,), dtype=np.int64),
            centroides_3d=np.zeros((0, 3), dtype=np.float32),
            normales_3d=np.zeros((0, 3), dtype=np.float32),
            aretes=np.zeros((0, 2), dtype=np.int32),
            longueurs_frontiere=np.zeros((0,), dtype=np.float32),
            scores_frontiere=np.zeros((0,), dtype=np.float32),
            diagnostics={"uses_albedo": False, "mode_invariance": "exr_v1_e002_offspec"},
        )

    if n_pts == 0:
        labels_2d = np.where(m_bool, 0, -1).astype(np.int32)
        return ResultatDecoupage(
            labels_regions=labels_2d,
            masque=m_bool,
            n_regions=1,
            aires_px=np.array([int(m_bool.sum())], dtype=np.int64),
            centroides_3d=np.zeros((1, 3), dtype=np.float32),
            normales_3d=np.array([[0.0, 0.0, 1.0]], dtype=np.float32),
            aretes=np.zeros((0, 2), dtype=np.int32),
            longueurs_frontiere=np.zeros((0,), dtype=np.float32),
            scores_frontiere=np.zeros((0,), dtype=np.float32),
            diagnostics={"uses_albedo": False, "mode_invariance": "exr_v1_e002_offspec", "n_pixels_combles": int(m_bool.sum())},
        )

    f_photo, f_relief, res_ortho, gains = calculer_features_invariantes_exr_v1(
        rvb,
        E,
        nl,
        theta_h,
        drapeaux,
        n_geo,
        hy,
        hx,
        (h, w),
        l_dirs=l_dirs,
        nv=nv,
        c_illum=c_illum,
        seuil_ombre_cos=cfg.seuil_ombre_cos,
        normaliser_gains=normaliser_gains,
    )

    if pas_mm is None or pas_mm <= 0.0:
        id_tmp = np.full((h, w), -1, dtype=np.int32)
        id_tmp[hy, hx] = np.arange(n_pts, dtype=np.int32)
        uh, vh = id_tmp[:, :-1], id_tmp[:, 1:]
        ok_h = (uh >= 0) & (vh >= 0)
        if ok_h.any():
            d_px = np.linalg.norm(pts[uh[ok_h]] - pts[vh[ok_h]], axis=1)
            d_pos = d_px[d_px > 1e-9]
            pas_mm_eff = float(np.median(d_pos)) if len(d_pos) else 0.5
        else:
            pas_mm_eff = 0.5
    else:
        pas_mm_eff = float(pas_mm)

    pas_grille = max(2, int(round(float(cfg.taille_region_mm) / max(pas_mm_eff, 1e-6))))
    aretes_px = aretes_pixels_geometriques(hy, hx, pts, n_geo, (h, w), pas_mm_eff)

    labels_init = _slic_invariant_local(
        pts,
        n_geo,
        f_photo,
        f_relief,
        hy,
        hx,
        (h, w),
        pas_grille,
        float(cfg.taille_region_mm),
        cfg,
    )
    comp = _forcer_connectivite_et_fusionner_petits(
        labels_init,
        aretes_px,
        n_geo,
        f_photo,
        f_relief,
        int(cfg.min_pixels_region),
        cfg,
    )
    n_reg = int(comp.max()) + 1

    labels_2d = np.full((h, w), -1, dtype=np.int32)
    labels_2d[hy, hx] = comp
    trous = m_bool & (labels_2d < 0)
    n_combles = int(trous.sum())
    if n_combles > 0:
        _, indices = ndimage.distance_transform_edt(labels_2d < 0, return_indices=True)
        labels_2d[trous] = labels_2d[indices[0][trous], indices[1][trous]]

    aires_px = np.bincount(labels_2d[m_bool], minlength=n_reg).astype(np.int64)
    cnt_hit = np.bincount(comp, minlength=n_reg).astype(np.float64)
    inv_hit = np.where(cnt_hit > 0, 1.0 / np.maximum(cnt_hit, 1.0), 0.0)
    centroides = np.zeros((n_reg, 3), dtype=np.float32)
    normales_reg = np.zeros((n_reg, 3), dtype=np.float32)
    for d_idx in range(3):
        centroides[:, d_idx] = (np.bincount(comp, weights=pts[:, d_idx], minlength=n_reg) * inv_hit).astype(np.float32)
        normales_reg[:, d_idx] = (np.bincount(comp, weights=n_geo[:, d_idx], minlength=n_reg) * inv_hit).astype(np.float32)
    norm_r = np.linalg.norm(normales_reg, axis=1, keepdims=True)
    normales_reg = np.where(
        norm_r > 1e-12,
        normales_reg / np.maximum(norm_r, 1e-12),
        np.array([[0.0, 0.0, 1.0]], dtype=np.float32),
    ).astype(np.float32)

    aretes, longueurs, scores = _construire_rag_et_scores(
        comp,
        aretes_px,
        n_geo,
        f_photo,
        f_relief,
        n_reg,
        cfg,
    )

    return ResultatDecoupage(
        labels_regions=labels_2d,
        masque=m_bool,
        n_regions=n_reg,
        aires_px=aires_px,
        centroides_3d=centroides,
        normales_3d=normales_reg,
        aretes=aretes,
        longueurs_frontiere=longueurs,
        scores_frontiere=scores,
        diagnostics={
            "uses_albedo": False,
            "mode_invariance": "exr_v1_e002_offspec",
            "pas_mm": float(pas_mm_eff),
            "pas_grille_px": int(pas_grille),
            "n_pixels_masque": int(m_bool.sum()),
            "n_pixels_touches": int(n_pts),
            "n_pixels_combles": n_combles,
            "n_aretes": int(len(aretes)),
            "res_ortho_median": float(np.median(res_ortho)) if n_pts else 0.0,
            "gains_led": [round(float(g), 4) for g in gains.tolist()],
            "n_leds": int(rvb.shape[1]) if rvb.ndim >= 2 else 0,
        },
    )


def decouper_scene(
    scene: Any,
    pose_cible: int = 0,
    *,
    pile_exr: np.ndarray | None = None,
    mode_exr_v1: str | None = None,
    graine_exr_v1: int = 2026,
    c_illum: np.ndarray | None = None,
    config: ConfigDecoupage | None = None,
    verifier_ombres: bool = True,
) -> tuple[ResultatDecoupage, dict[str, Any]]:
    """Helper bout-en-bout : lancer embreex + mesures photometriques + decoupage E002."""
    from spectral_physique.io_scene import charger_pile_exr, lancer_pixels_pose, mesures_pose_depuis_pile

    geom = lancer_pixels_pose(scene, pose=pose_cible)
    if pile_exr is None:
        pile_exr, _, _ = charger_pile_exr(
            scene,
            pose_cible,
            soustraire_noir=True,
            mode_exr_v1=mode_exr_v1,
            graine_exr_v1=graine_exr_v1,
        )
    pts = geom["points"]
    n_geo = geom["normales"]
    vis = np.ones(len(pts), dtype=bool)
    _, tab = mesures_pose_depuis_pile(
        scene,
        pose_cible,
        pts,
        n_geo,
        n_geo,
        pile_exr,
        visible=vis,
        verifier_ombres=verifier_ombres,
    )
    res = decouper_superpixels(
        pts,
        n_geo,
        geom["hit_y"],
        geom["hit_x"],
        geom["masque"],
        tab["rvb"],
        tab["E"],
        tab["nl"],
        tab["theta_h"],
        tab["drapeaux"],
        l_dirs=tab["l"],
        nv=tab.get("nv"),
        c_illum=c_illum,
        pas_mm=geom["pas_mm"],
        config=config,
    )
    geom["tab_pose_cible"] = tab
    return res, geom

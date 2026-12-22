"""Tests unitaires synthetiques des percees descripteurs, calibration et solveur.

Couvre :
(a) Objet homogene avec gradient lisse de rugosite (K=1, Q15)
(b) Croisement 3 materiaux x 3 couleurs (K=3, invariance aux couleurs + controle exact exr_v1)
(c) Deux metaux differents (or/laiton vs acier/alu, Q14, K=2)
(d) Micro-relief vs lisse de meme albedo (F1-4, K=2)
(e) Usure spatiale Q15 (pas d'eclatement, K<=3)
(f) Regime V=1 diffusion harmonique de Dirichlet (Q16 == 100 %)
(g) Invariance P8 a la permutation et au sous-ensemble de LED
+ Garde calibration (rock + 2 spheres uniquement) et cache compact .npz.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from sklearn.metrics import adjusted_rand_score

from spectral_physique.calibration import (
    calibrer_hors_banc,
    calibrer_par_defaut,
    charger_calibration,
    sauvegarder_calibration,
    verifier_scene_calibration,
)
from spectral_physique.descripteurs import (
    ConfigDescripteurs,
    ObservationVue,
    _evaluer_base_ggx,
    calculer_descripteurs_regions,
    charger_cache_descripteurs,
    sauvegarder_cache_descripteurs,
)
from spectral_physique.pipeline import segmenter_depuis_observations, segmenter_depuis_regions
from spectral_physique.solveur import resoudre_segmentation
from spectral_physique.types import ConfigSolveur, ResultatDecoupage


def _appliquer_recolorer_exr_v1(images: np.ndarray, masque: np.ndarray, mode: str) -> np.ndarray:
    """Copie exacte de `recolorer_exr` (origin/fix/hybride-controle-permutation) pour verification locale."""
    sortie = images.copy()
    px = images[:, masque, :]
    med = np.median(px, axis=0)
    if mode == "iso":
        cible = med[:, [1, 2, 0]]
    elif mode == "gains":
        cible = med[:, [1, 2, 0]] * np.random.default_rng(42).uniform(0.65, 1.35, 3)
    elif mode == "noniso3x":
        rho = np.maximum(med.astype(np.float64), 0.0)
        lum = rho.mean(axis=-1)
        pos = lum[lum > 1e-4]
        l_med = float(np.median(pos)) if len(pos) else 0.1
        ratio = np.clip(lum / max(l_med, 1e-4), 0.05, 8.0)
        fac_lum = 0.42 + 2.15 * np.exp(-1.65 * ratio)
        gains = np.array([1.75, 0.48, 1.32], dtype=np.float64)
        rho_new = rho[..., (2, 0, 1)] * gains * fac_lum[..., None]
        cible = np.where((lum > 1e-4)[..., None], rho_new, rho).astype(images.dtype)
    else:
        raise ValueError(mode)
    lumiere = np.maximum(px.mean(axis=-1), 0.0)
    niveau = np.maximum(med.mean(axis=-1), 1e-5)
    poids = np.minimum(lumiere / niveau[None, :], 1.25)
    delta = (cible - med)[None, :, :] * poids[..., None]
    sature = px.max(axis=-1, keepdims=True) >= 0.96
    sortie[:, masque, :] = np.where(sature, px, np.maximum(px + delta, 0.0))
    return sortie


def _generer_grille_regions(ny: int, nx: int, taille: int = 8) -> tuple[ResultatDecoupage, np.ndarray, np.ndarray]:
    """Construit un decoupage en grille reguliere ny x nx de blocs (taille x taille) pixels."""
    H, W = ny * taille, nx * taille
    labels = np.empty((H, W), dtype=np.int32)
    masque = np.ones((H, W), dtype=bool)
    R = ny * nx
    aires = np.full(R, taille * taille, dtype=np.int64)
    centres = np.zeros((R, 3), dtype=np.float32)
    normales = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (R, 1))
    for r in range(ny):
        for c in range(nx):
            idx = r * nx + c
            labels[r * taille : (r + 1) * taille, c * taille : (c + 1) * taille] = idx
            centres[idx] = [float(c * taille), float(r * taille), 0.0]

    aretes_list = []
    for r in range(ny):
        for c in range(nx):
            idx = r * nx + c
            if c + 1 < nx:
                aretes_list.append((idx, idx + 1))
            if r + 1 < ny:
                aretes_list.append((idx, idx + nx))
    aretes = np.array(aretes_list, dtype=np.int32)
    longueurs = np.full(len(aretes_list), float(taille), dtype=np.float32)
    scores = np.zeros(len(aretes_list), dtype=np.float32)
    dec = ResultatDecoupage(
        labels_regions=labels,
        masque=masque,
        n_regions=R,
        aires_px=aires,
        centroides_3d=centres,
        normales_3d=normales,
        aretes=aretes,
        longueurs_frontiere=longueurs,
        scores_frontiere=scores,
    )
    # Normales legerement courbees pour couvrir plusieurs angles theta_h dans chaque bloc
    yy, xx = np.mgrid[0:H, 0:W]
    pos = np.stack([xx.astype(np.float32) * 0.5, yy.astype(np.float32) * 0.5, np.zeros((H, W), dtype=np.float32)], axis=-1)
    n_map = np.zeros((H, W, 3), dtype=np.float32)
    ly = (yy % taille) / max(taille - 1, 1) - 0.5
    lx = (xx % taille) / max(taille - 1, 1) - 0.5
    n_map[..., 0] = 0.55 * lx
    n_map[..., 1] = 0.55 * ly
    n_map[..., 2] = np.sqrt(np.maximum(1.0 - n_map[..., 0] ** 2 - n_map[..., 1] ** 2, 0.05))
    return dec, pos, n_map


def _directions_leds_dome(n_leds: int = 24, seed: int = 0) -> np.ndarray:
    """Genere des directions de LED uniformes sur l'hemisphere (Fibonacci, aucune constante 30 LED)."""
    rng = np.random.default_rng(seed)
    i = np.arange(n_leds, dtype=np.float64) + 0.5
    phi = np.arccos(1.0 - 0.72 * i / n_leds)
    theta = np.pi * (1.0 + np.sqrt(5.0)) * i + rng.uniform(-0.05, 0.05, n_leds)
    l = np.stack([np.sin(phi) * np.cos(theta), np.sin(phi) * np.sin(theta), np.cos(phi)], axis=-1)
    return (l / np.linalg.norm(l, axis=-1, keepdims=True)).astype(np.float32)


def _rendre_ggx_synthetique(
    n_map: np.ndarray,
    pos: np.ndarray,
    dirs_led: np.ndarray,
    albedo_map: np.ndarray,
    f0_map: np.ndarray,
    alpha_map: np.ndarray,
    bruit_std: float = 0.001,
    seed: int = 123,
) -> ObservationVue:
    """Rend une pile HDR lineaire multi-LED avec modele physique Lambert + GGX."""
    H, W, _ = n_map.shape
    L = dirs_led.shape[0]
    v = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    n = n_map.astype(np.float64)
    images = np.zeros((L, H, W, 3), dtype=np.float64)
    for l_idx in range(L):
        lv = dirs_led[l_idx].astype(np.float64)
        nl = np.clip(np.sum(n * lv[None, None, :], axis=-1), 0.0, 1.0)
        nv = np.clip(np.sum(n * v[None, None, :], axis=-1), 0.0, 1.0)
        h = lv + v
        h /= np.linalg.norm(h)
        cth = np.clip(np.sum(n * h[None, None, :], axis=-1), 0.0, 1.0)
        ctd = float(np.clip(np.dot(h, lv), 0.0, 1.0))

        diff = albedo_map * nl[..., None]
        spec = np.zeros((H, W, 3), dtype=np.float64)
        # Evaluation GGX par valeur unique de rugosite (rapide et exact)
        for a_val in np.unique(alpha_map):
            sel = alpha_map == a_val
            a2 = float(a_val) ** 2
            cth_s = cth[sel]
            nl_s = np.maximum(nl[sel], 1e-4)
            nv_s = np.maximum(nv[sel], 1e-4)
            denom = cth_s * cth_s * (a2 - 1.0) + 1.0
            ndf = a2 / (np.pi * np.maximum(denom * denom, 1e-12))
            g1_l = (2.0 * nl_s) / (nl_s + np.sqrt(a2 + (1.0 - a2) * nl_s * nl_s))
            g1_v = (2.0 * nv_s) / (nv_s + np.sqrt(a2 + (1.0 - a2) * nv_s * nv_s))
            lobe = ndf * g1_l * g1_v / (4.0 * np.maximum(nv_s, 0.08))
            f0_s = f0_map[sel]
            # Fresnel Schlick
            sch = (1.0 - ctd) ** 5
            fres = f0_s + (1.0 - f0_s) * sch
            spec[sel] = fres * lobe[:, None]

        images[l_idx] = diff + spec

    if bruit_std > 0:
        rng = np.random.default_rng(seed)
        images = np.maximum(images + rng.normal(0.0, bruit_std, images.shape), 0.0)

    return ObservationVue(
        images=images.astype(np.float32),
        masque=np.ones((H, W), dtype=bool),
        normales=n_map.astype(np.float32),
        positions_3d=pos.astype(np.float32),
        dirs_led=dirs_led.astype(np.float32),
        dirs_vue=v.astype(np.float32),
        irradiances=np.ones(L, dtype=np.float32),
        echelle_mm_par_px=0.5,
    )


def test_a_homogene_gradient_lisse_rugosite_k1() -> None:
    """(a) Objet homogene avec gradient spatial lisse de rugosite (type s06b) -> K=1, ARI=1.0."""
    dec, pos, n_map = _generer_grille_regions(3, 6, taille=8)
    H, W, _ = n_map.shape
    leds = _directions_leds_dome(24, seed=1)
    albedo = np.full((H, W, 3), 0.25, dtype=np.float64)
    f0 = np.full((H, W, 3), 0.05, dtype=np.float64)
    # Derive continue de rugosite de 0.14 a 0.36 sur la largeur (aucun saut net)
    xs = np.linspace(0.14, 0.36, W, dtype=np.float64)
    alpha = np.broadcast_to(xs[None, :], (H, W)).copy()

    obs = _rendre_ggx_synthetique(n_map, pos, leds, albedo, f0, alpha, bruit_std=0.0005)
    _, res = segmenter_depuis_observations(obs, dec)
    assert res.k_pred == 1
    assert res.couverture_masque == 1.0
    assert adjusted_rand_score(np.ones(H * W), res.carte_labels.ravel()) == 1.0


@pytest.mark.parametrize("mode_exr", ["iso", "gains", "noniso3x"])
def test_b_croisement_3_materiaux_3_couleurs_invariant_exr_v1(mode_exr: str) -> None:
    """(b) Croisement 3 materiaux (lignes) x 3 couleurs (colonnes) -> K=3 et |Delta ARI| <= 0.015 sous exr_v1."""
    dec, pos, n_map = _generer_grille_regions(3, 3, taille=8)
    H, W, _ = n_map.shape
    leds = _directions_leds_dome(28, seed=2)

    # 3 couleurs diffuses distinctes par colonne
    couleurs = np.array([[0.35, 0.06, 0.06], [0.06, 0.32, 0.08], [0.06, 0.10, 0.38]], dtype=np.float64)
    # 3 materiaux bien distincts par ligne : mat, plastique brillant, metal neutre
    f0_mats = [0.0, 0.05, 0.72]
    alpha_mats = [0.60, 0.10, 0.24]

    albedo = np.zeros((H, W, 3), dtype=np.float64)
    f0 = np.zeros((H, W, 3), dtype=np.float64)
    alpha = np.zeros((H, W), dtype=np.float64)
    gt = np.zeros((H, W), dtype=np.int32)
    for r in range(3):
        for c in range(3):
            ys = slice(r * 8, (r + 1) * 8)
            xs = slice(c * 8, (c + 1) * 8)
            albedo[ys, xs] = couleurs[c] if r < 2 else np.array([0.01, 0.01, 0.01])
            f0[ys, xs] = f0_mats[r]
            alpha[ys, xs] = alpha_mats[r]
            gt[ys, xs] = r + 1

    obs_orig = _rendre_ggx_synthetique(n_map, pos, leds, albedo, f0, alpha, bruit_std=0.0005)
    obs_rec = ObservationVue(
        images=_appliquer_recolorer_exr_v1(obs_orig.images, obs_orig.masque, mode_exr),
        masque=obs_orig.masque,
        normales=obs_orig.normales,
        positions_3d=obs_orig.positions_3d,
        dirs_led=obs_orig.dirs_led,
        dirs_vue=obs_orig.dirs_vue,
        irradiances=obs_orig.irradiances,
        echelle_mm_par_px=obs_orig.echelle_mm_par_px,
    )

    _, res_orig = segmenter_depuis_observations(obs_orig, dec)
    _, res_rec = segmenter_depuis_observations(obs_rec, dec)

    ari_orig = adjusted_rand_score(gt.ravel(), res_orig.carte_labels.ravel())
    ari_rec = adjusted_rand_score(gt.ravel(), res_rec.carte_labels.ravel())
    assert res_orig.k_pred == 3, f"K orig={res_orig.k_pred}, ari={ari_orig:.3f}"
    assert res_rec.k_pred == 3, f"K rec({mode_exr})={res_rec.k_pred}, ari={ari_rec:.3f}"
    assert ari_orig >= 0.99
    assert abs(ari_rec - ari_orig) <= 0.015


def test_c_deux_metaux_couleurs_differentes_q14() -> None:
    """(c) Q14 : or/laiton vs acier/alu a rugosite identique -> K=2, ARI=1.0."""
    dec, pos, n_map = _generer_grille_regions(2, 4, taille=8)
    H, W, _ = n_map.shape
    leds = _directions_leds_dome(28, seed=3)

    albedo = np.full((H, W, 3), 0.01, dtype=np.float64)
    alpha = np.full((H, W), 0.16, dtype=np.float64)
    f0 = np.zeros((H, W, 3), dtype=np.float64)
    gt = np.zeros((H, W), dtype=np.int32)
    # Moitie gauche : or/laiton, moitie droite : acier/alu
    f0[:, : W // 2] = np.array([0.92, 0.70, 0.24])
    f0[:, W // 2 :] = np.array([0.72, 0.72, 0.72])
    gt[:, : W // 2] = 1
    gt[:, W // 2 :] = 2

    obs = _rendre_ggx_synthetique(n_map, pos, leds, albedo, f0, alpha, bruit_std=0.0005)
    desc, res = segmenter_depuis_observations(obs, dec)

    assert np.all(desc.score_metallique > 0.5)
    assert res.k_pred == 2
    assert adjusted_rand_score(gt.ravel(), res.carte_labels.ravel()) == 1.0


def test_d_micro_relief_vs_lisse_meme_albedo() -> None:
    """(d) Micro-relief periodique vs surface lisse de meme albedo -> K=2, ARI=1.0."""
    dec, pos, _ = _generer_grille_regions(2, 4, taille=12)
    H, W = dec.masque.shape
    leds = _directions_leds_dome(24, seed=4)
    yy, xx = np.mgrid[0:H, 0:W]

    n_map = np.zeros((H, W, 3), dtype=np.float64)
    # Moitie gauche : relief sinusoidal fort (trame de tissu), moitie droite : lisse
    p_rel = np.where(xx < W // 2, 0.35 * np.cos(2.0 * np.pi * xx / 4.0), 0.0)
    q_rel = np.where(xx < W // 2, 0.25 * np.sin(2.0 * np.pi * yy / 4.0), 0.0)
    n_map[..., 0] = -p_rel
    n_map[..., 1] = -q_rel
    n_map[..., 2] = 1.0
    n_map /= np.linalg.norm(n_map, axis=-1, keepdims=True)

    albedo = np.full((H, W, 3), 0.35, dtype=np.float64)
    f0 = np.zeros((H, W, 3), dtype=np.float64)
    alpha = np.full((H, W), 0.6, dtype=np.float64)
    gt = np.where(xx < W // 2, 1, 2)

    obs = _rendre_ggx_synthetique(n_map, pos, leds, albedo, f0, alpha, bruit_std=0.0005)
    # Normales d'entree = macro-normales plates (le relief n'est visible QUE dans les images!)
    obs_macro = ObservationVue(
        images=obs.images,
        masque=obs.masque,
        normales=np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float32), (H, W, 1)),
        positions_3d=obs.positions_3d,
        dirs_led=obs.dirs_led,
        dirs_vue=obs.dirs_vue,
        irradiances=obs.irradiances,
        echelle_mm_par_px=0.5,
    )
    desc, res = segmenter_depuis_observations(obs_macro, dec)
    assert res.k_pred == 2, f"K={res.k_pred}, energie_relief={desc.energie_relief}"
    assert adjusted_rand_score(gt.ravel(), res.carte_labels.ravel()) == 1.0


def test_e_usure_spatiale_q15_pas_declatement() -> None:
    """(e) Q15 : deux materiaux dont l'un subit une usure lisse -> K<=3, jamais d'eclatement K=10..60."""
    dec, pos, n_map = _generer_grille_regions(2, 8, taille=8)
    H, W, _ = n_map.shape
    leds = _directions_leds_dome(24, seed=5)
    albedo = np.full((H, W, 3), 0.25, dtype=np.float64)
    f0 = np.zeros((H, W, 3), dtype=np.float64)
    alpha = np.full((H, W), 0.60, dtype=np.float64)
    # Bande superieure : plastique avec usure lisse 0.12 -> 0.30
    f0[: H // 2, :] = 0.06
    xs = np.linspace(0.12, 0.30, W, dtype=np.float64)
    alpha[: H // 2, :] = xs[None, :]
    # Bande inferieure : metal or
    f0[H // 2 :, :] = np.array([0.88, 0.66, 0.22])
    alpha[H // 2 :, :] = 0.14
    albedo[H // 2 :, :] = 0.01

    obs = _rendre_ggx_synthetique(n_map, pos, leds, albedo, f0, alpha, bruit_std=0.0005)
    _, res = segmenter_depuis_observations(obs, dec)
    assert 2 <= res.k_pred <= 3, f"Eclatement Q15 detecte : K={res.k_pred}"


def test_f_v1_diffusion_harmonique_q16_100() -> None:
    """(f) V=1 : diffusion harmonique de Dirichlet etiquete 100 % du masque y compris zones aveugles."""
    dec, pos, n_map = _generer_grille_regions(2, 4, taille=8)
    H, W, _ = n_map.shape
    leds = _directions_leds_dome(24, seed=6)
    albedo = np.full((H, W, 3), 0.25, dtype=np.float64)
    f0 = np.zeros((H, W, 3), dtype=np.float64)
    alpha = np.full((H, W), 0.14, dtype=np.float64)
    # Gauche : dielectrique mat, droite : metal or
    f0[:, : W // 2] = 0.0
    f0[:, W // 2 :] = np.array([0.90, 0.68, 0.20])
    albedo[:, W // 2 :] = 0.01
    gt = np.where(np.arange(W)[None, :] < W // 2, 1, 2)
    gt = np.broadcast_to(gt, (H, W))

    obs = _rendre_ggx_synthetique(n_map, pos, leds, albedo, f0, alpha, bruit_std=0.0005)
    # Force deux regions centrales/extremes en ombre totale (non observees)
    vis = np.ones((leds.shape[0], H, W), dtype=bool)
    vis[:, :8, :8] = False
    vis[:, 8:, 24:] = False
    obs_v1 = ObservationVue(
        images=obs.images,
        masque=obs.masque,
        normales=obs.normales,
        positions_3d=obs.positions_3d,
        dirs_led=obs.dirs_led,
        dirs_vue=obs.dirs_vue,
        irradiances=obs.irradiances,
        visibilite=vis,
        echelle_mm_par_px=0.5,
    )
    _, res = segmenter_depuis_observations(obs_v1, dec, regime_v1=True)
    assert res.couverture_masque == 1.0
    assert np.all(res.carte_labels >= 1)
    assert np.all(res.carte_labels <= res.k_pred)
    assert res.k_pred == 2
    assert adjusted_rand_score(gt.ravel(), res.carte_labels.ravel()) >= 0.99


def test_g_invariance_p8_permutation_et_sous_ensemble_led() -> None:
    """(g) P8 : permutation et sous-ensemble de LED arbitraire (ni 30 ni ordre fixe)."""
    dec, pos, n_map = _generer_grille_regions(2, 4, taille=8)
    H, W, _ = n_map.shape
    leds_41 = _directions_leds_dome(41, seed=7)  # volontairement != 30
    albedo = np.full((H, W, 3), 0.25, dtype=np.float64)
    f0 = np.zeros((H, W, 3), dtype=np.float64)
    alpha = np.full((H, W), 0.14, dtype=np.float64)
    f0[:, : W // 2] = 0.04
    alpha[:, : W // 2] = 0.10
    f0[:, W // 2 :] = np.array([0.85, 0.60, 0.22])
    albedo[:, W // 2 :] = 0.01

    obs_41 = _rendre_ggx_synthetique(n_map, pos, leds_41, albedo, f0, alpha, bruit_std=0.0)
    rng = np.random.default_rng(99)
    perm = rng.permutation(41)
    obs_perm = ObservationVue(
        images=obs_41.images[perm],
        masque=obs_41.masque,
        normales=obs_41.normales,
        positions_3d=obs_41.positions_3d,
        dirs_led=obs_41.dirs_led[perm],
        dirs_vue=obs_41.dirs_vue,
        irradiances=obs_41.irradiances[perm],
        echelle_mm_par_px=0.5,
    )
    sub = np.arange(0, 41, 2)  # 21 LED (different de 30 et 41)
    obs_sub = ObservationVue(
        images=obs_41.images[sub],
        masque=obs_41.masque,
        normales=obs_41.normales,
        positions_3d=obs_41.positions_3d,
        dirs_led=obs_41.dirs_led[sub],
        dirs_vue=obs_41.dirs_vue,
        irradiances=obs_41.irradiances[sub],
        echelle_mm_par_px=0.5,
    )

    desc_41, res_41 = segmenter_depuis_observations(obs_41, dec)
    desc_perm, res_perm = segmenter_depuis_observations(obs_perm, dec)
    desc_sub, res_sub = segmenter_depuis_observations(obs_sub, dec)

    # Permutation exacte : descripteurs strictement egaux
    assert np.allclose(desc_41.energie_speculaire, desc_perm.energie_speculaire, atol=1e-4)
    assert np.allclose(desc_41.rugosite_effective, desc_perm.rugosite_effective, atol=1e-4)
    assert res_41.k_pred == res_perm.k_pred == res_sub.k_pred == 2
    assert adjusted_rand_score(res_41.carte_labels.ravel(), res_sub.carte_labels.ravel()) == 1.0


def test_calibration_garde_et_cache_npz(tmp_path: Path) -> None:
    """Verifie la liste blanche de calibration et le roundtrip atomique du cache .npz."""
    with pytest.raises(PermissionError):
        verifier_scene_calibration("moka_pot")
    with pytest.raises(PermissionError):
        verifier_scene_calibration("plate")
    verifier_scene_calibration("rock")
    verifier_scene_calibration("lambertian")
    verifier_scene_calibration("specular")

    dec, pos, n_map = _generer_grille_regions(2, 2, taille=8)
    leds = _directions_leds_dome(18, seed=8)
    obs = _rendre_ggx_synthetique(
        n_map,
        pos,
        leds,
        np.full((*n_map.shape[:2], 3), 0.3),
        np.zeros((*n_map.shape[:2], 3)),
        np.full(n_map.shape[:2], 0.5),
        bruit_std=0.002,
    )
    desc = calculer_descripteurs_regions(obs, dec)
    cache_file = tmp_path / "rock_desc.npz"
    sauvegarder_cache_descripteurs(cache_file, desc)
    desc_lu = charger_cache_descripteurs(cache_file)
    assert desc_lu.n_regions == desc.n_regions
    assert np.allclose(desc_lu.energie_speculaire, desc.energie_speculaire)
    assert np.allclose(desc_lu.relief_spectral, desc.relief_spectral)

    cal = calibrer_hors_banc({"rock": (dec, desc), "lambertian": (dec, desc), "specular": (dec, desc)})
    cal_file = tmp_path / "cal.json"
    sauvegarder_calibration(cal_file, cal)
    cal_lu = charger_calibration(cal_file)
    assert cal_lu.plancher_bruit_spec == pytest.approx(cal.plancher_bruit_spec)
    assert cal_lu.tau_homogeneite == pytest.approx(cal.tau_homogeneite)


def test_micro_relief_invariant_noniso3x_et_cli_garde() -> None:
    """Verifie l'invariance noniso3x sur un objet avec micro-relief et le blocage CLI des objets fermes."""
    from spectral_physique.cli import main as cli_main

    dec, pos, _ = _generer_grille_regions(2, 4, taille=12)
    H, W = dec.masque.shape
    leds = _directions_leds_dome(24, seed=11)
    yy, xx = np.mgrid[0:H, 0:W]
    n_map = np.zeros((H, W, 3), dtype=np.float64)
    n_map[..., 0] = -np.where(xx < W // 2, 0.32 * np.cos(2.0 * np.pi * xx / 4.0), 0.0)
    n_map[..., 1] = -np.where(xx < W // 2, 0.24 * np.sin(2.0 * np.pi * yy / 4.0), 0.0)
    n_map[..., 2] = 1.0
    n_map /= np.linalg.norm(n_map, axis=-1, keepdims=True)
    # Albedos varies (rayures) pour simuler des motifs peints + recoloration forte noniso3x
    albedo = np.where((yy % 6 < 3)[..., None], np.array([0.40, 0.12, 0.10]), np.array([0.10, 0.14, 0.38]))
    obs_raw = _rendre_ggx_synthetique(n_map, pos, leds, albedo, np.zeros((H, W, 3)), np.full((H, W), 0.6), bruit_std=0.0005)
    n_macro = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float32), (H, W, 1))
    obs_orig = ObservationVue(obs_raw.images, obs_raw.masque, n_macro, obs_raw.positions_3d, obs_raw.dirs_led, obs_raw.dirs_vue, obs_raw.irradiances, echelle_mm_par_px=0.5)
    obs_rec = ObservationVue(_appliquer_recolorer_exr_v1(obs_raw.images, obs_raw.masque, "noniso3x"), obs_raw.masque, n_macro, obs_raw.positions_3d, obs_raw.dirs_led, obs_raw.dirs_vue, obs_raw.irradiances, echelle_mm_par_px=0.5)
    _, res_orig = segmenter_depuis_observations(obs_orig, dec)
    _, res_rec = segmenter_depuis_observations(obs_rec, dec)
    assert res_orig.k_pred == 2
    assert res_rec.k_pred == 2
    assert adjusted_rand_score(res_orig.carte_labels.ravel(), res_rec.carte_labels.ravel()) >= 0.99

    with pytest.raises(PermissionError):
        cli_main(["segmenter", "--scene", "martine/plate", "--sortie", "out.npy"])


def test_segmenter_scene_spec_refuse_objets_fermes() -> None:
    """Verifie le contrat `segmenter_scene_spec` aligne sur `modal_bench.py`."""
    from spectral_physique.pipeline import segmenter_scene_spec

    for ferme in ("plate", "straw_hat", "s30_test", "30042"):
        with pytest.raises(PermissionError):
            segmenter_scene_spec(
                jeu="martine",
                objet=ferme,
                tier="d8",
                pose_cible=0,
                n_vues=8,
                recoloration_exr=None,
                calibration=None,
            )


def test_integration_bout_en_bout_scene_data_v1_v8_et_exr_v1(monkeypatch: pytest.MonkeyPatch) -> None:
    """Integration complete : SceneData -> decouper_scene -> adaptateur V=8/V=1 -> descripteurs -> solveur."""
    import trimesh

    from spectral_physique import io_scene
    from spectral_physique.garde import GARDE_VERITE
    from spectral_physique.pipeline import (
        _charger_scene_data,
        extraire_decoupage_et_descripteurs_scene_data,
        segmenter_depuis_regions,
    )

    # Plaque 3D plate avec 2 materiaux (gauche: plastique mat colore, droite: metal or)
    H, W = 32, 48
    mesh = trimesh.creation.box(extents=[48.0, 32.0, 2.0])
    mesh.apply_translation([24.0, 16.0, -1.0])
    rayons = io_scene.creer_intersecteur(mesh, exiger_embreex=False)

    # 3 poses legerement decalees (teste le flux multi-vues V=3 + V=1)
    C_list = np.array([[24.0, 16.0, 80.0], [10.0, 16.0, 80.0], [38.0, 16.0, 80.0]], dtype=np.float64)
    R_list = np.stack([np.diag([1.0, -1.0, -1.0]) for _ in range(3)], axis=0)
    leds_dir = _directions_leds_dome(20, seed=21).astype(np.float64)
    # Place les LED sur un dome de rayon 400 mm devant la camera
    led_pos = leds_dir * np.array([1.0, -1.0, -1.0])[None, :] * 400.0
    led_axe = -led_pos / np.linalg.norm(led_pos, axis=1, keepdims=True)
    led_mu = np.zeros(20, dtype=np.float64)
    led_i0 = np.full(20, 400.0**2, dtype=np.float64)

    # Rendu synthetique geometrically exact par pose via les memes rayons camera que `io_scene`
    # (garantit l'alignement exact avec `R = diag(1, -1, -1)` et `io_scene.projeter_points`).
    yy, xx = np.mgrid[0:H, 0:W]
    f_cam = 80.0
    cx_cam, cy_cam = 24.0, 16.0
    n_world = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float64), (H, W, 1))
    masque_ref = (yy >= 4) & (yy < H - 4) & (xx >= 4) & (xx < W - 4)

    # Materiau defini dans l'espace 3D de la face superieure z = 0 (pour coherence multi-vues)
    def _materiau_monde(xw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        alb = np.where(
            (xw < 16.0)[..., None],
            [0.40, 0.08, 0.08],
            np.where((xw < 32.0)[..., None], [0.08, 0.10, 0.42], [0.01, 0.01, 0.01]),
        )
        f0_w = np.where((xw < 32.0)[..., None], 0.0, [0.90, 0.68, 0.22])
        a_w = np.where(xw < 32.0, 0.55, 0.16)
        return alb, f0_w, a_w

    # Verite terrain dans la pose 0 (intersection des rayons camera avec z = 0)
    d0 = np.stack([(xx - cx_cam) / f_cam, (yy - cy_cam) / f_cam, np.ones((H, W))], axis=-1) @ R_list[0].T
    t0 = (0.0 - C_list[0, 2]) / d0[..., 2]
    xw0 = C_list[0, 0] + t0 * d0[..., 0]
    gt = np.where(xw0 < 32.0, 1, 2)

    piles_brutes: dict[int, np.ndarray] = {}
    for p_idx in range(3):
        c_p = C_list[p_idx]
        r_p = R_list[p_idx]
        d_ray = np.stack([(xx - cx_cam) / f_cam, (yy - cy_cam) / f_cam, np.ones((H, W))], axis=-1) @ r_p.T
        t_hit = (0.0 - c_p[2]) / d_ray[..., 2]
        pos_w = c_p[None, None, :] + t_hit[..., None] * d_ray
        alb_p, f0_p, a_p = _materiau_monde(pos_w[..., 0])

        sources = c_p[None, :] + led_pos @ r_p.T
        img_p = np.zeros((20, H, W, 3), dtype=np.float64)
        v_dir = c_p[None, None, :] - pos_w
        v_dir /= np.linalg.norm(v_dir, axis=-1, keepdims=True)
        nv = np.clip(np.sum(n_world * v_dir, axis=-1), 1e-4, 1.0)
        for l_idx in range(20):
            lv = sources[l_idx][None, None, :] - pos_w
            d = np.linalg.norm(lv, axis=-1)
            ld = lv / np.maximum(d[..., None], 1e-12)
            E_l = led_i0[l_idx] / np.maximum(d * d, 1e-12)
            nl = np.clip(np.sum(n_world * ld, axis=-1), 0.0, 1.0)
            h = ld + v_dir
            h /= np.maximum(np.linalg.norm(h, axis=-1, keepdims=True), 1e-12)
            cth = np.clip(np.sum(n_world * h, axis=-1), 0.0, 1.0)
            ctd = np.clip(np.sum(ld * h, axis=-1), 0.0, 1.0)
            diff = alb_p * (E_l * nl)[..., None]
            a2 = a_p * a_p
            denom = cth * cth * (a2 - 1.0) + 1.0
            ndf = a2 / (np.pi * np.maximum(denom * denom, 1e-12))
            nl_c = np.maximum(nl, 1e-4)
            g1_l = (2.0 * nl_c) / (nl_c + np.sqrt(a2 + (1.0 - a2) * nl_c * nl_c))
            g1_v = (2.0 * nv) / (nv + np.sqrt(a2 + (1.0 - a2) * nv * nv))
            lobe = E_l * ndf * g1_l * g1_v / (4.0 * np.maximum(nv, 0.08))
            fres = f0_p + (1.0 - f0_p) * ((1.0 - ctd) ** 5)[..., None]
            img_p[l_idx] = diff + fres * lobe[..., None]
        piles_brutes[p_idx] = img_p.astype(np.float32)

    class _MockScene(io_scene.SceneData):
        def masque(self, pose: int) -> np.ndarray:
            return masque_ref.copy()

        def image(self, pose: int, led: int) -> np.ndarray:
            return piles_brutes[int(pose)][int(led)].copy()

        def noire(self, pose: int) -> np.ndarray:
            return np.zeros((H, W, 3), dtype=np.float32)

    scene = _MockScene(
        jeu="synthetic",
        objet="mock_integ",
        tier="d8",
        dossier=Path("."),
        R=R_list,
        C=C_list,
        f=f_cam,
        cx=cx_cam,
        cy=cy_cam,
        largeur=W,
        hauteur=H,
        led_pos=led_pos,
        led_axe=led_axe,
        led_mu=led_mu,
        led_i0=led_i0,
        exclues=np.zeros((3, 20), dtype=bool),
        poses_disponibles=(0, 1, 2),
        maillage=mesh,
        rayons=rayons,
    )

    GARDE_VERITE.reset()
    with GARDE_VERITE:
        dec_mv, desc_mv, poses_u = extraire_decoupage_et_descripteurs_scene_data(
            scene, pose_cible=0, n_vues=3, verifier_ombres=False
        )
        res_mv = segmenter_depuis_regions(dec_mv, desc_mv, regime_v1=False)
        dec_v1, desc_v1, poses_v1 = extraire_decoupage_et_descripteurs_scene_data(
            scene, pose_cible=0, n_vues=1, verifier_ombres=False
        )
        res_v1 = segmenter_depuis_regions(dec_v1, desc_v1, regime_v1=True)
        # Controle exr_v1 (noniso3x) sur les EXR bruts
        dec_exr, desc_exr, _ = extraire_decoupage_et_descripteurs_scene_data(
            scene, pose_cible=0, n_vues=3, mode_exr_v1="noniso3x", verifier_ombres=False
        )
        res_exr = segmenter_depuis_regions(dec_exr, desc_exr, regime_v1=False)
    assert GARDE_VERITE.verite_open_count == 0
    assert poses_u[0] == 0 and len(poses_u) == 3
    assert poses_v1 == [0]
    assert res_mv.couverture_masque == 1.0
    assert res_v1.couverture_masque == 1.0
    assert res_mv.k_pred == 2
    assert res_v1.k_pred == 2
    assert res_exr.k_pred == 2
    ari_mv = adjusted_rand_score(gt[masque_ref], res_mv.carte_labels[masque_ref])
    ari_exr = adjusted_rand_score(gt[masque_ref], res_exr.carte_labels[masque_ref])
    assert ari_mv >= 0.98
    assert abs(ari_exr - ari_mv) <= 0.015

    # Verifie aussi le routage des spheres de calibration depuis `jeu="martine"`
    appels: list[tuple[str, str, int]] = []

    def _fake_sphere(cas: str, *, facteur_reduction: int = 4, root: Path | None = None, **kwargs: object) -> str:
        appels.append(("sphere", cas, facteur_reduction))
        return "ok"

    monkeypatch.setattr(io_scene, "charger_sphere_calibration", _fake_sphere)
    assert _charger_scene_data("martine", "sphere_lambertian", "d4") == "ok"
    assert _charger_scene_data("martine", "sphere_specular", "d4") == "ok"
    assert appels == [("sphere", "lambertian", 4), ("sphere", "specular", 4)]


def test_performance_grand_graphe_et_calibration_robuste_e001() -> None:
    """Test de non-regression E001 : R=3000 regions / ~6000 aretes en < 3s + calibration non saturee."""
    import time
    from spectral_physique.types import DescripteursRegions

    rng = np.random.default_rng(2026)
    dec, _, _ = _generer_grille_regions(50, 60, taille=1)
    R = dec.n_regions
    assert R == 3000

    # Deux materiaux bien separes avec bruit modere
    est_mat2 = (np.arange(R) % 60) >= 30
    prof = np.zeros((R, 9), dtype=np.float32)
    prof[~est_mat2, 4] = 1.0
    prof[est_mat2, 2] = 1.0
    f0 = np.where(est_mat2, 0.72, 0.0) + rng.normal(0.0, 0.01, R)
    f0 = np.clip(f0, 0.0, 1.0).astype(np.float32)
    alpha = np.where(est_mat2, 0.14, 0.55).astype(np.float32)
    chroma = np.where(est_mat2[:, None], [0.50, 0.38, 0.12], [1 / 3, 1 / 3, 1 / 3]).astype(np.float32)
    metal = np.where(est_mat2, 0.90, 0.0).astype(np.float32)
    desc = DescripteursRegions(
        n_regions=R,
        profil_speculaire=prof,
        energie_speculaire=f0,
        rugosite_effective=alpha,
        chroma_speculaire=chroma,
        score_metallique=metal,
        relief_spectral=np.zeros((R, 7), dtype=np.float32),
        energie_relief=np.zeros(R, dtype=np.float32),
        observabilite=np.full(R, 0.85, dtype=np.float32),
        score_cavite=np.zeros(R, dtype=np.float32),
        diagnostics={"chroma_conf": np.where(est_mat2, 0.9, 0.0).astype(np.float32)},
    )

    t0 = time.perf_counter()
    res = resoudre_segmentation(dec, desc, ConfigSolveur())
    dt = time.perf_counter() - t0
    assert dt < 3.0, f"Solveur trop lent sur R=3000 : {dt:.2f}s"
    assert res.k_pred == 2
    assert res.couverture_masque == 1.0

    # Calibration robuste type E001 : une sphere speculaire avec bordure bruitee ne doit pas saturer les plafonds
    d_lamb = DescripteursRegions(
        n_regions=R,
        profil_speculaire=np.zeros((R, 9), dtype=np.float32),
        energie_speculaire=np.zeros(R, dtype=np.float32),
        rugosite_effective=np.full(R, 0.65, dtype=np.float32),
        chroma_speculaire=np.full((R, 3), 1 / 3, dtype=np.float32),
        score_metallique=np.zeros(R, dtype=np.float32),
        relief_spectral=np.full((R, 7), 0.5, dtype=np.float32),  # normalise, NE DOIT PAS polluer plancher_bandes_relief
        energie_relief=np.full(R, 0.01, dtype=np.float32),
        observabilite=np.full(R, 0.85, dtype=np.float32),
        score_cavite=np.zeros(R, dtype=np.float32),
        diagnostics={"spec_resid_rms": np.full(R, 0.002, dtype=np.float32)},
    )
    d_spec = DescripteursRegions(
        n_regions=R,
        profil_speculaire=prof.copy(),
        energie_speculaire=np.where((np.arange(R) % 60) < 5, 0.80, 0.04).astype(np.float32),
        rugosite_effective=np.full(R, 0.14, dtype=np.float32),
        chroma_speculaire=np.full((R, 3), 1 / 3, dtype=np.float32),
        score_metallique=np.full(R, 0.9, dtype=np.float32),
        relief_spectral=np.full((R, 7), 0.4, dtype=np.float32),
        energie_relief=np.full(R, 0.005, dtype=np.float32),
        observabilite=np.where((np.arange(R) % 60) < 5, 0.20, 0.85).astype(np.float32),
        score_cavite=np.where((np.arange(R) % 60) < 5, 0.70, 0.10).astype(np.float32),
        diagnostics={"chroma_conf": np.full(R, 0.9, dtype=np.float32)},
    )
    cal = calibrer_hors_banc({"rock": (dec, d_lamb), "sphere_lambertian": (dec, d_lamb), "sphere_specular": (dec, d_spec)})
    assert cal.plancher_bandes_relief == (0.0, 0.0, 0.0, 0.0)
    assert cal.tau_fusion < 0.42
    assert cal.tau_homogeneite < 0.30
    assert cal.sigma_floor < 0.12




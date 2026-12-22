"""Tests unitaires pour io_scene (embreex, exr_v1, P8) et decoupage invariant exr_v1."""

from __future__ import annotations

import numpy as np
import pytest
from sklearn.metrics import adjusted_rand_score
import trimesh

from spectral_physique.decoupage import calculer_features_invariantes_exr_v1, decouper_superpixels
from spectral_physique.io_scene import (
    MODES_EXR_V1,
    SceneData,
    appliquer_exr_v1,
    creer_intersecteur,
    lancer_pixels_pose,
    mesures_pose_depuis_pile,
    normales_faces_blocs,
)
from spectral_physique.types import ConfigDecoupage


def _generer_scene_synthetique_plan(
    *,
    h: int = 48,
    w: int = 48,
    n_leds: int = 16,
    graine: int = 0,
    decalage_azimut_deg: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Plan synthetique a 3 couleurs croisees avec 2 materiaux (mat vs brillant avec micro-relief)."""
    rng = np.random.default_rng(graine)
    yy, xx = np.mgrid[0:h, 0:w]
    masque = (yy >= 4) & (yy < h - 4) & (xx >= 4) & (xx < w - 4)
    hit_y, hit_x = np.nonzero(masque)
    n_pts = len(hit_y)

    # Geometrie : plan a z = 0, pas 0.5 mm/px
    pts = np.column_stack([(hit_x - w / 2.0) * 0.5, (hit_y - h / 2.0) * 0.5, np.zeros(n_pts)]).astype(np.float32)
    normales = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (n_pts, 1))

    # Couleurs diffuses (3 bandes verticales : rouge, bleu, vert) -> ne doivent PAS guider le decoupage
    albedo = np.zeros((n_pts, 3), dtype=np.float64)
    c1 = hit_x < w // 3
    c2 = (hit_x >= w // 3) & (hit_x < (2 * w) // 3)
    c3 = ~c1 & ~c2
    albedo[c1] = [0.65, 0.12, 0.10]
    albedo[c2] = [0.10, 0.18, 0.68]
    albedo[c3] = [0.14, 0.58, 0.16]

    # Materiaux (2 moities horizontales : haut = lambertien mat, bas = brillant dielectrique)
    brillant = hit_y >= (h // 2)

    # Dispositif de LED arbitraire (P8)
    angles = np.linspace(0.0, 2.0 * np.pi, n_leds, endpoint=False) + np.radians(decalage_azimut_deg)
    anneaux = np.where(np.arange(n_leds) % 2 == 0, 20.0, 40.0)
    el = np.radians(anneaux)
    l_base = np.stack([np.sin(el) * np.cos(angles), np.sin(el) * np.sin(angles), np.cos(el)], axis=1)
    l_dirs = np.broadcast_to(l_base[None, :, :], (n_pts, n_leds, 3)).astype(np.float32).copy()

    # Perturbation de normale micro-relief uniquement sur une sous-bande? Non : garder propre pour test exr_v1
    v_dir = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    h_vec = l_dirs.astype(np.float64) + v_dir[None, None, :]
    h_vec /= np.linalg.norm(h_vec, axis=-1, keepdims=True)
    nh = np.clip((h_vec * normales[:, None, :].astype(np.float64)).sum(axis=-1), 0.0, 1.0)
    nl = np.clip((l_dirs.astype(np.float64) * normales[:, None, :].astype(np.float64)).sum(axis=-1), 0.0, 1.0)
    theta_h = np.degrees(np.arccos(nh)).astype(np.float32)

    E = np.broadcast_to((1.0 + 0.05 * rng.uniform(-1.0, 1.0, n_leds))[None, :], (n_pts, n_leds)).astype(np.float32).copy()
    # Composante diffuse + lobe speculaire achromatique sur la moitie brillante
    diff = albedo[:, None, :] * (E * nl)[:, :, None]
    spec = np.where(brillant[:, None], 0.14 * np.exp(-0.5 * (theta_h / 10.0) ** 2), 0.0)[:, :, None]
    rvb = (diff + spec).astype(np.float32)
    drapeaux = np.zeros((n_pts, n_leds), dtype=np.uint8)
    return pts, normales, hit_y.astype(np.int32), hit_x.astype(np.int32), masque, rvb, E, nl.astype(np.float32), theta_h, drapeaux, l_dirs


def _appliquer_exr_v1_via_image(rvb: np.ndarray, hit_y: np.ndarray, hit_x: np.ndarray, masque: np.ndarray, mode: str) -> np.ndarray:
    h, w = masque.shape
    m_leds = rvb.shape[1]
    pile = np.zeros((m_leds, h, w, 3), dtype=np.float32)
    pile[:, hit_y, hit_x, :] = rvb.transpose(1, 0, 2)
    pile_recol = appliquer_exr_v1(pile, masque, mode, graine=2026)
    return pile_recol[:, hit_y, hit_x, :].transpose(1, 0, 2)


@pytest.mark.parametrize("mode", MODES_EXR_V1)
def test_invariance_exr_v1_superpixels(mode: str) -> None:
    pts, nrm, hy, hx, masque, rvb, E, nl, th, drap, l_dirs = _generer_scene_synthetique_plan(n_leds=16, graine=7)
    cfg = ConfigDecoupage(taille_region_mm=5.0, poids_photometrie=3.0, poids_relief=1.0, poids_normale=1.0, poids_spatial=0.2)

    res_orig = decouper_superpixels(pts, nrm, hy, hx, masque, rvb, E, nl, th, drap, l_dirs=l_dirs, pas_mm=0.5, config=cfg)
    rvb_recol = _appliquer_exr_v1_via_image(rvb, hy, hx, masque, mode)
    res_recol = decouper_superpixels(pts, nrm, hy, hx, masque, rvb_recol, E, nl, th, drap, l_dirs=l_dirs, pas_mm=0.5, config=cfg)

    f0, r0, _, _ = calculer_features_invariantes_exr_v1(rvb, E, nl, th, drap, nrm, hy, hx, masque.shape, l_dirs=l_dirs)
    f1, r1, _, _ = calculer_features_invariantes_exr_v1(rvb_recol, E, nl, th, drap, nrm, hy, hx, masque.shape, l_dirs=l_dirs)
    if mode == "iso":
        assert float(np.max(np.abs(f0 - f1))) < 1e-5
    else:
        # Sur les pixels mats purs, la soustraction diffuse est exacte a 1e-6 pres
        matte = hy < (masque.shape[0] // 2)
        assert float(np.max(np.abs(f0[matte] - f1[matte]))) < 1e-5
        assert float(np.max(np.abs(f0 - f1))) < 0.05

    assert res_orig.n_regions >= 2
    assert (res_orig.labels_regions[masque] >= 0).all()
    assert (res_recol.labels_regions[masque] >= 0).all()
    ari = adjusted_rand_score(res_orig.labels_regions[masque], res_recol.labels_regions[masque])
    if mode == "iso":
        assert ari >= 0.999
    else:
        assert ari >= 0.95


@pytest.mark.parametrize("mode", MODES_EXR_V1)
def test_invariance_exr_v1_pics_speculaires_ecretes(mode: str) -> None:
    """Meme avec des pics speculaires tres forts (w_m = 1.25 ecrete par exr_v1), le decoupage reste stable."""
    pts, nrm, hy, hx, masque, rvb, E, nl, th, drap, l_dirs = _generer_scene_synthetique_plan(n_leds=16, graine=11)
    # Amplifier le lobe speculaire etroit pour depasser largement 1.25 * med
    brillant = hy >= (masque.shape[0] // 2)
    pic = np.where(brillant[:, None], 0.45 * np.exp(-0.5 * (th / 6.0) ** 2), 0.0)[:, :, None]
    rvb_pic = np.clip(rvb + pic, 0.0, 0.90).astype(np.float32)
    cfg = ConfigDecoupage(taille_region_mm=5.0, poids_photometrie=3.0, poids_relief=1.0, poids_normale=1.0, poids_spatial=0.2)

    res_orig = decouper_superpixels(pts, nrm, hy, hx, masque, rvb_pic, E, nl, th, drap, l_dirs=l_dirs, pas_mm=0.5, config=cfg)
    rvb_recol = _appliquer_exr_v1_via_image(rvb_pic, hy, hx, masque, mode)
    res_recol = decouper_superpixels(pts, nrm, hy, hx, masque, rvb_recol, E, nl, th, drap, l_dirs=l_dirs, pas_mm=0.5, config=cfg)

    ari = adjusted_rand_score(res_orig.labels_regions[masque], res_recol.labels_regions[masque])
    assert ari >= 0.85
    # La frontiere vraie (mat vs brillant) reste parfaitement separee sous exr_v1
    gt_2d = (np.arange(masque.shape[0])[:, None] >= (masque.shape[0] // 2)).repeat(masque.shape[1], axis=1)
    lbl = res_recol.labels_regions
    for r in range(res_recol.n_regions):
        sub_gt = gt_2d[lbl == r]
        if len(sub_gt) > 0:
            purete = max(float(sub_gt.mean()), float(1.0 - sub_gt.mean()))
            assert purete >= 0.98


def test_invariance_p8_permutation_et_sous_ensemble_leds() -> None:
    pts, nrm, hy, hx, masque, rvb, E, nl, th, drap, l_dirs = _generer_scene_synthetique_plan(n_leds=24, graine=3)
    cfg = ConfigDecoupage(taille_region_mm=5.0, poids_photometrie=3.0, poids_spatial=0.25)

    res_ref = decouper_superpixels(pts, nrm, hy, hx, masque, rvb, E, nl, th, drap, l_dirs=l_dirs, pas_mm=0.5, config=cfg)
    perm = np.random.default_rng(123).permutation(24)
    res_perm = decouper_superpixels(
        pts, nrm, hy, hx, masque, rvb[:, perm], E[:, perm], nl[:, perm], th[:, perm], drap[:, perm],
        l_dirs=l_dirs[:, perm], pas_mm=0.5, config=cfg,
    )
    ari_perm = adjusted_rand_score(res_ref.labels_regions[masque], res_perm.labels_regions[masque])
    assert ari_perm >= 0.999

    # Sous-ensemble stratifie de 12 LED couvrant les deux anneaux (aucune hypothese sur 30 LED)
    sub = np.sort(np.r_[0:24:4, 1:24:4])
    res_sub = decouper_superpixels(
        pts, nrm, hy, hx, masque, rvb[:, sub], E[:, sub], nl[:, sub], th[:, sub], drap[:, sub],
        l_dirs=l_dirs[:, sub], pas_mm=0.5, config=cfg,
    )
    ari_sub = adjusted_rand_score(res_ref.labels_regions[masque], res_sub.labels_regions[masque])
    assert ari_sub >= 0.90
    assert res_sub.diagnostics["n_leds"] == 12


def test_scores_frontiere_ignores_couleur_pure() -> None:
    """Deux couleurs differentes d'un meme materiau lambertien ont un contraste de frontiere quasi nul."""
    pts, nrm, hy, hx, masque, rvb, E, nl, th, drap, l_dirs = _generer_scene_synthetique_plan(n_leds=16, graine=1)
    # Rendre tout lambertien (aucun reflet) : seules les 3 bandes de couleur changent
    rvb_pur = (E * nl)[:, :, None] * np.where(
        (hx < 16)[:, None, None],
        np.array([0.8, 0.1, 0.1]),
        np.where((hx < 32)[:, None, None], np.array([0.1, 0.2, 0.8]), np.array([0.1, 0.7, 0.2])),
    )
    cfg = ConfigDecoupage(taille_region_mm=4.0, poids_photometrie=3.0, poids_relief=1.0, poids_normale=1.0)
    res = decouper_superpixels(pts, nrm, hy, hx, masque, rvb_pur.astype(np.float32), E, nl, th, drap, l_dirs=l_dirs, pas_mm=0.5, config=cfg)
    assert res.diagnostics["uses_albedo"] is False
    if len(res.scores_frontiere) > 0:
        assert float(np.max(res.scores_frontiere)) < 1e-3


def test_maillage_synthetique_embreex_et_couverture_masque(tmp_path) -> None:
    """Verifie lancer_pixels_pose, normales_faces_blocs, mesures_pose et couverture 100 % du masque."""
    mesh = trimesh.creation.icosphere(subdivisions=3, radius=20.0)
    rayons = creer_intersecteur(mesh)
    n_check = normales_faces_blocs(mesh, np.arange(min(50, len(mesh.faces))))
    assert n_check.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(n_check, axis=1), 1.0, atol=1e-4)

    # Camera regardant l'origine depuis z = +100 mm
    h, w = 48, 48
    R = np.diag([1.0, -1.0, -1.0])[None, :, :]
    C = np.array([[0.0, 0.0, 100.0]], dtype=np.float64)
    n_leds = 10
    ang = np.linspace(0.0, 2.0 * np.pi, n_leds, endpoint=False)
    led_pos = np.column_stack([200.0 * np.cos(ang), 200.0 * np.sin(ang), np.full(n_leds, 50.0)])
    led_axe = -led_pos / np.linalg.norm(led_pos, axis=1, keepdims=True)
    led_mu = np.zeros(n_leds)
    led_i0 = np.ones(n_leds) * 1e5

    scene = SceneData(
        jeu="test",
        objet="sphere_test",
        tier="d8",
        dossier=tmp_path,
        R=R,
        C=C,
        f=80.0,
        cx=w / 2.0,
        cy=h / 2.0,
        largeur=w,
        hauteur=h,
        led_pos=led_pos,
        led_axe=led_axe,
        led_mu=led_mu,
        led_i0=led_i0,
        exclues=np.zeros((1, n_leds), dtype=bool),
        poses_disponibles=(0,),
        maillage=mesh,
        rayons=rayons,
    )
    # Creer un masque volontairement un peu plus large que la silhouette (simule un trou de maillage)
    yy, xx = np.mgrid[0:h, 0:w]
    masque = ((yy - h / 2.0) ** 2 + (xx - w / 2.0) ** 2) <= 18.0 ** 2
    from PIL import Image

    (tmp_path / "masks").mkdir(parents=True, exist_ok=True)
    Image.fromarray((masque.astype(np.uint8) * 255)).save(tmp_path / "masks" / "pose_00.png")

    geom = lancer_pixels_pose(scene, pose=0)
    assert len(geom["points"]) > 100
    assert geom["points"].dtype == np.float32
    assert geom["normales"].dtype == np.float32

    pile = np.full((n_leds, h, w, 3), 0.1, dtype=np.float32)
    idx, tab = mesures_pose_depuis_pile(
        scene, 0, geom["points"], geom["normales"], geom["normales"], pile, visible=np.ones(len(geom["points"]), dtype=bool)
    )
    assert len(idx) == len(geom["points"])
    res = decouper_superpixels(
        geom["points"],
        geom["normales"],
        geom["hit_y"],
        geom["hit_x"],
        geom["masque"],
        tab["rvb"],
        tab["E"],
        tab["nl"],
        tab["theta_h"],
        tab["drapeaux"],
        l_dirs=tab["l"],
        pas_mm=geom["pas_mm"],
        config=ConfigDecoupage(taille_region_mm=6.0, min_pixels_region=4),
    )
    # Couverture 100 % du masque meme avec des pixels de masque hors silhouette du maillage
    assert (res.labels_regions[masque] >= 0).all()
    assert (res.labels_regions[~masque] == -1).all()
    assert int(res.aires_px.sum()) == int(masque.sum())
    assert res.diagnostics["n_pixels_combles"] > 0
    assert res.aretes.shape[1] == 2
    assert np.all(res.aretes[:, 0] < res.aretes[:, 1])

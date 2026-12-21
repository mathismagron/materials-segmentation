"""Tests unitaires et d'invariance physique pour `Coarsened-SurfNBRDF`."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import torch
import trimesh

from surf_nbrdf.biharmonic import (
    appliquer_laplacien_affine,
    construire_voisinage_biharmonique,
    energie_biharmonique,
)
from surf_nbrdf.brdf import MultiLobeSurfNBRDF, precalculer_geometrie_gpu
from surf_nbrdf.calibration import generer_coupon_nul_analytique
from surf_nbrdf.garde import GARDE_VERITE, verifier_scene_autorisee
from surf_nbrdf.raycast import MeshRaycaster, ombre_plateau
from surf_nbrdf.solver import ConfigSolveur, resoudre_objet


def test_garde_bloque_verite_et_scenes_fermees(tmp_path: Path) -> None:
    # Objets fermes interdits meme hors bloc `with GARDE_VERITE`
    for interdit in ("plate", "straw_hat", "s30_test", "scene_30001", "seed_30999"):
        with pytest.raises(RuntimeError):
            verifier_scene_autorisee(interdit)

    # Chemins verite/ bloques dans le contexte GARDE_VERITE (y compris np.load et open)
    ver_dir = tmp_path / "obj" / "verite" / "pose_00"
    ver_dir.mkdir(parents=True)
    f_txt = ver_dir / "materiaux.json"
    f_txt.write_text("{}", encoding="utf-8")
    f_npy = ver_dir / "materiau_pcd.npy"
    np.save(f_npy, np.zeros(4, dtype=np.int32))

    with pytest.raises(RuntimeError):
        with GARDE_VERITE:
            with pytest.raises(RuntimeError):
                open(f_txt, "r", encoding="utf-8")
            with pytest.raises(RuntimeError):
                np.load(f_npy)
    assert GARDE_VERITE.verite_open_count >= 2

    # Aucune ouverture parasite quand aucun chemin verite/ n'est touche
    safe_file = tmp_path / "ok.txt"
    safe_file.write_text("ok", encoding="utf-8")
    with GARDE_VERITE:
        assert safe_file.read_text(encoding="utf-8") == "ok"
        assert GARDE_VERITE.verite_open_count == 0


def test_biharmonique_noyau_affine_exact_et_saut() -> None:
    # Grille plane 20 x 20 de pas 1,5 mm
    n = 20
    xs, ys = np.meshgrid(np.arange(n) * 1.5, np.arange(n) * 1.5)
    pts = np.stack([xs.ravel(), ys.ravel(), np.zeros(n * n)], axis=1)
    nrm = np.tile(np.array([[0.0, 0.0, 1.0]]), (n * n, 1))
    edges = []
    for j in range(n):
        for i in range(n):
            u = j * n + i
            if i + 1 < n:
                edges.append((u, u + 1))
            if j + 1 < n:
                edges.append((u, u + n))
    aretes = np.asarray(edges, dtype=np.int32)
    longs = np.ones(len(aretes), dtype=np.float32)

    bih = construire_voisinage_biharmonique(pts, nrm, aretes, longs, max_voisins=12)
    nbr_idx = torch.from_numpy(bih["nbr_idx"])
    nbr_w = torch.from_numpy(bih["nbr_w"])
    nbr_dx = torch.from_numpy(bih["nbr_dx"])
    nbr_valid = torch.from_numpy(bih["nbr_valid"])
    areas = torch.full((n * n,), 1.5 * 1.5, dtype=torch.float32)

    # 1. Rampe affine exacte jusqu'aux bords : L_aff(a + gx*x + gy*y) == 0 a la precision fp32!
    u_ramp = torch.from_numpy((0.7 + 0.13 * pts[:, 0] - 0.08 * pts[:, 1]).astype(np.float32))
    lu_ramp, _ = appliquer_laplacien_affine(u_ramp, nbr_idx, nbr_w, nbr_dx, nbr_valid)
    assert float(lu_ramp.abs().max().item()) < 1e-5

    # 2. Veine douce (periode 24 mm, amplitude 0.6) vs marche franche (amplitude 2.14 sur 1 pas)
    u_vein = torch.from_numpy((0.6 * np.sin(2.0 * math.pi * pts[:, 0] / 24.0)).astype(np.float32))
    u_step = torch.from_numpy(np.where(pts[:, 0] >= 15.0, 1.07, -1.07).astype(np.float32))
    e_vein, _ = energie_biharmonique(u_vein, areas, nbr_idx, nbr_w, nbr_dx, nbr_valid)
    e_step, _ = energie_biharmonique(u_step, areas, nbr_idx, nbr_w, nbr_dx, nbr_valid)
    assert float(e_step.item()) > 20.0 * float(e_vein.item())


def test_varpro_invariance_algebrique_recoloration() -> None:
    """Verifier que changer arbitrairement l'albedo diffus laisse la NLL VarPro dielectrique invariante (P1)."""
    coupon = generer_coupon_nul_analytique(mode="pierre_on", n_grid=16, n_vues=4, n_leds=16, seed=7)
    # Remplacer I_cal par une synthese sans bruit exacte pour verifier l'invariance a 1e-5
    r, t = coupon["nl"].shape
    nl = coupon["nl"]
    nv = coupon["nv"]
    cos_th = coupon["cos_th"]
    cos_td = coupon["cos_td"]
    E = coupon["E"]
    alpha = 0.25**2
    a2 = alpha * alpha
    D = a2 / np.maximum(math.pi * ((cos_th * cos_th) * (a2 - 1.0) + 1.0) ** 2, 1e-9)
    g1 = lambda c: 2.0 / (1.0 + np.sqrt(1.0 + a2 * (1.0 - c * c) / np.maximum(c * c, 1e-6)))
    spec = (0.04 + 0.96 * (1.0 - cos_td) ** 5) * D * g1(nl) * g1(nv) / np.maximum(4.0 * nv, 0.2)

    rng = np.random.default_rng(42)
    alb1 = rng.uniform(0.1, 0.8, size=(r, 3)).astype(np.float32)
    alb2 = rng.uniform(0.1, 0.8, size=(r, 3)).astype(np.float32)  # recoloration totalement arbitraire !
    c_led = np.array([3.5, 3.0, 2.5], dtype=np.float32)

    c1 = dict(coupon)
    c2 = dict(coupon)
    c1["I_cal"] = (E[:, :, None] * c_led[None, None, :] * (alb1[:, None, :] / math.pi * nl[:, :, None] + spec[:, :, None])).astype(np.float32)
    c2["I_cal"] = (E[:, :, None] * c_led[None, None, :] * (alb2[:, None, :] / math.pi * nl[:, :, None] + spec[:, :, None])).astype(np.float32)

    dev = torch.device("cpu")
    g1_t = precalculer_geometrie_gpu(c1, dev)
    g2_t = precalculer_geometrie_gpu(c2, dev)

    mod = MultiLobeSurfNBRDF(n_surfels=r, n_diel=2, n_met=0, c_illum_init=torch.from_numpy(c_led), use_mlp=False, use_relief=False)
    with torch.no_grad():
        mod.eta.data.fill_(math.log(alpha))
        mod.f0_diel_raw.data.fill_(math.log((0.04 - 0.015) / (0.095 - (0.04 - 0.015))))
        mod.sigma_on_raw.data.fill_(-20.0)
        mod.c_fresnel_raw.data.fill_(-20.0)
        mod.w2_raw.data.fill_(-20.0)
        mod.w_sheen_raw.data.fill_(-20.0)
        sig = torch.tensor(0.05)
        nll1, _, _ = mod.compute_slot_nll(g1_t["y_obs"], g1_t["w_geom"], g1_t["fit_obs"], g1_t["sat_mask"], g1_t["sat_floor"], g1_t, sig, use_u=False)
        nll2, _, _ = mod.compute_slot_nll(g2_t["y_obs"], g2_t["w_geom"], g2_t["fit_obs"], g2_t["sat_mask"], g2_t["sat_floor"], g2_t, sig, use_u=False)

    assert float((nll1 - nll2).abs().max().item()) < 1e-4


def test_raycaster_pytorch_fallback_et_plateau() -> None:
    mesh = trimesh.creation.icosphere(subdivisions=2, radius=30.0)
    rc_gpu = MeshRaycaster(mesh, backend="cpu")
    origins = np.array([[0.0, 0.0, 100.0], [100.0, 100.0, 100.0]], dtype=np.float64)
    dirs = np.array([[0.0, 0.0, -1.0], [0.0, 0.0, -1.0]], dtype=np.float64)
    hit, t_hit, _ = rc_gpu.first_hit(origins, dirs)
    assert bool(hit[0]) is True
    assert abs(float(t_hit[0]) - 70.0) < 1.5
    assert bool(hit[1]) is False

    # Test occlusion plateau tournant
    u_up = np.array([0.0, 0.0, 1.0])
    occ = ombre_plateau(
        points=np.array([[0.0, 0.0, 10.0], [0.0, 0.0, 10.0]]),
        directions=np.array([[0.0, 0.0, -1.0], [0.0, 0.0, 1.0]]),
        distances=np.array([500.0, 500.0]),
        u_up=u_up,
        z_floor=0.0,
        obj_center=np.zeros(3),
    )
    assert bool(occ[0]) is True
    assert bool(occ[1]) is False


def test_solveur_separe_saut_et_garde_veine_k1() -> None:
    """Verifier en bout en bout que le solveur separe une marche franche (K=2) et garde une veine douce (K=1)."""
    # 1. Coupon nul a veines douces (K_true = 1)
    vein = generer_coupon_nul_analytique(mode="veines_lisses", n_grid=20, n_vues=5, n_leds=20, seed=11)
    cfg = ConfigSolveur(steps_stage1=140, steps_polish=60, delta_glob=0.03, delta_loc=0.15, use_mlp=False)
    res_v = resoudre_objet(vein, cfg=cfg, c_illum_prior=np.array([4.0, 3.5, 3.0], dtype=np.float32), device="cpu")
    assert res_v["k_pred"] == 1

    # 2. Marche franche brillante (0.10) vs mate (0.75) meme couleur (K_true = 2)
    step_c = dict(vein)
    r, t = step_c["nl"].shape
    x_p = step_c["centres_3d"][:, 0]
    gt_half = (x_p >= 0.0).astype(np.int32)
    alpha = np.where(gt_half == 1, 0.10**2, 0.75**2).astype(np.float32)[:, None]
    a2 = alpha * alpha
    ct = step_c["cos_th"]
    ctd = step_c["cos_td"]
    nl = step_c["nl"]
    nv = step_c["nv"]
    E = step_c["E"]
    D = a2 / np.maximum(math.pi * ((ct * ct) * (a2 - 1.0) + 1.0) ** 2, 1e-9)
    g1 = lambda c: 2.0 / (1.0 + np.sqrt(1.0 + a2 * (1.0 - c * c) / np.maximum(c * c, 1e-6)))
    spec = (0.04 + 0.96 * (1.0 - ctd) ** 5) * D * g1(nl) * g1(nv) / np.maximum(4.0 * nv, 0.2)
    c_led = np.array([4.0, 3.5, 3.0], dtype=np.float32)
    alb = np.full((r, 3), 0.45, dtype=np.float32)  # strictement meme couleur des deux cotes !
    rng = np.random.default_rng(19)
    I_c = E[:, :, None] * c_led[None, None, :] * (alb[:, None, :] / math.pi * nl[:, :, None] + spec[:, :, None])
    I_c += rng.normal(0.0, np.sqrt(5e-9 + 1.5e-5 * np.maximum(I_c, 0.0))).astype(np.float32)
    step_c["I_cal"] = np.where(step_c["valid"][:, :, None], I_c, 0.0)

    res_s = resoudre_objet(step_c, cfg=cfg, c_illum_prior=c_led, device="cpu")
    assert res_s["k_pred"] == 2
    from donnees.evaluation import ari
    assert ari(res_s["labels_surfels"], gt_half) > 0.85

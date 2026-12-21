"""Tests unitaires pour `hybride_unifie` (garde, P1, bande aveugle Dirichlet, Q14 multi-LED, P8 multi-rig, Q16)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from hybride_unifie.diffusion import (
    ConfigDiffusion,
    _construire_laplacien_conductance,
    _diffuser_harmonique_dirichlet,
    _distance_chroma_q14,
    _projeter_carte_q16,
    extraire_stats_angulaires,
    resoudre_diffusion_certifiee,
)
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee


def _synthetiser_grille(
    n_grid: int = 18,
    n_vues: int = 1,
    n_leds: int = 24,
    mode: str = "saut_aveugle",
    recol_perm: tuple[int, int, int] | None = None,
    rig_type: str = "dome",
    seed: int = 7,
) -> dict:
    rng = np.random.default_rng(seed)
    xs, ys = np.meshgrid(np.arange(n_grid), np.arange(n_grid), indexing="ij")
    xs = xs.ravel()
    ys = ys.ravel()
    r = n_grid * n_grid
    x_p = (xs - 0.5 * (n_grid - 1)) * 4.0
    y_p = (ys - 0.5 * (n_grid - 1)) * 4.0
    rad = 90.0
    z_p = np.sqrt(np.maximum(rad * rad - x_p * x_p - y_p * y_p, 100.0))
    centres = np.stack([x_p, y_p, z_p], axis=1).astype(np.float32)
    nrm = centres / np.linalg.norm(centres, axis=1, keepdims=True)
    id_map = np.arange(r, dtype=np.int32).reshape(n_grid, n_grid)
    aretes = []
    for i in range(n_grid):
        for j in range(n_grid):
            if i + 1 < n_grid:
                aretes.append((id_map[i, j], id_map[i + 1, j]))
            if j + 1 < n_grid:
                aretes.append((id_map[i, j], id_map[i, j + 1]))
    aretes_arr = np.asarray(aretes, dtype=np.int32)
    longueurs = np.ones(len(aretes_arr), dtype=np.float32) * 4.0

    t_tot = n_vues * n_leds
    nl_arr = np.zeros((r, t_tot), dtype=np.float32)
    nv_arr = np.zeros((r, t_tot), dtype=np.float32)
    cos_th = np.zeros((r, t_tot), dtype=np.float32)
    cos_td = np.zeros((r, t_tot), dtype=np.float32)
    E_arr = np.full((r, t_tot), 1.0 if rig_type == "directional" else 0.08, dtype=np.float32)
    valid = np.zeros((r, t_tot), dtype=bool)
    pose_id = np.repeat(np.arange(n_vues, dtype=np.int32), n_leds)
    led_id = np.tile(np.arange(n_leds, dtype=np.int32), n_vues)

    for v in range(n_vues):
        az_c = 2.0 * math.pi * v / max(n_vues, 1)
        el_c = math.radians(82.0 if v == 0 else 52.0)
        cam = np.array([
            600.0 * math.cos(el_c) * math.cos(az_c),
            600.0 * math.cos(el_c) * math.sin(az_c),
            600.0 * math.sin(el_c),
        ])
        vd = cam[None, :] - centres
        vd /= np.linalg.norm(vd, axis=1, keepdims=True)
        nv_v = (nrm * vd).sum(axis=1)
        for m in range(n_leds):
            col = v * n_leds + m
            az_l = 2.0 * math.pi * m / n_leds
            el_l = math.radians(52.0 + 18.0 * (m % 2))
            if rig_type == "directional":
                lv_dir = np.array([math.cos(el_l) * math.cos(az_l), math.cos(el_l) * math.sin(az_l), math.sin(el_l)])
                lv = np.broadcast_to(lv_dir[None, :], centres.shape).copy()
            else:
                led = np.array([
                    500.0 * math.cos(el_l) * math.cos(az_l),
                    500.0 * math.cos(el_l) * math.sin(az_l),
                    500.0 * math.sin(el_l),
                ])
                lv = led[None, :] - centres
                lv /= np.linalg.norm(lv, axis=1, keepdims=True)
            nl_v = (nrm * lv).sum(axis=1)
            hv = lv + vd
            hv /= np.maximum(np.linalg.norm(hv, axis=1, keepdims=True), 1e-6)
            nl_arr[:, col] = np.clip(nl_v, 0.0, 1.0)
            nv_arr[:, col] = np.clip(nv_v, 0.0, 1.0)
            cos_th[:, col] = np.clip((nrm * hv).sum(axis=1), 0.0, 1.0)
            cos_td[:, col] = np.clip((lv * hv).sum(axis=1), 0.0, 1.0)
            valid[:, col] = (nl_v >= 0.2) & (nv_v >= 0.2)

    c_led = np.array([4.6, 3.8, 2.9], dtype=np.float32) if rig_type != "directional" else np.array([0.46, 0.38, 0.29], dtype=np.float32)
    f0_rgb = np.full((r, 3), 0.04, dtype=np.float32)
    if mode == "veines_lisses":
        onde = 0.5 * np.sin(2.0 * math.pi * x_p / 55.0) + 0.5 * np.cos(2.0 * math.pi * y_p / 50.0)
        rug = np.clip(0.35 + 0.08 * onde, 0.25, 0.45)
        albedo = np.where((x_p > 0)[:, None], np.array([[0.65, 0.22, 0.18]]), np.array([[0.18, 0.55, 0.24]])).astype(np.float32)
    elif mode == "or_et_acier":
        est_or = x_p > 0
        rug = np.full(r, 0.22, dtype=np.float32)
        f0_rgb = np.where(est_or[:, None], np.array([[1.00, 0.71, 0.29]]), np.array([[0.75, 0.75, 0.75]])).astype(np.float32)
        albedo = np.zeros((r, 3), dtype=np.float32)
    else:  # saut_aveugle (2 materiaux dielectriques avec croisement de couleur!)
        rug = np.where(x_p > 0, 0.12, 0.72)
        albedo = np.where((y_p > 0)[:, None], np.array([[0.70, 0.18, 0.15]]), np.array([[0.15, 0.22, 0.70]])).astype(np.float32)

    if recol_perm is not None:
        albedo = albedo[:, list(recol_perm)]
        f0_rgb = f0_rgb[:, list(recol_perm)]

    alpha = (rug * rug).astype(np.float32)[:, None]
    a2 = alpha * alpha
    D = a2 / np.maximum(math.pi * ((cos_th * cos_th) * (a2 - 1.0) + 1.0) ** 2, 1e-9)

    def _g1(cv: np.ndarray) -> np.ndarray:
        cc = np.clip(cv, 1e-4, 1.0)
        return 2.0 / (1.0 + np.sqrt(1.0 + a2 * (1.0 - cc * cc) / (cc * cc)))

    G = _g1(nl_arr) * _g1(nv_arr)
    om5 = np.clip(1.0 - cos_td, 0.0, 1.0) ** 5
    F_rgb = f0_rgb[:, None, :] + (1.0 - f0_rgb[:, None, :]) * om5[:, :, None]
    spec = F_rgb * (D * G / np.maximum(4.0 * nv_arr, 0.60))[:, :, None]
    diff = (albedo[:, None, :] / math.pi) * nl_arr[:, :, None]
    I_clean = E_arr[:, :, None] * c_led[None, None, :] * (diff + spec)
    I_noisy = np.where(valid[:, :, None], np.clip(I_clean + rng.normal(0.0, 0.0010, size=I_clean.shape), 0.0, 1.0), 0.0).astype(np.float32)
    sat_frac = (I_noisy.max(axis=-1) >= 0.90).astype(np.float32)

    patch_id = (((xs * 4) // n_grid) * 4 + ((ys * 4) // n_grid)).astype(np.int32)
    led_group = np.arange(n_leds, dtype=np.int32) % 4
    val_mask = (patch_id % 4)[:, None] == led_group[led_id][None, :]

    return {
        "I_cal": I_noisy,
        "E": E_arr,
        "nl": nl_arr,
        "nv": nv_arr,
        "cos_th": cos_th,
        "cos_td": cos_td,
        "valid": valid,
        "sat_frac": sat_frac,
        "sat_floor": (0.90 / E_arr).astype(np.float32),
        "fit_mask": ~val_mask,
        "val_mask": val_mask,
        "patch_id": patch_id,
        "pose_id": pose_id,
        "ao": np.ones(r, dtype=np.float32),
        "e_dd": np.zeros((r, t_tot, 3), dtype=np.float32),
        "e_ds_narrow": np.zeros((r, t_tot, 3), dtype=np.float32),
        "e_ds_broad": np.zeros((r, t_tot, 3), dtype=np.float32),
        "centres_3d": centres,
        "normales": nrm.astype(np.float32),
        "areas_mm2": np.full(r, 16.0, dtype=np.float32),
        "aretes": aretes_arr,
        "longueurs_aretes": longueurs,
        "carte_surfels": id_map,
        "masque": np.ones((n_grid, n_grid), dtype=bool),
        "x_p": x_p,
        "c_led": c_led,
    }


def test_garde_bloque_verite_et_scenes_fermees(tmp_path: Path) -> None:
    for interdit in ("plate", "straw_hat", "s30_eval", "scene_30001", "seed_30999"):
        with pytest.raises(RuntimeError):
            verifier_scene_autorisee(interdit)
    faux_v = tmp_path / "verite" / "pose_00" / "materiau.png"
    faux_v.parent.mkdir(parents=True)
    faux_v.write_bytes(b"test")
    with pytest.raises(RuntimeError):
        with GARDE_VERITE:
            open(faux_v, "rb")


def test_conductance_p1_invariante_permutation_rvb() -> None:
    c = _synthetiser_grille(mode="saut_aveugle", n_vues=2)
    rho = np.random.default_rng(1).uniform(0.05, 0.8, size=(len(c["centres_3d"]), 3))
    cfg = ConfigDiffusion()
    L1 = _construire_laplacien_conductance(c, rho, cfg)
    L2 = _construire_laplacien_conductance(c, rho[:, [1, 2, 0]], cfg)
    assert np.max(np.abs((L1 - L2).data)) < 1e-12


def test_diffusion_harmonique_dirichlet_bande_aveugle_zero_yukawa() -> None:
    # Grille 16x16 avec ancres seulement aux 15 % extremes gauche/droite et 70 % du milieu a gamma == 0 strict!
    c = _synthetiser_grille(n_grid=16, n_vues=1)
    r = len(c["centres_3d"])
    x_p = c["x_p"]
    rho = np.where((x_p > 0)[:, None], np.array([[0.7, 0.7, 0.7]]), np.array([[0.1, 0.1, 0.1]])).astype(np.float32)
    cfg = ConfigDiffusion()
    L_W = _construire_laplacien_conductance(c, rho, cfg)
    P_anc = np.zeros((r, 2), dtype=np.float64)
    gamma = np.zeros(r, dtype=np.float64)
    P_anc[x_p < -22.0, 0] = 1.0
    gamma[x_p < -22.0] = 40.0
    P_anc[x_p > 22.0, 1] = 1.0
    gamma[x_p > 22.0] = 40.0
    lab, U = _diffuser_harmonique_dirichlet(L_W, P_anc, gamma, c["aretes"], min_comp=4)
    gt = (x_p > 0).astype(np.int32)
    acc = max(float((lab == gt).mean()), float((lab != gt).mean()))
    assert acc >= 0.99
    assert np.allclose(U.sum(axis=1), 1.0, atol=1e-5)


def test_q14_chroma_separe_or_et_acier_et_rejette_mono_led() -> None:
    c = _synthetiser_grille(mode="or_et_acier", n_vues=3)
    cfg = ConfigDiffusion()
    st = extraire_stats_angulaires(c, c["c_led"], cfg)
    m_or = (c["x_p"] > 5.0) & st["is_obs"]
    m_ac = (c["x_p"] < -5.0) & st["is_obs"]
    # Or et acier ont la MEME rugosite (0,22), seule la chromaticite speculaire Q14 les separe!
    d_or_ac = _distance_chroma_q14(
        st["cs1"][m_or].sum(0), st["cs2"][m_or].sum(0), float(st["ccnt"][m_or].sum()),
        st["cs1"][m_ac].sum(0), st["cs2"][m_ac].sum(0), float(st["ccnt"][m_ac].sum()),
        int(m_or.sum()), int(m_ac.sum()), 20, cfg,
    )
    assert d_or_ac > 1.2

    # Invariance P1 exacte sous permutation cyclique des canaux (1, 2, 0)
    c_perm = _synthetiser_grille(mode="or_et_acier", n_vues=3, recol_perm=(1, 2, 0))
    st_p = extraire_stats_angulaires(c_perm, c_perm["c_led"], cfg)
    d_perm = _distance_chroma_q14(
        st_p["cs1"][m_or].sum(0), st_p["cs2"][m_or].sum(0), float(st_p["ccnt"][m_or].sum()),
        st_p["cs1"][m_ac].sum(0), st_p["cs2"][m_ac].sum(0), float(st_p["ccnt"][m_ac].sum()),
        int(m_or.sum()), int(m_ac.sum()), 20, cfg,
    )
    assert abs(d_or_ac - d_perm) < 0.05

    # Garde de coherence multi-LED : 1 seul rayon bleu aberrant par surfel (cc/n == 1,0) est rejete!
    fake_ch = np.array([-0.52, -0.22, 0.47], dtype=np.float64)
    d_flare = _distance_chroma_q14(
        fake_ch * 100.0, (fake_ch ** 2) * 100.0, 100.0,
        np.zeros(3), np.zeros(3), 400.0,
        100, 400, 20, cfg,
    )
    assert d_flare == 0.0


def test_solveur_veines_k1_et_saut_recolore() -> None:
    cfg = ConfigDiffusion(tau_merge=0.52)
    # 1. Veines continues -> K = 1
    vein = _synthetiser_grille(mode="veines_lisses", n_vues=3)
    res_v = resoudre_diffusion_certifiee(vein, cfg=cfg, c_illum_prior=vein["c_led"])
    assert res_v["k_pred"] == 1

    # 2. Saut brillant/mat avec croisement de couleur + recoloration cyclique -> K = 2 et exact P1!
    s1 = _synthetiser_grille(mode="saut_aveugle", n_vues=2, recol_perm=None)
    s2 = _synthetiser_grille(mode="saut_aveugle", n_vues=2, recol_perm=(1, 2, 0))
    r1 = resoudre_diffusion_certifiee(s1, cfg=cfg, c_illum_prior=s1["c_led"])
    r2 = resoudre_diffusion_certifiee(s2, cfg=cfg, c_illum_prior=s2["c_led"])
    assert r1["k_pred"] == 2 and r2["k_pred"] == 2
    gt = (s1["x_p"] > 0).astype(np.int32)
    acc1 = max(float((r1["labels_surfels"] == gt).mean()), float((r1["labels_surfels"] != gt).mean()))
    acc2 = max(float((r2["labels_surfels"] == gt).mean()), float((r2["labels_surfels"] != gt).mean()))
    assert acc1 >= 0.95 and acc2 >= 0.95
    assert abs(acc1 - acc2) <= 0.01


def test_p8_multi_rig_invariance() -> None:
    """Verifie P8 strict sur 3 rigs arbitraires : dome 16 LED, dome 48 LED et 20 sources directionnelles a l'infini."""
    cfg = ConfigDiffusion(tau_merge=0.52)
    for n_leds, rtype in ((16, "dome"), (48, "dome"), (20, "directional")):
        s = _synthetiser_grille(mode="saut_aveugle", n_vues=2, n_leds=n_leds, rig_type=rtype)
        res = resoudre_diffusion_certifiee(s, cfg=cfg, c_illum_prior=s["c_led"])
        gt = (s["x_p"] > 0).astype(np.int32)
        acc = max(float((res["labels_surfels"] == gt).mean()), float((res["labels_surfels"] != gt).mean()))
        assert res["k_pred"] == 2 and acc >= 0.93, f"Echec P8 sur {rtype}/{n_leds}: K={res['k_pred']} acc={acc:.3f}"


def test_couverture_q16_complete() -> None:
    labels = np.array([0, 1], dtype=np.int32)
    conf = np.array([0.9, 0.8], dtype=np.float32)
    cs = np.array([[0, -1, 1], [-1, 0, 1]], dtype=np.int32)
    masque = np.ones((2, 3), dtype=bool)
    carte, conf_px = _projeter_carte_q16(labels, conf, cs, masque)
    assert int((carte[masque] < 0).sum()) == 0
    assert float(conf_px[masque].min()) > 0.0


def test_garde_unique_partagee_trois_sous_paquets() -> None:
    """Verifie qu'un seul singleton GARDE_VERITE controle hybride_unifie, gnn et microrelief."""
    import hybride_unifie.gnn.garde as g_gnn
    import hybride_unifie.microrelief.guard as g_mic

    assert g_gnn.GARDE_VERITE is GARDE_VERITE
    assert g_mic.AUDIT_GUARD is GARDE_VERITE
    for interdit in ("plate", "plate_test", "straw_hat", "straw_hat_01", "s30_eval", "seed_30001", "seed_30999"):
        with pytest.raises(RuntimeError):
            g_gnn.verifier_scene_autorisee(interdit)
        with pytest.raises(RuntimeError):
            g_mic.assert_scene_allowed(interdit)


def test_recoloration_non_isometrique_3x_invariance_p1() -> None:
    """Verifie P1 sous recoloration diffuse NON ISOMETRIQUE 2,5x-3x (inversion de luminance + gains asymetriques)."""
    from hybride_unifie.fusion import recolorer_cache_non_isometrique

    cfg = ConfigDiffusion(tau_merge=0.52)
    s_orig = _synthetiser_grille(mode="saut_aveugle", n_vues=2, seed=11)
    s_noniso = recolorer_cache_non_isometrique(s_orig, graine=2026)

    # S'assurer que la recoloration modifie reellement la luminance diffuse de facon non isometrique!
    rel_diff = float(np.abs(s_noniso["I_cal"] - s_orig["I_cal"]).mean() / max(float(s_orig["I_cal"].mean()), 1e-6))
    assert rel_diff > 0.15, f"Recoloration trop faible : {rel_diff:.4f}"

    r_orig = resoudre_diffusion_certifiee(s_orig, cfg=cfg, c_illum_prior=s_orig["c_led"])
    r_noniso = resoudre_diffusion_certifiee(s_noniso, cfg=cfg, c_illum_prior=s_orig["c_led"])
    assert r_orig["k_pred"] == 2 and r_noniso["k_pred"] == 2
    gt = (s_orig["x_p"] > 0).astype(np.int32)
    acc0 = max(float((r_orig["labels_surfels"] == gt).mean()), float((r_orig["labels_surfels"] != gt).mean()))
    acc1 = max(float((r_noniso["labels_surfels"] == gt).mean()), float((r_noniso["labels_surfels"] != gt).mean()))
    assert acc0 >= 0.95 and acc1 >= 0.95
    assert abs(acc0 - acc1) <= 0.02


def test_fusion_gnn_physique_noop_homogene_et_split_manquant() -> None:
    """Verifie que fusionner_gnn_et_physique preserve K=1 et complete un materiau physique oublie par le GNN."""
    from hybride_unifie.fusion import fusionner_gnn_et_physique

    cfg = ConfigDiffusion(tau_merge=0.52)
    # 1. Homogene (veines continues) -> strict no-op K=1
    vein = _synthetiser_grille(mode="veines_lisses", n_vues=3)
    res_v = resoudre_diffusion_certifiee(vein, cfg=cfg, c_illum_prior=vein["c_led"])
    carte_k1 = np.zeros_like(vein["carte_surfels"], dtype=np.int32)
    out_v, k_v, aj_v = fusionner_gnn_et_physique(carte_k1, 1, vein, res_v, cfg, vein["c_led"])
    assert k_v == 1 and aj_v == [] and np.array_equal(out_v, carte_k1)

    # 2. Deux materiaux fusionnes a tort par le GNN (carte_g == 0 partout) -> split propre vers K=2!
    s2 = _synthetiser_grille(mode="saut_aveugle", n_vues=2)
    res_2 = resoudre_diffusion_certifiee(s2, cfg=cfg, c_illum_prior=s2["c_led"])
    carte_under = np.zeros_like(s2["carte_surfels"], dtype=np.int32)
    out_2, k_2, aj_2 = fusionner_gnn_et_physique(carte_under, 1, s2, res_2, cfg, s2["c_led"])
    assert k_2 == 2 and len(aj_2) == 1
    gt_2d = (s2["x_p"] > 0).astype(np.int32).reshape(s2["carte_surfels"].shape)
    acc = max(float((out_2 == gt_2d).mean()), float((out_2 != gt_2d).mean()))
    assert acc >= 0.94


def test_corridor_p1_strict_noop_si_k1() -> None:
    """Verifie que raffiner_corridor_multivues_p1 est un strict no-op quand K <= 1 (aucun chargement scene/EXR)."""
    from hybride_unifie.fusion import raffiner_corridor_multivues_p1

    carte = np.zeros((16, 16), dtype=np.int32)
    masque = np.ones((16, 16), dtype=bool)
    # Scene fictive : ne doit jamais etre ouverte car K <= 1 sort immediatement!
    out = raffiner_corridor_multivues_p1(
        carte,
        masque,
        jeu="inexistant",
        objet="scene_fictive_k1",
        tier="d8",
        n_vues=8,
        gains_led=np.ones(30, dtype=np.float32),
        c_illum=np.ones(3, dtype=np.float32),
        cfg=ConfigDiffusion(),
    )
    assert np.array_equal(out, carte)


def test_scripts_vulcan_hors_ligne_et_lf_pur() -> None:
    """Verifie la conformite stricte Vulcan hors-ligne des scripts dans `cluster/` (LF pur, zero uv/modal/rtree)."""
    cluster_dir = Path(__file__).resolve().parents[1] / "cluster"
    sbatch = cluster_dir / "hybride_unifie_vulcan.sbatch"
    dl = cluster_dir / "download_weights_login.sh"
    assert sbatch.is_file() and dl.is_file()

    for p in (sbatch, dl):
        raw = p.read_bytes()
        assert b"\r\n" not in raw, f"Fin de ligne CRLF detectee dans {p.name}"
        txt = raw.decode("utf-8")
        assert "PYTHONNOUSERSITE=1" in txt
        assert "module purge" in txt
        assert "uv run" not in txt
        assert "modal run" not in txt

    sb_txt = sbatch.read_text(encoding="utf-8")
    for req in (
        "--account=aip-hervete",
        "--mem=64G",
        "HF_HUB_OFFLINE=1",
        "TRANSFORMERS_OFFLINE=1",
        "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True",
        "python -u -m hybride_unifie.cli champion",
    ):
        assert req in sb_txt, f"Directive Vulcan manquante : {req}"


def test_microrelief_stencil_4pt_protege_bande_fine() -> None:
    """Verifie que _post_merge_continuous_micro_4pt ne fusionne pas une bande fine sans anneaux 4-5 sauts."""
    from hybride_unifie.microrelief.photometry import PhotometricRegions
    from hybride_unifie.microrelief.rag_multimaterial import (
        MultiMaterialCalibConfig,
        _post_merge_continuous_micro_4pt,
    )

    # Chaine 1D : cluster 0 large (6 noeuds 0..5) adjacent a cluster 1 fin (2 noeuds 6..7, pas de 4-5 sauts!)
    n = 8
    edges = np.array([[i, i + 1] for i in range(n - 1)], dtype=np.int32)
    b = 4
    feat = np.zeros((n, 4), dtype=np.float32)
    # Cluster 0 et cluster 1 ont des vecteurs proches a la couture (flou DINOv2) mais distincts globalement
    feat[:6] = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    feat[6] = np.array([0.99, 0.141, 0.0, 0.0], dtype=np.float32)  # proche a la couture
    feat[7] = np.array([0.80, 0.60, 0.0, 0.0], dtype=np.float32)   # distinct au coeur
    feat = feat / np.linalg.norm(feat, axis=1, keepdims=True)

    reg = PhotometricRegions(
        name="bande_fine_test",
        n_regions=n,
        n_bins=b,
        bin_centers_deg=np.array([5.0, 12.0, 22.0, 35.0], dtype=np.float64),
        areas=np.full(n, 100.0, dtype=np.float32),
        centers_3d=np.zeros((n, 3), dtype=np.float64),
        normals_reg=np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float64), (n, 1)),
        edges=edges,
        edge_lengths=np.ones(len(edges), dtype=np.float32),
        spec_mean=np.zeros((n, 2, b, 3), dtype=np.float64),
        spec_var=np.full((n, 2, b), 1e-4, dtype=np.float64),
        spec_cnt=np.ones((n, 2, b), dtype=np.int32),
        sat_cnt=np.zeros((n, 2, b), dtype=np.int32),
        tot_cnt=np.ones((n, 2, b), dtype=np.int32),
        sat_rate=np.zeros((n, 2, b), dtype=np.float64),
        chi_spec=np.full((n, 2, 2), np.nan, dtype=np.float64),
        chi_w=np.zeros((n, 2), dtype=np.float64),
        rho_rgb=np.full((n, 3), 0.5, dtype=np.float64),
        rho_lab=np.zeros((n, 3), dtype=np.float64),
        sigma_scene=0.05,
        sigma_diff_rel=0.05,
        gains_led=np.ones(30, dtype=np.float64),
        region_map=np.arange(n, dtype=np.int32).reshape(1, n),
        mask_crop=np.ones((1, n), dtype=bool),
        mask_full=np.ones((1, n), dtype=bool),
        bbox=(0, 1, 0, n),
        shape_full=(1, n),
        micro_feat=feat,
    )
    lab_in = np.array([0, 0, 0, 0, 0, 0, 1, 1], dtype=np.int32)
    cfg = MultiMaterialCalibConfig(tau_spec=2.0, tau_sat=0.85, tau_chi=2.4, tau_micro=0.08)
    lab_out = _post_merge_continuous_micro_4pt(reg, lab_in, cfg)
    assert int(lab_out.max()) + 1 == 2, "Une bande fine (< 4 sauts) ne doit jamais etre fusionnee sans stencil 4-points"

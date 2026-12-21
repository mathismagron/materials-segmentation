"""Tests d'integration bout-en-bout B -> A, charge 5000 regions et garde verite/ renforcee (E080)."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
import OpenEXR
import pytest

from matseg import e080_fusion_regions as e080
from matseg import mesures
from matseg.echelle import ECHELLE_RVB
from matseg.fusion_rag_dense import fusionner_regions
from matseg.photometrie_dense import (
    calibrer_gains_led,
    construire_regions_depuis_table,
    extraire_micro_pentes_f14,
)
from matseg.types_regions import GARDE_VERITE, ConfigFusion, ConfigPhotometrie

K_BANC = 3.729
C_LED_BANC = np.array([1.255, 1.023, 0.723], dtype=np.float64)
ECHELLE_REF = tuple(float(x) for x in ECHELLE_RVB)


def _ari(a: np.ndarray, b: np.ndarray) -> float:
    a = np.unique(np.asarray(a), return_inverse=True)[1]
    b = np.unique(np.asarray(b), return_inverse=True)[1]
    table = np.zeros((a.max() + 1, b.max() + 1))
    np.add.at(table, (a, b), 1)
    comb = lambda x: x * (x - 1) / 2.0
    s_ij = comb(table).sum()
    s_a = comb(table.sum(1)).sum()
    s_b = comb(table.sum(0)).sum()
    attendu = s_a * s_b / comb(a.size)
    maxi = 0.5 * (s_a + s_b)
    return 1.0 if maxi == attendu else float((s_ij - attendu) / (maxi - attendu))


def _ggx_d(nh: np.ndarray, alpha: float) -> np.ndarray:
    a2 = alpha * alpha
    return a2 / (np.pi * (nh * nh * (a2 - 1.0) + 1.0) ** 2)


def _grille_pbr_banc(
    h: int,
    w: int,
    mat_grid: np.ndarray,
    albedo_grid: np.ndarray,
    specs: dict[int, dict],
    *,
    n_vues: int = 4,
    n_leds: int = 30,
    seed: int = 0,
    pas_mm: float = 0.6,
    taille_region_mm: float = 2.0,
    mode_decoupage: str = "geo",
):
    """Genere des observations PBR realistes (k=3.729, c_LED jaune, E/nl/nv variables, bruit MARTINE)."""
    rng = np.random.default_rng(seed)
    ys, xs = np.mgrid[:h, :w]
    n = h * w
    # Surface legerement bombee pour varier nl, nv et E
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    px = (xs.ravel() - cx) * pas_mm
    py = (ys.ravel() - cy) * pas_mm
    r_sph = 80.0
    pz = np.sqrt(np.maximum(r_sph**2 - px**2 - py**2, 100.0)) - r_sph
    points = np.stack([px, py, pz], axis=1)
    nrm = np.stack([px, py, np.sqrt(np.maximum(r_sph**2 - px**2 - py**2, 100.0))], axis=1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)

    ident = np.arange(n).reshape(h, w)
    aretes_px = np.concatenate([
        np.stack([ident[:, :-1].ravel(), ident[:, 1:].ravel()], axis=1),
        np.stack([ident[:-1].ravel(), ident[1:].ravel()], axis=1),
    ]).astype(np.int32)

    polar = np.radians(np.linspace(5.0, 68.0, n_leds))
    az = np.arange(n_leds) * 2.399963
    ld_base = np.stack([np.sin(polar) * np.cos(az), np.sin(polar) * np.sin(az), np.cos(polar)], axis=1)

    mat_flat = mat_grid.ravel()
    alb_flat = albedo_grid.reshape(n, 3)

    obs_par_vue = []
    for v_idx in range(n_vues):
        ang_v = np.radians(18.0 * (v_idx - (n_vues - 1) / 2.0))
        cam_dir = np.array([np.sin(ang_v), 0.1 * np.cos(ang_v), np.cos(ang_v)])
        cam_dir /= np.linalg.norm(cam_dir)
        # Rotation legere des LED par vue
        ca, sa = np.cos(0.4 * v_idx), np.sin(0.4 * v_idx)
        rot = np.array([[ca, -sa, 0.0], [sa, ca, 0.0], [0.0, 0.0, 1.0]])
        ld = ld_base @ rot.T

        nv = np.clip(nrm @ cam_dir, 0.0, 1.0)
        nl = np.clip(nrm @ ld.T, 0.0, 1.0)
        E = 0.07 * (1.0 + 0.15 * np.sin(np.arange(n_leds)[None, :] + v_idx)) * np.ones((n, n_leds))
        h_vec = ld[None, :, :] + cam_dir[None, None, :]
        h_vec /= np.linalg.norm(h_vec, axis=-1, keepdims=True)
        nh = np.clip((nrm[:, None, :] * h_vec).sum(axis=-1), 0.0, 1.0)
        th = np.degrees(np.arccos(nh))

        rvb = np.zeros((n, n_leds, 3), dtype=np.float64)
        drap = np.zeros((n, n_leds), dtype=np.uint8)
        for m_id, sp in specs.items():
            sel = mat_flat == m_id
            if not sel.any():
                continue
            f0 = np.asarray(sp["f0"], dtype=np.float64)
            alpha = float(sp["alpha"])
            diff = (alb_flat[sel, None, :] / np.pi) * nl[sel, :, None]
            spec = _ggx_d(nh[sel], alpha)[..., None] * f0[None, None, :] / (4.0 * np.maximum(nv[sel, None, None], 0.15))
            signal = K_BANC * C_LED_BANC[None, None, :] * E[sel, :, None] * (diff + spec)
            rvb[sel] = signal
            if sp.get("saturer_miroir"):
                sat_m = th[sel] < 8.0
                rvb[sel] = np.where(sat_m[..., None], 1.2, rvb[sel])

        sigma = np.sqrt(5e-9 + 2.4e-5 * np.maximum(rvb, 0.0))
        rvb = rvb + sigma * rng.standard_normal(rvb.shape)
        sat = rvb.max(axis=-1) >= 0.90
        drap[sat] |= mesures.SATURE
        drap[nl < 0.25] |= mesures.NL_NEGATIF

        obs_par_vue.append({
            "pose": v_idx,
            "idx": np.arange(n, dtype=np.int32),
            "rvb": rvb,
            "E": E,
            "nl": nl,
            "nv": nv,
            "theta_h": th,
            "drapeaux": drap,
            "led_ids": np.arange(n_leds),
        })

    masque = np.ones((h, w), dtype=bool)
    cfg_p = ConfigPhotometrie(
        taille_region_mm=taille_region_mm,
        mode_decoupage=mode_decoupage,
        calibrer_gains=False,
        echelle_rvb=ECHELLE_REF,
    )
    donnees = construire_regions_depuis_table(
        points, nrm, aretes_px, obs_par_vue, n_leds, pas_mm, cfg_p,
        hit_y=ys.ravel(), hit_x=xs.ravel(), masque_2d=masque,
    )
    gt_reg = np.array([
        int(np.bincount(mat_flat[donnees.carte_regions[ys.ravel(), xs.ravel()] == r]).argmax())
        for r in range(donnees.n_regions)
    ])
    return donnees, gt_reg


def test_integration_b_vers_a_plastique_brillant_recolore_invariance_et_non_conducteur():
    """AB-B1 + AB-B2 : un meme plastique brillant peint rouge et bleu sous LED jaune banc -> K=1, non conducteur."""
    h, w = 24, 32
    mat_grid = np.zeros((h, w), dtype=int)
    alb = np.zeros((h, w, 3), dtype=np.float64)
    alb[:, : w // 2] = [0.65, 0.05, 0.04]  # rouge vif
    alb[:, w // 2 :] = [0.05, 0.15, 0.60]  # bleu vif
    specs = {0: {"alpha": 0.0225, "f0": [0.04, 0.04, 0.04]}}  # rugosite=0.15 -> alpha=0.0225

    donnees, _ = _grille_pbr_banc(h, w, mat_grid, alb, specs, seed=101)
    res = fusionner_regions(donnees, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 1, f"Fuite d'albedo detectee sur plastique brillant recolore : K={res.k_final}"
    assert not res.est_conducteur.any(), "Plastique brillant sous LED jaune classe conducteur a tort"


def test_integration_b_vers_a_s06a_dielectrique_acier_or():
    """AB-B2 + Q14 : 3 bandes (plastique brillant, acier, or) sous k=3.729 et c_LED jaune -> K=3, ARI>=0.90."""
    h, w = 24, 36
    mat_grid = np.zeros((h, w), dtype=int)
    mat_grid[:, 12:24] = 1
    mat_grid[:, 24:] = 2
    alb = np.zeros((h, w, 3), dtype=np.float64)
    alb[:, :12] = [0.35, 0.35, 0.35]  # dielectrique gris
    alb[:, 12:] = [0.0, 0.0, 0.0]     # metaux sans diffus
    specs = {
        0: {"alpha": 0.0225, "f0": [0.04, 0.04, 0.04]},
        1: {"alpha": 0.04, "f0": [0.56, 0.57, 0.58]},
        2: {"alpha": 0.04, "f0": [1.00, 0.78, 0.35]},
    }
    donnees, gt_reg = _grille_pbr_banc(h, w, mat_grid, alb, specs, seed=102)
    res = fusionner_regions(donnees, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 3
    assert _ari(res.labels_regions, gt_reg) >= 0.90
    # Le dielectrique ne doit pas etre conducteur ; acier et or doivent l'etre
    assert not res.est_conducteur[gt_reg == 0].any()
    assert res.est_conducteur[gt_reg == 1].mean() >= 0.8
    assert res.est_conducteur[gt_reg == 2].mean() >= 0.8


def test_integration_b_vers_a_metal_miroir_sature_moka_pot():
    """AB-B5 : aluminium miroir sature sans diffus contre plastique noir mat -> K=2, alu conducteur."""
    h, w = 24, 32
    mat_grid = np.zeros((h, w), dtype=int)
    mat_grid[:, w // 2 :] = 1
    alb = np.zeros((h, w, 3), dtype=np.float64)
    alb[:, : w // 2] = [0.05, 0.05, 0.05]  # plastique noir
    alb[:, w // 2 :] = [0.0, 0.0, 0.0]     # alu miroir
    specs = {
        0: {"alpha": 0.45, "f0": [0.04, 0.04, 0.04]},
        1: {"alpha": 0.01, "f0": [0.90, 0.90, 0.90], "saturer_miroir": True},
    }
    donnees, gt_reg = _grille_pbr_banc(h, w, mat_grid, alb, specs, seed=103)
    assert donnees.meta["seuil_sature_brut"] > 0.5
    res = fusionner_regions(donnees, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 2
    assert _ari(res.labels_regions, gt_reg) >= 0.90
    assert not res.est_conducteur[gt_reg == 0].any()
    assert res.est_conducteur[gt_reg == 1].mean() >= 0.8


def test_integration_laiton_fin_entre_alu_et_plastique_non_dissous():
    """Verifie que _dissoudre_coutures ne detruit PAS une vraie 3e matiere fine (laiton entre alu et plastique)."""
    h, w = 24, 36
    mat_grid = np.zeros((h, w), dtype=int)
    mat_grid[:, 15:21] = 2  # bande fine de laiton (6 pixels ~ 3.6 mm) entre plastique (0) et alu (1)
    mat_grid[:, 21:] = 1
    alb = np.zeros((h, w, 3), dtype=np.float64)
    alb[:, :15] = [0.05, 0.05, 0.05]
    specs = {
        0: {"alpha": 0.45, "f0": [0.04, 0.04, 0.04]},
        1: {"alpha": 0.02, "f0": [0.85, 0.85, 0.85], "saturer_miroir": True},
        2: {"alpha": 0.05, "f0": [1.00, 0.78, 0.30]},  # laiton jaune (hors segment alu/plastique)
    }
    donnees, gt_reg = _grille_pbr_banc(h, w, mat_grid, alb, specs, seed=104, mode_decoupage="geo_albedo")
    res = fusionner_regions(donnees, ConfigFusion(variante_albedo="B"))
    # Le laiton conserve sa propre classe distincte de l'alu et du plastique (jamais dissous en couture)
    carte = res.carte_labels
    lab_plast = int(np.bincount(carte[mat_grid == 0]).argmax())
    lab_alu = int(np.bincount(carte[mat_grid == 1]).argmax())
    lab_laiton = int(np.bincount(carte[mat_grid == 2]).argmax())
    assert len({lab_plast, lab_alu, lab_laiton}) == 3
    pred_laiton = carte == lab_laiton
    iou_laiton = (pred_laiton & (mat_grid == 2)).sum() / (pred_laiton | (mat_grid == 2)).sum()
    assert iou_laiton >= 0.85
    assert _ari(carte.ravel(), mat_grid.ravel()) >= 0.90


def test_photometrie_fixes_rho_nan_sans_fuite_chi_et_repli_metal_bruite():
    """AB-B3 + AB-I1 : peint sans LED diffuses -> chi_spec=NaN ; metal pur bruite -> gains=1."""
    rng = np.random.default_rng(7)
    m, n = 20, 100
    polar = np.radians(np.linspace(5.0, 70.0, m))
    az = np.arange(m) * 2.399963
    ld = np.stack([np.sin(polar) * np.cos(az), np.sin(polar) * np.sin(az), np.cos(polar)], axis=1)
    h_vec = ld + np.array([0.0, 0.0, 1.0])
    h_vec /= np.linalg.norm(h_vec, axis=1, keepdims=True)
    th = np.degrees(np.arccos(h_vec[:, 2]))

    # 1. Metal pur avec bruit reel de capteur (sigma = sqrt(5e-9) = 7e-5)
    rad_metal = np.where(th < 12.0, 0.5 * np.exp(-((th / 6.0) ** 2)), 0.0)[None, :] * ld[:, 2][None, :]
    rad_metal = rad_metal + math.sqrt(5e-9) * rng.standard_normal((n, m))
    gains = calibrer_gains_led(
        rad_metal, np.ones((n, m)), np.broadcast_to(ld[:, 2], (n, m)),
        np.broadcast_to(th, (n, m)), np.ones((n, m), bool), np.zeros(n, int),
        np.arange(m), m, bruit_a=5e-9,
    )
    np.testing.assert_array_equal(gains, np.ones(m))

    # 2. Dielectrique peint rouge ou toutes les LED >= 25 deg sont ombrees -> rho=NaN -> chi_spec=NaN
    rvb = np.array([0.8, 0.1, 0.1])[None, None, :] * ld[None, :, 2, None] * np.ones((n, m, 3))
    drap = np.zeros((n, m), dtype=np.uint8)
    drap[:, th >= 25.0] |= mesures.OMBRE
    pts = np.stack([np.arange(n) * 20.0, np.zeros(n), np.zeros(n)], axis=1)
    nrm = np.tile([0.0, 0.0, 1.0], (n, 1))
    ob = {
        "pose": 0, "idx": np.arange(n), "rvb": rvb, "E": np.ones((n, m)),
        "nl": np.broadcast_to(ld[:, 2], (n, m)).copy(), "nv": np.ones(n),
        "theta_h": np.broadcast_to(th, (n, m)).copy(), "drapeaux": drap,
        "led_ids": np.arange(m),
    }
    d = construire_regions_depuis_table(
        pts, nrm, np.zeros((0, 2), np.int64), [ob], m, 0.5,
        ConfigPhotometrie(calibrer_gains=False),
    )
    assert np.isnan(d.chi_spec).all()
    assert (d.poids_chi == 0.0).all()


def test_micro_relief_anisotropie_invariante_rotation_45_deg():
    """AB-I8 : une trame a 45 deg donne la meme anisotropie qu'a 0 deg."""
    cote, m = 32, 24
    n = cote * cote
    polar = np.radians(np.linspace(50.0, 70.0, m))
    az = np.arange(m) * 2.399963
    ld = np.stack([np.sin(polar) * np.cos(az), np.sin(polar) * np.sin(az), np.cos(polar)], axis=1)
    h_vec = ld + np.array([0.0, 0.0, 1.0])
    h_vec /= np.linalg.norm(h_vec, axis=1, keepdims=True)
    th = np.degrees(np.arccos(h_vec[:, 2]))
    ys, xs = np.mgrid[:cote, :cote]
    pts = np.stack([xs.ravel() * 0.5, ys.ravel() * 0.5, np.zeros(n)], axis=1)
    nrm = np.tile([0.0, 0.0, 1.0], (n, 1))
    ident = np.arange(n).reshape(cote, cote)
    aretes = np.concatenate([
        np.stack([ident[:, :-1].ravel(), ident[:, 1:].ravel()], axis=1),
        np.stack([ident[:-1].ravel(), ident[1:].ravel()], axis=1),
    ])
    masque = np.ones((cote, cote), dtype=bool)
    anisos = []
    for angle in (0.0, math.pi / 4.0):
        u = xs.ravel() * math.cos(angle) + ys.ravel() * math.sin(angle)
        tilt = np.radians(10.0) * np.sin(2.0 * np.pi * u / 6.0)
        vraie = np.stack([np.sin(tilt) * math.cos(angle), np.sin(tilt) * math.sin(angle), np.cos(tilt)], axis=1)
        rvb = np.repeat((0.5 * np.clip(vraie @ ld.T, 0.0, None))[..., None], 3, axis=-1)
        ob = {
            "pose": 0, "idx": np.arange(n), "rvb": rvb, "E": np.ones((n, m)),
            "nl": np.broadcast_to(ld[:, 2], (n, m)).copy(), "nv": np.ones(n),
            "theta_h": np.broadcast_to(th, (n, m)).copy(), "drapeaux": np.zeros((n, m), np.uint8),
            "led_ids": np.arange(m), "l": np.broadcast_to(ld, (n, m, 3)).copy(),
        }
        d = construire_regions_depuis_table(
            pts, nrm, aretes, [ob], m, 0.5,
            ConfigPhotometrie(calibrer_gains=False, calculer_micro_pentes=True, taille_region_mm=6.0),
            hit_y=ys.ravel(), hit_x=xs.ravel(), masque_2d=masque,
        )
        anisos.append(float(np.nanmedian(d.micro_relief[:, 2])))
    assert anisos[0] > 0.7 and anisos[1] > 0.7
    assert abs(anisos[0] - anisos[1]) < 0.15


def test_fusion_charge_5000_regions_memoire_et_temps_bornes():
    """AB-B6 : 5 000 regions avec ilots aveugles et multi-composantes -> temps CPU borne et sans OOM."""
    from tests.test_fusion_rag_dense import BRILLANT, MAT, scene

    h, w = 50, 100
    carte = np.zeros((h, w), dtype=int)
    carte[:, 50:] = 1
    aveugles = set(range(0, h * w, 37))
    d, vrai = scene({0: MAT, 1: BRILLANT}, carte, seed=55, aveugles=aveugles)
    t0 = time.perf_counter()
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    duree = time.perf_counter() - t0
    assert res.k_final == 2
    assert duree < 30.0, f"Fusion 5000 regions trop lente : {duree:.1f} s"


def test_garde_verite_renforcee_openexr_relatif_reentrant_et_exit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """C-B1 : bloque open relatif, OpenEXR.File, lire_exr, exception avalee dans __exit__, et re-entrance."""
    verite = tmp_path / "verite" / "pose_00"
    verite.mkdir(parents=True)
    f_txt = verite / "test.txt"
    f_txt.write_text("secret", encoding="utf-8")
    f_exr = verite / "albedo.exr"
    f_exr.write_bytes(b"fake")

    # 1. Chemin relatif depuis tmp_path
    monkeypatch.chdir(tmp_path)
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        with GARDE_VERITE:
            open("verite/pose_00/test.txt", "r", encoding="utf-8")

    # 2. OpenEXR.File (lecteur C++)
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        with GARDE_VERITE:
            OpenEXR.File(str(f_exr))

    # 3. matseg.mesures.lire_exr
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        with GARDE_VERITE:
            mesures.lire_exr(f_exr)

    # 4. Fuite avalee par except Exception -> __exit__ releve l'erreur
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        with GARDE_VERITE:
            try:
                open(f_txt, "r", encoding="utf-8")
            except Exception:
                pass

    # 5. Re-entrance : sortir du bloc interne laisse la garde active dans le bloc externe
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        with GARDE_VERITE:
            with GARDE_VERITE:
                pass
            open(f_txt, "r", encoding="utf-8")


def test_json_sanitizer_et_coloriage_et_noter_sans_biais(tmp_path: Path):
    """C-B2 + C-I1 + C-I4 + Mineur coloriage."""
    sale = {
        "a": np.int64(7),
        "b": np.bool_(True),
        "c": float("nan"),
        "d": float("inf"),
        "e": np.array([1.0, float("nan"), 3.0]),
        "f": np.ones(200, dtype=np.float32),
        "g": tmp_path / "x",
    }
    propre = e080._nettoyer_json(sale)
    texte = json.dumps(propre, allow_nan=False)
    relu = json.loads(texte)
    assert relu["a"] == 7 and relu["b"] is True and relu["c"] is None and relu["d"] is None
    assert relu["e"] == [1.0, None, 3.0]
    assert relu["f"]["shape"] == [200] and relu["f"]["mean"] == pytest.approx(1.0)

    # Coloriage hongrois : K_pred != K_gt, labels non contigus, pas de vol de couleur a IoU=0
    masque = np.ones((6, 6), dtype=bool)
    gt = np.ones((6, 6), dtype=np.uint8)
    gt[:, 3:] = 5
    pred = np.full((6, 6), 10, dtype=np.int32)
    pred[:, 3:5] = 20
    pred[:, 5:] = 99
    img = e080._colorier_pred(pred, gt, masque, masque)
    assert img.shape == (6, 6, 3)
    # Les deux classes majoritaires (10 et 20) recoivent les deux couleurs GT, 99 recoit une 3e couleur
    assert not np.allclose(img[0, 0], img[0, 5])
    assert not np.allclose(img[0, 3], img[0, 5])

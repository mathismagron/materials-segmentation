"""Tests de l'evaluation socle, du controle exr_v1, de la double notation verre, de modal_bench et du script Vulcan."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from spectral_physique import eval_runner, modal_bench

RACINE_METHODE = Path(__file__).resolve().parents[1]
SRC_DIR = RACINE_METHODE / "src" / "spectral_physique"
SBATCH_PATH = RACINE_METHODE / "cluster" / "spectral_physique_vulcan.sbatch"


def test_metriques_parfaites_permutation_et_sans_purete() -> None:
    gt = np.array(
        [
            [0, 1, 1, 2, 2],
            [0, 1, 1, 2, 2],
            [0, 3, 3, 255, 255],
            [0, 3, 3, 255, 255],
        ],
        dtype=np.uint8,
    )
    masque = (gt > 0) & (gt < 255)
    # Etiquettes permutees dans 1..K (convention spectral_physique).
    mapping = {0: 0, 1: 3, 2: 1, 3: 2, 255: 0}
    pred = np.vectorize(mapping.get)(gt).astype(np.int32)

    ev = eval_runner.evaluer_carte(pred, masque, gt, objet="s03_croisement", verite_open_count=0, duree_s=1.2)
    assert ev["ari"] == pytest.approx(1.0)
    assert ev["miou"] == pytest.approx(1.0)
    assert ev["msym"] == pytest.approx(1.0)
    assert ev["nmi"] == pytest.approx(1.0)
    assert ev["f1_b1"] == pytest.approx(1.0)
    assert ev["f1_b2"] == pytest.approx(1.0)
    assert ev["k_pred"] == 3
    assert ev["k_gt"] == 3
    assert ev["k_ratio"] == "3/3"
    assert ev["couverture_q16"] == pytest.approx(1.0)
    assert ev["n_exclus_255"] == 4
    assert ev["verite_open_count"] == 0
    assert ev["duree_s"] == pytest.approx(1.2)

    # Frontiere interne non effacee (absence de filtre purete.png) : decaler la frontiere d'un pixel degrade F1_b1.
    gt_min = np.array([[1, 2, 2, 2]], dtype=np.uint8)
    pred_min = np.array([[1, 1, 2, 2]], dtype=np.int32)
    ev_min = eval_runner.evaluer_carte(pred_min, np.ones_like(gt_min, dtype=bool), gt_min)
    assert ev_min["f1_b1"] == pytest.approx(1.0)  # tolerance 1 px
    pred_loin = np.array([[1, 1, 1, 2]], dtype=np.int32)
    ev_loin = eval_runner.evaluer_carte(pred_loin, np.ones_like(gt_min, dtype=bool), gt_min)
    assert ev_loin["f1_b1"] == pytest.approx(0.0)


def test_metriques_homogene_f1_none_et_densite_fausses() -> None:
    gt = np.full((6, 6), 1, dtype=np.uint8)
    masque = np.ones((6, 6), dtype=bool)
    pred_ok = np.full((6, 6), 1, dtype=np.int32)
    ev_ok = eval_runner.evaluer_carte(pred_ok, masque, gt, objet="rock")
    assert ev_ok["f1_b1"] is None
    assert ev_ok["f1_b2"] is None
    assert ev_ok["densite_fausses_b1"] == pytest.approx(0.0)
    assert ev_ok["k_pred"] == 1 and ev_ok["k_gt"] == 1

    pred_surseg = pred_ok.copy()
    pred_surseg[:, 3:] = 2
    ev_sur = eval_runner.evaluer_carte(pred_surseg, masque, gt, objet="rock")
    assert ev_sur["f1_b1"] is None
    assert ev_sur["densite_fausses_b1"] > 0.0
    assert ev_sur["k_pred"] == 2


def test_couverture_q16_detecte_pixels_invalides() -> None:
    gt = np.full((4, 4), 1, dtype=np.uint8)
    masque = np.ones((4, 4), dtype=bool)
    pred = np.full((4, 4), 1.0, dtype=np.float32)
    pred[0, 0] = 0.0
    pred[0, 1] = -1.0
    pred[0, 2] = np.nan

    ev = eval_runner.evaluer_carte(pred, masque, gt)
    assert ev["n_non_couverts_masque"] == 3
    assert ev["couverture_q16"] == pytest.approx(13.0 / 16.0)
    assert ev["n_gt_hors_masque"] == 3


def test_double_notation_verre_pose24() -> None:
    gt_surface = np.full((6, 6), 1, dtype=np.uint8)
    gt_surface[2:4, 2:4] = 2  # verre
    gt_sous_verre = np.full((6, 6), 1, dtype=np.uint8)
    gt_sous_verre[2:4, 2:4] = 3  # matiere vue sous le verre
    gt_sous_verre[2:4, 4:] = 4
    masque = np.ones((6, 6), dtype=bool)
    # Prediction alignee sur `gt_surface` mais moins bonne sur `gt_sous_verre`.
    pred = gt_surface.copy().astype(np.int32)

    res = eval_runner.evaluer_double_notation_verre(
        pred, masque, gt_surface, gt_sous_verre, objet="s12_montre"
    )
    assert res["pose"] == 24
    assert res["n_px_diff_verre"] == 8
    assert res["surface"]["ari"] == pytest.approx(1.0)
    assert res["sous_verre"]["ari"] < 1.0
    assert res["delta_ari"] < 0.0


def test_recolorer_exr_v1_exact_et_controle() -> None:
    images = np.tile(np.array([0.3, 0.1, 0.2], dtype=np.float32), (7, 2, 2, 1))
    images[0, 0, 0] = [1.0, 0.2, 0.6]  # pixel sature >= 0.96
    masque = np.array([[True, True], [False, False]])
    avant = images.copy()

    sorties = {}
    for mode in eval_runner.MODES_EXR_V1:
        r = eval_runner.recolorer_exr_v1(images, masque, mode)
        np.testing.assert_array_equal(r, eval_runner.recolorer_exr_v1(images, masque, mode))
        np.testing.assert_array_equal(r[:, ~masque], avant[:, ~masque])
        np.testing.assert_array_equal(r[0, 0, 0], avant[0, 0, 0])
        assert not np.array_equal(r, avant)
        sorties[mode] = r
    np.testing.assert_allclose(sorties["iso"][1, 0, 0], [0.1, 0.2, 0.3], atol=1e-6)
    np.testing.assert_array_equal(images, avant)

    # Bilan noniso3x laisse les conducteurs purs (lum <= 1e-4) inchanges.
    noir = np.zeros((1, 3), dtype=np.float64)
    np.testing.assert_array_equal(
        eval_runner.appliquer_recoloration_diffuse_non_isometrique(noir), noir
    )

    # Controle bout-en-bout passant et echec.
    gt = np.array([[1, 1, 2, 2, 3, 3]], dtype=np.uint8)
    m = np.ones_like(gt, dtype=bool)
    ok = eval_runner.evaluer_comparaison_exr_v1(
        gt.astype(np.int32),
        {mode: gt.astype(np.int32) for mode in eval_runner.MODES_EXR_V1},
        m,
        gt,
        "s03_croisement",
    )
    assert ok["ok"] is True
    assert ok["delta_ari_max"] == pytest.approx(0.0)

    casse = gt.astype(np.int32).copy()
    casse[0, :4] = 1  # K=2 au lieu de 3
    echec = eval_runner.evaluer_comparaison_exr_v1(
        gt.astype(np.int32),
        {"iso": gt.astype(np.int32), "gains": gt.astype(np.int32), "noniso3x": casse},
        m,
        gt,
        "s15_tore_croisement",
    )
    assert echec["ok"] is False
    assert echec["modes"]["noniso3x"]["ok"] is False
    assert echec["modes"]["noniso3x"]["delta_ari"] > 0.015


def test_generation_planches_png(tmp_path: Path) -> None:
    gt = np.array([[0, 1, 1, 2, 2], [0, 1, 1, 2, 2], [0, 3, 3, 3, 3]], dtype=np.uint8)
    masque = gt > 0
    pred = gt.astype(np.int32)
    rgb = np.full((3, 5, 3), 0.5, dtype=np.float32)
    ev = eval_runner.evaluer_carte(pred, masque, gt, objet="s03_croisement")
    ev["cle"] = "s03_croisement_d8_v8_p0"

    p1 = eval_runner.generer_planche_scene(
        tmp_path / "scene.png", "s03", rgb, gt, pred, masque, metriques=ev
    )
    bilan = eval_runner.evaluer_comparaison_exr_v1(
        pred, {m: pred for m in eval_runner.MODES_EXR_V1}, masque, gt, "s03_croisement"
    )
    p2 = eval_runner.generer_planche_exr_v1(
        tmp_path / "exr.png", "s03 exr_v1", rgb, gt, pred, {m: pred for m in eval_runner.MODES_EXR_V1}, masque, bilan
    )
    p3 = eval_runner.generer_planche_lego(
        tmp_path / "lego.png", "lego", rgb, gt, pred, pred, masque, masque, ev, ev
    )
    p4 = eval_runner.generer_dashboard(
        tmp_path / "dash.png", "Dashboard test", [ev], controles_exr_v1={"s03_croisement": bilan}
    )
    for p in (p1, p2, p3, p4):
        assert p.is_file()
        assert p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_modal_bench_garde_fous(monkeypatch: pytest.MonkeyPatch) -> None:
    for profil in ("xelemasmurf", "xelemasmurf2", "default"):
        with pytest.raises(PermissionError):
            modal_bench._verifier_profil_modal(profil)
    modal_bench._verifier_profil_modal("xelema")

    specs_cal = modal_bench.construire_specs_calibration()
    assert {s["nom"] for s in specs_cal} == {"rock", "sphere_lambertian", "sphere_specular"}

    # Plafond dur 27,00 $
    payload = json.dumps({"metered_cost": "28.50", "adjustments": {"credits": "-27.10"}})
    monkeypatch.setattr(
        modal_bench.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout=payload, returncode=0),
    )
    with pytest.raises(RuntimeError, match="Plafond Modal"):
        modal_bench.verifier_billing_xelema("xelema", plafond_usd=27.00)

    fast = modal_bench.construire_taches_fast_dev_gate()
    cles_fast = {t.cle for t in fast}
    for req in (
        "rock_d8_v8_p0",
        "sphere_lambertian_d4_v8_p0",
        "sphere_specular_d4_v8_p0",
        "s04_facettes_d8_v8_p0",
        "s06b_rugosite_variable_d8_v8_p0",
        "s03_croisement_d8_v8_p0",
        "moka_pot_d8_v8_p0",
        "s09_relief_d4_v8_p0",
        "s12_montre_d4_v8_p0",
        "s15_tore_croisement_d4_v8_p0",
    ):
        assert req in cles_fast
    for mode in eval_runner.MODES_EXR_V1:
        assert f"s03_croisement_d8_v8_p0_exrv1_{mode}" in cles_fast
        assert f"s15_tore_croisement_d4_v8_p0_exrv1_{mode}" in cles_fast

    full = modal_bench.construire_taches_full_gate()
    cles_full = {t.cle for t in full}
    assert cles_fast.issubset(cles_full)
    assert "sneakers_d4_v8_p0" in cles_full
    assert "lego_d8_v8_p0" in cles_full and "lego_d4_v8_p0" in cles_full
    for obj in eval_runner.SCENES_VERRE:
        assert f"{obj}_d4_v8_p24" in cles_full
    for obj in modal_bench.SCENES_REALISTES_D4:
        assert f"{obj}_d4_v8_p0" in cles_full
        assert f"{obj}_d4_v1_p0" in cles_full
    for pose in modal_bench.POSES_BANC_POSES:
        assert f"moka_pot_d8_v8_p{pose}" in cles_full
        assert f"s03_croisement_d8_v8_p{pose}" in cles_full
        assert f"s03_croisement_d8_v1_p{pose}" in cles_full
    for t in full:
        t.verifier()
        assert 4.0 <= t.cpu <= 8.0
        assert 16384 <= t.memory_mib <= 32768


def test_sbatch_vulcan_conforme_lf() -> None:
    raw = SBATCH_PATH.read_bytes()
    assert b"\r" not in raw, "Le script sbatch Vulcan doit avoir des fins de ligne LF strictes"
    txt = raw.decode("utf-8")
    assert "#SBATCH --account=aip-hervete" in txt
    assert "#SBATCH --mem=" in txt
    assert "#SBATCH --cpus-per-task=" in txt
    assert "#SBATCH --time=" in txt
    assert "virtualenv" in txt
    assert "--no-index" in txt
    for interdit in ("--gres=gpu", " uv ", "uv run", "modal ", "rtree", "torch", "dinov2", "plate", "straw_hat"):
        assert interdit not in txt.lower(), f"Mot interdit detecte dans le sbatch : {interdit!r}"


def test_absence_dependances_interdites_src() -> None:
    interdits = {
        "torch",
        "timm",
        "dinov2",
        "sam",
        "segment_anything",
        "rtree",
        "transformers",
        "ultralytics",
        "tensorflow",
        "jax",
    }
    for py_file in sorted(SRC_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    racine = alias.name.split(".")[0].lower()
                    assert racine not in interdits, f"Import interdit {alias.name} dans {py_file}"
                    if py_file.name == "eval_runner.py":
                        assert racine != "modal", "eval_runner.py ne doit pas importer modal"
            elif isinstance(node, ast.ImportFrom) and node.module:
                racine = node.module.split(".")[0].lower()
                assert racine not in interdits, f"Import interdit {node.module} dans {py_file}"
                if py_file.name == "eval_runner.py":
                    assert racine != "modal", "eval_runner.py ne doit pas importer modal"

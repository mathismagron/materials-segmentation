"""Tests unitaires du harnais d'evaluation et des scripts CLI/SLURM."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from reseau_voisinage.cli import build_parser
from reseau_voisinage.evaluation import (
    adjusted_rand_index,
    binary_roc_auc,
    boundary_f1,
    evaluate_jcu_metrics,
    evaluate_recoloration_stability,
    evaluate_segmentation,
    expected_calibration_error,
    hungarian_miou,
    normalized_mutual_info,
)
from reseau_voisinage.types import GuardConfig, LABEL_C, LABEL_IGNORE, LABEL_J, LABEL_U


def test_permutation_invariance_and_nontrivial_exact_values() -> None:
    gt = np.array([[1, 1, 2, 2], [1, 1, 2, 2], [3, 3, 3, 3], [3, 3, 3, 3]])
    pred = np.where(gt == 1, 9, np.where(gt == 2, 4, 0))
    miou, per_cls, _ = hungarian_miou(pred, gt)
    assert miou == pytest.approx(1.0)
    assert all(v == pytest.approx(1.0) for v in per_cls.values())
    assert adjusted_rand_index(pred, gt) == pytest.approx(1.0)
    assert normalized_mutual_info(pred, gt) == pytest.approx(1.0)

    # Cas non trivial verifie analytiquement : ARI = 0.242424..., NMI = 0.515803...
    p_nt = np.array([0, 0, 0, 1, 1, 1])
    t_nt = np.array([0, 0, 1, 1, 2, 2])
    assert adjusted_rand_index(p_nt, t_nt) == pytest.approx(8.0 / 33.0, abs=1e-4)
    assert normalized_mutual_info(p_nt, t_nt) == pytest.approx(0.515803, abs=1e-4)

    # Coherence exacte avec donnees.evaluation
    from donnees import evaluation as donnees_eval

    assert adjusted_rand_index(p_nt, t_nt) == pytest.approx(donnees_eval.ari(p_nt, t_nt))
    miou_ours, _, _ = hungarian_miou(p_nt, t_nt)
    miou_socle, _, _ = donnees_eval.miou_hongrois(p_nt, t_nt)
    assert miou_ours == pytest.approx(miou_socle)

    # Ponderation par aire (3D)
    w = np.array([10.0, 10.0, 1.0, 1.0, 10.0, 10.0])
    miou_w, _, _ = hungarian_miou(p_nt, t_nt, weights=w)
    assert miou_w > miou_ours


def test_oversegmentation_and_boundary_tolerance() -> None:
    gt = np.zeros((10, 10), dtype=np.int64)
    gt[:, 5:] = 1
    pred = np.zeros((10, 10), dtype=np.int64)
    pred[:, 6:] = 1  # decale de 1 pixel
    bf0 = boundary_f1(pred, gt, tolerance_px=0)
    bf1 = boundary_f1(pred, gt, tolerance_px=1)
    assert bf0["f1"] == pytest.approx(0.0)
    assert bf1["f1"] == pytest.approx(1.0)

    # Sur-segmentation d'un objet uniforme -> ARI == 0.0, k_diff == 1, mIoU == 0.5
    gt_u = np.ones((8, 8), dtype=np.int64)
    pred_u = np.zeros((8, 8), dtype=np.int64)
    pred_u[:, 4:] = 1
    ev_u = evaluate_segmentation(pred_u, gt_u)
    assert ev_u["ari"] == pytest.approx(0.0)
    assert ev_u["k_diff"] == 1
    assert ev_u["miou"] == pytest.approx(0.5)


def test_recoloration_stability() -> None:
    a = np.zeros((8, 8), dtype=np.int64)
    a[:, 4:] = 1
    b = np.where(a == 0, 5, 2)
    stab = evaluate_recoloration_stability(a, b)
    assert stab["k_identical"] is True
    assert stab["ari_twins"] == pytest.approx(1.0)
    assert stab["miou_twins"] == pytest.approx(1.0)


def test_roc_auc_ece_and_guard_aligned_jcu_metrics() -> None:
    scores = np.array([0.1, 0.2, 0.8, 0.9])
    y_true = np.array([False, False, True, True])
    assert binary_roc_auc(scores, y_true) == pytest.approx(1.0)
    assert binary_roc_auc(1.0 - scores, y_true) == pytest.approx(0.0)
    assert np.isnan(binary_roc_auc(np.array([0.1, np.nan, 0.8, 0.9]), y_true))

    probs = np.array([
        [0.95, 0.03, 0.02],  # J juste
        [0.05, 0.90, 0.05],  # C juste
        [0.05, 0.05, 0.90],  # U juste
        [0.92, 0.04, 0.04],  # faux J haute confiance sur U (certifiable)
        [0.33, 0.33, 0.34],  # ignore
    ])
    labels = np.array([LABEL_J, LABEL_C, LABEL_U, LABEL_U, LABEL_IGNORE])
    ece = expected_calibration_error(probs, labels, n_bins=5)
    assert ece == pytest.approx(0.1675, abs=1e-4)

    m = evaluate_jcu_metrics(probs, labels, guard_cfg=GuardConfig())
    assert m["n_eval"] == 4
    assert m["auc_j_vs_c"] == pytest.approx(1.0)
    assert m["false_j_on_c"] == pytest.approx(0.0)
    assert m["false_cert_on_c"] == pytest.approx(0.0)
    assert m["false_jc_high_conf_on_u"] == pytest.approx(0.5)
    assert m["false_cert_on_u"] == pytest.approx(0.5)

    # Cas critique de la revue : aretes U a (0.70, 0.20, 0.10) certifiables meme si p <= 0.90
    probs_u_cert = np.tile(np.array([[0.70, 0.20, 0.10]]), (10, 1))
    labels_u = np.full(10, LABEL_U, dtype=np.int64)
    m_u = evaluate_jcu_metrics(probs_u_cert, labels_u, guard_cfg=GuardConfig())
    assert m_u["false_jc_high_conf_on_u"] == pytest.approx(0.0)
    assert m_u["false_cert_on_u"] == pytest.approx(1.0)


def test_cli_parser_and_vulcan_sbatch_directives() -> None:
    parser = build_parser()
    for cmd in (
        ["smoke-t0"],
        ["smoke-t4", "--trials", "5"],
        ["overfit", "--steps", "10"],
        ["bench-sim", "--device", "cpu"],
        ["train", "--steps", "10", "--amp", "--eval-every", "5"],
        ["smoke-gpu", "--steps", "10", "--amp"],
        ["dry-run", "--jeu", "martine", "--objet", "rock"],
        ["eval-scene", "--jeu", "synthetic", "--objet", "s03_croisement", "--n-views", "3"],
    ):
        ns = parser.parse_args(cmd)
        assert ns.command == cmd[0]

    cluster_dir = Path(__file__).resolve().parent.parent / "cluster"
    for sbatch in ("smoke_t0_t6.sbatch", "train_v1.sbatch", "eval_benchmark.sbatch"):
        text = (cluster_dir / sbatch).read_text(encoding="utf-8")
        assert "--account=aip-hervete" in text
        assert "--gres=gpu:l40s:1" in text
        assert "--mem=" in text
        assert "$SCRATCH" in text or "${SCRATCH}" in text
        assert "MATERIALS_SEG_DATA" in text
        assert "--amp" in text
    assert "exec python" in (cluster_dir / "train_v1.sbatch").read_text(encoding="utf-8")


def test_train_live_telemetry_and_t2_decomposition(tmp_path: Path) -> None:
    import json

    from reseau_voisinage.cli import run_train

    res = run_train(
        device="cpu",
        steps=2,
        batch_size=2,
        k_obs=8,
        random_k=False,
        lr=1e-3,
        seed=0,
        amp=False,
        checkpoint_every=1,
        eval_every=1,
        resume="none",
        out_dir=str(tmp_path / "tr"),
        eval_batches=1,
    )
    assert res["steps_completed"] == 2
    gates = res["eval"]["gates"]
    for key in ("t1_auc", "t2_false_j", "t2_print_false_j", "t2_bw_false_j", "t3_false_cert", "composite_score"):
        assert key in gates
    jsonl_p = Path(res["metrics_history_jsonl"])
    assert jsonl_p.exists()
    lines = [json.loads(ln) for ln in jsonl_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 2 and lines[-1]["step"] == 2
    assert Path(res["checkpoint_best"]).exists()


def test_all_core_modules_importable_and_t0_smoke() -> None:
    import importlib

    for name in ("barrier", "model", "multicut", "merl", "simulator", "donnees_io"):
        mod = importlib.import_module(f"reseau_voisinage.{name}")
        assert mod is not None

    from reseau_voisinage.cli import run_smoke_t0

    res = run_smoke_t0(seed=0)
    assert res["passed"] is True, f"Echec T0 : {res}"

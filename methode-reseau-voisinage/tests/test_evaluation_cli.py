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
from reseau_voisinage.types import LABEL_C, LABEL_IGNORE, LABEL_J, LABEL_U


def test_permutation_invariance_metrics() -> None:
    gt = np.array([[1, 1, 2, 2], [1, 1, 2, 2], [3, 3, 3, 3], [3, 3, 3, 3]])
    # Permutation arbitraire des etiquettes
    pred = np.where(gt == 1, 9, np.where(gt == 2, 4, 0))
    miou, per_cls, _ = hungarian_miou(pred, gt)
    assert miou == pytest.approx(1.0)
    assert all(v == pytest.approx(1.0) for v in per_cls.values())
    assert adjusted_rand_index(pred, gt) == pytest.approx(1.0)
    assert normalized_mutual_info(pred, gt) == pytest.approx(1.0)

    ev = evaluate_segmentation(pred, gt)
    assert ev["k_pred"] == 3
    assert ev["k_true"] == 3
    assert ev["k_abs_err"] == 0
    assert ev["boundary"]["f1"] == pytest.approx(1.0)


def test_oversegmentation_and_boundary_tolerance() -> None:
    gt = np.zeros((10, 10), dtype=np.int64)
    gt[:, 5:] = 1
    pred = np.zeros((10, 10), dtype=np.int64)
    pred[:, 6:] = 1  # decale de 1 pixel
    bf0 = boundary_f1(pred, gt, tolerance_px=0)
    bf1 = boundary_f1(pred, gt, tolerance_px=1)
    assert bf0["f1"] < bf1["f1"]
    assert bf1["f1"] == pytest.approx(1.0)

    # Sur-segmentation d'un objet uniforme -> ARI == 0 ou < 1, k_diff > 0
    gt_u = np.ones((8, 8), dtype=np.int64)
    pred_u = np.zeros((8, 8), dtype=np.int64)
    pred_u[:, 4:] = 1
    ev_u = evaluate_segmentation(pred_u, gt_u)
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


def test_roc_auc_ece_and_jcu_metrics() -> None:
    scores = np.array([0.1, 0.2, 0.8, 0.9])
    y_true = np.array([False, False, True, True])
    assert binary_roc_auc(scores, y_true) == pytest.approx(1.0)
    assert binary_roc_auc(1.0 - scores, y_true) == pytest.approx(0.0)

    probs = np.array([
        [0.95, 0.03, 0.02],  # J juste
        [0.05, 0.90, 0.05],  # C juste
        [0.05, 0.05, 0.90],  # U juste
        [0.92, 0.04, 0.04],  # faux J haute confiance sur U
        [0.33, 0.33, 0.34],  # ignore
    ])
    labels = np.array([LABEL_J, LABEL_C, LABEL_U, LABEL_U, LABEL_IGNORE])
    ece = expected_calibration_error(probs, labels, n_bins=5)
    assert 0.0 <= ece <= 1.0
    m = evaluate_jcu_metrics(probs, labels)
    assert m["n_eval"] == 4
    assert m["auc_j_vs_c"] == pytest.approx(1.0)
    assert m["false_j_on_c"] == pytest.approx(0.0)
    assert m["false_jc_high_conf_on_u"] == pytest.approx(0.5)


def test_cli_parser_and_vulcan_sbatch_directives() -> None:
    parser = build_parser()
    for cmd in (
        ["smoke-t0"],
        ["smoke-t4", "--trials", "5"],
        ["overfit", "--steps", "10"],
        ["bench-sim", "--device", "cpu"],
        ["train", "--steps", "10", "--amp"],
        ["smoke-gpu", "--steps", "10"],
        ["dry-run", "--jeu", "martine", "--objet", "rock"],
    ):
        ns = parser.parse_args(cmd)
        assert ns.command == cmd[0]

    cluster_dir = Path(__file__).resolve().parent.parent / "cluster"
    for sbatch in ("smoke_t0_t6.sbatch", "train_v1.sbatch"):
        text = (cluster_dir / sbatch).read_text(encoding="utf-8")
        assert "--account=aip-hervete" in text
        assert "--gres=gpu:l40s:1" in text
        assert "--mem=" in text
        assert "$SCRATCH" in text or "${SCRATCH}" in text
        assert "MATERIALS_SEG_DATA" in text

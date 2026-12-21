"""Tests du clustering calibre sur temoins nuls et de l'evaluation exacte hors label 255."""

from __future__ import annotations

import numpy as np

from dino_relief.clustering import (
    calibrate_clustering_from_nulls,
    cluster_regions_calibrated,
    measure_null_macro_separation,
)
from dino_relief.eval_metrics import score_segmentation


def _grid_rag(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    ids = np.arange(h * w, dtype=np.int32).reshape(h, w)
    eh = np.column_stack((ids[:, :-1].ravel(), ids[:, 1:].ravel()))
    ev = np.column_stack((ids[:-1, :].ravel(), ids[1:, :].ravel()))
    edges = np.vstack((eh, ev))
    return edges, np.ones(len(edges), dtype=np.float64)


def test_calibrated_clustering_null_vs_multimaterial() -> None:
    rng = np.random.default_rng(123)
    h, w = 12, 12
    n = h * w
    d = 32
    edges, elen = _grid_rag(h, w)
    areas = np.full(n, 20.0)

    # Objet homogene (bruit faible + legere derive spatiale)
    base = rng.normal(size=d)
    base /= np.linalg.norm(base)
    drift = rng.normal(size=d)
    drift /= np.linalg.norm(drift)
    xx = np.tile(np.linspace(-1, 1, w), h)
    f_null = base[None, :] + 0.08 * xx[:, None] * drift[None, :] + 0.05 * rng.normal(size=(n, d))

    m_null = measure_null_macro_separation(f_null, areas, edges, elen)
    cfg = calibrate_clustering_from_nulls([m_null], safety_factor=1.25)

    lab_null, diag_null = cluster_regions_calibrated(f_null, areas, edges, elen, cfg)
    assert diag_null["k_pred"] == 1
    assert len(np.unique(lab_null)) == 1

    # Objet a 3 materiaux bien separes (dont 1 materiau en 2 bandes disjointes)
    protos = rng.normal(size=(3, d))
    protos /= np.linalg.norm(protos, axis=1, keepdims=True)
    gt_grid = np.zeros((h, w), dtype=np.int32)
    gt_grid[:, 3:6] = 1
    gt_grid[:, 6:9] = 2
    gt_grid[:, 9:12] = 0  # meme materiau que 0:3 (non local!)
    gt_flat = gt_grid.ravel()
    f_multi = protos[gt_flat] + 0.05 * rng.normal(size=(n, d))

    lab_multi, diag_multi = cluster_regions_calibrated(f_multi, areas, edges, elen, cfg)
    assert diag_multi["k_pred"] == 3
    # Les deux bandes disjointes du materiau 0 doivent etre regroupees ensemble !
    assert np.all(lab_multi[gt_flat == 0] == lab_multi[0])


def test_eval_metrics_excludes_255_and_enforces_coverage() -> None:
    mask = np.ones((20, 20), dtype=bool)
    mask[:2, :] = False
    gt = np.zeros((20, 20), dtype=np.int32)
    gt[2:10, :] = 1
    gt[10:18, :] = 2
    gt[18:20, :] = 255  # hors maillage, strictement exclu !

    pred = np.full((20, 20), -1, dtype=np.int32)
    pred[mask] = 0
    pred[10:18, :] = 1
    pred[18:20, :] = 0  # couvert (Q16) mais exclu de l'eval GT car gt == 255

    res = score_segmentation(pred, gt, mask)
    assert res["coverage_mask"] == 1.0
    assert res["coverage_gt"] == 1.0
    assert res["k_gt"] == 2
    assert res["n_excluded_255"] == 40
    assert res["ari"] == 1.0
    assert res["miou"] == 1.0
    assert res["miou_sym"] == 1.0
    assert res["f1_b1"]["f1"] == 1.0

"""Tests de la garde d'albedo certifiee, du Multicut et de la fusion non locale (Theoremes 1 a 4, cas T4)."""

from __future__ import annotations

import numpy as np
import pytest

from reseau_voisinage.model import build_grid_edge_coords
from reseau_voisinage.multicut import (
    certify_edges,
    compute_edge_costs,
    compute_folded_long_range_support,
    localize_corridor_random_walker,
    nonlocal_merge_regions,
    partition_cost,
    segment_with_albedo_guard,
    solve_multicut,
)
from reseau_voisinage.types import GuardConfig


def _grid(h, w, pitch_mm=0.5):
    _, uv, ln = build_grid_edge_coords(h, w)
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    coords = np.stack([yy.ravel(), xx.ravel()], -1) * pitch_mm
    return uv, ln, coords


def _set_partitions(n):
    out = []
    a = [0] * n

    def rec(i, m):
        if i == n:
            out.append(a.copy())
            return
        for k in range(m + 1):
            a[i] = k
            rec(i + 1, max(m, k + 1))

    rec(0, 0)
    return np.array(out, dtype=np.int64)


def _boundary_ok(labels, uv, cert, costs):
    la, lb = labels[uv[:, 0]], labels[uv[:, 1]]
    pairs = {}
    for e in np.nonzero(la != lb)[0]:
        key = (min(la[e], lb[e]), max(la[e], lb[e]))
        pairs.setdefault(key, []).append(e)
    for es in pairs.values():
        if not cert[es].any() or costs[es].sum() > 1e-12:
            return False
    return True


def _random_instance(rng, e):
    probs = rng.dirichlet([1.0, 1.0, 1.0], size=e)
    hot = rng.random(e) < 0.4
    probs[hot] = rng.dirichlet([8.0, 1.0, 0.5], size=int(hot.sum()))
    delta = rng.uniform(0.0, 0.3, e)
    contrast = rng.uniform(0.0, 1.0, e)
    sigma = rng.uniform(0.0, 0.05, e)
    return probs, delta, contrast, sigma


def test_judge3_counterexample_stays_positive():
    cfg = GuardConfig()
    p = np.array([[0.3, 0.1, 0.6]])
    cert = certify_edges(p, 10.0, 0.0, 0.0, 0.0, cfg)
    assert not cert[0]
    c0 = compute_edge_costs(p, cert, 1.0, 0.0, cfg=cfg)[0]
    c1 = compute_edge_costs(p, cert, 1.0, 1.0, cfg=cfg)[0]
    assert c0 == pytest.approx(0.85)
    assert c1 == pytest.approx(0.55)
    assert c1 > 0


def test_bruteforce_3x3_theorems_1_2_3():
    cfg = GuardConfig()
    uv, ln, coords = _grid(3, 3)
    parts = _set_partitions(9)
    assert len(parts) == 21147
    cutmat = (parts[:, uv[:, 0]] != parts[:, uv[:, 1]]).astype(np.float64)
    rng = np.random.default_rng(0)
    trials, exact = 240, 0
    long_pairs = np.array([[0, 8], [2, 6], [1, 7]])
    paths = [[0, 2, 8, 11], [1, 3, 9, 10], [6, 8, 9]]
    for _ in range(trials):
        e = len(uv)
        probs, delta, contrast, sigma = _random_instance(rng, e)
        cert = certify_edges(probs, delta, contrast, sigma, 0.1, cfg)
        for aa in (np.zeros(e), np.ones(e), rng.uniform(0, 1, e)):
            c = compute_edge_costs(probs, cert, ln, aa, cfg=cfg)
            assert np.all(c[~cert] >= ln[~cert] * cfg.m0 - 1e-12)
            assert np.all(c[cert] < 0)
        z = rng.normal(size=(9, 4))
        support = compute_folded_long_range_support(z, uv, cert, probs, long_pairs, paths, 0.05, cfg)
        assert np.all(support[~cert] == 0.0) and np.all(support <= cfg.s_max) and np.all(support >= 0)
        a = rng.uniform(0, 1, e)
        c = compute_edge_costs(probs, cert, ln, a, support, cfg)
        all_costs = cutmat @ c
        opt = all_costs.min()
        best = parts[int(np.argmin(all_costs))]
        assert _boundary_ok(best, uv, cert, c)
        lab, _ = solve_multicut(9, uv, c)
        cost = partition_cost(lab, uv, c)
        assert cost >= opt - 1e-9
        exact += int(cost <= opt + 1e-9)
        assert _boundary_ok(lab, uv, cert, c)
        assert set(np.unique(lab)) == set(range(lab.max() + 1))
    assert exact / trials >= 0.9, exact


def test_folded_support_drops_uncertified_paths():
    uv, _, _ = _grid(2, 2)
    probs = np.tile([0.9, 0.05, 0.05], (len(uv), 1))
    cert = np.array([False, True, False, False])
    z = np.array([[0.0, 0.0], [0.0, 0.0], [0.0, 0.0], [3.0, 0.0]])
    s = compute_folded_long_range_support(z, uv, cert, probs, np.array([[0, 3], [0, 3]]), [[0, 2], [1, 3]])
    assert s[1] == pytest.approx(min(3.0 - 0.5, GuardConfig().s_max))
    assert np.all(s[[0, 2, 3]] == 0.0)


def test_theorem4_corridor_keeps_k():
    cfg = GuardConfig()
    h = w = 10
    uv, ln, coords = _grid(h, w)
    rng = np.random.default_rng(1)
    for _ in range(15):
        e = len(uv)
        probs, delta, contrast, sigma = _random_instance(rng, e)
        cert = certify_edges(probs, delta, contrast, sigma, 0.1, cfg)
        c0 = compute_edge_costs(probs, cert, ln, None, cfg=cfg)
        lab1, _ = solve_multicut(h * w, uv, c0)
        k1 = np.unique(lab1).size
        for a in (np.zeros(e), np.ones(e), rng.uniform(0, 1, e), (rng.random(e) < 0.5).astype(float)):
            ca = compute_edge_costs(probs, cert, ln, a, cfg=cfg)
            lab2 = localize_corridor_random_walker(h * w, uv, lab1, cert, ca, coords, cfg)
            assert np.unique(lab2).size == k1
            assert lab2.min() >= 0


def _edges_crossing(uv, labels_gt):
    return labels_gt[uv[:, 0]] != labels_gt[uv[:, 1]]


def _probs_for(boundary):
    p = np.tile([0.05, 0.9, 0.05], (len(boundary), 1))
    p[boundary] = [0.9, 0.05, 0.05]
    return p


def test_t4_ramp_not_split():
    h = w = 16
    uv, ln, coords = _grid(h, w)
    probs = np.tile([0.05, 0.9, 0.05], (len(uv), 1))
    t = np.linspace(0.0, 1.2, w)[None, :].repeat(h, 0).ravel()
    z = np.stack([np.cos(t), np.sin(t), np.zeros_like(t)], -1)
    rng = np.random.default_rng(0)
    res = segment_with_albedo_guard(probs, uv, ln, coords, z, delta_e=0.0,
                                    albedo_contrast=rng.uniform(0, 1, len(uv)), grid_shape=(h, w))
    assert res.k_stage1 == 1 and res.k_final == 1
    assert res.labels_final.shape == (h, w)


def test_t4_narrow_strip_preserved_by_veto():
    h = w = 32
    uv, ln, coords = _grid(h, w)
    gt = np.zeros((h, w), dtype=np.int64)
    gt[13:19] = 1
    gt_flat = gt.ravel()
    bnd = _edges_crossing(uv, gt_flat)
    probs = _probs_for(bnd)
    z = np.tile([1.0, 0.0, 0.0], (h * w, 1))
    rng = np.random.default_rng(2)
    res = segment_with_albedo_guard(probs, uv, ln, coords, z, delta_e=np.where(bnd, 1.0, 0.0),
                                    albedo_contrast=rng.uniform(0, 1, len(uv)), grid_shape=(h, w))
    lab = res.labels_final
    strip_lab = np.bincount(lab[gt == 1]).argmax()
    pred = lab == strip_lab
    iou = (pred & (gt == 1)).sum() / (pred | (gt == 1)).sum()
    assert iou > 0.8, iou
    assert res.k_stage1 == 3
    assert res.k_final == 2
    assert (lab >= 0).all()


def test_t4_disjoint_regions_same_descriptor_merge():
    h = w = 24
    uv, ln, coords = _grid(h, w)
    gt = np.zeros((h, w), dtype=np.int64)
    gt[:, 8:16] = 1
    gt[:, 16:] = 2
    gt_flat = gt.ravel()
    bnd = _edges_crossing(uv, gt_flat)
    z = np.where((gt_flat == 1)[:, None], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0])
    res = segment_with_albedo_guard(_probs_for(bnd), uv, ln, coords, z, delta_e=np.where(bnd, 1.0, 0.0),
                                    grid_shape=(h, w))
    lab = res.labels_final
    assert res.k_stage1 == 3
    assert res.k_final == 2
    assert lab[0, 0] == lab[0, -1] != lab[0, 10]


def test_nonlocal_islands_attach_unless_vetoed():
    cfg = GuardConfig()
    h = w = 24
    uv, ln, coords = _grid(h, w, pitch_mm=1.0)
    gt = np.zeros((h, w), dtype=np.int64)
    gt[:, 12:] = 1
    gt[2:4, 2:4] = 2
    gt[16:18, 2:4] = 3
    z = np.where((gt.ravel() == 1)[:, None], [0.0, 1.0], [1.0, 0.0])
    z[gt.ravel() == 2] = [-1.0, 0.0]
    z[gt.ravel() == 3] = [0.0, -1.0]
    cert = np.zeros(len(uv), dtype=bool)
    island3 = (gt.ravel()[uv[:, 0]] == 3) ^ (gt.ravel()[uv[:, 1]] == 3)
    cert[island3] = True
    probs = np.tile([0.05, 0.9, 0.05], (len(uv), 1))
    lab = nonlocal_merge_regions(gt.ravel(), z, uv, cert, probs, coords, cfg).reshape(h, w)
    assert lab[2, 2] == lab[0, 0]
    assert lab[16, 2] != lab[0, 0]
    assert lab[0, 0] != lab[0, 20]

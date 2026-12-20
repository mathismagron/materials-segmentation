"""Tests du reseau V1 SharedPyrStencilNet et des pertes."""

from __future__ import annotations

import math

import numpy as np
import pytest
import torch

from reseau_voisinage.model import (
    SetConv2DBlock,
    SharedPyrStencilNet,
    build_grid_edge_coords,
    compute_training_loss,
    estimate_kappa_obj,
)
from reseau_voisinage.types import (
    LABEL_C,
    LABEL_IGNORE,
    LABEL_J,
    LABEL_U,
    NUM_GROUPS,
    BarrierOutput,
    ChartBatch,
    ModelConfig,
)


def _small_cfg() -> ModelConfig:
    return ModelConfig(dropout=0.0)


def _toy(b=2, k=6, h=16, w=16, seed=0, stride=2):
    g = torch.Generator().manual_seed(seed)
    feats = torch.randn(b, k, 8, h, w, generator=g)
    valid = torch.rand(b, k, h, w, generator=g) > 0.1
    feats[:, :, 4] = valid.float()
    feats = feats * valid.unsqueeze(2)
    geom = torch.randn(b, k, 10, generator=g)
    ec, uv, ln = build_grid_edge_coords(h, w, stride)
    return feats, valid, geom, ec.expand(b, -1, -1).contiguous(), uv


def _batch_for(feats, valid, geom, ec, labels=None, seed=0):
    b, k, _, h, w = feats.shape
    g = torch.Generator().manual_seed(seed)
    e = ec.shape[1]
    if labels is None:
        labels = torch.randint(-1, 3, (b, e), generator=g)
    mat = torch.zeros(b, h, w, dtype=torch.long)
    mat[:, :, w // 2:] = 1
    mat[:, : h // 4] = -1
    batch = ChartBatch(
        radiance=torch.zeros(b, k, 3, h, w), irradiance=torch.ones(b, k, h, w),
        light_dirs=torch.zeros(b, k, 3, h, w), view_dirs=torch.zeros(b, k, 3, h, w),
        normals_mesh=torch.zeros(b, 3, h, w), valid_mask=valid, led_ids=torch.arange(k).repeat(b, 1),
        view_ids=torch.zeros(b, k, dtype=torch.long), geom_film=geom, kappa=torch.ones(b), edge_coords=ec,
        edge_labels=labels, edge_jump_target=torch.randn(b, e, generator=g),
        edge_slope_target=torch.randn(b, e, generator=g), site_material_ids=mat,
        group_ids=torch.tensor([0, 3])[:b], is_recolor_positive=torch.tensor([True, False])[:b],
    )
    bo = BarrierOutput(
        features=feats, residual=feats[:, :, :3], albedo_hat=torch.zeros(b, 3, h, w),
        normal_hat=torch.zeros(b, 3, h, w), micro_slope=feats[:, 0, 5:7], shadow_mad=feats[:, 0, 7:8],
        leverage=feats[:, :, 3],
    )
    return batch, bo


def test_build_grid_edges():
    ec, uv, ln = build_grid_edge_coords(4, 5)
    assert ec.shape == (1, 4 * 4 + 3 * 5, 4)
    assert uv.shape == (31, 2) and uv.dtype == np.int64 and ln.dtype == np.float64
    h_edge = ec[0, 0].tolist()
    assert h_edge == [0.0, 0.5, 0.0, 1.0]
    assert set(map(tuple, ec[0, :, 2:].tolist())) == {(0.0, 1.0), (1.0, 0.0)}
    ec2, uv2, ln2 = build_grid_edge_coords(8, 8, stride=2)
    assert uv2.max() == 15 and np.all(ln2 == 2.0)


def test_setconv_block_any_k():
    blk = SetConv2DBlock(8, 32)
    for k in (1, 3, 45):
        x = torch.randn(2, k, 8, 6, 6)
        m = torch.ones(2, k, 1, 6, 6)
        y = blk(x, m, torch.randn(2, k, 10))
        assert y.shape == (2, k, 32, 6, 6) and torch.isfinite(y).all()


def test_output_shapes_and_symmetry():
    torch.manual_seed(0)
    net = SharedPyrStencilNet(_small_cfg()).eval()
    feats, valid, geom, ec, _ = _toy()
    b, k, _, h, w = feats.shape
    with torch.no_grad():
        out = net(feats, valid, geom, ec)
        ec_flip = ec.clone()
        ec_flip[..., 2:] = -ec_flip[..., 2:]
        out_f = net(feats, valid, geom, ec_flip)
    e = ec.shape[1]
    assert out.logits_jcu.shape == (b, e, 3)
    assert out.probs_jcu.shape == (b, e, 3)
    assert out.jump_pred.shape == (b, e, 1) and out.slope_pred.shape == (b, e, 1)
    assert out.site_descriptors.shape == (b, 32, h, w)
    assert torch.allclose(out.probs_jcu.sum(-1), torch.ones(b, e), atol=1e-5)
    assert torch.allclose(out.site_descriptors.norm(dim=1), torch.ones(b, h, w), atol=1e-4)
    assert torch.allclose(out.logits_jcu, out_f.logits_jcu, atol=1e-5)
    assert torch.allclose(out.jump_pred, out_f.jump_pred, atol=1e-5)
    assert torch.allclose(out.slope_pred, out_f.slope_pred, atol=1e-5)
    assert out.pred_mean is None


@pytest.mark.parametrize("m_leds", [12, 45])
def test_any_number_of_leds_same_weights(m_leds):
    torch.manual_seed(0)
    net = SharedPyrStencilNet(_small_cfg()).eval()
    feats, valid, geom, ec, _ = _toy(b=1, k=m_leds, h=12, w=12)
    with torch.no_grad():
        out = net(feats, valid, geom, ec, compute_predictive=True, holdout_seed=1)
    assert torch.isfinite(out.logits_jcu).all() and torch.isfinite(out.site_descriptors).all()
    kh = out.pred_mask.shape[1]
    assert kh == max(1, round(0.3 * m_leds))
    assert out.pred_mean.shape == (1, kh, 3, 12, 12)
    assert (out.pred_scale > 0).all()


def test_holdout_hides_observations_from_trunk():
    torch.manual_seed(0)
    net = SharedPyrStencilNet(_small_cfg()).eval()
    feats, valid, geom, ec, _ = _toy(b=1, k=5, h=8, w=8)
    valid[:] = True
    with torch.no_grad():
        out = net(feats, valid, geom, ec, compute_predictive=True, holdout_seed=3)
        idx = out.pred_mask[0]
        feats2 = feats.clone()
        feats2[0, idx] = 1e3
        out2 = net(feats2, valid, geom, ec, compute_predictive=True, holdout_seed=3)
    assert torch.allclose(out.logits_jcu, out2.logits_jcu, atol=1e-5)
    assert torch.allclose(out.pred_mean, out2.pred_mean, atol=1e-5)


def test_single_observation_and_empty_masks():
    torch.manual_seed(0)
    net = SharedPyrStencilNet(_small_cfg()).eval()
    feats, valid, geom, ec, _ = _toy(b=1, k=1, h=8, w=8)
    with torch.no_grad():
        out = net(feats, valid, geom, ec, compute_predictive=True)
        assert out.pred_mean is None and torch.isfinite(out.logits_jcu).all()
        out0 = net(feats * 0, valid & False, geom, ec)
    assert torch.isfinite(out0.logits_jcu).all() and torch.isfinite(out0.site_descriptors).all()


def test_gradients_finite_and_scale_head_detached():
    torch.manual_seed(0)
    net = SharedPyrStencilNet(_small_cfg()).train()
    feats, valid, geom, ec, _ = _toy(b=2, k=6, h=16, w=16)
    batch, bo = _batch_for(feats, valid, geom, ec)
    pred = net(feats, valid, geom, ec, compute_predictive=True, holdout_seed=0)
    pred_r = net(feats * 1.01, valid, geom, ec, compute_predictive=True, holdout_seed=0)
    loss, metrics = compute_training_loss(pred, batch, bo, pred_recol=pred_r)
    loss.backward()
    assert math.isfinite(metrics["loss_total"])
    for key in ("loss_jcu", "loss_inv", "loss_delta", "loss_pred", "loss_z"):
        assert metrics[key] > 0.0, key
    n_nonzero = 0
    for name, p in net.named_parameters():
        assert p.grad is not None, name
        assert torch.isfinite(p.grad).all(), name
        n_nonzero += int(p.grad.abs().sum() > 0)
    assert n_nonzero == len(list(net.parameters()))

    net.zero_grad(set_to_none=True)
    pred = net(feats, valid, geom, ec, compute_predictive=True, holdout_seed=0)
    pred.pred_scale.sum().backward()
    for p in net.trunk_parameters():
        assert p.grad is None or p.grad.abs().sum() == 0
    assert any(p.grad is not None and p.grad.abs().sum() > 0 for p in net.scale_head_parameters())


def test_loss_without_targets_or_classes_has_no_nan():
    torch.manual_seed(0)
    net = SharedPyrStencilNet(_small_cfg())
    feats, valid, geom, ec, _ = _toy(b=2, k=4, h=8, w=8)
    labels = torch.full((2, ec.shape[1]), LABEL_IGNORE)
    batch, bo = _batch_for(feats, valid, geom, ec, labels=labels)
    batch.site_material_ids = torch.full((2, 8, 8), -1)
    batch.is_recolor_positive = torch.tensor([False, False])
    pred = net(feats, valid, geom, ec)
    loss, metrics = compute_training_loss(pred, batch, bo)
    assert torch.isfinite(loss) and loss.requires_grad
    loss.backward()
    labels = torch.full((2, ec.shape[1]), LABEL_C)
    batch, bo = _batch_for(feats, valid, geom, ec, labels=labels)
    qw = torch.ones(NUM_GROUPS) / NUM_GROUPS
    loss, metrics = compute_training_loss(net(feats, valid, geom, ec), batch, bo, group_weights=qw)
    assert torch.isfinite(loss)
    assert abs(float(qw.sum()) - 1.0) < 1e-6 and qw[0] > qw[1]


def test_overfit_one_minibatch():
    torch.manual_seed(0)
    net = SharedPyrStencilNet(_small_cfg()).train()
    feats, valid, geom, ec, _ = _toy(b=2, k=5, h=12, w=12, stride=1)
    valid[:] = True
    valid[:, :, :3] = False
    feats[:, :, 0:3] = 0.1 * feats[:, :, 0:3]
    feats[:, :, 0:3, :, 6:] += 1.0
    feats[:, :, 4] = valid.float()
    feats = feats * valid.unsqueeze(2)
    y, x = ec[0, :, 0], ec[0, :, 1]
    lab = torch.full_like(y, LABEL_C, dtype=torch.long)
    lab[(x - 5.5).abs() < 1e-3] = LABEL_J
    lab[y < 3.0] = LABEL_U
    labels = lab.repeat(2, 1)
    batch, bo = _batch_for(feats, valid, geom, ec, labels=labels)
    opt = torch.optim.Adam(net.parameters(), lr=1e-3)
    first = last = None
    for step in range(40):
        opt.zero_grad()
        pred = net(feats, valid, geom, ec, compute_predictive=True, holdout_seed=step % 3)
        loss, metrics = compute_training_loss(pred, batch, bo)
        assert torch.isfinite(loss)
        loss.backward()
        opt.step()
        if first is None:
            first = metrics["loss_jcu"]
        last = metrics["loss_jcu"]
    assert last < 0.5 * first, (first, last)


def test_estimate_kappa_obj():
    g = torch.Generator().manual_seed(0)
    mu = torch.zeros(1, 2, 3, 8, 8)
    s = torch.ones_like(mu)
    x = torch.randn(mu.shape, generator=g)
    valid = torch.ones_like(mu, dtype=torch.bool)
    k1 = estimate_kappa_obj(mu, s, x, valid, ref_median_z2=0.4549)
    k3 = estimate_kappa_obj(mu, s, 3 * x, valid, ref_median_z2=0.4549)
    assert 1.0 <= k1 < 1.2
    assert 2.6 < k3 < 3.4
    assert estimate_kappa_obj(mu, s, x, valid & False) == 1.0

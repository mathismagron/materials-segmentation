"""Tests de la barriere physique F1 sur scenes synthetiques analytiques."""

from __future__ import annotations

import math

import numpy as np
import pytest
import torch

from reseau_voisinage.barrier import (
    PhysicalBarrier,
    _box_blur,
    calibrate_led_gains,
    compute_barrier_diagnostics,
    compute_oren_nayar_shape,
    compute_principled_attenuation,
    extract_micro_slope,
    project_diffuse_barrier,
    refine_normals_gn,
)
from reseau_voisinage.types import BarrierConfig, ChartBatch

DT = torch.float64


def _norm(x: torch.Tensor, dim: int) -> torch.Tensor:
    return x / x.norm(dim=dim, keepdim=True).clamp_min(1e-12)


def _scene(h=16, w=16, n_views=1, n_leds=12, pix=0.25, seed=0, cam_dist=450.0):
    """Patch plan z = 0, cameras sur une calotte, LED solidaires de la camera (dome, P8 : M libre)."""
    g = np.random.default_rng(seed)
    ys, xs = np.meshgrid((np.arange(h) - h / 2) * pix, (np.arange(w) - w / 2) * pix, indexing="ij")
    pts = np.stack([xs, ys, np.zeros_like(xs)], -1)
    led_local = []
    for m in range(n_leds):
        r = g.uniform(80.0, 380.0)
        a = 2 * math.pi * m / n_leds + g.uniform(-0.2, 0.2)
        led_local.append((r * math.cos(a), r * math.sin(a), g.uniform(-60.0, 20.0)))
    led_local = np.array(led_local)
    l_all, v_all, e_all, lid, vid = [], [], [], [], []
    for v in range(n_views):
        el = math.radians(55.0 + 30.0 * (v / max(n_views - 1, 1)) if n_views > 1 else 90.0)
        az = 2 * math.pi * v / max(n_views, 1) + 0.3
        fwd = -np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
        cam = -fwd * cam_dist
        up = np.array([0.0, 0.0, 1.0]) if abs(fwd[2]) < 0.95 else np.array([1.0, 0.0, 0.0])
        right = np.cross(fwd, up)
        right /= np.linalg.norm(right)
        up2 = np.cross(right, fwd)
        for m in range(n_leds):
            p = cam + led_local[m, 0] * right + led_local[m, 1] * up2 + led_local[m, 2] * fwd
            dvec = p[None, None] - pts
            dist = np.linalg.norm(dvec, axis=-1, keepdims=True)
            l_all.append(dvec / dist)
            e_all.append(1.0e5 / dist[..., 0] ** 2)
            cv = cam[None, None] - pts
            v_all.append(cv / np.linalg.norm(cv, axis=-1, keepdims=True))
            lid.append(m)
            vid.append(v)
    ld = torch.tensor(np.stack(l_all), dtype=DT).permute(0, 3, 1, 2).unsqueeze(0)
    vd = torch.tensor(np.stack(v_all), dtype=DT).permute(0, 3, 1, 2).unsqueeze(0)
    ee = torch.tensor(np.stack(e_all), dtype=DT).unsqueeze(0)
    return ld, vd, ee, torch.tensor([lid]), torch.tensor([vid])


def _ggx(n, ld, vd, rough, f0=0.04):
    nn_ = n.unsqueeze(1)
    hv = _norm(ld + vd, 2)
    nl = (ld * nn_).sum(2)
    nv = (vd * nn_).sum(2).clamp_min(1e-4)
    nh = (hv * nn_).sum(2).clamp_min(0)
    vh = (vd * hv).sum(2).clamp(0, 1)
    a = rough * rough
    a2 = a * a
    dd = a2 / (math.pi * (nh * nh * (a2 - 1) + 1) ** 2)
    k = a / 2
    nlc = nl.clamp_min(1e-4)
    gg = (nlc / (nlc * (1 - k) + k)) * (nv / (nv * (1 - k) + k))
    fr = f0 + (1 - f0) * (1 - vh) ** 5
    return dd * gg * fr / (4 * nlc * nv) * nl.clamp_min(0)


def _render(n_true, ld, ee, rho, spec_rgb=None, spec_shape=None):
    cos = (ld * n_true.unsqueeze(1)).sum(2).clamp_min(0)
    y = rho.unsqueeze(1) * (ee * cos).unsqueeze(2)
    if spec_shape is not None:
        y = y + spec_rgb.view(1, 1, 3, 1, 1) * (ee * spec_shape).unsqueeze(2)
    return y


def _tilt_normals(h, w, ang_x, ang_y):
    n = torch.stack([torch.tan(ang_x), torch.tan(ang_y), torch.ones(h, w, dtype=DT)], 0)
    return _norm(n, 0).unsqueeze(0)


@pytest.mark.parametrize("m_leds", [12, 45])
def test_gains_recovered_within_2_percent(m_leds):
    h = w = 16
    ld, vd, ee, lid, vid = _scene(h, w, n_views=2, n_leds=m_leds, seed=m_leds)
    g = torch.Generator().manual_seed(m_leds)
    gains = 0.8 + 0.4 * torch.rand(m_leds, generator=g, dtype=DT)
    ax = (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.6
    ay = (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.6
    n = _tilt_normals(h, w, ax, ay)
    rho = 0.1 + 0.8 * torch.rand(1, 3, h, w, generator=g, dtype=DT)
    glossy = (torch.rand(h, w, generator=g, dtype=DT) < 0.25).to(DT)
    spec = _ggx(n, ld, vd, 0.6) + glossy * _ggx(n, ld, vd, 0.2)
    y = _render(n, ld, ee, rho, torch.tensor([0.04, 0.04, 0.04], dtype=DT), spec)
    y = y * gains[lid[0]].view(1, -1, 1, 1, 1)
    y = y * (1 + 0.003 * torch.randn(y.shape, generator=g, dtype=DT))
    valid = torch.ones(1, ld.shape[1], h, w, dtype=torch.bool)
    y_cal, g_hat, w_hat = calibrate_led_gains(y.float(), ee.float(), ld.float(), n.float(), valid, lid)
    assert g_hat.shape == (1, m_leds) and w_hat.shape == (1, m_leds)
    gt = gains / torch.exp(torch.log(gains).mean())
    est = g_hat[0].double() / torch.exp(torch.log(g_hat[0].double()).mean())
    err = ((est - gt).abs() / gt).max().item()
    assert err <= 0.02, err
    assert torch.isfinite(y_cal).all()


def test_gains_ignore_invalid_ids_and_missing_leds():
    h = w = 8
    ld, vd, ee, lid, vid = _scene(h, w, n_views=1, n_leds=6)
    lid = lid.clone()
    lid[0, 0] = -1
    lid[0, 1] = 9
    n = _tilt_normals(h, w, torch.zeros(h, w, dtype=DT), torch.zeros(h, w, dtype=DT))
    rho = torch.full((1, 3, h, w), 0.5, dtype=DT)
    y = _render(n, ld, ee, rho).float()
    valid = torch.ones(1, 6, h, w, dtype=torch.bool)
    y_cal, g_hat, _ = calibrate_led_gains(y, ee.float(), ld.float(), n.float(), valid, lid)
    assert g_hat.shape == (1, 10)
    assert torch.allclose(g_hat[0, [0, 6, 7, 8]], torch.ones(4))
    assert torch.isfinite(y_cal).all() and torch.isfinite(g_hat).all()


def test_gn_channel_scale_invariance_and_albedo():
    h = w = 16
    ld, vd, ee, lid, vid = _scene(h, w, n_views=1, n_leds=20)
    g = torch.Generator().manual_seed(3)
    n_true = _tilt_normals(h, w, (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.3,
                           (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.3)
    n_mesh = _tilt_normals(h, w, torch.full((h, w), 0.05, dtype=DT), torch.zeros(h, w, dtype=DT))
    rho = 0.1 + 0.8 * torch.rand(1, 3, h, w, generator=g, dtype=DT)
    y = _render(n_true, ld, ee, rho, torch.tensor([0.05, 0.05, 0.05], dtype=DT), _ggx(n_true, ld, vd, 0.25))
    valid = torch.ones(1, 20, h, w, dtype=torch.bool)
    lam = torch.tensor([2.0, 0.5, 7.0], dtype=DT).view(1, 1, 3, 1, 1)
    n1, a1 = refine_normals_gn(y, ee, ld, n_mesh, valid, 0.25)
    n2, a2 = refine_normals_gn(y * lam, ee, ld, n_mesh, valid, 0.25)
    assert torch.allclose(n1, n2, atol=1e-9)
    assert torch.allclose(a2, a1 * lam.view(1, 3, 1, 1), rtol=1e-8, atol=1e-12)
    assert n1.dtype == DT and torch.isfinite(n1).all()


def test_gn_corrects_slow_drift_and_keeps_weave_out():
    h = w = 48
    pix = 0.25
    ld, vd, ee, lid, vid = _scene(h, w, n_views=1, n_leds=30, pix=pix)
    yy, xx = torch.meshgrid(torch.arange(h, dtype=DT), torch.arange(w, dtype=DT), indexing="ij")
    amp = math.radians(8.0)
    weave_x = amp * torch.sin(2 * math.pi * xx * pix / 1.0)
    weave_y = amp * torch.sin(2 * math.pi * yy * pix / 1.0)
    tilt = math.radians(3.0)
    n_true = _tilt_normals(h, w, weave_x + tilt, weave_y)
    n_smooth = _tilt_normals(h, w, torch.full((h, w), tilt, dtype=DT), torch.zeros(h, w, dtype=DT))
    n_mesh = _tilt_normals(h, w, torch.zeros(h, w, dtype=DT), torch.zeros(h, w, dtype=DT))
    rho = torch.full((1, 3, h, w), 0.6, dtype=DT)
    y = _render(n_true, ld, ee, rho)
    valid = torch.ones(1, 30, h, w, dtype=torch.bool)
    nh, _ = refine_normals_gn(y, ee, ld, n_mesh, valid, pix)
    sl = slice(10, -10)
    ang = lambda a, b: torch.rad2deg(torch.acos((a * b).sum(1).clamp(-1, 1)))[0, sl, sl]
    err_hat = ang(nh, n_smooth).mean().item()
    err_mesh = ang(n_mesh, n_smooth).mean().item()
    assert err_hat < 0.35 * err_mesh, (err_hat, err_mesh)
    hf = nh - _box_blur(nh, 2)
    hf_true = n_true - _box_blur(n_true, 2)
    ratio = hf[0, :2, sl, sl].norm(dim=0).mean() / hf_true[0, :2, sl, sl].norm(dim=0).mean()
    assert ratio.item() < 0.1, ratio.item()


def _multiview_geometry(h=6, w=6, n_views=6, n_leds=15):
    ld, vd, ee, lid, vid = _scene(h, w, n_views=n_views, n_leds=n_leds, seed=11)
    g = torch.Generator().manual_seed(5)
    n = _tilt_normals(h, w, (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.8,
                      (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.8)
    return n, ld, vd, ee, lid, vid


def test_diagnostics_multiview_leak_and_retention():
    n, ld, vd, ee, _, _ = _multiview_geometry()
    diag = compute_barrier_diagnostics(n, ld, vd, ee)
    assert diag["basis_cols"] == 3.0
    assert diag["eps_d_nominal"] <= 0.005, diag
    assert 0.0 < diag["ret_satin"] <= 1.0 and 0.0 < diag["ret_mat_large"] <= 1.0
    assert diag["kappa_d"] > 0.0
    diag4 = compute_barrier_diagnostics(n, ld, vd, ee, use_fallback_4th_col=True)
    assert diag4["basis_cols"] == 4.0
    assert diag4["eps_d_hard"] <= diag["eps_d_hard"] + 1e-12
    diag1 = compute_barrier_diagnostics(n, ld, vd, ee, single_view=True)
    assert diag1["basis_cols"] == 1.0
    assert all(math.isfinite(v) for v in {**diag, **diag4, **diag1}.values())


@pytest.mark.parametrize("f_metal", [(1.0, 0.77, 0.34), (0.56, 0.57, 0.58)])
def test_projector_preserves_metal_chromaticity(f_metal):
    n, ld, vd, ee, lid, vid = _multiview_geometry()
    h, w = n.shape[-2:]
    g = torch.Generator().manual_seed(2)
    rho = 0.05 + 0.5 * torch.rand(1, 3, h, w, generator=g, dtype=DT)
    fm = torch.tensor(f_metal, dtype=DT)
    y = _render(n, ld, ee, rho, fm, _ggx(n, ld, vd, 0.2, f0=1.0))
    valid = torch.ones(1, ld.shape[1], h, w, dtype=torch.bool)
    res, lev, alb, cols = project_diffuse_barrier(y, ee, ld, vd, n, valid, vid)
    assert int(cols[0]) == 3
    mag = res.abs().sum(dim=(1, 3, 4))[0]
    chroma = mag / mag[0]
    assert torch.allclose(chroma, fm / fm[0], rtol=1e-6), chroma
    assert lev.min() >= -1e-9 and lev.max() <= 1 + 1e-9
    y2 = _render(n, ld, ee, rho)
    res2, _, alb2, _ = project_diffuse_barrier(y2, ee, ld, vd, n, valid, vid)
    assert res2.abs().max() <= 1e-5 * y2.abs().max()


def test_projector_identical_under_recoloring():
    n, ld, vd, ee, lid, vid = _multiview_geometry()
    h, w = n.shape[-2:]
    spec = _ggx(n, ld, vd, 0.3)
    s_rgb = torch.tensor([0.04, 0.04, 0.04], dtype=DT)
    rho1 = torch.full((1, 3, h, w), 0.2, dtype=DT)
    rho2 = torch.rand(1, 3, h, w, generator=torch.Generator().manual_seed(9), dtype=DT)
    valid = torch.ones(1, ld.shape[1], h, w, dtype=torch.bool)
    r1, l1, _, _ = project_diffuse_barrier(_render(n, ld, ee, rho1, s_rgb, spec), ee, ld, vd, n, valid, vid)
    r2, l2, _, _ = project_diffuse_barrier(_render(n, ld, ee, rho2, s_rgb, spec), ee, ld, vd, n, valid, vid)
    assert torch.allclose(l1, l2)
    assert torch.allclose(r1, r2, rtol=0.0, atol=1e-5 * float(rho2.max()) * float(ee.max()))


def _micro_norm(n_true, rho, spec_rgb, spec_shape, ld, ee, pix):
    h, w = n_true.shape[-2:]
    y = _render(n_true, ld, ee, rho, spec_rgb, spec_shape)
    n_flat = _tilt_normals(h, w, torch.zeros(h, w, dtype=DT), torch.zeros(h, w, dtype=DT))
    valid = torch.ones(1, ld.shape[1], h, w, dtype=torch.bool)
    g_hat, mad, mv = extract_micro_slope(y, ee, ld, n_flat, valid, pix)
    sl = slice(4, -4)
    assert torch.isfinite(g_hat).all() and torch.isfinite(mad).all()
    return g_hat[0, :, sl, sl].norm(dim=0).mean().item(), mad[0, 0, sl, sl].mean().item(), mv


@pytest.mark.parametrize("rough", [0.15, 0.35])
def test_lemma_f1_4_varnished_print_has_no_fake_relief(rough):
    h = w = 40
    pix = 0.25
    ld, vd, ee, lid, vid = _scene(h, w, n_views=1, n_leds=30, pix=pix)
    yy, xx = torch.meshgrid(torch.arange(h), torch.arange(w), indexing="ij")
    flat = _tilt_normals(h, w, torch.zeros(h, w, dtype=DT), torch.zeros(h, w, dtype=DT))
    checker = (((yy // 3) + (xx // 5)) % 2).to(DT)
    rho_print = torch.stack([0.05 + 0.85 * checker, 0.9 - 0.85 * checker, 0.05 + 0.85 * (yy % 7 < 3).to(DT)])
    rho_print = rho_print.unsqueeze(0)
    s_rgb = torch.tensor([1.0, 1.0, 1.0], dtype=DT)
    g_print, mad_print, _ = _micro_norm(flat, rho_print, s_rgb, _ggx(flat, ld, vd, rough), ld, ee, pix)

    amp = math.radians(10.0)
    wx = amp * torch.sin(2 * math.pi * xx.to(DT) * pix / 1.0)
    wy = amp * torch.cos(2 * math.pi * yy.to(DT) * pix / 1.0)
    weave = _tilt_normals(h, w, wx, wy)
    rho_w = torch.full((1, 3, h, w), 0.5, dtype=DT)
    g_weave, mad_weave, mv = _micro_norm(weave, rho_w, s_rgb, _ggx(weave, ld, vd, rough), ld, ee, pix)
    assert g_weave > 0.05, g_weave
    assert g_print < 0.05 * g_weave, (g_print, g_weave)
    assert mad_print < 0.05 * mad_weave + 1e-9, (mad_print, mad_weave)
    assert mv.mean() > 0.9


def test_oren_nayar_and_principled_are_finite_at_singularities():
    n = torch.tensor([0.0, 0.0, 1.0], dtype=DT)
    dirs = torch.tensor([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.6, 0.0, 0.8], [0.0, 1.0, 1e-9]], dtype=DT)
    for l in dirs:
        for v in dirs:
            f = compute_oren_nayar_shape(n, l, v)
            assert torch.isfinite(f) and f >= 0
    a = compute_principled_attenuation(torch.tensor([-0.5, 0.0, 0.5, 1.0, 2.0]))
    assert torch.allclose(a[[0, 1]], torch.zeros(2), atol=1e-7)
    assert torch.allclose(a[[3, 4]], torch.full((2,), 0.96))


def _batch(h=12, w=12, n_views=2, n_leds=8, pad=2, seed=0):
    ld, vd, ee, lid, vid = _scene(h, w, n_views=n_views, n_leds=n_leds, seed=seed)
    k = ld.shape[1]
    g = torch.Generator().manual_seed(seed)
    n = _tilt_normals(h, w, (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.4,
                      (torch.rand(h, w, generator=g, dtype=DT) - 0.5) * 0.4)
    rho = 0.1 + 0.8 * torch.rand(1, 3, h, w, generator=g, dtype=DT)
    y = _render(n, ld, ee, rho, torch.tensor([0.04] * 3, dtype=DT), _ggx(n, ld, vd, 0.3))
    valid = torch.ones(1, k, h, w, dtype=torch.bool)
    valid[:, :, :3, :3] = False
    valid[:, ::3, 5:8, :] = False
    lid = lid.clone()
    vid = vid.clone()
    if pad:
        lid[0, -pad:] = -1
        vid[0, -pad:] = -1
        y[:, -pad:] = 0.0
    return ChartBatch(
        radiance=y.float(), irradiance=ee.float(), light_dirs=ld.float(), view_dirs=vd.float(),
        normals_mesh=n.float(), valid_mask=valid, led_ids=lid, view_ids=vid,
        geom_film=torch.zeros(1, k, 10), kappa=torch.ones(1), pixel_size_mm=0.25,
        radiance_recol=(y * torch.tensor([0.5, 1.5, 1.0], dtype=DT).view(1, 1, 3, 1, 1)).float(),
    )


def test_physical_barrier_features_finite_with_partial_masks():
    batch = _batch()
    barrier = PhysicalBarrier()
    out = barrier(batch)
    b, k, _, h, w = batch.radiance.shape
    assert out.features.shape == (b, k, 8, h, w)
    assert out.features.dtype == torch.float32
    for t in (out.features, out.residual, out.albedo_hat, out.normal_hat, out.micro_slope, out.shadow_mad,
              out.leverage, out.gains_hat):
        assert torch.isfinite(t).all()
    assert out.basis_cols.tolist() == [3]
    assert (out.features[:, -2:] == 0).all()
    assert (out.features[:, :, 4] == batch.valid_mask.float() * (batch.led_ids >= 0).float().view(b, k, 1, 1)).all()
    out_r = barrier(batch, use_recol=True, frozen_gains=out.gains_hat, frozen_normals=out.normal_hat)
    assert torch.isfinite(out_r.features).all()
    batch.valid_mask[:] = False
    out_e = barrier(batch)
    assert torch.isfinite(out_e.features).all()
    assert (out_e.features == 0).all()

"""Barriere physique F1 (Blueprint 1 V1).

Toutes les briques travaillent en PyTorch pur, sur CPU comme sur CUDA, en double precision interne puis
retournent des tenseurs float32. Aucune constante ne depend du nombre d'observations K ni du nombre de LED M (P8).

Conventions :
- `light_dirs` et `view_dirs` sont unitaires, de la surface vers la LED et vers la camera.
- Ombrage diffus de reference `d_o = E_o * max(n . l_o, 0)`, sans facteur 1/pi : `Y ~ rho * d + S`.
- Les calculs par site utilisent la disposition [B, N, K, C] avec N = H * W.
"""

from __future__ import annotations

import math

import torch
from torch import nn
import torch.nn.functional as F

from .types import BarrierConfig, BarrierOutput, ChartBatch

_DT = torch.float64
_TINY = 1e-30


def _sites5(x: torch.Tensor) -> torch.Tensor:
    b, k, c, h, w = x.shape
    return x.permute(0, 3, 4, 1, 2).reshape(b, h * w, k, c)


def _sites4(x: torch.Tensor) -> torch.Tensor:
    b, k, h, w = x.shape
    return x.permute(0, 2, 3, 1).reshape(b, h * w, k)


def _sites3(x: torch.Tensor) -> torch.Tensor:
    b, c, h, w = x.shape
    return x.permute(0, 2, 3, 1).reshape(b, h * w, c)


def _unsites5(x: torch.Tensor, h: int, w: int) -> torch.Tensor:
    b, _, k, c = x.shape
    return x.reshape(b, h, w, k, c).permute(0, 3, 4, 1, 2)


def _unsites4(x: torch.Tensor, h: int, w: int) -> torch.Tensor:
    b, _, k = x.shape
    return x.reshape(b, h, w, k).permute(0, 3, 1, 2)


def _unsites3(x: torch.Tensor, h: int, w: int) -> torch.Tensor:
    b, _, c = x.shape
    return x.reshape(b, h, w, c).permute(0, 3, 1, 2)


def _eigvalsh_min_2x2(m: torch.Tensor) -> torch.Tensor:
    """Plus petite valeur propre exacte d'une matrice symetrique 2x2 (zero workspace cuSOLVER)."""
    a = m[..., 0, 0]
    b = 0.5 * (m[..., 0, 1] + m[..., 1, 0])
    c = m[..., 1, 1]
    disc = torch.sqrt(((a - c) * (a - c) + 4.0 * b * b).clamp_min(0.0))
    return 0.5 * (a + c - disc)


def _solve_spd_2x2(m: torch.Tensor, rhs: torch.Tensor) -> torch.Tensor:
    """Resolution exacte 2x2 SPD par formule de Cramer (zero workspace cuSOLVER)."""
    a = m[..., 0, 0]
    b = 0.5 * (m[..., 0, 1] + m[..., 1, 0])
    c = m[..., 1, 1]
    det = (a * c - b * b).clamp_min(1e-30)
    x0 = (c * rhs[..., 0] - b * rhs[..., 1]) / det
    x1 = (-b * rhs[..., 0] + a * rhs[..., 1]) / det
    return torch.stack([x0, x1], dim=-1)


def _solve_spd_small(g: torch.Tensor, rhs: torch.Tensor) -> torch.Tensor:
    """Resolution SPD exacte G x = rhs par Cholesky pur PyTorch pour petite dimension q <= 4."""
    q = g.shape[-1]
    l_cols: list[list[torch.Tensor | None]] = [[None] * q for _ in range(q)]
    for i in range(q):
        for j in range(i + 1):
            s = g[..., i, j]
            for k in range(j):
                s = s - l_cols[i][k] * l_cols[j][k]
            if i == j:
                l_cols[i][j] = torch.sqrt(s.clamp_min(1e-30))
            else:
                l_cols[i][j] = s / l_cols[j][j].clamp_min(1e-30)
    y_list: list[torch.Tensor] = []
    for i in range(q):
        s = rhs[..., i, :]
        for k in range(i):
            s = s - l_cols[i][k].unsqueeze(-1) * y_list[k]
        y_list.append(s / l_cols[i][i].unsqueeze(-1).clamp_min(1e-30))
    x_list: list[torch.Tensor | None] = [None] * q
    for i in range(q - 1, -1, -1):
        s = y_list[i]
        for k in range(i + 1, q):
            s = s - l_cols[k][i].unsqueeze(-1) * x_list[k]
        x_list[i] = s / l_cols[i][i].unsqueeze(-1).clamp_min(1e-30)
    return torch.stack(x_list, dim=-2)


def _normalize(x: torch.Tensor, dim: int = -1, eps: float = 1e-12) -> torch.Tensor:
    return x / x.norm(dim=dim, keepdim=True).clamp_min(eps)


def _finite(x: torch.Tensor) -> torch.Tensor:
    return torch.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)


def _masked_nanmedian(x: torch.Tensor, mask: torch.Tensor, dim: int) -> torch.Tensor:
    y = torch.where(mask, x, torch.full_like(x, float("nan")))
    return torch.nanmedian(y, dim=dim).values


def _masked_nanquantile(x: torch.Tensor, mask: torch.Tensor, q: float, dim: int) -> torch.Tensor:
    y = torch.where(mask, x, torch.full_like(x, float("nan")))
    return torch.nanquantile(y, q, dim=dim, keepdim=True)


def _radius_px(radius_mm: float, pixel_size_mm: float) -> int:
    return max(0, int(round(float(radius_mm) / max(float(pixel_size_mm), 1e-9))))


def _box_blur(x: torch.Tensor, radius: int, mask: torch.Tensor | None = None) -> torch.Tensor:
    """Moyenne glissante carree de rayon `radius` pixels, normalisee par le masque. x : [B, C, H, W]."""
    if radius <= 0:
        return x if mask is None else x * mask.to(x.dtype)
    m = torch.ones_like(x[:, :1]) if mask is None else mask.to(x.dtype)
    k = 2 * radius + 1
    num = F.avg_pool2d(x * m, k, stride=1, padding=radius, count_include_pad=True)
    den = F.avg_pool2d(m, k, stride=1, padding=radius, count_include_pad=True)
    out = num / den.clamp_min(1e-12)
    return torch.where(den > 1e-12, out, torch.zeros_like(out))


def _tangent_frame(n: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Repere tangent orthonorme deterministe par element. n : [..., 3]."""
    ex = torch.zeros_like(n)
    ex[..., 0] = 1.0
    ey = torch.zeros_like(n)
    ey[..., 1] = 1.0
    a = torch.where(n[..., :1].abs() < 0.9, ex, ey)
    t1 = _normalize(a - (a * n).sum(-1, keepdim=True) * n)
    t2 = torch.cross(n, t1, dim=-1)
    return t1, t2


def _smooth_tangent_frame(n: torch.Tensor, site_ok: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Repere tangent lisse, sans couture : axe de reference tire de la normale moyenne du patch. n : [B, N, 3]."""
    w = site_ok.to(n.dtype).unsqueeze(-1)
    nbar = _normalize((n * w).sum(1) + 1e-12 * torch.tensor([0.0, 0.0, 1.0], dtype=n.dtype, device=n.device))
    idx = nbar.abs().argmin(dim=-1)
    e = F.one_hot(idx, 3).to(n.dtype)
    t_ref = _normalize(e - (e * nbar).sum(-1, keepdim=True) * nbar).unsqueeze(1)
    t1 = t_ref - (t_ref * n).sum(-1, keepdim=True) * n
    t1 = _normalize(t1)
    t2 = torch.cross(n, t1.expand_as(n), dim=-1)
    return t1.expand_as(n), t2


def _noise_means(noise: torch.Tensor | None, default: tuple[float, float, float], b: int,
                 device: torch.device) -> torch.Tensor:
    if noise is None:
        t = torch.tensor(default, dtype=_DT, device=device)
    else:
        t = noise.to(device=device, dtype=_DT)
    if t.dim() == 0:
        return t.expand(b)
    if t.dim() == 1 and t.shape[0] == 3:
        return t.mean().expand(b)
    if t.dim() == 1 and t.shape[0] == b:
        return t
    if t.dim() == 1:
        return t.mean().expand(b)
    return t.reshape(b, -1).mean(-1)


def calibrate_led_gains(
    radiance: torch.Tensor,
    irradiance: torch.Tensor,
    light_dirs: torch.Tensor,
    normals_mesh: torch.Tensor,
    valid_mask: torch.Tensor,
    led_ids: torch.Tensor,
    cfg: BarrierConfig | None = None,
    view_ids: torch.Tensor | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Calibration globale des gains LED par regression alternee robuste (medianes) dans le domaine log.

    Modele : log Y_{x,o,c} = u_{m(o)} + a_{x,v(o),c} + log(E_o max(n.l, 0)), avec sum_m u_m = 0.
    Si `view_ids` est fourni, `a` et les quantiles [Q20, Q70] sont calcules par (site, vue), ce qui absorbe
    exactement l'attenuation de Fresnel 1 - E_spec(theta_v) en multi-vues rasantes sans biaiser les gains LED.
    Retourne (radiance / g_hat[m(o)], g_hat [B, M], poids w_m [B, M]).
    """
    cfg = cfg or BarrierConfig()
    out_dtype = radiance.dtype
    dev = radiance.device
    b_sz, k_sz, c_sz, h, w = radiance.shape
    ids = led_ids.to(dev).long()
    vids = view_ids.to(dev).long() if view_ids is not None else None
    m_sz = max(int(ids.max().item()) + 1 if ids.numel() else 1, 1)

    y = radiance.to(_DT)
    cos = (normals_mesh.to(_DT).unsqueeze(1) * light_dirs.to(_DT)).sum(2)
    d = irradiance.to(_DT) * cos.clamp_min(0.0)
    gains = torch.ones(b_sz, m_sz, dtype=_DT, device=dev)
    weights = torch.ones(b_sz, m_sz, dtype=_DT, device=dev)

    for b in range(b_sz):
        idb = ids[b]
        obs_ok = (idb >= 0).view(k_sz, 1, 1, 1)
        base = valid_mask[b].to(dev).bool().unsqueeze(1) & obs_ok & (d[b] > 1e-12).unsqueeze(1)
        mask = base & (y[b] > 0)
        logy = torch.log(y[b].clamp_min(_TINY))
        logd = torch.log(d[b].clamp_min(_TINY)).unsqueeze(1)
        z0 = torch.where(mask, logy - logd, torch.zeros_like(logy))
        u = torch.zeros(m_sz, dtype=_DT, device=dev)
        idx_safe = idb.clamp_min(0)
        present = torch.zeros(m_sz, dtype=torch.bool, device=dev)
        for m in range(m_sz):
            present[m] = bool((mask & (idb == m).view(k_sz, 1, 1, 1)).any())
        if not bool(present.any()):
            continue

        # Regroupement par vue si disponible (et si chaque vue contient >= 4 LED pour des quantiles stables)
        use_views = False
        view_groups: list[torch.Tensor] = []
        if vids is not None:
            vb = vids[b]
            uv = torch.unique(vb[vb >= 0])
            if uv.numel() >= 2:
                groups = [(vb == v_id).view(k_sz, 1, 1, 1) for v_id in uv]
                if all(int((idb[(vb == v_id) & (idb >= 0)]).numel()) >= 4 for v_id in uv):
                    use_views = True
                    view_groups = groups

        sel = mask
        resid = torch.zeros_like(z0)
        for p in range(max(int(cfg.gain_passes), 1) + 1):
            u_obs = torch.where(idb >= 0, u[idx_safe], torch.zeros_like(u[idx_safe])).view(k_sz, 1, 1, 1)
            z = z0 - u_obs
            if use_views:
                sel = torch.zeros_like(mask)
                resid = torch.zeros_like(z0)
                for vg in view_groups:
                    vm = mask & vg
                    if not bool(vm.any()):
                        continue
                    if p == 0:
                        sv = vm
                    else:
                        q_lo = _masked_nanquantile(z, vm, cfg.gain_q_low, dim=0)
                        q_hi = _masked_nanquantile(z, vm, cfg.gain_q_high, dim=0)
                        sv = vm & (z >= q_lo - 1e-9) & (z <= q_hi + 1e-9)
                    a_sel = _masked_nanmedian(z, sv, dim=0)
                    a_all = _masked_nanmedian(z, vm, dim=0)
                    av = _finite(torch.where(torch.isnan(a_sel), a_all, a_sel))
                    resid = torch.where(vm, z0 - av.unsqueeze(0), resid)
                    sel = sel | sv
            else:
                if p == 0:
                    sel = mask
                else:
                    q_lo = _masked_nanquantile(z, mask, cfg.gain_q_low, dim=0)
                    q_hi = _masked_nanquantile(z, mask, cfg.gain_q_high, dim=0)
                    sel = mask & (z >= q_lo - 1e-9) & (z <= q_hi + 1e-9)
                a_sel = _masked_nanmedian(z, sel, dim=0)
                a_all = _masked_nanmedian(z, mask, dim=0)
                a = _finite(torch.where(torch.isnan(a_sel), a_all, a_sel))
                resid = z0 - a.unsqueeze(0)

            u_new = torch.zeros_like(u)
            for m in range(m_sz):
                if not bool(present[m]):
                    continue
                om = (idb == m).view(k_sz, 1, 1, 1)
                vals = resid[sel & om]
                if vals.numel() == 0:
                    vals = resid[mask & om]
                u_new[m] = vals.median()
            u_new[present] = u_new[present] - u_new[present].mean()
            u = u_new
        gains[b] = torch.exp(u)

        sel_res = resid
        n_blocks = max(int(cfg.gain_bootstrap_blocks), 1)
        nby = max(int(math.floor(math.sqrt(n_blocks))), 1)
        nbx = max(int(math.ceil(n_blocks / nby)), 1)
        by = torch.clamp((torch.arange(h, device=dev) * nby) // max(h, 1), max=nby - 1)
        bx = torch.clamp((torch.arange(w, device=dev) * nbx) // max(w, 1), max=nbx - 1)
        block_id = (by.view(h, 1) * nbx + bx.view(1, w))
        n_blk = nby * nbx
        per = [[None] * n_blk for _ in range(m_sz)]
        for m in range(m_sz):
            if not bool(present[m]):
                continue
            om = (sel & (idb == m).view(k_sz, 1, 1, 1))
            for j in range(n_blk):
                bm = (block_id == j).view(1, 1, h, w)
                per[m][j] = sel_res[om & bm]
        gen = torch.Generator(device="cpu")
        gen.manual_seed(1234 + b)
        n_rep = 24
        reps = torch.zeros(n_rep, m_sz, dtype=_DT, device=dev)
        for r in range(n_rep):
            pick = torch.randint(0, n_blk, (n_blk,), generator=gen).tolist()
            for m in range(m_sz):
                if not bool(present[m]):
                    continue
                parts = [per[m][j] for j in pick if per[m][j] is not None and per[m][j].numel() > 0]
                reps[r, m] = torch.cat(parts).median() if parts else u[m]
            reps[r, present] = reps[r, present] - reps[r, present].mean()
        sigma = reps.std(dim=0, unbiased=True) if n_rep > 1 else torch.zeros(m_sz, dtype=_DT, device=dev)
        sigma = _finite(sigma)
        wm = 1.0 / (1.0 + (sigma / cfg.gain_sigma_ref) ** 2)
        weights[b] = torch.where(sigma > cfg.gain_sigma_thresh, wm, torch.ones_like(wm))

    g_obs = torch.where(ids >= 0, torch.gather(gains, 1, ids.clamp_min(0)), torch.ones_like(ids, dtype=_DT))
    radiance_cal = y / g_obs.view(b_sz, k_sz, 1, 1, 1)
    return (_finite(radiance_cal).to(out_dtype), gains.to(out_dtype), weights.to(out_dtype))


def refine_normals_gn(
    radiance_cal: torch.Tensor,
    irradiance: torch.Tensor,
    light_dirs: torch.Tensor,
    normals_mesh: torch.Tensor,
    valid_mask: torch.Tensor,
    pixel_size_mm: float = 0.25,
    cfg: BarrierConfig | None = None,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Trois pas de Gauss-Newton partages RVB, a projection variable fermee de rho_c(n).

    L'echelle par canal s_c = med_o(y_{o,c}) rend le pas exactement invariant a y_c -> lambda_c y_c.
    Seule la derive lente (flou de rayon `smooth_radius_mm`) corrige la normale du maillage.
    Retourne (normal_hat [B, 3, H, W], albedo_gn [B, 3, H, W]).
    """
    cfg = cfg or BarrierConfig()
    out_dtype = radiance_cal.dtype
    b_sz, k_sz, c_sz, h, w = radiance_cal.shape
    y = _sites5(radiance_cal.to(_DT))
    e = _sites4(irradiance.to(_DT))
    lv = _sites5(light_dirs.to(_DT))
    n0 = _normalize(_sites3(normals_mesh.to(_DT)))
    valid = _sites4(valid_mask.bool())
    site_ok = (normals_mesh.to(_DT).norm(dim=1) > 0.5).reshape(b_sz, h * w)

    s_c = _masked_nanmedian(y, valid.unsqueeze(-1).expand_as(y), dim=2)
    s_c = _finite(s_c).abs().clamp_min(1e-20)
    yt = y / s_c.unsqueeze(2)
    max_step = math.radians(cfg.gn_max_step_deg)
    delta = cfg.gn_huber_delta

    n = n0.clone()
    rho = torch.zeros(b_sz, h * w, c_sz, dtype=_DT, device=y.device)
    for _ in range(max(int(cfg.gn_steps), 1)):
        t1, t2 = _tangent_frame(n)
        cos = (lv * n.unsqueeze(2)).sum(-1)
        lit = cos > 0
        dd = e * cos.clamp_min(0.0)
        vm = (valid & lit & (dd > 1e-12)).unsqueeze(-1).expand_as(yt)
        zr = yt / dd.clamp_min(1e-20).unsqueeze(-1)
        q75 = _masked_nanquantile(zr, vm, cfg.gn_spec_quantile, dim=2)
        psi = vm & (zr <= q75 + 1e-12)
        wt = psi.to(_DT)
        d3 = dd.unsqueeze(-1)
        for _ in range(2):
            rho = (wt * d3 * yt).sum(2) / (wt * d3 * d3).sum(2).clamp_min(1e-20)
            r = yt - rho.unsqueeze(2) * d3
            ar = r.abs()
            hub = torch.where(ar <= delta, torch.ones_like(ar), delta / ar.clamp_min(1e-20))
            wt = psi.to(_DT) * hub
        rho = (wt * d3 * yt).sum(2) / (wt * d3 * d3).sum(2).clamp_min(1e-20)
        r = yt - rho.unsqueeze(2) * d3
        ld = torch.stack([(lv * t1.unsqueeze(2)).sum(-1), (lv * t2.unsqueeze(2)).sum(-1)], dim=-1)
        dd_dw = (e * lit.to(_DT)).unsqueeze(-1) * ld
        jac = -rho.unsqueeze(2).unsqueeze(-1) * dd_dw.unsqueeze(3)
        wj = wt.unsqueeze(-1) * jac
        jtj = torch.einsum("bnkci,bnkcj->bnij", wj, jac)
        jtr = torch.einsum("bnkci,bnkc->bni", wj, r)
        tr = jtj.diagonal(dim1=-2, dim2=-1).sum(-1)
        lam = cfg.gn_damping * (0.5 * tr) + 1e-12
        eye = torch.eye(2, dtype=_DT, device=y.device)
        omega = -_solve_spd_2x2(jtj + lam[..., None, None] * eye, jtr)
        omega = _finite(omega)
        on = omega.norm(dim=-1, keepdim=True)
        omega = omega * torch.clamp(max_step / on.clamp_min(1e-20), max=1.0)
        n = _normalize(n + omega[..., :1] * t1 + omega[..., 1:] * t2)
        n = torch.where(site_ok.unsqueeze(-1), n, n0)

    delta_n = _unsites3(n - n0, h, w)
    radius = _radius_px(cfg.smooth_radius_mm, pixel_size_mm)
    m_img = site_ok.reshape(b_sz, 1, h, w)
    delta_s = _box_blur(delta_n, radius, m_img)
    n0_img = _unsites3(n0, h, w)
    normal_hat = n0_img + delta_s
    normal_hat = normal_hat / normal_hat.norm(dim=1, keepdim=True).clamp_min(1e-12)
    normal_hat = torch.where(m_img, normal_hat, normals_mesh.to(_DT))
    albedo = _unsites3(rho * s_c, h, w)
    return _finite(normal_hat).to(out_dtype), _finite(albedo).to(out_dtype)


def compute_oren_nayar_shape(normals: torch.Tensor, light_dirs: torch.Tensor, view_dirs: torch.Tensor) -> torch.Tensor:
    """Terme de forme Oren-Nayar f_ON = max(0, cos(phi_i - phi_r)) sin(alpha) tan(beta).

    normals [B, 3, H, W] (ou [..., 3] avec `light_dirs` de meme forme), light_dirs et view_dirs [B, K, 3, H, W].
    Retourne [B, K, H, W].
    """
    if normals.dim() == light_dirs.dim() - 1:
        n = normals.unsqueeze(1)
        dim = 2
    else:
        n = normals
        dim = -1
    lo, hi = 1e-4, 1.0 - 1e-6
    ci = (n * light_dirs).sum(dim, keepdim=True)
    cr = (n * view_dirs).sum(dim, keepdim=True)
    lt = light_dirs - ci * n
    vt = view_dirs - cr * n
    den = (lt.norm(dim=dim, keepdim=True) * vt.norm(dim=dim, keepdim=True)).clamp_min(1e-8)
    cphi = ((lt * vt).sum(dim, keepdim=True) / den).clamp(-1.0, 1.0)
    ci = ci.clamp(lo, hi)
    cr = cr.clamp(lo, hi)
    cos_a = torch.minimum(ci, cr)
    cos_b = torch.maximum(ci, cr)
    sin_a = torch.sqrt((1.0 - cos_a * cos_a).clamp_min(0.0))
    tan_b = torch.sqrt((1.0 - cos_b * cos_b).clamp_min(0.0)) / cos_b
    f = cphi.clamp_min(0.0) * sin_a * tan_b
    return _finite(f.squeeze(dim))


def compute_principled_attenuation(cos_theta_v: torch.Tensor, f0: float = 0.04, power: float = 5.0) -> torch.Tensor:
    """Attenuation de Fresnel du diffus Principled : A = 1 - (f0 + (1 - f0) (1 - cos)^p)."""
    c = cos_theta_v.clamp(0.0, 1.0)
    return 1.0 - (f0 + (1.0 - f0) * (1.0 - c) ** power)


def _principled_dpower(cos_theta_v: torch.Tensor, f0: float = 0.04, power: float = 5.0) -> torch.Tensor:
    c = cos_theta_v.clamp(1e-6, 1.0 - 1e-6)
    return -(1.0 - f0) * (1.0 - c) ** power * torch.log(1.0 - c)


def _diffuse_columns(
    n: torch.Tensor, lv: torch.Tensor, vv: torch.Tensor, e: torch.Tensor, q_max: int, cfg: BarrierConfig
) -> tuple[torch.Tensor, torch.Tensor]:
    """Base diffuse par site. n [B, N, 3], lv/vv [B, N, K, 3], e [B, N, K]. Retourne (D [B, N, K, q], d)."""
    nn_ = n.unsqueeze(2)
    cos_i = (lv * nn_).sum(-1)
    d = e * cos_i.clamp_min(0.0)
    cols = [d]
    if q_max >= 2:
        f_on = compute_oren_nayar_shape(nn_.expand_as(lv), lv, vv)
        cos_v = (vv * nn_).sum(-1)
        cols.append(d * f_on)
        cols.append(d * compute_principled_attenuation(cos_v, cfg.principled_f0, cfg.principled_power))
        if q_max >= 4:
            cols.append(d * _principled_dpower(cos_v, cfg.principled_f0, cfg.principled_power))
    return torch.stack(cols, dim=-1), d


def _project_sites(
    dmat: torch.Tensor, wgt: torch.Tensor, y: torch.Tensor, q_site: torch.Tensor
) -> tuple[torch.Tensor, torch.Tensor]:
    """Projecteur pondere P = I - W^1/2 D (D^T W D + eps I)^-1 D^T W^1/2, identique sur tous les canaux.

    dmat [B, N, K, q], wgt [B, N, K], y [B, N, K, C], q_site [B, N]. Retourne (P W^1/2 y, levier [B, N, K]).
    """
    q = dmat.shape[-1]
    col_on = (torch.arange(q, device=dmat.device).view(1, 1, q) < q_site.unsqueeze(-1)).to(_DT)
    sw = wgt.clamp_min(0.0).sqrt().unsqueeze(-1)
    dw = sw * dmat * col_on.unsqueeze(2)
    cn = dw.norm(dim=2, keepdim=True)
    dw = torch.where(cn > 1e-30, dw / cn.clamp_min(1e-30), torch.zeros_like(dw))
    g = dw.transpose(-1, -2) @ dw
    g = g + 1e-12 * torch.eye(q, dtype=_DT, device=dmat.device)
    yw = sw * y
    coef = _solve_spd_small(g, dw.transpose(-1, -2) @ yw)
    resid = yw - dw @ coef
    ginv_dt = _solve_spd_small(g, dw.transpose(-1, -2))
    lev = (dw * ginv_dt.transpose(-1, -2)).sum(-1)
    return _finite(resid), _finite(lev)


def _site_weights(d: torch.Tensor, vm: torch.Tensor, a_mean: torch.Tensor, b_mean: torch.Tensor,
                  ref: float) -> torch.Tensor:
    ibar = ref * d
    w = vm.to(_DT) / (a_mean.view(-1, 1, 1) + b_mean.view(-1, 1, 1) * ibar).clamp_min(1e-30)
    cnt = vm.to(_DT).sum(-1, keepdim=True).clamp_min(1.0)
    mean = w.sum(-1, keepdim=True) / cnt
    return torch.where(mean > 0, w / mean.clamp_min(1e-300), torch.zeros_like(w))


def _n_unique_views(view_ids: torch.Tensor | None, b_sz: int, k_sz: int) -> list[int]:
    if view_ids is None:
        return [k_sz] * b_sz
    out = []
    for b in range(b_sz):
        v = view_ids[b]
        out.append(int(torch.unique(v[v >= 0]).numel()))
    return out


def project_diffuse_barrier(
    radiance_cal: torch.Tensor,
    irradiance: torch.Tensor,
    light_dirs: torch.Tensor,
    view_dirs: torch.Tensor,
    normal_hat: torch.Tensor,
    valid_mask: torch.Tensor,
    view_ids: torch.Tensor | None,
    cfg: BarrierConfig | None = None,
    noise_a: torch.Tensor | None = None,
    noise_b: torch.Tensor | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """Projection hors de la base diffuse compacte, poids purement geometriques.

    Retourne (residual [B, K, 3, H, W], leverage [B, K, H, W], albedo_hat [B, 3, H, W], basis_cols [B]).
    """
    cfg = cfg or BarrierConfig()
    out_dtype = radiance_cal.dtype
    dev = radiance_cal.device
    b_sz, k_sz, c_sz, h, w = radiance_cal.shape
    y = _sites5(radiance_cal.to(_DT))
    e = _sites4(irradiance.to(_DT))
    lv = _sites5(light_dirs.to(_DT))
    vv = _sites5(view_dirs.to(_DT))
    n = _normalize(_sites3(normal_hat.to(_DT)))
    valid = _sites4(valid_mask.bool())

    n_views = _n_unique_views(view_ids, b_sz, k_sz)
    q_full = 4 if cfg.use_fallback_4th_col else 3
    q_b = torch.tensor([1 if nv <= 1 else q_full for nv in n_views], dtype=torch.long, device=dev)
    q_max = int(q_b.max().item())
    dmat, d = _diffuse_columns(n, lv, vv, e, q_max, cfg)
    vm = valid & (d > 1e-12)
    n_obs = vm.sum(-1)
    q_site = torch.minimum(q_b.view(b_sz, 1).expand(b_sz, h * w), (n_obs - int(cfg.rank_margin)).clamp_min(1))

    a_mean = _noise_means(noise_a, cfg.noise_a, b_sz, dev)
    b_mean = _noise_means(noise_b, cfg.noise_b, b_sz, dev)
    wgt = _site_weights(d, vm, a_mean, b_mean, cfg.ref_albedo_weights)
    resid, lev = _project_sites(dmat, wgt, y * vm.unsqueeze(-1).to(_DT), q_site)

    wd = (wgt * d).unsqueeze(-1)
    albedo = (wd * y).sum(2) / (wd * d.unsqueeze(-1)).sum(2).clamp_min(1e-30)
    albedo = torch.where((n_obs > 0).unsqueeze(-1), albedo, torch.zeros_like(albedo))

    return (
        _unsites5(resid, h, w).to(out_dtype),
        _unsites4(lev, h, w).to(out_dtype),
        _finite(_unsites3(albedo, h, w)).to(out_dtype),
        q_b,
    )


def extract_micro_slope(
    radiance_cal: torch.Tensor,
    irradiance: torch.Tensor,
    light_dirs: torch.Tensor,
    normal_hat: torch.Tensor,
    valid_mask: torch.Tensor,
    pixel_size_mm: float = 0.25,
    tangent_u: torch.Tensor | None = None,
    tangent_v: torch.Tensor | None = None,
    spec_pred: torch.Tensor | None = None,
    cfg: BarrierConfig | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Micro-pentes hors speculaire (Lemme F1-4).

    Masque par rang de y_o / d_o (independant de rho a interface uniforme), albedo par IRLS a echelle robuste
    commune au voisinage, regression 2x2 du residu lineaire sur les composantes tangentes de l, puis
    soustraction de la composante lisse avant division par l'albedo.
    Retourne (micro_slope [B, 2, H, W], shadow_mad [B, 1, H, W], micro_valid [B, 1, H, W] float 0/1).
    """
    cfg = cfg or BarrierConfig()
    out_dtype = radiance_cal.dtype
    b_sz, k_sz, c_sz, h, w = radiance_cal.shape
    radius = _radius_px(cfg.smooth_radius_mm, pixel_size_mm)
    rad = radiance_cal.to(_DT)
    if spec_pred is not None:
        rad = rad - spec_pred.to(_DT)
    y = _sites4(rad.mean(dim=2))
    e = _sites4(irradiance.to(_DT))
    lv = _sites5(light_dirs.to(_DT))
    n = _normalize(_sites3(normal_hat.to(_DT)))
    valid = _sites4(valid_mask.bool())
    site_ok = normal_hat.to(_DT).norm(dim=1).reshape(b_sz, h * w) > 0.5

    cos = (lv * n.unsqueeze(2)).sum(-1)
    d = e * cos.clamp_min(0.0)
    vm = valid & (d > 1e-12) & (e > 1e-20) & site_ok.unsqueeze(-1)
    z = y / d.clamp_min(1e-30)
    q_hi = _masked_nanquantile(z, vm, cfg.micro_spec_quantile, dim=2)
    q_lo = _masked_nanquantile(z, vm, cfg.micro_shadow_quantile, dim=2)
    keep = vm & (z <= q_hi) & (z >= q_lo)
    keep_f = keep.to(_DT)

    def blur_sites(v: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        img = v.reshape(b_sz, 1, h, w)
        return _box_blur(img, radius, mask.reshape(b_sz, 1, h, w)).reshape(b_sz, h * w)

    has_keep = keep.any(-1)
    wt = keep_f
    rho = torch.zeros(b_sz, h * w, dtype=_DT, device=y.device)
    for _ in range(max(int(cfg.micro_irls_passes), 1)):
        rho = (wt * d * y).sum(-1) / (wt * d * d).sum(-1).clamp_min(1e-30)
        r = y - rho.unsqueeze(-1) * d
        s_site = _finite(_masked_nanmedian(r.abs(), keep, dim=2))
        s_floor = 1e-9 * blur_sites(_finite(_masked_nanmedian(y.abs(), keep, dim=2)), has_keep) + 1e-30
        s = torch.maximum(1.4826 * blur_sites(s_site, has_keep), s_floor)
        u = r / s.unsqueeze(-1)
        hub = torch.where(u.abs() <= 1.345, torch.ones_like(u), 1.345 / u.abs().clamp_min(1e-30))
        wt = keep_f * hub
    rho = (wt * d * y).sum(-1) / (wt * d * d).sum(-1).clamp_min(1e-30)
    r = torch.where(vm, y - rho.unsqueeze(-1) * d, torch.zeros_like(y))

    if tangent_u is not None and tangent_v is not None:
        t1 = _normalize(_sites3(tangent_u.to(_DT)))
        t2 = _normalize(_sites3(tangent_v.to(_DT)))
    else:
        t1, t2 = _smooth_tangent_frame(n, site_ok)
    lp = torch.stack([(lv * t1.unsqueeze(2)).sum(-1), (lv * t2.unsqueeze(2)).sum(-1)], dim=-1)
    re = r / e.clamp_min(1e-30)
    wsum = wt.sum(-1).clamp_min(1e-30)
    mtx = torch.einsum("bnk,bnki,bnkj->bnij", wt, lp, lp) / wsum[..., None, None]
    rhs = torch.einsum("bnk,bnki,bnk->bni", wt, lp, re) / wsum[..., None]
    lam_min = _eigvalsh_min_2x2(mtx)
    eye = torch.eye(2, dtype=_DT, device=y.device)
    g = _solve_spd_2x2(mtx + cfg.micro_ridge * eye, rhs)
    n_keep = keep.sum(-1)
    mvalid = (lam_min >= cfg.micro_tau_g) & (n_keep >= 3) & site_ok
    g = _finite(g) * mvalid.unsqueeze(-1).to(_DT)

    g_img = _unsites3(g, h, w)
    mv_img = mvalid.reshape(b_sz, 1, h, w)
    g_s = _box_blur(g_img, radius, mv_img)
    rho_img = rho.clamp_min(0.0).reshape(b_sz, 1, h, w)
    # Compensation affine locale sur [1, rho] : annule a la fois la queue speculaire constante
    # et tout residu multiplicatif diffus/gain (Oren-Nayar, Principled, gains LED residuels)
    # sur un imprime verni a fort contraste de couleur, tout en se reduisant exactement a
    # G - B[G] lorsque l'albedo est uniforme (tissage).
    rho_s = _box_blur(rho_img, radius, mv_img)
    drho = rho_img - rho_s
    dg = g_img - g_s
    cov_g = _box_blur(dg * drho, radius, mv_img)
    var_rho = _box_blur(drho * drho, radius, mv_img)
    b_g = cov_g / (var_rho + 1e-4)
    g_hat = (dg - b_g * drho) / (rho_img + cfg.eps_rho) * mv_img.to(_DT)

    r_img = _unsites4(r, h, w).reshape(b_sz * k_sz, 1, h, w)
    vm_img = _unsites4(vm, h, w).reshape(b_sz * k_sz, 1, h, w)
    r_s = _box_blur(r_img, radius, vm_img).reshape(b_sz, k_sz, h, w)
    dr = _unsites4(r, h, w) - r_s
    drho_k = drho.expand(b_sz, k_sz, h, w)
    cov_r = _box_blur((dr * drho_k).reshape(b_sz * k_sz, 1, h, w), radius, vm_img).reshape(b_sz, k_sz, h, w)
    var_rho_k = _box_blur((drho_k * drho_k).reshape(b_sz * k_sz, 1, h, w), radius, vm_img).reshape(b_sz, k_sz, h, w)
    b_r = cov_r / (var_rho_k + 1e-4)
    num = _sites4(dr - b_r * drho_k)
    den = rho.clamp_min(0.0).unsqueeze(-1) * d + cfg.eps_rho
    v = num / den
    med = _masked_nanmedian(v, vm, dim=2)
    mad = _masked_nanmedian((v - _finite(med).unsqueeze(-1)).abs(), vm, dim=2)
    mad = _finite(mad) * site_ok.to(_DT)

    return (
        _finite(g_hat).to(out_dtype),
        mad.reshape(b_sz, 1, h, w).to(out_dtype),
        mv_img.to(out_dtype),
    )


def _ggx_profile(n: torch.Tensor, lv: torch.Tensor, vv: torch.Tensor, e: torch.Tensor, rough: float,
                 f0: float = 0.04) -> torch.Tensor:
    nn_ = n.unsqueeze(2)
    hv = _normalize(lv + vv)
    nl = (lv * nn_).sum(-1)
    nv = (vv * nn_).sum(-1).clamp_min(1e-4)
    nh = (hv * nn_).sum(-1).clamp_min(0.0)
    vh = (vv * hv).sum(-1).clamp(0.0, 1.0)
    alpha = rough * rough
    a2 = alpha * alpha
    dd = a2 / (math.pi * (nh * nh * (a2 - 1.0) + 1.0) ** 2)
    k = alpha / 2.0
    nlc = nl.clamp_min(1e-4)
    g = (nlc / (nlc * (1 - k) + k)) * (nv / (nv * (1 - k) + k))
    fr = f0 + (1 - f0) * (1 - vh) ** 5
    f = dd * g * fr / (4 * nlc * nv)
    return e * nl.clamp_min(0.0) * f


def compute_barrier_diagnostics(
    normals: torch.Tensor,
    light_dirs: torch.Tensor,
    view_dirs: torch.Tensor,
    irradiance: torch.Tensor | None,
    single_view: bool = False,
    use_fallback_4th_col: bool = False,
    cfg: BarrierConfig | None = None,
) -> dict[str, float]:
    """Diagnostic T0 de la barriere : fuite des profils diffus tenus a part et retention des speculaires GGX.

    Profils nominaux : Oren-Nayar sigma in {0.1, 0.2, 0.3}, Principled f0 in {0.02, 0.04, 0.08} a p = 5.
    Profils durs : Oren-Nayar sigma = 0.4, Principled p in {3, 7}.
    """
    cfg = cfg or BarrierConfig()
    dev = light_dirs.device
    b_sz, k_sz, _, h, w = light_dirs.shape
    if irradiance is None:
        irradiance = torch.ones(b_sz, k_sz, h, w, dtype=light_dirs.dtype, device=dev)
    lv = _sites5(light_dirs.to(_DT))
    vv = _sites5(view_dirs.to(_DT))
    e = _sites4(irradiance.to(_DT))
    n = _normalize(_sites3(normals.to(_DT)))
    q_max = 1 if single_view else (4 if use_fallback_4th_col else 3)
    dmat, d = _diffuse_columns(n, lv, vv, e, q_max, cfg)
    vm = d > 1e-12
    n_obs = vm.sum(-1)
    q_site = torch.full_like(n_obs, q_max).minimum((n_obs - int(cfg.rank_margin)).clamp_min(1))
    a_mean = _noise_means(None, cfg.noise_a, b_sz, dev)
    b_mean = _noise_means(None, cfg.noise_b, b_sz, dev)
    wgt = _site_weights(d, vm, a_mean, b_mean, cfg.ref_albedo_weights)
    site_ok = n_obs >= 3
    sw = wgt.sqrt()
    vmf = vm.to(_DT)

    def leak(prof: torch.Tensor) -> float:
        prof = prof * vmf
        res, _ = _project_sites(dmat, wgt, prof.unsqueeze(-1), q_site)
        num = res.squeeze(-1).norm(dim=-1)
        den = (sw * prof).norm(dim=-1).clamp_min(1e-300)
        ratio = torch.where(site_ok, num / den, torch.zeros_like(num))
        return float(ratio.max().item()) if ratio.numel() else 0.0

    def retention(prof: torch.Tensor) -> float:
        prof = prof * vmf
        res, _ = _project_sites(dmat, wgt, prof.unsqueeze(-1), q_site)
        num = res.squeeze(-1).norm(dim=-1)
        den = (sw * prof).norm(dim=-1)
        ok = site_ok & (den > 1e-300)
        if not bool(ok.any()):
            return 0.0
        return float((num[ok] / den[ok]).median().item())

    nn_ = n.unsqueeze(2).expand_as(lv)
    f_on = compute_oren_nayar_shape(nn_, lv, vv)
    cos_v = (vv * nn_).sum(-1)

    def on_prof(sig: float) -> torch.Tensor:
        s2 = sig * sig
        return d * ((1 - 0.5 * s2 / (s2 + 0.33)) + (0.45 * s2 / (s2 + 0.09)) * f_on)

    def pr_prof(f0: float, p: float) -> torch.Tensor:
        return d * compute_principled_attenuation(cos_v, f0, p)

    nominal = [on_prof(s) for s in (0.1, 0.2, 0.3)] + [pr_prof(f, 5.0) for f in (0.02, 0.04, 0.08)]
    hard = [on_prof(0.4)] + [pr_prof(f, p) for f in (0.02, 0.04, 0.08) for p in (3.0, 7.0)]
    eps_nom = max(leak(p) for p in nominal)
    eps_hard = max(leak(p) for p in hard)

    specs = {r: _ggx_profile(n, lv, vv, e, r) for r in (0.12, 0.35, 0.6)}
    normed = {}
    for r, s in specs.items():
        nrm = (sw * s * vmf).norm(dim=-1, keepdim=True).clamp_min(1e-300)
        normed[r] = s / nrm
    pairs = [(0.12, 0.35), (0.35, 0.6), (0.12, 0.6)]
    kappa = min(retention(normed[a] - normed[b]) for a, b in pairs)

    return {
        "eps_d_nominal": eps_nom,
        "eps_d_hard": eps_hard,
        "kappa_d": kappa,
        "ret_gloss": retention(specs[0.12]),
        "ret_satin": retention(specs[0.35]),
        "ret_mat_large": retention(specs[0.6]),
        "basis_cols": float(q_max),
    }


def _symlog(u: torch.Tensor) -> torch.Tensor:
    return torch.sign(u) * torch.log1p(u.abs())


class PhysicalBarrier(nn.Module):
    """Barriere physique F1 complete, sans parametre appris."""

    def __init__(self, cfg: BarrierConfig | None = None) -> None:
        super().__init__()
        self.cfg = cfg or BarrierConfig()

    def forward(
        self,
        batch: ChartBatch,
        use_recol: bool = False,
        apply_gain_calibration: bool = True,
        frozen_gains: torch.Tensor | None = None,
        frozen_normals: torch.Tensor | None = None,
    ) -> BarrierOutput:
        cfg = self.cfg
        if use_recol:
            if batch.radiance_recol is None:
                raise ValueError("use_recol=True mais batch.radiance_recol est None")
            radiance = batch.radiance_recol
        else:
            radiance = batch.radiance
        b_sz, k_sz = radiance.shape[:2]
        valid = batch.valid_mask.bool() & (batch.led_ids >= 0).view(b_sz, k_sz, 1, 1)

        gains_hat: torch.Tensor | None = None
        if frozen_gains is not None:
            ids = batch.led_ids.long()
            g = frozen_gains.to(radiance.device, radiance.dtype)
            if g.dim() == 1:
                g = g.unsqueeze(0).expand(b_sz, -1)
            g_obs = torch.where(ids >= 0, torch.gather(g, 1, ids.clamp_min(0)), torch.ones_like(ids, dtype=g.dtype))
            radiance_cal = radiance / g_obs.view(b_sz, k_sz, 1, 1, 1).clamp_min(1e-12)
            gains_hat = g
        elif apply_gain_calibration:
            radiance_cal, gains_hat, _ = calibrate_led_gains(
                radiance, batch.irradiance, batch.light_dirs, batch.normals_mesh, valid, batch.led_ids, cfg,
                view_ids=batch.view_ids,
            )
        else:
            radiance_cal = radiance

        if frozen_normals is not None:
            normal_hat = frozen_normals.to(radiance.device, radiance.dtype)
        else:
            normal_hat, _ = refine_normals_gn(
                radiance_cal, batch.irradiance, batch.light_dirs, batch.normals_mesh, valid, batch.pixel_size_mm, cfg
            )

        residual, leverage, albedo_hat, basis_cols = project_diffuse_barrier(
            radiance_cal, batch.irradiance, batch.light_dirs, batch.view_dirs, normal_hat, valid, batch.view_ids,
            cfg, batch.noise_a, batch.noise_b,
        )
        micro, shadow, _ = extract_micro_slope(
            radiance_cal, batch.irradiance, batch.light_dirs, normal_hat, valid, batch.pixel_size_mm,
            batch.tangent_u, batch.tangent_v, None, cfg,
        )
        vf = valid.to(radiance.dtype).unsqueeze(2)
        feats = torch.cat(
            [
                _symlog(residual / cfg.symlog_scale),
                leverage.unsqueeze(2),
                vf,
                micro.unsqueeze(1).expand(-1, k_sz, -1, -1, -1),
                shadow.unsqueeze(1).expand(-1, k_sz, -1, -1, -1),
            ],
            dim=2,
        ) * vf
        return BarrierOutput(
            features=_finite(feats).float(),
            residual=residual,
            albedo_hat=albedo_hat,
            normal_hat=normal_hat,
            micro_slope=micro,
            shadow_mad=shadow,
            leverage=leverage,
            gains_hat=gains_hat,
            basis_cols=basis_cols,
        )

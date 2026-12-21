# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Simulateur GPU procedural 2,5D de micro-relief a la volee (0 Go d'EXR sur disque, P8 strict).

Genere des cartes synthetiques multi-materiaux `M_micro` [B, 3, H, W] et leurs masques de materiaux GT
en passant par le MEME extracteur lineaire hors-speculaire F1-4 en PyTorch pur (zero gap simulateur -> reel) :
- 10 familles de micro-relief (imprime plat mat/satine/brillant, tissage, maille diagonale/jersey,
  mesh alveole, cuir graine Voronoi, caoutchouc nervure, chevron/lacet tresse, daim/feutre isotrope,
  fBm granuleux, hybride nervure+grain).
- Ombres portees 2,5D (12 pas de ray-marching hauteur sur GPU).
- Multi-rebonds analytiques intra-trame (amortissement x1,9 noir vs blanc) + paires positives meme trame noir/blanc.
- Rigs de lumieres P8 aleatoires (M in [14, 42]), biais residuel gains LED +-2 %, erreur normale maillage +-5 deg,
  lobes speculaires GGX (r in [0.08, 0.85]), bruit capteur heterogene.
"""

from __future__ import annotations

import math
from typing import Any

import torch
import torch.nn.functional as F


def _gaussian_blur_2d(x: torch.Tensor, sigma: float) -> torch.Tensor:
    """Flou gaussien 2D separable rapide sur tenseur `[B, C, H, W]`."""
    if sigma < 0.4:
        return x
    rad = int(max(1, math.ceil(2.5 * sigma)))
    coords = torch.arange(-rad, rad + 1, device=x.device, dtype=x.dtype)
    k1 = torch.exp(-0.5 * (coords / sigma) ** 2)
    k1 = k1 / k1.sum()
    c = x.shape[1]
    kh = k1.view(1, 1, 1, -1).expand(c, 1, 1, -1)
    kv = k1.view(1, 1, -1, 1).expand(c, 1, -1, 1)
    x = F.pad(x, (rad, rad, rad, rad), mode="reflect")
    x = F.conv2d(x, kh, groups=c)
    x = F.conv2d(x, kv, groups=c)
    return x


def _procedural_heightfield(
    family: int,
    xx: torch.Tensor,
    yy: torch.Tensor,
    rng_params: dict[str, float],
    device: torch.device,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Genere `(height [H, W] en mm, cavity_ao [H, W] in [0, 0.65])` pour une famille procedurale."""
    h_sz, w_sz = xx.shape
    theta = rng_params["theta"]
    ct, st = math.cos(theta), math.sin(theta)
    u = xx * ct + yy * st
    v = -xx * st + yy * ct
    period = rng_params["period_mm"]
    amp = rng_params["amp_mm"]  # amplitude hauteur en mm (pente ~ 2*pi*amp/period)
    k = 2.0 * math.pi / max(period, 0.25)

    if family == 0:
        # Imprime plat (mat, satine ou brillant) : relief rigoureusement nul !
        z = torch.zeros_like(xx)
    elif family == 1:
        # Tissage toile / canvas (fils orthogonaux avec legere asymetrie chaine/trame)
        asym = rng_params["asym"]
        wx = torch.sin(k * u)
        wy = torch.sin(k * asym * v)
        z = amp * (0.55 * wx * torch.cos(0.5 * k * asym * v) + 0.55 * wy * torch.cos(0.5 * k * u))
    elif family == 2:
        # Maille diagonale / jersey / twill
        z = amp * (0.65 * torch.sin(k * (u + 0.6 * v)) + 0.35 * torch.cos(k * (1.8 * u - 1.1 * v)))
    elif family == 3:
        # Mesh sportif alveole / nid d'abeille (creux profonds)
        g1 = torch.cos(k * u)
        g2 = torch.cos(k * (0.5 * u + 0.866 * v))
        g3 = torch.cos(k * (-0.5 * u + 0.866 * v))
        holes = torch.clamp((g1 + g2 + g3) / 3.0, min=-0.85)
        z = amp * torch.tanh(2.5 * (holes + 0.2))
    elif family == 4:
        # Cuir graine (cellules de Voronoi douces)
        n_cells = max(16, int((h_sz * w_sz) / max((period / 0.25) ** 2, 16.0)))
        n_cells = min(n_cells, 450)
        cx = torch.rand(n_cells, device=device) * (xx.max() - xx.min()) + xx.min()
        cy = torch.rand(n_cells, device=device) * (yy.max() - yy.min()) + yy.min()
        # Distance au centre Voronoi le plus proche (par blocs pour economiser VRAM)
        d2_min = torch.full_like(xx, 1e9)
        for c0 in range(0, n_cells, 64):
            dx = xx.unsqueeze(-1) - cx[c0 : c0 + 64].view(1, 1, -1)
            dy = yy.unsqueeze(-1) - cy[c0 : c0 + 64].view(1, 1, -1)
            d2_min = torch.minimum(d2_min, (dx * dx + dy * dy).min(dim=-1).values)
        d = torch.sqrt(d2_min.clamp(min=1e-6)) / max(period, 0.3)
        z = amp * (1.0 - torch.clamp(d * d, 0.0, 1.2))
        z = _gaussian_blur_2d(z.view(1, 1, h_sz, w_sz), sigma=1.1)[0, 0]
    elif family == 5:
        # Caoutchouc nervure / semelle (1D periodique, profil carre/arrondi)
        sharp = rng_params["sharp"]
        z = amp * torch.tanh(sharp * torch.sin(k * u))
    elif family == 6:
        # Chevron / lacet tresse (herringbone)
        tri_v = torch.asin(torch.sin(0.5 * k * v)) / (0.5 * math.pi)
        z = amp * torch.sin(k * (u + rng_params["asym"] * period * tri_v))
    elif family == 7:
        # Daim / feutre isotrope (bruit passe-bande haute frequence)
        raw = torch.randn((1, 1, h_sz, w_sz), device=device)
        sig_px = max(0.8, period / 0.5)
        lo = _gaussian_blur_2d(raw, sigma=sig_px)
        hi = _gaussian_blur_2d(raw, sigma=sig_px * 2.4)
        z = (lo - hi)[0, 0]
        z = amp * z / (z.std() + 1e-6)
    elif family == 8:
        # Granuleux multi-echelles fBm (type pierre/caoutchouc rugueux)
        raw1 = _gaussian_blur_2d(torch.randn((1, 1, h_sz, w_sz), device=device), sigma=1.0)[0, 0]
        raw2 = _gaussian_blur_2d(torch.randn((1, 1, h_sz, w_sz), device=device), sigma=2.5)[0, 0]
        raw3 = _gaussian_blur_2d(torch.randn((1, 1, h_sz, w_sz), device=device), sigma=5.5)[0, 0]
        z = raw1 + 0.7 * raw2 + 0.4 * raw3
        z = amp * z / (z.std() + 1e-6)
    elif family == 9:
        # Hybride nervure large + grain fin
        ribs = 0.75 * torch.sin(0.5 * k * u)
        fine = _gaussian_blur_2d(torch.randn((1, 1, h_sz, w_sz), device=device), sigma=1.0)[0, 0]
        fine = 0.35 * fine / (fine.std() + 1e-6)
        z = amp * (ribs + fine)
    elif family == 10:
        # Maille diamant ouverte double couche (sneaker mesh respirant avec trous profonds)
        d1 = torch.cos(k * (0.7 * u + 0.7 * v))
        d2 = torch.cos(k * (0.7 * u - 0.7 * v))
        holes = torch.clamp(d1 * d2, min=-0.8)
        sub = 0.25 * torch.sin(2.5 * k * u) * torch.sin(2.5 * k * v)
        z = amp * (torch.tanh(3.0 * holes) + sub)
    elif family == 11:
        # Cuir perfore a points reguliers (trous circulaires sur fond lisse)
        pu = (u / max(period, 0.5)) - torch.round(u / max(period, 0.5))
        pv = (v / max(period, 0.5)) - torch.round(v / max(period, 0.5))
        r_dot = torch.hypot(pu, pv)
        z = -amp * torch.exp(-((r_dot / 0.24) ** 2))
    elif family == 12:
        # Caoutchouc micro-sable tres fin (entre lisse et daim : faible pente haute frequence)
        raw = torch.randn((1, 1, h_sz, w_sz), device=device)
        z = (_gaussian_blur_2d(raw, sigma=0.7) - _gaussian_blur_2d(raw, sigma=2.0))[0, 0]
        z = (0.35 * amp) * z / (z.std() + 1e-6)
    elif family == 13:
        # Semelle gaufree / crampons carres (waffle tread)
        wu = torch.tanh(3.5 * torch.sin(0.65 * k * u))
        wv = torch.tanh(3.5 * torch.sin(0.65 * k * v))
        z = amp * 0.5 * (wu + wv)
    elif family == 14:
        # Brossage directionnel fin (anisotrope aleatoire : aluminium brosse / nubuck brosse)
        raw = torch.randn((1, 1, h_sz, w_sz), device=device)
        # Lissage tres anisotrope en coordonnees image puis rotation approchee
        b = _gaussian_blur_2d(raw, sigma=0.9)[0, 0]
        # Modulation par bandes fines orientees u + bruit fin
        z = 0.6 * torch.sin(1.8 * k * u + 0.5 * b) + 0.4 * b
        z = amp * 0.6 * z / (z.std() + 1e-6)
    else:
        # Tricot ondule / cote fine (ribbed knit upper)
        wave_v = 0.35 * period * torch.sin(0.6 * k * v)
        z = amp * (0.7 * torch.sin(k * (u + wave_v)) + 0.3 * torch.cos(2.0 * k * v))

    # Facteur de cavite local Omega_cav in [0, 0.60] pour le multi-rebond intra-trame (amortissement x1.9 noir/blanc)
    z_smooth = _gaussian_blur_2d(z.view(1, 1, h_sz, w_sz), sigma=3.0)[0, 0]
    depth = torch.clamp(z_smooth - z, min=0.0)
    cav = torch.clamp(1.6 * depth / max(amp + 1e-4, 0.05), 0.0, 0.60)
    return z, cav


def _raymarch_height_shadows(
    z: torch.Tensor,
    l_dir: torch.Tensor,
    pas_mm: float,
    n_steps: int = 12,
) -> torch.Tensor:
    """Ombres portees 2,5D vectorisees en 12 pas sur GPU.

    `z`: `[B, H, W]` en mm, `l_dir`: `[B, M, 3]` (lx, ly, lz > 0). Retourne `vis [B, M, H, W]` in `[0, 1]`.
    """
    B, H, W = z.shape
    M = l_dir.shape[1]
    device = z.device
    dtype = z.dtype

    # Grille normalisee [-1, 1] pour grid_sample
    gy = torch.linspace(-1.0, 1.0, H, device=device, dtype=dtype)
    gx = torch.linspace(-1.0, 1.0, W, device=device, dtype=dtype)
    grid_y, grid_x = torch.meshgrid(gy, gx, indexing="ij")  # [H, W]

    # Pas horizontal en pixels (de 1 px a 12 px)
    lx = l_dir[..., 0]  # [B, M]
    ly = l_dir[..., 1]
    lz = l_dir[..., 2].clamp(min=0.15)
    lxy = torch.hypot(lx, ly).clamp(min=1e-5)
    dx_px = lx / lxy
    dy_px = ly / lxy
    dz_per_px = (lz / lxy) * pas_mm  # montee du rayon en mm par pixel horizontal

    z_rep = z.unsqueeze(1).expand(B, M, H, W).reshape(B * M, 1, H, W)
    max_occ = torch.zeros((B * M, 1, H, W), device=device, dtype=dtype)

    step_dists = torch.linspace(1.0, float(n_steps), n_steps, device=device, dtype=dtype)
    dx_norm = (dx_px * 2.0 / max(W - 1, 1)).reshape(B * M, 1, 1)
    dy_norm = (dy_px * 2.0 / max(H - 1, 1)).reshape(B * M, 1, 1)
    dz_flat = dz_per_px.reshape(B * M, 1, 1, 1)

    gx_b = grid_x.view(1, H, W)
    gy_b = grid_y.view(1, H, W)

    for s in step_dists:
        sx = gx_b + s * dx_norm
        sy = gy_b + s * dy_norm
        grid = torch.stack([sx, sy], dim=-1)  # [B*M, H, W, 2]
        z_sample = F.grid_sample(z_rep, grid, mode="bilinear", padding_mode="border", align_corners=True)
        ray_h = z_rep + s * dz_flat
        occ = z_sample - ray_h
        max_occ = torch.maximum(max_occ, occ)

    # Transition douce d'ombre (penombre sur 0.02 mm)
    vis = torch.sigmoid(-max_occ / 0.015).view(B, M, H, W)
    # Si z est plat (max_occ <= 0), vis -> 1.0 exactement
    vis = torch.where(max_occ.view(B, M, H, W) <= 1e-5, torch.ones_like(vis), vis)
    return vis


def _f14_gpu_batch(
    lum: torch.Tensor,
    E: torch.Tensor,
    l_dir: torch.Tensor,
    n_mesh: torch.Tensor,
    v_dir: torch.Tensor,
    pas_mm: float,
    sigma_mm: float = 1.0,
) -> torch.Tensor:
    """Extracteur F1-4 lineaire hors-speculaire exact en PyTorch pur (identique a `f14_microslope.py`).

    `lum`: `[B, M, H, W]`, `l_dir`: `[B, M, 3]`, `n_mesh`: `[B, 3]`, `v_dir`: `[B, 3]`.
    Retourne `m_micro [B, 3, H, W]` dans `[0, 1]`.
    """
    B, M, H, W = lum.shape
    device = lum.device
    dtype = torch.float32

    n = F.normalize(n_mesh.to(dtype), dim=-1)  # [B, 3]
    v = F.normalize(v_dir.to(dtype), dim=-1)   # [B, 3]
    l = F.normalize(l_dir.to(dtype), dim=-1)   # [B, M, 3]

    # Repere tangent aligne camera (ex = [1, 0, 0])
    ex = torch.tensor([1.0, 0.0, 0.0], device=device, dtype=dtype).view(1, 3)
    t1 = F.normalize(ex - (n[:, 0:1]) * n, dim=-1)
    t2 = torch.cross(n, t1, dim=-1)

    nl = (l * n.unsqueeze(1)).sum(dim=-1)       # [B, M]
    l1 = (l * t1.unsqueeze(1)).sum(dim=-1)
    l2 = (l * t2.unsqueeze(1)).sum(dim=-1)
    h_vec = F.normalize(l + v.unsqueeze(1), dim=-1)
    nh = (h_vec * n.unsqueeze(1)).sum(dim=-1).clamp(-1.0, 1.0)
    th_deg = torch.rad2deg(torch.acos(nh))

    def _smoothstep(u: torch.Tensor) -> torch.Tensor:
        t = u.clamp(0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)

    w_th = _smoothstep((th_deg - 12.0) / 16.0) ** 2
    w_nl = _smoothstep((nl - 0.15) / 0.15)
    w_led = torch.where(nl > 0.15, w_th * w_nl, torch.zeros_like(w_th))
    # Repli doux si toutes les LED sont proches du speculaire
    weak = (w_led > 1e-4).sum(dim=1, keepdim=True) < 4
    w_fb = torch.where(nl > 0.15, (_smoothstep((th_deg - 6.0) / 14.0) ** 2) * w_nl, torch.zeros_like(w_th))
    w_led = torch.where(weak, w_fb, w_led)

    # Solveur 3x3 ferme partage par charte (n_mesh et l_dir sont constants sur la charte)
    # Matrice de conception B_raw: [B, M, 3] = [nl, l1, l2]
    B_raw = torch.stack([nl, l1, l2], dim=-1)  # [B, M, 3]
    sw = torch.sqrt(w_led.clamp(min=0.0))
    B_w = B_raw * sw.unsqueeze(-1)
    ATA = torch.einsum("bmi,bmj->bij", B_w, B_w)  # [B, 3, 3]

    # Inverse 3x3 fermee par cofacteurs (ZERO cuSOLVER / eigvalsh !)
    a00, a01, a02 = ATA[:, 0, 0], ATA[:, 0, 1], ATA[:, 0, 2]
    a11, a12, a22 = ATA[:, 1, 1], ATA[:, 1, 2], ATA[:, 2, 2]
    c00 = a11 * a22 - a12 * a12
    c01 = a02 * a12 - a01 * a22
    c02 = a01 * a12 - a02 * a11
    c11 = a00 * a22 - a02 * a02
    c12 = a01 * a02 - a00 * a12
    c22 = a00 * a11 - a01 * a01
    det = (a00 * c00 + a01 * c01 + a02 * c02).clamp(min=1e-9)
    inv_A = torch.stack([
        torch.stack([c00, c01, c02], dim=-1),
        torch.stack([c01, c11, c12], dim=-1),
        torch.stack([c02, c12, c22], dim=-1),
    ], dim=-2) / det.view(B, 1, 1)  # [B, 3, 3]

    # Operateur lineaire P = inv(ATA) @ (B_raw * w_led)^T : [B, 3, M]
    P = torch.einsum("bij,bmj->bim", inv_A, B_raw * w_led.unsqueeze(-1))

    y_irrad = lum.to(dtype) / E.to(dtype).view(B, M, 1, 1).clamp(min=1e-9)  # [B, M, H, W]
    coef = torch.einsum("bim,bmhw->bihw", P, y_irrad)  # [B, 3, H, W]
    alpha = coef[:, 0:1].clamp(min=1e-5)
    G1 = coef[:, 1:2]
    G2 = coef[:, 2:3]

    # Residu lineaire par LED
    pred = torch.einsum("bmi,bihw->bmhw", B_raw, coef)
    res_led = y_irrad - pred  # [B, M, H, W]

    # Soustraction affine locale [1, rho] a sigma_mm AVANT division par alpha !
    sigma_px = max(1.5, sigma_mm / max(pas_mm, 1e-4))
    mu_rho = _gaussian_blur_2d(alpha, sigma_px)
    drho = alpha - mu_rho
    var_rho = _gaussian_blur_2d(drho * drho, sigma_px)
    rho_med = alpha.flatten(1).median(dim=1).values.view(B, 1, 1, 1).clamp(min=1e-5)
    eps_rho = 0.03 * rho_med
    reg_var = 1e-10 * (rho_med ** 2)

    def _affine_hp(field: torch.Tensor) -> torch.Tensor:
        mu_f = _gaussian_blur_2d(field, sigma_px)
        df = field - mu_f
        cov = _gaussian_blur_2d(df * drho, sigma_px)
        beta = cov / (var_rho + reg_var)
        return df - beta * drho

    G1_hp = _affine_hp(G1)
    G2_hp = _affine_hp(G2)
    denom = alpha + eps_rho
    g1 = G1_hp / denom
    g2 = G2_hp / denom

    # s_shadow = 1.4826 * median_m(|r_m_hp| / (alpha * nl_m + eps_rho))
    mu_r = _gaussian_blur_2d(res_led, sigma_px)
    dr = res_led - mu_r
    cov_r = _gaussian_blur_2d(dr * drho, sigma_px)
    r_hp = dr - (cov_r / (var_rho + reg_var)) * drho
    scale_m = alpha * nl.clamp(min=0.1).view(B, M, 1, 1) + eps_rho
    rel_abs = torch.abs(r_hp) / scale_m
    # Masquer les LED a faible poids avant mediane
    active = (w_led > 1e-3).view(B, M, 1, 1)
    rel_abs = torch.where(active, rel_abs, torch.full_like(rel_abs, float("nan")))
    s_shadow = 1.4826 * torch.nanmedian(rel_abs, dim=1, keepdim=True).values
    s_shadow = torch.nan_to_num(s_shadow, nan=0.0, posinf=0.0, neginf=0.0)

    c0 = 0.5 + 0.5 * torch.tanh(3.0 * g1)
    c1 = 0.5 + 0.5 * torch.tanh(3.0 * g2)
    c2 = torch.tanh(8.0 * s_shadow)
    return torch.cat([c0, c1, c2], dim=1)  # [B, 3, H, W]


def _render_chart_from_specs(
    specs: list[tuple[int, dict[str, float], float]],
    mat_map: torch.Tensor,
    xx: torch.Tensor,
    yy: torch.Tensor,
    pas_mm: float,
    n_leds: int,
    dev: torch.device,
    *,
    force_albedo_range: tuple[float, float] | None = None,
    extra_theta: float = 0.0,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Rend une vue physique 2,5D (surface courbee + ombres 12 pas + multi-rebonds x1,9 + GGX + F1-4) d'une charte."""
    import random

    H, W = xx.shape
    z_all = torch.zeros((H, W), device=dev)
    cav_all = torch.zeros((H, W), device=dev)
    rough_all = torch.zeros((H, W), device=dev)
    flat_mask = torch.zeros((H, W), device=dev, dtype=torch.bool)

    for mid, (fam, base_params, r_val) in enumerate(specs):
        p = dict(base_params)
        p["theta"] = base_params["theta"] + extra_theta
        zm, cm = _procedural_heightfield(fam, xx, yy, p, dev)
        sel = mat_map == mid
        z_all = torch.where(sel, zm, z_all)
        cav_all = torch.where(sel, cm, cav_all)
        rough_all = torch.where(sel, torch.full_like(rough_all, r_val), rough_all)
        if fam == 0:
            flat_mask |= sel

    # Motif d'albedo diffus INDEPENDANT des materiaux (noir 0.08 vs blanc 0.90 pour multi-rebonds x1.9 et imprimes !)
    if force_albedo_range is not None:
        lo_a, hi_a = force_albedo_range
        albedo = torch.full((H, W), random.uniform(lo_a, hi_a), device=dev)
    else:
        albedo = torch.full((H, W), random.uniform(0.30, 0.88), device=dev)
        print_mode = random.randrange(4)
        if print_mode == 1:
            cell = random.randint(14, 36)
            yy_i = torch.arange(H, device=dev).view(-1, 1)
            xx_i = torch.arange(W, device=dev).view(1, -1)
            chk = ((yy_i // cell + xx_i // cell) % 2) == 0
            albedo = torch.where(chk, torch.full_like(albedo, 0.88), torch.full_like(albedo, 0.09))
        elif print_mode == 2:
            ang = random.uniform(0.0, math.pi)
            proj = xx * math.cos(ang) + yy * math.sin(ang)
            stripe = torch.sin(2.0 * math.pi * proj / random.uniform(8.0, 20.0)) > 0
            albedo = torch.where(stripe, torch.full_like(albedo, 0.90), torch.full_like(albedo, 0.10))
        elif print_mode == 3:
            albedo = torch.where(xx > random.uniform(0.25, 0.75) * W * pas_mm, 0.86, 0.10)

    # Courbure macro douce (simule un objet 3D courbe type rock / sneakers : l'angle de vue varie de +-22 deg sur la charte!)
    xc = (xx - xx.mean()) / max(float(xx.max() - xx.min()), 1.0)
    yc = (yy - yy.mean()) / max(float(yy.max() - yy.min()), 1.0)
    curv_x = random.uniform(-0.35, 0.35)
    curv_y = random.uniform(-0.35, 0.35)
    dz_dx = (torch.roll(z_all, -1, dims=1) - torch.roll(z_all, 1, dims=1)) / (2.0 * pas_mm) + curv_x * xc
    dz_dy = (torch.roll(z_all, -1, dims=0) - torch.roll(z_all, 1, dims=0)) / (2.0 * pas_mm) + curv_y * yc
    n_true = F.normalize(torch.stack([-dz_dx, -dz_dy, torch.ones_like(z_all)], dim=-1), dim=-1)

    # Orientation vue aleatoire 0..38 deg + erreur lisse normale maillage +-4 deg
    tilt_v = math.radians(random.uniform(0.0, 38.0))
    phi_v = random.uniform(0.0, 2.0 * math.pi)
    v_vec = torch.tensor([
        math.sin(tilt_v) * math.cos(phi_v),
        math.sin(tilt_v) * math.sin(phi_v),
        math.cos(tilt_v),
    ], device=dev)
    err_t = math.radians(random.uniform(-4.0, 4.0))
    err_p = random.uniform(0.0, 2.0 * math.pi)
    n_mesh = F.normalize(torch.tensor([
        math.sin(err_t) * math.cos(err_p),
        math.sin(err_t) * math.sin(err_p),
        math.cos(err_t),
    ], device=dev), dim=0)

    # Rig P8 aleatoire de n_leds lumieres autour de v_vec
    m_cur = n_leds
    phis_l = torch.linspace(0.0, 2.0 * math.pi, m_cur + 1, device=dev)[:-1] + torch.empty(m_cur, device=dev).uniform_(-0.15, 0.15)
    thetas_l = torch.deg2rad(torch.empty(m_cur, device=dev).uniform_(16.0, 50.0))
    up_ref = torch.tensor([0.0, 1.0, 0.0], device=dev) if abs(v_vec[1].item()) < 0.9 else torch.tensor([1.0, 0.0, 0.0], device=dev)
    b1 = F.normalize(torch.cross(up_ref, v_vec, dim=0), dim=0)
    b2 = torch.cross(v_vec, b1, dim=0)
    l_dirs = (
        torch.sin(thetas_l).unsqueeze(-1) * (torch.cos(phis_l).unsqueeze(-1) * b1 + torch.sin(phis_l).unsqueeze(-1) * b2)
        + torch.cos(thetas_l).unsqueeze(-1) * v_vec
    )
    l_dirs[:, 2] = l_dirs[:, 2].clamp(min=0.25)
    l_dirs = F.normalize(l_dirs, dim=-1)

    vis = _raymarch_height_shadows(z_all.unsqueeze(0), l_dirs.unsqueeze(0), pas_mm, n_steps=10)[0]

    nl_t = (n_true.unsqueeze(0) * l_dirs.view(m_cur, 1, 1, 3)).sum(dim=-1).clamp(min=0.0)
    e_dir = vis * nl_t
    e_bar = _gaussian_blur_2d(e_dir.unsqueeze(0), sigma=3.5)[0]
    cav_bar = _gaussian_blur_2d(cav_all.view(1, 1, H, W), sigma=3.5)[0, 0]
    multi_bounce = albedo * cav_all * (albedo * e_bar) / (1.0 - albedo * cav_bar).clamp(min=0.25)
    diff = albedo * e_dir + multi_bounce

    h_vec = F.normalize(l_dirs + v_vec.unsqueeze(0), dim=-1)
    nh_t = (n_true.unsqueeze(0) * h_vec.view(m_cur, 1, 1, 3)).sum(dim=-1).clamp(min=0.0)
    a_ggx = (rough_all * rough_all).clamp(min=1e-4)
    a2 = a_ggx * a_ggx
    denom = math.pi * (nh_t * nh_t * (a2.unsqueeze(0) - 1.0) + 1.0) ** 2
    spec = (0.045 * a2.unsqueeze(0) / denom.clamp(min=1e-6)) * e_dir

    gain_res = torch.exp(torch.randn(m_cur, device=dev) * 0.025).view(m_cur, 1, 1)
    E_led = torch.full((m_cur,), 0.25, device=dev)
    lum = gain_res * E_led.view(m_cur, 1, 1) * (diff + spec)
    noise_scale = random.uniform(0.005, 0.022)
    lum = (lum + torch.randn_like(lum) * (noise_scale * torch.sqrt(lum.clamp(min=1e-4) + 1e-3))).clamp(min=0.0)

    m_micro = _f14_gpu_batch(
        lum.unsqueeze(0),
        E_led.unsqueeze(0),
        l_dirs.unsqueeze(0),
        n_mesh.unsqueeze(0),
        v_vec.unsqueeze(0),
        pas_mm=pas_mm,
    )[0]
    return m_micro, flat_mask


def sample_twin_procedural_batch(
    n_pairs: int = 4,
    img_size: int = 224,
    *,
    n_leds: int = 24,
    device: torch.device | str = "cuda",
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Genere `2 * n_pairs` chartes jumelees (meme materiau vu sous 2 rotations/albedos/rigs P8/courbures differents!).

    Retourne `(m_micro [2*n_pairs, 3, H, W], global_mat_id [2*n_pairs, H, W], is_homog [2*n_pairs])`.
    Les identifiants `global_mat_id` sont partages entre jumeaux (positifs inter-vues/noir-blanc/rotation) et
    distincts entre scenes (negatifs globaux sur tout le lot -> espace metrique global sans derive positionnelle!).
    """
    import random

    dev = torch.device(device)
    H = W = int(img_size)
    m_list: list[torch.Tensor] = []
    gid_list: list[torch.Tensor] = []
    hom_list: list[bool] = []
    next_gid = 0

    for pair_idx in range(n_pairs):
        # 25 % de chartes homogenes (K=1, y compris imprime plat brillant/satine et roche fBm) pour ecraser la derive !
        is_hom = (pair_idx == 0) or (random.random() < 0.25)
        k_mat = 1 if is_hom else random.randint(2, 4)

        pas_mm = random.uniform(0.18, 0.50)  # couvre d4 sneakers (0.22) et d8 rock (0.48) !
        yy, xx = torch.meshgrid(
            torch.arange(H, device=dev, dtype=torch.float32) * pas_mm,
            torch.arange(W, device=dev, dtype=torch.float32) * pas_mm,
            indexing="ij",
        )

        # Tirer k_mat specifications materielles distinctes (35 % incluent paires multi-echelles dures de meme famille!)
        fams = random.sample(range(16), k_mat)
        specs: list[tuple[int, dict[str, float], float]] = []
        if k_mat >= 2 and random.random() < 0.35:
            # Meme famille a 2 echelles/amplitudes bien distinctes (ex. maille fine vs maille grossiere, cuir lisse vs graine!)
            f_dup = random.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15])
            fams[0] = f_dup
            fams[1] = f_dup
            p_fine = random.uniform(0.38, 0.85)
            p_coarse = p_fine * random.uniform(2.6, 4.2)
            a_fine = random.uniform(0.018, 0.08)
            a_coarse = random.uniform(0.14, 0.36)
            for idx_f, fam in enumerate(fams):
                if idx_f == 0:
                    params = {"theta": random.uniform(0.0, math.pi), "period_mm": p_fine, "amp_mm": a_fine, "asym": random.uniform(0.75, 1.35), "sharp": random.uniform(1.4, 4.5)}
                elif idx_f == 1:
                    params = {"theta": random.uniform(0.0, math.pi), "period_mm": p_coarse, "amp_mm": a_coarse, "asym": random.uniform(0.75, 1.35), "sharp": random.uniform(1.4, 4.5)}
                else:
                    params = {"theta": random.uniform(0.0, math.pi), "period_mm": random.uniform(0.40, 3.40), "amp_mm": random.uniform(0.015, 0.36), "asym": random.uniform(0.65, 1.45), "sharp": random.uniform(1.2, 4.8)}
                r_val = random.choice([random.uniform(0.08, 0.20), random.uniform(0.30, 0.50), random.uniform(0.55, 0.85)])
                specs.append((fam, params, r_val))
        else:
            for fam in fams:
                params = {
                    "theta": random.uniform(0.0, math.pi),
                    "period_mm": random.uniform(0.40, 3.40),
                    "amp_mm": random.uniform(0.015, 0.36),
                    "asym": random.uniform(0.65, 1.45),
                    "sharp": random.uniform(1.2, 4.8),
                }
                r_val = random.choice([random.uniform(0.08, 0.20), random.uniform(0.30, 0.50), random.uniform(0.55, 0.85)])
                specs.append((fam, params, r_val))

        # Partition Voronoi pour Vue A et partition independante pour Vue B (casse tout raccourci positionnel!)
        for view_idx in range(2):
            if k_mat == 1:
                mat_map = torch.zeros((H, W), device=dev, dtype=torch.long)
            else:
                n_seeds = random.randint(k_mat, k_mat + 4)
                sx = torch.rand(n_seeds, device=dev) * (W * pas_mm)
                sy = torch.rand(n_seeds, device=dev) * (H * pas_mm)
                d2 = (xx.unsqueeze(-1) - sx.view(1, 1, -1)) ** 2 + (yy.unsqueeze(-1) - sy.view(1, 1, -1)) ** 2
                vor = d2.argmin(dim=-1)
                seed_to_mat = torch.tensor(
                    [i if i < k_mat else random.randrange(k_mat) for i in range(n_seeds)],
                    device=dev,
                    dtype=torch.long,
                )
                mat_map = seed_to_mat[vor]

            # Pour les paires : une vue claire (blanc 0.85) et une vue sombre (noir 0.10) 40 % du temps (amortissement x1.9!)
            albedo_rng = None
            if random.random() < 0.40:
                albedo_rng = (0.08, 0.16) if view_idx == 0 else (0.78, 0.92)

            extra_th = 0.0 if view_idx == 0 else random.uniform(0.3, math.pi - 0.3)
            # Raccourcissement perspectif 3D realiste (vue oblique nv in [0.45, 1.0]) + courbure spherique locale !
            cx_mm = 0.5 * W * pas_mm
            cy_mm = 0.5 * H * pas_mm
            dx_c = xx - cx_mm
            dy_c = yy - cy_mm
            if view_idx == 1 and random.random() < 0.75:
                # Etirement anisotrope le long d'un axe aleatoire (simule la meme trame vue sous incidence oblique 3D)
                phi_f = random.uniform(0.0, math.pi)
                stretch = random.uniform(1.0, 2.15)  # 1 / nv avec nv in [0.46, 1.0]
                zoom = random.uniform(0.82, 1.22)
                cp, sp = math.cos(phi_f), math.sin(phi_f)
                u_f = (dx_c * cp + dy_c * sp) * stretch * zoom
                v_f = (-dx_c * sp + dy_c * cp) * zoom
                xx_v = cx_mm + u_f * cp - v_f * sp
                yy_v = cy_mm + u_f * sp + v_f * cp
            elif random.random() < 0.55:
                # Distorsion spherique douce intra-image (centre frontal nv=1 -> bord courbe nv~0.45 comme chaussure/roche!)
                R_sph = random.uniform(0.75, 1.40) * max(cx_mm, cy_mm)
                rr = torch.hypot(dx_c, dy_c).clamp(min=1e-6)
                u_r = (rr / R_sph).clamp(max=0.90)
                warp = torch.asin(u_r) / u_r
                xx_v = cx_mm + dx_c * warp
                yy_v = cy_mm + dy_c * warp
            else:
                xx_v, yy_v = xx, yy

            m_img, _ = _render_chart_from_specs(
                specs,
                mat_map,
                xx_v,
                yy_v,
                pas_mm,
                n_leds=n_leds,
                dev=dev,
                force_albedo_range=albedo_rng,
                extra_theta=extra_th,
            )

            # 45 % du temps : appliquer une silhouette ovale realiste (comme rock/sneakers dans sa bbox) avec fond neutre/floute
            # afin que l'attention globale de DINOv2 devienne 100 % insensible aux bords de silhouette !
            gid_view = mat_map + next_gid
            if random.random() < 0.45:
                cy = random.uniform(0.40, 0.60) * H
                cx = random.uniform(0.40, 0.60) * W
                ry = random.uniform(0.32, 0.48) * H
                rx = random.uniform(0.32, 0.48) * W
                yi = torch.arange(H, device=dev, dtype=torch.float32).view(-1, 1)
                xi = torch.arange(W, device=dev, dtype=torch.float32).view(1, -1)
                inside = (((yi - cy) / ry) ** 2 + ((xi - cx) / rx) ** 2) <= 1.0
                if inside.sum() > 0.25 * H * W:
                    # Remplissage hors silhouette proche du bord (flou fort + neutre) et etiquettes = -1 hors masque
                    bg = _gaussian_blur_2d(m_img.unsqueeze(0), sigma=8.0)[0]
                    neutral = torch.tensor([0.5, 0.5, 0.0], device=dev).view(3, 1, 1)
                    bg = 0.5 * bg + 0.5 * neutral
                    m_img = torch.where(inside.unsqueeze(0), m_img, bg)
                    gid_view = torch.where(inside, gid_view, torch.full_like(gid_view, -1))

            m_list.append(m_img)
            gid_list.append(gid_view)
            hom_list.append(is_hom)

        next_gid += k_mat

    return (
        torch.stack(m_list, dim=0),
        torch.stack(gid_list, dim=0),
        torch.tensor(hom_list, device=dev, dtype=torch.bool),
    )


def sample_procedural_batch(
    batch_size: int,
    img_size: int = 224,
    *,
    pas_mm: float = 0.22,
    n_leds: int = 28,
    device: torch.device | str = "cuda",
    generator: torch.Generator | None = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Genere un batch `(m_micro [B, 3, H, W], mat_labels [B, H, W], is_flat_print [B, H, W])` a la volee sur GPU.

    Chaque image contient 2 a 4 zones de materiaux proceduralement tirees (avec frontieres courbes Voronoi)
    ET un motif de couleur imprime independant (damier / bandes 10:1) croisant les materiaux (y compris paires
    meme trame noir rho=0.1 vs blanc rho=0.9 avec amortissement multi-rebonds x1.9 !).
    """
    import random

    dev = torch.device(device)
    H = W = int(img_size)
    yy, xx = torch.meshgrid(
        torch.arange(H, device=dev, dtype=torch.float32) * pas_mm,
        torch.arange(W, device=dev, dtype=torch.float32) * pas_mm,
        indexing="ij",
    )

    m_list = []
    lab_list = []
    flat_list = []

    for _ in range(batch_size):
        # 1. Partition spatiale aleatoire en K_mat in {1, 2, 3, 4} zones (20 % homogenes pour calibrer l'invariance !)
        k_mat = 1 if random.random() < 0.20 else random.randint(2, 4)
        n_seeds = max(k_mat, random.randint(k_mat, k_mat + 3))
        sx = torch.rand(n_seeds, device=dev) * (W * pas_mm)
        sy = torch.rand(n_seeds, device=dev) * (H * pas_mm)
        d2 = (xx.unsqueeze(-1) - sx.view(1, 1, -1)) ** 2 + (yy.unsqueeze(-1) - sy.view(1, 1, -1)) ** 2
        vor = d2.argmin(dim=-1)  # [H, W] in 0..n_seeds-1
        seed_to_mat = torch.tensor(
            [i if i < k_mat else random.randrange(k_mat) for i in range(n_seeds)],
            device=dev,
            dtype=torch.long,
        )
        mat_map = seed_to_mat[vor]  # [H, W] in 0..k_mat-1

        # Tirage de k_mat familles distinctes (ou meme famille a echelles/amplitudes bien differentes)
        fams = random.sample(range(10), k_mat)
        z_all = torch.zeros((H, W), device=dev)
        cav_all = torch.zeros((H, W), device=dev)
        rough_all = torch.zeros((H, W), device=dev)
        flat_mask = torch.zeros((H, W), device=dev, dtype=torch.bool)

        for mid, fam in enumerate(fams):
            params = {
                "theta": random.uniform(0.0, math.pi),
                "period_mm": random.uniform(0.45, 2.80),
                "amp_mm": random.uniform(0.03, 0.22),
                "asym": random.uniform(0.7, 1.4),
                "sharp": random.uniform(1.2, 4.5),
            }
            zm, cm = _procedural_heightfield(fam, xx, yy, params, dev)
            sel = mat_map == mid
            z_all = torch.where(sel, zm, z_all)
            cav_all = torch.where(sel, cm, cav_all)
            # Rugosite speculaire realiste (y compris satine/brillant sur les imprimes plats fam=0 !)
            r_val = random.choice([random.uniform(0.08, 0.20), random.uniform(0.30, 0.50), random.uniform(0.55, 0.85)])
            rough_all = torch.where(sel, torch.full_like(rough_all, r_val), rough_all)
            if fam == 0:
                flat_mask |= sel

        # 2. Motif d'albedo diffus INDEPENDANT des materiaux (noir 0.08 vs blanc 0.90 pour multi-rebonds x1.9 et imprimes !)
        albedo = torch.full((H, W), random.uniform(0.35, 0.85), device=dev)
        print_mode = random.randrange(4)
        if print_mode == 1:
            # Damier tres contraste 10:1
            cell = random.randint(14, 36)
            yy_i = torch.arange(H, device=dev).view(-1, 1)
            xx_i = torch.arange(W, device=dev).view(1, -1)
            chk = ((yy_i // cell + xx_i // cell) % 2) == 0
            albedo = torch.where(chk, torch.full_like(albedo, 0.88), torch.full_like(albedo, 0.09))
        elif print_mode == 2:
            # Bandes colorees croisant la trame (test positif : meme trame noir vs blanc !)
            ang = random.uniform(0.0, math.pi)
            proj = xx * math.cos(ang) + yy * math.sin(ang)
            stripe = torch.sin(2.0 * math.pi * proj / random.uniform(8.0, 20.0)) > 0
            albedo = torch.where(stripe, torch.full_like(albedo, 0.90), torch.full_like(albedo, 0.10))
        elif print_mode == 3:
            # Deux zones aleatoires d'albedo independantes
            albedo = torch.where(xx > random.uniform(0.25, 0.75) * W * pas_mm, 0.85, 0.12)

        # 3. Normales reelles depuis le champ de hauteur z_all (differences finies)
        dz_dx = (torch.roll(z_all, -1, dims=1) - torch.roll(z_all, 1, dims=1)) / (2.0 * pas_mm)
        dz_dy = (torch.roll(z_all, -1, dims=0) - torch.roll(z_all, 1, dims=0)) / (2.0 * pas_mm)
        n_true = F.normalize(torch.stack([-dz_dx, -dz_dy, torch.ones_like(z_all)], dim=-1), dim=-1)  # [H, W, 3]

        # Orientation macro et vue (inclinaison aleatoire 0..38 deg + erreur normale maillage +-4 deg)
        tilt_v = math.radians(random.uniform(0.0, 38.0))
        phi_v = random.uniform(0.0, 2.0 * math.pi)
        v_vec = torch.tensor([
            math.sin(tilt_v) * math.cos(phi_v),
            math.sin(tilt_v) * math.sin(phi_v),
            math.cos(tilt_v),
        ], device=dev)
        err_t = math.radians(random.uniform(-4.0, 4.0))
        err_p = random.uniform(0.0, 2.0 * math.pi)
        n_mesh = F.normalize(torch.tensor([
            math.sin(err_t) * math.cos(err_p),
            math.sin(err_t) * math.sin(err_p),
            math.cos(err_t),
        ], device=dev), dim=0)

        # 4. Rig P8 aleatoire de n_leds lumieres autour de v_vec (angles 15..52 deg)
        m_cur = n_leds
        phis_l = torch.linspace(0.0, 2.0 * math.pi, m_cur + 1, device=dev)[:-1] + torch.empty(m_cur, device=dev).uniform_(-0.15, 0.15)
        thetas_l = torch.deg2rad(torch.empty(m_cur, device=dev).uniform_(16.0, 50.0))
        # Construire base orthonormee autour de v_vec
        up_ref = torch.tensor([0.0, 1.0, 0.0], device=dev) if abs(v_vec[1].item()) < 0.9 else torch.tensor([1.0, 0.0, 0.0], device=dev)
        b1 = F.normalize(torch.cross(up_ref, v_vec, dim=0), dim=0)
        b2 = torch.cross(v_vec, b1, dim=0)
        l_dirs = (
            torch.sin(thetas_l).unsqueeze(-1) * (torch.cos(phis_l).unsqueeze(-1) * b1 + torch.sin(phis_l).unsqueeze(-1) * b2)
            + torch.cos(thetas_l).unsqueeze(-1) * v_vec
        )
        # Garder l_dirs dans l'hemisphere superieur z > 0.25
        l_dirs[:, 2] = l_dirs[:, 2].clamp(min=0.25)
        l_dirs = F.normalize(l_dirs, dim=-1)  # [M, 3]

        # Ombres portees 2,5D (12 pas)
        vis = _raymarch_height_shadows(z_all.unsqueeze(0), l_dirs.unsqueeze(0), pas_mm, n_steps=12)[0]  # [M, H, W]

        # Rendu physique : diffus + multi-rebonds intra-trame (facteur x1.9 noir vs blanc!) + GGX speculaire + bruit
        nl_t = (n_true.unsqueeze(0) * l_dirs.view(m_cur, 1, 1, 3)).sum(dim=-1).clamp(min=0.0)
        e_dir = vis * nl_t  # [M, H, W]
        # Moyenne locale d'irradiance directe sur ~2 mm pour le multi-rebond intra-trame
        e_bar = _gaussian_blur_2d(e_dir.unsqueeze(0), sigma=3.5)[0]
        cav_bar = _gaussian_blur_2d(cav_all.view(1, 1, H, W), sigma=3.5)[0, 0]
        multi_bounce = albedo * cav_all * (albedo * e_bar) / (1.0 - albedo * cav_bar).clamp(min=0.25)
        diff = albedo * e_dir + multi_bounce

        h_vec = F.normalize(l_dirs + v_vec.unsqueeze(0), dim=-1)  # [M, 3]
        nh_t = (n_true.unsqueeze(0) * h_vec.view(m_cur, 1, 1, 3)).sum(dim=-1).clamp(min=0.0)
        a_ggx = (rough_all * rough_all).clamp(min=1e-4)
        a2 = a_ggx * a_ggx
        denom = math.pi * (nh_t * nh_t * (a2.unsqueeze(0) - 1.0) + 1.0) ** 2
        spec = (0.045 * a2.unsqueeze(0) / denom.clamp(min=1e-6)) * e_dir

        # Biais residuel post-calibration des gains LED (+-2.5 %) + bruit capteur realiste
        gain_res = torch.exp(torch.randn(m_cur, device=dev) * 0.025).view(m_cur, 1, 1)
        E_led = torch.full((m_cur,), 0.25, device=dev)
        lum = gain_res * E_led.view(m_cur, 1, 1) * (diff + spec)
        noise_scale = random.uniform(0.004, 0.018)
        lum = (lum + torch.randn_like(lum) * (noise_scale * torch.sqrt(lum.clamp(min=1e-4) + 1e-3))).clamp(min=0.0)

        m_micro = _f14_gpu_batch(
            lum.unsqueeze(0),
            E_led.unsqueeze(0),
            l_dirs.unsqueeze(0),
            n_mesh.unsqueeze(0),
            v_vec.unsqueeze(0),
            pas_mm=pas_mm,
        )[0]  # [3, H, W]

        m_list.append(m_micro)
        lab_list.append(mat_map)
        flat_list.append(flat_mask)

    return torch.stack(m_list, dim=0), torch.stack(lab_list, dim=0), torch.stack(flat_list, dim=0)

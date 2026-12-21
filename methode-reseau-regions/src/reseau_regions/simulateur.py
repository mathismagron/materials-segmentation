"""Simulateur physique GPU a la volee de graphes complets de super-regions 3D (0 Go d'EXR, 0 fuite banc-synthese).

Genere directement sur GPU (L40S / T4 / CPU) des graphes d'adjacence RAG de `R` super-regions de 2 mm
avec les memes equations de mise en tranches a 2 plis que `photometrie.py` :
- Dielectriques (Oren-Nayar + attenuation Principled + GGX/Beckmann + clearcoat + Charlie sheen),
- Conducteurs colores Q14 (or, laiton, cuivre, acier, aluminium, chrome, alliages teintes),
- Derives spatiales continues de rugosite et veines du bois avec plateaux ecretes (`K = 1`),
- Frontieres franches, bandes fines 2-6 %, partitions couleur x materiau croisees, facettes a aretes vives,
- Cavites concaves avec inter-reflexions `D->D` et `D->S`,
- Micro-relief 2,5D (tissages/caoutchouc/cuir) avec amortissement multi-rebonds noir/blanc et imprimes vernis plats,
- Dispositifs P8 aleatoires (`V` de 1 a 10, `M` de 12 a 72, proches ou lointains), gains LED residuels, censure
  de saturation EXR, erreurs de normales jusqu'a 8 deg, et jumeau recolore exact P1.
"""

from __future__ import annotations

import math
from typing import Any

import torch
import torch.nn.functional as F

from reseau_regions.modele import preparer_entrees_graphe_torch
from reseau_regions.types import TRANCHES_DEFAUT


def _ggx_d(cos_h: torch.Tensor, alpha: torch.Tensor) -> torch.Tensor:
    a2 = (alpha * alpha).clamp_min(1e-6)
    c2 = cos_h.clamp(0.0, 1.0).pow(2)
    denom = c2 * (a2 - 1.0) + 1.0
    return a2 / (math.pi * denom.pow(2).clamp_min(1e-9))


def _beckmann_d(cos_h: torch.Tensor, alpha: torch.Tensor) -> torch.Tensor:
    a2 = (alpha * alpha).clamp_min(1e-5)
    c2 = cos_h.clamp(1e-3, 1.0).pow(2)
    tan2 = (1.0 - c2) / c2
    return torch.exp((-tan2 / a2).clamp(-40.0, 0.0)) / (math.pi * a2 * c2.pow(2))


def _smith_g1(cos_t: torch.Tensor, alpha: torch.Tensor) -> torch.Tensor:
    c = cos_t.clamp(1e-3, 1.0)
    a2 = (alpha * alpha).clamp_min(1e-6)
    return 2.0 * c / (c + torch.sqrt(a2 + (1.0 - a2) * c * c))


def _charlie_sheen(cos_h: torch.Tensor, alpha_s: torch.Tensor) -> torch.Tensor:
    sin_h = torch.sqrt((1.0 - cos_h.clamp(0.0, 1.0).pow(2)).clamp_min(1e-6))
    inv_a = 1.0 / alpha_s.clamp(0.15, 1.0)
    return (2.0 + inv_a) * sin_h.pow(inv_a) / (2.0 * math.pi)


def _oren_nayar(nl: torch.Tensor, nv: torch.Tensor, lv_cos: torch.Tensor, sigma: torch.Tensor) -> torch.Tensor:
    s2 = sigma * sigma
    A = 1.0 - 0.5 * s2 / (s2 + 0.33)
    B = 0.45 * s2 / (s2 + 0.09)
    sin_i = torch.sqrt((1.0 - nl.clamp(0.0, 1.0).pow(2)).clamp_min(0.0))
    sin_r = torch.sqrt((1.0 - nv.clamp(0.0, 1.0).pow(2)).clamp_min(0.0))
    max_cos = ((lv_cos - nl * nv) / (sin_i * sin_r).clamp_min(1e-4)).clamp(-1.0, 1.0).clamp_min(0.0)
    sin_alpha = torch.maximum(sin_i, sin_r)
    tan_beta = torch.minimum(sin_i / nl.clamp_min(0.1), sin_r / nv.clamp_min(0.1))
    return (A + B * max_cos * sin_alpha * tan_beta).clamp(0.5, 1.4)


def _schlick(cos_d: torch.Tensor, f0: torch.Tensor) -> torch.Tensor:
    m = (1.0 - cos_d.clamp(0.0, 1.0)).pow(5)
    return f0 + (1.0 - f0) * m.unsqueeze(-1)


def _echantillonner_surface_rag(
    R: int,
    forme_type: int,
    device: torch.device,
    gen: torch.Generator | None = None,
) -> dict[str, torch.Tensor]:
    """Genere une surface 3D generale (ellipsoide, polyedre, bol, rocher, assiette/plat ou dome/rebord) et son RAG."""
    # Points quasi-uniformes par grille de Fibonacci sur calotte / sphere (en mm, rayon 35-105 mm)
    rayon = float(torch.empty(1, device=device).uniform_(35.0, 105.0, generator=gen).item())
    idx = torch.arange(R, device=device, dtype=torch.float32) + 0.5
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    # Calotte visible depuis une pose cible (+z >= -0.15)
    z_u = 1.0 - (1.15 * idx / float(R))
    r_xy = torch.sqrt((1.0 - z_u * z_u).clamp_min(0.0))
    theta = 2.0 * math.pi * idx / phi
    # Leger jitter spatial pour casser la regularite
    jitter = torch.randn((R, 3), device=device, generator=gen) * 0.04
    u_vec = F.normalize(torch.stack([r_xy * torch.cos(theta), r_xy * torch.sin(theta), z_u], dim=-1) + jitter, dim=-1)

    is_cavity = torch.zeros(R, device=device, dtype=torch.bool)
    ao = torch.ones(R, device=device, dtype=torch.float32)
    facet_id = torch.full((R,), -1, device=device, dtype=torch.long)

    if forme_type == 0:
        # Ellipsoide / surface courbe bosselee generale
        axes = torch.empty(3, device=device).uniform_(0.65, 1.45, generator=gen)
        f_b = float(torch.empty(1, device=device).uniform_(2.0, 5.0, generator=gen).item())
        a_b = float(torch.empty(1, device=device).uniform_(0.0, 0.12, generator=gen).item())
        bump = 1.0 + a_b * torch.sin(f_b * u_vec[:, 0]) * torch.cos(f_b * u_vec[:, 1])
        pts = u_vec * (rayon * bump[:, None] * axes[None, :])
        normals = F.normalize(u_vec / axes[None, :], dim=-1)
    elif forme_type == 1:
        # Polyedre a facettes planes a aretes vives (cristal, corps octogonal ou objet taille)
        n_fac = int(torch.randint(10, 36, (1,), device=device, generator=gen).item())
        f_dirs = F.normalize(torch.randn((n_fac, 3), device=device, generator=gen), dim=-1)
        f_dirs[:, 2] = f_dirs[:, 2].abs() * 0.8 + 0.1
        f_dirs = F.normalize(f_dirs, dim=-1)
        dots = u_vec @ f_dirs.T  # [R, n_fac]
        fid = dots.argmax(dim=1)
        facet_id = fid
        normals = f_dirs[fid]
        proj_d = (u_vec * normals).sum(dim=-1, keepdim=True).clamp_min(0.35)
        pts = (u_vec / proj_d) * (rayon * 0.85)
    elif forme_type == 2:
        # Recipient / bol concave (exterieur convexe + rebord arrondi + cavite interieure concave)
        rad_xy = torch.sqrt(u_vec[:, 0].pow(2) + u_vec[:, 1].pow(2))
        r_cav = float(torch.empty(1, device=device).uniform_(0.55, 0.75, generator=gen).item())
        dans_cavite = (rad_xy < r_cav) & (u_vec[:, 2] > 0.15)
        is_cavity = dans_cavite
        pts = u_vec * rayon
        t_cav = torch.sigmoid((r_cav - rad_xy) * 14.0) * (u_vec[:, 2] > 0.10).to(torch.float32)
        pts_z_cav = rayon * (0.30 - 0.50 * (1.0 - (rad_xy / r_cav).clamp(0.0, 1.0).pow(2)))
        pts[:, 2] = (1.0 - t_cav) * pts[:, 2] + t_cav * pts_z_cav
        n_cav = F.normalize(torch.stack([-u_vec[:, 0] * 0.7, -u_vec[:, 1] * 0.7, torch.ones_like(u_vec[:, 2]) * 1.1], dim=-1), dim=-1)
        normals = F.normalize((1.0 - t_cav[:, None]) * u_vec + t_cav[:, None] * n_cav, dim=-1)
        ao = torch.where(dans_cavite, torch.empty(R, device=device).uniform_(0.30, 0.78, generator=gen), ao)
    elif forme_type == 3:
        # Surface rocheuse / organique multi-bosses a courbure spatialement variable (cretes et plats)
        freq = float(torch.empty(1, device=device).uniform_(3.5, 9.0, generator=gen).item())
        ph = torch.rand(3, device=device, generator=gen) * 6.28
        disp = 1.0 + 0.16 * torch.sin(freq * u_vec[:, 0] + ph[0]) * torch.cos(freq * u_vec[:, 1] + ph[1]) + 0.10 * torch.sin(freq * u_vec[:, 2] + ph[2])
        pts = u_vec * (rayon * disp[:, None])
        # Perturbation de normale spatialement correlee (cretes rugueuses vs faces planes)
        ridge = (torch.cos(freq * u_vec[:, 0] + ph[0]).abs() + torch.sin(freq * u_vec[:, 1] + ph[1]).abs()) * 0.5
        n_jit = torch.randn((R, 3), device=device, generator=gen) * (0.04 + 0.24 * ridge[:, None])
        normals = F.normalize(u_vec + n_jit, dim=-1)
    elif forme_type == 4:
        # Disque peu profond / plat / couvercle a rebord releve (faible courbure centrale + bord courbe)
        rad_disk = torch.sqrt(idx / float(R)).clamp(0.0, 1.0)
        r_pl = float(torch.empty(1, device=device).uniform_(55.0, 125.0, generator=gen).item())
        x_d = rad_disk * torch.cos(theta) * r_pl
        y_d = rad_disk * torch.sin(theta) * r_pl
        prof = float(torch.empty(1, device=device).uniform_(0.08, 0.26, generator=gen).item()) * r_pl
        r_rim = float(torch.empty(1, device=device).uniform_(0.60, 0.80, generator=gen).item())
        # Fond quasi plat + rebord releve lisse
        z_d = prof * (0.25 * rad_disk.pow(2) + 0.75 * F.relu(rad_disk - r_rim).pow(2) / max((1.0 - r_rim) ** 2, 0.04))
        pts = torch.stack([x_d, y_d, z_d], dim=-1)
        # Normale analytique dz/dr pointant vers +z et legerement vers l'interieur sur le rebord
        dz_dr = (prof / r_pl) * (0.50 * rad_disk + 1.50 * F.relu(rad_disk - r_rim) / max((1.0 - r_rim) ** 2, 0.04))
        normals = F.normalize(torch.stack([-dz_dr * torch.cos(theta), -dz_dr * torch.sin(theta), torch.ones_like(rad_disk)], dim=-1), dim=-1)
        # Leger basculement aleatoire de la normale globale (vue oblique)
        tilt = torch.empty(2, device=device).uniform_(-0.35, 0.35, generator=gen)
        normals = F.normalize(normals + torch.stack([tilt[0].expand(R), tilt[1].expand(R), torch.zeros(R, device=device)], dim=-1), dim=-1)
    else:
        # Calotte bombee + large bord evase / coque ondulee (chapeau, abat-jour, coque tressee)
        rad_disk = torch.sqrt(idx / float(R)).clamp(0.0, 1.0)
        r_tot = float(torch.empty(1, device=device).uniform_(60.0, 130.0, generator=gen).item())
        x_d = rad_disk * torch.cos(theta) * r_tot
        y_d = rad_disk * torch.sin(theta) * r_tot
        r_cr = float(torch.empty(1, device=device).uniform_(0.42, 0.62, generator=gen).item())
        h_cr = float(torch.empty(1, device=device).uniform_(0.35, 0.65, generator=gen).item()) * r_tot
        t_cr = torch.sigmoid((r_cr - rad_disk) * 12.0)
        z_crown = h_cr * torch.sqrt((1.0 - (rad_disk / max(r_cr, 0.2)).clamp(0.0, 0.99).pow(2)).clamp_min(0.02))
        n_und = float(torch.empty(1, device=device).uniform_(2.0, 5.0, generator=gen).item())
        z_brim = -0.10 * r_tot * (rad_disk - r_cr).clamp_min(0.0) + 0.04 * r_tot * torch.sin(n_und * theta) * (rad_disk - r_cr).clamp_min(0.0)
        z_d = t_cr * z_crown + (1.0 - t_cr) * z_brim
        pts = torch.stack([x_d, y_d, z_d], dim=-1)
        nx_c = (rad_disk / max(r_cr, 0.2)).clamp(0.0, 0.95) * torch.cos(theta)
        ny_c = (rad_disk / max(r_cr, 0.2)).clamp(0.0, 0.95) * torch.sin(theta)
        nz_c = torch.sqrt((1.0 - (nx_c.pow(2) + ny_c.pow(2))).clamp_min(0.08))
        n_crown = torch.stack([nx_c, ny_c, nz_c], dim=-1)
        n_brim = F.normalize(torch.stack([0.12 * torch.cos(theta), 0.12 * torch.sin(theta), torch.ones_like(rad_disk)], dim=-1), dim=-1)
        normals = F.normalize(t_cr[:, None] * n_crown + (1.0 - t_cr[:, None]) * n_brim, dim=-1)

    # Construction du graphe d'adjacence k-NN symetrique (k = 6 voisins sur la surface)
    dist_mat = torch.cdist(pts, pts)
    dist_mat.fill_diagonal_(1e9)
    k_nn = min(6, R - 1)
    nn_d, nn_i = torch.topk(dist_mat, k=k_nn, dim=1, largest=False)
    med_d = nn_d[:, 0].median().clamp_min(1.0)
    keep = nn_d < (2.4 * med_d)
    src = torch.arange(R, device=device).unsqueeze(1).expand(-1, k_nn)[keep]
    dst = nn_i[keep]
    # Courbure locale physiquement correlee a la dispersion reelle des normales voisines (essentiel pour rock_mr !)
    n_voisin = normals[nn_i].mean(dim=1)  # [R, 3]
    disp_n = (1.0 - n_voisin.norm(dim=-1)).clamp(0.0, 0.5)
    c_floor = float(torch.empty(1, device=device).uniform_(0.001, 0.008, generator=gen).item())
    courbure = (c_floor + disp_n * float(torch.empty(1, device=device).uniform_(0.5, 1.5, generator=gen).item())).clamp(0.001, 0.25)

    # Garde u < v unique et retire les sauts de normale extremes (> 60 deg) sauf si meme composante
    u = torch.minimum(src, dst)
    v = torch.maximum(src, dst)
    cos_e = (normals[u] * normals[v]).sum(dim=-1)
    ok_e = cos_e > 0.35
    if ok_e.sum() < R:
        ok_e = torch.ones_like(u, dtype=torch.bool)
    u, v = u[ok_e], v[ok_e]
    cles = u * R + v
    uniq = torch.unique(cles)
    aretes = torch.stack([uniq // R, uniq % R], dim=-1)
    longueurs = torch.empty(len(aretes), device=device).uniform_(2.5, 14.0, generator=gen)
    # Large plage poids_px [2.5, 50] couvrant a la fois d8 1,4 mm (3-15 px) et d4 2,0 mm (12-50 px) !
    poids_px = torch.exp(torch.empty(R, device=device).uniform_(math.log(2.5), math.log(50.0), generator=gen))
    if forme_type == 1:
        poids_px = torch.where(courbure > 0.03, torch.empty(R, device=device).uniform_(3.0, 12.0, generator=gen), poids_px)

    return {
        "pts": pts,
        "normals": normals,
        "courbure": courbure,
        "poids_px": poids_px,
        "aretes": aretes,
        "longueurs": longueurs,
        "is_cavity": is_cavity,
        "ao": ao,
        "facet_id": facet_id,
        "rayon": torch.tensor(rayon, device=device),
    }


def _echantillonner_f0_conducteur_continu(
    n: int,
    device: torch.device,
    gen: torch.Generator | None = None,
) -> torch.Tensor:
    """Echantillonne des reflectances de conducteurs sur un continuum physique large (achromatiques, chauds et teintes)."""
    out = torch.empty((n, 3), device=device)
    for k in range(n):
        u_type = float(torch.rand(1, device=device, generator=gen).item())
        if u_type < 0.42:
            # Conducteur neutre ou froid (acier, alu, chrome, titane, argent, etain, alliages grises/bleutes)
            base = float(torch.empty(1, device=device).uniform_(0.42, 0.98, generator=gen).item())
            tint = torch.empty(3, device=device).uniform_(-0.08, 0.08, generator=gen)
            out[k] = (base + tint).clamp(0.35, 0.99)
        elif u_type < 0.85:
            # Conducteur chaud continu (couvre continuement or, laiton, bronze, cuivre, or rose, patines)
            r_c = float(torch.empty(1, device=device).uniform_(0.68, 0.99, generator=gen).item())
            g_c = r_c * float(torch.empty(1, device=device).uniform_(0.50, 0.93, generator=gen).item())
            b_c = g_c * float(torch.empty(1, device=device).uniform_(0.30, 0.84, generator=gen).item())
            out[k] = torch.tensor([r_c, g_c, b_c], device=device).clamp(0.25, 0.99)
        else:
            # Alliages anodises ou feuilles metalliques colorees arbitraires
            out[k] = torch.empty(3, device=device).uniform_(0.32, 0.99, generator=gen)
    return out


def _echantillonner_materiaux(
    K: int,
    device: torch.device,
    include_metal_pair: bool = False,
    include_relief: bool = False,
    gen: torch.Generator | None = None,
) -> dict[str, torch.Tensor]:
    """Echantillonne K materiaux sur des lois physiques continues larges (zero palette figee, generalisation large)."""
    # Log10(alpha) dans [-3.05, -0.05] (rugosite r in [0.03, 0.94] : vernis/email miroir, brillant, satine, mat)
    log_a = torch.empty(K, device=device).uniform_(-3.05, -0.05, generator=gen)
    p_metal = float(torch.empty(1, device=device).uniform_(0.0, 0.55, generator=gen).item())
    is_metal = torch.rand(K, device=device, generator=gen) < p_metal
    f0_d = torch.empty((K, 1), device=device).uniform_(0.02, 0.08, generator=gen).expand(K, 3)
    m_col = _echantillonner_f0_conducteur_continu(K, device, gen=gen)
    f0_rgb = torch.where(is_metal[:, None], m_col, f0_d)

    # Paire generale de conducteurs a chromaticite Q14 distincte (rugosites proches)
    if include_metal_pair and K >= 2:
        is_metal[0] = True
        is_metal[1] = True
        a_comm = float(torch.empty(1, device=device).uniform_(-2.2, -0.9, generator=gen).item())
        log_a[0] = a_comm
        log_a[1] = a_comm + float(torch.empty(1, device=device).uniform_(-0.22, 0.22, generator=gen).item())
        # Un conducteur chaud continu + un conducteur neutre/froid continu
        r_w = float(torch.empty(1, device=device).uniform_(0.72, 0.99, generator=gen).item())
        g_w = r_w * float(torch.empty(1, device=device).uniform_(0.55, 0.88, generator=gen).item())
        b_w = g_w * float(torch.empty(1, device=device).uniform_(0.32, 0.68, generator=gen).item())
        v_c = float(torch.empty(1, device=device).uniform_(0.48, 0.96, generator=gen).item())
        f0_rgb[0] = torch.tensor([r_w, g_w, b_w], device=device).clamp(0.28, 0.99)
        f0_rgb[1] = (v_c + torch.empty(3, device=device).uniform_(-0.06, 0.06, generator=gen)).clamp(0.40, 0.99)
        # En scene composite K >= 3, inclure au moins un dielectrique de contraste et couvrir la gamme de rugosite
        if K >= 3:
            is_metal[2] = False
            f0_rgb[2] = torch.full((3,), float(torch.empty(1, device=device).uniform_(0.025, 0.07, generator=gen).item()), device=device)
        if K >= 4 and (not include_relief):
            is_metal[2] = False
            is_metal[3] = False
            f0_rgb[2] = torch.full((3,), float(torch.empty(1, device=device).uniform_(0.025, 0.07, generator=gen).item()), device=device)
            f0_rgb[3] = torch.full((3,), float(torch.empty(1, device=device).uniform_(0.025, 0.07, generator=gen).item()), device=device)
            log_a[2] = float(torch.empty(1, device=device).uniform_(-3.05, -1.55, generator=gen).item())
            log_a[3] = float(torch.empty(1, device=device).uniform_(-1.30, -0.70, generator=gen).item())
        if K >= 5 and (not include_relief):
            is_metal[4] = False
            f0_rgb[4] = torch.full((3,), float(torch.empty(1, device=device).uniform_(0.025, 0.07, generator=gen).item()), device=device)
            log_a[4] = float(torch.empty(1, device=device).uniform_(-0.55, -0.05, generator=gen).item())
    elif K >= 2 and (not include_relief) and float(torch.rand(1, device=device, generator=gen).item()) < 0.45:
        # Contraste dielectrique miroir/brillant etroit (r in [0.03..0.18]) vs mat/satine
        is_metal[0] = False
        is_metal[1] = False
        f0_rgb[0] = torch.full((3,), float(torch.empty(1, device=device).uniform_(0.025, 0.07, generator=gen).item()), device=device)
        f0_rgb[1] = torch.full((3,), float(torch.empty(1, device=device).uniform_(0.025, 0.07, generator=gen).item()), device=device)
        log_a[0] = float(torch.empty(1, device=device).uniform_(-3.05, -1.50, generator=gen).item())
        log_a[1] = float(torch.empty(1, device=device).uniform_(-0.85, -0.05, generator=gen).item())

    # Ecart minimal general entre deux dielectriques distincts hors micro-relief (>= 0,26 dex)
    if K >= 2 and not include_relief:
        for i in range(K):
            for j in range(i + 1, K):
                if (not is_metal[i]) and (not is_metal[j]):
                    if abs(float(log_a[i] - log_a[j])) < 0.26:
                        if log_a[j] > -1.3:
                            log_a[j] = (log_a[i] - 0.38).clamp(-3.05, -0.05)
                        else:
                            log_a[j] = (log_a[i] + 0.38).clamp(-3.05, -0.05)

    alpha = torch.pow(10.0, log_a).clamp(0.0009, 0.89)
    alpha = torch.where(is_metal, alpha.clamp(0.003, 0.32), alpha)
    log_a = torch.log10(alpha)

    # Melange continu Lambert + Oren-Nayar + Beckmann + Clearcoat + Charlie Sheen
    use_on = (~is_metal) & (torch.rand(K, device=device, generator=gen) < 0.60)
    sigma_on = torch.where(use_on, torch.empty(K, device=device).uniform_(0.04, 0.50, generator=gen), torch.zeros(K, device=device))
    beck_mix = torch.empty(K, device=device).uniform_(0.0, 0.40, generator=gen)
    clearcoat = torch.where((~is_metal) & (torch.rand(K, device=device, generator=gen) < 0.22), torch.empty(K, device=device).uniform_(0.15, 0.95, generator=gen), torch.zeros(K, device=device))
    alpha_cc = torch.pow(10.0, torch.empty(K, device=device).uniform_(-2.5, -1.1, generator=gen))
    sheen = torch.where((~is_metal) & (alpha > 0.18) & (torch.rand(K, device=device, generator=gen) < 0.38), torch.empty(K, device=device).uniform_(0.1, 0.65, generator=gen), torch.zeros(K, device=device))

    # Parametres de micro-relief 2,5D sur un ESPACE CONTINU (couvre pierres, paille, tissages, mailles, cuirs, mousses, plats)
    has_relief = torch.zeros(K, device=device, dtype=torch.bool)
    rel_params = torch.zeros((K, 6), device=device)  # [s1_max, s1_min, s2_max, s2_min, shadow, multi_bounce_c]
    if include_relief:
        force_matte_relief = (K >= 3) and (float(torch.rand(1, device=device, generator=gen).item()) < 0.65)
        if force_matte_relief:
            is_metal[:] = False
            f0_rgb = torch.empty((K, 1), device=device).uniform_(0.025, 0.068, generator=gen).expand(K, 3)
            base_la = float(torch.empty(1, device=device).uniform_(-0.95, -0.20, generator=gen).item())
            log_a = (base_la + torch.empty(K, device=device).uniform_(-0.24, 0.24, generator=gen)).clamp(-1.45, -0.05)
            if K >= 4 and float(torch.rand(1, device=device, generator=gen).item()) < 0.50:
                log_a[-1] = float(torch.empty(1, device=device).uniform_(-2.2, -1.25, generator=gen).item())
            alpha = torch.pow(10.0, log_a).clamp(0.0025, 0.89)

        for k in range(K):
            est_plat = bool(is_metal[k]) or (K >= 2 and k == K - 1 and float(torch.rand(1, device=device, generator=gen).item()) < 0.45) or (float(torch.rand(1, device=device, generator=gen).item()) < 0.18)
            if est_plat:
                has_relief[k] = False
                s1 = float(torch.exp(torch.empty(1, device=device).uniform_(math.log(0.006), math.log(0.028), generator=gen)).item())
                an = float(torch.empty(1, device=device).uniform_(0.04, 0.30, generator=gen).item())
                ratio_s = float(torch.empty(1, device=device).uniform_(0.60, 1.15, generator=gen).item())
                sh_f = float(torch.empty(1, device=device).uniform_(0.12, 0.35, generator=gen).item())
            else:
                has_relief[k] = True
                s1 = float(torch.exp(torch.empty(1, device=device).uniform_(math.log(0.025), math.log(0.65), generator=gen)).item())
                # Distribution continue d'anisotropie [0.02..0.95] (isotrope -> directionnel tres marque)
                u_an = float(torch.rand(1, device=device, generator=gen).item())
                an = 0.02 + 0.93 * (u_an ** 1.15)
                ratio_s = float(torch.exp(torch.empty(1, device=device).uniform_(math.log(0.28), math.log(1.50), generator=gen)).item())
                sh_f = float(torch.empty(1, device=device).uniform_(0.16, 0.88, generator=gen).item())
            s2 = s1 * ratio_s
            rel_params[k] = torch.tensor([
                s1,
                s1 * (1.0 - an),
                s2,
                s2 * (1.0 - an * float(torch.empty(1, device=device).uniform_(0.65, 1.0, generator=gen).item())),
                s1 * sh_f,
                float(torch.empty(1, device=device).uniform_(0.45, 1.55, generator=gen).item()),
            ], device=device)

        # Garantir qu'en multi-materiaux relief, deux classes proches en BRDF restent separables en relief
        if K >= 2:
            for i in range(K):
                for j in range(i + 1, K):
                    if abs(float(log_a[i] - log_a[j])) < 0.30 and has_relief[i] and has_relief[j]:
                        d_s = abs(math.log(float(rel_params[i, 0]) / max(float(rel_params[j, 0]), 1e-4)))
                        ai = 1.0 - float(rel_params[i, 1]) / max(float(rel_params[i, 0]), 1e-4)
                        aj = 1.0 - float(rel_params[j, 1]) / max(float(rel_params[j, 0]), 1e-4)
                        if d_s < 0.45 and abs(ai - aj) < 0.25:
                            # Ecarter continument l'echelle ou l'anisotropie de la classe j
                            if float(torch.rand(1, device=device, generator=gen).item()) < 0.5:
                                fac = 2.1 if float(rel_params[j, 0]) < 0.25 else 0.45
                                rel_params[j, :5] = (rel_params[j, :5] * fac).clamp(0.012, 0.85)
                            else:
                                new_an = 0.80 if ai < 0.40 else 0.10
                                rel_params[j, 1] = rel_params[j, 0] * (1.0 - new_an)
                                rel_params[j, 3] = rel_params[j, 2] * (1.0 - new_an * 0.85)

    return {
        "alpha": alpha,
        "log_a": log_a,
        "is_metal": is_metal,
        "f0_rgb": f0_rgb,
        "sigma_on": sigma_on,
        "beck_mix": beck_mix,
        "clearcoat": clearcoat,
        "alpha_cc": alpha_cc,
        "sheen": sheen,
        "has_relief": has_relief,
        "rel_params": rel_params,
    }


def _assigner_partition(
    pts: torch.Tensor,
    is_cavity: torch.Tensor,
    scenario: int,
    device: torch.device,
    gen: torch.Generator | None = None,
) -> tuple[torch.Tensor, int, torch.Tensor, torch.Tensor]:
    """Assigne `mat_id [R]`, `K`, `drift_log_alpha [R]` (variation continue intra-materiau), et `color_zone [R]`."""
    R = pts.shape[0]
    p_norm = (pts - pts.mean(dim=0, keepdim=True)) / pts.std(dim=0, keepdim=True).clamp_min(1.0)
    drift = torch.zeros(R, device=device)

    if scenario == 0:
        # Homogene constant (K = 1) avec 1 a 6 zones de couleur diffuse (type rock, spheres, s04_facettes)
        mat_id = torch.zeros(R, device=device, dtype=torch.long)
        K = 1
    elif scenario == 1:
        # Homogene a derive continue de rugosite / veines du bois avec plateaux ecretes (type s06b, K = 1)
        mat_id = torch.zeros(R, device=device, dtype=torch.long)
        K = 1
        d_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
        coord = p_norm @ d_dir
        freq = float(torch.empty(1, device=device).uniform_(1.2, 4.5, generator=gen).item())
        amp = float(torch.empty(1, device=device).uniform_(0.18, 0.55, generator=gen).item())
        # Melange rampe + ondes (veines) + ecretage en plateaux
        raw_d = 0.5 * torch.sin(freq * coord + float(torch.rand(1, device=device, generator=gen).item()) * 6.28) + 0.5 * coord
        if float(torch.rand(1, device=device, generator=gen).item()) < 0.5:
            raw_d = raw_d.clamp(-0.65, 0.65)  # plateaux ecretes comme s06b
        drift = raw_d * amp
    elif scenario == 2:
        # Bande fine (2% a 7% de l'aire) coupant l'objet en 2 moities disjointes (type s02c_bande ou soupape laiton)
        d_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
        coord = p_norm @ d_dir
        c0 = float(torch.empty(1, device=device).uniform_(-0.5, 0.5, generator=gen).item())
        half_w = float(torch.empty(1, device=device).uniform_(0.05, 0.14, generator=gen).item())
        bande = (coord - c0).abs() < half_w
        if bande.sum() < 5:
            _, top_i = torch.topk(-(coord - c0).abs(), k=min(10, R // 10))
            bande[top_i] = True
        mat_id = bande.to(torch.long)
        K = 2
    elif scenario == 3:
        # Cavite concave (exterieur vs interieur, type s07_bol)
        if is_cavity.sum() >= 10 and (~is_cavity).sum() >= 10:
            mat_id = is_cavity.to(torch.long)
            K = 2
        else:
            d_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
            mat_id = ((p_norm @ d_dir) > 0).to(torch.long)
            K = 2
    elif scenario == 5:
        # Objet composite reel (type moka_pot / s06a) : grand corps + poignee/piece 8-22 % + petit insert 1,5-7 % (laiton/or)
        K = int(torch.randint(3, 6, (1,), device=device, generator=gen).item())
        d_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
        coord = p_norm @ d_dir
        if K == 3:
            # Grand corps (~75-85 %) + poignee (~10-20 %) + petit insert (~2-6 %)
            mat_id = torch.zeros(R, device=device, dtype=torch.long)
            q_poig = torch.quantile(coord, float(torch.empty(1, device=device).uniform_(0.78, 0.90, generator=gen).item()))
            mat_id[coord >= q_poig] = 1
            c_ins = p_norm[int(torch.randint(0, R, (1,), device=device, generator=gen).item())]
            d_ins = (p_norm - c_ins[None, :]).norm(dim=-1)
            n_ins = max(6, int(R * float(torch.empty(1, device=device).uniform_(0.018, 0.065, generator=gen).item())))
            _, idx_ins = torch.topk(-d_ins, k=min(n_ins, R // 8))
            mat_id[idx_ins] = 2
        else:
            qs = torch.quantile(coord, torch.linspace(0.0, 1.0, K + 1, device=device)[1:-1])
            mat_id = torch.bucketize(coord, qs)
    else:
        # Multi-materiaux general K in [2, 11] (secteurs, bandes, Voronoi 3D : type s01, s03, s06a, moka_pot, sneakers)
        K = int(torch.randint(2, 12, (1,), device=device, generator=gen).item())
        sub = int(torch.randint(0, 3, (1,), device=device, generator=gen).item())
        if sub == 0:
            # Plans paralleles (bandes le long d'un axe, type s06a ou s01)
            d_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
            coord = p_norm @ d_dir
            qs = torch.quantile(coord, torch.linspace(0.0, 1.0, K + 1, device=device)[1:-1])
            mat_id = torch.bucketize(coord, qs)
        elif sub == 1:
            # Secteurs angulaires autour d'un axe (type s03_croisement)
            ang = torch.atan2(p_norm[:, 1], p_norm[:, 0]) + math.pi
            mat_id = (torch.floor(ang / (2.0 * math.pi) * K).to(torch.long)).clamp(0, K - 1)
        else:
            # Voronoi 3D (multi-pieces)
            centres_k = p_norm[torch.randperm(R, device=device, generator=gen)[:K]]
            mat_id = torch.cdist(p_norm, centres_k).argmin(dim=1)

    # Partition de couleur diffuse independante (croisement couleur x materiau garanti !)
    n_col = int(torch.randint(1, 7, (1,), device=device, generator=gen).item())
    if n_col == 1:
        color_zone = torch.zeros(R, device=device, dtype=torch.long)
    elif float(torch.rand(1, device=device, generator=gen).item()) < 0.35:
        # Couleur alignee sur les materiaux (cas frequent ou la couleur change aussi a la frontiere)
        color_zone = mat_id.clone()
    else:
        # Couleur croisee independamment des materiaux (test dur P1 : s03, s04, imprimes)
        c_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
        c_ang = torch.atan2(p_norm[:, 1] * 0.7 + p_norm[:, 2] * 0.7, p_norm[:, 0])
        c_mix = (p_norm @ c_dir) + 0.5 * torch.sin(c_ang)
        qs_c = torch.quantile(c_mix, torch.linspace(0.0, 1.0, n_col + 1, device=device)[1:-1])
        color_zone = torch.bucketize(c_mix, qs_c)

    return mat_id, K, drift, color_zone


def _simuler_observations_et_binner(
    pts: torch.Tensor,  # [R, 3]
    normals: torch.Tensor,  # [R, 3]
    courbure: torch.Tensor,  # [R]
    poids_px: torch.Tensor,  # [R]
    aretes: torch.Tensor,  # [E, 2]
    longueurs: torch.Tensor,  # [E]
    ao: torch.Tensor,  # [R]
    is_cavity: torch.Tensor,  # [R]
    alpha_r: torch.Tensor,  # [R]
    is_metal_r: torch.Tensor,  # [R]
    f0_r: torch.Tensor,  # [R, 3]
    sigma_on_r: torch.Tensor,  # [R]
    beck_mix_r: torch.Tensor,  # [R]
    clearcoat_r: torch.Tensor,  # [R]
    alpha_cc_r: torch.Tensor,  # [R]
    sheen_r: torch.Tensor,  # [R]
    rho_d: torch.Tensor,  # [R, 3] diffuse albedo (recolorable!)
    rel_params_r: torch.Tensor | None,  # [R, 6] ou None
    has_relief_scene: bool,
    relief_ridge_aniso: float,  # couplage courbure/crete -> anisotropie locale (fort sur rocher K=1, faible sur tissus plats)
    cam_pos: torch.Tensor,  # [V, 3]
    cam_rot: torch.Tensor,  # [V, 3, 3]
    led_local: torch.Tensor,  # [M, 3]
    led_mu: torch.Tensor,  # [M]
    led_i0: torch.Tensor,  # [M]
    led_world_fixed: bool,
    gain_err: torch.Tensor,  # [M] erreur residuelle de gain post-calibration
    led_tint: torch.Tensor,  # [3] legere teinte residuelle LED
    exp_scale: float,
    seuil_sat_phys: float,
    noise_a: float,
    noise_b: float,
    scatter_rel: float,
    normal_noise_r: torch.Tensor,  # [R, 3] erreur de normale du maillage
    tranches_bornes: torch.Tensor,  # [B, 2]
    gen: torch.Generator | None = None,
) -> dict[str, torch.Tensor]:
    """Simule les radiances physiques `(R, V, M, 3)` et applique le binning exact a 2 plis de `photometrie.py`."""
    device = pts.device
    R = pts.shape[0]
    V = cam_pos.shape[0]
    M = led_local.shape[0]
    B = tranches_bornes.shape[0]
    centres_deg = tranches_bornes.mean(dim=1)

    # Normales vraies (pour le rendu physique) vs normales estimees du maillage (bruitees jusqu'a 8 deg)
    n_true = F.normalize(normals + normal_noise_r, dim=-1)
    n_est = normals

    # Directions vue v [R, V, 3]
    v_vec = cam_pos[None, :, :] - pts[:, None, :]  # [R, V, 3]
    v_dir = F.normalize(v_vec, dim=-1)
    nv_est = (n_est[:, None, :] * v_dir).sum(dim=-1)  # [R, V]
    nv_true = (n_true[:, None, :] * v_dir).sum(dim=-1).clamp_min(0.0)
    vis_v = nv_est >= 0.15  # [R, V]

    # Positions LED dans le repere monde [V, M, 3] — axes pointant toujours vers le centre de l'objet (0, 0, 0) !
    if led_world_fixed:
        src = led_local.unsqueeze(0).expand(V, M, 3)
    else:
        src = cam_pos[:, None, :] + torch.einsum("vij,mj->vmi", cam_rot, led_local)
    axes = F.normalize(-src, dim=-1)

    # Boucle par vue (faible empreinte memoire, tres rapide sur GPU)
    somme_x = torch.zeros((R, 2, B, 3), device=device)
    somme_sig2 = torch.zeros((R, 2, B), device=device)
    compte = torch.zeros((R, 2, B), device=device)
    compte_ns_geom = torch.zeros((R, 2, B), device=device)
    sature = torch.zeros((R, 2, B), device=device)
    chi_acc = torch.zeros((R, 2, 2), device=device)
    pchi_acc = torch.zeros((R, 2), device=device)

    # Facteur effectif de pixels par region (simule la reduction de variance d'une region de `poids_px` pixels)
    n_eff = poids_px.clamp(3.0, 50.0)  # [R]
    # Moyenne d'albedo de la cavite pour inter-reflexions D->D et D->S
    cav_rho = rho_d[is_cavity].mean(dim=0) if is_cavity.any() else rho_d.mean(dim=0)
    sig2_samples = []
    diff_res_samples = []
    ss_brut_samples = []

    led_ids = torch.arange(M, device=device)
    for k in range(V):
        l_vec = src[k][None, :, :] - pts[:, None, :]  # [R, M, 3]
        d_l = l_vec.norm(dim=-1).clamp_min(10.0)
        l_dir = l_vec / d_l.unsqueeze(-1)
        cone = (-(l_dir * axes[k][None, :, :]).sum(dim=-1)).clamp_min(0.0).pow(led_mu[None, :])
        E = led_i0[None, :] * cone / (d_l * d_l)  # [R, M]
        nl_est = (l_dir * n_est[:, None, :]).sum(dim=-1)
        nl_true = (l_dir * n_true[:, None, :]).sum(dim=-1).clamp_min(0.0)
        nv_k_est = nv_est[:, k]  # [R]
        nv_k_true = nv_true[:, k]  # [R]
        v_k = v_dir[:, k, :]  # [R, 3]

        h_est = F.normalize(l_dir + v_k[:, None, :], dim=-1)
        nh_est = (h_est * n_est[:, None, :]).sum(dim=-1).clamp(-1.0, 1.0)
        th_est = torch.acos(nh_est) * (180.0 / math.pi)  # [R, M]

        h_true = F.normalize(l_dir + v_k[:, None, :], dim=-1)
        nh_true = (h_true * n_true[:, None, :]).sum(dim=-1).clamp(0.0, 1.0)
        cos_d = (l_dir * h_true).sum(dim=-1).clamp(0.0, 1.0)
        lv_cos = (l_dir * v_k[:, None, :]).sum(dim=-1).clamp(-1.0, 1.0)

        # Ombres portees / plateau / visibilite
        cast_shadow = (torch.rand((R, M), device=device, generator=gen) < 0.05) | (
            is_cavity[:, None] & (nl_est < 0.35) & (torch.rand((R, M), device=device, generator=gen) < 0.35)
        )
        ok_geom = vis_v[:, k : k + 1] & (nl_est >= 0.20) & (E > 1e-8) & (~cast_shadow)

        # --- Rendu physique BRDF exact avec integration d'angle solide intra-region (S = 4 sous-normales sur patch 2 mm) ---
        # Indispensable pour les dielectriques brillants etroits (alpha = 0.0025..0.03) afin de reproduire la vraie
        # moyenne de patch 2 mm (~1.0-2.5 deg de courbure interne) au lieu d'un pic Dirac ponctuel bruite !
        a_exp = alpha_r[:, None]
        patch_span_rad = (0.014 + 0.030 * courbure.clamp(0.0, 0.35)).unsqueeze(1).unsqueeze(2)  # [R, 1, 1] (~0.8..2.5 deg)
        # 4 directions orthogonales dans le plan tangent autour de n_true
        axe_t = torch.where(n_true[:, :1].abs() < 0.9, torch.tensor([[1.0, 0.0, 0.0]], device=device), torch.tensor([[0.0, 1.0, 0.0]], device=device))
        t1_r = F.normalize(axe_t - (axe_t * n_true).sum(dim=-1, keepdim=True) * n_true, dim=-1)
        t2_r = torch.cross(n_true, t1_r, dim=-1)
        offs = torch.stack([
            torch.zeros_like(t1_r),
            0.5 * t1_r, -0.5 * t1_r, 0.5 * t2_r, -0.5 * t2_r,
            t1_r, -t1_r, t2_r, -t2_r,
        ], dim=1)  # [R, 9, 3]
        n_sub = F.normalize(n_true.unsqueeze(1) + patch_span_rad * offs, dim=-1)  # [R, 9, 3]
        nh_sub = torch.einsum("rsj,rmj->rsm", n_sub, h_true).clamp(0.0, 1.0)  # [R, 5, M]
        a_sub = alpha_r[:, None, None]
        D_ggx_sub = _ggx_d(nh_sub, a_sub)  # [R, 5, M]
        D_beck_sub = _beckmann_d(nh_sub, a_sub)
        D_sub = (1.0 - beck_mix_r[:, None, None]) * D_ggx_sub + beck_mix_r[:, None, None] * D_beck_sub  # [R, 5, M]
        G = _smith_g1(nl_true, a_exp) * _smith_g1(nv_k_true[:, None], a_exp)
        F_rgb = _schlick(cos_d, f0_r[:, None, :])  # [R, M, 3]

        # Clearcoat optionnel par sous-normale
        spec_cc_sub_max = torch.zeros_like(D_sub)
        spec_cc_brdf = torch.zeros_like(F_rgb)
        if (clearcoat_r > 0).any():
            D_cc_sub = _ggx_d(nh_sub, alpha_cc_r[:, None, None])
            G_cc = _smith_g1(nl_true, alpha_cc_r[:, None]) * _smith_g1(nv_k_true[:, None], alpha_cc_r[:, None])
            F_cc = _schlick(cos_d, torch.full((R, 1, 3), 0.04, device=device))
            cc_fac_sub = clearcoat_r[:, None, None] * (D_cc_sub * G_cc.unsqueeze(1)) / (4.0 * nv_k_true[:, None, None].clamp_min(0.08))
            spec_cc_sub_max = cc_fac_sub * F_cc.amax(dim=-1).unsqueeze(1)
            spec_cc_brdf = F_cc * cc_fac_sub.mean(dim=1).unsqueeze(-1)

        # Diffus : Oren-Nayar + attenuation Principled (1 - F) ; nul sur conducteurs purs
        f_on = _oren_nayar(nl_true, nv_k_true[:, None], lv_cos, sigma_on_r[:, None])
        att_princ = 1.0 - F_rgb.mean(dim=-1)
        diff_scale = torch.where(is_metal_r, torch.zeros(R, device=device), torch.ones(R, device=device))
        diff_brdf = (diff_scale[:, None, None] * (rho_d[:, None, :] / math.pi) * (f_on * att_princ * nl_true).unsqueeze(-1))

        # Saturation EXR exacte par sous-normale (inegalite de Jensen : E[sat(I_sub)] != sat(E[I_sub]) !)
        # Reproduit fidelement la saturation partielle (10-40 % en bin 0, 0 % en bin 1..6) d'un email/vernis miroir r = 0,03..0,07 !
        seuil_s = seuil_sat_phys
        if ok_geom.any():
            ss_b_k = (seuil_s * nv_k_est[:, None]) / (E.clamp_min(1e-6) * exp_scale)
            ss_brut_samples.append(ss_b_k[ok_geom][:2048])
        scale_i = (E * gain_err[None, :] * exp_scale).unsqueeze(1)  # [R, 1, M]
        spec_sub_max = F_rgb.amax(dim=-1).unsqueeze(1) * (D_sub * G.unsqueeze(1)) / (4.0 * nv_k_true[:, None, None].clamp_min(0.08))
        I_sub_max = (diff_brdf.amax(dim=-1).unsqueeze(1) + spec_sub_max + spec_cc_sub_max) * scale_i * led_tint.amax()
        curv_boost = 1.0 + 3.0 * (courbure - 0.04).clamp_min(0.0)
        sig_sub = torch.sqrt((noise_a + noise_b * I_sub_max.clamp_min(0.0)).clamp_min(1e-10)) * curv_boost[:, None, None]
        p_sat_sub = torch.sigmoid(1.7 * (I_sub_max - seuil_s) / sig_sub.clamp_min(1e-5))  # [R, 5, M]
        p_sat = p_sat_sub.mean(dim=1)  # [R, M] fraction exacte de pixels satures dans la region !
        # Moyenne exacte des sous-normales NON saturees (evite qu'un pic miroir sature n'ecrase les 4 autres sous-normales)
        w_ns_sub = (1.0 - p_sat_sub).clamp_min(1e-4)
        D_ns = (D_sub * w_ns_sub).sum(dim=1) / w_ns_sub.sum(dim=1)  # [R, M]
        spec_brdf = F_rgb * ((D_ns * G) / (4.0 * nv_k_true[:, None].clamp_min(0.08))).unsqueeze(-1) + spec_cc_brdf

        # Sheen Charlie pour textiles mats
        if (sheen_r > 0).any():
            sh_val = _charlie_sheen(nh_true, torch.full((R, 1), 0.5, device=device))
            spec_brdf = spec_brdf + (sheen_r[:, None] * sh_val * nl_true).unsqueeze(-1) * 0.06

        # Inter-reflexions de cavite D->D et D->S
        rad_phys = diff_brdf + spec_brdf
        if is_cavity.any():
            occ_c = (1.0 - ao)[:, None, None]  # [R, 1, 1]
            dd_bounce = occ_c * (rho_d[:, None, :] / math.pi) * cav_rho[None, None, :] * (0.45 * nl_true.mean(dim=1, keepdim=True)).unsqueeze(-1)
            ds_bounce = occ_c * F_rgb * cav_rho[None, None, :] * (0.18 / (alpha_r[:, None] + 0.15)).clamp(0.0, 1.2).unsqueeze(-1) * 0.05
            rad_phys = rad_phys + torch.where(is_cavity[:, None, None], dd_bounce + ds_bounce, torch.zeros_like(rad_phys))

        # Radiance capteur non saturee avec echelle, gains LED residuels, teinte LED, bruit heteroscedastique et diffusion scanner
        I_clean = (rad_phys * E.unsqueeze(-1) * gain_err[None, :, None] * led_tint[None, None, :]) * exp_scale
        if scatter_rel > 0.0:
            sc_mul = (1.0 + torch.randn((R, M, 1), device=device, generator=gen) * scatter_rel).clamp(0.45, 1.75)
            I_clean = I_clean * sc_mul
        sig_px = torch.sqrt((noise_a + noise_b * I_clean.clamp_min(0.0)).clamp_min(1e-10)) * curv_boost[:, None, None]
        sat_cnt = torch.minimum(torch.round(p_sat * n_eff[:, None]).clamp_min(0.0), n_eff[:, None])
        ns_cnt = (n_eff[:, None] - sat_cnt).clamp_min(0.0)
        I_noisy = I_clean + torch.randn(I_clean.shape, device=device, generator=gen) * (sig_px / torch.sqrt(ns_cnt.clamp_min(1.0).unsqueeze(-1)))
        pic = ok_geom & (sat_cnt > 0)
        valide_ns = ok_geom & (ns_cnt > 0) & (I_noisy.amax(dim=-1) < seuil_s * 1.05)

        # ---- Binning exact a 2 plis identique a `photometrie.py` ----
        pli = (k + led_ids) % 2  # [M]
        EN = (E * nl_est).clamp_min(1e-6)
        ratio = I_noisy / EN.unsqueeze(-1)
        loin = valide_ns & (th_est >= 25.0)
        rvb_sur_E = I_noisy / E.clamp_min(1e-6).unsqueeze(-1)

        # Variance par pixel (echelle `nv / E`)
        echelle_g = nv_k_est[:, None] / E.clamp_min(1e-6)
        gris_I = I_noisy.mean(dim=-1).clamp_min(0.0)

        # Estimation diffuse globale (pour bruit plancher & residu diffus)
        rho_all = torch.zeros((R, 3), device=device)
        ok_all = loin.sum(dim=1) >= 4
        if ok_all.any():
            vals_a = torch.where(loin[:, :, None], ratio, torch.tensor(float("nan"), device=device))
            med_a = torch.nanmedian(vals_a, dim=1).values
            rho_all = torch.where(ok_all[:, None] & torch.isfinite(med_a), med_a.clamp_min(0.0), torch.zeros_like(med_a))
            # Echantillon de bruit diffus relatif (hors metaux purs / zones quasi noires ou rho -> 0)
            rho_g_m = rho_all.mean(dim=1, keepdim=True)
            res_d = (ratio - rho_all[:, None, :]).mean(dim=-1).abs() / rho_g_m.clamp_min(0.05)
            m_rd = loin & ok_all[:, None] & (rho_g_m > 0.05)
            if m_rd.any():
                diff_res_samples.append(res_d[m_rd][:4096])

        pred_diff_g = rho_all.mean(dim=1, keepdim=True) * E * nl_est
        i_bruit = torch.maximum(gris_I, pred_diff_g)
        sigma_x2 = ((noise_a + noise_b * i_bruit) * (echelle_g * echelle_g)).clamp_min(1e-18)
        sigma_x_c = torch.sqrt((noise_a + noise_b * torch.maximum(I_noisy, pred_diff_g.unsqueeze(-1)).clamp_min(0.0)).clamp_min(1e-18)) * echelle_g.unsqueeze(-1)

        # Assignation vectorisee des tranches theta_h [R, M, B] (supprime la boucle Python sur B -> 3-4x plus rapide GPU!)
        in_bin = (th_est.unsqueeze(-1) >= tranches_bornes[None, None, :, 0]) & (th_est.unsqueeze(-1) < tranches_bornes[None, None, :, 1])  # [R, M, B]
        in_any_bin = in_bin.any(dim=-1)  # [R, M]
        in_bin_f = in_bin.to(torch.float32)

        for f in (0, 1):
            mask_f = (pli == f).unsqueeze(0)  # [1, M]
            loin_f = loin & mask_f
            ok_f = loin_f.sum(dim=1) >= 2
            if not ok_f.any():
                continue
            vals_f = torch.where(loin_f[:, :, None], ratio, torch.tensor(float("nan"), device=device))
            med_f = torch.nanmedian(vals_f, dim=1).values
            rho_f = torch.where(ok_f[:, None] & torch.isfinite(med_f), med_f.clamp_min(0.0), torch.zeros_like(med_f))
            rho_ok_f = ok_f & torch.isfinite(med_f).all(dim=1)

            x_spec_f = (rvb_sur_E - rho_f[:, None, :] * nl_est.unsqueeze(-1)) * nv_k_est[:, None, None]
            m_ex = valide_ns & mask_f & rho_ok_f[:, None] & in_any_bin & torch.isfinite(x_spec_f).all(dim=-1)
            if m_ex.any():
                sig2_samples.append(sigma_x2[m_ex][:4096])
                c_ex = torch.where(m_ex, ns_cnt, torch.zeros_like(ns_cnt))  # [R, M]
                compte[:, f, :] += torch.einsum("rm,rmb->rb", c_ex, in_bin_f)
                somme_sig2[:, f, :] += torch.einsum("rm,rmb->rb", c_ex * sigma_x2, in_bin_f)
                somme_x[:, f, :, :] += torch.einsum("rmc,rmb->rbc", c_ex.unsqueeze(-1) * x_spec_f, in_bin_f)

            # Saturation & compte geometrique vectorises
            c_g = torch.where(valide_ns & mask_f & in_any_bin, ns_cnt, torch.zeros_like(ns_cnt))
            compte_ns_geom[:, f, :] += torch.einsum("rm,rmb->rb", c_g, in_bin_f)
            c_s = torch.where(pic & mask_f & in_any_bin, sat_cnt, torch.zeros_like(sat_cnt))
            sature[:, f, :] += torch.einsum("rm,rmb->rb", c_s, in_bin_f)

            # Chromaticite speculaire Q14
            m_chi = valide_ns & mask_f & rho_ok_f[:, None] & (th_est < 16.0) & (x_spec_f > 2.0 * sigma_x_c).all(dim=-1)
            if m_chi.any():
                snr = (x_spec_f / sigma_x_c.clamp_min(1e-12)).amin(dim=-1).clamp(0.0, 20.0)
                w_c = torch.where(m_chi, snr * snr * ns_cnt, torch.zeros_like(snr))
                xs_pos = x_spec_f.clamp_min(1e-9)
                chi_r = torch.log(xs_pos[..., 0] / xs_pos[..., 1]).clamp(-2.5, 2.5)
                chi_b = torch.log(xs_pos[..., 2] / xs_pos[..., 1]).clamp(-2.5, 2.5)
                chi_acc[:, f, 0] += (w_c * chi_r).sum(dim=1)
                chi_acc[:, f, 1] += (w_c * chi_b).sum(dim=1)
                pchi_acc[:, f] += w_c.sum(dim=1)

    # Finalisation des statistiques suffisantes identique a `photometrie.py`
    sigma_scene2 = torch.cat(sig2_samples).median().clamp_min(1e-18) if sig2_samples else torch.tensor(1e-4, device=device)
    sigma_scene = torch.sqrt(sigma_scene2)
    sigma_diffus = (1.4826 * torch.cat(diff_res_samples).median()) if diff_res_samples else torch.tensor(0.03, device=device)
    seuil_sat_brut_est = torch.cat(ss_brut_samples).median().clamp(0.4, 5.0) if ss_brut_samples else torch.tensor(1.8, device=device)

    plein = (compte > 0) & (somme_sig2 > 0)
    x_bar = torch.where(plein.unsqueeze(-1), somme_x / compte.clamp_min(1.0).unsqueeze(-1), torch.zeros_like(somme_x))
    exces_rvb = x_bar / sigma_scene
    # Echelle physique (annule exp_scale a un facteur de jitter pres)
    exces_brut_rvb = x_bar / exp_scale
    w_raw = torch.where(plein, sigma_scene2 * (compte * compte) / somme_sig2.clamp_min(1e-30), torch.zeros_like(compte))
    poids_ang = torch.where(plein, w_raw.clamp(0.25 * compte, 4.0 * compte), torch.zeros_like(compte))
    tot_ang = compte_ns_geom + sature
    taux_sature = torch.where(tot_ang > 0, sature / tot_ang.clamp_min(1.0), torch.zeros_like(sature))
    chi_spec = torch.where((pchi_acc > 0).unsqueeze(-1), chi_acc / pchi_acc.clamp_min(1e-12).unsqueeze(-1), torch.zeros_like(chi_acc))

    # Micro-relief F1-4 (amortissement multi-rebonds + modulation spatiale et correlee a la courbure 2,5x-4x sur rocher/tissu !)
    micro_relief = None
    if has_relief_scene and rel_params_r is not None:
        rho_g = rho_d.mean(dim=-1).clamp(0.02, 0.95)  # [R]
        damping = 1.0 / (1.0 + rel_params_r[:, 5] * rho_g)
        p_rn = (pts - pts.mean(dim=0, keepdim=True)) / pts.std(dim=0, keepdim=True).clamp_min(1.0)
        r_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
        freq_sp = float(torch.empty(1, device=device).uniform_(1.2, 3.5, generator=gen).item())
        amp_sp = float(torch.empty(1, device=device).uniform_(0.15, 0.42, generator=gen).item())
        spat_log = amp_sp * torch.sin(freq_sp * (p_rn @ r_dir) + float(torch.rand(1, device=device, generator=gen).item()) * 6.28)
        # Couplage physique courbure locale -> amplitude F1-4 (reproduit le facteur 2,6x mesure sur `rock_mr` et surfaces courbes !)
        c_med = courbure.median()
        c_std = courbure.std().clamp_min(0.002)
        c_rel = ((courbure - c_med) / c_std).clamp(-2.0, 2.5)
        beta_curv = float(torch.empty(1, device=device).uniform_(0.0, 1.15, generator=gen).item())
        mod_amp = torch.exp((0.30 * beta_curv * c_rel + spat_log).clamp(-0.75, 0.85))  # 0,47x a 2,34x (~4,5x crete-a-crete)
        mod_sh = torch.exp((0.15 * beta_curv * c_rel + 0.65 * spat_log).clamp(-0.55, 0.65))
        rel_noise = (1.0 + torch.randn((R, 5), device=device, generator=gen) * 0.14).clamp(0.55, 1.55)
        l1_max = (rel_params_r[:, 0] * damping * mod_amp * rel_noise[:, 0]).clamp_min(0.004)
        l2_max = (rel_params_r[:, 2] * damping * mod_amp * rel_noise[:, 2]).clamp_min(0.004)
        # Modulation locale d'anisotropie sur les cretes/plis 3D (flat face a1 ~ 0.15 -> crete a1 ~ 0.84 sur un MEME rocher !)
        if relief_ridge_aniso > 0.0:
            an_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
            an_wave = torch.sin(3.2 * (p_rn @ an_dir) + float(torch.rand(1, device=device, generator=gen).item()) * 6.28)
            an_mod = torch.exp((-relief_ridge_aniso * (0.45 * c_rel + 0.55 * an_wave)).clamp(-1.4, 0.8))
        else:
            an_mod = torch.ones(R, device=device)
        l1_min = torch.minimum((rel_params_r[:, 1] * damping * mod_amp * an_mod * rel_noise[:, 1]).clamp_min(0.002), l1_max * 0.96)
        a1 = ((l1_max - l1_min) / (l1_max + l1_min + 1e-6)).clamp(0.0, 1.0)
        l2_min = torch.minimum((rel_params_r[:, 3] * damping * mod_amp * an_mod * rel_noise[:, 3]).clamp_min(0.002), l2_max * 0.96)
        a2 = ((l2_max - l2_min) / (l2_max + l2_min + 1e-6)).clamp(0.0, 1.0)
        sh = (rel_params_r[:, 4] * damping * mod_sh * rel_noise[:, 4]).clamp_min(0.004)
        ratio_ec = (l1_max / l2_max.clamp_min(1e-4)).clamp(0.1, 10.0)
        micro_relief = torch.stack([l1_max, l1_min, a1, l2_max, l2_min, a2, sh, ratio_ec], dim=-1)

    out_dict = preparer_entrees_graphe_torch(
        exces_brut_rvb=exces_brut_rvb,
        exces_rvb=exces_rvb,
        poids_ang=poids_ang,
        compte_ang=compte,
        compte_sature=sature,
        taux_sature=taux_sature,
        chi_spec=chi_spec,
        poids_chi=pchi_acc,
        tranches_centres_deg=centres_deg,
        poids_px=poids_px,
        centres_3d=pts,
        normales_moy=normals,
        courbure_locale=courbure,
        aretes=aretes,
        longueurs_aretes=longueurs,
        sigma_diffus=sigma_diffus,
        seuil_sature_brut=seuil_sat_brut_est,
        micro_relief=micro_relief,
    )
    out_dict["raw_pool"] = {
        "exces_brut_rvb": exces_brut_rvb,
        "exces_rvb": exces_rvb,
        "poids_ang": poids_ang,
        "compte_ang": compte,
        "compte_sature": sature,
        "taux_sature": taux_sature,
        "chi_spec": chi_spec,
        "poids_chi": pchi_acc,
        "poids_px": poids_px,
        "centres_3d": pts,
        "normales_moy": normals,
        "courbure_locale": courbure,
        "tranches_centres_deg": centres_deg,
        "sigma_diffus": sigma_diffus,
        "seuil_sature_brut": seuil_sat_brut_est,
        "micro_relief": micro_relief,
    }
    return out_dict


@torch.no_grad()
def generer_graphe_entrainement(
    device: torch.device,
    R: int = 320,
    scenario: int | None = None,
    force_n_vues: int | None = None,
    avec_recoloration: bool = True,
    gen: torch.Generator | None = None,
) -> dict[str, Any]:
    """Genere un graphe RAG complet (plus son jumeau recolore P1) sur GPU avec cibles exactes."""
    if scenario is None:
        # Distribution equilibree couvrant tous les pieges du projet sans jamais toucher banc-synthese/
        r_s = float(torch.rand(1, device=device, generator=gen).item())
        if r_s < 0.14:
            scenario = 0  # homogene constant / facettes multicolores (inclut 35 % avec micro-relief!)
        elif r_s < 0.30:
            scenario = 1  # homogene a derive continue / veines du bois (s06b)
        elif r_s < 0.44:
            scenario = 2  # bande fine 2-6 % (s02c)
        elif r_s < 0.56:
            scenario = 3  # cavite concave inter-reflexions (s07_bol)
        elif r_s < 0.76:
            scenario = 5  # objet composite metal brosse + plastique noir + petit insert colore Q14 (moka_pot / s06a)
        else:
            scenario = 4  # multi-materiaux general K in [2, 8] (s01, s03, sneakers)

    if scenario == 3:
        forme_type = 2  # bol / cavite concave
    elif scenario == 0 and float(torch.rand(1, device=device, generator=gen).item()) < 0.35:
        forme_type = 1  # polyedre a facettes
    else:
        # 6 geometries 3D generales (ellipsoide, polyedre, bol, rocher, assiette/plat, calotte+bord)
        forme_type = int(torch.randint(0, 6, (1,), device=device, generator=gen).item())

    surf = _echantillonner_surface_rag(R, forme_type, device, gen=gen)
    pts = surf["pts"]
    normals = surf["normals"]
    aretes = surf["aretes"]

    mat_id, K, drift, color_zone = _assigner_partition(pts, surf["is_cavity"], scenario, device, gen=gen)
    # ~30 % global de scenes micro-relief (42 % des temoins K=1 pour rock_mr, 50 % sc=4 pour multi-tissus, 0 % sc=5 BRDF pur !)
    p_rel = 0.42 if scenario == 0 else (0.12 if scenario == 1 else (0.50 if scenario == 4 else (0.20 if scenario in (2, 3) else 0.0)))
    has_relief_scene = float(torch.rand(1, device=device, generator=gen).item()) < p_rel
    relief_ridge_aniso = (
        float(torch.empty(1, device=device).uniform_(0.35, 1.05, generator=gen).item())
        if (has_relief_scene and (K == 1 or forme_type == 3))
        else (float(torch.empty(1, device=device).uniform_(0.0, 0.20, generator=gen).item()) if has_relief_scene else 0.0)
    )
    include_metal_pair = (K >= 2) and (not has_relief_scene) and (scenario == 5 or float(torch.rand(1, device=device, generator=gen).item()) < 0.35)
    mats = _echantillonner_materiaux(K, device, include_metal_pair=include_metal_pair, include_relief=has_relief_scene, gen=gen)

    # Derive continue intra-materiau en multi-materiaux STRICTEMENT sur les METAUX (usure/brossage +/-0,12..0,34 dex + facettes !)
    # Jamais sur les dielectriques en multi-materiaux (evite d'ecraser sep_spheres et les paires dielectriques subtiles s01/s06a)
    is_metal_r = mats["is_metal"][mat_id]
    if scenario >= 2 and is_metal_r.any() and float(torch.rand(1, device=device, generator=gen).item()) < 0.75:
        p_n0 = (pts - pts.mean(dim=0, keepdim=True)) / pts.std(dim=0, keepdim=True).clamp_min(1.0)
        m_dir = F.normalize(torch.randn(3, device=device, generator=gen), dim=-1)
        freq_d = float(torch.empty(1, device=device).uniform_(1.2, 4.0, generator=gen).item())
        wave = (0.55 * torch.sin(freq_d * (p_n0 @ m_dir) + float(torch.rand(1, device=device, generator=gen).item()) * 6.28) + 0.45 * (p_n0 @ m_dir)).clamp(-1.0, 1.0)
        amp_met = float(torch.empty(1, device=device).uniform_(0.12, 0.34, generator=gen).item())
        drift_extra = torch.where(is_metal_r, wave * amp_met, torch.zeros_like(wave))
        fid = surf["facet_id"]
        if (fid >= 0).any():
            n_f = int(fid.max().item()) + 1
            f_jit = torch.empty(n_f, device=device).uniform_(-0.16, 0.16, generator=gen)
            drift_extra = drift_extra + torch.where(is_metal_r & (fid >= 0), f_jit[fid.clamp_min(0)], torch.zeros_like(drift_extra))
        drift = drift + drift_extra

    # Parametres par region (incluant la derive continue de rugosite intra-materiau)
    log_a_r = (mats["log_a"][mat_id] + drift).clamp(-3.1, -0.05)
    alpha_r = torch.pow(10.0, log_a_r)
    f0_r = mats["f0_rgb"][mat_id]
    sigma_on_r = mats["sigma_on"][mat_id]
    beck_mix_r = mats["beck_mix"][mat_id]
    clearcoat_r = mats["clearcoat"][mat_id]
    alpha_cc_r = mats["alpha_cc"][mat_id]
    sheen_r = mats["sheen"][mat_id]
    has_relief_r = mats["has_relief"][mat_id]
    rel_params_r = mats["rel_params"][mat_id] if has_relief_scene else None

    # Dispositif aleatoire P8 : 42 % a V = 1 (palier 1 natif renforce), 58 % multi-vues V in [2, 10]
    if force_n_vues is not None:
        V = int(force_n_vues)
    else:
        rv = float(torch.rand(1, device=device, generator=gen).item())
        V = 1 if rv < 0.42 else (2 if rv < 0.50 else (4 if rv < 0.64 else int(torch.randint(6, 11, (1,), device=device, generator=gen).item())))
    M = int(torch.randint(16, 65, (1,), device=device, generator=gen).item())
    led_world_fixed = float(torch.rand(1, device=device, generator=gen).item()) < 0.25

    dist_cam = float(torch.empty(1, device=device).uniform_(350.0, 950.0, generator=gen).item())
    # Pose 0 face a +z, autres poses sur calotte superieure
    cam_dirs = torch.zeros((V, 3), device=device)
    cam_dirs[0] = torch.tensor([0.0, 0.0, 1.0], device=device)
    if V > 1:
        az = torch.linspace(0.0, 2.0 * math.pi * (1.0 - 1.0 / V), V - 1, device=device) + float(torch.rand(1, device=device, generator=gen).item()) * 6.28
        el = torch.empty(V - 1, device=device).uniform_(0.35, 1.20, generator=gen)  # 20 a 68 deg
        cam_dirs[1:] = torch.stack([torch.cos(el) * torch.cos(az), torch.cos(el) * torch.sin(az), torch.sin(el)], dim=-1)
    cam_pos = cam_dirs * dist_cam
    # Reperes camera (z_cam pointe vers l'objet)
    z_c = F.normalize(-cam_pos, dim=-1)
    up = torch.tensor([0.0, 1.0, 0.0], device=device).expand(V, 3)
    up = torch.where(z_c[:, 1:2].abs() > 0.9, torch.tensor([1.0, 0.0, 0.0], device=device).expand(V, 3), up)
    x_c = F.normalize(torch.cross(up, z_c, dim=-1), dim=-1)
    y_c = torch.cross(z_c, x_c, dim=-1)
    cam_rot = torch.stack([x_c, y_c, z_c], dim=-1)  # [V, 3, 3]

    # Dome LED aleatoire P8 : plusieurs anneaux / hemisphere aleatoire (M in [16, 64], couvre petits et grands angles)
    ang_l = torch.linspace(0.0, 2.0 * math.pi * (1.0 - 1.0 / M), M, device=device) + torch.randn(M, device=device, generator=gen) * 0.25
    if led_world_fixed:
        el_w = torch.empty(M, device=device).uniform_(0.30, 1.48, generator=gen)
        led_local = torch.stack([torch.cos(el_w) * torch.cos(ang_l), torch.cos(el_w) * torch.sin(ang_l), torch.sin(el_w)], dim=-1) * dist_cam
    else:
        # P8 general : 50 % des graphes V = 1 en anneau a ouverture centrale (16-32 deg -> 36-56 deg) pour forcer l'apprentissage
        # des queues speculaires larges (Bins 3/4/5) quand aucun flash n'eclaire la normale face camera !
        if V == 1 and float(torch.rand(1, device=device, generator=gen).item()) < 0.50:
            th_lo = float(torch.empty(1, device=device).uniform_(16.0, 32.0, generator=gen).item())
            th_hi = float(torch.empty(1, device=device).uniform_(max(th_lo + 12.0, 36.0), 56.0, generator=gen).item())
            theta_l = torch.empty(M, device=device).uniform_(math.radians(th_lo), math.radians(th_hi), generator=gen)
        else:
            theta_l = torch.empty(M, device=device).uniform_(math.radians(6.0), math.radians(48.0), generator=gen)
        r_l = dist_cam * torch.sin(theta_l)
        z_l = dist_cam * (1.0 - torch.cos(theta_l)) * torch.empty(M, device=device).uniform_(0.3, 1.0, generator=gen)
        led_local = torch.stack([r_l * torch.cos(ang_l), r_l * torch.sin(ang_l), z_l], dim=-1)
    led_mu = torch.empty(M, device=device).uniform_(0.0, 1.8, generator=gen)
    led_i0 = torch.empty(M, device=device).uniform_(0.12e5, 0.50e5, generator=gen) * (dist_cam / 500.0) ** 2

    # Bruit residuel de calibration LED (+/- 2.5%), teinte LED (+/- 5%), echelle d'exposition realiste (E*k ~ 0.4..2.0)
    gain_err = torch.exp(torch.randn(M, device=device, generator=gen) * 0.025)
    led_tint = torch.exp(torch.randn(3, device=device, generator=gen) * 0.05)
    led_tint = led_tint / led_tint.mean()
    # Melange bimodal realiste : 60 % regime propre (scenes synthetiques s01..s07 : sig_d ~ 0.015-0.03)
    # + 40 % regime scanner reel bruite (moka_pot/rock/sneakers : sig_d ~ 0.06-0.20) !
    exp_scale = float(torch.exp(torch.empty(1, device=device).uniform_(math.log(2.0), math.log(7.5), generator=gen)).item())
    seuil_sat_phys = float(torch.empty(1, device=device).uniform_(0.75, 1.15, generator=gen).item())
    est_scanner_reel = float(torch.rand(1, device=device, generator=gen).item()) < 0.40
    if est_scanner_reel:
        kappa_noise = float(torch.exp(torch.empty(1, device=device).uniform_(math.log(1.0), math.log(7.5), generator=gen)).item())
        scatter_rel = float(torch.empty(1, device=device).uniform_(0.03, 0.14, generator=gen).item())
    else:
        kappa_noise = float(torch.exp(torch.empty(1, device=device).uniform_(math.log(0.15), math.log(1.8), generator=gen)).item())
        scatter_rel = 0.0
    noise_a = 1.5e-6 * kappa_noise
    noise_b = 3.0e-3 * kappa_noise
    # Erreur de normale bimodale realiste : propre (0,0-0,45 deg) sur surfaces lisses/CAO, bruitee (0,6-5,5 deg) sur scans reels !
    p_n = (pts - pts.mean(dim=0, keepdim=True)) / pts.std(dim=0, keepdim=True).clamp_min(1.0)
    if est_scanner_reel:
        sig_smooth_deg = float(torch.empty(1, device=device).uniform_(2.5, 5.5, generator=gen).item()) if float(torch.rand(1, device=device, generator=gen).item()) < 0.35 else float(torch.empty(1, device=device).uniform_(0.6, 2.2, generator=gen).item())
        sig_jit_deg = float(torch.empty(1, device=device).uniform_(0.25, 0.90, generator=gen).item())
    else:
        sig_smooth_deg = float(torch.empty(1, device=device).uniform_(0.0, 0.45, generator=gen).item())
        sig_jit_deg = float(torch.empty(1, device=device).uniform_(0.0, 0.25, generator=gen).item())
    w_freq = torch.randn((3, 3), device=device, generator=gen) * 1.5
    phase = torch.rand((1, 3), device=device, generator=gen) * 6.28
    smooth_n = torch.sin(p_n @ w_freq + phase) * math.radians(sig_smooth_deg)
    normal_noise_r = smooth_n + torch.randn((R, 3), device=device, generator=gen) * math.radians(sig_jit_deg)

    # Albedos diffus (original + jumeau recolore P1) incluant des dielectriques tres sombres (plastique noir moka_pot rho ~ 0.01..0.04)
    n_cz = int(color_zone.max().item()) + 1
    pal1 = torch.empty((n_cz, 3), device=device).uniform_(0.04, 0.88, generator=gen)
    # 25 % de zones tres sombres (bakelite / plastique noir / caoutchouc)
    dark_z = torch.rand(n_cz, device=device, generator=gen) < 0.25
    pal1_dark = torch.empty((n_cz, 3), device=device).uniform_(0.008, 0.045, generator=gen)
    pal1 = torch.where(dark_z[:, None], pal1_dark, pal1)
    rho1 = (pal1[color_zone] + torch.randn((R, 3), device=device, generator=gen) * 0.008).clamp(0.005, 0.95)

    # En scenario 5, forcer frequemment la classe 1 (poignee) a etre tres sombre (bakelite / plastique noir moka_pot)
    if scenario == 5 and float(torch.rand(1, device=device, generator=gen).item()) < 0.60:
        dark_p = torch.empty((1, 3), device=device).uniform_(0.008, 0.045, generator=gen)
        rho1 = torch.where((mat_id == 1)[:, None], dark_p.expand(R, 3), rho1)

    tranches_bornes = torch.tensor(TRANCHES_DEFAUT, device=device, dtype=torch.float32)

    entrees = _simuler_observations_et_binner(
        pts=pts, normals=normals, courbure=surf["courbure"], poids_px=surf["poids_px"],
        aretes=aretes, longueurs=surf["longueurs"], ao=surf["ao"], is_cavity=surf["is_cavity"],
        alpha_r=alpha_r, is_metal_r=is_metal_r, f0_r=f0_r, sigma_on_r=sigma_on_r,
        beck_mix_r=beck_mix_r, clearcoat_r=clearcoat_r, alpha_cc_r=alpha_cc_r, sheen_r=sheen_r,
        rho_d=rho1, rel_params_r=rel_params_r, has_relief_scene=has_relief_scene, relief_ridge_aniso=relief_ridge_aniso,
        cam_pos=cam_pos, cam_rot=cam_rot, led_local=led_local, led_mu=led_mu, led_i0=led_i0,
        led_world_fixed=led_world_fixed, gain_err=gain_err, led_tint=led_tint, exp_scale=exp_scale,
        seuil_sat_phys=seuil_sat_phys, noise_a=noise_a, noise_b=noise_b, scatter_rel=scatter_rel, normal_noise_r=normal_noise_r,
        tranches_bornes=tranches_bornes, gen=gen,
    )

    entrees_recol = None
    if avec_recoloration:
        pal2 = torch.empty((n_cz, 3), device=device).uniform_(0.04, 0.88, generator=gen)
        rho2 = (pal2[color_zone] + torch.randn((R, 3), device=device, generator=gen) * 0.015).clamp(0.02, 0.95)
        entrees_recol = _simuler_observations_et_binner(
            pts=pts, normals=normals, courbure=surf["courbure"], poids_px=surf["poids_px"],
            aretes=aretes, longueurs=surf["longueurs"], ao=surf["ao"], is_cavity=surf["is_cavity"],
            alpha_r=alpha_r, is_metal_r=is_metal_r, f0_r=f0_r, sigma_on_r=sigma_on_r,
            beck_mix_r=beck_mix_r, clearcoat_r=clearcoat_r, alpha_cc_r=alpha_cc_r, sheen_r=sheen_r,
            rho_d=rho2, rel_params_r=rel_params_r, has_relief_scene=has_relief_scene, relief_ridge_aniso=relief_ridge_aniso,
            cam_pos=cam_pos, cam_rot=cam_rot, led_local=led_local, led_mu=led_mu, led_i0=led_i0,
            led_world_fixed=led_world_fixed, gain_err=gain_err, led_tint=led_tint, exp_scale=exp_scale,
            seuil_sat_phys=seuil_sat_phys, noise_a=noise_a, noise_b=noise_b, scatter_rel=scatter_rel, normal_noise_r=normal_noise_r,
            tranches_bornes=tranches_bornes, gen=gen,
        )

    # Cibles d'aretes exactes
    u, v = aretes[:, 0], aretes[:, 1]
    edge_diff = (mat_id[u] != mat_id[v]).to(torch.float32)
    edge_drift = ((mat_id[u] == mat_id[v]) & ((drift[u] - drift[v]).abs() > 0.02)).to(torch.float32)
    # `edge_blind`: aucune tranche etroite (< 15 deg) ni micro-relief ; `edge_mid_obs`: tranche moyenne (< 30 deg, Bins 0-4) ou relief
    obs = entrees["stats"]["obs_mask"]
    etroit = entrees["stats"]["etroit"]
    mid_bins = tranches_bornes.mean(dim=1) < 30.0
    comm_nar = (obs[u] & obs[v] & etroit.unsqueeze(0)).any(dim=1)
    comm_mid = (obs[u] & obs[v] & mid_bins.unsqueeze(0)).any(dim=1)
    both_rel = entrees["stats"]["mr_ok"][u] & entrees["stats"]["mr_ok"][v]
    edge_blind = (~(comm_nar | both_rel)).to(torch.float32)
    edge_mid_obs = (comm_mid | both_rel).to(torch.float32)

    # Cibles auxiliaires physiques par region [R, 6]
    phys_target = torch.stack([
        log_a_r,
        is_metal_r.to(torch.float32),
        f0_r[:, 0],
        f0_r[:, 1],
        f0_r[:, 2],
        has_relief_r.to(torch.float32),
    ], dim=-1)

    # Echantillonnage de paires non locales pour entrainer `nonlocal_head` (RAG-2)
    # Sur scenario == 1 (rampe continue +/-0,55 dex sur dielectrique), ne JAMAIS apprendre a nonlocal_head (sans contexte spatial)
    # que deux extremites opposees de la rampe sont le meme materiau (c'est RAG-1 avec contexte spatial qui fusionne la rampe !)
    n_nl = min(512, R * 2)
    nl_u = torch.randint(0, R, (n_nl,), device=device, generator=gen)
    nl_v = torch.randint(0, R, (n_nl,), device=device, generator=gen)
    non_self = nl_u != nl_v
    if scenario == 1:
        non_self = non_self & ((drift[nl_u] - drift[nl_v]).abs() < 0.14)
    nl_u, nl_v = nl_u[non_self], nl_v[non_self]
    nl_diff = (mat_id[nl_u] != mat_id[nl_v]).to(torch.float32)

    return {
        "entrees": entrees,
        "entrees_recol": entrees_recol,
        "mat_id": mat_id,
        "K": K,
        "scenario": scenario,
        "drift": drift,
        "edge_diff": edge_diff,
        "edge_drift": edge_drift,
        "edge_blind": edge_blind,
        "edge_mid_obs": edge_mid_obs,
        "phys_target": phys_target,
        "nl_u": nl_u,
        "nl_v": nl_v,
        "nl_diff": nl_diff,
    }

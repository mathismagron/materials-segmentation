"""Débruite la seule lumière indirecte du traceur. La lumière directe des LED, presque sans grain, reste telle quelle.

Filtre à trous (Dammertz et al. 2010) sur la grille des pixels de la vue de référence ou des cellules, arrêté aux changements de point, de normale et de matière, et guidé par
la variance mesurée entre les deux moitiés d'échantillons (Schied et al. 2017, SVGF). L'irradiance est séparée de l'albédo avant filtrage : la couleur et la trame restent nettes.
"""

import torch

NOYAU = (0.25, 0.5, 0.25)
FOND = 0.02  # ajouté à l'albédo avant de diviser


def filtrer(x, var, place, forme, P, N, mat, mm, pas=(1, 2, 4), ecart=2.0):
    """`x` : [n, M, L, 3] valeurs de `n` points posés aux cases `place` d'une grille `forme`, `M` lectures par point. `var` : [n, M, L] leur variance (luminance).
    `P`, `N` : [n, 3], `mat` : [n] (-1 : hors objet), `mm` : taille d'une case. `ecart` : largeur de l'arrêt sur les valeurs, en écarts types."""
    H, W = forme
    n, M, L, _ = x.shape
    dense = lambda v, vide=0: v.new_full((H * W, *v.shape[1:]), vide).index_copy_(0, place, v).view(H, W, *v.shape[1:])
    x, var, P, N = dense(x), dense(var), dense(P), dense(N)
    mat = dense(mat, -1)
    present = dense(torch.ones(n, 1, dtype=torch.bool, device=x.device))[..., 0] & (mat >= 0)
    lum = x.mean(-1)
    for s in pas:
        v = _lisser3(var, present)
        inv = 1 / (ecart * v.clamp_min(0).sqrt() + 1e-4 * lum.abs() + 1e-7)
        somme, poids, v2 = torch.zeros_like(x), torch.zeros_like(lum), torch.zeros_like(lum)
        for i, dy in enumerate((-s, 0, s)):
            for j, dx in enumerate((-s, 0, s)):
                rouler = lambda t: torch.roll(t, (-dy, -dx), (0, 1))
                d = rouler(P) - P
                plan = (d * N).sum(-1).abs()
                g = NOYAU[i] * NOYAU[j] * (rouler(mat) == mat) * present * rouler(present) * (d.norm(dim=-1) < 2.5 * s * mm)
                g = g * torch.exp(-plan / (0.5 * s * mm)) * (N * rouler(N)).sum(-1).clamp_min(0) ** 32
                w = g[..., None, None] * torch.exp(-(rouler(lum) - lum).abs() * inv)
                somme += rouler(x) * w[..., None]
                poids += w
                v2 += rouler(var) * w * w
                del w
        garde = poids > 1e-8
        x = torch.where(garde[..., None], somme / poids.clamp_min(1e-8)[..., None], x)
        var = torch.where(garde, v2 / poids.clamp_min(1e-8) ** 2, var)
        lum = x.mean(-1)
    return x.view(H * W, M, L, 3)[place]


def _lisser3(v, present):
    """Moyenne 3 x 3 de la variance sur les seules cases occupées : estimée sur deux moitiés, elle est elle-même très bruitée."""
    m = present[..., None, None].to(v.dtype)
    s, c = torch.zeros_like(v), torch.zeros_like(m)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            s += torch.roll(v * m, (dy, dx), (0, 1))
            c += torch.roll(m, (dy, dx), (0, 1))
    return s / c.clamp_min(1)


def indirect(a, b, albedo, place, forme, P, N, mat, mm, **k):
    """Lumière indirecte débruitée [n, M, L, 3] à partir des deux moitiés d'échantillons `a` et `b` [n, M, L, 3]. `albedo` : [n, M, 3] au point touché."""
    f = (albedo + FOND)[:, :, None]
    a, b = a / f, b / f
    var = ((a - b).mean(-1) / 2) ** 2
    return filtrer((a + b) / 2, var, place, forme, P, N, mat, mm, **k) * f

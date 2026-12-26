"""Débruite la seule lumière indirecte du traceur. La lumière directe des LED, presque sans grain, reste telle quelle.

Filtre à trous (Dammertz et al. 2010) sur la grille des pixels de la vue de référence ou des cellules, arrêté aux changements de point, de normale et de matière, et guidé par
la variance mesurée entre les deux moitiés d'échantillons (Schied et al. 2017, SVGF). L'irradiance est séparée de l'albédo avant filtrage : la couleur et la trame restent nettes.
"""

import torch

NOYAU = (0.25, 0.5, 0.25)
FOND = 0.02  # ajouté à l'albédo avant de diviser


def filtrer(x, var, place, forme, P, N, mat, mm, pas=(1, 2, 4), ecart=2.0):
    """`x` : [n, M, L, 3] valeurs de `n` points posés aux cases `place` d'une grille `forme`, `M` lectures par point. `var` : [n, M, L] leur variance (luminance).
    `P`, `N` : [n, 3], `mat` : [n] (-1 : hors objet, gardé tel quel), `mm` : taille d'une case. `ecart` : largeur de l'arrêt sur les valeurs, en écarts types.

    Seuls les points de l'objet sont parcourus : chacun va chercher ses voisins par leur numéro, la grille ne sert qu'à les trouver."""
    H, W = forme
    n = len(x)
    num = place.new_full((H * W,), -1)
    num[place] = torch.arange(n, device=place.device)
    y0, x0 = place // W, place % W
    objet = mat >= 0

    def voisin(dy, dx):
        y, z = y0 + dy, x0 + dx
        dedans = (y >= 0) & (y < H) & (z >= 0) & (z < W)
        q = torch.where(dedans, num[torch.where(dedans, y * W + z, 0)], -1)
        return q.clamp_min(0), q >= 0

    lum = x.mean(-1)
    proches = [voisin(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
    for s in pas:
        # La variance, estimée sur deux moitiés seulement, est elle-même très bruitée : moyenne sur les voisins immédiats
        somme, compte = torch.zeros_like(var), torch.zeros_like(x0, dtype=var.dtype)
        for q, ok in proches:
            ok = (ok & objet[q]).to(var.dtype)
            somme += var.index_select(0, q) * ok[:, None, None]
            compte += ok
        inv = 1 / (ecart * (somme / compte.clamp_min(1)[:, None, None]).clamp_min(0).sqrt() + 1e-4 * lum.abs() + 1e-7)
        somme, poids, v2 = torch.zeros_like(x), torch.zeros_like(lum), torch.zeros_like(lum)
        for i, dy in enumerate((-s, 0, s)):
            for j, dx in enumerate((-s, 0, s)):
                q, ok = voisin(dy, dx)
                d = P[q] - P
                g = NOYAU[i] * NOYAU[j] * (ok & objet & (mat[q] == mat) & (d.norm(dim=-1) < 2.5 * s * mm))
                g = g * torch.exp(-(d * N).sum(-1).abs() / (0.5 * s * mm)) * (N * N[q]).sum(-1).clamp_min(0) ** 32
                w = g[:, None, None] * torch.exp(-(lum.index_select(0, q) - lum).abs() * inv)
                somme.addcmul_(x.index_select(0, q), w[..., None])
                poids += w
                v2.addcmul_(var.index_select(0, q), w * w)
        garde = poids > 1e-8
        x = torch.where(garde[..., None], somme / poids.clamp_min(1e-8)[..., None], x)
        var = torch.where(garde, v2 / poids.clamp_min(1e-8) ** 2, var)
        lum = x.mean(-1)
    return x


def indirect(a, b, albedo, place, forme, P, N, mat, mm, **k):
    """Lumière indirecte débruitée [n, M, L, 3] à partir des deux moitiés d'échantillons `a` et `b` [n, M, L, 3]. `albedo` : [n, M, 3] au point touché."""
    f = (albedo + FOND)[:, :, None]
    a, b = a / f, b / f
    var = ((a - b).mean(-1) / 2) ** 2
    return filtrer((a + b) / 2, var, place, forme, P, N, mat, mm, **k) * f

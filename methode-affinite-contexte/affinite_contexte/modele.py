"""Réseau d'affinités en contexte : lit toute la scène et donne à chaque cellule un vecteur `z`.

La log-cote « même matériau » de deux cellules vaut `biais - |z_i - z_j|^2`. Le transformeur central voit toutes les
zones de l'objet à la fois : la même différence de brillance peut donc être une usure ou un changement de matériau
selon le reste de la scène.
"""

import math
from dataclasses import dataclass

import torch
import torch.nn.functional as F
from torch import nn

from .descripteurs import N_CANAUX, N_RELIEF, centrer, descripteurs

I_NORMALE, I_POSITION = N_CANAUX - 7, N_CANAUX - 4  # x, y, z de la normale lissée, puis de la position
I_TEINTE = N_CANAUX - 20  # teinte du reflet sur trois couleurs, puis sa force
N_ENTREE = N_CANAUX + 3
CELLULES_MIN = 20  # un matériau visible sur moins de cellules n'est pas compté


@dataclass
class Rasters:
    """`x` : canaux par cellule [C, H, W]. `relief` : pentes en pleine résolution [6, H q, W q]. Masques associés."""
    x: torch.Tensor
    relief: torch.Tensor
    masque: torch.Tensor
    masque_px: torch.Tensor
    q: int


def rasteriser(lot, gris=None, garder=None):
    canaux, relief, log_rgb = descripteurs(lot, gris, garder=garder)
    return _raster(lot, canaux, relief, log_rgb - log_rgb.median(0).values)


def cote_a_cote(lots, gris=None):
    """Pose plusieurs objets dans une même scène, centrée en commun. Rend aussi le numéro d'objet de chaque cellule."""
    d = [descripteurs(lot, gris) for lot in lots]
    canaux, couleur = centrer([x[0] for x in d]), torch.cat([x[2] for x in d]).median(0).values
    rs = [_raster(lot, c, x[1], x[2] - couleur) for lot, c, x in zip(lots, canaux, d)]
    H, q = max(r.x.shape[1] for r in rs), rs[0].q
    assert all(r.q == q for r in rs)
    colle = lambda ts, k: torch.cat([F.pad(t, (0, 4 * k, 0, H * k - t.shape[-2])) for t in ts], -1)
    r = Rasters(colle([r.x for r in rs], 1), colle([r.relief for r in rs], q), colle([r.masque for r in rs], 1),
                colle([r.masque_px for r in rs], q), q)
    return r, colle([r_.masque * i for i, r_ in enumerate(rs)], 1)[r.masque > 0].long()


def _raster(lot, canaux, relief, log_rgb):
    H = -(-lot.H // 4) * 4
    W = -(-lot.W // 4) * 4
    ligne, colonne = lot.grille // lot.W, lot.grille % lot.W
    x = canaux.new_zeros(N_ENTREE, H, W)
    x[:, ligne, colonne] = torch.cat([canaux, log_rgb.clamp(-4, 4)], 1).T
    m = canaux.new_zeros(H, W)
    m[ligne, colonne] = 1
    q = lot.q
    lp, cp = lot.px // (lot.W * q), lot.px % (lot.W * q)
    r = canaux.new_zeros(N_RELIEF, H * q, W * q)
    r[:, lp, cp] = relief.T
    mp = canaux.new_zeros(H * q, W * q)
    mp[lp, cp] = 1
    return Rasters(x, r, m, mp, q)


def reduire(r, f, dy=0, dx=0):
    """Regroupe les cellules par blocs de `f` x `f`, en moyenne sur l'objet. Le relief garde sa résolution.

    `dy`, `dx` : décalage des blocs, de 0 à `f` - 1 cellules (E031).
    """
    if f == 1:
        return r
    H, W = r.masque.shape
    h, w = (-(-(n + d) // (4 * f)) * 4 * f for n, d in ((H, dy), (W, dx)))
    bord = lambda t, k: F.pad(t, (dx * k, (w - W - dx) * k, dy * k, (h - H - dy) * k))
    m = bord(r.masque, 1)[None, None]
    s = F.avg_pool2d(m, f)
    x = F.avg_pool2d(bord(r.x, 1)[None] * m, f) / s.clamp_min(1e-6)
    taille = x[0, N_CANAUX - 1]  # logarithme de la taille d'une cellule, qui vient de grandir de `f`
    x[0, N_CANAUX - 1] = torch.where(s[0, 0] > 0, (taille + math.log(f)).clamp(-1, 1), taille)
    return Rasters(x[0], bord(r.relief, r.q), (s[0, 0] > 0).float(), bord(r.masque_px, r.q), r.q * f)


def transformer(r, k, perm=(0, 1, 2), teinte=False):
    """Une des 8 symétries du carré et une permutation des canaux de couleur, vecteurs compris. `teinte` : la couleur du reflet suit celle de la base,
    ce qu'aucun réseau n'avait appris avant E064."""
    x, rel, m, mp = r.x.clone(), r.relief.clone(), r.masque, r.masque_px
    x[-3:] = r.x[[N_CANAUX + p for p in perm]]
    if teinte:
        x[I_TEINTE:I_TEINTE + 3] = r.x[[I_TEINTE + p for p in perm]]
    if k & 1:  # miroir gauche-droite
        x, rel, m, mp = x.flip(-1), rel.flip(-1), m.flip(-1), mp.flip(-1)
        for i in (I_NORMALE, I_POSITION):
            x[i] = -x[i]
        rel[0], rel[2] = -rel[0], -rel[2]
    if k & 2:  # miroir haut-bas
        x, rel, m, mp = x.flip(-2), rel.flip(-2), m.flip(-2), mp.flip(-2)
        for i in (I_NORMALE + 1, I_POSITION + 1):
            x[i] = -x[i]
        rel[1], rel[3] = -rel[1], -rel[3]
    if k & 4:  # transposition : la seconde pente pointe vers le haut de l'image, d'où les signes
        x, rel, m, mp = x.transpose(-1, -2).clone(), rel.transpose(-1, -2), m.T, mp.T
        for i in (I_NORMALE, I_POSITION):
            x[[i, i + 1]] = x[[i + 1, i]]
        rel = torch.stack([-rel[1], -rel[0], -rel[3], -rel[2], rel[4], rel[5]])
    return Rasters(x, rel, m, mp, r.q)


class Bloc(nn.Module):
    """Bloc de convolution séparable, nul hors de l'objet."""

    def __init__(self, c, noyau=7):
        super().__init__()
        self.dw = nn.Conv2d(c, c, noyau, padding=noyau // 2, groups=c)
        self.norme = nn.LayerNorm(c)
        self.mlp = nn.Sequential(nn.Linear(c, 3 * c), nn.GELU(), nn.Linear(3 * c, c))
        self.echelle = nn.Parameter(torch.full((c,), 0.1))

    def forward(self, x, m):
        y = self.dw(x).permute(0, 2, 3, 1)
        ici = m[:, 0] > 0  # seules les cellules de l'objet passent dans le perceptron
        z = torch.zeros_like(y)
        z[ici] = (self.mlp(self.norme(y[ici])) * self.echelle).to(z.dtype)
        return (x + z.permute(0, 3, 1, 2)) * m


def _reduire(x, m):
    s = F.avg_pool2d(m, 2)
    return F.avg_pool2d(x, 2) / s.clamp_min(0.25), (s > 0).float()


JETONS_COTE = 44  # côté de la grille de jetons à l'entraînement (176 cellules)
JETONS_OBJET = 900  # nombre courant de jetons d'un objet à l'entraînement


def _rope(q, pos):
    """Encodage rotatif : une moitié des canaux pour la ligne, l'autre pour la colonne."""
    d = q.shape[-1] // 4
    f = 100.0 ** (-torch.arange(d, device=q.device, dtype=torch.float32) / d)
    a = torch.cat([pos[..., :1] * f, pos[..., 1:] * f], -1)[:, None]
    c, s = a.cos().to(q.dtype), a.sin().to(q.dtype)
    u, v = q.chunk(2, -1)
    return torch.cat([u * c - v * s, u * s + v * c], -1)


class Couche(nn.Module):
    def __init__(self, d, tetes):
        super().__init__()
        self.tetes = tetes
        self.n1, self.n2 = nn.LayerNorm(d), nn.LayerNorm(d)
        self.qkv, self.sortie = nn.Linear(d, 3 * d), nn.Linear(d, d)
        self.nq, self.nk = nn.LayerNorm(d // tetes), nn.LayerNorm(d // tetes)
        self.mlp = nn.Sequential(nn.Linear(d, 4 * d), nn.GELU(), nn.Linear(4 * d, d))
        self.e1, self.e2 = nn.Parameter(torch.full((d,), 0.1)), nn.Parameter(torch.full((d,), 0.1))

    def forward(self, x, pos, masque, gain=1.0):
        B, N, D = x.shape
        q, k, v = self.qkv(self.n1(x)).view(B, N, 3, self.tetes, -1).permute(2, 0, 3, 1, 4)
        q, k = _rope(self.nq(q), pos) * gain, _rope(self.nk(k), pos)
        y = F.scaled_dot_product_attention(q, k, v, attn_mask=masque)
        x = x + self.e1 * self.sortie(y.transpose(1, 2).reshape(B, N, D))
        return x + self.e2 * self.mlp(self.n2(x))


class Reseau(nn.Module):
    """`positions` et `attention` ne changent que la lecture d'une grille plus grande qu'à l'entraînement (E020).

    `positions` : ramène les positions rotatives à l'étendue vue à l'entraînement. `attention` : exposant du rapport des
    logarithmes du nombre de jetons, qui resserre une attention diluée par trop de jetons.
    """

    positions, attention = False, 0.0

    def __init__(self, c1=128, c2=192, d=384, couches=8, tetes=6, dim_z=32, c_relief=32):
        super().__init__()
        self.config = dict(c1=c1, c2=c2, d=d, couches=couches, tetes=tetes, dim_z=dim_z, c_relief=c_relief)
        self.register_buffer("moyenne", torch.zeros(N_ENTREE))
        self.register_buffer("ecart", torch.ones(N_ENTREE))
        self.relief = nn.Sequential(
            nn.Conv2d(N_RELIEF + 1, 24, 3, padding=1), nn.GELU(), nn.Conv2d(24, 24, 3, padding=1), nn.GELU(),
            nn.Conv2d(24, c_relief, 3, padding=2, dilation=2), nn.GELU(),
            nn.Conv2d(c_relief, c_relief, 3, padding=3, dilation=3), nn.GELU())
        self.entree = nn.Conv2d(N_ENTREE + c_relief + 1, c1, 1)
        self.b1 = nn.ModuleList([Bloc(c1) for _ in range(2)])
        self.v2 = nn.Conv2d(c1, c2, 1)
        self.b2 = nn.ModuleList([Bloc(c2) for _ in range(2)])
        self.v3 = nn.Conv2d(c2, d, 1)
        self.place = nn.Linear(24, d)
        self.couches = nn.ModuleList([Couche(d, tetes) for _ in range(couches)])
        self.norme = nn.LayerNorm(d)
        self.z_jeton = nn.Linear(d, dim_z)
        self.r2, self.d2 = nn.Conv2d(d, c2, 1), nn.ModuleList([Bloc(c2)])
        self.r1, self.d1 = nn.Conv2d(c2, c1, 1), nn.ModuleList([Bloc(c1) for _ in range(2)])
        self.z = nn.Sequential(nn.Conv2d(c1, c1, 1), nn.GELU(), nn.Conv2d(c1, dim_z, 1))
        self.biais = nn.Parameter(torch.tensor(3.0))
        self.biais_jeton = nn.Parameter(torch.tensor(3.0))

    def forward(self, lots):
        """Liste de `Rasters` de même taille. Rend `z` par cellule [B, D, H, W], et par jeton avec son masque."""
        m = torch.stack([r.masque for r in lots])[:, None]
        x = torch.stack([r.x for r in lots])
        x = ((x - self.moyenne[None, :, None, None]) / self.ecart[None, :, None, None]).clamp(-6, 6) * m
        textures = []
        for r in lots:
            mp = r.masque_px[None, None]
            t = self.relief(torch.cat([r.relief[None], mp], 1)) * mp
            textures.append(F.avg_pool2d(t, r.q) / F.avg_pool2d(mp, r.q).clamp_min(0.1) if r.q > 1 else t)
        x1 = self.entree(torch.cat([x, torch.cat(textures) * m, m], 1)) * m
        for b in self.b1:
            x1 = b(x1, m)
        x2, m2 = _reduire(x1, m)
        x2 = self.v2(x2) * m2
        for b in self.b2:
            x2 = b(x2, m2)
        x3, m3 = _reduire(x2, m2)
        x3 = self.v3(x3)
        B, D, h, w = x3.shape
        # Jetons : seulement les cases qui touchent l'objet, complétées au plus long de la liste
        plein = m3[:, 0].flatten(1) > 0
        n = int(plein.sum(1).max())
        ordre = torch.argsort(~plein, dim=1, stable=True)[:, :n]
        garde = plein.gather(1, ordre)
        t = x3.flatten(2).transpose(1, 2).gather(1, ordre[..., None].expand(-1, -1, D))
        pos = torch.stack([ordre // w, ordre % w], -1).float()
        centre = (pos * garde[..., None]).sum(1, keepdim=True) / garde.sum(1)[:, None, None]
        rel = pos - centre
        taille = ((rel**2).sum(-1) * garde).sum(1).div(garde.sum(1)).sqrt().clamp_min(1)[:, None, None]
        f = (rel / taille)[..., None] * (2.0 ** torch.arange(6, device=x.device)) * math.pi / 4
        t = t + self.place(torch.cat([f.sin().flatten(2), f.cos().flatten(2)], -1))
        masque = garde[:, None, None, :] if not bool(garde.all()) else None
        if self.positions:
            pos = pos * min(1.0, JETONS_COTE / max(h, w))
        gain = max(1.0, math.log(n) / math.log(JETONS_OBJET)) ** self.attention if self.attention else 1.0
        for c in self.couches:
            t = c(t, pos, masque, gain)
        t = self.norme(t)
        zj = self.z_jeton(t)
        x3 = x3.new_zeros(B, h * w, D).to(t.dtype).scatter(1, ordre[..., None].expand(-1, -1, D), t * garde[..., None])
        x3 = x3.transpose(1, 2).view(B, D, h, w)
        y = self.r2(F.interpolate(x3, scale_factor=2, mode="nearest")) * m2 + x2
        for b in self.d2:
            y = b(y, m2)
        y = self.r1(F.interpolate(y, scale_factor=2, mode="nearest")) * m + x1
        for b in self.d1:
            y = b(y, m)
        return self.z(y), zj, garde, ordre


def log_cotes(a, b, biais):
    return biais - torch.cdist(a.float(), b.float()).pow(2)


def _entropie(s, e, w):
    """Entropie croisée entre les log-cotes `s` et l'égalité des étiquettes, matériaux et paires équilibrés."""
    meme = e[:, None] == e[None]
    n = meme.sum(1).float().pow(-0.5)
    w = w * n[:, None] * n[None]
    pos, neg = (meme * w).sum(), (~meme * w).sum()
    perte = (F.softplus(-s) * meme * w).sum() / pos.clamp_min(1e-6)
    if bool(neg > 0):
        perte = 0.5 * (perte + (F.softplus(s) * ~meme * w).sum() / neg)
    return perte


def _perte_paires(z, e, biais):
    """Toutes les paires d'un échantillon, chaque matériau pesant en racine de sa taille."""
    return _entropie(log_cotes(z, z, biais), e, 1.0)


def _perte_regions(z, e, pos, biais, g, germes=24, tirages=48, compte=None, second=None):
    """La même entropie, sur la log-cote moyenne entre morceaux purs de surface.

    C'est la quantité que la partition compare à zéro pour réunir deux groupes : une petite erreur partagée par toute
    une région y pèse autant qu'une grosse erreur isolée dans la perte par paires. `compte` : voir `labo.multi.perte_cadres`.
    """
    s = torch.multinomial(1 / torch.bincount(e).float()[e], germes, replacement=True, generator=g)
    d = torch.cdist(pos[s], pos).masked_fill(e[s][:, None] != e[None], math.inf)
    proche = (d.argmin(0)[None] == torch.arange(germes, device=e.device)[:, None]) & d.isfinite()
    proche[torch.arange(germes, device=e.device), s] = True
    j = torch.multinomial(proche.float(), tirages, replacement=True, generator=g).flatten()
    paires = log_cotes(z[j], z[j], biais).clamp(-8, 8)
    if second is not None:  # E269 : ce que la chaîne additionne vraiment
        paires = paires + log_cotes(second[0][j], second[0][j], second[1]).clamp(-8, 8)
    paires = paires.view(germes, tirages, germes, tirages)
    w = 1 - torch.eye(germes, device=e.device)
    return _entropie(paires.mean((1, 3)), e[s], w if compte is None else w * compte[e[s]][:, e[s]])


def _perte_partition(z, e, pos, biais, g, germes=64, tirages=20, marge=0.5):
    """Perte structurée : la vraie partition doit avoir une somme de log-cotes plus haute que toute autre, avec une marge.

    On cherche la partition préférée du réseau entre morceaux purs de surface, chaque paire mal rangée valant `marge` de
    bonus. La perte est ce qu'elle gagne sur la vraie. Elle vise donc le niveau de coupe, là où la perte par paires ne vise
    que l'ordre. Principe : Finley et Joachims, Supervised clustering with support vector machines, ICML 2005.
    """
    from .partition import optimiser_petit

    s = torch.multinomial(torch.bincount(e).float()[e] ** -0.5, germes, replacement=True, generator=g)
    d = torch.cdist(pos[s], pos).masked_fill(e[s][:, None] != e[None], math.inf)
    proche = (d.argmin(0)[None] == torch.arange(germes, device=e.device)[:, None]) & d.isfinite()
    proche[torch.arange(germes, device=e.device), s] = True
    j = torch.multinomial(proche.float(), tirages, replacement=True, generator=g).flatten()
    M = log_cotes(z[j], z[j], biais).clamp(-8, 8).view(germes, tirages, germes, tirages).mean((1, 3))
    meme = e[s][:, None] == e[s][None]
    M = (M + M.T) / 2 + marge * (1 - 2 * meme.float())
    M = M * (1 - torch.eye(germes, device=e.device))
    with torch.no_grad():
        p = torch.as_tensor(optimiser_petit(M.detach().float().cpu().numpy()), device=e.device)
    ecart = (p[:, None] == p[None]).float() - meme.float()
    return ((M * ecart).sum() / (germes * (germes - 1))).clamp_min(0)


def _bords(e, r=2):
    """Cellules à moins de `r` cellules d'un autre matériau."""
    x = e.float()[None, None]
    haut = F.max_pool2d(x, 2 * r + 1, 1, r)
    bas = -F.max_pool2d(torch.where(x < 0, -1e3, -x), 2 * r + 1, 1, r)
    return ((haut != x) | (bas != x))[0, 0] & (e >= 0)


def perte(sortie, etiquettes, reseau, g, m_max=1500, regions=0.0, partition=0.0):
    """`etiquettes` : liste de cartes [H, W] de matériau, -1 hors de l'objet. `regions` : poids de `_perte_regions`,
    `partition` : poids de `_perte_partition`."""
    z, zj, garde, ordre = sortie
    total = z.new_zeros((), dtype=torch.float32)
    for b, e in enumerate(etiquettes):
        i = torch.nonzero(e.flatten() >= 0)[:, 0]
        v = e.flatten()[i]
        # Un tiers au hasard, un tiers équilibré entre matériaux, un tiers près des frontières
        n = m_max // 3
        poids = 1 / torch.bincount(v).float()[v]
        tirages = [torch.randint(len(i), (n,), generator=g, device=i.device),
                   torch.multinomial(poids, n, replacement=True, generator=g)]
        bord = torch.nonzero(_bords(e).flatten()[i])[:, 0]
        if len(bord):
            tirages.append(bord[torch.randint(len(bord), (n,), generator=g, device=i.device)])
        j = i[torch.cat(tirages)]
        zc = z[b].flatten(1)
        total = total + _perte_paires(zc[:, j].T, e.flatten()[j], reseau.biais)
        if regions:
            pos = torch.stack([i // e.shape[1], i % e.shape[1]], 1).float()
            total = total + regions * _perte_regions(zc[:, i].T, v, pos, reseau.biais, g)
        if partition:
            pos = torch.stack([i // e.shape[1], i % e.shape[1]], 1).float()
            total = total + partition * _perte_partition(zc[:, i].T, v, pos, reseau.biais, g)
        # Jetons : étiquette de la première cellule de l'objet dans la case, au centre si possible
        h, l = e.shape[0] // 4, e.shape[1] // 4
        blocs = e.view(h, 4, l, 4).permute(0, 2, 1, 3).reshape(h * l, 16)
        vote = torch.where(blocs[:, 5] >= 0, blocs[:, 5], blocs.amax(1))
        k = ordre[b][garde[b]]
        total = total + 0.3 * _perte_paires(zj[b][garde[b]], vote[k], reseau.biais_jeton)
    return total / len(etiquettes)

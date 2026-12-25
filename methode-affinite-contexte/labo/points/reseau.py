"""Méthode différente nº 1 : un transformeur sur les observations brutes, puis des requêtes qui prédisent directement les matières et leur nombre.

Ni tranches d'angle, ni affinités par paires. Chaque point de surface garde jusqu'à M mesures (vue, LED) avec leurs directions et leur intensité. Une
attention les résume en un vecteur par point, un transformeur 3D relie tous les points de l'objet, puis Q requêtes rendent chacune une existence et
un masque (principe de Mask2Former, https://arxiv.org/abs/2112.01527).
"""

import math

import torch
import torch.nn.functional as F
from torch import nn

from affinite_contexte.descripteurs import N_TEXTURE, TRANCHES, descripteurs, eclairement, luminance, normer
from labo.multi import _rope3

N_OBS, N_STAT = 17, 2 + N_TEXTURE + 3 + 3 + 3 + 4


@torch.no_grad()
def points_de(lot, n, m, g, e=None):
    """Tire `n` cellules et `m` mesures chacune. Rend les tenseurs d'entrée, les cellules et leurs étiquettes."""
    dev, nc = lot.P.device, len(lot.grille)
    canaux, relief, log_rgb = descripteurs(lot)
    b = len(TRANCHES)
    i = torch.randperm(nc, generator=g, device=dev)[:n]
    i = i.sort().values
    # Mesure de la vue de référence : moyenne des pixels éclairés de la cellule
    w = lot.ok.float()
    num = lot.Y.new_zeros(nc, *lot.Y.shape[1:]).index_add_(0, lot.cellule, lot.Y * w[..., None])
    den = w.new_zeros(nc, w.shape[1]).index_add_(0, lot.cellule, w)
    y = torch.cat([(num / den.clamp_min(1)[..., None])[i][:, None], lot.Ya[i]], 1)  # [n, V, L, 3]
    ok = torch.cat([(den > 0.5 * torch.bincount(lot.cellule, minlength=nc)[:, None])[i][:, None], lot.oka[i]], 1)
    V, L = ok.shape[1:]
    p, nn_ = lot.P[lot.rep[i]], normer(canaux[i][:, -7:-4] @ lot.axes.T)
    l, ecl = eclairement(p.repeat_interleave(V, 0), lot.Lp[:V].repeat(len(i), 1, 1), lot.La[:V].repeat(len(i), 1, 1), lot.mu, lot.I0)
    l, ecl = l.view(len(i), V, L, 3), ecl.view(len(i), V, L)
    v = normer(lot.C[None, :V] - p[:, None])[:, :, None].expand(-1, -1, L, -1)
    h = normer(l + v)
    N = nn_[:, None, None]
    nl, nv, nh, vh = ((l * N).sum(-1), (v * N).sum(-1), (h * N).sum(-1), (v * h).sum(-1))
    ok = ok & (nl > 0.05)
    # Mesures gardées : une moitié parmi les plus proches du miroir, le reste au hasard
    cle = torch.rand(ok.shape, generator=g, device=dev) - 4.0 * ~ok
    rang = (nh * ok).flatten(1).argsort(1, descending=True)
    proche = torch.zeros_like(ok.flatten(1)).scatter_(1, rang[:, :m // 2], True)
    k = (cle.flatten(1) + 2.0 * proche * ok.flatten(1)).topk(min(m, V * L), 1).indices
    prendre = lambda x: x.flatten(1, 2).gather(1, k.view(*k.shape, *[1] * (x.dim() - 3)).expand(-1, -1, *x.shape[3:]))
    # Repère tangent, orienté au hasard par la caméra : la réponse ne doit pas en dépendre
    t1 = normer(lot.axes[:, 0] - (nn_ @ lot.axes[:, 0])[:, None] * nn_)
    B = torch.stack([t1, torch.linalg.cross(nn_, t1), nn_], -1)
    q = y / ecl[..., None]
    lum = luminance(q).clamp_min(1e-4)
    oks = prendre(ok[..., None].float())
    niveau = (torch.where(ok, lum / nl.clamp_min(0.05), torch.nan)).flatten(1).nanmedian(1).values.nan_to_num(0.1).clamp_min(1e-3)
    rel = torch.log(lum / nl.clamp_min(0.05) / niveau[:, None, None]).clamp(-3, 6)
    angle = torch.rad2deg(torch.acos(nh.clamp(-1, 1)))
    exces = (lum - niveau[:, None, None] * nl) * 4 * nv.clamp_min(0.05) / 0.04
    f = torch.cat([prendre(l) @ B, prendre(v) @ B, *(prendre(x[..., None]) for x in
                   (rel, torch.sign(exces) * torch.log1p(exces.abs()), torch.log1p(angle), nl, nv, nh.clamp_min(0) ** 32, vh)),
                   prendre(torch.log((q / lum[..., None]).clamp_min(1e-2))), torch.ones_like(oks)], -1) * oks
    if f.shape[1] < m:  # peu de photos ou de LED : on complète par des mesures vides, pour empiler des scènes
        vide = m - f.shape[1]
        f, oks = F.pad(f, (0, 0, 0, vide)), F.pad(oks, (0, 0, 0, vide))
    P = p - p.mean(0)
    P = P / P.norm(dim=1).quantile(0.9).clamp_min(1e-3)
    couleur = (log_rgb[i] - log_rgb.median(0).values).clamp(-4, 4)
    stat = torch.cat([canaux[i][:, :2], canaux[i][:, 2 + 2 * b:2 + 2 * b + N_TEXTURE], couleur, nn_, P,
                      torch.stack([torch.log(niveau) + 2, ok.float().mean((1, 2)), angle.masked_fill(~ok, 90).flatten(1).amin(1) / 30,
                                   P.new_full((len(i),), lot.pas * lot.q)], 1)], 1)
    return {"obs": f, "ok": oks[..., 0] > 0, "stat": stat, "P": P}, i, None if e is None else e[i]


class Attention(nn.Module):
    def __init__(self, d, tetes, croisee=False, rope=False):
        super().__init__()
        self.t, self.rope = tetes, rope
        self.n1, self.n2, self.nc = nn.LayerNorm(d), nn.LayerNorm(d), nn.LayerNorm(d) if croisee else None
        self.q, self.kv, self.s = nn.Linear(d, d), nn.Linear(d, 2 * d), nn.Linear(d, d)
        self.nq, self.nk = nn.LayerNorm(d // tetes), nn.LayerNorm(d // tetes)
        self.mlp = nn.Sequential(nn.Linear(d, 4 * d), nn.GELU(), nn.Linear(4 * d, d))
        self.e1, self.e2 = nn.Parameter(torch.full((d,), 0.1)), nn.Parameter(torch.full((d,), 0.1))

    def forward(self, x, c=None, pos=None, masque=None):
        y = self.n1(x)
        z = y if c is None else self.nc(c)
        couper = lambda a: a.view(*a.shape[:2], self.t, -1).transpose(1, 2)
        k, v = self.kv(z).chunk(2, -1)
        q, k, v = self.nq(couper(self.q(y))), self.nk(couper(k)), couper(v)
        if self.rope:
            q, k = _rope3(q, pos), _rope3(k, pos)
        a = F.scaled_dot_product_attention(q, k, v, attn_mask=masque)
        x = x + self.e1 * self.s(a.transpose(1, 2).flatten(2))
        return x + self.e2 * self.mlp(self.n2(x))


class ReseauPoints(nn.Module):
    def __init__(self, d_obs=128, d=384, couches=8, tetes=6, requetes=24, decodeur=4):
        super().__init__()
        self.config = dict(d_obs=d_obs, d=d, couches=couches, tetes=tetes, requetes=requetes, decodeur=decodeur)
        mlp = lambda a, b: nn.Sequential(nn.Linear(a, b), nn.GELU(), nn.Linear(b, b))
        self.obs, self.stat, self.graine = mlp(N_OBS, d_obs), mlp(N_STAT, d), mlp(N_STAT, d_obs)
        self.latents = nn.Parameter(0.02 * torch.randn(3, d_obs))
        self.entre = nn.ModuleList([Attention(d_obs, 4) for _ in range(2)])
        self.lire = nn.ModuleList([Attention(d_obs, 4, croisee=True) for _ in range(2)])
        self.vers = nn.Linear(4 * d_obs, d)
        self.objet = nn.ModuleList([Attention(d, tetes, rope=True) for _ in range(couches)])
        self.requetes = nn.Parameter(0.02 * torch.randn(requetes, d))
        self.croise = nn.ModuleList([Attention(d, tetes, croisee=True) for _ in range(decodeur)])
        self.soi = nn.ModuleList([Attention(d, tetes) for _ in range(decodeur)])
        self.np, self.nq = nn.LayerNorm(d), nn.LayerNorm(d)
        self.mp, self.mq, self.existe = mlp(d, d), mlp(d, d), nn.Linear(d, 1)

    def forward(self, lots):
        """Liste de dictionnaires de `points_de`, tous à `n` points. Rend une liste par couche du décodeur : (masques [B, Q, n], existence [B, Q])."""
        o, ok = torch.stack([x["obs"] for x in lots]), torch.stack([x["ok"] for x in lots])
        s, P = torch.stack([x["stat"] for x in lots]), torch.stack([x["P"] for x in lots])
        B, n, m = ok.shape
        y = self.obs(o.view(B * n, m, -1))
        mk = ok.view(B * n, 1, 1, m) | ~ok.view(B * n, 1, 1, m).any(-1, keepdim=True)
        q = torch.cat([self.graine(s).view(B * n, 1, -1), self.latents.expand(B * n, -1, -1)], 1)
        for a, b in zip(self.entre, self.lire):
            y = a(y, masque=mk)
            q = b(q, y, masque=mk)
        t = self.stat(s) + self.vers(q.flatten(1)).view(B, n, -1)
        for c in self.objet:
            t = c(t, pos=P)
        p = self.mp(self.np(t))
        q, sorties = self.requetes.expand(B, -1, -1), []
        for a, b in zip(self.croise, self.soi):
            q = b(a(q, t))
            r = self.nq(q)
            sorties.append((torch.einsum("bqd,bnd->bqn", self.mq(r), p) / math.sqrt(p.shape[-1]), self.existe(r)[..., 0]))
        return sorties


def perte(sorties, etiquettes):
    """Appariement hongrois entre requêtes et matières, puis entropie par point, recouvrement par matière, et existence."""
    from scipy.optimize import linear_sum_assignment

    total = 0.0
    for masques, existe in sorties:
        for M, x, e in zip(masques.float(), existe.float(), etiquettes):
            ici = e >= 0
            M, u = M[:, ici], F.one_hot(torch.unique(e[ici], return_inverse=True)[1]).float()  # [Q, n], [n, K]
            lp = F.log_softmax(M + F.logsigmoid(x)[:, None], 0)
            poids = u.sum(0) ** -0.5
            ce = -(lp @ u) / u.sum(0)
            pr = lp.exp()
            dice = 1 - (2 * pr @ u + 1) / (pr.sum(1, keepdim=True) + u.sum(0) + 1)
            i, k = linear_sum_assignment((ce + 2 * dice - 0.2 * x[:, None]).detach().cpu().numpy())
            i, k = torch.as_tensor(i, device=M.device), torch.as_tensor(k, device=M.device)
            w = poids[k] * u.sum(0)[k]
            cible = torch.zeros_like(x)
            cible[i] = 1
            total = total + (ce[i, k] * w).sum() / w.sum() + 2 * dice[i, k].mean() + 2 * F.binary_cross_entropy_with_logits(x, cible)
    return total / len(sorties) / len(etiquettes)


@torch.no_grad()
def etiqueter(sortie):
    """Matière de chaque point : la requête existante au plus fort masque."""
    masques, existe = sortie
    x = existe.float()
    vivantes = (x > 0) | (x == x.amax(1, keepdim=True))
    M = masques.float() + F.logsigmoid(x)[..., None]
    return M.masked_fill(~vivantes[..., None], -1e9).argmax(1)

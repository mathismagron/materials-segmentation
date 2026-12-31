"""Un ensemble de lampes par cellule, sans nombre fixe ni place imposée (E232).

Les 119 canaux rangent chaque mesure selon le seul angle au miroir. Ils mêlent donc une lampe proche de la caméra et une lampe derrière l'objet, dont le reflet est jusqu'à huit fois plus fort
(Fresnel) et dont l'ombre dépend du maillage. Ici chaque couple (vue, lampe) reste un jeton, avec sa mesure et sa géométrie : le réseau apprend ce que vaut chacun.

- `proches(lot, angle)` : le même lot sans les lampes à plus de `angle` degrés de la caméra. Les canaux d'avant se calculent dessus, dans ce que les réseaux ont appris.
- `jetons(lot, nc, retour)` : [C K, Nc] int8, les `K` jetons de chaque cellule tirés parmi toutes ses mesures : au plus près du miroir, sur ses épaules, en lumière rasante, puis au hasard.
- `Ensemble` : lit ces jetons. L'ordre ne compte pas, un jeton absent ne pèse rien.
"""

import math
from dataclasses import replace

import torch
from torch import nn

from affinite_contexte.descripteurs import F0, _sans_rebond, eclairement, luminance, normer

K = 32
GRANDEURS = ("rapport", "exces", "rouge", "bleu", "demi_angle", "ecart", "lumiere", "vue", "reference")
C = len(GRANDEURS) + 1  # puis la présence
PAS = 32.0  # une unité d'int8 vaut 1 / 32
FORME = tuple(GRANDEURS.index(x) for x in ("lumiere", "vue"))


def garder(lot, angle, mini=10):
    """[V, L] booléen : les lampes à moins de `angle` degrés de la caméra, vues du centre de l'objet, et au moins les `mini` plus proches de chaque vue."""
    centre = lot.P[lot.rep].mean(0)
    c, l = normer(lot.C - centre), normer(lot.Lp - centre)
    cos = (c[:, None] * l).sum(-1)
    k = min(mini, cos.shape[1])
    return (cos >= math.cos(math.radians(angle))) | (cos >= cos.topk(k, 1).values[:, -1:])


def proches(lot, angle, mini=10):
    g = garder(lot, angle, mini)
    if bool(g.all()):
        return lot
    s = replace(lot, ok=lot.ok & g[0], oka=lot.oka & g[1:])
    s.gardees = g  # le canal de cavité moyenne les lampes sans regarder `ok`
    return s


def _ref_par_cellule(lot):
    """Mesures moyennes de la vue de référence, par cellule et par lampe, et si l'une au moins est bonne."""
    n, L = len(lot.grille), len(lot.mu)
    Y, k = lot.Y.new_zeros(n, L, 3), lot.Y.new_zeros(n, L)
    for a in range(0, len(lot.px), 200_000):
        s = slice(a, a + 200_000)
        o = lot.ok[s].float()
        Y.index_add_(0, lot.cellule[s], lot.Y[s] * o[..., None]), k.index_add_(0, lot.cellule[s], o)
    return Y / k.clamp_min(1)[..., None], k > 0


@torch.no_grad()
def jetons(lot, nc, retour, k=K, graine=0, bloc=6_000):
    """[C k, Nc] int8. `nc` : normale retenue par cellule, `retour` : rebonds [Nc, V, L, 3] (`descripteurs(..., garder=...)`)."""
    n, V, L = len(lot.grille), len(lot.C), len(lot.mu)
    g = torch.Generator(lot.P.device).manual_seed(graine)
    Yr, okr = _ref_par_cellule(lot)
    s = torch.zeros(C, k, n, dtype=torch.int8, device=lot.P.device)
    P = lot.P[lot.rep]
    bloc = max(500, bloc * 240 // (V * L))
    for a in range(0, n, bloc):
        t = slice(a, min(a + bloc, n))
        m = t.stop - t.start
        Y, ok = torch.cat([Yr[t][:, None], lot.Ya[t]], 1).flatten(0, 1), torch.cat([okr[t][:, None], lot.oka[t]], 1).flatten(0, 1)
        p, N = P[t].repeat_interleave(V, 0), nc[t].repeat_interleave(V, 0)
        vv = normer(lot.C[None] - P[t][:, None]).flatten(0, 1)
        l, e = eclairement(p, lot.Lp[None].expand(m, -1, -1, -1).flatten(0, 1), lot.La[None].expand(m, -1, -1, -1).flatten(0, 1), lot.mu, lot.I0)
        nl, nv = (l * N[:, None]).sum(-1), (vv * N).sum(-1)[:, None].expand(-1, L)
        ok = ok & (nl > 0.08) & (nv > 0.08)
        y3 = _sans_rebond(Y / e[..., None], retour[t].flatten(0, 1) / e[..., None], nl.clamp_min(0), ok)
        lv = (l * vv[:, None]).sum(-1).clamp(-1, 1)
        h = normer(l + vv[:, None])
        th = torch.acos((h * N[:, None]).sum(-1).clamp(-1, 1))
        y3, ok, nl, nv, lv, th = (x.reshape(m, V * L, *x.shape[2:]) for x in (y3, ok, nl, nv, lv, th))
        # Base de la cellule : quantile bas de la mesure sur le cosinus, loin du miroir quand c'est possible
        q = (y3 / nl.clamp_min(0.08)[..., None]).clamp_min(0)
        loin = ok & (th > math.radians(15)) & (nl > 0.2)
        loin = torch.where(loin.sum(1, keepdim=True) >= 4, loin, ok)
        rang = (0.4 * (loin.sum(1) - 1).clamp_min(0)).round().long()
        base = torch.where(loin[..., None], q, torch.inf).sort(1).values.gather(1, rang[:, None, None].expand(-1, 1, 3))
        base = torch.where(torch.isfinite(base), base, 0.0).clamp_min(1e-4)  # [m, 1, 3]
        yl, bl = luminance(y3), luminance(base)
        ex = (yl - bl * nl) * 4 * nv / F0
        teinte = torch.log(y3.clamp_min(1e-5) / base)
        ref = torch.zeros_like(nl)
        ref[:, :L] = 1.0
        v = torch.stack([torch.log((luminance(q) + 0.05 * bl) / (1.05 * bl)).clamp(-3, 3.9), (torch.sign(ex) * torch.log1p(ex.abs())).clamp(-3.9, 3.9) / 1.0,
                         1.5 * (teinte[..., 0] - teinte[..., 1]), 1.5 * (teinte[..., 2] - teinte[..., 1]), 4 * (th / (math.pi / 2)).sqrt() - 1.5,
                         3 * torch.acos(lv) / math.pi - 1, 2 * nl - 1, 2 * nv - 1, ref])
        # Un quart au plus près du miroir, un quart sur ses épaules, un quart en lumière ou en vue rasante, le reste au hasard. Une place vacante revient au hasard
        u = torch.rand(ok.shape, generator=g, device=ok.device)
        pris = torch.zeros_like(ok)
        for groupe, rang in ((ok, th), (ok & (th > math.radians(8)) & (th < math.radians(30)), u), (ok & (torch.minimum(nl, nv) < 0.45), u)):
            libre = groupe & ~pris
            j = torch.where(libre, rang, torch.inf).topk(min(k // 4, V * L), 1, largest=False).indices
            pris |= torch.zeros_like(ok).scatter_(1, j, True) & libre
        i = (u + 10.0 * ~pris + 100.0 * ~ok).topk(min(k, V * L), 1, largest=False).indices
        la = ok.gather(1, i)
        s[:-1, :i.shape[1], t] = ((v.gather(2, i[None].expand(len(v), -1, -1)) * PAS).round().clamp(-127, 127) * la).to(torch.int8).transpose(1, 2)
        s[-1, :i.shape[1], t] = la.to(torch.int8).T
    return s.flatten(0, 1)


def reduire_jetons(t, f, h, w):
    """[C K, h f, w f] vers [C K, h, w] : le jeton de rang j vient d'une cellule du bloc, une autre pour chaque rang."""
    k = t.shape[0] // C
    b = t.view(C, k, h, f, w, f).permute(0, 1, 2, 4, 3, 5).reshape(C, k, h, w, f * f)
    la = b[-1] > 0  # [k, h, w, f f]
    saut = next(x for x in range(max(1, int(0.38 * f * f)), f * f + 2) if math.gcd(x, f * f) == 1)  # premier avec le bloc : toutes ses cellules servent
    pas = torch.arange(k, device=t.device)[:, None, None, None] * saut % (f * f)
    rang = (torch.arange(f * f, device=t.device) - pas) % (f * f)  # la cellule voulue d'abord, puis la suivante qui a un jeton
    i = (rang + 1000 * ~la).argmin(-1, keepdim=True)
    return b.gather(4, i[None].expand(C, -1, -1, -1, -1))[..., 0].flatten(0, 1)


def permuter(t, perm):
    """Les couleurs permutées : `rouge` et `bleu` sont des écarts au vert."""
    k = t.shape[0] // C
    b = t.view(C, k, *t.shape[1:]).clone()
    c = torch.stack([b[2].float(), torch.zeros_like(b[2], dtype=torch.float32), b[3].float()])[list(perm)]
    b[2], b[3] = ((c[j] - c[1]).round().clamp(-127, 127).to(torch.int8) for j in (0, 2))
    return b.flatten(0, 1)


class Ensemble(nn.Module):
    def __init__(self, sortie, d=96, tetes=4):
        super().__init__()
        self.un = nn.Sequential(nn.Linear(C - 1, d), nn.GELU(), nn.Linear(d, d))
        self.deux = nn.Sequential(nn.LayerNorm(2 * d), nn.Linear(2 * d, d), nn.GELU(), nn.Linear(d, d))
        self.note = nn.Linear(d, tetes)
        self.fin = nn.Sequential(nn.LayerNorm((tetes + 1) * d), nn.Linear((tetes + 1) * d, d), nn.GELU(), nn.Linear(d, sortie))
        nn.init.zeros_(self.fin[-1].weight), nn.init.zeros_(self.fin[-1].bias)

    def forward(self, t, part=1.0):
        """[N, C K] int8 vers [N, sortie]. `part` [N] : part des jetons gardés, à l'entraînement."""
        x = t.view(len(t), C, -1).transpose(1, 2).float() / PAS  # [N, K, C]
        la = x[..., -1] > 0
        if torch.is_tensor(part):
            la = la & (torch.rand(la.shape, device=t.device) < part[:, None])
        p = la.float()[..., None]
        nombre = p.sum(1).clamp_min(1)
        v = self.un(x[..., :-1])
        m = (v * p).sum(1) / nombre
        v = v + self.deux(torch.cat([v, m[:, None].expand_as(v)], -1))
        a = self.note(v).float().masked_fill(~la[..., None], -1e4).softmax(1) * p
        r = torch.einsum("nkt,nkd->ntd", a.to(v.dtype), v).flatten(1)
        haut = torch.where(la[..., None], v, v.new_tensor(-20.0)).amax(1)
        haut = torch.where(la.any(1, keepdim=True), haut, 0.0)
        return self.fin(torch.cat([r, haut], 1)) * la.any(1, keepdim=True)

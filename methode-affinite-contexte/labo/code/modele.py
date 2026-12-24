"""Méthode différente nº 2 : une matière est ce qui permet de prédire les photos d'un point à partir d'autres points.

Un processus neuronal (https://arxiv.org/abs/2303.14468) lit les mesures brutes de quelques points et prédit la loi de chaque mesure d'autres points de la
même matière : reflet au-dessus du diffus, sa teinte, et le relief fin. La couleur diffuse est donnée, donc elle ne coûte rien. Un partage de l'objet
vaut la longueur de code de toutes ses photos : ajouter une matière paie ses premiers points sans aide. K sort de ce calcul, sans seuil ni affinité par
paires, et sans tranches d'angle.
"""

import math

import torch
import torch.nn.functional as F
from torch import nn

from affinite_contexte.descripteurs import N_TEXTURE

# Champs de `labo.points.reseau.points_de` : l (3), v (3), rel, exces, angle, nl, nv, nh32, vh, teinte (3), masque
GEO, VALEUR = (0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12), 7
TEXTURE = slice(2, 2 + N_TEXTURE)


def champs(x):
    """Géométrie, valeur et masque des mesures d'un lot de points, et leurs grandeurs propres (relief, clarté, cavité, vues)."""
    o, s = x["obs"], x["stat"]
    propre = torch.cat([s[..., :2], s[..., -4:]], -1)
    return o[..., GEO], o[..., VALEUR], x["ok"], s[..., TEXTURE], propre


class Modele(nn.Module):
    def __init__(self, d=192, latents=6, couches=3):
        super().__init__()
        self.config = dict(d=d, latents=latents, couches=couches)
        g, p = len(GEO), 6
        mlp = lambda a, b, c: nn.Sequential(nn.Linear(a, b), nn.GELU(), nn.Linear(b, b), nn.GELU(), nn.Linear(b, c))
        self.mesure = mlp(g + 1 + p, d, d)
        self.point = mlp(2 * d + N_TEXTURE + p, d, d)
        self.latents = nn.Parameter(0.02 * torch.randn(latents, d))
        self.vide = nn.Parameter(0.02 * torch.randn(latents, d))  # code sans aucun exemple : ce que l'on attend d'une matière quelconque
        self.lire = nn.ModuleList([nn.MultiheadAttention(d, 6, batch_first=True) for _ in range(couches)])
        self.mlps = nn.ModuleList([mlp(d, 2 * d, d) for _ in range(couches)])
        self.n1, self.n2 = (nn.ModuleList([nn.LayerNorm(d) for _ in range(couches)]) for _ in range(2))
        self.question = mlp(g + p, d, d)
        self.croise = nn.MultiheadAttention(d, 6, batch_first=True)
        self.sortie = mlp(2 * d, 2 * d, 9)  # mélange de trois lois de Laplace : poids, centres, largeurs
        self.relief = mlp(d * latents + p, d, 2 * N_TEXTURE)
        self.defaut = nn.Parameter(torch.tensor(-4.0))  # part de mesures fausses, dont le coût reste borné

    def coder(self, x, garde=None):
        """Code [B, latents, d] d'ensembles de points [B, n, ...]. `garde` [B, n] : points présents."""
        geo, val, ok, tex, propre = champs(x)
        B, n, m = val.shape
        h = self.mesure(torch.cat([geo, val[..., None], propre[:, :, None].expand(-1, -1, m, -1)], -1)) * ok[..., None]
        moy, mx = h.sum(2) / ok.sum(2, keepdim=True).clamp_min(1), h.masked_fill(~ok[..., None], -20).amax(2).clamp_min(-20)
        t = self.point(torch.cat([moy, mx, tex, propre], -1))
        vide = None if garde is None else ~garde
        q = self.latents.expand(B, -1, -1)
        for a, f, n1, n2 in zip(self.lire, self.mlps, self.n1, self.n2):
            q = q + a(n1(q), t, t, key_padding_mask=vide, need_weights=False)[0]
            q = q + f(n2(q))
        return q

    def cout(self, x, code):
        """Longueur de code [B, n] de chaque point, sachant un code [B, latents, d] : mesures, puis relief. En nats."""
        geo, val, ok, tex, propre = champs(x)
        B, n, m = val.shape
        q = self.question(torch.cat([geo, propre[:, :, None].expand(-1, -1, m, -1)], -1)).view(B, n * m, -1)
        r = self.croise(q, code, code, need_weights=False)[0]
        w, c, s = self.sortie(torch.cat([q, r], -1)).view(B, n, m, 3, 3).unbind(-1)
        b = F.softplus(s) + 0.02
        lp = torch.logsumexp(F.log_softmax(w, -1) - (val[..., None] - c).abs() / b - torch.log(2 * b), -1)
        lp = torch.logaddexp(lp + F.logsigmoid(-self.defaut), F.logsigmoid(self.defaut) - math.log(16.0))
        mu, ls = self.relief(torch.cat([code.flatten(1)[:, None].expand(-1, n, -1), propre], -1)).chunk(2, -1)
        ls = ls.clamp(-3, 3)
        lt = (-0.5 * ((tex - mu) / ls.exp()) ** 2 - ls - 0.92).sum(-1)
        # Mesures voisines d'un même point : très liées entre elles. Leur preuve est ramenée à un nombre appris de mesures libres
        return -(lp * ok).sum(-1), -lt

    def sans_exemple(self, B):
        return self.vide.expand(B, -1, -1)


def prendre(x, i):
    """Points `i` [B, n] d'un objet [N, ...], rangés par ensembles."""
    return {k: x[k][i] for k in ("obs", "ok", "stat")}

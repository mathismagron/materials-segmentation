"""Descripteurs photométriques sans ordre des LED, puis contexte à deux échelles."""
import math

import torch
from torch import nn
from torch.nn.functional import normalize

from matseg.simulation_locale import ALPHAS, lobe, masques


def decrire(zone, rvb, *, temoin_plan=False):
    """Le dernier axe de rvb est RGB. Ne pas employer tel quel pour les métaux."""
    ok = masques(zone)
    p = (zone.l * zone.n[:, :, None]).sum(-1)*ok
    h = normalize(zone.l+zone.v[:, :, None], dim=-1)
    nh = (h * zone.n[:, :, None]).sum(-1)
    pres = ((nh >= math.cos(math.radians(10))) & ok).any(-1)
    valide = ok.sum(-1) >= 6
    m = rvb.mean(-1)
    lobes = [lobe(zone.n, zone.v, zone.l, alpha, "ggx") for alpha in ALPHAS]
    x = torch.cat([m, torch.stack(lobes)])*ok
    # Témoin E050 avec amplitude diffuse libre et normale fixée.
    r = x - p*((x*p).sum(-1, keepdim=True)/p.square().sum(-1, keepdim=True).clamp_min(1e-6))
    c0, c1 = [(r[:-2]-r[i]).square().sum(-1) for i in (-2, -1)]
    vote = (c1 < c0).float()
    local = ((vote*valide).sum(-1) > .5*valide.sum(-1)).float()

    # Retirer toute composante linéaire en l, même si la normale fournie est fausse.
    # Les observations invalides ont des lignes nulles. Régularisation pour les poses dégénérées.
    l = (zone.l*ok[..., None]).double()
    lt = l.transpose(-1, -2)
    gram = lt @ l + 1e-9*torch.eye(3, device=l.device, dtype=l.dtype)
    mesures = x.movedim(0, -1).double()
    coef = torch.linalg.solve(gram, lt @ mesures)
    res = (mesures - l @ coef).movedim(-1, 0).to(x.dtype)
    a, b = res[-2], res[-1]
    obs = res[:-2]
    def norme(t):
        # Une corrélation divisée par une énergie quasi nulle amplifie l'arrondi du diffus.
        return t.square().sum(-1).clamp_min(.0004**2).sqrt()
    energie = norme(obs)
    features = [(energie*100).log1p(), (obs.abs().amax(-1)*100).log1p(),
                (nh.masked_fill(~ok, -1).amax(-1).clamp(0, 1)*-1 + 1).sqrt(),
                (zone.n*zone.v).sum(-1), ok.float().mean(-1)]
    for modele in (a, b, b-a):
        s = norme(modele)
        features.extend([(100*s).log1p(), (modele*obs).sum(-1)/(s*energie),
                         ((norme(obs-modele)+.001)/(energie+.001)).log()])
    f = torch.stack(torch.broadcast_tensors(*features), dim=-1)
    if temoin_plan:
        plan = ((obs-b).square().sum(-1) < (obs-a).square().sum(-1)).float()
        return f, valide, pres, vote[..., 0], local, plan[..., 0]
    return f, valide, pres, vote[..., 0], local


class Encodeur(nn.Module):
    """Têtes supervisées sur le même centre, avec et sans voisins."""
    def __init__(self):
        super().__init__()
        self.point = nn.Sequential(nn.Linear(14, 32), nn.SiLU(), nn.Linear(32, 24), nn.SiLU())
        self.seul = nn.Linear(24, 1)
        self.spatial = nn.Sequential(nn.Linear(24*3, 32), nn.SiLU(), nn.Linear(32, 1))

    def forward(self, zone, f, valide):
        z = self.point(f)
        d2 = (zone.xyz-zone.xyz[:, :1]).square().sum(-1)
        accord = (zone.n*zone.n[:, :1]).sum(-1).clamp(0, 1)
        contexte = [z[..., 0, :]]
        for rayon in (2., 6.):
            poids = (-d2/(2*rayon**2)).exp()*accord*valide
            poids = poids/poids.sum(-1, keepdim=True).clamp_min(1e-6)
            contexte.append((z*poids[..., None]).sum(-2))
        return torch.stack([self.seul(contexte[0]).squeeze(-1),
                            self.spatial(torch.cat(contexte, dim=-1)).squeeze(-1)])


"""E051. Une vue par voisinage. La géométrie seule peut venir de MARTINE."""
import math
from typing import NamedTuple

import torch
from torch.nn.functional import normalize

ALPHAS = (.07, .30)
TAILLE = 13


class Zone(NamedTuple):
    xyz: torch.Tensor       # B x P x 3, centre en premier
    n: torch.Tensor         # normales disponibles
    v: torch.Tensor         # vers la caméra
    l: torch.Tensor         # B x P x K x 3, vers les LED
    visible: torch.Tensor   # B x P x K


def hasard(b, k, device):
    """Petit morceau courbe (mm), LED ponctuelles et caméra à distance variable."""
    def u(*shape):
        return torch.rand(b, *shape, device=device)

    r = (2 + 6*u(1, 1)) * u(TAILLE, 1).sqrt()
    r[:, 0] = 0
    phi = 2*math.pi*u(TAILLE, 1)
    xy = r * torch.cat([phi.cos(), phi.sin()], -1)
    courbure = .10*(u(1, 2)-.5)
    pente = xy*courbure
    xyz = torch.cat([xy, .5*(xy*pente).sum(-1, keepdim=True)], -1)
    n = normalize(torch.cat([-pente, torch.ones_like(r)], -1), dim=-1)
    z = .25 + .75*u(1, 1)
    axe = torch.cat([(1-z.square()).sqrt(), z*0, z], -1)
    e1 = torch.cat([z, z*0, -axe[..., :1]], -1)
    e2 = torch.linalg.cross(axe, e1)
    t, az = .08 + u(k, 1)*(.5 + .8*u(1, 1)), 2*math.pi*u(k, 1)
    led = (t.cos()*axe + t.sin()*(az.cos()*e1 + az.sin()*e2)) * (300 + 1100*u(k, 1))
    v = normalize(axe*(350 + 850*u(1, 1)) - xyz, dim=-1)
    l = normalize(led[:, None] - xyz[:, :, None], dim=-1)
    ok = (u(1, k) > .05) & (u(TAILLE, k) > .025)
    return Zone(xyz, n, v, l, ok)


def masques(zone):
    p = (zone.l * zone.n[:, :, None]).sum(-1)
    q = (zone.v * zone.n).sum(-1, keepdim=True)
    return zone.visible & (p > .2) & (q > .15)


def lobe(n, v, l, alpha, famille):
    """Spéculaire F0 = 0,04 multiplié par n·l. alpha se diffuse sur les LED."""
    p = (l*n[:, :, None]).sum(-1).clamp(.001, 1)
    q = (v*n).sum(-1, keepdim=True).clamp(.001, 1)
    h = normalize(l+v[:, :, None], dim=-1)
    nh = (h*n[:, :, None]).sum(-1).clamp(.0001, 1)
    c2, a2 = nh.square(), alpha**2
    if famille == "ggx":
        d = a2 / (math.pi*(1+(a2-1)*c2).square())

        def smith(x):
            return 2*x/(x+(a2+(1-a2)*x.square()).sqrt())

        g = smith(p)*smith(q)
    elif famille == "beckmann":
        d = ((c2-1)/(c2*a2)).exp() / (math.pi*a2*c2.square())
        vh = (h*v[:, :, None]).sum(-1).clamp_min(.001)
        g = (2*nh*torch.minimum(p, q)/vh).clamp_max(1)
    else:
        raise ValueError(famille)
    return .04*d*g/(4*q)


def partition(zone):
    """Coupes aléatoires sans lien avec les couleurs. Un îlot ne garde que le centre."""
    xyz = zone.xyz - zone.xyz[:, :1]
    b = len(xyz)
    cote = (xyz*torch.randn_like(xyz[:, :1])).sum(-1)
    seuil = cote.abs().amax(1, keepdim=True) * torch.rand_like(cote[:, :1]) * .45
    u = torch.rand_like(seuil)
    autre = (u < .40) & (cote > seuil)
    ilot = u[:, 0] < .05
    autre = torch.where(ilot[:, None], xyz.square().sum(-1) > 0, autre)
    return autre, ilot


def nuisances(zone, deg=1.5, gain=.03, bruit=.0004, saturation=1.):
    """Défauts partagés entre les variantes de matière et de couleur d'un même tirage."""
    n = zone.n
    erreur = .8*torch.randn_like(n[:, :1]) + .6*torch.randn_like(n)
    vrai = normalize(n + math.tan(math.radians(deg))/1.177 * erreur, dim=-1)
    p = (zone.l*vrai[:, :, None]).sum(-1).clamp_min(0)
    # Une erreur de calibration par LED et voisinage, commune aux points et aux canaux.
    echelle = 1 + gain*torch.randn_like(p[:, :1])
    plafond = saturation*(.5 + torch.rand_like(p[:, :1, :1]))
    rvb = torch.rand_like(n)*.8 + .05
    # Plages uniformes, peinture discontinue et changements de clarté en niveaux de gris.
    rvb = torch.where(torch.rand_like(p[:, :1, :1]) < .5, rvb[:, :1], rvb)
    rvb = torch.where(torch.rand_like(p[:, :1, :1]) < .4, rvb[..., :1], rvb)
    a = torch.stack([rvb, .9-rvb, rvb])
    eps = torch.randn_like(zone.l)*bruit
    capteur = torch.stack([eps, eps, torch.randn_like(eps)*bruit])
    return vrai, p, echelle, plafond, a, capteur


def rendre(zone, y, defauts, famille="ggx", variantes=3):
    """RVB linéaire [original, autre albédo, autre bruit] x B x P x K x 3."""
    n, p, gain, plafond, a, bruit = defauts
    alpha = torch.where(y[..., None], ALPHAS[1], ALPHAS[0])
    spec = lobe(n, zone.v, zone.l, alpha, famille)
    m = (a[:variantes, ..., None, :]*(p[..., None]/math.pi) + spec[..., None])*gain[..., None]
    return torch.minimum((m + bruit[:variantes]).clamp_min(0), plafond[..., None])


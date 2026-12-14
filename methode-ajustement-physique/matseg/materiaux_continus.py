"""E054. Observation d'un point sous V vues de L LED, sans vocabulaire de matériaux."""
import math
import torch
from torch.nn.functional import normalize

BORNES = (1.5, 3., 5., 7., 10., 14., 19., 25., 32., 40., 52.)
BANDES = len(BORNES)+1
CANAUX = 10


def materiaux(n, device):
    """Colonnes alpha GGX, F0 RVB et indicateur conducteur. Pas d'albédo dans l'identité."""
    def u(c):
        return torch.rand(n, c, device=device)

    alpha = .014 * (.75/.014)**u(1)
    metal = u(1) < .3
    neutre = .018 + .065*u(1)
    teinte = (.4+.6*u(1)) * (.3+.7*u(3))
    return torch.cat([alpha, torch.where(metal, teinte, neutre), metal.float()], 1)


def directions(n, vues, leds, device):
    """Repère tangent local. La caméra décrit une trajectoire autour de la normale."""
    def u(*shape):
        return torch.rand(n, *shape, device=device)

    angle = .015 + u(vues, 1)*1.13
    az = 2*math.pi*u(vues, 1)
    v = torch.stack([angle.sin()*az.cos(), angle.sin()*az.sin(), angle.cos()], -1)
    e = torch.stack([angle.cos()*az.cos(), angle.cos()*az.sin(), -angle.sin()], -1)
    t = (.05 + u(1, leds)*(.55 + .72*u(1, 1)))[..., None]
    phi = (u(1, leds)*2*math.pi)[..., None]
    l = t.cos()*v + t.sin()*(phi.cos()*e + phi.sin()*torch.linalg.cross(v, e))
    return l, v


def simuler(mat, vues=6, leds=24, famille="ggx", defaut=1., albedo=None, geometrie=None):
    """Rendu avec Fresnel, normales perturbées, échelle par LED, écran et bruit.
    Chaque ligne décrit un point indépendant. Les répétitions d'une matière ont des nuisances distinctes.
    """
    n = len(mat)
    l, v = directions(n, vues, leds, mat.device) if geometrie is None else geometrie
    h = normalize(l+v, dim=-1)
    erreur = torch.randn(n, 1, 1, 3, device=mat.device)*(.021*defaut)
    normale = normalize(erreur + mat.new_tensor([0., 0., 1.]), dim=-1)
    p, q, nh = [(a*normale).sum(-1).clamp(.001, 1.) for a in (l, v, h)]
    vh = (v*h).sum(-1).clamp(.001, 1.)
    alpha = mat[:, :1]*torch.exp(.06*defaut*torch.randn_like(mat[:, :1]))
    a2 = alpha.square()[:, :, None]
    c2 = nh.square()
    if famille == "ggx":
        d = a2 / (math.pi*(1+(a2-1)*c2).square())

        def smith(x):
            return 2*x/(x+(a2+(1-a2)*x.square()).sqrt())

        g = smith(p)*smith(q)
    elif famille == "beckmann":
        d = ((c2-1)/(c2*a2)).exp() / (math.pi*a2*c2.square())
        g = (2*nh*torch.minimum(p, q)/vh).clamp_max(1)
    else:
        raise ValueError(famille)
    f0 = mat[:, None, None, 1:4]
    spec = (f0+(1-f0)*(1-vh[..., None])**5)*(d*g/(4*q))[..., None]
    if albedo is None:
        albedo = .025+.9*torch.rand_like(mat[:, 1:4])
    diffus = albedo*(1-mat[:, 4:])
    m = diffus[:, None, None]*(p[..., None]/math.pi) + spec
    gain = 1 + .015*defaut*torch.randn_like(p[:, :1])
    plafond = .6 + 3*torch.rand_like(p[:, :1, :1])
    brut = m*gain[..., None] + defaut*(.00035+.007*m)*torch.randn_like(m)
    ok = (torch.rand_like(p) > .08) & (brut.amax(-1) < plafond)
    return torch.minimum(brut.clamp_min(0), plafond[..., None]), l[..., 2], v[..., 2], h[..., 2], ok


def profil(m, nl, nv, nh, ok):
    """Même réduction par pose pour les images et le rendu. Aucune entrée liée au matériau."""
    ok = ok & (nl > .25) & (nv > .25)
    loin = ok & (nh < math.cos(math.radians(22)))
    base = torch.where(loin.sum(-1, keepdim=True) >= 5, loin, ok)
    denom = (base*nl.square()).sum(-1, keepdim=True).clamp_min(1e-8)
    coef = (m*(base*nl)[..., None]).sum(-2, keepdim=True)/denom[..., None]
    ok = ok & (ok.sum(-1, keepdim=True) >= 5)
    residu = m - coef*nl[..., None]
    # Seul l'excès conserve sa teinte. Ne jamais donner la couleur diffuse au réseau.
    theta = torch.rad2deg(nh.clamp(-1, 1).acos())
    index = torch.bucketize(theta, theta.new_tensor(BORNES)).flatten(1)
    n = len(nl)
    gris = residu.mean(-1)
    valeurs = torch.cat([torch.ones_like(nl)[..., None], residu, gris.abs()[..., None],
                         gris.square()[..., None], nl[..., None], nv.expand_as(nl)[..., None]], -1)
    valeurs = (valeurs*ok[..., None]).flatten(1, 2)
    somme = m.new_zeros(n, BANDES, valeurs.size(-1)).scatter_add_(1, index[..., None].expand_as(valeurs), valeurs)
    pic = m.new_zeros(n, BANDES).scatter_reduce_(1, index, (gris*ok).flatten(1), reduce="amax")
    nb = somme[..., 0]
    moy = somme[..., 1:] / nb.clamp_min(1)[..., None]
    x = torch.cat([(moy[..., :3]*100).asinh(), (moy[..., 3:4]*100).log1p(),
                   (moy[..., 4:5].sqrt()*100).log1p(), (pic*100).log1p()[..., None],
                   moy[..., 5:], (nb.log1p()/5)[..., None], (nb > 0)[..., None]], -1)
    return x, nb


def distance_physique(mat):
    """Coordonnées pour la supervision douce. Ne servent jamais en inférence."""
    f = mat[:, 1:4]
    intensite = f.mean(-1, keepdim=True)
    return torch.cat([mat[:, :1].log(), .7*intensite.log(), (f/intensite-1)*2.5], -1)

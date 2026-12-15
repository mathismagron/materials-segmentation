"""E069. Éclairage proche et visibilité analytique sur deux carreaux quadratiques."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.echelle import ECHELLE_RVB
from matseg.mesures import normer, OMBRE, NL_NEGATIF, SATURE
from matseg.stabilite_s29 import calcul
from matseg.vues_s28 import extraire, pics

SORTIE = Path("runs/E069")
FORMES = {"cuvette": (0.012, 0.010), "selle": (0.014, -0.009)}
# élévation minimale, erreur angulaire, bruit, plafond
CAS = {"large": (18, 1.5, True, 0.65), "restreint": (58, 1.5, True, 0.65),
       "ideal": (18, 0, False, np.inf), "bruit": (18, 0, True, np.inf),
       "plafond": (18, 0, False, 0.65), "normale": (18, 1.5, False, np.inf),
       "severe": (18, 5, True, 0.65)}
PEINTURES = ("A", "B", "gris", "A2")
R = 48.


def forme(courbure, taille=1800, graine=6901):
    rng = np.random.default_rng(graine)
    xy = rng.uniform(-R, R, (taille*5, 2))
    pente = 2*xy*courbure
    jac = np.sqrt(1+(pente**2).sum(1))
    ok = rng.uniform(0, np.sqrt(1+4*R**2*np.sum(np.square(courbure))), len(xy)) < jac
    xy = xy[ok][:taille]
    assert len(xy) == taille
    p = np.column_stack((xy, (xy**2*courbure).sum(1)))
    n = normer(np.column_stack((-2*xy*courbure, np.ones(taille))))
    return p, n


def visible(p, delta, courbure):
    """Le rayon vers la source reste au-dessus de la surface jusqu'au bord du carré."""
    xy = p[..., :2]
    d = delta[..., :2]
    limite = np.full(d.shape, np.inf)
    np.divide(np.sign(d)*R-xy, d, out=limite, where=d != 0)
    fin = np.minimum(1., limite.min(-1))
    initial = delta[..., 2] - (2*xy*courbure*d).sum(-1)
    return initial > np.maximum(0., fin*(d**2*courbure).sum(-1))


def dispositif(elevation):
    k = np.arange(24)
    az = k*np.pi*(3-np.sqrt(5))
    z = np.linspace(np.sin(np.radians(elevation)), .985, len(k))
    return disposition(az, z)


def disposition(az, z):
    r = np.sqrt(1-z*z)
    axe = np.stack((r*np.cos(az), r*np.sin(az), z), 1)
    u = np.stack((-np.sin(az), np.cos(az), 0*z), 1)
    w = np.cross(axe, u)
    phi = (np.arange(30)%10 + .3*(np.arange(30)//10))*np.pi/5
    rayon = np.repeat([135., 260., 410.], 10)
    camera = 620*axe
    led = camera[:, None] + u[:, None]*(rayon*np.cos(phi))[:, None] + w[:, None]*(rayon*np.sin(phi))[:, None]
    return camera, led


def references(p, k):
    return ((p[:, 0] + 8*np.cos(p[:, 1]/14) > 0) & (k == 2)).astype(int)


def peinture(p, nom):
    x, y = p[:, 0], p[:, 1]
    if nom == "gris":
        return np.full_like(p, .38)
    zone = y > .2*x if nom in ("A", "A2") else np.sin((x+y)/9.) > 0
    return np.array([[.045, .12, .32], [.84, .43, .14]])[zone.astype(int)]


def produit(a, b):
    return np.einsum("...i,...i->...", a, b)


def geometrie(courbure, cas, taille=1800, graine=6901, camera_led=None):
    elevation, erreur, _, _ = CAS[cas]
    p, n = forme(courbure, taille, graine)
    # Champ lisse sur le scan. La normale vraie ne change jamais dans le rendu.
    a = np.arctan2(n[:, 1], n[:, 0]) + np.sin(p[:, 1]/18)
    tangent = np.column_stack((np.cos(a), np.sin(a), np.zeros(len(a))))
    tangent = normer(tangent - produit(tangent, n)[:, None]*n)
    estimee = normer(n + np.tan(np.radians(erreur))*tangent)
    camera, leds = dispositif(elevation) if camera_led is None else camera_led
    i, j = np.nonzero(visible(p[:, None], camera-p[:, None], courbure))
    delta = leds[j] - p[i, None]
    ombre = ~visible(p[i, None], delta, courbure)
    v = normer(camera[j]-p[i])[:, None]
    l = normer(delta)
    h = normer(l+v)
    nl = produit(l, n[i, None]).clip(0, 1)
    nv = produit(v, n[i, None]).clip(1e-6, 1)
    nh = produit(h, n[i, None]).clip(0, 1)
    vh = produit(v, h).clip(0, 1)
    table = dict(points=p, normales=estimee, obs_point=i, obs_pose=j,
                 debut=np.r_[0, np.cumsum(np.bincount(i, minlength=len(p)))],
                 l=l.astype("f"), nh=produit(h, estimee[i, None]).astype("f"),
                 angle_lh=np.degrees(np.arccos(vh)).astype("f"))
    flags = (ombre*OMBRE | (produit(l, estimee[i, None]) <= 0)*NL_NEGATIF).astype("u1")
    return table, flags, (nl, nv, nh, vh)


def rendre(geo, k, cas, nom):
    alpha = np.array([.08, .34])[references(geo[0]["points"], k)]
    return rendre_alpha(geo, alpha, cas, nom, 6902)


def rendre_alpha(geo, alpha, cas, nom, graine, *, capteur=None, couleur=None):
    table, flags, (nl, nv, nh, vh) = geo
    p, i = table["points"], table["obs_point"]
    a2 = alpha[i, None]**2
    d = a2/(np.pi*(1+(a2-1)*nh**2)**2)
    def smith(x):
        return 2*x/(x+np.sqrt(a2+(1-a2)*x**2))
    spec = (.04+.96*(1-vh)**5)*d*smith(nl)*smith(nv)/(4*nv)
    rho = peinture(p, nom) if couleur is None else couleur
    m = (nl/np.pi)[..., None]*rho[i, None] + spec[..., None]
    m[(flags & OMBRE) != 0] = 0
    bruit, plafond = CAS[cas][2:] if capteur is None else capteur
    if bruit:
        g = np.random.default_rng(graine + int(nom == "A2"))
        m += (.00035+.007*m)*g.standard_normal(m.shape)
    sat = m.max(-1) >= plafond
    return dict(table, drapeaux=flags | (sat.astype("u1")*SATURE),
                rvb_E=(m.clip(0, plafond)/ECHELLE_RVB).astype("f"))


def produire(net, forme_nom, cas):
    geo = geometrie(FORMES[forme_nom], cas)
    ids = np.arange(len(geo[0]["points"]))
    for k in (1, 2):
        dossier = SORTIE/forme_nom/cas/str(k)
        dossier.mkdir(exist_ok=True, parents=True)
        for nom in PEINTURES:
            f = dossier/f"{nom}.npz"
            if f.exists():
                continue
            if nom == "A2" and not CAS[cas][2]:
                with np.load(dossier/"A.npz") as a:
                    np.savez(f, **dict(a))
                continue
            t = rendre(geo, k, cas, nom)
            r = extraire(t, ids, net, 6904)
            z, info = calcul(r, pics(t, ids), toutes=True)
            np.savez(f, points=t["points"], info=json.dumps(info, allow_nan=False),
                     saturation=np.packbits(t["drapeaux"] & SATURE), **z)
            print(forme_nom, cas, k, nom, info["choix"], info["k"], flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cas", nargs="+", choices=CAS)
    args = ap.parse_args()
    torch.set_num_threads(4)
    net = charger(POIDS)
    for cas in args.cas:
        for forme_nom in FORMES:
            produire(net, forme_nom, cas)

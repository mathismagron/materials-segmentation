"""E074. Une vue d'une plaque à pente sinusoïdale, LEDs directionnelles connues."""
import argparse
from itertools import product
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt, uniform_filter

from matseg.noter_s29 import condition, ecrire
from matseg.courbes_s29 import PEINTURES

SORTIE = Path("runs/E074")
SCENES = ("plan", "lent", "fin", "mixte")
DOMES = {"serre": (16, 25, 34), "ouvert": (20, 40, 60)}
SEUIL = np.tan(np.radians(1.))**2


def dispositifs(nom):
    az = (np.arange(30)%10 + .25*(np.arange(30)//10))*np.pi/5
    theta = np.radians(np.repeat(DOMES[nom], 10))
    return np.column_stack((np.sin(theta)*np.cos(az), np.sin(theta)*np.sin(az), np.cos(theta)))


def grille(pas, rotation):
    u = np.arange(-24, 24, pas)+pas/2
    v = np.arange(-12, 12, pas)+pas/2
    if rotation:
        x, y = np.meshgrid(v, u)
        return -y, x
    return np.meshgrid(u, v)


def cible(u, scene):
    # Dans les deux témoins ondulés une seule matière est présente.
    return (u >= 0).astype(int) if scene == "mixte" else np.zeros(u.shape, int)


def rendu(pas, rotation, angle, scene, d, peinture, graine, bruit=True, *,
          lente=24., trame=2., phase=0., albedo=None):
    u, v = grille(pas, rotation)
    fine = (scene == "fin") | ((scene == "mixte") & (u >= 0))
    periode = np.where(fine, trame, lente)
    maximum = 0 if scene == "plan" else np.tan(np.radians(angle))
    # Intégration du produit albédo × normale. Les variations d'impression suivent
    # l'axe v et sont constantes le long du petit intervalle intégré suivant u.
    s = u[..., None] + pas*((np.arange(8)+.5)/8-.5)
    pente = maximum*np.sin(2*np.pi*s/periode[..., None] + phase)
    nz = 1/np.sqrt(1+pente**2)
    nu = (-pente*nz).mean(-1)
    zero = np.zeros_like(u)
    normale = np.stack((zero, -nu, nz.mean(-1)) if rotation else (nu, zero, nz.mean(-1)), -1)
    if albedo is not None:
        rho = albedo(u, v)
    elif peinture == "gris":
        rho = np.full_like(u, .4)
    else:
        motif = v > 0 if peinture in ("A", "A2") else np.cos(np.pi*v) > 0
        rho = np.where(motif, .72, .08)
    m = np.einsum("hwc,lc->hwl", normale*rho[..., None]/np.pi, d, optimize=True)
    if bruit:
        rng = np.random.default_rng(graine+100*int(peinture == "A2"))
        m += (.00035 + .007*m)*rng.standard_normal(m.shape)
    return m


def pentes(m, d):
    """Deux reconstructions indépendantes. La position du motif est inconnue."""
    def pente(j):
        beta = np.einsum("hwl,cl->hwc", m[..., j::2], np.linalg.pinv(d[j::2]), optimize=True)
        return beta[..., :2]/np.maximum(beta[..., 2:], 1.e-8)
    return pente(0), pente(1)


def predire(m, d, pas):
    a, b = pentes(m, d)
    def moyenne(x):
        return uniform_filter(x, (2*round(.5/pas)+1,)*2, mode="reflect")
    point = (a*b).sum(-1)
    covariance = moyenne(point) - sum(moyenne(a[..., i])*moyenne(b[..., i]) for i in range(2))
    return {"point": (point > SEUIL).astype(int), "local": (covariance > SEUIL).astype(int)}


def frontiere(z):
    """Milieux des arêtes dont les deux pixels sont de groupes différents."""
    f = np.zeros(tuple(2*s-1 for s in z.shape), bool)
    f[1::2, ::2] = z[1:] != z[:-1]
    f[::2, 1::2] = z[:, 1:] != z[:, :-1]
    return f


def fscore(y, z, pas, tolerance=.50):
    a, b = frontiere(y), frontiere(z)
    if not b.any() or not a.any():
        return float(b.any() == a.any())
    rappel = (distance_transform_edt(~b)[a]*pas/2 <= tolerance).mean()
    precision = (distance_transform_edt(~a)[b]*pas/2 <= tolerance).mean()
    return float(2*rappel*precision/max(1e-12, rappel+precision))


def configurations():
    for nom, pas, angle, scene, rotation, graine in product(
            DOMES, (.25, .50), (2, 7), SCENES, (0, 1), range(7401, 7404)):
        if scene == "plan" and angle == 7:
            continue
        yield f"{nom}_{pas}_{angle}_{scene}_{rotation}_{graine}", nom, pas, angle, scene, rotation, graine


def produire():
    SORTIE.mkdir(exist_ok=True, parents=True)
    for cle, nom, pas, angle, scene, rotation, graine in configurations():
        f = SORTIE/f"{cle}.npz"
        if f.exists():
            continue
        d = dispositifs(nom)
        lignes = {}
        for v in PEINTURES:
            m = rendu(pas, rotation, angle, scene, d, v, graine)
            for methode, z in predire(m, d, pas).items():
                lignes[f"{methode}_{v}"] = z.astype("u1")
        np.savez_compressed(f, **lignes)


def noter(dossier=SORTIE, cas=None, methodes=("point", "local")):
    bilan = {}
    for cle, nom, pas, angle, scene, rotation, graine in (configurations() if cas is None else cas):
        y = cible(grille(pas, rotation)[0], scene)
        ligne = dict(dome=nom, pas=pas, angle=angle, scene=scene, rotation=rotation, graine=graine)
        with np.load(dossier/f"{cle}.npz") as r:
            for m in methodes:
                z = {v: r[f"{m}_{v}"].astype(int) for v in PEINTURES}
                b = condition(y.ravel(), {v: a.ravel() for v, a in z.items()})
                if scene == "mixte":
                    b["frontiere"] = {v: fscore(y, a, pas) for v, a in z.items()}
                    b["reussi"] = b["reussi"] and min(b["frontiere"].values()) >= .90
                b["part_fine"] = {v: float(a.mean()) for v, a in z.items()}
                ligne[m] = b
        bilan[cle] = ligne
    ecrire(dossier/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    (produire if ap.parse_args().action == "predire" else noter)()

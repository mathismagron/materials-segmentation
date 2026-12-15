"""E062. Nombre de matières variable, deux éclairages et deux peintures, poids figés."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch
from torch.nn.functional import normalize

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.materiaux_continus import profil, simuler
from matseg.modes_couverts import E061, predire
from matseg.objet_inedit import repere, sphere
from matseg.partition_ouverte import partition

SORTIE = Path("runs/E062")
DISPOSITIFS = ("spirale", "anneau")
CROISES = ("sphere_anneau", "calotte_spirale")
FINITIONS = torch.tensor([[.045, .05, .05, .05, 0.], [.52, .035, .035, .035, 0.],
                          [.18, .045, .045, .045, 0.], [.135, .6, .61, .65, 1.],
                          [.135, .95, .63, .28, 1.]])


def dispositif(nom):
    if nom not in DISPOSITIFS + CROISES:
        raise ValueError(nom)
    axe = sphere(36)
    if nom in ("anneau", "calotte_spirale"):
        z = .15+.8*(axe[:, 2]+1)/2
        axe = torch.cat([normalize(axe[:, :2], dim=1)*(1-z*z).sqrt()[:, None], z[:, None]], 1)
    if nom.endswith("spirale"):
        az = torch.arange(18)*math.pi*(3-math.sqrt(5))
        r = torch.linspace(120., 460., 18)
    else:
        az = torch.arange(12)*math.pi/6
        r = torch.full((12,), 300.)
    camera = 620*axe
    led = camera[:, None] + torch.stack([r*az.cos(), r*az.sin(), 0*r], -1) @ repere(axe)
    return camera, led


def forme():
    rayon = torch.tensor([52., 70., 38.])
    p = sphere(3000)*rayon
    n = normalize(p/rayon.square(), dim=-1)
    couleur = torch.tensor([[.74, .09, .04], [.06, .23, .79]])[(p[:, 0]+.4*p[:, 1] > 0).long()]
    return p, n, {"gris": torch.full_like(p, .36), "peinture": couleur}


def reference(p, k):
    niveau = p[:, 2] + 6*torch.sin(p[:, 1]/14) + .18*p[:, 0]
    return torch.bucketize(niveau, torch.linspace(-40., 40., k+2)[1:-1].contiguous()) % k


def observer(p, n, camera, led, mat, couleur, net):
    torch.manual_seed(6201)
    z, comptes = [], []
    for i in range(0, len(n), 128):
        s = slice(i, i+128)
        base = repere(n[s]).transpose(-1, -2)[:, None]
        position = p[s, None, None]
        l = normalize((led-position) @ base, dim=-1)
        v = normalize((camera[:, None]-position) @ base, dim=-1)
        x, nb = profil(*simuler(mat[s], famille="beckmann", albedo=couleur[s], geometrie=(l, v)))
        z.append(net(x))
        comptes.append(nb)
    return p.numpy(), n.numpy(), torch.cat(z).numpy(), torch.cat(comptes).numpy()


@torch.no_grad()
def produire(croiser=False):
    torch.set_num_threads(6)
    net = charger(POIDS)
    dossier = SORTIE/"croises" if croiser else SORTIE
    dossier.mkdir(exist_ok=False)
    p, n, couleurs = forme()
    for nom in (CROISES if croiser else DISPOSITIFS):
        camera, led = dispositif(nom)
        for k in range(1, len(FINITIONS)+1):
            mat = FINITIONS[reference(p, k)]
            for cle, couleur in couleurs.items():
                x = observer(p, n, camera, led, mat, couleur, net)
                base, _, expose = partition(*x)
                nouvelle = predire(*x, **E061)
                np.savez_compressed(dossier/f"{nom}_{k}_{cle}.npz", points=x[0], base=base,
                                    e061=nouvelle, expose=expose)
                print(nom, k, cle, flush=True)


def noter(croiser=False):
    from matseg.noter_ouverte import ari, mesurer
    p, _, couleurs = forme()
    bilan = {}
    for nom in (DISPOSITIFS + CROISES if croiser else DISPOSITIFS):
        dossier = SORTIE/"croises" if nom in CROISES else SORTIE
        for k in range(1, len(FINITIONS)+1):
            y = reference(p, k).numpy()
            valeurs, detail = {}, {}
            for cle in couleurs:
                with np.load(dossier/f"{nom}_{k}_{cle}.npz") as r:
                    np.testing.assert_array_equal(p.numpy(), r["points"])
                    valeurs[cle] = {m: r[m] for m in ("base", "e061")}
                    if croiser:
                        a = r["expose"]
                        detail[cle] = dict(appuis=int(a.sum()))
                        for m, z in valeurs[cle].items():
                            detail[cle][m] = dict(ari_appuis=ari(y[a], z[a]), ari_autres=ari(y[~a], z[~a]))
            bilan[f"{nom}/{k}"] = {
                m: dict(accord=ari(valeurs["gris"][m], valeurs["peinture"][m]),
                        **{cle: mesurer(y, v[m]) for cle, v in valeurs.items()})
                for m in ("base", "e061")}
            if croiser:
                bilan[f"{nom}/{k}"]["detail"] = detail
    sortie = SORTIE/"croises" if croiser else SORTIE
    (sortie/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    ap.add_argument("--croiser", action="store_true")
    args = ap.parse_args()
    (produire if args.action == "predire" else noter)(args.croiser)

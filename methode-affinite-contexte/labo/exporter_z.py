"""Vecteurs par cellule d'un réseau à cadres, pour juger ses paires sans la partition : python -m labo.exporter_z <rasters> <sortie> --poids P1.pt [--essais 6]

Un .npz par raster `*__0.pt` : `z` [Nc, dim], tel que la log-cote « même matière » moyenne de deux cellules vaut `biais - ||zi - zj||²`.
"""

import argparse
from pathlib import Path

import numpy as np
import torch


@torch.no_grad()
def vecteurs(reseau, cs, essais):
    from labo.gpu import lire_cadres

    ls = [(z, b) for _, _, S, bs in lire_cadres(reseau, cs, essais) for z, b in zip(S, bs)]
    return torch.cat([z.float() / len(ls) ** 0.5 for z, _ in ls], 1), sum(float(b) for _, b in ls) / len(ls)


if __name__ == "__main__":
    from labo.apprendre import cadres_de
    from affinite_contexte.descripteurs import N_CANAUX
    from labo.multi import depuis

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rasters", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--poids", required=True)
    p.add_argument("--essais", type=int, default=6)
    p.add_argument("--sauf", default="straw_hat")
    p.add_argument("--faces", type=Path, help="avis visuels que lit ce réseau (`labo.yeux`)")
    p.add_argument("--sans", type=lambda x: x.split(","), default=[], help="face, jet : lit sans cette porte (E232). couleur : tout l'objet à la même couleur de base (E241). plus : sans les mesures de reflet en plus. forme : sans cavité, normale ni position (E252)")
    p.add_argument("--echelle", type=float, default=1.0, help="multiplie les descriptions visuelles que lit le réseau (E237)")
    p.add_argument("--vues", type=int, default=0, help="les premières vues seulement")
    a = p.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    reseau = depuis(a.poids, dev).eval()
    for f in sorted(a.rasters.glob("*__0.pt"))[: a.vues or None]:
        if f.stem.startswith(a.sauf) or (a.sortie / f"{f.stem}.npz").exists():
            continue
        if a.faces:
            from labo import yeux

            d = yeux.charger([f], a.faces)[0]
        else:
            d = torch.load(f, weights_only=False)
        d["e"] = torch.full((len(d["P"]),), -1)
        if "couleur" in a.sans:  # la couleur de base médiane de l'objet partout. Reflets, relief et formes ne bougent pas
            d["x"][N_CANAUX:] = d["x"][N_CANAUX:].float().median(1, keepdim=True).values.to(d["x"].dtype)
        cs = cadres_de([d], dev)
        if "jet" in a.sans:
            cs[0].jet = None
        if "face" in a.sans:
            cs[0].face = torch.zeros_like(cs[0].face)
        if "plus" in a.sans and cs[0].plus is not None:
            cs[0].plus = torch.zeros_like(cs[0].plus)  # valeurs et confiances nulles : rien n'a été mesuré
        if "forme" in a.sans:
            from labo.multi import aveugler

            cs[0] = aveugler(cs[0])
        if a.echelle != 1:
            cs[0].face[:32] *= a.echelle
        if not getattr(reseau, "plus", None):
            cs[0].plus = None
        z, biais = vecteurs(reseau, cs, a.essais)
        np.savez(a.sortie / f"{f.stem}.npz", z=z.half().cpu().numpy(), biais=biais)
        print(f.stem, tuple(z.shape), round(biais, 2), flush=True)

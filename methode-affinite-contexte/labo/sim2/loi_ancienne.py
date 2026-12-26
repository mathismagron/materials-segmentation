"""Scènes de l'ancienne loi, telles que l'entraînement de V les tirait, écrites au même format : python -m labo.sim2.loi_ancienne <sortie> --banque <dossier> --n 500"""

import argparse
import random
from pathlib import Path

import torch

from affinite_contexte.modele import rasteriser
from labo.apprendre import Simulees
from labo.trace.extraire import compacter

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--banque", type=Path)
    p.add_argument("--n", type=int, default=500)
    p.add_argument("--reserve", type=int, default=120)
    a = p.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    alea = random.Random(7)
    neuves, rejeu = Simulees(alea, "cuda", a.banque, 0.6, a.reserve, 77, 0.7, 0.25, 0.2), Simulees(alea, "cuda", None, 0.0, a.reserve, 78, 0.0, 0.5)
    for n in range(a.n):
        lot, e = (rejeu if alea.random() < 0.15 / 1.0 else neuves).lot("cuda")
        r = rasteriser(lot)
        torch.save({**compacter(r), "e": e.to(torch.int8).cpu(), "K": int(e.max()) + 1}, a.sortie / f"{n:05d}_0.pt")

"""E066. Confirmation d'un regroupement S28 par les pics d'E037."""
import argparse
from pathlib import Path

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.vues_s28 import extraire, pics, tables, tirage

SORTIE = Path("runs/E066")
TIRAGES = ("lot1", "lot2", "lot3")


def tirages(taille):
    exclus = np.unique(np.concatenate([tirage(taille, s) for s in ("developpement", "densite", "reserve")]))
    autres = np.setdiff1d(np.arange(taille), exclus)
    if len(autres) < 18000:
        raise ValueError("Nombre de points disponibles insuffisant")
    ordre = np.random.default_rng(6601).permutation(autres)
    return np.sort(ordre[:18000].reshape(3, -1), axis=1)


def preparer():
    torch.set_num_threads(4)
    net = charger(POIDS)
    for nom, t in tables("developpement"):
        for i, ids in enumerate(tirages(len(t["points"]))):
            fichier = SORTIE/"entrees"/TIRAGES[i]/f"{nom}.npz"
            fichier.parent.mkdir(parents=True, exist_ok=True)
            if fichier.exists():
                raise FileExistsError(fichier)
            x = extraire(t, ids, net, 6601+i)
            np.savez_compressed(fichier, **x, pics=pics(t, ids))
            print(fichier, flush=True)


def demander_pics(z, choix):
    return choix != "e061" and len(np.unique(z)) > 1


def confirmer(z, choix, physique):
    """Le renommage des classes de chaque méthode n'a pas d'effet sur la partition."""
    if not demander_pics(z, choix):
        return z
    _, i = np.unique(z, return_inverse=True)
    _, j = np.unique(physique, return_inverse=True)
    if j.max() == 0 or j.max() >= i.max():
        return z
    votes = np.zeros((i.max()+1, j.max()+1), int)
    np.add.at(votes, (i, j), 1)
    if np.any((votes == votes.max(1, keepdims=True)).sum(1) > 1):
        return z
    correspondance = votes.argmax(1)
    if len(np.unique(correspondance)) != votes.shape[1]:
        return z
    return correspondance[i]


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    preparer()

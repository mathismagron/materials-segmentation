"""Les avis entre pièces d'une lecture, en petit, pour étudier la réunion sans carte : python -m labo.jumeaux.extraire_avis <dossier de sortie> <chaîne> <objet> [<chaîne> <objet> ...]

Écrit `<chaîne>__<objet>.npz` : `Q` cote moyenne entre pièces (trame comprise), `D`, `P` celles de D1 et de P9, `n` taille de chaque pièce, `bord` longueur de contact, `C` [matières, pièces] la vérité, `couleur` [pièces, 3]."""

import sys
from pathlib import Path

import numpy as np
import torch

from labo import reunir as R
from labo.reel.frontieres import verite_pixels
from labo.visuel import verite_cellules

S = Path.home() / "s"


def un(sortie, v, o):
    M = torch.load(S / "cartes" / f"{v}_{o}" / "mesures" / "D1c+q~" / f"{o}.pt", weights_only=False)
    C = np.zeros((256, len(M["n"])))
    for cas, (p, place) in M["vues"].items():
        e = np.asarray(verite_cellules(verite_pixels(cas).astype(np.uint8), place["forme"], place["origine"], np.sort(place["cellules"]))).astype(int)
        ok = (e > 0) & (e < 255) & (p >= 0)
        np.add.at(C, (e[ok], p[ok]), 1)
    C = C[C.sum(1) > 0]
    suffixe = v[1:-4]
    trame = S / f"finale{suffixe}_j60" / o / v / "trame"
    w = np.maximum(np.asarray(M["n"], float)[:, None] * M["n"], 1e-9)
    Mt = R.avec_trame(M, trame, 1) if trame.exists() else M
    D = np.asarray(M["reseaux"][0], float) / w
    np.savez_compressed(sortie / f"{v}__{o}.npz", Q=(np.asarray(Mt["T"], float) / w).astype(np.float32), D=D.astype(np.float32), P=(np.asarray(M["T"], float) / w - D).astype(np.float32), n=np.asarray(M["n"]), bord=np.asarray(M["bord"], np.float32), C=C,
                        couleur=(np.asarray(M["couleur"])[:, :3] / np.maximum(np.asarray(M["noeuds"])[:, None], 1)).astype(np.float32))
    print(v, o, C.shape, flush=True)


if __name__ == "__main__":
    d = Path(sys.argv[1])
    d.mkdir(parents=True, exist_ok=True)
    for v, o in zip(sys.argv[2::2], sys.argv[3::2]):
        try:
            un(d, v, o)
        except Exception as x:
            print(v, o, type(x).__name__, str(x)[:200], flush=True)

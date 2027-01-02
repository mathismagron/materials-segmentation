"""Les avis entre pièces d'une lecture, en petit, pour étudier la réunion sans carte : python -m labo.jumeaux.extraire_avis <dossier de sortie> <chaîne> <objet> [<chaîne> <objet> ...]

Écrit `<chaîne>__<objet>.npz` : `Q` cote moyenne entre pièces (trame comprise), `D`, `P` celles de D1 et de P9, `n` taille de chaque pièce, `bord` longueur de contact, `C` [matières, pièces] la vérité, `couleur` [pièces, 3]."""

import sys
from pathlib import Path

import numpy as np

from labo.jumeaux.paires import lire



def un(sortie, v, o):
    M, Mt, C = lire(v, o)
    w = np.maximum(np.asarray(M["n"], float)[:, None] * M["n"], 1e-9)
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

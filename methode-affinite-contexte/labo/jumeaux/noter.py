"""Note des cartes d'une photo et de ses copies, sur les poses lues seulement : python -m labo.jumeaux.noter <chaîne, ex G> <objet> <versions, photo,A,D> [--racine ~/s]"""
import argparse
import glob
from pathlib import Path

import numpy as np

from labo.reel.bilan_cartes import table
from labo.reel.zones import ari_table

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("chaine"), p.add_argument("objet"), p.add_argument("versions"), p.add_argument("--racine", type=Path, default=Path.home() / "s")
    a = p.parse_args()
    for v in a.versions.split(","):
        d = glob.glob(f"{a.racine}/cartes/{a.chaine}{'' if v == 'photo' else '_' + v}_j60_{a.objet}_b/*/{a.objet}/3d")
        if not d:
            print(f"{a.objet} {v} : pas de carte")
            continue
        C = np.asarray(table(a.objet, Path(d[0])), float)
        C = C[C.sum(1) > 0][:, C.sum(0) > 0]
        pures = sum(C[m].max() / C[m].sum() >= 0.8 and C[m, C[m].argmax()] / C[:, C[m].argmax()].sum() >= 0.8 for m in range(len(C)))
        # ce que vaudrait la meilleure réunion des groupes : chaque groupe prend sa matière la plus présente
        M = np.zeros((len(C), len(C)))
        for g in range(C.shape[1]):
            M[:, C[:, g].argmax()] += C[:, g]
        print(f"{a.objet:14s} {v:6s} ARI {ari_table(C):.3f}  pures {pures}/{len(C)}  groupes {C.shape[1]}", flush=True)

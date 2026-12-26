"""Accord entre les cartes que le réseau tire de deux moteurs, sur les scènes jumelles : python -m labo.sim2.cartes <sortie> <version>... [--lot reglage|controle] [--detail]

L'accord est l'ARI entre les deux cartes d'une même vue, cellule par cellule. Deux cartes entières valent 1. La justesse est l'ARI avec la vérité (1 si un objet d'une seule matière reste
entier). Décalage 0,5 pour t13 en lecture E045, 1,0 pour la moyenne de R1 et R2, comme dans `BILAN.md`.
"""

import argparse
from pathlib import Path

import numpy as np
import torch
from donnees.evaluation import ari

from labo.sim2.comparer import REFS, cas_de
from labo.sim2.jumelles import CONTROLE, FAMILLES, REGLAGE

RESEAUX = {"t13": 0.5, "R12": 1.0}


def carte(sortie, reseau, version, cas):
    with np.load(sortie / f"lu_{reseau}_{version}" / f"{cas}.npz") as z:
        return z["tous"][list(z["decalages"]).index(RESEAUX[reseau])].astype(int)


def accord(a, b):
    ka, kb = len(np.unique(a)), len(np.unique(b))
    return 1.0 if ka == kb == 1 else float(ari(a, b))


def comparer(sortie, versions, noms, detail=False, taire=False):
    T = {}
    for r in RESEAUX:
        for v in versions:
            A, J = {}, {}
            for n in noms:
                x = []
                for ref in REFS:
                    cas = cas_de(n, ref)
                    a, b = carte(sortie, r, "blender", cas), carte(sortie, r, v, cas)
                    e = torch.load(sortie / "blender" / f"{cas}__0.pt", weights_only=False)["e"].numpy()
                    m = e >= 0
                    juste = lambda c: float(ari(c[m], e[m])) if len(np.unique(e[m])) > 1 else float(len(np.unique(c)) == 1)
                    x.append((accord(a, b), juste(a), juste(b)))
                A[n], J[n] = np.mean([y[0] for y in x]), (np.mean([y[1] for y in x]), np.mean([y[2] for y in x]))
            T[r, v] = A
            if not taire:
                print(f"{r:4s} {v:8s} accord {np.mean(list(A.values())):.3f} | justesse Blender {np.mean([j[0] for j in J.values()]):.3f} {v} {np.mean([j[1] for j in J.values()]):.3f} | "
                      + " ".join(f"{f[:6]} {np.mean([A[n] for n in noms if FAMILLES[n] == f]):.2f}" for f in dict.fromkeys(FAMILLES)))
            if detail:
                print("     " + " ".join(f"{n}:{A[n]:.2f}" for n in noms))
    return T


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("versions", nargs="+")
    p.add_argument("--lot", default="reglage")
    p.add_argument("--detail", action="store_true")
    a = p.parse_args()
    comparer(a.sortie, a.versions, REGLAGE if a.lot == "reglage" else CONTROLE, a.detail)

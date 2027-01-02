"""Où se perd la note : le découpage, l'ordre des avis, ou le niveau de coupe ? Diagnostic, lit la vérité.

    python -m labo.jumeaux.plafonds <nom de chaîne, ex G_j60 ou G_T_j60> <objet> [...couples suivants]

- `pièces` : chaque pièce prend sa vraie matière. Le mieux que permet le découpage
- `niveau` : la meilleure réunion possible avec ces avis, tous niveaux essayés
- `chaîne` : le niveau choisi sans vérité
- `aire` : ordre des avis entre couples de pièces, pesé par leur taille
"""

import sys
from pathlib import Path

import numpy as np
import torch

from labo import reunir as R
from labo.reel.frontieres import verite_pixels
from labo.reel.zones import ari_table
from labo.visuel import verite_cellules

S, NIVEAUX = Path.home() / "s", np.arange(-10, 6.01, 0.25)


def un(v, o):
    f = S / "cartes" / f"{v}_{o}" / "mesures" / "D1c+q~" / f"{o}.pt"
    M = torch.load(f, weights_only=False)
    C = np.zeros((256, len(M["n"])))
    for cas, (p, place) in M["vues"].items():
        e = np.asarray(verite_cellules(verite_pixels(cas).astype(np.uint8), place["forme"], place["origine"], np.sort(place["cellules"]))).astype(int)
        ok = (e > 0) & (e < 255) & (p >= 0)
        np.add.at(C, (e[ok], p[ok]), 1)
    C = C[C.sum(1) > 0]
    suffixe = v[1:-4] if v.endswith("_j60") else v[1:]
    trame = S / f"finale{suffixe}_j60" / o / v / "trame"
    Mt = R.avec_trame(M, trame, 1) if trame.exists() else M
    juger = lambda g: ari_table(np.stack([C[:, g == i].sum(1) for i in np.unique(g)], 1))
    L = [juger(R.reunir(Mt, k, 0, contact=0.25)) for k in NIVEAUX]
    k0 = R.niveau_relatif(Mt, 0.35, 10, 0.25) if hasattr(R, "niveau_relatif") else 0.0
    w = np.maximum(np.asarray(M["n"], float)[:, None] * M["n"], 1e-9)
    T = np.asarray(Mt["T"], float) / w
    m, pur, n = C.argmax(0), C.max(0) / np.maximum(C.sum(0), 1), C.sum(0)
    i, j = np.triu_indices(len(n), 1)
    k = (n[i] > 0) & (n[j] > 0) & (pur[i] > 0.8) & (pur[j] > 0.8)
    s, y, p = T[i, j][k], m[i][k] == m[j][k], (n[i] * n[j])[k]
    q = np.argsort(s)
    s, y, p = s[q], y[q], p[q]
    aire = float((np.cumsum(p * ~y) * (p * y)).sum() / ((p * y).sum() * (p * ~y).sum()))
    print(f"{v:12s} {o:10s} matières {len(C):2d} pièces {len(n):3d} | pièces {juger(m):.3f} | meilleur niveau {max(L):.3f} à {NIVEAUX[int(np.argmax(L))]:+.2f} | chaîne {juger(R.reunir(Mt, k0, 0, contact=0.25)):.3f} à {k0:+.2f} | aire {aire:.3f}", flush=True)
    return juger(m), max(L), aire


if __name__ == "__main__":
    a = sys.argv[1:]
    for v, o in zip(a[::2], a[1::2]):
        try:
            un(v, o)
        except Exception as x:
            print(v, o, type(x).__name__, str(x)[:200])

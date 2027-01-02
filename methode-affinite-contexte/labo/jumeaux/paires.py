"""Comparer deux réseaux sur les mêmes pièces, couple par couple : bien moins bruité que la note d'une carte, où une seule réunion déplace tout (E274).

    python -m labo.jumeaux.paires <sortie.json> <versions, la première sert de référence> <objets>

Par objet et par version, pour l'avis physique seul puis pour la somme que la chaîne utilise (physique, P9, trame) :
- `aire` : ordre des couples, même matière contre autre
- `perte` : entropie, les deux classes pesant autant, au meilleur décalage de l'objet. Elle juge l'écart entre les deux classes, pas le zéro, que la chaîne choisit à part
Un objet d'une seule matière n'a ni l'une ni l'autre.
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch

from labo import reunir as R
from labo.reel.frontieres import verite_pixels
from labo.visuel import verite_cellules

S = Path.home() / "s"


def lire(v, o):
    """(mesures entre pièces, les mêmes avec la trame, [matières, pièces] la vérité) d'une version lue avec GARDER=1. `v` : nom entier, ex. G_j60, G_A_j60 (copie A), na1_j60."""
    f = [x for x in (S / "cartes" / f"{v}_{o}" / "mesures").glob(f"*/{o}.pt")]
    assert len(f) == 1, (v, o, f)
    M = torch.load(f[0], weights_only=False)
    C = np.zeros((256, len(M["n"])))
    for cas, (p, place) in M["vues"].items():
        e = np.asarray(verite_cellules(verite_pixels(cas).astype(np.uint8), place["forme"], place["origine"], np.sort(place["cellules"]))).astype(int)
        ok = (e > 0) & (e < 255) & (p >= 0)
        np.add.at(C, (e[ok], p[ok]), 1)
    a_part = v[1:-4] if v.startswith("G_") and v.endswith("_j60") else ""  # une copie a son propre dossier de travail
    T = [t for t in ((S / f"finale{a_part}_j60" / o / x / "trame") for x in (v, "G_j60", f"G{a_part}_j60")) if (t / f"{o}.npz").exists()]
    assert T, f"{v} {o} : trame absente, la somme serait fausse"
    return M, R.avec_trame(M, T[0], 1), C[C.sum(1) > 0]


def juger(q, meme, w):
    """Aire et perte pesées."""
    i = np.argsort(q, kind="stable")
    y, p = meme[i], w[i]
    aire = float((np.cumsum(p * ~y) * (p * y)).sum() / ((p * y).sum() * (p * ~y).sum()))
    a, b = np.where(meme, w, 0) / w[meme].sum(), np.where(~meme, w, 0) / w[~meme].sum()
    return aire, min(float((a * np.logaddexp(0, -(q + d)) + b * np.logaddexp(0, q + d)).sum() / 2) for d in np.arange(-8, 8.01, 0.25))


def un(v, o, pieces):
    M, Mt, C = lire(v, o)
    n = np.asarray(M["n"], float)
    if len(C) < 2:
        return None
    if o in pieces:
        assert np.array_equal(pieces[o], n), f"{o} : {v} n'a pas les mêmes pièces"
    pieces[o] = n
    pur, m = C.max(0) / np.maximum(C.sum(0), 1), C.argmax(0)
    i, j = np.triu_indices(len(n), 1)
    k = (pur[i] > 0.8) & (pur[j] > 0.8)
    i, j = i[k], j[k]
    w = np.sqrt(n[i] * n[j])  # ni la plus grosse pièce seule, ni la poussière
    a = np.maximum(n[i] * n[j], 1e-9)
    return {"physique": juger(np.asarray(M["reseaux"][0], float)[i, j] / a, m[i] == m[j], w), "somme": juger(np.asarray(Mt["T"], float)[i, j] / a, m[i] == m[j], w)}


if __name__ == "__main__":
    sortie, V, O = Path(sys.argv[1]), sys.argv[2].split(","), sys.argv[3].split(",")
    pieces, T = {}, {}
    for o in O:
        for v in V:
            try:
                r = un(v, o, pieces)
            except (FileNotFoundError, AssertionError) as x:
                print(o, v, type(x).__name__, str(x)[:200])
                continue
            if r:
                T.setdefault(o, {})[v] = r
        if o in T:
            print(f"{o:18s}" + " | ".join(f"{v} {c} {T[o][v][c][0]:.3f} {T[o][v][c][1]:.3f}" for v in T[o] for c in ("physique", "somme")), flush=True)
    sortie.write_text(json.dumps(T))
    for v in V[1:]:
        for c in ("physique", "somme"):
            D = np.array([[T[o][v][c][x] - T[o][V[0]][c][x] for x in (0, 1)] for o in T if v in T[o] and V[0] in T[o]])
            if len(D) > 1:
                e = D.std(0, ddof=1) / len(D) ** 0.5
                print(f"{v} moins {V[0]}, {c:8s} : aire {D[:, 0].mean():+.4f} ± {e[0]:.4f} ({(D[:, 0] > 0).sum()}/{len(D)} objets), perte {D[:, 1].mean():+.4f} ± {e[1]:.4f} ({(D[:, 1] < 0).sum()}/{len(D)} en mieux)")

"""E204 : une lecture trop grossière pour voir une pièce ne vote pas sur elle.

    python -m labo.finesse substituer <mesures de labo.reunir, toutes les têtes> <les mêmes, têtes au pixel seules> <sortie> --objets a,b
        La correction à ajouter entre deux pièces (`labo.reunir faire --plus <sortie>:1`).

Les têtes à carrés (g1, g2, L12) décrivent la photo par carrés de 16 pixels, une fois l'objet ramené à 1 024 pixels de long. Une bande de cuir plus étroite qu'un carré, entre deux clous dorés, y prend la description des clous : +3,6 de cote avec
eux, quand la tête au pixel dit +0,6 et préfère le reste du cuir (+1,3). Ce n'est pas un avis sur la matière, c'est un flou.

La netteté d'une pièce est la part du carré, centré sur chacune de ses cellules, qui tombe sur elle, en moyenne sur toutes les vues. Au-dessus de `NETTE` les têtes à carrés votent comme avant, sous `FLOUE` elles se taisent, entre les deux leur voix
baisse en proportion. La moins nette des deux pièces décide. Ce qu'elles perdent va aux têtes au pixel, à poids total inchangé. Aucune vérité n'est lue.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

CARRE, LONG = 16, (1024, 1536)  # le carré de DINOv3, et la longueur de l'objet à la lecture (`labo.tete_lampes`, `labo.tete_fine`)
FLOUE, NETTE = 0.5, 0.8


def nettete(vues, combien):
    """Netteté de chaque pièce [combien], NaN pour celles qu'aucune vue ne montre. `vues` : [(pièce de chaque cellule, place)]."""
    from scipy.ndimage import uniform_filter

    S, N = np.zeros((2, combien))
    for piece, place in vues:
        h, w, q = (int(x) for x in place["forme"])
        y, x = np.divmod(np.asarray(place["cellules"], np.int64), w)
        long = q * (max(np.ptp(y), np.ptp(x)) + 1)
        k = max(1.0, CARRE * long / min(max(long, LONG[0]), LONG[1]) / q)  # côté d'un carré, en cellules
        g = np.full((h, w), -1)
        g[y, x] = piece
        for p in np.unique(piece):
            i, j = np.nonzero(g == p)
            b = int(np.ceil(k)) + 1
            ici = (slice(max(0, i.min() - b), i.max() + b + 1), slice(max(0, j.min() - b), j.max() + b + 1))
            u = (g[ici] == p).astype(np.float32)
            bas, haut = (2 * f + 1 for f in (int((k - 1) // 2), int(np.ceil((k - 1) / 2))))  # deux carrés de côté impair qui encadrent le vrai
            part = 0.0 if haut == bas else (k - bas) / (haut - bas)
            m = (1 - part) * uniform_filter(u, bas, mode="constant") + part * uniform_filter(u, haut, mode="constant")
            S[p] += m[u > 0].sum()
            N[p] += len(i)
    return np.where(N > 0, S / np.maximum(N, 1), np.nan)


def silence(n):
    """Part de leur voix que les têtes à carrés perdent entre deux pièces [K, K]. `n` : netteté de chaque pièce."""
    v = 1 - np.clip((np.nan_to_num(n, nan=1.0) - FLOUE) / (NETTE - FLOUE), 0, 1)
    return np.maximum(v[:, None], v)


def un_objet(objet, a):
    import torch

    from labo.trame import empreinte

    M, F = (torch.load(d / f"{objet}.pt", weights_only=False) for d in (a.ordinaires, a.fines))
    n = np.asarray(M["n"], float)
    assert np.array_equal(M["l"], F["l"]) and np.array_equal(n, F["n"]), f"{objet} : les deux lectures n'ont pas les mêmes pièces"
    v = nettete(list(M["vues"].values()), len(n))
    s = silence(v)
    np.savez(a.sortie / f"{objet}.npz", cote=(np.asarray(F["T"]) - np.asarray(M["T"])) / np.maximum(n[:, None] * n, 1e-9), sure=s, pieces=empreinte(np.asarray(M["l"])), bornes=np.array([-20.0, 20.0]), nettete=v)
    ici = n > 0
    return objet, int((v[ici] < FLOUE).sum()), int((v[ici] < NETTE).sum()), int(ici.sum()), float(n[ici][v[ici] < NETTE].sum() / n.sum())


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("commande", choices=("substituer",))
    p.add_argument("ordinaires", type=Path)
    p.add_argument("fines", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets", type=lambda x: x.split(","), required=True)
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args(argv)
    assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
    a.sortie.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.fils) as ex:
        for o, floues, douteuses, toutes, part in ex.map(partial(un_objet, a=a), a.objets):
            print(f"{o:16s} {floues:4d} pièces floues et {douteuses - floues:4d} à demi nettes sur {toutes:4d}, {part:4.0%} de la surface", flush=True)


if __name__ == "__main__":
    principal()

"""Réglages d'un réseau déjà entraîné, en simulation et sur les objets de calibration, jamais sur le banc.

Trois lectures d'une scène sont possibles : les images telles quelles (`brut`), les images repeintes en gris (`gris`, qui
efface toute recoloration), ou la moyenne des affinités des deux (`moyenne`). Le même choix vaut pour toutes les scènes.

Le décalage des log-cotes est le plus petit qui laisse `rock` et les deux sphères de calibration en un seul matériau, et
qui sépare ces deux sphères quand elles sont dans la même scène.
"""

import argparse
import dataclasses
import json
import random
from pathlib import Path

import numpy as np
import torch

from .calibration import echelle_rvb
from .descripteurs import GRIS, depuis_cache
from .entrainement import charger_reseau, options_partition
from .modele import CELLULES_MIN, rasteriser
from .partition import affinites, fiables, partitionner, plongements
from .simulateur import _recolorer, creer_decor, habiller

LECTURES = {"brut": (None,), "gris": (GRIS,), "moyenne": (None, GRIS)}
DECALAGES = (0.5, 1.0, 1.5)


def lire(reseau, lot, regle, essais=8, rasters=None):
    """Plongements de chaque cellule selon la règle de lecture, masque de l'objet, et cellules fiables (option, ou None).

    Les essais sont partagés entre les réseaux et les lectures : le calcul total ne change pas.
    """
    rasters = rasters or [rasteriser(lot, gris) for gris in LECTURES[regle]]
    n, zs = max(1, essais // (len(rasters) * len(reseau))), []
    for r in rasters:
        for membre in reseau:
            zs += plongements(membre, r, n, debut=len(zs), cote=reseau.cote, tous=True)
    return zs, rasters[0].masque, fiables(rasters[0]) if reseau.aretes else None


def _recolorer_lot(lot, alea):
    """Recoloration tirée au hasard, de la famille de `exr_v1`, courbe de luminance comprise."""
    t = {"perm": alea.sample(range(3), 3), "gains": [np.exp(alea.uniform(-0.8, 0.65)) for _ in range(3)],
         "courbe": (alea.uniform(0.35, 0.6), alea.uniform(1.0, 2.5), alea.uniform(1.0, 2.2))}
    k = torch.tensor(echelle_rvb(), dtype=torch.float32, device=lot.Y.device)
    Ya = lot.Ya.clone()
    for v in range(Ya.shape[1]):
        i = torch.nonzero(lot.oka[:, v].any(-1))[:, 0]
        if len(i):
            Ya[i, v] = _recolorer(Ya[i, v] * k, t) / k
    return dataclasses.replace(lot, Y=_recolorer(lot.Y * k, t) / k, Ya=Ya)


@torch.no_grad()
def comparer(reseau, dev, taille=176, n=200, essais=4, depart=5 * 10**6):
    """Scores de chaque règle et de chaque décalage sur `n` scènes simulées.

    Deux contrôles de couleur : les images recolorées à la façon de `exr_v1`, et un vrai nouveau rendu avec d'autres
    peintures, que la règle grise n'efface pas par construction.
    """
    from donnees.evaluation import ari, miou_symetrique

    lignes = []
    for i in range(n):
        v = (8, 8, 1)[i % 3]
        decor = creer_decor(depart + i, dev, taille)
        lot, _, e = habiller(decor, depart + i, v)
        repeint, _, _ = habiller(decor, depart + i, v, palette_autre=i)
        e = torch.where(torch.bincount(e)[e] < CELLULES_MIN, -1, e).cpu().numpy()
        g = e >= 0
        kt = len(np.unique(e[g]))
        for recolore, x in ((None, lot), ("images", _recolorer_lot(lot, random.Random(i))), ("rendu", repeint)):
            for regle in LECTURES:
                zs, masque, fiable = lire(reseau, x, regle, essais)
                pret = affinites(zs, fiable=fiable)
                for d in DECALAGES:
                    p, _ = partitionner(zs, masque, d, pret, fiable, **options_partition(reseau))
                    lignes.append((regle, d, v, i, recolore, kt, ari(p[g], e[g]), miou_symetrique(p[g], e[g]), len(np.unique(p))))
    table = {}
    for regle in LECTURES:
        for d in DECALAGES:
            x = [l for l in lignes if l[0] == regle and l[1] == d]
            a = {(l[3], l[4]): l for l in x}
            multi = [i for (i, r), l in a.items() if not r and l[5] > 1]
            huit = [i for i in multi if a[i, None][2] == 8]
            m = lambda ids, c: round(float(np.mean([a[i, None][c] for i in ids])), 3)
            ecart = lambda r: round(float(np.mean([abs(a[i, r][6] - a[i, None][6]) for i in huit])), 3)
            table[f"{regle}/{d}"] = {
                "ari_v8": m(huit, 6), "msym_v8": m(huit, 7), "ari_v1": m([i for i in multi if i not in huit], 6),
                "k_exact": round(float(np.mean([l[8] == l[5] for (i, r), l in a.items() if not r])), 3),
                "homogene": round(float(np.mean([l[8] == 1 for (i, r), l in a.items() if not r and l[5] == 1])), 3),
                "ecart_recolore": ecart("images"), "ecart_nouveau_rendu": ecart("rendu")}
    return table


CALIBRATION = {"seuls": ("lambertian_d4_p00_v8", "specular_d4_p00_v8", "rock_d8_p00_v8", "rock_d8_p24_v8",
                         "rock_d8_p40_v8", "rock_d8_p60_v8"),
               "paire": ("lambertian_d4_p00_v8", "specular_d4_p00_v8")}


@torch.no_grad()
def caler(reseau, caches, dev, regle, grille=np.arange(0.5, 3.01, 0.25)):
    """Plus petit décalage qui satisfait les objets de calibration présents, ou None."""
    from donnees.evaluation import ari

    from .prediction import predire_paire

    lus = []
    for nom in CALIBRATION["seuls"]:
        if (Path(caches) / f"{nom}.npz").exists():
            zs, masque, fiable = lire(reseau, depuis_cache(Path(caches) / f"{nom}.npz", None, dev), regle)
            lus.append((nom, zs, masque, affinites(zs, fiable=fiable), fiable))
    reseau.regle = regle
    for d in grille:
        k = {n: int(partitionner(zs, m, float(d), pret, f, **options_partition(reseau))[0].max()) + 1 for n, zs, m, pret, f in lus}
        ok = all(v == 1 for v in k.values())
        if ok:
            reseau.decalage = float(d)
            e, o = predire_paire(reseau, [Path(caches) / f"{n}.npz" for n in CALIBRATION["paire"]], dev)
            ok = e.max() == 1 and ari(e, o) >= 0.99  # quelques cellules isolées ne comptent pas
        print(json.dumps({"calage": regle, "decalage": float(d), "valide": bool(ok), "K": k}), flush=True)
        if ok:
            return float(d)
    return None


def note(b):
    """Précision, nombre exact et homogènes, moins les écarts sous changement de couleur."""
    return (b["ari_v8"] + 0.5 * b["ari_v1"] + b["msym_v8"] + b["k_exact"] + 0.5 * b["homogene"]
            - b["ecart_recolore"] - b["ecart_nouveau_rendu"])


def ecrire(chemin, **valeurs):
    etat = torch.load(chemin, map_location="cpu", weights_only=False)
    torch.save({**etat, **valeurs}, chemin)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("poids")
    p.add_argument("--comparer", type=int, default=0, help="nombre de scènes simulées pour comparer les règles")
    p.add_argument("--decalages", type=float, nargs="+", default=list(DECALAGES))
    p.add_argument("--caler", choices=list(LECTURES), help="cale le décalage de cette règle et l'écrit avec les poids")
    p.add_argument("--cote", type=int, help="plus grand côté de grille lu, écrit avec les poids")
    p.add_argument("--decision", choices=["ancienne", "deux_temps"], help="façon de décider, écrite avec les poids")
    p.add_argument("--caches", type=Path, default=Path("runs/caches"))
    a = p.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if a.cote or a.decision:
        ecrire(a.poids, **{k: v for k, v in (("cote", a.cote), ("decision", a.decision)) if v})
    reseau = charger_reseau(a.poids, dev)
    if a.comparer:
        DECALAGES = tuple(a.decalages)
        for k, b in comparer(reseau, dev, n=a.comparer).items():
            print(json.dumps({"reglage": k, "note": round(note(b), 3), **b}), flush=True)
    if a.caler:
        d = caler(reseau, a.caches, dev, a.caler)
        if d is not None:
            ecrire(a.poids, regle=a.caler, decalage=d)
        print("règle", a.caler, "décalage", d)

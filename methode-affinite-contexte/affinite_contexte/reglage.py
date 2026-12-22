"""Réglages faits en simulation sur un réseau déjà entraîné : règle de lecture et décalage des log-cotes.

Trois lectures d'une scène sont possibles : les images telles quelles (`brut`), les images repeintes en gris (`gris`, qui
efface toute recoloration), ou la moyenne des affinités des deux (`moyenne`). Le même choix vaut pour toutes les scènes.
"""

import argparse
import dataclasses
import json
import random

import numpy as np
import torch

from .calibration import echelle_rvb
from .descripteurs import GRIS
from .entrainement import charger_reseau
from .modele import CELLULES_MIN, rasteriser
from .partition import affinites, partitionner, plongements
from .simulateur import _recolorer, creer_decor, habiller

LECTURES = {"brut": (None,), "gris": (GRIS,), "moyenne": (None, GRIS)}
DECALAGES = (0.0, 0.5, 1.0, 1.5, 2.0)


def lire(reseau, lot, regle, essais=8):
    """Plongements de chaque cellule selon la règle de lecture, et masque de l'objet."""
    zs = []
    for gris in LECTURES[regle]:
        r = rasteriser(lot, gris)
        zs += plongements(reseau, r, essais // len(LECTURES[regle]))
    return zs, r.masque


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
                zs, masque = lire(reseau, x, regle, essais)
                pret = affinites(zs, reseau.biais.detach())
                for d in DECALAGES:
                    p, _ = partitionner(zs, reseau.biais.detach(), masque, d, pret)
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


def note(b):
    """Précision, nombre exact et homogènes, moins les écarts sous changement de couleur."""
    return (b["ari_v8"] + 0.5 * b["ari_v1"] + b["msym_v8"] + b["k_exact"] + 0.5 * b["homogene"]
            - b["ecart_recolore"] - b["ecart_nouveau_rendu"])


def regler_fichier(chemin, n=200, regle=None):
    """Écrit dans le fichier de poids la règle et le décalage les mieux notés. `regle` : l'imposer."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    reseau = charger_reseau(chemin, dev)
    table = comparer(reseau, dev, n=n)
    for k, b in table.items():
        print(json.dumps({"reglage": k, "note": round(note(b), 3), **b}), flush=True)
    choix = max((k for k in table if regle in (None, k.split("/")[0])), key=lambda k: note(table[k]))
    r, d = choix.split("/")
    etat = torch.load(chemin, map_location="cpu", weights_only=False)
    torch.save({**etat, "regle": r, "decalage": float(d), "reglages": table}, chemin)
    return choix


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("poids")
    p.add_argument("--scenes", type=int, default=200)
    p.add_argument("--regle", choices=list(LECTURES))
    a = p.parse_args()
    print(regler_fichier(a.poids, a.scenes, a.regle))

"""E070b. Deux estimations supplémentaires de la couleur pour les témoins à K prédit."""
import argparse
from pathlib import Path

import numpy as np
from scipy.cluster.vq import kmeans2
from scipy.spatial import cKDTree

from matseg.echelle import ECHELLE_RVB
from matseg.evaluer_s28 import score
from matseg.explorer_s28 import references
from matseg.mesures import racine
from matseg.noter_s29 import ecrire
from matseg.partition_ouverte import ouvrir
from matseg.stabilite_s29 import PARTAGES, SORTIE as ENTREES, tirages
from matseg.temoins_s29 import GRAINES, NOMS

SORTIE = Path("runs/E070/couleurs")


def estimations(t, ids):
    p = t["points"][ids]
    mediane, moyenne = np.full_like(p, np.nan), np.full_like(p, np.nan)
    for j, i in enumerate(ids):
        a, b = t["debut"][i:i+2]
        ok = t["drapeaux"][a:b] == 0
        if ok.any():
            moyenne[j] = t["rvb"][a:b][ok].mean(0)
        nl = t["l"][a:b] @ t["normales"][i]
        loin = ok & (nl > .25) & (t["nh"][a:b] < np.cos(np.radians(22)))
        if loin.any():
            rvb = t["rvb_E"][a:b][loin]*ECHELLE_RVB
            mediane[j] = np.median(np.pi*rvb/nl[loin, None], 0).clip(0, 1)
    for c in (mediane, moyenne):
        vu = np.isfinite(c).all(1)
        if not vu.any():
            raise ValueError("Aucune mesure")
        c[~vu] = c[vu][cKDTree(p[vu]).query(p[~vu])[1]]
    return {"mediane": mediane, "moyenne": moyenne}


def predire(nom):
    d = racine()/"derived/mesures"/(nom+"_50000")
    t = ouvrir(d)
    t["rvb"] = np.load(d/"rvb.npy", mmap_mode="r")
    out = SORTIE/nom
    out.mkdir(exist_ok=True, parents=True)
    for i in range(3):
        ids = tirages()[1][6000, i]
        couleurs = estimations(t, ids)
        for s in PARTAGES:
            f = out/f"{i}_{s}.npz"
            if f.exists():
                continue
            with np.load(ENTREES/nom/f"6000_{i}_{s}.npz") as a:
                np.testing.assert_array_equal(ids, a["ids"])
                k = len(np.unique(a["e066"]))
            z = {f"{m}_{g}": kmeans2(c.astype(float), k, iter=30, minit="++", seed=g, missing="raise")[1]
                 for m, c in couleurs.items() for g in GRAINES}
            np.savez(f, ids=ids, **z)


def noter(nom):
    d = SORTIE/nom
    p = np.load(racine()/"derived/mesures"/(nom+"_50000")/"points.npy")
    labels = references(nom, p, np.arange(len(p)))
    bilan = {}
    for i in range(3):
        for s in PARTAGES:
            with np.load(d/f"{i}_{s}.npz") as a:
                ids = a["ids"]
                np.testing.assert_array_equal(ids, tirages()[1][6000, i])
                bilan[f"{i}_{s}"] = {obj: {m: score(y[ids], a[m]) for m in a.files if m != "ids"}
                                      for obj, y in labels.items()}
    ecrire(d/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    ap.add_argument("objets", nargs="+", choices=NOMS)
    args = ap.parse_args()
    for nom in args.objets:
        (predire if args.action == "predire" else noter)(nom)

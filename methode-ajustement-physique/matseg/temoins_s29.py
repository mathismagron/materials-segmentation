"""E070. Témoins conditionnels à K prédit et permutations avant confirmation."""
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
from matseg.stabilite_s29 import PARTAGES, SORTIE as ENTREES, calcul, tirages
from matseg.temoins_s28 import NOMS, permutation

SORTIE = Path("runs/E070")
GRAINES = range(7001, 7006)


def couleur(t, ids):
    debut = t["debut"]
    lignes = np.concatenate([np.arange(debut[i], debut[i+1]) for i in ids])
    points = t["points"][ids]
    obs = t["obs_point"][lignes]
    loc = np.searchsorted(ids, obs)
    nl = np.einsum("ijk,ik->ij", t["l"][lignes], t["normales"][obs])
    m = t["rvb_E"][lignes]
    ok = (nl > .25) & (t["nh"][lignes] < np.cos(np.radians(22))) & (t["drapeaux"][lignes] == 0)
    poids = np.bincount(loc, (nl**2*ok).sum(1), len(ids))
    numer = np.einsum("ij,ijk->ik", nl*ok, m)
    valeurs = np.stack([np.bincount(loc, x, len(ids)) for x in numer.T], axis=1)
    rvb = np.pi*ECHELLE_RVB*valeurs/np.maximum(poids[:, None], 1e-10)
    vu = poids > 0
    if not vu.any():
        raise ValueError("Aucune mesure hors reflet")
    rvb[~vu] = rvb[vu][cKDTree(points[vu]).query(points[~vu])[1]]
    return rvb, vu


def produire(nom):
    d = ENTREES/nom
    out = SORTIE/nom
    out.mkdir(exist_ok=True, parents=True)
    t = ouvrir(racine()/"derived/mesures"/(nom+"_50000"))
    lots = tirages()[1]
    couleurs = [couleur(t, lots[6000, i]) for i in range(3)]
    for s in PARTAGES:
        with np.load(d/f"entrees_{s}.npz") as archive:
            x = dict(archive)
        for i, (rvb, vu) in enumerate(couleurs):
            f = out/f"{i}_{s}.npz"
            if f.exists():
                continue
            with np.load(d/f"6000_{i}_{s}.npz") as a:
                ids, pics, original = a["ids"], a["pics"], a["e066"]
            np.testing.assert_array_equal(lots[6000, i], ids)
            j = np.searchsorted(x["ids"], ids)
            np.testing.assert_array_equal(x["ids"][j], ids)
            p, n = x["points"][j], x["normales"][j]
            np.testing.assert_array_equal(t["points"][ids], p)
            nb, z = x["comptes"][:, j], x["signatures"][:, j]
            k = len(np.unique(original))
            lignes = dict(e066=original, unique=np.zeros(len(ids), int))
            for g in GRAINES:
                for m, matrice in (("position", p), ("normale", n), ("couleur", rvb)):
                    lignes[f"{m}_{g}"] = kmeans2(matrice.astype(float), k, iter=30, minit="++",
                                                  seed=g, missing="raise")[1]
                ind = permutation(nb, g)
                r = dict(points=p, normales=n, signatures=z[:, ind], comptes=nb)
                partition, _ = calcul(r, pics)
                for m in ("e065", "e066"):
                    lignes[f"permutation{m}_{g}"] = partition[m]
            np.savez(f, ids=ids, points=p, vu=vu, **lignes)
            print(f, flush=True)


def noter(nom):
    d = SORTIE/nom
    p = np.load(racine()/"derived/mesures"/(nom+"_50000")/"points.npy")
    labels = references(nom, p, np.arange(len(p)))
    bilan = {}
    for i in range(3):
        for s in PARTAGES:
            with np.load(d/f"{i}_{s}.npz") as a:
                ids = a["ids"]
                np.testing.assert_array_equal(a["points"], p[ids])
                lignes = {m: a[m] for m in a.files if m not in ("ids", "points", "vu")}
                bilan[f"{i}_{s}"] = dict(mesures=int(a["vu"].sum()), notes={
                    obj: {m: score(y[ids], z) for m, z in lignes.items()} for obj, y in labels.items()})
    ecrire(d/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    ap.add_argument("objets", nargs="+", choices=NOMS)
    args = ap.parse_args()
    for nom in args.objets:
        (produire if args.action == "predire" else noter)(nom)

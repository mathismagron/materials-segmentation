"""Cohérence entre vues, sans aucune annotation : les cartes d'un même objet lues depuis plusieurs poses disent-elles la même chose des mêmes points ?

python -m labo.accord preparer <sortie> <rasters de labo.refs>... : garde le point et la normale de chaque cellule
python -m labo.accord noter <points> <lecture>[@décalage]... [--objets a,b] : ARI moyen entre deux poses, sur les points que les deux voient

Une carte d'une seule matière est d'accord avec elle-même : lire toujours K à côté. Une erreur répétée à chaque pose a aussi un bon accord."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


def accord(P, N, e, pas):
    """ARI de chaque couple de poses sur leurs cellules communes, pesé par leur nombre."""
    from donnees.evaluation import ari

    arbres, s, w = [cKDTree(p) for p in P], [], []
    for a in range(len(P)):
        for b in range(len(P)):
            if a == b:
                continue
            d, i = arbres[b].query(P[a][::7], workers=-1)
            ok = (d < 2 * pas[b]) & ((N[a][::7] * N[b][i]).sum(1) > 0.8)
            if ok.sum() < 200:
                continue
            x, y = e[a][::7][ok], e[b][i[ok]]
            s.append(1.0 if x.max() == x.min() and y.max() == y.min() else float(ari(x, y)))
            w.append(ok.sum())
    return float(np.average(s, weights=w)) if s else float("nan")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["preparer", "noter"])
    p.add_argument("points", type=Path)
    p.add_argument("dossiers", nargs="+")
    p.add_argument("--objets")
    a = p.parse_args()
    if a.mode == "preparer":
        import torch

        a.points.mkdir(parents=True, exist_ok=True)
        for d in a.dossiers:
            for f in sorted(Path(d).glob("*__0.pt")):
                x = torch.load(f, weights_only=False)
                np.savez_compressed(a.points / f"{f.stem[:-3]}.npz", P=x["P"].numpy(), N=x["N"].numpy())
    else:
        from labo.commun import RUNS

        for d in a.dossiers:
            nom, _, dec = d.partition("@")
            par = {}
            for f in sorted((RUNS / nom).glob("*_p*_v8.npz")):
                o = f.stem.rsplit("_", 3)[0]
                if (a.points / f.name).exists() and (not a.objets or any(o.startswith(x) for x in a.objets.split(","))):
                    par.setdefault(o, []).append(f)
            ligne = []
            for o, fs in par.items():
                if len(fs) < 3:
                    continue
                P, N, e = [], [], []
                for f in fs:
                    with np.load(a.points / f.name) as z:
                        P.append(z["P"].astype(np.float32)), N.append(z["N"].astype(np.float32))
                    with np.load(f) as z:
                        e.append(z["tous"][list(z["decalages"]).index(float(dec))] if dec else z["e"])
                pas = [np.median(cKDTree(x).query(x[:: max(1, len(x) // 2000)], k=2)[0][:, 1]) for x in P]
                ligne.append(f"{o} {accord(P, N, e, pas):.2f} (K {np.mean([len(np.unique(x)) for x in e]):.1f})")
            print(f"{d:18s}", " | ".join(ligne), flush=True)

"""E064b. Concentration des signatures à l'intérieur des modes et accord des vues."""
import argparse
import json
from pathlib import Path

import numpy as np

from matseg.ajustement import ari
from matseg.modes_couverts import E061, predire
from matseg.partition_ouverte import appuis, unitaire
from matseg.vues_s28 import OBJETS, SORTIE


def mesurer(r, labels):
    z = r["signatures"]
    m = np.stack([appuis(nb)[1] for nb in r["comptes"]])
    ok = m[0]
    commun = m.all(0)
    if not ok.any():
        return dict(cohesion=0., accord=None, commun=0)
    indices = np.unique(labels[ok])
    centres = unitaire(np.stack([z[0, ok & (labels == i)].mean(0) for i in indices]))
    groupe = np.searchsorted(indices, labels[ok])
    similitude = (z[0, ok]*centres[groupe]).sum(1)
    accord = None
    if commun.sum() >= 2 and len(centres) > 1:
        a, b = (z[1:, commun] @ centres.T).argmax(-1)
        accord = ari(a, b)
    return dict(cohesion=float(similitude.mean()), commun=int(commun.sum()), accord=accord,
                quantile=float(np.quantile(similitude, .25)),
                effectifs=np.bincount(groupe).tolist(), k=int(len(np.unique(labels))))


def base(r):
    return predire(r["points"], r["normales"], r["signatures"][0], r["comptes"][0], **E061)


def noms(serie):
    from matseg.couverture_ouverte import scenes
    from matseg.acquisitions_s27 import DEVELOPPEMENT, PEINTURES
    if serie == "banc":
        return scenes()
    if serie == "couleur":
        return [f"{o}-{s}-{p}" for o, s in DEVELOPPEMENT for p in PEINTURES]
    if serie == "densite":
        return ("moka_pot_d8", "sneakers_d4")
    if serie in ("developpement", "reserve"):
        return OBJETS
    raise ValueError(serie)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("serie", choices=("developpement", "banc", "couleur"))
    serie = ap.parse_args().serie
    bilan = {}
    for nom in noms(serie):
        with np.load(SORTIE/serie/f"{nom}.npz") as f:
            r = dict(f)
        bilan[nom] = mesurer(r, base(r))
        print(nom, bilan[nom], flush=True)
    (Path("runs/E064")/f"cohesion_{serie}.json").write_text(json.dumps(bilan, indent=2, allow_nan=False))

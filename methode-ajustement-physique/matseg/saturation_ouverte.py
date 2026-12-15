"""E059c. Première bande avant et après exclusion des mesures saturées du banc."""
import argparse
import json

import numpy as np
import torch

from matseg.couverture_ouverte import ARCHIVES, SORTIE
from matseg.materiaux_continus import BORNES
from matseg.mesures import SATURE, racine
from matseg.partition_ouverte import ouvrir, partition

DOSSIER = SORTIE/"saturation"


def masques(nl, nv, nh, drapeaux):
    """Il faut cinq autres mesures valides si l'observation d'intérêt est saturée."""
    angle = (nl > .25) & (nv > .25)
    valides = angle & (drapeaux == 0)
    pose = valides.sum(-1, keepdim=True) >= 5
    proche = torch.rad2deg(nh.clamp(-1, 1).acos()) <= BORNES[0]
    return (proche & pose & valides).any(-1), (proche & pose & angle & (drapeaux == SATURE)).any(-1)


def candidats(t):
    n = len(t["points"])
    admissible, sature = np.zeros(n, bool), np.zeros(n, bool)
    for i in range(0, len(t["obs_point"]), 4096):
        sl = slice(i, i+4096)
        indices = t["obs_point"][sl]
        normale = torch.tensor(t["normales"][indices], dtype=torch.float32)
        nl = (torch.tensor(t["l"][sl], dtype=torch.float32)*normale[:, None]).sum(-1)
        nh = torch.tensor(t["nh"][sl], dtype=torch.float32)
        nv = 2*nh*torch.deg2rad(torch.tensor(t["angle_lh"][sl], dtype=torch.float32)).cos()-nl
        a, b = masques(nl, nv, nh, torch.tensor(t["drapeaux"][sl]))
        admissible[indices[a.numpy()]] = True
        sature[indices[b.numpy()]] = True
    return admissible, sature


def predire():
    DOSSIER.mkdir(exist_ok=False)
    for nom in sorted((SORTIE/"premiere").glob("s*.npz")):
        table = ouvrir(racine()/"derived/mesures/synthetic-cluster"/nom.stem)
        fichier = ARCHIVES/"medium"/nom.stem/"partition.npz"
        if not fichier.is_file():
            fichier = SORTIE/"complement"/nom.stem/"partition.npz"
        with np.load(fichier) as r:
            ids = r["ids"]
            np.testing.assert_array_equal(table["points"][ids], r["points"])
            a, b = candidats(table)
            np.testing.assert_array_equal(a[ids], r["comptes"][:, 0] > 0)
            ajout = b[ids] & ~a[ids] & r["expose"]
            labels = partition(r["points"], r["normales"], r["signatures"], r["comptes"],
                               candidats=a[ids] | ajout)[0]
            np.savez_compressed(DOSSIER/nom.name, ids=ids, points=r["points"], labels=labels,
                                appui=r["expose"], initial=a[ids], ajout=ajout)


def noter():
    from matseg.noter_ouverte import mesurer, reference_banc

    bilan = {}
    for nom in sorted(DOSSIER.glob("s*.npz")):
        with np.load(nom) as r:
            y = reference_banc(nom.stem, r["ids"], r["points"])
            effectifs = {k: np.bincount(y[r[k]], minlength=int(y.max())+1).tolist()
                         for k in ("appui", "initial", "ajout")}
            bilan[nom.stem] = dict(**mesurer(y, r["labels"]), **effectifs)
            print(nom.stem, bilan[nom.stem])
    (DOSSIER/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    torch.set_num_threads(2)
    if ap.parse_args().action == "predire":
        predire()
    else:
        noter()

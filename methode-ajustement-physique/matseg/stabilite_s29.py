"""E068. Croiser tirages et partages de poses sans lire les annotations."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.confirmation import confirmer
from matseg.mesures import racine
from matseg.partition_ouverte import ouvrir
from matseg.selection_s28 import alternatives
from matseg.vues_s28 import extraire, moities, pics

SORTIE = Path("runs/E068")
OBJETS = ("moka_pot_d8", "sneakers_d4", "rock_d8", "lego_d8")
TAILLES = (6000, 20000)
PARTAGES = (6801, 6802, 6803)


def tirages():
    x = np.random.default_rng(6800).permutation(50000)
    noyau = np.sort(x[:2000])
    lots = {}
    for i, bloc in enumerate(x[8000:44000].reshape(3, 12000)):
        lots[6000, i] = np.sort(np.r_[noyau, bloc[:4000]])
        lots[20000, i] = np.sort(np.r_[x[:8000], bloc])
    return noyau, lots


def restreindre(t, ids, poses):
    debut = t["debut"]
    lignes = np.concatenate([np.arange(debut[i], debut[i+1]) for i in ids])
    lignes = lignes[np.isin(t["obs_pose"][lignes], poses)]
    local = np.searchsorted(ids, t["obs_point"][lignes])
    np.testing.assert_array_equal(ids[local], t["obs_point"][lignes])
    resultat = {k: v[lignes] for k, v in t.items() if k not in ("debut", "points", "normales", "obs_point")}
    return dict(resultat, obs_point=local, points=t["points"][ids], normales=t["normales"][ids],
                debut=np.r_[0, np.cumsum(np.bincount(local, minlength=len(ids)))])


def calcul(r, physique, toutes=False):
    np.testing.assert_array_equal(r["comptes"][0], r["comptes"][1:].sum(0))
    z, info = alternatives(r, toutes=toutes)
    z["pics"] = physique
    z["e066"] = confirmer(z["e065"], info["choix"], physique)
    votes = np.zeros((z["e065"].max()+1, physique.max()+1), int)
    np.add.at(votes, (z["e065"], physique), 1)
    info.update(votes=votes.tolist(), fusion=len(np.unique(z["e066"])) < len(votes),
                k={m: len(np.unique(v)) for m, v in z.items()})
    return z, info


def sauver(f, r, physique):
    z, info = calcul(r, physique)
    np.savez(f, ids=r["ids"], poses_a=r["poses_a"], poses_b=r["poses_b"], **z)
    f.with_suffix(".json").write_text(json.dumps(info, allow_nan=False, indent=2))
    print(f, info["choix"], info["k"], flush=True)


def extractions(t, lots, dossier, net):
    union = np.unique(np.concatenate(list(lots.values())))
    for graine in PARTAGES:
        chemin = dossier/f"entrees_{graine}.npz"
        if not chemin.exists():
            r = extraire(t, union, net, graine)
            np.savez(chemin, **r)
        with np.load(chemin) as donnees:
            x = dict(donnees)
        np.testing.assert_array_equal(x["ids"], union)
        for (n, i), ids in lots.items():
            f = dossier/f"{n}_{i}_{graine}.npz"
            if f.with_suffix(".json").exists():
                continue
            cache = dossier/f"pics_{n}_{i}.npy"
            if not cache.exists():
                np.save(cache, pics(t, ids))
            j = np.searchsorted(union, ids)
            r = {k: x[k][j] for k in ("points", "normales", "ids")}
            r.update({k: x[k][:, j] for k in ("signatures", "comptes")})
            r.update(poses_a=x["poses_a"], poses_b=x["poses_b"])
            sauver(f, r, np.load(cache))
    ids = lots[6000, 0]
    for j, poses in enumerate(moities(t["obs_pose"], PARTAGES[0])):
        f = dossier/f"demi_{j}.npz"
        if not f.with_suffix(".json").exists():
            demi = restreindre(t, ids, poses)
            index = np.arange(len(ids))
            r = extraire(demi, index, net, 6810+j)
            r["ids"] = ids
            sauver(f, r, pics(demi, index))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objets", nargs="+", choices=OBJETS)
    args = ap.parse_args()
    torch.set_num_threads(5)
    net = charger(POIDS)
    for nom in args.objets:
        dossier = SORTIE/nom
        dossier.mkdir(exist_ok=True, parents=True)
        table = ouvrir(racine()/"derived/mesures"/(nom+"_50000"))
        assert len(table["points"]) == 50000 and len(np.unique(table["obs_pose"])) == 84
        extractions(table, tirages()[1], dossier, net)

"""E075. Séparer les secteurs ou les répartir dans les deux moitiés."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.ajustement import ari
from matseg.apprendre import charger
from matseg.courbes_s29 import FORMES, PEINTURES, disposition, forme, geometrie, rendre_alpha
from matseg.noter_s29 import METHODES, condition, ecrire
from matseg.partition_ouverte import appuis
from matseg.stabilite_s29 import calcul
from matseg.vues_s28 import extraire, pics

SORTIE = Path("runs/E075")
PARTAGES = {"alternance": (np.arange(0, 24, 2), np.arange(1, 24, 2)),
            "secteurs": (np.arange(12), np.arange(12, 24))}
SCENES = ("uniforme", "x", "y")


def secteurs():
    az = np.radians(np.linspace(-25, 25, 12))
    return disposition(np.r_[az, az+np.pi], np.full(24, np.sin(np.radians(38))))


def cible(p, scene):
    if scene == "uniforme":
        return np.zeros(len(p), int)
    return (p[:, ("x", "y").index(scene)] > 0).astype(int)


def produire(nom, net):
    geo = geometrie(FORMES[nom], "large", graine=7501, camera_led=secteurs())
    p = geo[0]["points"]
    ids = np.arange(len(p))
    for scene in SCENES:
        alpha = np.array([.08, .34])[cible(p, scene)]
        d = SORTIE/nom/scene
        d.mkdir(exist_ok=True, parents=True)
        for v in PEINTURES:
            f = d/f"{v}.npz"
            if f.exists():
                continue
            t = rendre_alpha(geo, alpha, "large", v, 7502)
            physique = pics(t, ids)
            lignes = {}
            for partage, poses in PARTAGES.items():
                r = extraire(t, ids, net, 0, partage=poses)
                if partage == "alternance":
                    complet = r["signatures"][0]
                else:
                    np.testing.assert_array_equal(complet, r["signatures"][0])
                z, info = calcul(r, physique)
                lignes[partage+"_info"] = json.dumps(info, allow_nan=False)
                lignes[partage+"_appuis"] = np.stack([appuis(nb)[1] for nb in r["comptes"]])
                for m in METHODES:
                    lignes[partage+"_"+m] = z[m]
                print(nom, scene, v, partage, info["choix"], info["k"]["e066"], flush=True)
            np.testing.assert_array_equal(lignes["alternance_e061"], lignes["secteurs_e061"])
            np.savez(f, points=p, **lignes)


def noter():
    bilan = {}
    for nom, c in FORMES.items():
        p = forme(c, graine=7501)[0]
        for scene in SCENES:
            d = SORTIE/nom/scene
            y = cible(p, scene)
            obs = {}
            for v in PEINTURES:
                with np.load(d/f"{v}.npz") as r:
                    np.testing.assert_array_equal(p, r["points"])
                    obs[v] = dict(r)
            res = {}
            for partage in PARTAGES:
                prefixe = partage+"_"
                res[partage] = dict(
                    methodes={m: condition(y, {v: x[prefixe+m] for v, x in obs.items()}) for m in METHODES},
                    info={v: json.loads(str(x[prefixe+"info"])) for v, x in obs.items()},
                    appuis={v: [x[prefixe+"appuis"][:, y == k].sum(1).tolist() for k in np.unique(y)]
                            for v, x in obs.items()})
            res["accord"] = {m: {v: ari(x["alternance_"+m], x["secteurs_"+m])
                                 for v, x in obs.items()} for m in METHODES}
            bilan[f"{nom}/{scene}"] = res
    ecrire(SORTIE/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    args = ap.parse_args()
    torch.set_num_threads(4)
    if args.action == "predire":
        net = charger(POIDS)
        for nom in FORMES:
            produire(nom, net)
    else:
        noter()

"""E073b. Recherche de petits modes et vérification sur deux moitiés de poses."""
import argparse
import json

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.courbes_s29 import FORMES, PEINTURES, R, forme, geometrie, rendre_alpha
from matseg.inclusions_s29 import ALPHAS, N, SORTIE, assembler, scenes
from matseg.modes_couverts import E061, predire
from matseg.noter_s29 import condition, ecrire
from matseg.partition_ouverte import appuis
from matseg.selection_s28 import separation
from matseg.vues_s28 import extraire

LOTS = {"large": 7301, "restreint": 7311}
METHODES = ("e061", "plancher", "verifie")


def comparer(r):
    info, z = {}, {}
    for nom, fraction in (("e061", .015), ("plancher", 0.)):
        info[nom] = {}
        z[nom] = predire(r["points"], r["normales"], r["signatures"][0], r["comptes"][0],
                         **E061, fraction=fraction, diagnostic=info[nom])
    cos = separation(r, z["plancher"])
    accepte = cos is not None and cos < .72
    z["verifie"] = z["plancher"] if accepte else z["e061"]
    return z, dict(info, cos=cos, accepte=accepte)


def produire(nom, cas, net):
    c = FORMES[nom]
    g = LOTS[cas]
    geo = geometrie(c, cas, N, g)
    p = geo[0]["points"]
    alpha = {m: np.full(N, a) for m, a in ALPHAS.items()}
    alpha["gradient"] = .08+.26*(p[:, 0]+R)/(2*R)
    for v in PEINTURES:
        dossier = SORTIE/"modes"/cas/nom/v
        dossier.mkdir(exist_ok=True, parents=True)
        tables = {}
        for cle, a in alpha.items():
            t = rendre_alpha(geo, a, cas, v, g+1)
            tables[cle] = t, extraire(t, np.arange(N), net, g+3)
        for cle, y, fond, inclusion in scenes(p, c):
            _, r = assembler(y, tables[fond], tables[inclusion])
            z, info = comparer(r)
            if cas == "large":
                with np.load(SORTIE/nom/v/f"{cle}.npz") as ancien:
                    np.testing.assert_array_equal(p, ancien["points"])
                    np.testing.assert_array_equal(z["e061"], ancien["e061"])
            soutien = np.stack([appuis(nb)[1] for nb in r["comptes"]])
            np.savez(dossier/f"{cle}.npz", points=p, info=json.dumps(info, allow_nan=False),
                     appui=soutien, **z)
        print(nom, cas, v, flush=True)


def noter(nom, cas):
    p = forme(FORMES[nom], N, LOTS[cas])[0]
    dossier = SORTIE/"modes"/cas/nom
    bilan = {}
    for cle, y, _, _ in scenes(p, FORMES[nom]):
        obs, infos = {}, {}
        for v in PEINTURES:
            with np.load(dossier/v/f"{cle}.npz") as r:
                np.testing.assert_array_equal(r["points"], p)
                obs[v] = {m: r[m] for m in METHODES}
                infos[v] = dict(json.loads(str(r["info"])),
                                appuis=r["appui"][:, y == 1].sum(1).tolist())
        resultats = {}
        for m in METHODES:
            b = condition(y, {v: x[m] for v, x in obs.items()})
            if y.any():
                b["iou_min"] = min(note["iou"][1] for note in b["notes"].values())
                b["reussi"] = b["reussi"] and b["iou_min"] >= .50
            resultats[m] = b
        bilan[cle] = dict(methodes=resultats, info=infos)
    ecrire(dossier/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    args = ap.parse_args()
    torch.set_num_threads(4)
    if args.action == "predire":
        net = charger(POIDS)
    for cas in LOTS:
        for nom in FORMES:
            if args.action == "predire":
                produire(nom, cas, net)
            else:
                noter(nom, cas)

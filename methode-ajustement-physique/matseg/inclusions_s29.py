"""E073. Petites inclusions, contrôles uniformes et rugosité continue."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.courbes_s29 import FORMES, PEINTURES, R, forme, geometrie, rendre_alpha
from matseg.noter_s29 import condition, ecrire, METHODES
from matseg.partition_ouverte import appuis
from matseg.stabilite_s29 import calcul
from matseg.vues_s28 import extraire, pics

SORTIE = Path("runs/E073")
N = 3000
ALPHAS = {"brillant": .08, "mat": .34}
TAILLES = (9, 30, 90, 300)


def scenes(p, c):
    centre = np.array([6., -9., 36*c[0]+81*c[1]])
    rang = np.argsort(np.linalg.norm(p-centre, axis=1))
    for nom in (*ALPHAS, "gradient"):
        yield nom, np.zeros(len(p), int), nom, nom
    for inclusion, fond in (("mat", "brillant"), ("brillant", "mat")):
        for taille in TAILLES:
            y = np.zeros(len(p), int)
            y[rang[:taille]] = 1
            yield f"{inclusion}_{taille}", y, fond, inclusion


def assembler(y, fond, inclusion):
    """Les profils sont calculés point par point avant tout échange spatial."""
    t, r = fond
    u, s = inclusion
    if t is u:
        return t, r
    np.testing.assert_array_equal(t["obs_point"], u["obs_point"])
    masque = y[t["obs_point"]].astype(bool)
    colonnes = {}
    for cle in ("drapeaux", "rvb_E"):
        colonnes[cle] = t[cle].copy()
        colonnes[cle][masque] = u[cle][masque]
    profils = {cle: np.where(y[None, :, None], s[cle], r[cle])
               for cle in ("signatures", "comptes", "variation")}
    return dict(t, **colonnes), dict(r, **profils)


def produire(nom, net):
    c = FORMES[nom]
    geo = geometrie(c, "large", N, 7301)
    p = geo[0]["points"]
    ids = np.arange(N)
    alpha = {m: np.full(N, a) for m, a in ALPHAS.items()}
    alpha["gradient"] = .08+.26*(p[:, 0]+R)/(2*R)
    for v in PEINTURES:
        dossier = SORTIE/nom/v
        dossier.mkdir(exist_ok=True, parents=True)
        tables = {}
        for cle, a in alpha.items():
            t = rendre_alpha(geo, a, "large", v, 7302)
            tables[cle] = t, extraire(t, ids, net, 7304)
        for cle, y, fond, inclusion in scenes(p, c):
            f = dossier/f"{cle}.npz"
            if f.exists():
                continue
            t, r = assembler(y, tables[fond], tables[inclusion])
            z, info = calcul(r, pics(t, ids))
            np.savez(f, points=p, info=json.dumps(info, allow_nan=False),
                     appui=appuis(r["comptes"][0])[1], **z)
            print(nom, v, cle, info["choix"], info["k"]["e066"], flush=True)


def noter(nom):
    c = FORMES[nom]
    p = forme(c, N, 7301)[0]
    bilan = {}
    for cle, y, _, _ in scenes(p, c):
        donnees, info, soutien = {}, {}, {}
        for v in PEINTURES:
            with np.load(SORTIE/nom/v/f"{cle}.npz") as r:
                np.testing.assert_array_equal(r["points"], p)
                donnees[v] = {m: r[m] for m in METHODES}
                info[v] = json.loads(str(r["info"]))
                a = r["appui"]
                soutien[v] = dict(total=int(a.sum()), inclusion=int(a[y == 1].sum()),
                                  minimum_mode=max(4, int(np.ceil(.015*min(4000, int(a.sum()))))))
        notes = {}
        for m in METHODES:
            b = condition(y, {v: z[m] for v, z in donnees.items()})
            if y.any():
                b["iou_min"] = min(note["iou"][1] for note in b["notes"].values())
                b["reussi"] = b["reussi"] and b["iou_min"] >= .50
            notes[m] = b
        bilan[cle] = dict(methodes=notes, info=info, appuis=soutien)
    ecrire(SORTIE/f"{nom}.json", bilan)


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
        for nom in FORMES:
            noter(nom)

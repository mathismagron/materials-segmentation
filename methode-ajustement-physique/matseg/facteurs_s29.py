"""E075b. Huit interventions appariées, mêmes points, poses et éclairages."""
import argparse
from itertools import product
import json

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.ajustement import ari
from matseg.apprendre import charger
from matseg.courbes_s29 import FORMES, forme, geometrie, rendre_alpha
from matseg.evaluer_s28 import score
from matseg.noter_s29 import METHODES, ecrire
from matseg.secteurs_s29 import PARTAGES, SORTIE, cible, secteurs
from matseg.stabilite_s29 import calcul
from matseg.vues_s28 import extraire, pics

DOSSIER = SORTIE/"facteurs"
PAIRE = ("A", "gris")


def produire(nom, net):
    for normale in (0, 1):
        cas = "normale" if normale else "ideal"
        geo = geometrie(FORMES[nom], cas, graine=7501, camera_led=secteurs())
        p = geo[0]["points"]
        ids = np.arange(len(p))
        alpha = np.array([.08, .34])[cible(p, "x")]
        for bruit, plafond in product((0, 1), repeat=2):
            cle = f"{normale}{bruit}{plafond}"
            d = DOSSIER/nom/cle
            d.mkdir(exist_ok=True, parents=True)
            for v in PAIRE:
                f = d/f"{v}.npz"
                if f.exists():
                    continue
                t = rendre_alpha(geo, alpha, cas, v, 7502,
                                 capteur=(bruit, .65 if plafond else np.inf))
                r = extraire(t, ids, net, 0, partage=PARTAGES["secteurs"])
                z, info = calcul(r, pics(t, ids))
                if cle == "111":
                    with np.load(SORTIE/nom/"x"/f"{v}.npz") as a:
                        for m in METHODES:
                            np.testing.assert_array_equal(a["secteurs_"+m], z[m])
                np.savez(f, points=p, info=json.dumps(info, allow_nan=False),
                         masque=np.packbits(t["drapeaux"] != 0), signatures=r["signatures"], **z)
                print(nom, cle, v, flush=True)


def noter():
    bilan = {}
    for nom, c in FORMES.items():
        p = forme(c, graine=7501)[0]
        y = cible(p, "x")
        for bits in product("01", repeat=3):
            cle = "".join(bits)
            obs = {}
            for v in PAIRE:
                with np.load(DOSSIER/nom/cle/f"{v}.npz") as r:
                    np.testing.assert_array_equal(p, r["points"])
                    obs[v] = dict(r)
            a, b = [obs[v] for v in PAIRE]
            dist = .5*np.square(a["signatures"].astype(float)-b["signatures"]).sum(-1)
            bilan[f"{nom}/{cle}"] = dict(
                notes={m: {v: score(y, x[m]) for v, x in obs.items()} for m in METHODES},
                info={v: json.loads(str(x["info"])) for v, x in obs.items()},
                accords={m: ari(a[m], b[m]) for m in METHODES},
                masques=int(np.unpackbits(a["masque"] ^ b["masque"]).sum()),
                distance=dist.mean(1).tolist())
    ecrire(DOSSIER/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    args = ap.parse_args()
    torch.set_num_threads(3)
    if args.action == "predire":
        net = charger(POIDS)
        for nom in FORMES:
            produire(nom, net)
    else:
        noter()

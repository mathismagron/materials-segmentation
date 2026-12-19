"""E061d. Sélection sur les seuls contrôles de développement, avant la réserve."""
import json
from pathlib import Path

import numpy as np

from matseg.acquisitions_s27 import DEVELOPPEMENT
from matseg.couverture_ouverte import scenes


def resumer(bilan, methode):
    essais = [bilan[f"{objet}/{scene}"][methode] for objet, scene in DEVELOPPEMENT]
    banc = [bilan[f"{s}/banc"][methode] for s in scenes()]
    multiples = [x for x in banc if x["cible"] > 1]
    return dict(reussis=sum(x["reussi"] for x in essais),
                comptes=sum(x["k"] == x["cible"] for x in banc),
                miou=float(np.mean([x["miou"] for x in banc])),
                ari=float(np.mean([x["ari"] for x in banc])),
                multiples=float(np.mean([x["miou"] for x in multiples])))


def selection():
    resultats = {}
    for serie in ("propagation", "surface", "stabilite"):
        dossier = Path("runs/E061")/serie/"developpement"
        bilan = json.loads((dossier/"bilan.json").read_text(encoding="utf-8"))
        for methode in next(iter(bilan.values())):
            ligne = resumer(bilan, methode)
            if methode in resultats and ligne != resultats[methode]:
                raise ValueError(f"{methode} : résultats différents selon la série")
            resultats[methode] = ligne
    admissibles = [k for k, v in resultats.items() if v["reussis"] == len(DEVELOPPEMENT)]
    return max(admissibles, key=lambda k: resultats[k]["multiples"]), resultats


if __name__ == "__main__":
    choix, resultats = selection()
    for nom, ligne in resultats.items():
        print(f"{nom:25} {ligne['reussis']}/4   {ligne['comptes']}/12   "
              f"mIoU {ligne['miou']:.4f}   ARI {ligne['ari']:.4f}   multiples {ligne['multiples']:.4f}")
    print("Choix de développement", choix)

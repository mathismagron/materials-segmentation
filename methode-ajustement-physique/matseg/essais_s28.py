"""Développement sur les quatre tables réelles E063. Prédiction et notation séparées."""
import argparse
import json
from pathlib import Path

import numpy as np

from matseg.vues_s28 import OBJETS, SORTIE


def produire(dossier, variantes):
    dossier.mkdir(parents=True, exist_ok=False)
    for nom in OBJETS:
        with np.load(SORTIE/"developpement"/(nom+".npz")) as f:
            r = dict(f)
        sorties, details = {}, {}
        for cle, (z, infos) in variantes(r):
            sorties[cle], details[cle] = z, infos
        np.savez_compressed(dossier/(nom+".npz"), points=r["points"], ids=r["ids"], **sorties)
        (dossier/(nom+".json")).write_text(json.dumps(details, indent=2, allow_nan=False))
        print(nom, flush=True)


def noter(dossier):
    from matseg.noter_ouverte import mesurer
    from matseg.explorer_s28 import references
    bilan = {}
    for nom in OBJETS:
        with np.load(dossier/(nom+".npz")) as f:
            for objet, y in references(nom, f["points"], f["ids"]).items():
                bilan[objet] = {k: mesurer(y, f[k]) for k in f.files if k not in ("points", "ids")}
    (dossier/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False))
    for k in bilan["moka"]:
        print(k, *(f"{objet} {v[k]['k']} {v[k]['miou']:.4f} {v[k]['ari']:.4f}" for objet, v in bilan.items()
                   if objet != "moka_laiton"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    args = ap.parse_args()
    from matseg.groupes_stables import variantes
    dossier = Path("runs/E064/developpement")
    if args.action == "predire":
        produire(dossier, variantes)
    else:
        noter(dossier)

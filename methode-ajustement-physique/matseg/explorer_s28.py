"""E063. Coupures exploratoires, hors chaîne."""
import argparse
import json
import numpy as np

from matseg.contrastes import analyser, champs, diffuser, transition
from matseg.modes_couverts import E061, predire
from matseg.partition_ouverte import partition
from matseg.vues_s28 import OBJETS, SORTIE

MODES = ("brut", "corrige", "dispersion", "comptes", "normales")


def explorer():
    dossier = SORTIE/"diagnostic"
    dossier.mkdir(exist_ok=False)
    for nom in OBJETS:
        with np.load(SORTIE/"developpement"/(nom+".npz")) as f:
            r = dict(f)
        p, n = r["points"], r["normales"]
        g = transition(p, n)
        x = p, n, r["signatures"][0], r["comptes"][0]
        labels = dict(e056=partition(*x)[0], e061=predire(*x, **E061), pics=r["pics"])
        details = {}
        for mode in MODES:
            labels[mode], details[mode] = analyser(*diffuser(g, champs(r, mode), 12))
        np.savez_compressed(dossier/(nom+".npz"), points=p, ids=r["ids"], **labels)
        (dossier/(nom+".json")).write_text(json.dumps(details, indent=2, allow_nan=False))
        print(nom, flush=True)


def references(nom, p, ids):
    from matseg.etape_c import verite_moka
    from matseg.sources import labels_martine
    from matseg.mesures import racine
    if nom == "moka_pot_d8":
        y = verite_moka(p, "labels_3")
        return {"moka": np.where(y == 2, -1, y), "moka_laiton": y}
    if nom == "sneakers_d4":
        y, fiche = labels_martine("sneakers", "d4", p)
        if y is None or fiche["version"] != 1:
            raise ValueError("Annotation attendue en version 1")
        return {"sneakers": y}
    if nom == "rock_d8":
        return {"rock": np.zeros(len(p), int)}
    if nom == "lego_d8":
        masque = racine()/"derived/mesures/lego_d8_50000/masque_transparent.npy"
        return {"lego": -np.load(masque)[ids].astype(int)}
    raise ValueError(nom)


def noter():
    from matseg.noter_ouverte import mesurer
    dossier = SORTIE/"diagnostic"
    bilan = {}
    for nom in OBJETS:
        with np.load(dossier/(nom+".npz")) as r:
            details = json.loads((dossier/(nom+".json")).read_text())
            for cle, y in references(nom, r["points"], r["ids"]).items():
                bilan[cle] = {}
                for k in ("e056", "e061", "pics", *MODES):
                    b = dict(**mesurer(y, r[k]), **details.get(k, {}))
                    bilan[cle][k] = b
                    print(cle, k, b["k"], *(round(b[h], 4) for h in
                          ("miou", "ari", "accord", "correlation", "gain", "amplitude", "partage") if h in b))
    (dossier/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    (explorer if ap.parse_args().action == "predire" else noter)()

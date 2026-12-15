"""E072. Choix d'un médoïde sans annotation, puis notation des archives E068."""
import argparse
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from matseg.ajustement import ari
from matseg.noter_s29 import ecrire
from matseg.stabilite_s29 import OBJETS, PARTAGES, SORTIE as ENTREES, TAILLES

SORTIE = Path("runs/E072")


def medoid(z):
    if len(z) != 3:
        raise ValueError("Trois partitions attendues")
    scores = np.zeros(3)
    for i, j in combinations(range(3), 2):
        scores[[i, j]] += ari(z[i], z[j])/2
    return int(np.argmax(scores)), scores.tolist()


def produire(nom):
    d = ENTREES/nom
    choix = {}
    for taille in TAILLES:
        for i in range(3):
            cellules = []
            for s in PARTAGES:
                with np.load(d/f"{taille}_{i}_{s}.npz") as r:
                    cellules.append(dict(r))
            for a in cellules[1:]:
                np.testing.assert_array_equal(a["ids"], cellules[0]["ids"])
            g, scores = medoid([x["e066"] for x in cellules])
            choix[f"{taille}_{i}"] = dict(indice=g, scores=scores)
    SORTIE.mkdir(exist_ok=True, parents=True)
    ecrire(SORTIE/f"{nom}.json", choix)


def noter(nom):
    scores = json.loads((ENTREES/nom/"bilan.json").read_text())
    choix = json.loads((SORTIE/f"{nom}.json").read_text())
    def lire(n, i, version):
        return choix[f"{n}_{i}"]["indice"] if version == "medoid" else version

    def labels(n, i, version):
        s = PARTAGES[lire(n, i, version)]
        with np.load(ENTREES/nom/f"{n}_{i}_{s}.npz") as r:
            return dict(r)

    def mesure(a, b, noyau):
        commun, i, j = np.intersect1d(a["ids"], b["ids"], return_indices=True)
        if noyau is not None:
            ok = np.isin(commun, noyau)
            np.testing.assert_array_equal(commun[ok], noyau)
            i, j = i[ok], j[ok]
        return ari(a["e066"][i], b["e066"][j])

    from matseg.stabilite_s29 import tirages
    noyau = tirages()[0]
    bilan = {}
    for v in (0, 1, 2, "medoid"):
        lignes = {}
        for n in TAILLES:
            partitions = [labels(n, i, v) for i in range(3)]
            notes = [scores["notes"][f"{n}_{i}_{PARTAGES[lire(n,i,v)]}"] for i in range(3)]
            lignes[n] = dict(
                accord=[mesure(a, b, noyau) for a, b in combinations(partitions, 2)],
                k=[len(np.unique(a["e066"])) for a in partitions],
                notes={o: {m: [r[o]["e066"][m] for r in notes] for m in ("miou_sym", "ari")}
                       for o in notes[0]})
        lignes["densite"] = [mesure(labels(6000, i, v), labels(20000, i, v), None) for i in range(3)]
        bilan[v] = lignes
    ecrire(SORTIE/f"{nom}_notes.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    ap.add_argument("objets", nargs="+", choices=OBJETS)
    args = ap.parse_args()
    for nom in args.objets:
        (produire if args.action == "predire" else noter)(nom)

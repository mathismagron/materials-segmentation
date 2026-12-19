"""E074c. Même bruit dans chaque paire de conditions géométriques."""
import argparse
from itertools import product

import numpy as np

from matseg.noter_s29 import condition, ecrire
from matseg.trame_s29 import (DOMES, PEINTURES, SEUIL, SORTIE, cible, dispositifs, fscore,
                              grille, pentes, rendu)
from matseg.trame_affine import energie

DOSSIER = SORTIE/"croisement"


def configurations():
    for nom, pas, angle, lente, trame, phase in product(
            DOMES, (.25, .50), (2, 3.5, 7), (16, 24), (1.6, 2, 2.4), (0, .7, 1.4, 2.1, 2.8)):
        yield dict(nom=nom, pas=pas, angle=angle, lente=lente, trame=trame, phase=phase)


def produire():
    DOSSIER.mkdir(exist_ok=True, parents=True)
    for param in configurations():
        f = DOSSIER/("_".join(map(str, param.values()))+".npz")
        if f.exists():
            continue
        d = dispositifs(param["nom"])
        pas = param["pas"]
        lignes = {}
        for v in PEINTURES:
            m = rendu(pas, 0, param["angle"], "mixte", d, v, 7421, lente=param["lente"],
                      trame=param["trame"], phase=param["phase"])
            lignes[v] = energie(*pentes(m, d), round(1./pas))[1] > SEUIL
        np.savez_compressed(f, **lignes)


def noter():
    bilan = []
    for param in configurations():
        pas = param["pas"]
        y = cible(grille(pas, 0)[0], "mixte")
        f = DOSSIER/("_".join(map(str, param.values()))+".npz")
        with np.load(f) as r:
            z = {v: r[v].astype(int) for v in PEINTURES}
        b = condition(y.ravel(), {v: a.ravel() for v, a in z.items()})
        b["frontiere"] = {tol: {v: fscore(y, a, pas, tol) for v, a in z.items()}
                          for tol in (.25, .50, 1.)}
        b["sans_frontiere"] = b["reussi"]
        b["reussi"] = b["reussi"] and min(b["frontiere"][.50].values()) >= .90
        bilan.append(dict(**param, **b))
    ecrire(DOSSIER/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    (produire if ap.parse_args().action == "predire" else noter)()

"""E060. Signatures individuelles, sans annotation enregistrée dans les entrées."""
import argparse
from pathlib import Path

import numpy as np
import torch

from matseg import controle_couleur as cc
from matseg.apprendre import charger
from matseg.couleur_ouverte import table_simulee
from matseg.partition_ouverte import depuis_table

RACINE = Path("runs/E060")
POIDS = Path("runs/E055/moyen-g55/meilleur.pt")
PEINTURES = (*cc.COLORATIONS, "A2")
FORMES = ("lego_d8", "rock_d8")
DEVELOPPEMENT = [(o, s) for s in ("deux_matieres", "une_matiere") for o in FORMES]
RESERVE = [(o, s) for o in (*FORMES, "moka_pot_d8") for s in (cc.TRANSVERSE, cc.COURBE)]


def chemin(objet, scene, peinture):
    return RACINE/"signatures"/objet/scene/f"{peinture}.npz"


@torch.no_grad()
def produire(cas):
    net = charger(POIDS)
    for objet, scene in cas:
        d, p, n, vus = cc.donnees(objet)
        for peinture in PEINTURES:
            fichier = chemin(objet, scene, peinture)
            if fichier.exists():
                raise FileExistsError(fichier)
            simulation, _, _ = cc.simuler(d, p, vus, scene, peinture)
            table = table_simulee(simulation, p, n)
            ids, xyz, normales, z, comptes = depuis_table(table, net, len(p))
            np.testing.assert_array_equal(ids, np.arange(len(p)))
            fichier.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(fichier, points=xyz, normales=normales, signatures=z, comptes=comptes)
            print(fichier, flush=True)
            del simulation, table
        del d


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("serie", choices=("developpement", "reserve"))
    torch.set_num_threads(6)
    produire(DEVELOPPEMENT if ap.parse_args().serie == "developpement" else RESERVE)

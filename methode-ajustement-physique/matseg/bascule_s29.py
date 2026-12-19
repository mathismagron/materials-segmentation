"""E068b. Retirer le retour anticipé vers E061 sur les neuf cas denses de la cafetière."""
import argparse

import numpy as np

from matseg.confirmation import confirmer
from matseg.etape_c import verite_moka
from matseg.evaluer_s28 import score
from matseg.mesures import racine
from matseg.noter_s29 import ecrire
from matseg.stabilite_s29 import PARTAGES, SORTIE, calcul

NOM = "moka_pot_d8"
SOURCE = SORTIE/NOM
DOSSIER = SORTIE/"bascule"


def produire():
    DOSSIER.mkdir(exist_ok=True, parents=True)
    for s in PARTAGES:
        with np.load(SOURCE/f"entrees_{s}.npz") as r:
            x = dict(r)
        for i in range(3):
            cle = f"20000_{i}_{s}"
            with np.load(SOURCE/f"{cle}.npz") as archive:
                ids = archive["ids"]
                j = np.searchsorted(x["ids"], ids)
                np.testing.assert_array_equal(x["ids"][j], ids)
                r = {k: x[k][j] for k in ("points", "normales")}
                r.update({k: x[k][:, j] for k in ("signatures", "comptes")})
                z, info = calcul(r, archive["pics"], toutes=True)
                for m in ("e061", "e065", "e066"):
                    np.testing.assert_array_equal(z[m], archive[m])
                divisions = info["large"]
                choix = "large" if divisions and divisions[0]["gain"] >= .70 else "local"
                variante = confirmer(z[choix], choix, archive["pics"])
                if info["choix"] != "e061":
                    np.testing.assert_array_equal(variante, z["e066"])
                np.savez(DOSSIER/f"{cle}.npz", ids=ids, choix=choix,
                         e066=z["e066"], sans_retour=variante)
                print(cle, choix, flush=True)


def noter():
    p = np.load(racine()/"derived/mesures"/(NOM+"_50000")/"points.npy")
    y = verite_moka(p, "labels_3")
    ancien = verite_moka(p, "geometrique")
    bilan = {}
    for n in (6000, 20000):
        for i in range(3):
            for s in PARTAGES:
                cle = f"{n}_{i}_{s}"
                with np.load(SOURCE/f"{cle}.npz") as a:
                    ids = a["ids"]
                    b = dict(geometrique=score(ancien[ids], a["e066"]),
                             effectifs=np.bincount(y[ids][y[ids] >= 0]).tolist(),
                             e066=score(y[ids], a["e066"]))
                    if n == 20000:
                        with np.load(DOSSIER/f"{cle}.npz") as z:
                            np.testing.assert_array_equal(ids, z["ids"])
                            np.testing.assert_array_equal(a["e066"], z["e066"])
                            b.update(choix=str(z["choix"]), sans_retour=score(y[ids], z["sans_retour"]))
                    bilan[cle] = b
    ecrire(DOSSIER/"bilan.json", bilan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    (produire if ap.parse_args().action == "predire" else noter)()

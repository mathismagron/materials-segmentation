"""Lit les trois niveaux d'un cas et ne garde que les cellules d'appui, pour rejouer les décisions sans le réseau.

python -m labo.lire_niveaux <dossier> <jeu> <réseau> <cas>..."""

import sys
import time

from labo.version import *

if __name__ == "__main__":
    dossier, jeu, nom_poids, *noms = sys.argv[1:]
    res, d = reseau(nom_poids), RUNS / dossier
    for nom in noms or TOUS:
        f = d / f"{nom}.pt"
        if f.exists():
            continue
        t = time.time()
        r, _ = raster_du_cas(nom, False)
        n = int((r.masque > 0).sum())
        ia = appuis(n)
        garder(f, aux_appuis(lectures(res, r, int(jeu)), ia), ia, n)
        print(nom, f"{time.time() - t:.0f} s", flush=True)

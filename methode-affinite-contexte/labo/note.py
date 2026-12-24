"""Note S à toutes les cellules pour des dossiers écrits par `labo.version` : python -m labo.note <fiche> <dossier>... Chaque note est comptée."""

import sys

from labo.commun import *

if __name__ == "__main__":
    fiche, *dossiers = sys.argv[1:]
    for d in dossiers:
        notes, ks = {}, {}
        for n in TOUS:
            with np.load(RUNS / d / f"{n}.npz") as f:
                e = f["e"]
            notes[n], ks[n] = noter(e, verites()[n]), int(e.max() + 1)
        t = termes(notes)
        cal = {n: int(np.load(RUNS / d / f"{n}.npz")["e"].max() + 1) for n in CALAGE if (RUNS / d / f"{n}.npz").exists()}
        print(ligne(d, t), "| K calibration", list(cal.values()), "| lectures", inscrire(fiche, d, t, "cellules"))
        json.dump({"notes": notes, "K": ks}, open(RUNS / d / "notes.json", "w"))

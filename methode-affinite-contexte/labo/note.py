"""Note S à toutes les cellules pour des dossiers écrits par `labo.version` : python -m labo.note <fiche> <dossier>... Chaque note est comptée."""

import sys

from labo.commun import *

if __name__ == "__main__":
    fiche, *dossiers = sys.argv[1:]  # un dossier peut porter son décalage, et `p` pour la règle des petits groupes : M3_dbl@1.0, L2r@0.5p
    for d in dossiers:
        nom, notes, ks = d, {}, {}
        d, _, dec = d.partition("@")
        for n in TOUS:
            with np.load(RUNS / d / f"{n}.npz") as f:
                e = f["propres" if dec.endswith("p") else "tous"][list(f["decalages"]).index(float(dec.rstrip("p")))] if dec else f["e"]
            notes[n], ks[n] = noter(e, verites()[n]), int(e.max() + 1)
        t = termes(notes)
        f = RUNS / d / "paire.npz"
        paire = None
        if f.exists():
            with np.load(f) as z:
                paire = bool(z["e"].max() == 1 and ari(z["e"], z["objet"]) >= 0.99)
        cal = {n: int(np.load(RUNS / d / f"{n}.npz")["e"].max() + 1) for n in CALAGE if (RUNS / d / f"{n}.npz").exists()}
        print(ligne(nom, t), "| K calibration", list(cal.values()), "sphères séparées", paire, "| lectures", inscrire(fiche, nom, t, "cellules"))
        json.dump({"notes": notes, "K": ks}, open(RUNS / d / f"notes{dec}.json", "w"))

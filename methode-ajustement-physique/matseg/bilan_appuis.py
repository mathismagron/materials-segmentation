"""E062c. Couverture par matière après prédiction sur ellipsoïde et photos."""
import json

import numpy as np

from matseg.ajustement import ari
from matseg.controle_nombre import SORTIE, CROISES, DISPOSITIFS, FINITIONS, forme, reference
from matseg.etape_c import verite_moka
from matseg.evaluer_modes import SORTIE as MODES, entrees
from matseg.sources import labels_martine


def compter(y, expose, base, e061):
    avis = y >= 0
    appuis = expose & avis
    indices, tailles = np.unique(y[avis], return_counts=True)
    effectifs = [int((y[appuis] == i).sum()) for i in indices]
    resultat = dict(indices=indices.tolist(), tailles=tailles.tolist(), appuis=effectifs)
    for nom, z in (("base", base), ("e061", e061)):
        resultat[nom] = dict(k=len(np.unique(z)), ari_appuis=ari(y[appuis], z[appuis])
                             if appuis.sum() >= 2 else None)
    return resultat


def bilan():
    valeurs = {}
    p, _, couleurs = forme()
    for nom in DISPOSITIFS + CROISES:
        dossier = SORTIE/"croises" if nom in CROISES else SORTIE
        for k in range(1, len(FINITIONS)+1):
            y = reference(p, k).numpy()
            for couleur in couleurs:
                with np.load(dossier/f"{nom}_{k}_{couleur}.npz") as r:
                    np.testing.assert_array_equal(p.numpy(), r["points"])
                    valeurs[f"{nom}/{k}/{couleur}"] = compter(y, r["expose"], r["base"], r["e061"])
    for nom in ("moka_6000", "moka_20000", "sneakers"):
        chaussure = nom == "sneakers"
        archive = entrees("photos" if chaussure else "developpement")[nom]
        dossier = MODES/("photos" if chaussure else "stabilite/developpement")
        with np.load(archive) as a, np.load(dossier/"predictions"/f"{nom}.npz") as r:
            np.testing.assert_array_equal(a["points"], r["points"])
            np.testing.assert_array_equal(a["labels"], r["base"])
            if chaussure:
                y, fiche = labels_martine(nom, "d4", r["points"])
                if y is None or fiche["version"] != 1:
                    raise ValueError("Annotation sneakers version 1 attendue")
            else:
                y = verite_moka(r["points"], "labels_2")
            variante = "e061" if chaussure else "confiance_opposition"
            valeurs[nom] = compter(y, a["expose"], r["base"], r[variante])
    (SORTIE/"appuis.json").write_text(json.dumps(valeurs, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    bilan()

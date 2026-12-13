"""Prédictions E023 sans lecture des faces d'évaluation ni des étiquettes."""
import argparse
import json
from time import perf_counter

import numpy as np

from matseg.banc_exr import DOSSIER, CORRIGE, PERTURBE, NOMS, charger, perturber


def predire(nom, methode, plateau=True, bruit=False):
    dossier = (PERTURBE if bruit else CORRIGE if plateau else DOSSIER) / nom
    dossier.mkdir(parents=True, exist_ok=True)
    d = charger(nom, plateau)
    if bruit:
        perturber(d)
    if methode == "e016":
        from matseg.chaine import segmenter_revisee
        debut = perf_counter()
        resultat = segmenter_revisee(d, d["m"], d["p"], d["vus"], device="cpu")
    else:
        if methode == "verifies":
            from matseg.pics_verifies import segmenter
        else:
            from matseg.pics_locaux import segmenter
        debut = perf_counter()
        resultat = segmenter(d)
    resultat["secondes"] = round(perf_counter() - debut, 2)
    labels = resultat.pop("etiquettes")
    if len(labels) != len(d["p"]) or np.min(labels) < 0:
        raise ValueError("Étiquetage incomplet")
    resultat["effectifs"] = np.bincount(labels).tolist()
    for materiau in resultat.get("materiaux", []):
        if np.isnan(materiau[0]):
            materiau[0] = None  # candidat purement diffus d'E016
    np.save(dossier / (methode + ".npy"), labels)
    (dossier / (methode + ".json")).write_text(json.dumps(resultat, indent=2, allow_nan=False), encoding="utf-8")
    print(nom, methode, resultat, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("methode", choices=["e016", "pics", "verifies"])
    ap.add_argument("scenes", nargs="+", choices=NOMS)
    options = ap.add_mutually_exclusive_group()
    options.add_argument("--sans-plateau", action="store_true", help="rejouer la préparation initiale E023")
    options.add_argument("--bruit", action="store_true", help="E025, 2 degrés sur chaque normale")
    args = ap.parse_args()
    for nom in args.scenes:
        predire(nom, args.methode, not args.sans_plateau, args.bruit)

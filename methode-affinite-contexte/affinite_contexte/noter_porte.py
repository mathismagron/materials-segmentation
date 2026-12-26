"""Note sur le PC les cartes rapportées d'une porte GPU : S au décalage calé, puis fenêtre de décalages et plafond par objet.

Le décalage calé vient des objets de calibration seulement. Le plafond, où la vérité choisit le décalage de chaque cas, sert
à comprendre et ne compte jamais comme un score.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .notation import imprimer, tableau
from .prediction import image_entiere
from .score_global import a_cote, ligne


def _ecrire(tache):
    source, cache, cible, i, origine = tache
    with np.load(source) as z:
        e = z["e"][i]
    np.savez_compressed(cible, carte=image_entiere(cache, e), origine=origine)


def ecrire_cartes(dossier, caches, sortie, decalage=None, fils=6):
    """Cartes entières au format de `prediction.py`, au décalage calé ou à celui demandé."""
    b = json.loads((Path(dossier) / "bilan.json").read_text(encoding="utf-8"))
    d = b["decalage"] if decalage is None else decalage
    if d is None:
        raise SystemExit(f"{dossier} : aucun décalage ne satisfait la calibration. {b['K_calage']}")
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    origine = json.dumps({"poids": "+".join(b["empreintes"]), "lecture": b["lecture"], "decalage": d})
    taches = []
    for f in sorted(Path(dossier).glob("*__v*.npz")):
        if "+" in f.stem:
            continue
        with np.load(f) as z:
            i = int(np.argmin(np.abs(z["decalages"] - d)))
        taches.append((f, Path(caches) / (f.stem.split("__v")[0] + ".npz"), sortie / f.name, i, origine))
    with ProcessPoolExecutor(fils) as ex:
        list(ex.map(_ecrire, taches))
    return d


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossiers", type=Path, nargs="+", help="un dossier par lecture, avec son bilan.json")
    p.add_argument("--caches", type=Path, default=Path("runs/caches"))
    p.add_argument("--decalage", type=float, help="autre décalage que le calé, pour comprendre seulement")
    p.add_argument("--detail", action="store_true")
    a = p.parse_args()
    for d in a.dossiers:
        suffixe = "" if a.decalage is None else f"_{a.decalage:g}"
        cartes = d / f"cartes{suffixe}"
        dec = ecrire_cartes(d, a.caches, cartes, a.decalage)
        s = tableau(cartes)
        (cartes / "scores.json").write_text(json.dumps(s, indent=1, default=float), encoding="utf-8")
        if a.detail:
            imprimer(s)
        print(ligne(f"{d.parent.name}/{d.name} ({dec:g})", s))
        print("   ", {k: round(v, 3) if isinstance(v, float) else v for k, v in a_cote(s).items()}, flush=True)

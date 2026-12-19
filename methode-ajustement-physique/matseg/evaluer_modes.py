"""E061. Écrire les partitions avant d'accéder aux annotations."""
import argparse
import json
from pathlib import Path

import numpy as np

from matseg.acquisitions_s27 import DEVELOPPEMENT, RESERVE, PEINTURES, chemin
from matseg.couverture_ouverte import ARCHIVES, MOKA, archive_banc, scenes, verifier_fichiers
from matseg.modes_couverts import E061, predire
from matseg.partition_ouverte import partition

SORTIE = Path("runs/E061")
STRATEGIES = dict(retrait=dict(strategie="retrait"), interpolation={}, confiance=dict(strategie="confiance"),
                  seuil40=dict(seuil=.40), seuil60=dict(seuil=.60))
CHAUSSURE = "sneakers_d4_50000"
PROPAGATION = {"relatif": dict(relatif=True)}
SURFACE = {f"{s}_{g}": dict(strategie=s, graphe=g, relatif=True)
           for s in ("interpolation", "confiance") for g in ("courbure", "distance")}
STABILITE = {f"{s}_{g}": dict(strategie=s, graphe=g, relatif=True)
             for s in ("confiance", "mediane", "noyau") for g in ("courbure", "opposition")}
for strategie in ("confiance", "mediane"):
    for graphe in (None, "isotrope", "paroi"):
        PROPAGATION[f"{strategie}_{graphe or 'local'}"] = dict(
            strategie=strategie, graphe=graphe, relatif=True)


def entrees(serie):
    if serie == "photos":
        return {"sneakers": SORTIE/"photos"/CHAUSSURE/"partition.npz"}
    cas = DEVELOPPEMENT if serie == "developpement" else RESERVE
    fichiers = {f"{o}_{s}_{k}": chemin(o, s, k) for o, s in cas for k in PEINTURES}
    if serie == "developpement":
        fichiers.update({s: archive_banc(s) for s in scenes()})
        fichiers.update(moka_6000=ARCHIVES/"medium"/MOKA/"partition.npz",
                        moka_20000=ARCHIVES/"medium-moka-20k"/MOKA/"partition.npz")
    return fichiers


def produire(serie, variantes):
    fichiers = entrees(serie)
    verifier_fichiers(fichiers.values())
    dossier = SORTIE/serie/"predictions"
    dossier.mkdir(parents=True, exist_ok=False)
    for nom, fichier in fichiers.items():
        with np.load(fichier) as r:
            x = [r[k] for k in ("points", "normales", "signatures", "comptes")]
            base = partition(*x)[0]
            if "labels" in r:
                np.testing.assert_array_equal(base, r["labels"])
            labels = {k: predire(*x, **options) for k, options in variantes.items()}
            np.savez_compressed(dossier/f"{nom}.npz", points=x[0], base=base, **labels)
        print(nom, flush=True)


def noter(serie, variantes):
    from matseg import controle_couleur as cc
    from matseg.etape_c import verite_moka
    from matseg.noter_ouverte import mesurer, reference_banc
    from matseg.sources import labels_martine

    dossier = SORTIE/serie
    fichiers = entrees(serie)
    chemins = {nom: dossier/"predictions"/f"{nom}.npz" for nom in fichiers}
    verifier_fichiers(chemins.values())
    methodes = ["base", *variantes]
    bilan = {}
    cas = [] if serie == "photos" else (DEVELOPPEMENT if serie == "developpement" else RESERVE)
    for objet, scene in cas:
        e = {k: {} for k in methodes}
        for couleur in PEINTURES:
            with np.load(chemins.pop(f"{objet}_{scene}_{couleur}")) as r:
                if couleur == PEINTURES[0]:
                    p = r["points"]
                np.testing.assert_array_equal(p, r["points"])
                for k in methodes:
                    e[k][couleur] = r[k]
        bilan[f"{objet}/{scene}"] = {k: cc.noter(p, scene, v, etendu=True) for k, v in e.items()}
    for nom, fichier in chemins.items():
        with np.load(fichier) as r, np.load(fichiers[nom]) as archive:
            p = r["points"]
            np.testing.assert_array_equal(p, archive["points"])
            if nom.startswith("moka_"):
                y = verite_moka(p, "labels_3")
                references = dict(labels_2=np.where(y == 2, -1, y), labels_3=y,
                                  geometrique=verite_moka(p, "geometrique"))
            elif nom == "sneakers":
                y, fiche = labels_martine("sneakers", "d4", p)
                if y is None:
                    raise ValueError("Labels absents ou non relus")
                references = {f"version{fiche['version']}": y}
            else:
                references = dict(banc=reference_banc(nom, archive["ids"], p))
            for ref, y in references.items():
                bilan[f"{nom}/{ref}"] = {k: mesurer(y, r[k]) for k in methodes}
    (dossier/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    ap.add_argument("serie", choices=["developpement", "reserve", "photos"])
    options = ap.add_mutually_exclusive_group()
    options.add_argument("--propagation", action="store_true")
    options.add_argument("--surface", action="store_true")
    options.add_argument("--stabilite", action="store_true")
    a = ap.parse_args()
    if a.serie != "developpement":
        if a.propagation or a.surface or a.stabilite:
            ap.error("Les ablations ne concernent que le développement")
        variantes = {"e061": E061}
    else:
        variantes = STRATEGIES
    if a.propagation:
        SORTIE, variantes = SORTIE/"propagation", PROPAGATION
    if a.surface:
        SORTIE, variantes = SORTIE/"surface", SURFACE
    if a.stabilite:
        SORTIE, variantes = SORTIE/"stabilite", STABILITE
    (produire if a.action == "predire" else noter)(a.serie, variantes)

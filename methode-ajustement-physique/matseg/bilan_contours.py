"""E044. Contrôle simulé (B1), banc Blender (B2) et photos (B3), dans des dossiers distincts.

    python -m matseg.bilan_contours controle rock_d8 lego_d8
    python -m matseg.bilan_contours banc s04_facettes
    python -m matseg.bilan_contours reel moka_pot_d8
"""

import argparse
import json
from pathlib import Path

import numpy as np

from matseg import banc_cluster as bc
from matseg import contours, controle_couleur as cc, etape_c, reel, transfert_pics
from matseg.echelle import ECHELLE_RVB

SORTIE = Path("runs/E044")
GEOMETRIES = ("s04_facettes_d8", "s05_rock_d8", "rock_d8", "lego_d8")
BASE = "e042_ps"
ADVERSES = (*cc.COLORATIONS, "A2")


def predire(d, points, normales, vus):
    m = (d["m"] * ECHELLE_RVB).astype(np.float32)
    lumiere = contours.mesurer(d, m, points, vus, normales)
    etiquettes = {BASE: lumiere.base}
    statuts = {BASE: "base"}
    for nom, z, statut in contours.variantes(lumiere, points, normales, (1., 0.5, 2.), comparer_cout_nul=True):
        etiquettes[nom] = z
        statuts[nom] = statut
    return lumiere, etiquettes, statuts


def enregistrer(dossier, points, vus, y, prediction):
    """Note après prédiction. G1 porte sur tous les points, y compris ceux sans annotation."""
    lumiere, etiquettes, statuts = prediction
    sur, avis = lumiere.sur, y >= 0
    resultat = dict(points=len(y), sur=int(sur.sum()), jamais_expose=int((~lumiere.expose).sum()),
                    douteux_notes=int((~sur & avis).sum()), methodes={})
    for nom, z in etiquettes.items():
        if not (np.array_equal(np.unique(z), np.unique(lumiere.base)) and np.array_equal(z[sur], lumiere.base[sur])):
            raise ValueError(f"G1 en échec pour {nom} sur {dossier}")
        scores = transfert_pics.noter(y, z, vus)
        # Même appariement global que le diagnostic d'E042, sur les seuls points annotés.
        erreurs = cc.erreurs(y[avis], z[avis], ~sur[avis])
        scores.update(erreurs_douteux=erreurs, changements=int((z != lumiere.base).sum()), statut=statuts[nom])
        resultat["methodes"][nom] = scores
    dossier.mkdir(exist_ok=True, parents=True)
    np.savez_compressed(dossier / "cartes.npz", points=points, vus=vus, y=y, sur=sur, marge=lumiere.marge,
                        expose=lumiere.expose, **etiquettes)
    ecrire(dossier / "scores.json", resultat)
    print(dossier, {m: resultat["methodes"][m]["miou"] for m in (BASE, *contours.METHODES)}, flush=True)


def ecrire(chemin, objet):
    chemin.write_text(json.dumps(objet, indent=1, ensure_ascii=False, allow_nan=False, default=float), encoding="utf-8")


def bilan_scene(dossier):
    """G2 sur A, B, gris et A2 uniquement. L'alignement ne doit pas relever ou abaisser ce score."""
    cartes = {}
    for nom in ADVERSES:
        with np.load(dossier / nom / "cartes.npz") as f:
            if cartes and not np.array_equal(points, f["points"]):
                raise ValueError("Tirages incompatibles")
            points = f["points"]
            cartes[nom] = {m: f[m] for m in f.files if m.startswith(("e042_", "e044_"))}
    return {m: cc.noter(points, dossier.name, {n: cartes[n][m] for n in ADVERSES}, etendu=True)
            for m in cartes["A"]}


def controle(objet, racine):
    d, points, normales, vus = cc.donnees(objet)
    scenes = [*cc.PLASTIQUES, cc.TRANSVERSE, cc.COURBE]
    if objet == "s04_facettes_d8":
        scenes.append(cc.ARETES)
    bilan = {}
    for scene in scenes:
        dossier = racine / objet / scene
        noms = ADVERSES if scene == "une_matiere" else (*ADVERSES, cc.ALIGNEE)
        for nom in noms:
            dd, y, _ = cc.simuler(d, points, vus, scene, nom, normales)
            enregistrer(dossier / nom, points, vus, y, predire(dd, points, normales, vus))
        if scene != cc.ARETES:
            bilan[scene] = bilan_scene(dossier)
            ecrire(racine / objet / "adverse.json", bilan)


def photos(objet, racine, n):
    d, points, normales, vus, bornes = reel.donnees((objet,), n)
    prediction = predire(d, points, normales, vus)
    y = transfert_pics.reference(objet, points, bornes)
    enregistrer(racine / objet / str(n), points, vus, y, prediction)


def banc(scene, racine):
    noms = bc.ENSEMBLE if scene == "s00_ensemble" else (scene,)
    tables = [bc.table(nom)[0] for nom in noms]
    d, points, normales, vus, faces = bc.donnees(tables, cc.POINTS)
    prediction = predire(d, points, normales, vus)
    y, _ = bc.verite(noms, faces, tables)
    enregistrer(racine / scene, points, vus, y, prediction)


if __name__ == "__main__":
    jeux = {"controle": GEOMETRIES, "banc": bc.SCENES, "reel": transfert_pics.OBJETS}
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jeu", choices=jeux)
    ap.add_argument("objets", nargs="*")
    ap.add_argument("--sortie", type=Path, default=SORTIE)
    ap.add_argument("--points", type=int, nargs="+", choices=(6000, 20000), help="densités du réel")
    etape_c.option_verite(ap)
    a = ap.parse_args()
    etape_c.choisir_verite(a)
    if a.points and a.jeu != "reel":
        ap.error("Le contrôle et le banc utilisent 6 000 points")
    for objet in a.objets or jeux[a.jeu]:
        if objet not in jeux[a.jeu]:
            ap.error(f"{objet} absent de {a.jeu}")
        if a.jeu == "reel":
            for n in a.points or (6000, 20000):
                photos(objet, a.sortie / a.jeu, n)
        else:
            (controle if a.jeu == "controle" else banc)(objet, a.sortie / a.jeu)

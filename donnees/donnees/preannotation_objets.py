"""Brouillons à relire. Depuis donnees/ lancer python -m donnees.preannotation_objets <objet> ..."""

import argparse
import json

import numpy as np
from PIL import Image

from . import annotation, commun, geometrie
from . import preannotation as pa
from .surfaces import moka_pot, sneakers, straw_hat

JEU = "martine"


def uniforme(objet, nom, doutes, methode):
    obj = geometrie.charger(JEU, objet, annotation.geometrie_tier(JEU, objet))
    return pa.ecrire(obj, np.ones(len(obj.maillage.faces), np.uint8), [nom], doutes, methode)


def rock():
    return uniforme("rock", "galet_mat", [], "un seul matériau : galet mat d'une seule matière (PROJET.md)")


def plate():
    return uniforme("plate", "ceramique_emaillee", [
        "le dessous de l'assiette n'est jamais vu (poses de 20 à 70° au-dessus du plateau) : peut-être non émaillé",
        "décor peint sous l'émail : couleur seulement, un seul matériau d'après P1",
    ], "un seul matériau, vu sur les poses 1, 21, 50 et 77 : émail brillant partout, décor multicolore")


def lego():
    obj = geometrie.charger(JEU, "lego", "d8")
    transparent = pa.faces_depuis_points(obj, pa.masque_martine(obj, "transparent"))
    return pa.ecrire(obj, np.where(transparent, 2, 1), ["plastique_opaque", "plastique_transparent"], [
        "pièces blanches imprimées (les yeux) : rangées avec le plastique opaque",
        "petits tenons transparents : frontières à vérifier",
        "plastique transparent teinté (rose, vert) : rangé avec le transparent incolore",
    ], "masque transparent de MARTINE (peint à la main sur les points de référence) reporté sur les faces")


def sphere(nom):
    """Les sphères ont une géométrie analytique. On conserve les noms view_XX et les masques d1."""
    dossier = commun.racine() / "martine" / "calibration" / "spheres" / nom
    sphere = json.loads((dossier / "sphere.json").read_text())
    intr = json.loads((dossier / "d1" / "sfm.json").read_text())["intrinsics"][0]
    f = float(intr["focalLength"]) * int(intr["width"]) / float(intr["sensorWidth"])
    cx, cy = np.array(intr["principalPoint"], float) + np.array([int(intr["width"]), int(intr["height"])]) / 2
    base = dossier / "verite" / "annotation" / pa.ANNOTATEUR
    controles = {}
    for vue in sphere["views"]:
        fichier = f"view_{vue['view']:02d}.png"
        with Image.open(dossier / "d1" / "masks" / fichier) as image:
            masque = image.convert("L").point(lambda x: int(x > 127))
        x0, y0, x1, y1 = masque.getbbox()
        v, u = np.nonzero(np.asarray(masque.crop((x0, y0, x1, y1))))
        a, b = (u + x0 - cx) / f, (v + y0 - cy) / f
        x, y, z = vue["centre_cam"]
        # Distance de la droite du pixel au centre, en unités de la reconstruction.
        carre = x*x + y*y + z*z - (a*x + b*y + z)**2 / (1 + a*a + b*b)
        ecart = np.sqrt(np.maximum(carre, 0)) - sphere["radius"]
        controles[fichier] = round(float(ecart.max() * f / z), 2)
        (base / "d1").mkdir(parents=True, exist_ok=True)
        masque.save(base / "d1" / fichier)
    contenu = {
        "annotateur": pa.ANNOTATEUR, "statut": "à relire", "materiaux": [{"nom": nom}],
        "identifiants": "0 pour le fond, 1 pour la sphère",
        "methode": "Masques d1 de MARTINE, sphère uniforme sans maillage. Contrôle avec sphere.json.",
        "doutes": ["Vérifier le contour au contact du support noir."],
        "ecart_exterieur_max_approx_px": controles,
    }
    (base / "materiaux.json").write_text(json.dumps(contenu, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(controles), max(controles.values())



OBJETS = {f.__name__: f for f in (rock, plate, lego, moka_pot, sneakers, straw_hat)}
SPHERES = ("lambertian", "specular")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("objets", nargs="+", choices=[*OBJETS, *SPHERES])
    for nom in parser.parse_args().objets:
        print(nom, sphere(nom) if nom in SPHERES else OBJETS[nom]())

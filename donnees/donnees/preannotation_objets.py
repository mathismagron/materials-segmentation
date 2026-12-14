"""Pré-annotation de chaque objet de MARTINE : choix faits à l'œil sur les images, écrits ici pour être refaits.

`python -m donnees.preannotation_objets <objet>`. Les polygones sont en pixels de l'image d8 (u colonne, v ligne).
"""

import sys

import numpy as np
from PIL import Image, ImageDraw

from . import annotation, geometrie, labels
from . import preannotation as pa

JEU = "martine"


def cartes_polygones(obj, polygones_par_pose, defaut=1):
    """Carte de chaque pose : `defaut` sur tout le masque, puis chaque polygone rempli de son étiquette, dans l'ordre."""
    cartes = {}
    for k, polygones in polygones_par_pose.items():
        image = Image.new("L", (obj.largeur, obj.hauteur), 0)
        dessin = ImageDraw.Draw(image)
        for etiquette, points in polygones:
            dessin.polygon([tuple(p) for p in points], fill=etiquette)
        carte = np.asarray(image).copy()
        masque = obj.masque(k)
        carte[masque & (carte == 0)] = defaut
        carte[~masque] = 0
        cartes[k] = carte
    return cartes


def zoom(origine, points, facteur=2):
    v0, u0 = origine
    return [(u0 + x / facteur, v0 + y / facteur) for x, y in points]


def moka_pot():
    obj = geometrie.charger(JEU, "moka_pot", "d8")
    poignee = {
        1: zoom((26, 424), [(612, 150), (655, 170), (695, 205), (712, 250), (714, 310), (702, 370), (683, 420),
                            (660, 465), (640, 490), (612, 497), (600, 480), (620, 460), (640, 425), (652, 380),
                            (655, 330), (648, 290), (625, 268), (590, 262), (560, 280), (530, 300), (525, 260),
                            (530, 215), (605, 212)]),
        21: zoom((25, 422), [(420, 195), (470, 210), (510, 240), (535, 290), (545, 360), (545, 430), (540, 500),
                             (520, 560), (500, 585), (470, 590), (455, 575), (470, 550), (485, 510), (490, 450),
                             (485, 380), (470, 330), (440, 320), (400, 320), (370, 345), (350, 350), (345, 320),
                             (360, 280), (390, 270), (420, 262)]),
        50: zoom((43, 372), [(150, 215), (100, 212), (60, 230), (30, 270), (12, 330), (25, 400), (65, 460),
                             (110, 520), (150, 560), (185, 565), (200, 540), (190, 515), (160, 500), (130, 455),
                             (105, 400), (105, 370), (130, 355), (180, 352), (240, 352), (262, 335), (262, 300),
                             (250, 285), (200, 285), (155, 270)]),
    }
    bouton = {
        1: zoom((26, 424), [(270, 45), (350, 45), (355, 100), (335, 125), (290, 125), (272, 100)]),
        21: zoom((25, 422), [(178, 55), (245, 50), (250, 120), (240, 135), (200, 135), (185, 115)]),
        50: zoom((43, 372), [(376, 50), (455, 48), (458, 110), (440, 140), (395, 140), (378, 110)]),
        69: zoom((38, 397), [(172, 55), (240, 50), (245, 100), (232, 130), (195, 130), (178, 100)]),
    }
    soupape = {
        1: zoom((26, 424), [(490, 525), (512, 525), (512, 562), (490, 562)]),
        21: zoom((25, 422), [(400, 585), (450, 585), (450, 627), (400, 627)]),
        50: zoom((43, 372), [(298, 563), (332, 563), (332, 607), (298, 607)]),
    }
    polygones = {k: [] for k in (1, 21, 50, 69)}
    for k, pts in poignee.items():
        polygones[k].append((2, pts))
    for k, pts in bouton.items():
        polygones[k].append((2, pts))
    for k, pts in soupape.items():
        polygones[k].append((3, pts))
    cartes = cartes_polygones(obj, polygones)
    faces, _ = labels.relever(obj, cartes)
    d = pa.descripteurs(obj, poses=sorted(polygones), pas=1, voxel=0.5)
    col = d["couleur"]
    brillant = pa.faces_depuis_voxels(obj, d["centres"], pa.lisser_voxels(d["centres"], d["maximum"] > 0.2)) == 2
    jaune = pa.faces_depuis_voxels(obj, d["centres"], pa.lisser_voxels(d["centres"], (col[:, 0] + col[:, 1]) / 2 - col[:, 2] > 0.15)) == 2
    faces[(faces == 2) & brillant] = 1
    faces[(faces == 3) & ~jaune] = 1
    for k, carte in cartes.items():
        annotation.ecrire_carte(annotation.chemin_carte(JEU, "moka_pot", pa.ANNOTATEUR, "d8", k), carte)
    return pa.ecrire(obj, faces, ["aluminium", "plastique_noir", "laiton"], [
        "bouton du couvercle : plastique noir brillant ou métal ? Il paraît gris et brillant sur plusieurs poses",
        "bague du milieu avec le logo : même aluminium, ou acier ?",
        "charnière du couvercle : rangée avec l'aluminium, peut être en acier",
        "facettes d'aluminium qui ne reflètent jamais de LED : très sombres, faciles à confondre avec le plastique",
    ], "polygones tracés à l'œil sur les poses 1, 21, 50 et 69 (d8), reste du masque en aluminium, passage en 3D par "
       "vote des voisins. Puis : plastique remplacé par aluminium là où une LED se reflète (maximum > 0,2), laiton "
       "gardé seulement là où le reflet est jaune")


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


OBJETS = {"moka_pot": moka_pot, "rock": rock, "plate": plate, "lego": lego}

if __name__ == "__main__":
    for nom in sys.argv[1:]:
        print(nom, OBJETS[nom]())

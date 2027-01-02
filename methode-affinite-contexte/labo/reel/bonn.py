"""Lecteur des objets au format `objet.json` (base OBJECTS 2011 de Bonn, `donnees/donnees/bonn2011.py`), dans la forme de `lecture.Scene`.

Ce qui change de MARTINE :
- chaque pose a son K (point principal et taille d'image propres, fx différent de fy) et ses propres lampes, données dans le repère du maillage
- les lampes sont les flashs, isotropes, et ne sont pas solidaires de la caméra
- les images sont des réflectances : 1 est ce que renvoie un diffuseur blanc à `distance_reference` (650 mm), face à la lampe. Aucun noir, aucune saturation.
  C'est ce que dit le README des auteurs, mais les photos de 2011 sont environ 4,3 fois plus sombres : voir `MIRES_2011`.

La lecture attend des luminances de capteur `Y * echelle`, avec `Y = albédo / pi * I0 cos / d²` (`descripteurs.repeindre`). On pose donc
`I0 = GAIN * 650²` et `image = brut * GAIN / pi * echelle`. `GAIN` met `I0` au niveau des LED de MARTINE, pour que les planchers de bruit
gardent le même sens.
"""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.lecture import lancer_de_rayons, Scene, lire_exr, lire_ply

I0_MARTINE = 31_500.0
# Facteur à appliquer aux photos de Bonn 2011, par couleur. Mesuré (E095) sur les mires grises que la caméra 1 voit à côté de l'objet : la mire
# d'albédo 0,97 est lue à 0,218, 0,230 et 0,249, celle d'albédo 0,30 à 0,064, 0,068 et 0,073. Moyenne des deux mires, les plus sombres étant voilées.
MIRES_2011 = (4.57, 4.31, 4.00)


@dataclass
class SceneLibre(Scene):
    K: np.ndarray = None          # [V, 3, 3]
    tailles: np.ndarray = None    # [V, 2] hauteur, largeur
    lampes: np.ndarray = None     # [V, L, 3] dans le repère du maillage
    images: list = None           # chemins [V][L]
    masques: list = None
    facteur: np.ndarray = None    # image de capteur = fichier * facteur
    plafond: np.ndarray = None    # [L, 3] image de capteur d'un pixel saturé, quand le fichier vient d'une photo 8 bits. Rien pour des images à grande dynamique
    coupe: bool = False           # vrai si l'objet annonce lui-même son plafond (juge230) : la lecture écarte alors les pixels saturés, comme sur MARTINE

    def taille(self, k):
        return int(self.tailles[k, 0]), int(self.tailles[k, 1])

    def focale(self, k):
        return float(self.K[k, 0, 0] + self.K[k, 1, 1]) / 2

    def directions(self, k, x, y):
        locales = np.stack([x, y, np.ones(len(x))], 1) @ np.linalg.inv(self.K[k]).T
        return locales @ self.R[k].T

    def projeter(self, k, points):
        c = (points - self.C[k]) @ self.R[k]
        with np.errstate(divide="ignore", invalid="ignore"):
            h = c @ self.K[k].T
            return h[:, 0] / h[:, 2], h[:, 1] / h[:, 2], c[:, 2]

    def leds_monde(self, k):
        return self.lampes[k], np.broadcast_to((0.0, 0.0, 1.0), self.lampes[k].shape)  # mu = 0 : l'axe ne sert pas

    def masque(self, k):
        with Image.open(self.masques[k]) as im:
            return np.asarray(im.convert("L")) > 127

    def pile(self, k, cadre):
        y0, y1, x0, x1 = cadre
        with ThreadPoolExecutor(8) as ex:
            pile = np.stack(list(ex.map(lambda c: lire_exr(c)[y0:y1, x0:x1], self.images[k])))
        pile *= self.facteur
        if self.coupe:  # 1 au plafond : l'extraction écarte ce qui dépasse 0,90, comme pour le brut de MARTINE
            return pile, (pile / self.plafond[:, None, None]).max(-1)
        return pile, np.zeros(pile.shape[:3], np.float32)  # aucune saturation dans ces images à grande dynamique


def flashs_corriges(objet, poses, lampes, exclues):
    """E278 : `donnees.bonn2011` pose chaque flash du mauvais côté de son appareil (+x, +y dans un repère où y descend), 80 mm et 9 degrés d'erreur. La bonne place vient de `flashs_bonn2011.json`.

    Le flash 40 de `minotaur` n'a pas d'étalonnage valable à 400 ISO dans le fichier des auteurs : ses pixels sombres sont jusqu'à 3,7 fois trop sombres. Il ne se lit plus. `BONN_FLASHS=ancien` relit comme avant."""
    table = json.loads((Path(__file__).parent / "flashs_bonn2011.json").read_text()).get(objet)
    if table is None:
        return lampes, exclues
    num = [[int(re.search(r"flash_(\d+)", x).group(1)) for x in p["images"]] for p in poses]
    return np.array([[table[str(f)] for f in q] for q in num], float), exclues | (np.array(num) == 40 if objet == "minotaur" else False)


def charger_libre(dossier):
    contenu = json.loads((dossier / "objet.json").read_text(encoding="utf-8"))
    poses = contenu["poses"]
    assert contenu.get("gamma", 1.0) == 1.0, "images linéaires attendues"
    assert len({len(p["images"]) for p in poses}) == 1 and not any(p.get("noire") for p in poses)
    n, reference = len(poses[0]["images"]), float(contenu["distance_reference"])
    gain = I0_MARTINE / reference**2
    # `BONN_ECHELLE=1` relit les photos comme avant E095, pour comparer
    blanc = np.array(MIRES_2011 if dossier.parent.name == "bonn2011" and os.environ.get("BONN_ECHELLE") != "1" else (1.0, 1.0, 1.0))
    sommets, faces = lire_ply(dossier / contenu["maillage"])
    tailles = []
    for p in poses:
        with Image.open(dossier / p["masque"]) as im:
            tailles.append(im.size[::-1])
    centre = sommets.mean(axis=0, dtype=np.float64)
    facteur, plafond = (gain / np.pi * blanc * np.asarray(echelle_rvb())).astype(np.float32), None
    if "gains" in contenu:  # photos 8 bits d'OpenIllumination : la valeur d'un pixel à 255, une fois le blanc et le gain de sa lampe retirés
        from labo.reel.openillum import BLANC

        plafond = (facteur / (BLANC * np.array(contenu["gains"])[:, None])).astype(np.float32)
    if "coupe" in contenu:  # juge230 : valeur de fichier d'un pixel coupé, par lampe et par couleur
        plafond = (facteur * np.array(contenu["coupe"], np.float32)).astype(np.float32)
    lampes, exclues = np.array([p["lumieres"] for p in poses], float), np.zeros((len(poses), n), bool)
    if dossier.parent.name == "bonn2011" and os.environ.get("BONN_FLASHS") != "ancien":
        lampes, exclues = flashs_corriges(dossier.name, poses, lampes, exclues)
    nul = float("nan")  # f, cx, cy communs n'existent pas : tout passe par les méthodes
    return SceneLibre(
        nom=dossier.name, R=np.array([p["R"] for p in poses], float), C=np.array([p["C"] for p in poses], float),
        f=nul, cx=nul, cy=nul, largeur=0, hauteur=0,
        leds={"mu": np.zeros(n), "I0": np.full(n, gain * reference**2)}, exclues=exclues,
        rayons=lancer_de_rayons(sommets, faces), poses=list(range(len(poses))), centre=centre, dossier=dossier,
        haut=np.array(contenu.get("haut", (0.0, 0.0, 0.0)), float), sol=float(contenu.get("sol", -np.inf)), K=np.array([p["K"] for p in poses], float), tailles=np.array(tailles),
        lampes=lampes, images=[[dossier / x for x in p["images"]] for p in poses],
        masques=[dossier / p["masque"] for p in poses], facteur=facteur, plafond=plafond, coupe="coupe" in contenu)

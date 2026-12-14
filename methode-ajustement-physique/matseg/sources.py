"""Accès aux données du projet par le paquet commun `donnees` (`docs/donnees-partagees.md`, depuis la racine).

Avant de lire un objet, `assurer` télécharge ce qui manque sous `MATERIALS_SEG_DATA` : le banc de synthèse et les
labels depuis le dépôt Hugging Face du projet, MARTINE depuis sa copie sur ce dépôt ou depuis Dataverse. Ce qui est
déjà sur le disque est gardé, sans accès au réseau. `MATSEG_HF_REVISION` (une étiquette comme `labels-v3`) fige la
version des données d'une expérience.
"""

import json
import os
from functools import lru_cache

import numpy as np
from scipy.spatial import cKDTree

import donnees
from donnees import commun
from donnees import martine as martine_donnees

from matseg.mesures import racine

# Dossier local du banc de synthèse. Le dépôt a été publié depuis cette copie, celle des expériences E026 et suivantes.
# `synthetic`, sur certains disques, contient un autre rendu (variantes s08, essais) qui n'est pas sur le dépôt.
BANC = "synthetic-cluster"


def assurer(jeu, objet, tier="d8", verite=False):
    """Rend l'objet lisible. `verite` : labels des matériaux, pour la notation seulement, jamais pour une méthode."""
    donnees.assurer(jeu, objet, tier, verite=verite)


@lru_cache(maxsize=None)
def assurer_spheres():
    """Les deux sphères de calibration de MARTINE et la calibration des LED, une fois par processus."""
    martine_donnees.assurer_spheres()
    if not commun.present("martine/calibration/lights", racine() / "martine/calibration/lights/anisotropic.json"):
        martine_donnees.assurer_element("calibration/lights")


def provenance(jeu, objets):
    """D'où viennent les données lues : révision du dépôt demandée et source de chaque élément téléchargé."""
    prefixes = tuple(f"{jeu}/{o}" for o in objets) + (f"{jeu}/commun", f"{jeu}/calibration", f"{jeu}/docs")
    sources = {m["cle"]: m["source"] for m in commun.marqueurs() if m["cle"].startswith(prefixes)}
    return {"revision_demandee": os.environ.get("MATSEG_HF_REVISION", "main"), "elements": sources}


def fiche_labels(objet):
    chemin = racine() / "martine" / objet / "verite" / "materiaux.json"
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else None


def labels_martine(objet, tier, points, version_min=1):
    """Matière publiée (0 à K-1) du point de vérité le plus proche de chaque point, -1 sans étiquette.

    Rend `None` si l'objet n'a pas de labels publiés d'au moins `version_min` : une version 0 est une préannotation
    non relue, pas une vérité terrain. Les points sont dans le repère du maillage scanné, comme `gt_pcd.npy`.
    """
    assurer("martine", objet, tier, verite=True)
    fiche = fiche_labels(objet)
    if fiche is None or fiche.get("version", 0) < version_min:
        return None, fiche
    base = racine() / "martine" / objet
    nuage = np.load(base / "gt" / "gt_pcd.npy")
    matiere = np.load(base / "verite" / "materiau_pcd.npy")[cKDTree(nuage).query(points, workers=-1)[1]].astype(int)
    return np.where((matiere >= 1) & (matiere <= len(fiche["materiaux"])), matiere - 1, -1), fiche

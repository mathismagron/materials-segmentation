"""Gestion des brouillons 3D de MARTINE. Les corrections humaines ont leur propre dossier."""

import json

import numpy as np
from scipy.spatial import cKDTree

from . import annotation

ANNOTATEUR = "preannotation"


def blocs(obj):
    for debut in range(0, len(obj.maillage.faces), 500_000):
        yield slice(debut, debut + 500_000)


def centres(obj, indices):
    triangles = obj.maillage.faces[indices]
    return np.asarray(obj.maillage.vertices)[triangles].mean(axis=1)


def faces_depuis_points(obj, valeurs):
    """Valeur du point de référence le plus proche du centre de chaque face."""
    arbre = cKDTree(np.load(obj.racine_objet / "gt" / "gt_pcd.npy"))
    faces = np.empty(len(obj.maillage.faces), valeurs.dtype)
    for bloc in blocs(obj):
        _, indices = arbre.query(centres(obj, bloc), workers=-1)
        faces[bloc] = valeurs[indices]
    return faces


def masque_martine(obj, propriete):
    return np.load(obj.racine_objet / "gt" / "challenges" / f"{propriete}.npy")


def ecrire(obj, faces, noms, doutes, methode, eloignees=None, *, annotateur=ANNOTATEUR, ignorer_dos=False):
    """Enregistre le brouillon. Une règle directe sur le maillage n'a pas de vue peinte de référence."""
    if faces.shape != (len(obj.maillage.faces),) or not np.array_equal(np.unique(faces), np.arange(1, len(noms) + 1)):
        raise ValueError("étiquettes incompatibles avec les faces ou la légende")
    if eloignees is None:
        eloignees = np.zeros(len(faces), bool)
    base = annotation.dossier(obj.jeu, obj.nom, annotateur)
    contenu = annotation.materiaux(obj.jeu, obj.nom, annotateur)
    contenu.update(materiaux=[{"nom": nom, "description": ""} for nom in noms], doutes=doutes,
                   methode=methode, statut="à relire")
    contenu["ignorer_dos"] = ignorer_dos
    base.mkdir(parents=True, exist_ok=True)
    (base / "materiaux.json").write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    np.save(base / "materiau_faces.npy", faces.astype(np.uint8, copy=False))
    np.save(base / "faces_eloignees.npy", eloignees)
    return dict(zip(noms, np.bincount(faces)[1:].tolist(), strict=True))

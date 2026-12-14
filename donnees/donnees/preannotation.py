"""Pré-annotation automatique des objets de MARTINE, à relire et corriger à la main (`docs/annotation.md`).

Deux sources, selon l'objet :

- les masques de propriétés de MARTINE (`gt/challenges/<propriété>.npy`, peints à la main sur les points de référence),
  reportés sur les faces du maillage
- des descripteurs photométriques agrégés sur toutes les vues : pour chaque petit voxel de la surface, le maximum, la
  médiane et la couleur des intensités sur toutes les poses et toutes les LED qui le voient

Le résultat s'écrit comme une annotation ordinaire, sous l'annotateur `preannotation`. Ce n'est pas une vérité : un
membre du groupe la reprend avec `annoter ... --depuis-3d preannotation`.
"""

import numpy as np
from scipy.spatial import cKDTree

from . import annotation, commun, geometrie, labels

ANNOTATEUR = "preannotation"


def faces_depuis_points(obj, valeurs, voisins=1):
    """Valeur de chaque face : celle du point de référence (`gt_pcd.npy`) le plus proche de son centre."""
    points = np.load(commun.racine() / obj.jeu / obj.nom / "gt" / "gt_pcd.npy")
    arbre = cKDTree(points)
    _, indices = arbre.query(obj.maillage.triangles_center, k=voisins, workers=-1)
    return valeurs[indices]


def masque_martine(obj, propriete):
    return np.load(commun.racine() / obj.jeu / obj.nom / "gt" / "challenges" / f"{propriete}.npy")


def descripteurs(obj, poses=None, pas=2, voxel=1.0):
    """Descripteurs par voxel de `voxel` mm, sur les pixels du masque pris tous les `pas` pixels.

    Rend les centres des voxels et, par voxel : luminance maximale et médiane sur toutes les observations (poses et
    LED), couleur moyenne normalisée des observations les plus claires, et nombre d'observations.
    """
    cles, lum, coul = [], [], []
    for k in poses if poses is not None else range(obj.n_poses):
        v, u = obj.pixels_masque(k, pas)
        faces, lieux = obj.lancer(k, v, u, points=True)
        touche = faces >= 0
        v, u, lieux = v[touche], u[touche], lieux[touche]
        noire = obj.noire(k)[v, u]
        valeurs = np.stack([obj.image(k, led)[v, u] - noire for led in range(geometrie.N_LED)])
        valeurs = np.maximum(valeurs, 0)
        luminance = valeurs.mean(2)
        cles.append(np.floor(lieux / voxel).astype(np.int64))
        lum.append(np.stack([luminance.max(0), np.median(luminance, 0)], 1))
        clair = valeurs[luminance.argmax(0), np.arange(len(v))]
        coul.append(clair / np.maximum(clair.sum(1, keepdims=True), 1e-9))
    cles, lum, coul = np.concatenate(cles), np.concatenate(lum), np.concatenate(coul)
    uniques, inverse = np.unique(cles, axis=0, return_inverse=True)
    n = len(uniques)
    maximum = np.zeros(n)
    np.maximum.at(maximum, inverse, lum[:, 0])
    somme_mediane = np.bincount(inverse, lum[:, 1], n)
    compte = np.bincount(inverse, minlength=n)
    couleur = np.stack([np.bincount(inverse, coul[:, c], n) for c in range(3)], 1) / compte[:, None]
    return {"centres": (uniques + 0.5) * voxel, "maximum": maximum, "mediane": somme_mediane / compte,
            "couleur": couleur, "compte": compte}


def lisser_voxels(centres, vrai, voisins=25):
    """Vote majoritaire d'un booléen sur les `voisins` voxels les plus proches. Rend 2 (vrai) ou 1 (faux)."""
    etiquettes = vrai.astype(np.uint8) + 1
    choix, _ = labels.vote_voisins(cKDTree(centres), etiquettes, centres, voisins)
    return choix


def faces_depuis_voxels(obj, centres, etiquettes, voisins=5):
    arbre = cKDTree(centres)
    faces = np.empty(len(obj.maillage.faces), np.uint8)
    tc = obj.maillage.triangles_center
    for debut in range(0, len(tc), 2_000_000):
        tranche = slice(debut, debut + 2_000_000)
        faces[tranche], _ = labels.vote_voisins(arbre, etiquettes, tc[tranche], voisins)
    return faces


def lisser(obj, faces, voisins=30, passes=1):
    """Vote majoritaire sur les `voisins` faces les plus proches : retire les îlots isolés."""
    tc = obj.maillage.triangles_center
    arbre = cKDTree(tc)
    for _ in range(passes):
        nouvelles = np.empty_like(faces)
        for debut in range(0, len(tc), 1_000_000):
            tranche = slice(debut, debut + 1_000_000)
            nouvelles[tranche], _ = labels.vote_voisins(arbre, faces, tc[tranche], voisins)
        faces = nouvelles
    return faces


def ecrire(obj, faces, noms, doutes, methode):
    """Écrit la pré-annotation comme l'annotation de `preannotation`, avec ses matériaux et ses doutes."""
    jeu, objet = obj.jeu, obj.nom
    import json

    contenu = annotation.materiaux(jeu, objet, ANNOTATEUR, noms)
    contenu["doutes"] = doutes
    contenu["methode"] = methode
    base = annotation.dossier(jeu, objet, ANNOTATEUR)
    (base / "materiaux.json").write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    np.save(base / "materiau_faces.npy", faces.astype(np.uint8))
    np.save(base / "faces_eloignees.npy", np.zeros(len(faces), bool))
    aires = obj.maillage.area_faces
    return {int(e): round(float(aires[faces == e].sum() / aires.sum()), 4) for e in np.unique(faces)}

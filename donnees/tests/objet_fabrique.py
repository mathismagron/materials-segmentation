"""Petit objet fabriqué pour les tests : une boîte de deux matières, 4 poses, 5 lumières, sans aucune donnée réelle."""

import json

import numpy as np
import trimesh
from PIL import Image

from donnees import annotation, geometrie, zones

JEU, OBJET, PROPOSITION = "essai", "boite", "claude"
TAILLE = (90, 120)


def camera(angle, distance=300.0, hauteur=120.0):
    """Caméra qui vise l'origine : rotation de la caméra vers le maillage, et centre."""
    C = np.array([distance * np.cos(angle), distance * np.sin(angle), hauteur])
    z = -C / np.linalg.norm(C)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z], 1), C


def fabriquer(racine):
    base = racine / JEU / OBJET
    base.mkdir(parents=True)
    maillage = trimesh.creation.box(extents=(60, 60, 60))
    for _ in range(5):
        maillage = maillage.subdivide()
    maillage.export(base / "boite.ply")
    h, w = TAILLE
    K = [[260.0, 0, w / 2], [0, 260.0, h / 2], [0, 0, 1]]
    poses = []
    for k, angle in enumerate([0.4, 0.4 + np.pi / 2, 0.4 + np.pi, 0.4 + 3 * np.pi / 2]):
        R, C = camera(angle)
        poses.append({"K": K, "R": R.tolist(), "C": C.tolist(), "masque": f"masque_{k}.png",
                      "images": [f"p{k}_l{i}.png" for i in range(5)]})
        Image.new("L", (w, h), 255).save(base / f"masque_{k}.png")
    (base / "objet.json").write_text(json.dumps({"maillage": "boite.ply", "poses": poses}))
    obj = geometrie.charger(JEU, OBJET, "d8")
    centres = np.asarray(obj.maillage.triangles_center)
    normales = np.asarray(obj.maillage.face_normals)
    haut = centres[:, 2] > 0
    for k in range(4):
        v, u = np.nonzero(np.ones(TAILLE, bool))
        faces = obj.lancer(k, v, u)
        ok = faces >= 0
        masque = np.zeros(TAILLE, np.uint8)
        masque[v[ok], u[ok]] = 255
        Image.fromarray(masque).save(base / f"masque_{k}.png")
        for i in range(5):
            lampe = np.array([np.cos(i), np.sin(i), 1.0]) / np.sqrt(2)
            image = np.zeros((*TAILLE, 3), np.uint8)
            clarte = 40 + 160 * np.maximum(normales[faces[ok]] @ lampe, 0)
            image[v[ok], u[ok]] = (clarte[:, None] * np.where(haut[faces[ok], None], [1, 0.4, 0.3], [0.3, 0.5, 1])).astype(np.uint8)
            Image.fromarray(image).save(base / f"p{k}_l{i}.png")
    return obj


LEGENDE = {
    "materiaux": [{"nom": "rouge", "description": ""}, {"nom": "bleu", "description": ""}], "annotateur": PROPOSITION,
    "tier": "d8", "ignorer_dos": True, "doutes": [],
    "zones": [
        {"id": 1, "nom": "haut", "statut": "sur", "matiere": "rouge"},
        {"id": 2, "nom": "bas", "statut": "sur", "matiere": "bleu"},
        {"id": 3, "nom": "bandeau", "statut": "sur", "matiere": "bleu", "finition": "polie", "question": "Même bleu ?",
         "reponses": [{"texte": "Oui, poli", "matiere": "bleu", "finition": "polie"}, "rouge"]},
        {"id": 4, "nom": "dessus", "statut": "incertain", "matiere": "rouge", "raison": "trop sombre",
         "reponses": ["rouge", "vert"], "vues": [{"pose": 1, "led": 2, "note": "essai"}]},
    ],
    "variantes": [{"nom": zones.FINITIONS_SEPAREES, "description": "", "fixee_le": "2026-12-26", "par_finition": True}],
}


def zones_vraies(obj):
    z = np.asarray(obj.maillage.triangles_center)[:, 2]
    dessus = np.asarray(obj.maillage.face_normals)[:, 2] > 0.5
    return np.where(dessus, 4, np.where(z > 0, 1, np.where(z > -10, 3, 2))).astype(np.uint8)


def point(obj, cible):
    """Face dont le centre est le plus proche de `cible`, décrite comme un point de paire."""
    i = int(np.argmin(np.linalg.norm(np.asarray(obj.maillage.triangles_center) - cible, axis=1)))
    normale = np.asarray(obj.maillage.face_normals)[i]
    centre = np.asarray(obj.maillage.triangles_center)[i]
    poses = [k for k in range(obj.n_poses) if (obj.C[k] - centre) @ normale > 0]
    return {"point": centre.tolist(), "normale": normale.tolist(), "poses": poses}


def proposer(obj):
    base = annotation.dossier(JEU, OBJET, PROPOSITION)
    base.mkdir(parents=True)
    faces = zones_vraies(obj)
    np.save(base / "zone_faces.npy", faces)
    np.save(base / "materiau_faces.npy", zones.materiau_faces(LEGENDE, faces))
    (base / "materiaux.json").write_text(json.dumps(LEGENDE), encoding="utf-8")
    haut, bas, bandeau = (point(obj, c) for c in ([30, 5, 20], [30, 5, -20], [30, 5, -5]))
    oppose = point(obj, [-30, 0, 20])
    paires = [{"id": 1, "a": haut, "b": bas, "reponse": "differente", "confiance": "sure", "raison": "couleur"},
              {"id": 2, "a": bas, "b": bandeau, "reponse": "meme_finition_differente", "confiance": "moyenne", "raison": ""},
              {"id": 3, "a": haut, "b": oppose, "reponse": "meme", "confiance": "sure", "raison": ""}]
    (base / "paires.json").write_text(json.dumps({"format": 1, "paires": paires}), encoding="utf-8")
    return faces

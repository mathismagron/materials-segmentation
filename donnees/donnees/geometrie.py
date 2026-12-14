"""Caméras, images et lancer de rayons sur le maillage d'un objet au format de MARTINE (`docs/martine.md`).

Conventions : `sfm.json` d'AliceVision, centre du premier pixel en (0, 0), maillage dans le repère des caméras à
`W = diag(1, -1, -1)` près. Un point du maillage `X` se voit dans la pose `k` en `pc = (X - C[k]) @ R[k]`.
"""

import json
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
from PIL import Image

from . import commun

W = np.diag([1.0, -1.0, -1.0])
N_LED = 30
PAQUET_RAYONS = 400_000


@dataclass
class Objet:
    jeu: str
    nom: str
    tier: str
    dossier: Path
    R: np.ndarray
    C: np.ndarray
    f: float
    cx: float
    cy: float
    largeur: int
    hauteur: int

    @property
    def n_poses(self):
        return len(self.R)

    @property
    def racine_objet(self):
        return commun.racine() / self.jeu / self.nom

    @cached_property
    def maillage(self):
        import trimesh

        return trimesh.load(self.racine_objet / "gt" / "gt.ply", process=False)

    @cached_property
    def rayons(self):
        from trimesh.ray.ray_pyembree import RayMeshIntersector

        return RayMeshIntersector(self.maillage)

    def masque(self, k):
        return np.asarray(Image.open(self.dossier / "masks" / f"pose_{k:02d}.png").convert("L")) > 127

    def image(self, k, led):
        return lire_exr(self.dossier / "images" / f"pose_{k:02d}" / f"lighting_{led:02d}.exr")

    def noire(self, k):
        return lire_exr(self.dossier / "dark" / f"pose_{k:02d}.exr")

    def directions(self, k, v, u):
        locales = np.stack([(u - self.cx) / self.f, (v - self.cy) / self.f, np.ones(len(u))], axis=1)
        return locales @ self.R[k].T

    def lancer(self, k, v, u, points=False):
        """Face touchée par le rayon du centre de chaque pixel (`v` ligne, `u` colonne), -1 si aucune.

        Avec `points`, rend aussi le point touché (NaN si aucun).
        """
        faces = np.full(len(u), -1, np.int64)
        lieux = np.full((len(u), 3), np.nan) if points else None
        for debut in range(0, len(u), PAQUET_RAYONS):
            tranche = slice(debut, debut + PAQUET_RAYONS)
            d = self.directions(k, v[tranche], u[tranche])
            o = np.broadcast_to(self.C[k], d.shape)
            if points:
                lieu, rayon, face = self.rayons.intersects_location(o, d, multiple_hits=False)
                faces[debut + rayon] = face
                lieux[debut + rayon] = lieu
            else:
                faces[tranche] = self.rayons.intersects_first(o, d)
        return (faces, lieux) if points else faces

    def pixels_masque(self, k, pas=1):
        masque = self.masque(k)
        if pas > 1:
            grille = np.zeros_like(masque)
            grille[::pas, ::pas] = True
            masque &= grille
        v, u = np.nonzero(masque)
        return v, u


def lire_exr(chemin):
    import OpenEXR

    return OpenEXR.File(str(chemin)).channels()["RGB"].pixels.astype(np.float32)


def charger(jeu, nom, tier="d8"):
    dossier = commun.racine() / jeu / nom / "mvps" / tier
    sfm = json.loads((dossier / "sfm.json").read_text())
    transformations = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
    n = len(vues)
    assert sorted(vues) == list(range(n))
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == vues[0]["intrinsicId"])
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    R = np.stack([W @ np.array(transformations[vues[k]["poseId"]]["rotation"], float).reshape(3, 3) for k in range(n)])
    C = np.stack([W @ np.array(transformations[vues[k]["poseId"]]["center"], float) for k in range(n)])
    return Objet(
        jeu=jeu, nom=nom, tier=tier, dossier=dossier, R=R, C=C,
        f=float(intr["focalLength"]) * largeur / float(intr["sensorWidth"]),
        cx=largeur / 2 + float(intr["principalPoint"][0]),
        cy=hauteur / 2 + float(intr["principalPoint"][1]),
        largeur=largeur, hauteur=hauteur,
    )

"""Caméras, images et lancer de rayons sur le maillage d'un objet au format de MARTINE (`docs/martine.md`).

Conventions : `sfm.json` d'AliceVision, centre du premier pixel en (0, 0), maillage dans le repère des caméras à
`W = diag(1, -1, -1)` près. Un point du maillage `X` se voit dans la pose `k` en `pc = (X - C[k]) @ R[k]`.

Un objet d'un autre jeu se décrit par un fichier `objet.json` dans son dossier (`ObjetLibre`), sans copier ses images.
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
MEDIANE = 50.0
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
    def n_led(self):
        return N_LED

    @property
    def centile_sans_reflets(self):
        """Rang, parmi les lampes, de la valeur affichée « sans reflets ». La médiane, tant que la plupart des lampes éclairent ce qu'on voit."""
        return MEDIANE

    def sans_reflets(self, images):
        """Valeur de chaque pixel sans ses reflets, d'après ses `images` sous plusieurs lampes (lampe, ligne, colonne, canal)."""
        if self.centile_sans_reflets == MEDIANE:
            return np.median(images, axis=0)
        rang = round(self.centile_sans_reflets / 100 * (len(images) - 1))
        return np.partition(np.asarray(images), rang, axis=0)[rang]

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

    def fichiers_geometrie(self):
        """Fichiers qui décident de ce que voit chaque pose : caméras, maillage, masques."""
        return [self.dossier / "sfm.json", self.racine_objet / "gt" / "gt.ply",
                *(self.dossier / "masks" / f"pose_{k:02d}.png" for k in range(self.n_poses))]

    def fichiers_images(self, k):
        return [self.dossier / "dark" / f"pose_{k:02d}.exr", self.dossier / "masks" / f"pose_{k:02d}.png",
                *(self.dossier / "images" / f"pose_{k:02d}" / f"lighting_{led:02d}.exr" for led in range(self.n_led))]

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

    def projeter(self, k, points):
        """Ligne, colonne (réelles) et profondeur des points du maillage dans la pose `k`."""
        pc = (np.asarray(points, np.float64) - self.C[k]) @ self.R[k]
        z = np.where(np.abs(pc[:, 2]) < 1e-9, 1e-9, pc[:, 2])
        return self.f * pc[:, 1] / z + self.cy, self.f * pc[:, 0] / z + self.cx, pc[:, 2]

    def focales(self):
        """Focale de chaque pose, en pixels."""
        return np.full(self.n_poses, float(self.f))

    def pixels_masque(self, k, pas=1):
        masque = self.masque(k)
        if pas > 1:
            grille = np.zeros_like(masque)
            grille[::pas, ::pas] = True
            masque &= grille
        v, u = np.nonzero(masque)
        return v, u


class ObjetLibre(Objet):
    """Objet d'un jeu quelconque, décrit par `<jeu>/<objet>/objet.json` :

        {"maillage": "mesh.ply", "gamma": 1.0, "poses": [
            {"K": [[fx, 0, cx], [0, fy, cy], [0, 0, 1]], "R": 3 x 3, "C": [x, y, z],
             "images": ["une par lumière"], "masque": "...", "noire": "facultative"}]}

    `R` va du repère de la caméra (x à droite, y vers le bas, z vers l'avant) à celui du maillage, `C` est le centre de
    la caméra dans celui du maillage. Chaque pose peut avoir ses propres paramètres. Les chemins partent du dossier de
    l'objet. `gamma` vaut 1 pour des images linéaires, 2.2 pour des PNG ou des JPEG ordinaires. Quand les lampes entourent l'objet, la moitié
    d'entre elles laisse dans l'ombre ce que voit une caméra : `centile_sans_reflets` (80 par exemple) remplace alors la médiane.

    `deformation` (facultatif) : fichier npz des petits décalages entre chaque photo et le maillage (`recalage.deformer`). Un maillage reconstruit
    aplatit les creux et les bosses, donc ce qu'il projette glisse de quelques pixels selon l'angle, d'un endroit à l'autre de la photo.
    """

    @classmethod
    def lire(cls, jeu, nom, tier):
        base = commun.racine() / jeu / nom
        contenu = json.loads((base / "objet.json").read_text(encoding="utf-8"))
        poses = contenu["poses"]
        if len({len(p["images"]) for p in poses}) != 1:
            raise ValueError(f"{nom} : toutes les poses doivent avoir le même nombre d'images")
        K = np.array([p["K"] for p in poses], float)
        with Image.open(base / poses[0]["masque"]) as masque:
            largeur, hauteur = masque.size
        obj = cls(jeu=jeu, nom=nom, tier=tier, dossier=base, R=np.array([p["R"] for p in poses], float),
                  C=np.array([p["C"] for p in poses], float), f=float(K[0, 0, 0]), cx=float(K[0, 0, 2]),
                  cy=float(K[0, 1, 2]), largeur=largeur, hauteur=hauteur)
        obj.contenu, obj.K = contenu, K
        return obj

    @property
    def n_led(self):
        return len(self.contenu["poses"][0]["images"])

    @cached_property
    def deformation(self):
        """Une grille (ligne, colonne, 2) par pose et son pas en pixels, ou `None`. Un pixel plus sa valeur tombe là où le maillage se projette."""
        if not self.contenu.get("deformation"):
            return None
        with np.load(self.dossier / self.contenu["deformation"]) as z:
            return [z[f"pose_{k:02d}"].astype(np.float64) for k in range(self.n_poses)], float(z["pas"])

    def _glisser(self, k, v, u):
        grilles, pas = self.deformation
        g = grilles[k]
        y, x = np.clip(np.asarray(v) / pas, 0, g.shape[0] - 1.001), np.clip(np.asarray(u) / pas, 0, g.shape[1] - 1.001)
        i, j = y.astype(np.int64), x.astype(np.int64)
        a, b = (y - i)[:, None], (x - j)[:, None]
        d = (g[i, j] * (1 - b) + g[i, j + 1] * b) * (1 - a) + (g[i + 1, j] * (1 - b) + g[i + 1, j + 1] * b) * a
        return d[:, 0], d[:, 1]

    @property
    def centile_sans_reflets(self):
        return float(self.contenu.get("centile_sans_reflets", MEDIANE))

    @cached_property
    def maillage(self):
        import trimesh

        return trimesh.load(self.dossier / self.contenu["maillage"], process=False, force="mesh")

    def fichiers_geometrie(self):
        extra = [self.dossier / self.contenu["deformation"]] if self.contenu.get("deformation") else []
        return [self.dossier / "objet.json", self.dossier / self.contenu["maillage"], *extra,
                *(self.dossier / p["masque"] for p in self.contenu["poses"])]

    def fichiers_images(self, k):
        p = self.contenu["poses"][k]
        noms = [p["masque"], *p["images"], *([p["noire"]] if p.get("noire") else [])]
        return [self.dossier / "objet.json", *(self.dossier / n for n in noms)]

    def masque(self, k):
        return np.asarray(Image.open(self.dossier / self.contenu["poses"][k]["masque"]).convert("L")) > 127

    def image(self, k, led):
        return lire_image(self.dossier / self.contenu["poses"][k]["images"][led], self.contenu.get("gamma", 1.0))

    def noire(self, k):
        chemin = self.contenu["poses"][k].get("noire")
        if not chemin:
            return np.zeros((*self.masque(k).shape, 3), np.float32)
        return lire_image(self.dossier / chemin, self.contenu.get("gamma", 1.0))

    def directions(self, k, v, u):
        K = self.K[k]
        if self.deformation is not None:
            dv, du = self._glisser(k, v, u)
            v, u = v + dv, u + du
        locales = np.stack([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], np.ones(len(u))], axis=1)
        return locales @ self.R[k].T

    def projeter(self, k, points):
        K = self.K[k]
        pc = (np.asarray(points, np.float64) - self.C[k]) @ self.R[k]
        z = np.where(np.abs(pc[:, 2]) < 1e-9, 1e-9, pc[:, 2])
        v, u = K[1, 1] * pc[:, 1] / z + K[1, 2], K[0, 0] * pc[:, 0] / z + K[0, 2]
        if self.deformation is not None:
            v0, u0 = v, u
            for _ in range(3):  # le décalage varie lentement : trois tours suffisent à l'inverser
                dv, du = self._glisser(k, v, u)
                v, u = v0 - dv, u0 - du
        return v, u, pc[:, 2]

    def focales(self):
        return self.K[:, 0, 0]


def lire_image(chemin, gamma=1.0):
    """Image linéaire, 3 canaux, en float32. EXR, ou PNG, JPEG et TIFF en 8 ou 16 bits."""
    if str(chemin).lower().endswith(".exr"):
        return lire_exr(chemin)
    with Image.open(chemin) as image:
        valeurs = np.asarray(image)
    maximum = 65535.0 if valeurs.dtype.itemsize > 1 else 255.0
    valeurs = valeurs.astype(np.float32) / maximum
    if valeurs.ndim == 2:
        valeurs = np.repeat(valeurs[..., None], 3, axis=2)
    return valeurs[..., :3] ** gamma


def lire_exr(chemin):
    import OpenEXR

    return OpenEXR.File(str(chemin)).channels()["RGB"].pixels.astype(np.float32)


def charger(jeu, nom, tier="d8"):
    if (commun.racine() / jeu / nom / "objet.json").exists():
        return ObjetLibre.lire(jeu, nom, tier)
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

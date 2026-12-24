"""Chemins, lecture de MARTINE et fichiers EXR, communs à tout le banc."""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import OpenEXR

W = np.diag([1.0, -1.0, -1.0])
N_LED = 30
OBJET_MODELE = "rock"
TIER = "d8"
MARGES_FOND_PX = {"d8": 18, "d4": 37}
MARGE_FOND_PX = MARGES_FOND_PX[TIER]


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"])


def martine():
    return racine() / "martine"


def synthetique():
    """Dossier du banc sous la racine : `synthetic` par défaut, `MATSEG_BANC` pour un autre (`synthetic-cluster`)."""
    return racine() / os.environ.get("MATSEG_BANC", "synthetic")


def sources():
    return synthetique() / "sources"


def lire_exr(chemin):
    """Image RVB, ou dictionnaire des canaux d'un EXR multicouche. Blender 5 écrit le multicouche en plusieurs
    parties (une par passe) : toutes sont lues."""
    canaux = {}
    for partie in OpenEXR.File(str(chemin)).parts:
        canaux.update(partie.channels)
    if "RGB" in canaux:
        return canaux["RGB"].pixels.astype(np.float32)
    return {nom: c.pixels.astype(np.float32) for nom, c in canaux.items()}


def ecrire_exr(chemin, image, demi=True):
    image = np.ascontiguousarray(image, np.float16 if demi else np.float32)
    entete = {"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage}
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    if image.ndim == 3:
        canaux = {"RGB": image}
    else:
        canaux = {"Y": image}
    with OpenEXR.File(entete, canaux) as f:
        f.write(str(chemin))


@dataclass
class Cameras:
    R: np.ndarray
    C: np.ndarray
    f: float
    cx: float
    cy: float
    largeur: int
    hauteur: int
    focale_mm: float
    capteur_mm: float
    pp: tuple


def marge_fond(tier):
    return MARGES_FOND_PX[tier]


def facteur_tier(tier):
    """Rapport de résolution entre `tier` et d8 : 1 en d8, 2 en d4, 4 en d2."""
    return 8 // int(tier[1:])


def intrinseques_tier(intr, tier):
    """Intrinsèques d'un sfm.json en d8 passées à `tier`. MARTINE sous-échantillonne par blocs avec le centre du
    premier pixel en (0, 0) : x_d4 = 2 x_d8 + 0,5, donc point principal (décalage au centre) 2 pp + 0,5. Vérifié à
    l'identique sur les sfm.json de lego en d8 et en d4 (poses égales)."""
    s = facteur_tier(tier)
    sortie = dict(intr)
    sortie["width"] = str(int(intr["width"]) * s)
    sortie["height"] = str(int(intr["height"]) * s)
    sortie["principalPoint"] = [repr(s * float(p) + (s - 1) / 2) for p in intr["principalPoint"]]
    return sortie


def lire_sfm(chemin, retournement_w=True, tier=None):
    """Caméras d'un sfm.json de MARTINE, dans le repère du maillage si `retournement_w`. Avec `tier`, le sfm.json est
    supposé en d8 et ses intrinsèques sont passées à cette résolution."""
    sfm = json.loads(Path(chemin).read_text(encoding="utf-8"))
    if tier is not None:
        sfm["intrinsics"] = [intrinseques_tier(i, tier) for i in sfm["intrinsics"]]
    transformations = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
    n = len(vues)
    assert sorted(vues) == list(range(n))
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == vues[0]["intrinsicId"])
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    M = W if retournement_w else np.eye(3)
    R = np.stack([M @ np.array(transformations[vues[k]["poseId"]]["rotation"], float).reshape(3, 3) for k in range(n)])
    C = np.stack([M @ np.array(transformations[vues[k]["poseId"]]["center"], float) for k in range(n)])
    pp = tuple(float(x) for x in intr["principalPoint"])
    focale, capteur = float(intr["focalLength"]), float(intr["sensorWidth"])
    return Cameras(R, C, focale * largeur / capteur, largeur / 2 + pp[0], hauteur / 2 + pp[1], largeur, hauteur,
                   focale, capteur, pp)


def lire_leds(modele="anisotropic", base=None):
    base = martine() if base is None else base
    leds = json.loads((base / "calibration" / "lights" / f"{modele}.json").read_text(encoding="utf-8"))["leds"]
    assert [d["index"] for d in leds] == list(range(N_LED))
    return {
        "position": np.array([d["position"] for d in leds], float),
        "axe": np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], float),
        "mu": np.array([d.get("mu", 0.0) for d in leds], float),
        "I0": np.array([d["I0"] for d in leds], float),
    }


def cameras_banc(tier):
    """Caméras du banc : celles de rock en d8, passées à `tier`."""
    return lire_sfm(martine() / OBJET_MODELE / "mvps" / "d8" / "sfm.json", tier=tier)


def dossier_vue(verite, desc, k):
    """Cartes de vérité d'une pose : `verite/<tier>/pose_KK` pour les scènes rangées par résolution, sinon
    `verite/pose_KK` (12 scènes d8 publiées avant le passage en d4)."""
    if desc.get("verite_par_tier"):
        return Path(verite) / desc["tier"] / f"pose_{k:02d}"
    return Path(verite) / f"pose_{k:02d}"


def bruit_tier(reglages, tier):
    """Bruit de capteur (a, b, décalage de l'image noire) à la résolution `tier`."""
    if tier == reglages.get("tier", "d8"):
        return reglages["bruit"]
    return reglages["bruit_par_tier"][tier]


def normer(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def projeter(cam, k, points):
    pc = (points - cam.C[k]) @ cam.R[k]
    with np.errstate(divide="ignore", invalid="ignore"):
        xy = cam.f * pc[:, :2] / pc[:, 2:3] + [cam.cx, cam.cy]
    return xy, pc[:, 2]


def eclairement(cam, leds, k, points):
    """E = I0 max(0, a·(−l))^mu / d² et direction l du point vers chaque LED, à la pose k. Formes [P, 30]."""
    sources_ = cam.C[k] + leds["position"] @ cam.R[k].T
    axes = leds["axe"] @ cam.R[k].T
    l = sources_[None] - points[:, None]
    d = np.linalg.norm(l, axis=-1)
    l = l / d[..., None]
    E = leds["I0"] * np.clip(-(l * axes).sum(-1), 0, None) ** leds["mu"] / d**2
    return E, l, d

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
MARGE_FOND_PX = 18


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"])


def martine():
    return racine() / "martine"


def synthetique():
    return racine() / "synthetic"


def sources():
    return synthetique() / "sources"


def lire_exr(chemin):
    canaux = OpenEXR.File(str(chemin)).channels()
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


def lire_sfm(chemin, retournement_w=True):
    """Caméras d'un sfm.json de MARTINE, dans le repère du maillage si `retournement_w`."""
    sfm = json.loads(Path(chemin).read_text(encoding="utf-8"))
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

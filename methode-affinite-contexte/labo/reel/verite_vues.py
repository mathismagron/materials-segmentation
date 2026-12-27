"""Projette la vérité par face d'un objet mesuré de Bonn 2012 dans ses vues, au format des autres objets (`<objet>/verite/d8/pose_XX/materiau.png`).

    python -m labo.reel.verite_vues <objet rendu par btf2012> <vérité par face>
"""

import argparse
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from labo.reel.noter_mesure import ObjetRendu

INCERTAIN = 255


def carte(scene, k, materiau):
    """Matière de chaque pixel de la vue `k` : 0 hors de l'objet, 255 sur une face incertaine."""
    m = scene.masque(k)
    y, x = np.nonzero(m)
    d = np.stack([x, y, np.ones(len(x))], 1) @ np.linalg.inv(scene.K[k]).T @ scene.R[k].T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    face, _ = scene.rayons.premier(np.broadcast_to(scene.C[k], d.shape), d)
    s = np.zeros(m.shape, np.uint8)
    s[y, x] = np.where(face >= 0, np.where(materiau[face] > 0, materiau[face], INCERTAIN), INCERTAIN)
    return s


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("objet", type=Path)
    p.add_argument("verite", type=Path)
    a = p.parse_args()
    scene, materiau, sortie = ObjetRendu(a.objet), np.load(a.verite / "materiau_faces.npy"), a.objet / "verite"
    sortie.mkdir(exist_ok=True)
    shutil.copy(a.verite / "materiaux.json", sortie)
    for k in range(len(scene.poses)):
        (d := sortie / "d8" / f"pose_{k:02d}").mkdir(parents=True, exist_ok=True)
        Image.fromarray(carte(scene, k, materiau)).save(d / "materiau.png")
    print(len(scene.poses), "vues")

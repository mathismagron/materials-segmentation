"""Une copie simulée prend la place d'une vraie photo, à la lecture : mêmes masques, mêmes caméras, mêmes lampes, seules les valeurs des pixels changent.

Une copie est un dossier `<racine>/<version>/<objet>/` avec, par pose, `pose_XX.npz` : `cadre` (y0, y1, x0, x1) et `I` [LED, h, w, 3] float16, au format de `Scene.pile` (valeurs de capteur, noir retiré).
La variable `JUMEAU` donne `<racine>/<version>`. Une pose absente est une erreur : lire la vraie photo à sa place mêlerait le vrai et la copie.
"""

import functools
from pathlib import Path

import numpy as np


def _pile(dossier, sature, k, cadre):
    with np.load(dossier / f"pose_{k:02d}.npz") as z:
        (a0, a1, b0, b1), I = z["cadre"], z["I"]
    y0, y1, x0, x1 = cadre
    s = np.zeros((len(I), y1 - y0, x1 - x0, 3), np.float32)
    h0, h1, g0, g1 = max(y0, a0), min(y1, a1), max(x0, b0), min(x1, b1)
    if h1 > h0 and g1 > g0:
        s[:, h0 - y0:h1 - y0, g0 - x0:g1 - x0] = I[:, h0 - a0:h1 - a0, g0 - b0:g1 - b0]
    return s, sature(s)


def brancher(scene, racine):
    """Remplace `scene.pile`. Le drapeau de saturation suit la règle du jeu d'origine."""
    d = Path(racine) / scene.nom
    if not d.exists():
        raise FileNotFoundError(f"aucune copie de {scene.nom} dans {racine}")
    if getattr(scene, "coupe", False):
        sature = lambda s: (s / scene.plafond[:, None, None]).max(-1)
    elif hasattr(scene, "plafond"):
        sature = lambda s: np.zeros(s.shape[:3], np.float32)
    else:
        sature = lambda s: s.max(-1)
    scene.pile = functools.partial(_pile, d, sature)
    return scene


def ecrire(dossier, k, cadre, I):
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    f = dossier / f"pose_{k:02d}.npz"
    np.savez(f.with_suffix(".tmp.npz"), cadre=np.asarray(cadre), I=np.asarray(I, np.float16))
    f.with_suffix(".tmp.npz").replace(f)

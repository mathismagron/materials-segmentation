"""Lecture de DiLiGenT-MV, pour essayer la méthode sur un autre dispositif que MARTINE (P8, E037).

Cinq objets réels, 20 vues, 96 lumières lointaines (Li et al., https://arxiv.org/abs/2001.06659, CC BY-SA 4.0). Le jeu n'a pas
d'étiquettes de matière. Lire ses PNG 16 bits en couleur demande `opencv-python-headless`, absent des dépendances.

    python -m affinite_contexte.diligent_mv <dossier mvpmsData> bear --poses 0 10 --sortie runs/caches
"""

import argparse
import itertools
from pathlib import Path

import numpy as np

from .calibration import echelle_rvb
from .extraction import extraire
from .lecture import Rayons, Scene, lire_ply

LOIN_MM = 1e5  # une lumière lointaine est une LED placée à 100 m, d'intensité proportionnelle au carré de la distance
OBJETS = ("bear", "buddha", "cow", "pot2", "reading")


class SceneDiligent(Scene):
    """Une vue par dossier `view_XX`. Les images sont divisées par l'intensité de chaque lumière, donc égales à albédo x n.l."""

    def _fichier(self, k, nom):
        return self.dossier / f"view_{k + 1:02d}" / nom

    def masque(self, k):
        import cv2

        m = cv2.imread(str(self._fichier(k, "mask.png")), cv2.IMREAD_UNCHANGED)
        return m.reshape(*m.shape[:2], -1).max(-1) > 127

    def pile(self, k, cadre):
        import cv2

        if k not in self._cache:
            images = [cv2.imread(str(self._fichier(k, f"{j + 1:03d}.png")), cv2.IMREAD_UNCHANGED)[..., ::-1]
                      for j in range(len(self.leds["I0"]))]
            brut = np.stack(images).astype(np.float32)
            if brut.max() < 256:
                raise ValueError("images lues sur 8 bits : il faut un lecteur de PNG 16 bits")
            self._cache.clear()
            self._cache[k] = brut / 65535
        y0, y1, x0, x1 = cadre
        brut = self._cache[k][:, y0:y1, x0:x1]
        intensite = np.loadtxt(self._fichier(k, "light_intensities.txt")).astype(np.float32)
        capteur = np.array(echelle_rvb(), np.float32)  # la méthode attend des mesures dans l'échelle du capteur de MARTINE
        return brut / intensite[:, None, None] / np.float32(np.pi) * capteur, brut.max(-1)


def _accord(scene, n=3000):
    """Corrélation médiane, pixel par pixel, entre l'intensité et n.l avec les normales du maillage."""
    y, x = np.nonzero(scene.masque(0))
    i = np.random.default_rng(0).choice(len(y), min(n, len(y)), replace=False)
    y, x = y[i], x[i]
    d = np.stack([(x - scene.cx) / scene.f, (y - scene.cy) / scene.f, np.ones(len(x))], 1) @ scene.R[0].T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    face, _ = scene.rayons.premier(np.broadcast_to(scene.C[0], d.shape), d)
    vu = face >= 0
    normales = scene.rayons.normales(face[vu])
    normales[(normales * d[vu]).sum(1) > 0] *= -1
    vers = scene.leds["pos"] @ scene.R[0].T
    vers /= np.linalg.norm(vers, axis=1, keepdims=True)
    mesure = scene.pile(0, (0, scene.hauteur, 0, scene.largeur))[0].mean(-1)[:, y[vu], x[vu]].T
    attendu = (normales @ vers.T).clip(0)
    a, b = (v - v.mean(1, keepdims=True) for v in (mesure, attendu))
    return float(np.median((a * b).sum(1) / np.sqrt((a * a).sum(1) * (b * b).sum(1) + 1e-12)))


def charger(dossier, objet):
    """Scène prête pour `extraire`. Le sens des axes de lumière est celui qui explique le mieux les images."""
    from scipy.io import loadmat

    base = Path(dossier) / f"{objet}PNG"
    m = loadmat(base / "Calib_Results.mat")
    R = np.stack([m[f"Rc_{i}"].T for i in range(1, 21)])
    C = np.stack([-m[f"Rc_{i}"].T @ m[f"Tc_{i}"].ravel() for i in range(1, 21)])
    sommets, faces = lire_ply(base / "mesh_Gt.ply")
    centre = sommets.mean(0).astype(float)
    directions = np.loadtxt(base / "view_01/light_directions.txt")  # les mêmes à toutes les vues, dans le repère de la caméra
    devant = np.array([0, 0, np.linalg.norm(C[0] - centre)])
    rayons = Rayons(sommets, faces)
    scenes = []
    for sx, sy in itertools.product((1, -1), (1, -1)):
        d = directions * [sx, sy, -1.0]
        leds = {"pos": devant + LOIN_MM * d, "axe": -d, "mu": np.zeros(len(d)), "I0": np.full(len(d), LOIN_MM**2)}
        scenes.append(SceneDiligent(
            nom=f"dmv-{objet}", R=R, C=C, f=float((m["KK"][0, 0] + m["KK"][1, 1]) / 2), cx=float(m["KK"][0, 2]),
            cy=float(m["KK"][1, 2]), largeur=612, hauteur=512, leds=leds, exclues=np.zeros((20, len(d)), bool), rayons=rayons,
            poses=list(range(20)), centre=centre, dossier=base, haut=np.zeros(3)))
    return max(scenes, key=_accord)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("objet", choices=OBJETS)
    p.add_argument("--poses", type=int, nargs="+", default=[0])
    p.add_argument("--sortie", type=Path, default=Path("runs/caches"))
    a = p.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    scene = charger(a.dossier, a.objet)
    for k in a.poses:
        c = extraire(scene, k)
        np.savez(a.sortie / f"dmv-{a.objet}_d8_p{k:02d}_v8.npz", **c)
        print(a.objet, k, c["forme"].tolist(), len(c["cellules"]), "cellules")

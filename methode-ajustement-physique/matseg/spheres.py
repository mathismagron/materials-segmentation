"""Sphères de calibration de MARTINE (mate et brillante) : images réduites, scène et table de mesures.

Les sphères ne sont livrées qu'en pleine résolution (9 568 × 6 376). On découpe chaque vue autour du masque et on la
réduit d'un facteur 4 par moyenne de blocs, à l'échelle d'un objet en d4. La géométrie est exacte : sphère ajustée
de `sphere.json`, normales analytiques. La table a le même format que celle des objets (`mesures-par-point.md`).
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import matplotlib.image as mpimg
import numpy as np
import trimesh
from trimesh.ray.ray_pyembree import RayMeshIntersector

from matseg.mesures import LED_EXCLUE, N_LED, NL_NEGATIF, OMBRE, SATURE, Scene, lire_exr, racine, rassembler

FACTEUR = 4
MARGE = 64  # pixels pleine résolution autour du masque
RAYON_MM = {"lambertian": 60.5 / 2, "specular": 60.2 / 2}  # diamètres nominaux (README des sphères)


def source(cas):
    from matseg.sources import assurer_spheres

    assurer_spheres()
    return racine() / "martine" / "calibration" / "spheres" / cas / "d1"


def dossier_reduit(cas):
    return racine() / "derived" / "spheres" / f"{cas}_d{FACTEUR}"


def reduire(x):
    h, w = x.shape[0] // FACTEUR * FACTEUR, x.shape[1] // FACTEUR * FACTEUR
    x = x[:h, :w].astype(np.float32)
    return x.reshape(h // FACTEUR, FACTEUR, w // FACTEUR, FACTEUR, *x.shape[2:]).mean((1, 3))


def preparer(cas):
    """Découpe et réduit les 20 vues : un .npz par vue (30 images, image noire, masque, origine du cadre réduit)."""
    sortie = dossier_reduit(cas)
    sortie.mkdir(parents=True, exist_ok=True)
    for vue in range(20):
        chemin = sortie / f"vue_{vue:02d}.npz"
        if chemin.exists():
            continue
        masque = mpimg.imread(source(cas) / "masks" / f"view_{vue:02d}.png") > 0.5
        y, x = np.nonzero(masque)
        x0, y0 = (max(int(c.min()) - MARGE, 0) // FACTEUR * FACTEUR for c in (x, y))
        x1, y1 = (min(int(c.max()) + MARGE, n - 1) for c, n in ((x, masque.shape[1]), (y, masque.shape[0])))
        cadre = np.s_[y0 : y1 + 1, x0 : x1 + 1]
        lire = lambda led: reduire(lire_exr(source(cas) / "images" / f"view_{vue:02d}" / f"lighting_{led:02d}.exr")[cadre])
        with ThreadPoolExecutor(4) as fils:
            images = np.stack(list(fils.map(lire, range(N_LED))))
        noire = reduire(lire_exr(source(cas) / "dark" / f"view_{vue:02d}.exr")[cadre])
        np.savez(chemin, images=images.astype(np.float16), noire=noire.astype(np.float16), masque=reduire(masque[cadre]) > 0.5, origine=np.array([x0, y0]) // FACTEUR)
        print(chemin, images.shape, flush=True)


@lru_cache(maxsize=2)
def _vue(cas, k):
    return dict(np.load(dossier_reduit(cas) / f"vue_{k:02d}.npz"))


@dataclass
class SceneSphere(Scene):
    cas: str = ""
    centre: np.ndarray = None
    rayon: float = 0.0

    def _coller(self, valeurs, k):
        z = _vue(self.cas, k)
        toile = np.zeros((self.hauteur, self.largeur, *valeurs.shape[2:]), valeurs.dtype)
        x0, y0 = z["origine"]
        toile[y0 : y0 + valeurs.shape[0], x0 : x0 + valeurs.shape[1]] = valeurs
        return toile

    def masque(self, k):
        return self._coller(_vue(self.cas, k)["masque"], k)

    def image(self, k, led):
        return self._coller(_vue(self.cas, k)["images"][led].astype(np.float32), k)

    def noire(self, k):
        return self._coller(_vue(self.cas, k)["noire"].astype(np.float32), k)


def charger_scene_sphere(cas):
    """Caméras en mm (échelle tirée du rayon nominal), LED calibrées, maillage d'une icosphère sur la sphère ajustée."""
    sfm = json.loads((source(cas) / "sfm.json").read_text())
    ajuste = json.loads((source(cas) / ".." / "sphere.json").read_text())
    echelle = RAYON_MM[cas] / ajuste["radius"]
    poses = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    ids = [v["poseId"] for v in sorted(ajuste["views"], key=lambda v: v["view"])]
    R = np.stack([np.array(poses[i]["rotation"], float).reshape(3, 3) for i in ids])
    C = np.stack([np.array(poses[i]["center"], float) for i in ids]) * echelle
    intr = sfm["intrinsics"][0]
    assert len(sfm["intrinsics"]) == 1
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    f = float(intr["focalLength"]) * largeur / float(intr["sensorWidth"])
    cx, cy = largeur / 2 + float(intr["principalPoint"][0]), hauteur / 2 + float(intr["principalPoint"][1])
    leds = json.loads((racine() / "martine" / "calibration" / "lights" / "anisotropic.json").read_text())["leds"]
    assert [d["index"] for d in leds] == list(range(N_LED))
    centre, rayon = np.array(ajuste["centre"]) * echelle, RAYON_MM[cas]
    maillage = trimesh.creation.icosphere(subdivisions=6, radius=rayon)
    maillage.apply_translation(centre)
    return SceneSphere(
        objet=f"sphere_{cas}",
        dossier=dossier_reduit(cas),
        R=R,
        C=C,
        f=f / FACTEUR,
        cx=(cx - (FACTEUR - 1) / 2) / FACTEUR,
        cy=(cy - (FACTEUR - 1) / 2) / FACTEUR,
        largeur=largeur // FACTEUR,
        hauteur=hauteur // FACTEUR,
        led_pos=np.array([d["position"] for d in leds]),
        led_axe=np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds]),
        led_mu=np.array([d.get("mu", 0.0) for d in leds]),
        led_i0=np.array([d["I0"] for d in leds]),
        exclues=np.zeros((len(ids), N_LED), bool),
        maillage=maillage,
        rayons=RayMeshIntersector(maillage),
        cas=cas,
        centre=centre,
        rayon=rayon,
    )


def dossier_table_sphere(cas, n_points):
    return racine() / "derived" / "mesures" / f"sphere_{cas}_d{FACTEUR}_{n_points}"


def construire_table_sphere(cas, n_points=20000, graine=0):
    """Points tirés uniformément sur la sphère, normales exactes, puis la même chaîne que pour un objet."""
    scene = charger_scene_sphere(cas)
    dossier = dossier_table_sphere(cas, n_points)
    dossier.mkdir(parents=True, exist_ok=True)
    g = np.random.default_rng(graine).standard_normal((n_points, 3))
    normales = g / np.linalg.norm(g, axis=1, keepdims=True)
    points = scene.centre + scene.rayon * normales
    np.save(dossier / "points.npy", points.astype(np.float32))
    np.save(dossier / "normales.npy", normales.astype(np.float32))
    table = rassembler(scene, points, normales, normales, None, dossier, journal=print)
    meta = {
        "objet": scene.objet,
        "tier": f"d{FACTEUR}",
        "n_points": n_points,
        "graine": graine,
        "rayon_normale_mm": 0.0,
        "seuil_saturation": 0.9,
        "n_poses": len(scene.C),
        "n_obs": len(table["obs_point"]),
        "drapeaux": {"ombre": OMBRE, "nl_negatif": NL_NEGATIF, "sature": SATURE, "led_exclue": LED_EXCLUE},
        "masques": [],
    }
    (dossier / "meta.json").write_text(json.dumps(meta, indent=1))
    return dossier


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cas", nargs="+", default=["lambertian", "specular"])
    ap.add_argument("--points", type=int, default=20000)
    a = ap.parse_args()
    for cas in a.cas:
        preparer(cas)
        print(construire_table_sphere(cas, a.points))

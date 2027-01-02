"""Lecture d'une scène au format de MARTINE (objets réels et banc de synthèse) et des sphères de calibration.

Conventions (`docs/martine.md`) : `sfm.json` d'AliceVision, maillage dans le repère des caméras à `W` près, premier
pixel centré en (0, 0), LED dans le repère de la caméra. Rien ici ne suppose un nombre de LED ou de poses.
"""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .garde import GARDE_VERITE, scene_fermee

W = np.diag([1.0, -1.0, -1.0])
RAYON_SPHERE_MM = {"lambertian": 60.5 / 2, "specular": 60.2 / 2}
REDUCTION_SPHERE = 4


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"])


def lire_exr(chemin):
    import OpenEXR

    GARDE_VERITE.verifier(chemin)
    return OpenEXR.File(str(chemin)).channels()["RGB"].pixels.astype(np.float32)


def lire_leds(chemin):
    leds = sorted(json.loads(Path(chemin).read_text(encoding="utf-8"))["leds"], key=lambda d: int(d["index"]))
    return {
        "pos": np.array([d["position"] for d in leds], np.float64),
        "axe": np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], np.float64),
        "mu": np.array([d.get("mu", 0.0) for d in leds], np.float64),
        "I0": np.array([d["I0"] for d in leds], np.float64),
    }


_TYPES_PLY = {"char": "i1", "uchar": "u1", "short": "i2", "ushort": "u2", "int": "i4", "uint": "u4", "float": "f4",
              "double": "f8", "int8": "i1", "uint8": "u1", "int16": "i2", "uint16": "u2", "int32": "i4",
              "uint32": "u4", "float32": "f4", "float64": "f8"}


def lire_ply(chemin):
    """Sommets float32 et triangles int32 d'un PLY binaire, sans construire d'objet trimesh (28 M de faces)."""
    GARDE_VERITE.verifier(chemin)
    elements, entete = [], b""
    with open(chemin, "rb") as f:
        while not entete.endswith(b"end_header\n"):
            ligne = f.readline()
            if not ligne:
                raise ValueError(f"en-tête PLY illisible : {chemin}")
            entete += ligne
            mots = ligne.decode("ascii", "replace").split()
            if mots[:1] == ["element"]:
                elements.append([mots[1], int(mots[2]), []])
            elif mots[:1] == ["property"]:
                elements[-1][2].append(mots[1:])
        debut = f.tell()
    if b"binary_little_endian" not in entete:
        import trimesh

        m = trimesh.load(chemin, process=False)
        return np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.int32)
    sommets = faces = None
    for nom, nombre, proprietes in elements:
        champs = []
        for p in proprietes:
            if p[0] == "list":
                champs += [("_n", "<" + _TYPES_PLY[p[1]]), (p[3], "<" + _TYPES_PLY[p[2]], (3,))]
            else:
                champs.append((p[1], "<" + _TYPES_PLY[p[0]]))
        dtype = np.dtype(champs)
        table = np.memmap(chemin, dtype, "r", offset=debut, shape=(nombre,))
        if nom == "vertex":
            sommets = np.stack([np.asarray(table[a], np.float32) for a in "xyz"], axis=1)
        elif nom == "face":
            cle = next(p[3] for p in proprietes if p[0] == "list")
            if not (table["_n"][:1000] == 3).all():
                raise ValueError("le maillage doit être triangulé")
            faces = np.ascontiguousarray(table[cle]).astype(np.int32)
        debut += nombre * dtype.itemsize
    return sommets, faces


class Rayons:
    """Lancer de rayons Embree. Jamais `rtree`, qui matérialise toutes les paires rayon-triangle."""

    def __init__(self, sommets, faces, fils=8):
        from embreex.mesh_construction import TriangleMesh
        from embreex.rtcore_scene import EmbreeScene

        self.sommets, self.faces = sommets, faces
        self.scene = EmbreeScene()
        self._maille = TriangleMesh(self.scene, sommets, faces)
        self.fils = fils
        self.scene.run(np.zeros((1, 3), np.float32), np.ones((1, 3), np.float32))  # construit l'arbre avant les fils

    def _par_blocs(self, fonction, n, bloc=200_000):
        tranches = [slice(i, min(i + bloc, n)) for i in range(0, n, bloc)]
        with ThreadPoolExecutor(self.fils) as ex:
            return list(ex.map(fonction, tranches))

    def premier(self, origines, directions):
        """Face touchée (-1 sinon) et distance, pour des directions unitaires."""
        o, d = origines.astype(np.float32), directions.astype(np.float32)

        def un(t):
            r = self.scene.run(np.ascontiguousarray(o[t]), np.ascontiguousarray(d[t]), output=1)
            touche = r["geomID"] >= 0
            return np.where(touche, r["primID"], -1), np.where(touche, r["tfar"], np.inf)

        blocs = self._par_blocs(un, len(o))
        if not blocs:
            return np.zeros(0, np.int64), np.zeros(0, np.float32)
        return np.concatenate([b[0] for b in blocs]), np.concatenate([b[1] for b in blocs])

    def occulte(self, origines, directions, distances):
        o, d, t = origines.astype(np.float32), directions.astype(np.float32), distances.astype(np.float32)

        def un(s):
            r = self.scene.run(np.ascontiguousarray(o[s]), np.ascontiguousarray(d[s]), np.ascontiguousarray(t[s]),
                               query="OCCLUDED")
            return r >= 0

        blocs = self._par_blocs(un, len(o))
        return np.concatenate(blocs) if blocs else np.zeros(0, bool)

    def normales(self, faces):
        a, b, c = (self.sommets[self.faces[faces, i]].astype(np.float64) for i in range(3))
        n = np.cross(b - a, c - a)
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-20)


class RayonsCarte(Rayons):
    """Les mêmes questions, posées à la carte graphique (OptiX, par `labo.sim2.traceur`). Avec la variable `RAYONS=carte` : l'extraction d'une vraie photo passe alors sa vie à lire des fichiers et non à lancer des rayons."""

    def __init__(self, sommets, faces):
        import torch

        from labo.sim2.traceur import Maillage

        self.sommets, self.faces, self.torch = sommets, faces, torch
        self.maille = Maillage(np.asarray(sommets, np.float32), np.asarray(faces, np.int64))

    def _carte(self, x):
        return self.torch.as_tensor(np.array(x, np.float32), device="cuda")

    def premier(self, origines, directions):
        i, t = self.maille.premier(self._carte(origines), self._carte(directions))
        return i.cpu().numpy(), np.where((i := i.cpu().numpy()) >= 0, t.cpu().numpy(), np.inf)

    def occulte(self, origines, directions, distances):
        return self.maille.occulte(*(self._carte(x) for x in (origines, directions, distances))).cpu().numpy()


def lancer_de_rayons(sommets, faces):
    return (RayonsCarte if os.environ.get("RAYONS") == "carte" else Rayons)(sommets, faces)


@dataclass
class Scene:
    nom: str
    R: np.ndarray
    C: np.ndarray
    f: float
    cx: float
    cy: float
    largeur: int
    hauteur: int
    leds: dict
    exclues: np.ndarray
    rayons: Rayons
    poses: list
    centre: np.ndarray
    dossier: Path = None
    sphere: tuple = None
    haut: np.ndarray = None
    sol: float = -np.inf
    _cache: dict = field(default_factory=dict)

    # La caméra et les lampes passent par ces méthodes : `labo/reel/bonn.py` les remplace pour un autre dispositif
    def taille(self, k):
        return self.hauteur, self.largeur

    def focale(self, k):
        return self.f

    def directions(self, k, x, y):
        """Rayons non normés, dans le repère du maillage, des pixels de colonne `x` et de ligne `y`."""
        return np.stack([(x - self.cx) / self.f, (y - self.cy) / self.f, np.ones(len(x))], 1) @ self.R[k].T

    def projeter(self, k, points):
        """Colonne, ligne et profondeur des points du maillage."""
        c = (points - self.C[k]) @ self.R[k]
        with np.errstate(divide="ignore", invalid="ignore"):
            return self.f * c[:, 0] / c[:, 2] + self.cx, self.f * c[:, 1] / c[:, 2] + self.cy, c[:, 2]

    def leds_monde(self, k):
        return self.C[k] + self.leds["pos"] @ self.R[k].T, self.leds["axe"] @ self.R[k].T

    def masque(self, k):
        if self.sphere:
            return self._coller(self._vue(k)["masque"], k)
        with Image.open(self.dossier / "masks" / f"pose_{k:02d}.png") as im:
            return np.asarray(im.convert("L")) > 127

    def pile(self, k, cadre):
        """Images [LED, h, w, 3] d'une pose dans `cadre` (y0, y1, x0, x1), sans le noir, et maximum brut par pixel."""
        y0, y1, x0, x1 = cadre
        if self.sphere:
            vue = self._vue(k)
            noire = self._coller(vue["noire"].astype(np.float32), k)[y0:y1, x0:x1]
            pile = np.stack([self._coller(i.astype(np.float32), k)[y0:y1, x0:x1] for i in vue["images"]])
        else:
            noire = lire_exr(self.dossier / "dark" / f"pose_{k:02d}.exr")[y0:y1, x0:x1]
            chemins = [self.dossier / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr"
                       for j in range(len(self.leds["I0"]))]
            with ThreadPoolExecutor(8) as ex:
                pile = np.stack(list(ex.map(lambda c: lire_exr(c)[y0:y1, x0:x1], chemins)))
        maximum = pile.max(axis=-1)
        pile -= noire
        return pile, maximum

    def _vue(self, k):
        if k not in self._cache:
            with np.load(self.dossier / f"vue_{k:02d}.npz") as z:
                self._cache = {k: {c: z[c].copy() for c in z.files}}
        return self._cache[k]

    def _coller(self, valeurs, k):
        x0, y0 = self._vue(k)["origine"]
        toile = np.zeros((self.hauteur, self.largeur, *valeurs.shape[2:]), valeurs.dtype)
        toile[y0:y0 + valeurs.shape[0], x0:x0 + valeurs.shape[1]] = valeurs
        return toile


def axe_vertical(R, C, centre):
    """Verticale du support, d'après les seules caméras : tenues à peu près droites, leurs axes horizontaux lui sont perpendiculaires en moyenne.

    La direction de l'objet vers la moyenne des caméras, prise avant, penchait de 1,5 à 7 degrés. Des LED cachées sous le support étaient alors
    annoncées allumées (E049). Elle ne sert plus que si les caméras tournent sur elles-mêmes, donc sans horizontale commune. Le seuil laisse
    passer un roulis d'une quinzaine de degrés : celles de MARTINE en ont 8, et l'axe trouvé y est juste à 0,3 degré.
    """
    moyen = C.mean(axis=0) - centre
    moyen /= np.linalg.norm(moyen)
    _, s, v = np.linalg.svd(R[:, :, 0])
    return v[2] * np.sign(v[2] @ moyen) if len(R) > 2 and s[2] < 0.4 * s[1] else moyen


def garder_lampes_proches(scene):
    """Règle d'angle des lampes, éteinte sans `LAMPES_ANGLE` (en degrés, 60 par exemple). À chaque pose, une lampe vue du centre de l'objet à plus de cet angle de la caméra rejoint `scene.exclues`.

    S'il en reste moins de `LAMPES_MIN` (12 par défaut), on garde les `LAMPES_MIN` plus proches de la caméra, quel que soit leur angle. Une lampe déjà écartée ne revient jamais. Nos réseaux n'ont presque jamais vu
    une lampe à plus de 60 degrés de la caméra (E225). Une version qui s'en sert range tout ailleurs (`labo/reel/chaine.sh`) : les mesures déjà faites sans la règle ne valent pas pour elle."""
    if os.environ.get("JUMEAU"):  # E258 : la copie simulée d'une photo prend la place de la photo, tout le reste est inchangé
        from labo.jumeaux.lire import brancher

        brancher(scene, os.environ["JUMEAU"])
    seuil, mini = float(os.environ.get("LAMPES_ANGLE") or 0), int(os.environ.get("LAMPES_MIN") or 12)
    if not seuil:
        return scene
    if not 0 < seuil <= 180 or mini < 1:
        raise ValueError(f"LAMPES_ANGLE={seuil:g} doit être entre 0 et 180 degrés, et LAMPES_MIN={mini} au moins 1")
    dire = lambda v: v / np.linalg.norm(v, axis=-1, keepdims=True)
    for k in range(len(scene.C)):
        angle = np.degrees(np.arccos(np.clip(dire(scene.leds_monde(k)[0] - scene.centre) @ dire(scene.C[k] - scene.centre), -1, 1)))
        libres = np.flatnonzero(~scene.exclues[k])
        garder = libres[angle[libres] <= seuil]
        if len(garder) < mini:
            garder = libres[np.argsort(angle[libres], kind="stable")[:mini]]
        scene.exclues[k] = True
        scene.exclues[k, garder] = False
    return scene


def charger_scene(jeu, nom, tier):
    if scene_fermee(nom):
        raise ValueError(f"objet fermé : {nom}")
    base = racine() / jeu
    if (base / nom / "objet.json").exists():  # jeu au format libre (Bonn)
        from labo.reel.bonn import charger_libre

        return garder_lampes_proches(charger_libre(base / nom))
    dossier = base / nom / "mvps" / tier
    sfm = json.loads((dossier / "sfm.json").read_text(encoding="utf-8"))
    transfos = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
    n = max(vues) + 1
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == next(iter(vues.values()))["intrinsicId"])
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    R = np.stack([W @ np.array(transfos[vues[k]["poseId"]]["rotation"], float).reshape(3, 3) for k in range(n)])
    C = np.stack([W @ np.array(transfos[vues[k]["poseId"]]["center"], float) for k in range(n)])
    leds = lire_leds(base / "calibration/lights/anisotropic.json")
    m = len(leds["I0"])
    exclues = np.zeros((n, m), bool)
    fichier = base / "docs/mvps_led_exclusions.json"
    if fichier.exists():
        table = json.loads(fichier.read_text(encoding="utf-8"))
        for liste in (table.get("all_objects", {}).get("leds", {}),
                      table.get("per_object", {}).get("objects", {}).get(nom, {})):
            for led, poses in liste.items():
                for p in poses:
                    if int(p) < n and int(led) < m:
                        exclues[int(p), int(led)] = True
    poses = sorted(int(p.name[5:]) for p in (dossier / "images").iterdir() if p.name.startswith("pose_"))
    sommets, faces = lire_ply(base / nom / "gt/gt.ply")
    centre = sommets.mean(axis=0, dtype=np.float64)
    haut = axe_vertical(R, C, centre)
    return garder_lampes_proches(Scene(
        nom=nom, R=R, C=C, f=float(intr["focalLength"]) * largeur / float(intr["sensorWidth"]),
        cx=largeur / 2 + float(intr["principalPoint"][0]), cy=hauteur / 2 + float(intr["principalPoint"][1]),
        largeur=largeur, hauteur=hauteur, leds=leds, exclues=exclues, rayons=lancer_de_rayons(sommets, faces),
        poses=poses, centre=centre, dossier=dossier, haut=haut, sol=float((sommets @ haut.astype(np.float32)).min())))


def charger_sphere(cas):
    """Sphère de calibration, lue dans les vues réduites en d4 de `derived/spheres/`."""
    import trimesh

    base = racine() / "martine/calibration"
    sfm = json.loads((base / f"spheres/{cas}/d1/sfm.json").read_text(encoding="utf-8"))
    ajuste = json.loads((base / f"spheres/{cas}/sphere.json").read_text(encoding="utf-8"))
    rayon = RAYON_SPHERE_MM[cas]
    echelle = rayon / float(ajuste["radius"])
    transfos = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    ids = [v["poseId"] for v in sorted(ajuste["views"], key=lambda v: v["view"])]
    R = np.stack([np.array(transfos[i]["rotation"], float).reshape(3, 3) for i in ids])
    C = np.stack([np.array(transfos[i]["center"], float) for i in ids]) * echelle
    intr, q = sfm["intrinsics"][0], REDUCTION_SPHERE
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    cx = largeur / 2 + float(intr["principalPoint"][0])
    cy = hauteur / 2 + float(intr["principalPoint"][1])
    centre = np.array(ajuste["centre"], float) * echelle
    m = trimesh.creation.icosphere(subdivisions=6, radius=rayon)
    leds = lire_leds(base / "lights/anisotropic.json")
    return Scene(nom=f"sphere_{cas}", R=R, C=C, f=float(intr["focalLength"]) * largeur / float(intr["sensorWidth"]) / q,
                 cx=(cx - (q - 1) / 2) / q, cy=(cy - (q - 1) / 2) / q, largeur=largeur // q, hauteur=hauteur // q,
                 leds=leds, exclues=np.zeros((len(ids), len(leds["I0"])), bool),
                 rayons=Rayons((m.vertices + centre).astype(np.float32), m.faces.astype(np.int32)),
                 poses=list(range(len(ids))), centre=centre, dossier=racine() / f"derived/spheres/{cas}_d{q}",
                 sphere=(centre, rayon), haut=np.zeros(3))


def choisir_vues(scene, reference, n):
    """`reference` puis les poses les plus éloignées entre elles, d'abord entre 12 et 62 degrés de la référence."""
    d = scene.C - scene.centre
    d = d / np.linalg.norm(d, axis=1, keepdims=True)
    angle = np.degrees(np.arccos(np.clip(d @ d.T, -1, 1)))
    a = angle[reference]
    candidats = [i for i in scene.poses if i != reference]
    bassins = [[i for i in candidats if 12 <= a[i] <= 62], [i for i in candidats if a[i] < 12 or 62 < a[i] <= 78],
               [i for i in candidats if a[i] > 78]]
    choisies = [reference]
    for bassin in bassins:
        while bassin and len(choisies) < n:
            i = max(bassin, key=lambda j: (min(angle[j, c] for c in choisies), -abs(a[j] - 35)))
            choisies.append(i)
            bassin.remove(i)
    return choisies

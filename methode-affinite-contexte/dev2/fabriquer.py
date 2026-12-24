"""Fabrique le lot dev2 : télécharger les modèles, préparer les scènes, contrôler ce qui se voit, finaliser après le rendu.

Lancer depuis `banc-synthese/`, avec MATERIALS_SEG_DATA posée :
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py preparer [scenes]
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py azimuts <scenes>
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py planche <scenes> --pose 0 --brut <dossier des bruts>
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py emballer
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py finaliser [scenes]
Sans nom de scène, les douze scènes en d8 et les quatre en d4 (suffixe `_d4`) sont traitées. Les données vont dans
MATERIALS_SEG_DATA/dev2-affinite/. Le code du banc est appelé tel quel, les scènes sont ajoutées à son dictionnaire.
`emballer` écrit `envoi.tar`, à copier sur la machine de rendu (`rendre_vm.sh`). `finaliser` lit les archives rapatriées
dans `dev2-affinite/retour/` et supprime le rendu brut de chaque scène une fois mis au format.
"""

import argparse
import io
import json
import os
import shutil
import sys
import tarfile
from dataclasses import replace
from pathlib import Path

ICI = Path(__file__).resolve().parent
os.environ["MATSEG_BANC"] = "dev2-affinite"
sys.path[:0] = [str(ICI), str(ICI.parents[1] / "banc-synthese")]

import numpy as np
from trimesh import Trimesh
from trimesh.ray.ray_pyembree import RayMeshIntersector

from banc import preparer as preparation
from banc.apercu import planche
from banc.commun import racine, sources, synthetique
from banc.finaliser import finaliser
from banc.modele import repere
from banc.sources_3d import telecharger
from banc.verifier import Cam, rayons_pixels
from scenes_dev2 import MODELES, SCENES_DEV2

POSES = [0, 8, 10, 13, 24, 73, 77, 83]
REFERENCES = (0, 24, 77)
EN_D4 = ("d04_sac", "d06_lanterne", "d07_montre", "d08_tambour")
PART_MIN = 0.005


def en_d4(nom):
    return lambda base, haut: replace(SCENES_DEV2[nom](base, haut), nom=f"{nom}_d4", tier="d4")


SCENES = {**SCENES_DEV2, **{f"{nom}_d4": en_d4(nom) for nom in EN_D4}}
preparation.SCENES.update(SCENES)


def telecharger_modeles():
    for m in MODELES.values():
        telecharger(f"https://huggingface.co/datasets/allenai/objaverse/resolve/main/{m['chemin_objaverse']}",
                    synthetique() / "modeles" / f"{m['uid']}.glb", "sha256", m["sha256"])


def parts_visibles(nom, poses=REFERENCES, azimuts=(0,)):
    """Part des pixels de l'objet que couvre chaque matière, par pose, si on tourne l'objet de `azimuts` degrés en plus.
    Forme [azimuts, poses, matières]."""
    verite = synthetique() / nom / "verite"
    desc, g = json.loads((verite / "scene.json").read_text(encoding="utf-8")), np.load(verite / "geometrie.npz")
    cam, moteur = Cam(desc), RayMeshIntersector(Trimesh(g["sommets"], g["faces"], process=False))
    base, haut = np.array(desc["plateau"]["centre"]), np.array(desc["plateau"]["axe"])
    axes = np.stack([*repere(haut), haut])
    pas = 2 if desc["tier"] == "d8" else 4
    x, y = (a.ravel().astype(float) for a in np.meshgrid(np.arange(0, cam.largeur, pas), np.arange(0, cam.hauteur, pas)))
    sortie = np.zeros((len(azimuts), len(poses), len(desc["materiaux"])))
    for i, a in enumerate(np.radians(azimuts)):
        tour = axes.T @ np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]]) @ axes
        for j, k in enumerate(poses):
            d = rayons_pixels(cam, k, x, y) @ tour.T
            face = moteur.intersects_first(np.broadcast_to(base + tour @ (cam.C[k] - base), d.shape), d)
            vus = np.bincount(g["materiau_face"][face[face >= 0]], minlength=sortie.shape[2])
            sortie[i, j] = vus / vus.sum()
    return sortie, [m["nom"] for m in desc["materiaux"]]


def preparer(scenes):
    telecharger_modeles()
    if not (sources() / "reglages_martine.json").exists():
        shutil.copytree(racine() / "synthetic" / "sources", sources(), dirs_exist_ok=True)
    for nom in scenes:
        if (synthetique() / nom / "mvps").exists():
            raise SystemExit(f"{nom} est déjà rendue et finalisée : la préparer à nouveau fausserait sa vérité")
        preparation.preparer(nom, 0, 1)
        parts, noms = parts_visibles(nom)
        for k, p in zip(REFERENCES, parts[0]):
            print(f"  pose {k:2d} : " + ", ".join(f"{m} {x:.1%}" for m, x in zip(noms, p)), flush=True)
        if parts[0, 0].min() < PART_MIN:
            raise SystemExit(f"{nom} : une matière se voit trop peu à la pose 0, changer l'azimut")


def azimuts(scenes):
    """Pour choisir un azimut : la matière la moins vue à la pose 0, puis aux trois poses de référence."""
    for nom in scenes:
        angles = range(0, 360, 20)
        parts, noms = parts_visibles(nom, azimuts=angles)
        print(nom, noms)
        for a, p in zip(angles, parts):
            print(f"  +{a:3d} : pose 0 {p[0].min():.2%} ({noms[p[0].argmin()]}), trois poses {p.min():.2%} | "
                  + " ".join(f"{x:.3f}" for x in p[0]))


def emballer(scenes):
    """Tout ce que la machine louée doit recevoir, en une archive : scènes préparées et scripts de rendu."""
    archive = synthetique() / "envoi.tar"
    with tarfile.open(archive, "w") as t:
        for script in (ICI.parents[1] / "banc-synthese/blender/rendre.py", ICI / "rendre_dev2.py", ICI / "rendre_vm.sh"):
            contenu = script.read_bytes().replace(b"\r\n", b"\n")
            fiche = tarfile.TarInfo(script.name)
            fiche.size = len(contenu)
            t.addfile(fiche, io.BytesIO(contenu))
        for nom in scenes:
            for f in ("scene.json", "geometrie.npz"):
                t.add(synthetique() / nom / "verite" / f, f"{nom}/verite/{f}")
    print(f"{archive} : {archive.stat().st_size / 1e6:.0f} Mo, {len(scenes)} scènes")


def mettre_au_format(scenes):
    for nom in scenes:
        retour = synthetique() / "retour" / f"{nom}.tar"
        if retour.exists() and not (synthetique() / nom / "verite" / "brut").exists():
            with tarfile.open(retour) as t:
                t.extractall(synthetique(), filter="data")
        if not (synthetique() / nom / "verite" / "brut").exists():
            print(f"{nom} : pas de rendu brut, scène sautée")
            continue
        finaliser(nom, supprimer_brut=True, processus=6, poses=POSES)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("etape", choices=["preparer", "azimuts", "planche", "emballer", "finaliser"])
    ap.add_argument("scenes", nargs="*", help="par défaut toutes")
    ap.add_argument("--pose", type=int, default=0)
    ap.add_argument("--brut", type=Path, help="dossier des rendus d'essai, un sous-dossier par scène")
    a = ap.parse_args()
    if set(a.scenes) - set(SCENES):
        ap.error(f"scènes inconnues : {sorted(set(a.scenes) - set(SCENES))}")
    choisies = a.scenes or list(SCENES)
    if a.etape == "planche":
        dossier = synthetique() / "apercus"
        dossier.mkdir(exist_ok=True)
        for nom in choisies:
            planche(a.brut / nom, a.pose, dossier / f"{nom}.png", f"{nom}, pose {a.pose}")
    else:
        {"preparer": preparer, "azimuts": azimuts, "emballer": emballer, "finaliser": mettre_au_format}[a.etape](choisies)

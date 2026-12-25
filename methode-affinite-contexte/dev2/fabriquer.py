"""Fabrique le lot dev2 : télécharger les modèles, préparer les scènes, contrôler ce qui se voit, finaliser après le rendu.

Lancer depuis `banc-synthese/`, avec MATERIALS_SEG_DATA posée :
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py preparer [scenes]
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py azimuts <scenes>
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py planche <scenes> [--pose 0] [--brut <dossier d'essais>]
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py emballer
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py finaliser [scenes]
    uv run python ../methode-affinite-contexte/dev2/fabriquer.py completer <scenes>
Sans nom de scène, les douze scènes en d8 et les quatre en d4 (suffixe `_d4`) sont traitées. Les données vont dans
MATERIALS_SEG_DATA/dev2-affinite/. Le code du banc est appelé tel quel, les scènes sont ajoutées à son dictionnaire.
`emballer` écrit `envoi.tar`, à copier sur la machine de rendu (`rendre_vm.sh`). `finaliser` lit les archives rapatriées
dans `dev2-affinite/retour/`, puis supprime l'archive et le rendu brut de chaque scène une fois mis au format.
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
os.environ.setdefault("MATSEG_BANC", "dev2-affinite")
sys.path[:0] = [str(ICI), str(ICI.parents[1] / "banc-synthese")]

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch
from trimesh import Trimesh
from trimesh.ray.ray_pyembree import RayMeshIntersector

from banc import preparer as preparation
from banc.apercu import COULEURS_MATERIAUX, tonal
from banc.commun import lire_exr, racine, sources, synthetique
from banc.finaliser import finaliser
from banc.modele import repere
from banc.sources_3d import telecharger
from banc.verifier import Cam, rayons_pixels, verite_pose
from scenes_dev2 import MODELES, SCENES_DEV2

POSES = [0, 8, 10, 13, 24, 73, 77, 83]
POSES_PLUS = [2, 20, 26, 28, 35, 38, 42, 43, 52, 55, 58, 60, 61, 67, 69, 76]  # à part, voir `completer`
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
        cadres = json.loads((synthetique() / nom / "verite" / "scene.json").read_text(encoding="utf-8"))["cadres"]
        if not all(cadres[k]["objet_entier"] for k in POSES):
            raise SystemExit(f"{nom} sort du cadre à une pose rendue, réduire sa taille")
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


def planche(nom, brut, k):
    """Aperçu d'un rendu brut : toutes les LED, deux LED seules, matières, couleur, rugosité. Il montre la vérité."""
    desc = json.loads((synthetique() / nom / "verite" / "scene.json").read_text(encoding="utf-8"))
    d, v = brut / f"pose_{k:02d}", verite_pose(brut, k)
    matiere = np.rint(v["materiau"]).astype(int)
    ys, xs = np.nonzero(matiere)
    cadre = np.s_[max(ys.min() - 10, 0):ys.max() + 10, max(xs.min() - 10, 0):xs.max() + 10]
    vues = [("toutes les LED", tonal(lire_exr(d / "toutes.exr"), 98.5)), ("LED 0", tonal(lire_exr(d / "led_00.exr"), 99)),
            ("LED 19", tonal(lire_exr(d / "led_19.exr"), 99)), ("matière", COULEURS_MATERIAUX[matiere]),
            ("couleur", np.clip(v["albedo"][..., :3], 0, 1) ** (1 / 2.2)), ("rugosité", np.dstack([v["rugosite"]] * 3))]
    fig, axes = plt.subplots(2, 3, figsize=(18, 12))
    for ax, (titre, image) in zip(axes.ravel(), vues):
        ax.imshow(np.clip(image[cadre], 0, 1), interpolation="nearest")
        ax.set_title(titre)
        ax.axis("off")
    axes[1, 0].legend(handles=[Patch(color=COULEURS_MATERIAUX[i + 1], label=f"{m['nom']} {(matiere == i + 1).sum() / len(ys):.1%}")
                               for i, m in enumerate(desc["materiaux"])], loc="lower left", fontsize=9)
    fig.suptitle(f"{nom}, pose {k} : {desc['piege']}")
    fig.tight_layout()
    (synthetique() / "apercus").mkdir(exist_ok=True)
    fig.savefig(synthetique() / "apercus" / f"{nom}{f'_p{k:02d}' if k else ''}.png", dpi=70)
    plt.close(fig)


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
        retour.unlink(missing_ok=True)


def completer(scenes):
    """Met au format les 16 poses de plus dans `dev2-affinite-24/`, sans toucher au lot à 8 poses, puis range leurs masques et
    leur vérité à côté des anciens. Les images restent dans `dev2-affinite-24/`, à publier puis à effacer."""
    lot = synthetique()
    os.environ["MATSEG_BANC"] = "dev2-affinite-24"
    plus = synthetique()
    shutil.copytree(lot / "sources", sources(), dirs_exist_ok=True)
    for nom in scenes:
        verite = plus / nom / "verite"
        for f in ("scene.json", "geometrie.npz", "maillage_donne.npz"):
            if (lot / nom / "verite" / f).exists() and not (verite / f).exists():
                os.link(lot / nom / "verite" / f, verite / f)
        finaliser(nom, supprimer_brut=True, processus=6, poses=POSES_PLUS)
        for k in POSES_PLUS:
            (verite / "d8" / f"pose_{k:02d}").rename(lot / nom / "verite" / "d8" / f"pose_{k:02d}")
            shutil.copyfile(plus / nom / "mvps/d8/masks" / f"pose_{k:02d}.png", lot / nom / "mvps/d8/masks" / f"pose_{k:02d}.png")
        for f in ("mvps/d8/sfm.json", "gt/gt.ply", "gt/gt_pcd.npy"):
            if (plus / nom / f).read_bytes() != (lot / nom / f).read_bytes():
                raise SystemExit(f"{nom} : {f} n'est plus celui du lot à 8 poses")
        table = plus / "docs/mvps_led_exclusions.json"
        toutes, avant = (json.loads((d / "docs/mvps_led_exclusions.json").read_text(encoding="utf-8")) for d in (plus, lot))
        a, b = (x["per_object"]["objects"].get(nom, {}) for x in (toutes, avant))
        toutes["per_object"]["objects"][nom] = {j: sorted({*a.get(j, []), *b.get(j, [])}) for j in sorted({*a, *b})}
        table.write_text(json.dumps(toutes, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("etape", choices=["preparer", "azimuts", "planche", "emballer", "finaliser", "completer"])
    ap.add_argument("scenes", nargs="*", help="par défaut toutes")
    ap.add_argument("--pose", type=int, default=0)
    ap.add_argument("--brut", type=Path, help="dossier d'essais, un sous-dossier par scène, sinon le rendu final")
    a = ap.parse_args()
    if set(a.scenes) - set(SCENES):
        ap.error(f"scènes inconnues : {sorted(set(a.scenes) - set(SCENES))}")
    choisies = a.scenes or list(SCENES)
    if a.etape == "planche":
        for nom in choisies:
            planche(nom, a.brut / nom if a.brut else synthetique() / nom / "verite" / "brut", a.pose)
    else:
        {"preparer": preparer, "azimuts": azimuts, "emballer": emballer, "completer": completer, "finaliser": mettre_au_format}[a.etape](choisies)

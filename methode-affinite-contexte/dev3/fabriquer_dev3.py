"""Fabrique le lot dev3 avec les outils de `dev2/fabriquer.py`, appelés tels quels.

    python dev3/fabriquer_dev3.py preparer [scenes]                 modèles, scènes, contrôles
    python dev3/fabriquer_dev3.py controler [scenes]                les contrôles seuls, sur les scènes déjà préparées
    python dev3/fabriquer_dev3.py azimuts <scenes>                  ce que chaque pose montre selon l'azimut
    python dev3/fabriquer_dev3.py planche <scenes> --brut <dossier> [--pose 0]
    python dev3/fabriquer_dev3.py finaliser <scenes>                après le rendu : images, masques, vérité
    python dev3/fabriquer_dev3.py verifier [scenes]                 relit le lot fini

Avec MATERIALS_SEG_DATA posée. Les données vont dans MATERIALS_SEG_DATA/dev3-affinite/ (`MATSEG_BANC`).
"""

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
os.environ.setdefault("MATSEG_BANC", "dev3-affinite")
sys.path[:0] = [str(ICI), str(ICI.parent / "dev2"), str(ICI.parents[1] / "banc-synthese")]

import fabriquer as dev2
import scenes_dev3
from banc import preparer as preparation
from banc.commun import N_LED, lire_exr, synthetique
from banc.finaliser import finaliser
from banc.sources_3d import empreinte

SCENES = scenes_dev3.SCENES_DEV3
preparation.SCENES.update(SCENES)
POSES = dev2.POSES
ANGLE_MAX = 25.0


def normales(nom):
    """Part de l'aire rendue dont un coin a une normale à plus de 25 degrés de sa face : `accorder` doit l'avoir mise à zéro."""
    g = np.load(synthetique() / nom / "verite" / "geometrie.npz")
    v, f = g["sommets"].astype(float), g["faces"]
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    aire = np.linalg.norm(n, axis=1)
    c = np.abs((g["normales_sommets"][f] * (n / aire[:, None].clip(1e-20))[:, None]).sum(2)).min(1)
    return aire[c < np.cos(np.radians(ANGLE_MAX + 1))].sum() / aire.sum()


def preparer(scenes):
    for m in scenes_dev3.MODELES.values():
        if empreinte(synthetique() / "modeles" / f"{m['uid']}.glb", "sha256") != m["sha256"]:
            raise SystemExit(f"{m['uid']} : modèle absent ou changé")
    for nom in scenes:
        if (synthetique() / nom / "mvps").exists():
            raise SystemExit(f"{nom} est déjà rendue et finalisée : la préparer à nouveau fausserait sa vérité")
        preparation.preparer(nom, 0, 1)
    return controler(scenes)


def controler(scenes):
    """Contrôle les scènes préparées, telles qu'elles seront rendues : cadre, matières visibles, normales."""
    fautes = []
    for nom in scenes:
        desc = json.loads((synthetique() / nom / "verite" / "scene.json").read_text(encoding="utf-8"))
        parts, noms = dev2.parts_visibles(nom, POSES)
        refs = parts[0][[POSES.index(k) for k in dev2.REFERENCES]]
        c = dict(scene=nom, matieres=len(noms), dans_le_cadre=all(desc["cadres"][k]["objet_entier"] for k in POSES),
                 parts={m: dict(zip(map(str, POSES), parts[0, :, i].round(4).tolist())) for i, m in enumerate(noms)},
                 normales_fausses=round(float(normales(nom)), 5), echantillons=desc["echantillons"], notes=desc["notes"][-2:])
        (synthetique() / nom / "verite" / "controles_dev3.json").write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{nom} : {len(noms)} matières, {desc['notes'][-2].split(', ')[-1]}, {desc['echantillons']} échantillons, matière la moins vue "
              f"{refs.min():.2%} aux poses 0, 24 et 77, {parts[0].max(0).min():.2%} dans sa meilleure pose, normales à plus de "
              f"{ANGLE_MAX:.0f} degrés {c['normales_fausses']:.3%} de l'aire, {'dans le cadre' if c['dans_le_cadre'] else 'HORS DU CADRE'}", flush=True)
        if not c["dans_le_cadre"]:
            fautes.append(f"{nom} sort du cadre")
        fautes += [f"{nom} : {m} sous 0,5 % à une pose de référence" for m, a in zip(noms, refs.min(0)) if a < dev2.PART_MIN]
        if c["normales_fausses"] > 0.001:
            fautes.append(f"{nom} : normales en désaccord")
    print("\n".join(fautes) or "tous les contrôles passent")
    return bool(fautes)


def verifier(scenes):
    """Relit une scène finie : 8 poses de 30 images, masques, vérité, et le bruit de rendu déclaré."""
    fautes = []
    for nom in scenes:
        d = synthetique() / nom
        for k in POSES:
            images = sorted((d / "mvps/d8/images" / f"pose_{k:02d}").glob("lighting_*.exr"))
            v = d / "verite/d8" / f"pose_{k:02d}"
            manque = [str(f) for f in (d / "mvps/d8/masks" / f"pose_{k:02d}.png", d / "mvps/d8/dark" / f"pose_{k:02d}.exr",
                                       v / "materiau.png", v / "purete.png", v / "normale.exr") if not f.exists()]
            if len(images) != N_LED or manque:
                fautes.append(f"{nom} pose {k} : {len(images)} images, manque {manque}")
            elif not np.isfinite(lire_exr(images[0])).all():
                fautes.append(f"{nom} pose {k} : valeurs non finies")
        fautes += [f"{nom} : {f} absent" for f in ("gt/gt.ply", "gt/gt_pcd.npy", "verite/materiau_pcd.npy", "mvps/d8/sfm.json")
                   if not (d / f).exists()]
        print(f"{nom} : relue", flush=True)
    print("\n".join(fautes) or f"{len(scenes)} scènes complètes")
    return bool(fautes)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("etape", choices=["preparer", "controler", "azimuts", "planche", "finaliser", "verifier"])
    ap.add_argument("scenes", nargs="*")
    ap.add_argument("--pose", type=int, default=0)
    ap.add_argument("--brut", type=Path)
    ap.add_argument("--processus", type=int, default=2)
    a = ap.parse_args()
    choisies = a.scenes or list(SCENES)
    if set(choisies) - set(SCENES):
        ap.error(f"scènes inconnues : {sorted(set(choisies) - set(SCENES))}")
    if a.etape == "preparer":
        raise SystemExit(preparer(choisies))
    elif a.etape == "controler":
        raise SystemExit(controler(choisies))
    elif a.etape == "verifier":
        raise SystemExit(verifier(choisies))
    elif a.etape == "azimuts":
        dev2.azimuts(choisies)
    elif a.etape == "planche":
        for nom in choisies:
            dev2.planche(nom, a.brut / nom if a.brut else synthetique() / nom / "verite" / "brut", a.pose)
    else:
        for nom in choisies:
            finaliser(nom, supprimer_brut=True, processus=a.processus, poses=POSES)

"""E049. Inventaire d8 et couverture géométrique, sans utiliser les intensités pour classer."""
import json
import os
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image


def inventaire(scene):
    mvps = scene / "mvps/d8"
    verite = scene / "verite"
    meta = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    k = len(meta["materiaux"])
    effectifs = {}
    for nom in ("materiau_faces", "materiau_pcd"):
        y = np.load(verite / (nom + ".npy")).ravel()
        if set(np.unique(y)) != set(range(1, k + 1)):
            raise ValueError(f"{scene} {nom}")
        effectifs[nom] = np.bincount(y)[1:].tolist()
    if sum(effectifs["materiau_pcd"]) != len(np.load(scene / "gt/gt_pcd.npy", mmap_mode="r")):
        raise ValueError(f"Points et étiquettes incompatibles pour {scene}")
    forme = (meta["camera"]["hauteur"], meta["camera"]["largeur"])
    vues = []
    for i in range(84):
        pose = f"pose_{i:02d}"
        images = mvps / "images" / pose
        fichiers = {p.name for p in images.glob("*.exr") if p.stat().st_size}
        if fichiers != {f"lighting_{j:02d}.exr" for j in range(30)}:
            raise ValueError(str(images))
        for fichier in (mvps / "dark" / (pose + ".exr"), mvps / "masks" / (pose + ".png")):
            if not fichier.stat().st_size:
                raise ValueError(str(fichier))
        if i in (0, 42, 83):
            for j in (0, 15, 29):
                x = OpenEXR.File(str(images / f"lighting_{j:02d}.exr")).channels()["RGB"].pixels
                if x.shape != (*forme, 3) or not np.isfinite(x).all():
                    raise ValueError(f"{images} LED {j}")
        cible = verite / pose / "materiau.png"
        if cible.exists():
            with Image.open(cible) as png:
                y = np.asarray(png)
            if y.shape != forme or y.max() > k or not y.any():
                raise ValueError(str(cible))
            vues.append(np.bincount(y.ravel(), minlength=k + 1)[1:])
    return dict(**effectifs, cartes=len(vues),
                poses_multi=sum(int((v > 0).sum() > 1) for v in vues) if vues else None,
                poses_multi_1pct=sum(int((v >= v.sum() * .01).sum() > 1) for v in vues) if vues else None)


def couverture(table):
    """Même convention que pics.mesurer, sur les angles stockés, sans seuil d'intensité."""
    def colonne(nom):
        return np.load(table / (nom + ".npy"), mmap_mode="r")

    meta = json.loads((table / "meta.json").read_text(encoding="utf-8"))
    point, pose = colonne("obs_point"), colonne("obs_pose")
    nh, nl, flags = colonne("nh"), colonne("nl"), colonne("drapeaux")
    n = meta["n_points"]
    if nh.shape != (meta["n_obs"], 30) or len(point) != len(pose) or len(point) != len(nh):
        raise ValueError(str(table))
    proche = np.empty(len(point), bool)
    loin = np.empty(len(point), np.uint8)
    for i in range(0, len(point), 50000):
        s = slice(i, i + 50000)
        ok = flags[s] == 0
        admissible = ok | (flags[s] == meta["drapeaux"]["sature"])
        proche[s] = (admissible & (nl[s] > .2) & (nh[s] >= np.cos(np.deg2rad(10)))).any(1)
        loin[s] = (ok & (nl[s] > .1) & (nh[s] < np.cos(np.deg2rad(20)))).sum(1)
    visibles = np.bincount(pose, minlength=meta["n_poses"])
    par_vue = np.bincount(pose[proche], minlength=len(visibles)) / visibles
    pres = np.bincount(point[proche], minlength=n) > 0
    assez = np.bincount(point, weights=loin, minlength=n) >= 30
    return dict(points=n, vus=len(np.unique(point)), observations=len(point),
                vue_min_med_max=np.quantile(par_vue, [0, .5, 1]).tolist(),
                vue_apres_filtre=int((proche & (loin >= 30)).sum()),
                union=int(pres.sum()), union_apres_filtre=int((pres & assez).sum()))


if __name__ == "__main__":
    base = Path(os.environ["MATERIALS_SEG_DATA"])
    sorties = Path("runs/E049")
    sorties.mkdir(parents=True, exist_ok=True)
    scenes = {p.name: inventaire(p) for p in sorted((base / "synthetic-cluster").glob("s[0-9]*")) if p.is_dir()}
    tables = {p.name: couverture(p) for p in sorted((base / "derived/mesures").glob("*_d8_50000"))}
    if not scenes or not tables:
        raise FileNotFoundError("Vérifier MATERIALS_SEG_DATA, synthetic-cluster et derived/mesures")
    descriptions = [json.loads((base / "synthetic-cluster" / nom / "verite/scene.json").read_text(encoding="utf-8"))
                    for nom in scenes]
    variantes = {cle: len({json.dumps(d[cle], sort_keys=True) for d in descriptions})
                 for cle in ("camera", "poses", "leds", "graine", "materiaux")}
    bilan = json.dumps(dict(scenes=scenes, variantes=variantes, tables=tables), indent=2)
    (sorties / "bilan.json").write_text(bilan, encoding="utf-8")
    print(bilan)

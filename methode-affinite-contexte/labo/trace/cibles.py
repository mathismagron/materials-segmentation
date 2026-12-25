"""Ajoute la réflectance vraie aux scènes extraites avant E064 : python -m labo.trace.cibles <scènes> <rasters> --glb <modèles> [--part i/n]

La géométrie est effacée après l'extraction. Elle se refait d'après le numéro de la scène. Une vue ne reçoit sa cible que si les étiquettes refaites
sont celles du fichier : sinon la fabrique a changé entre-temps, et la vue reste comme elle est."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree

from labo.trace.extraire import reflectance_faces
from labo.trace.fabriquer import modeles, scene

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scenes", type=Path)
    p.add_argument("rasters", type=Path)
    p.add_argument("--glb", type=Path)
    p.add_argument("--exclus", type=Path)
    p.add_argument("--part", default="0/1")
    a = p.parse_args()
    torch.set_num_threads(1)
    exclus = json.loads(a.exclus.read_text()) if a.exclus else ()
    listes = {c: modeles(a.glb, exclus, c) if a.glb else [] for c in (False, True)}
    par = {}
    for f in a.rasters.glob("[0-9]*_*.pt"):
        par.setdefault(int(f.stem.split("_")[0]), []).append(f)
    i, k = map(int, a.part.split("/"))
    for n in sorted(par)[i::k]:
        faire = [f for f in par[n] if "vrai" not in torch.load(f, weights_only=False, mmap=True)]
        if not faire:
            continue
        s = scene(n, listes[n >= 90000])
        avant = json.loads((a.scenes / f"{n:05d}" / "scene.json").read_text())
        if s is None:
            continue
        desc, geo = s
        arbre, vrai = cKDTree(geo["v"][geo["f"]].mean(1)), reflectance_faces(geo, desc["mats"])
        accords = []
        for f in faire:
            d = torch.load(f, weights_only=False)
            j = arbre.query(d["P"].float().numpy() + np.asarray(avant["cible"], np.float32))[1]
            e = d["e"].numpy()
            accords.append(float((geo["e"][j] == e)[e >= 0].mean()))
            if accords[-1] > 0.97 and len(avant["mats"]) == len(desc["mats"]):
                d["vrai"] = torch.where(torch.as_tensor((geo["e"][j] != e) | (e < 0))[:, None], torch.nan, vrai[j]).half()
                torch.save(d, f.with_suffix(".tmp"))
                f.with_suffix(".tmp").rename(f)
        print(n, [round(x, 3) for x in accords], flush=True)

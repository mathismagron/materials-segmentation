"""Ajoute la réflectance vraie aux scènes extraites avant E064 : python -m labo.trace.cibles <scènes> <rasters> --glb <modèles> [--part i/n]

La géométrie est effacée après l'extraction. Elle se refait d'après le numéro de la scène. Une vue ne reçoit sa cible que si les étiquettes refaites
sont celles du fichier : sinon la fabrique a changé entre-temps, et la vue reste comme elle est."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree

from affinite_contexte import maillages
from labo.trace.extraire import reflectance_faces
from labo.trace.fabriquer import modeles, scene

def completer(f, n, desc, geo, avant):
    """Écrit la réflectance vraie dans une vue si la scène refaite est bien la même."""
    d = torch.load(f, weights_only=False)
    if len(avant["mats"]) != len(desc["mats"]):
        return False
    arbre, vrai = cKDTree(geo["v"][geo["f"]].mean(1)), reflectance_faces(geo, desc["mats"])
    j = arbre.query(d["P"].float().numpy())[1]
    e = d["e"].numpy()
    if (geo["e"][j] == e)[e >= 0].mean() <= 0.97 or (len(desc["mats"]) == 1 and abs(np.asarray(avant["cible"]) - desc["cible"]).max() > 0.05):
        return False
    d["refait"] = 2
    d["vrai"] = torch.where(torch.as_tensor((geo["e"][j] != e) | (e < 0))[:, None], torch.nan, vrai[j]).half()
    torch.save(d, f.with_suffix(".tmp"))
    f.with_suffix(".tmp").rename(f)
    return True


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
        faire = [f for f in par[n] if torch.load(f, weights_only=False, mmap=True).get("refait") != 2]
        if not faire:
            continue
        avant = json.loads((a.scenes / f"{n:05d}" / "scene.json").read_text())
        for maillages.ANCIEN_SENS in (False, True):
            s = scene(n, listes[n >= 90000])
            if s is not None:
                faire = [f for f in faire if not completer(f, n, *s, avant)]
            if not faire:
                break
        print(n, len(par[n]) - len(faire), "sur", len(par[n]), flush=True)

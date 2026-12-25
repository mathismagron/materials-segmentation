"""Scènes tracées dont une part de la surface s'est rendue noire, faute de faces accordées à leurs normales (audit du cycle 4).

python -m labo.trace.noires <sortie.json> <dossiers de scènes>... --glb <modèles> [--part i/n] : part de surface opposée à ses normales, par scène."""

import argparse
import json
import random
from pathlib import Path

import numpy as np

from affinite_contexte import maillages

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("dossiers", nargs="+", type=Path)
    p.add_argument("--glb", type=Path, required=True)
    p.add_argument("--part", default="0/1")
    a = p.parse_args()
    i, n = map(int, a.part.split("/"))
    glb = {c.stem: c for c in a.glb.rglob("*.glb")}
    par = {}
    for d in a.dossiers:
        for f in d.glob("[0-9]*/scene.json"):
            s = json.loads(f.read_text())["source"]
            if s in glb:
                par.setdefault(s, []).append(f"{d.name}/{f.parent.name}")
    maillages.ANCIEN_SENS, R = True, {}  # la géométrie telle qu'elle a été rendue
    for s in sorted(par)[i::n]:
        try:
            v, f, nn, _ = maillages.lire_glb(glb[s], random.Random(0), True)
        except Exception as x:
            print(s, type(x).__name__, flush=True)
            continue
        g = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        contre = (nn[f] * g[:, None]).sum(2).mean(1) < 0
        aire = np.linalg.norm(g, axis=1)
        part = float(aire[contre].sum() / aire.sum())
        R.update({x: part for x in par[s]})
    a.sortie.write_text(json.dumps(R))
    print(len(R), "scènes,", sum(x > 0.02 for x in R.values()), "au-delà de 2 %", flush=True)

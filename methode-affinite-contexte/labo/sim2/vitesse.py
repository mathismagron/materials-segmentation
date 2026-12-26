"""Débit du nouveau moteur sur des scènes déjà fabriquées (format 2) : python -m labo.sim2.vitesse <dossier> [--spp 64,48] [--refs 4] [--part i/n] [--sortie x]

La même tâche que `labo/trace/rendre.py` suivi de `labo/trace/extraire.py` : lire la scène, faire la lumière de huit vues, écrire quatre rasters d'entraînement."""

import argparse
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("--sortie", type=Path, default=Path.home() / "s/vitesse")
    p.add_argument("--spp", default="64,48")
    p.add_argument("--refs", type=int, default=4)
    p.add_argument("--part", default="0/1")
    p.add_argument("--fois", type=int, default=2, help="le premier passage compile le noyau")
    a = p.parse_args()
    from labo.sim2 import traceur as T
    from labo.sim2.produire import exemple

    a.sortie.mkdir(parents=True, exist_ok=True)
    i, n = map(int, a.part.split("/"))
    ds = sorted(x for x in a.dossier.glob("[0-9]*") if (x / "scene.json").exists())[i::n]

    def lire(d):
        with np.load(d / "geo.npz") as z:
            return d.name, json.loads((d / "scene.json").read_text()), {k: z[k] for k in z.files}

    spp = tuple(map(int, a.spp.split(",")))
    for tour in range(a.fois):
        t0, seul, ecrits = time.time(), [], []
        with ThreadPoolExecutor(4) as ex, ThreadPoolExecutor(3) as ec:
            for nom, desc, geo in ex.map(lire, ds):
                t = time.time()
                sc = T.Scene(desc, geo)
                for ref in [0] + sorted(random.Random(nom).sample(range(1, len(desc["C"])), a.refs - 1)):
                    r = exemple(sc, desc, None, ref, [ref, *(k for k in range(len(desc["C"])) if k != ref)], spp, 1)
                    if r:
                        ecrits.append(ec.submit(torch.save, r[0], a.sortie / f"{nom}_{ref}.pt"))
                seul.append(time.time() - t)
            [e.result() for e in ecrits]
        e = time.time() - t0
        print(f"tour {tour} : {len(ds)} scènes en {e:.1f} s, {e / len(ds):.2f} s par scène, {3600 * len(ds) / e:.0f} par heure | lumière et mesures {np.median(seul):.2f} s en médiane", flush=True)

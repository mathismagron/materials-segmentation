"""E096 : le réseau réunit-il deux matières là où le reflet de l'une n'est pas photographié ? Log-cote moyenne entre `--a` et `--b` selon l'angle au miroir vu sur les cellules de `--a`.

    python -m labo.reel.angle_paires <objet de Bonn> <rasters> <vecteurs de labo.exporter_z> <journal de labo.refs> --a marbre --b couche_verte
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np
import torch

from labo.reel.angles import ecarts

BORNES = (0, 1.5, 3, 5, 8, 12, 91)


def principal():
    from labo.posterieur import cellules, verite

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("objet", type=Path)
    p.add_argument("rasters", type=Path)
    p.add_argument("vecteurs", type=Path)
    p.add_argument("journal", type=Path)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    a = p.parse_args()
    poses = json.loads((a.objet / "objet.json").read_text(encoding="utf-8"))["poses"]
    vues = {m[1]: json.loads(m[2]) for m in re.finditer(r"^(\S+) (\[[\d, ]+\])", a.journal.read_text(), re.M)}
    alea, par = np.random.default_rng(0), {}
    for f in sorted(a.rasters.glob(f"{a.objet.name}_*__0.pt")):
        cas = f.stem.rsplit("__", 1)[0]
        d = torch.load(f, weights_only=False)
        e, noms = verite(cas, d)
        _, _, _, pur = cellules(d, "cpu", e)
        ia, ib = (np.flatnonzero(pur.numpy() & (e == next(i for i, n in enumerate(noms) if n and x in n))) for x in (a.a, a.b))
        if min(len(ia), len(ib)) < 50:
            continue
        ia, ib = alea.choice(ia, min(len(ia), 2000), False), alea.choice(ib, min(len(ib), 2000), False)
        P, N = d["P"].numpy()[ia].astype(float), d["N"].numpy()[ia].astype(float)
        h = np.stack([ecarts(P, N, np.array(poses[v]["C"], float), np.array(poses[v]["lumieres"], float)) for v in vues[cas]], 1).min(1)
        with np.load(a.vecteurs / f"{f.stem}.npz") as z:
            v, biais = torch.from_numpy(z["z"].astype(np.float32)), float(z["biais"])
        s = (biais - torch.cdist(v[ia], v[ib]) ** 2).mean(1).numpy()
        for k in range(len(BORNES) - 1):
            i = (h >= BORNES[k]) & (h < BORNES[k + 1])
            if i.sum() >= 20:
                par.setdefault(k, []).append((s[i].mean(), i.sum()))
        par.setdefault("corr", []).append((np.corrcoef(h[h < 45], s[h < 45])[0, 1], 1))
    for k in range(len(BORNES) - 1):
        if k in par:
            print(f"angle {BORNES[k]:>4}-{BORNES[k + 1]:<4} log-cote {np.mean([x for x, _ in par[k]]):6.2f}  sur {len(par[k])} poses, {sum(n for _, n in par[k])} cellules")
    print(f"corrélation angle et log-cote, moyenne des poses {np.mean([x for x, _ in par['corr']]):.2f}")


if __name__ == "__main__":
    principal()

"""L'extraction sur GPU (`mesurer.py`) contre l'extraction des vraies photos (`affinite_contexte/extraction.py`), sur les scènes jumelles : python -m labo.sim2.verifier <jumelles> <sortie> --scenes 0,1,2"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.descripteurs import depuis_cache, descripteurs
from labo.sim2 import traceur as T
from labo.sim2.comparer import cas_de
from labo.sim2.mesurer import mesurer

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("jumelles", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--scenes", default="0,1,2,5,11,12,17,20,22,24,28,34,38")
    a = p.parse_args()
    ech = json.loads((a.sortie / "echelle.json").read_text())
    s, sep = torch.tensor(ech["echelle"], device="cuda"), ech["separation"]
    for n in map(int, a.scenes.split(",")):
        d = a.jumelles / f"{n:05d}"
        desc = json.loads((d / "scene.json").read_text())
        with np.load(d / "geo.npz") as z:
            sc = T.Scene(desc, {k: z[k] for k in z.files})
        c = torch.load(a.sortie / "lots" / f"{cas_de(n, 3)}.cache", weights_only=False)
        A = depuis_cache(c, None, "cuda")
        B, e, _, place = mesurer(sc, 3, [int(k) for k in c["vues"]], spp=(128, 128))
        o = place["origine"] - c["origine"]
        meme = A.q == B.q and (A.q == 1 or not o.any())
        if not meme:
            print(n, "grilles décalées", o, A.q, B.q)
            continue
        # Cellules communes, par leur place dans l'image entière
        cle = lambda l, org: (l.grille // l.W * l.q + int(org[0])) * 10_000 + l.grille % l.W * l.q + int(org[1])
        ga, gb = cle(A, c["origine"]), cle(B, place["origine"])
        i = torch.searchsorted(ga, gb).clamp(max=len(ga) - 1)
        m = ga[i] == gb
        i, j = i[m], torch.nonzero(m)[:, 0]
        dp = (A.P[A.rep[i]] - B.P[B.rep[j]]).norm(dim=1)
        okr = (A.ok[A.rep[i]] == B.ok[B.rep[j]]).float().mean()
        oka = (A.oka[i] == B.oka[j]).float().mean()
        vis = (A.oka[i].any(-1) == B.oka[j].any(-1)).float().mean()
        xa, xb = descripteurs(A)[0], descripteurs(B)[0]
        ecart = float((((xb[j] - xa[i]) / s[: xa.shape[1]]).clamp(-10, 10) ** 2).mean().sqrt()) / sep
        print(f"{n:2d} grille {'même' if meme else 'autre'} cellules {len(ga)} {len(gb)} communes {len(i)} | point {float(dp.quantile(0.99)):.4f} mm | drapeaux ref {float(okr):.4f} autres {float(oka):.4f} vues {float(vis):.4f}"
              f" | fermé {float((A.ferme.mean() - B.ferme.mean()).abs()):.4f} reçu {float(B.recu.mean() / A.recu.mean().clamp_min(1e-9)):.3f} | écart {ecart:.3f}", flush=True)

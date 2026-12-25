"""Où se perd la réflectance ? Régression linéaire de la réflectance vraie d'une cellule depuis chaque étage d'un réseau à cadres.

python -m labo.sonde <poids> --apprises <rasters> --neuves <rasters> : apprise sur les premières, jugée sur les secondes, dedans et hors des cavités.
Les scènes doivent porter leur réflectance vraie (`labo.trace.cibles`)."""

import argparse
from pathlib import Path

import numpy as np
import torch

from labo.apprendre import cadres_de, entier
from labo.gpu import charger

NOMS = ["miroir", "6 deg", "15 deg", "38 deg", "teinte", "relief", "lustre"]
CIBLES = [[0], [2], [4], [7], [8, 9, 10], [11], [12]]


@torch.no_grad()
def etages(res, f, dev, n=600):
    """Traits de `n` cellules à chaque étage, réflectance vraie, part bouchée, matière."""
    c = entier(cadres_de([torch.load(f, weights_only=False)], dev)[0])
    if c.p is None:
        return None
    vus = {}
    h = [res.b1[-1].register_forward_hook(lambda m, i, o: vus.update(debut=o)), res.z.register_forward_pre_hook(lambda m, i: vus.update(fin=i[0]))]
    with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
        z = res([c])[0]
    [x.remove() for x in h]
    ok = torch.nonzero(~c.p[0].isnan() & (c.e >= 0))
    if len(ok) < n:
        return None
    y, x = ok[torch.randperm(len(ok), generator=torch.Generator().manual_seed(0))[:n].to(dev)].T
    prendre = lambda t: t[0, :, y, x].T.float().cpu()
    entree = ((c.r.x - res.moyenne[:, None, None]) / res.ecart[:, None, None]).clamp(-6, 6)
    return {"entrée": entree[:, y, x].T.cpu(), "début": prendre(vus["debut"]), "fin": prendre(vus["fin"]), "z": prendre(z)}, c.p[:, y, x].T.cpu(), c.r.x[0, y, x].cpu(), c.e[y, x].cpu()


def reunir(res, dossier, dev, limite):
    R = [r for f in sorted(Path(dossier).glob("*_*.pt"))[:limite] if (r := etages(res, f, dev))]
    k = R[0][0].keys()
    return {n: torch.cat([r[0][n] for r in R]) for n in k}, torch.cat([r[1] for r in R]), torch.cat([r[2] for r in R]), np.repeat(np.arange(len(R)), [len(r[1]) for r in R])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("poids")
    p.add_argument("--apprises", required=True)
    p.add_argument("--neuves", required=True)
    p.add_argument("--limite", type=int, default=400)
    a = p.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    res = charger(a.poids, torch.device(dev))
    X, Y, _, _ = reunir(res, a.apprises, dev, a.limite)
    X2, Y2, bouche, scene = reunir(res, a.neuves, dev, a.limite)
    print(len(np.unique(scene)), "vues neuves,", int((bouche > 0.4).sum()), "cellules en cavité sur", len(bouche))
    rien = (Y2 - Y.mean(0)).abs()
    for nom in X:
        m, s = X[nom].mean(0), X[nom].std(0).clamp_min(1e-3)
        A, B = (torch.cat([(t - m) / s, torch.ones(len(t), 1)], 1).double() for t in (X[nom], X2[nom]))
        W = torch.linalg.solve(A.T @ A + 30 * torch.eye(A.shape[1]).double(), A.T @ Y.double())
        e = (B @ W - Y2).abs().float()
        ligne = lambda ici: " ".join(f"{q} {float(e[ici][:, c].mean()):.3f}/{float(rien[ici][:, c].mean()):.3f}" for q, c in zip(NOMS, CIBLES))
        print(f"{nom:7s} hors cavité {ligne(bouche <= 0.4)} | cavité {ligne(bouche > 0.4)}", flush=True)

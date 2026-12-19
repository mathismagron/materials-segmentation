"""E056c. Ellipsoïde tenu hors apprentissage. Aucune entrée de vérité dans la partition."""
import argparse
import json
import math
from pathlib import Path

import torch
from torch.nn.functional import normalize
import numpy as np

from matseg.apprendre import charger
from matseg.materiaux_continus import profil, simuler
from matseg.noter_ouverte import mesurer, ari
from matseg.partition_ouverte import exporter


def sphere(n):
    i = torch.arange(n)
    z = 1-(2*i+1)/n
    t = math.pi*(3-math.sqrt(5))*i
    r = (1-z*z).sqrt()
    return torch.stack([r*t.cos(), r*t.sin(), z], -1)


def repere(n):
    x = normalize(torch.linalg.cross(torch.tensor([0., 0., 1.]).expand_as(n), n), dim=-1)
    return torch.stack([x, torch.linalg.cross(n, x), n], -1)


@torch.no_grad()
def essai(poids, sortie):
    torch.set_num_threads(2)
    net = charger(poids)
    rayon = torch.tensor([74., 44., 62.])
    xyz = sphere(6000)*rayon
    n = normalize(xyz/rayon.square(), dim=-1)
    axe = sphere(48)
    camera = 650*axe
    t = torch.arange(20)*math.pi/5
    r = torch.linspace(160., 510., 20)
    led = camera[:, None] + torch.stack([r*t.cos(), r*t.sin(), t*0], -1) @ repere(axe)
    mat = torch.tensor([[.033, .045, .045, .045, 0.], [.16, .035, .035, .035, 0.],
                        [.61, .055, .055, .055, 0.], [.12, .91, .55, .28, 1.]])
    cote = xyz[:, 2]+7*torch.sin(xyz[:, 0]/20)
    y = torch.bucketize(cote, torch.tensor([-36., -12., 12., 36.])) % len(mat)
    peinture = torch.tensor([[.65, .12, .07], [.08, .11, .77]])[(xyz[:, 0] > 0).long()]
    for nom, couleur in (("original", peinture), ("recolore", .9-peinture)):
        torch.manual_seed(56031)
        z, comptes = [], []
        for i in range(0, len(n), 128):
            s = slice(i, i+128)
            base = repere(n[s]).transpose(-1, -2)[:, None]
            position = xyz[s, None, None]
            l = normalize((led-position) @ base, dim=-1)
            v = normalize((camera[:, None]-position) @ base, dim=-1)
            x, nb = profil(*simuler(mat[y[s]], albedo=couleur[s], geometrie=(l, v)))
            z.append(net(x))
            comptes.append(nb)
        exporter(sortie/nom, np.arange(len(n)), xyz.numpy(), n.numpy(),
                 torch.cat(z).numpy(), torch.cat(comptes).numpy())
    a, b = [np.load(sortie/nom/"partition.npz")["labels"] for nom in ("original", "recolore")]
    scores = dict(original=mesurer(y.numpy(), a), recolore=mesurer(y.numpy(), b), accord=ari(a, b))
    np.savez(sortie/"reference.npz", y=y.numpy(), peinture=peinture.numpy())
    (sortie/"scores.json").write_text(json.dumps(scores, indent=2), encoding="utf-8")
    print(scores)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--poids", type=Path, default=Path("runs/E055/local/meilleur.pt"))
    ap.add_argument("--sortie", type=Path, default=Path("runs/E056/inedit"))
    args = ap.parse_args()
    essai(args.poids, args.sortie)

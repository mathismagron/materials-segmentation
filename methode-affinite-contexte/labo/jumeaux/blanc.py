"""E263 : ce qui dépasse la couleur de base près du miroir est-il blanc (un reflet) ou coloré (de la lumière revenue de l'intérieur) ? python -m labo.jumeaux.blanc <dossier .btf>

Pour chaque classe et chaque tranche d'angle au miroir : droite `surplus d'un canal = blanc + couleur x albédo du canal`, ajustée sur les canaux d'une même matière puis moyennée."""
import sys
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.ajuster import DEV, couples
from labo.sim2.mesurees import lire, valeurs

BORNES = (0, 5, 10, 15, 20, 30, 40, 60)
if __name__ == "__main__":
    T = {}
    for f in sorted(Path(sys.argv[1]).glob("*.btf")):
        m = lire(f, DEV)
        d = torch.as_tensor(m.directions, dtype=torch.float32)
        i = couples(d, n=6000)
        t = torch.randperm(len(m.V), generator=torch.Generator().manual_seed(1))[:400].to(DEV)
        M = torch.zeros(len(i), 3)
        for v in i[:, 0].unique().tolist():
            k = torch.nonzero(i[:, 0] == v)[:, 0]
            M[k] = (valeurs(m, t, d[v].to(DEV).expand(len(t), 3)).mean(0).cpu() * np.pi / d[:, 2:].clamp_min(0.05))[i[k, 1]]
        V, L = d[i[:, 0]], d[i[:, 1]]
        th = torch.rad2deg(torch.acos(torch.nn.functional.normalize(V + L, dim=1)[:, 2].clamp(-1, 1)))
        ph = torch.rad2deg(torch.acos((V * L).sum(1).clamp(-1, 1)))  # entre lampe et caméra
        loin = ph > 25  # sans la rétrodiffusion
        base = M[(th > 30) & (th < 50) & loin].mean(0)
        T.setdefault(f.stem[:-2], []).append((base.numpy(), np.stack([(M[(th >= a) & (th < b) & loin].mean(0) - base).numpy() for a, b in zip(BORNES, BORNES[1:])]), float((M[(ph < 15) & (th > 12)].mean(0) / M[(ph > 30) & (ph < 50) & (th > 12)].mean(0)).mean())))
    for c, l in T.items():
        col = [x for x in l if np.ptp(x[0]) > 0.12]
        b, w = [], []
        for base, E, _ in col:
            s = np.polyfit(base, E.T, 1)  # [pente, ordonnée] par tranche
            b.append(s[0]), w.append(s[1])
        dire = lambda x: " ".join(f"{z:+.2f}" for z in np.median(x, 0)) if len(x) else ""
        print(f"{c:10s} {len(col):2d} colorées | blanc {dire(w)} | part de la couleur {dire(b)} | rétrodiffusion {np.median([x[2] for x in l]):.2f}", flush=True)
        print(" " * 10, "surplus moyen de toutes", dire([x[1].mean(1) for x in l]))

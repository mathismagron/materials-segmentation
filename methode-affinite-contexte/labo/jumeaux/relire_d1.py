"""D1 sur des photos hybrides, l'avis de P9 restant celui de la photo.   python -m labo.jumeaux.relire_d1 <sortie.json> <poids> <objet> <nom>=<dossier de refs> ..."""

import json
import sys
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.paires import juger


@torch.no_grad()
def principal():
    from labo import yeux
    from labo.apprendre import cadres_de
    from labo.exporter_z import vecteurs
    from labo.multi import depuis
    from labo.reel.cotes import verite_de

    sortie, net, objet, T = Path(sys.argv[1]), depuis(sys.argv[2], torch.device("cuda")).eval(), sys.argv[3], {}
    avis = Path.home() / "s/finale_j60" / objet / "avis/P9v"
    for x in sys.argv[4:]:
        nom, d_ = x.split("=")
        R, C = [], {}
        for f in sorted(Path(d_).glob(f"{objet}_*__0.pt")):
            d = yeux.charger([f], avis)[0]
            e, noms = verite_de(f.stem.rsplit("__", 1)[0], d)
            h = np.random.default_rng(int(d["ref"]))
            M = [int(m) for m in np.unique(e[e > 0]) if (e == m).sum() >= 200]
            t = {m: h.choice(np.flatnonzero(e == m), min(400, int((e == m).sum())), False) for m in M}
            z, b = vecteurs(net, cadres_de([{**d, "e": torch.full((len(d["P"]),), -1)}], "cuda"), 2)
            i, y = np.concatenate([t[m] for m in M]), np.repeat(M, [len(t[m]) for m in M])
            q = (b - torch.cdist(z[i].float(), z[i].float()) ** 2).cpu().numpy()
            a, c = np.triu_indices(len(i), 1)
            w = 1 / np.array([len(t[m]) for m in M])[np.searchsorted(M, y)]
            R.append((*juger(q[a, c], y[a] == y[c], w[a] * w[c]), float(d["x"][103].float().median()), float(d["x"][104].float().median())))
            for m in M:
                for k in M:
                    if m < k:
                        C.setdefault(f"{noms[m][:12]}|{noms[k][:12]}", []).append(float(q[np.ix_(y == m, y == k)].mean()))
        r = np.mean(R, 0)
        T[nom] = {"aire": r[0], "perte": r[1], "residu": r[2], "confiance": r[3], "couples": {k: float(np.mean(z)) for k, z in C.items()}}
        print(f"{objet} {nom:14s} vues {len(R)} aire {r[0]:.3f} perte {r[1]:.3f} résidu {r[2]:.2f} confiance {r[3]:.2f} | " + " ".join(f"{k} {z:+.1f}" for k, z in list(T[nom]["couples"].items())[:6]), flush=True)
    sortie.write_text(json.dumps(T, ensure_ascii=False, indent=1, default=float))


principal()

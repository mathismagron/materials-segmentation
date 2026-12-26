"""Les vraies mesures sont-elles couvertes par nos scènes ? python -m labo.sim2.couverture <sortie.json> --reel <dossiers> --lois ancienne=<dossier> nouvelle=<dossier>...

Chaque cellule réelle cherche la cellule de synthèse la plus proche, dans l'espace des canaux que lit le réseau (hors position et taille), chaque canal ramené à son écart-type sur le réel et la
synthèse réunis. Autant de scènes et de cellules pour chaque loi. On donne la médiane et le neuvième décile de cette distance, et la part des cellules réelles « couvertes » : plus proches
de la synthèse que ne le sont entre elles deux moitiés du réel (médiane). On mesure aussi l'inverse, la part de synthèse sans équivalent réel, et l'étendue de la loi.
"""

import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.descripteurs import N_CANAUX
from labo.sim2.stockage import lire_lecture

LUS = [i for i in range(N_CANAUX) if i < N_CANAUX - 7]  # sans normale, position ni taille de cellule : elles disent la pose, pas la matière


def lire(chemins, par_vue, h):
    """[N, C] : des cellules tirées au hasard dans chaque raster, et le relief moyen de la cellule."""
    X = []
    for c in chemins:
        d = lire_lecture(c)
        x = d["x"].float()
        i = torch.as_tensor(h.choice(x.shape[1], min(par_vue, x.shape[1]), replace=False))
        X.append(x[LUS][:, i].T)
    return torch.cat(X)


def proches(a, b, bloc=2048):
    """Distance de chaque ligne de `a` à la ligne la plus proche de `b`."""
    return torch.cat([torch.cdist(x, b).amin(1) for x in a.split(bloc)])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--reel", nargs="+", type=Path)
    p.add_argument("--lois", nargs="+")
    p.add_argument("--scenes", type=int, default=400)
    p.add_argument("--par_vue", type=int, default=400)
    p.add_argument("--graines", type=int, default=3)
    a = p.parse_args()
    objets = {}
    for d in a.reel:
        for f in sorted(d.glob("*.pt")):
            objets.setdefault(f.stem.split("_d")[0].replace("sphere_", ""), []).append(f)
    lois = {}
    for l in a.lois:
        nom, d = l.split("=")
        s = {}
        for x in d.split(","):
            for f in sorted(Path(x).expanduser().glob("*_*.pt")):
                s.setdefault((x, f.stem.split("_")[0]), []).append(f)
        lois[nom] = [v for _, v in sorted(s.items())]
    print({k: len(v) for k, v in objets.items()}, {k: len(v) for k, v in lois.items()}, flush=True)
    n = min(a.scenes, *(len(v) for v in lois.values()))
    R = {}
    for g in range(a.graines):
        h, alea = np.random.default_rng(g), random.Random(g)
        reel = {o: lire(f, 1500, h).cuda() for o, f in objets.items()}
        syn = {}
        for nom, s in lois.items():
            choix = alea.sample(s, n)
            syn[nom] = lire([alea.choice(f) for f in choix], a.par_vue, h).cuda()
        k = min(len(x) for x in syn.values())
        syn = {nom: x[torch.randperm(len(x), generator=torch.Generator().manual_seed(g))[:k].cuda()] for nom, x in syn.items()}
        tout = torch.cat([torch.cat(list(reel.values())), *(x[: k // 2] for x in syn.values())])
        e = ((tout.quantile(0.84, 0) - tout.quantile(0.16, 0)) / 2).maximum(0.25 * tout.std(0)).clamp_min(1e-3) if len(tout) < 100_000 else \
            torch.stack([(c.float().quantile(0.84) - c.float().quantile(0.16)) / 2 for c in tout[torch.randperm(len(tout))[:100_000].cuda()].T]).maximum(0.25 * tout.std(0)).clamp_min(1e-3)
        m = tout.median(0).values
        nor = lambda x: ((x - m) / e).clamp(-8, 8) / len(LUS) ** 0.5
        reel, syn = {o: nor(x) for o, x in reel.items()}, {o: nor(x) for o, x in syn.items()}
        for o, x in reel.items():
            i = torch.randperm(len(x), generator=torch.Generator().manual_seed(g)).cuda()
            propre = proches(x[i[: len(x) // 2]], x[i[len(x) // 2:]])
            for nom, y in syn.items():
                d = proches(x, y)
                R.setdefault(o, {}).setdefault(nom, []).append([float(d.median()), float(d.quantile(0.9)), float((d < 1.5 * propre.median()).float().mean())])
        for nom, y in syn.items():
            i = torch.randperm(len(y), generator=torch.Generator().manual_seed(g))[:20_000].cuda()
            z = y[i]
            d = proches(z[:5000], z[5000:])
            R.setdefault("etendue", {}).setdefault(nom, []).append([float(d.median()), float(d.quantile(0.9)), float(z.std(0).norm())])
    B = {o: {nom: np.mean(v, 0).round(4).tolist() for nom, v in r.items()} for o, r in R.items()}
    a.sortie.write_text(json.dumps({"scenes": n, "cellules": k, "resultats": B, "detail": R}, indent=1))
    noms = list(lois)
    print(f"{n} scènes et {k} cellules par loi, {a.graines} tirages")
    for o, r in B.items():
        print(f"{o:14s} " + " | ".join(f"{x} médiane {r[x][0]:.3f} d9 {r[x][1]:.3f} {'couvert' if o != 'etendue' else 'étendue'} {r[x][2]:.2f}" for x in noms), flush=True)

"""La boussole d'E265 : nos scènes sont-elles aussi difficiles que les vrais objets, pour la tête visuelle ? Le même calcul des deux côtés.

    python -m labo.jumeaux.difficulte --lots v8=<lot>:<yeux> [v9=<lot>:<yeux>] --reels moka_pot,sneakers [--racine ~/s/sonde_lu] [--sous avis/P9v]

Par photo et par couple de matières (au moins 60 cellules chacune) : la cote moyenne de l'avis, « même matière » au-dessus de zéro. On donne la part des couples au-dessus de −1 (confondus), les quartiles, la cote au sein d'une
matière, et l'aire : deux cellules tirées dans la photo, même matière ou non.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

MINI, N = 60, 200


def couples(z, b, e, graine=0):
    """[(matière a, matière b, cote)] d'une photo, et les cotes de paires pour l'aire."""
    alea = np.random.default_rng(graine)
    z = torch.as_tensor(z, dtype=torch.float32)
    T = {int(m): alea.choice(np.flatnonzero(e == m), min(N, int((e == m).sum())), False) for m in np.unique(e[e > 0]) if (e == m).sum() >= MINI}
    L, meme, autre = [], [], []
    for m in T:
        for k in T:
            if m <= k:
                c = b - torch.cdist(z[T[m]], z[T[k]]) ** 2
                L.append((m, k, float(c.mean())))
                (meme if m == k else autre).append(c.flatten()[torch.randint(c.numel(), (300,), generator=torch.Generator().manual_seed(graine))].numpy())
    return L, meme, autre


def resumer(nom, P):
    from labo.jumeaux.juger import aire

    A = np.array([c for L, _, _ in P for a, b, c in L if a != b])
    M = np.array([c for L, _, _ in P for a, b, c in L if a == b])
    ai = [aire(np.r_[np.concatenate(o), np.concatenate(m)], np.r_[np.zeros(sum(map(len, o))), np.ones(sum(map(len, m)))]) for _, m, o in P if o]
    if not len(A):
        return None
    q = np.quantile(A, [0.1, 0.25, 0.5, 0.75, 0.9])
    print(f"{nom:28s} {len(P):4d} photos {len(A):5d} couples | confondus {np.mean(A > -1):.2f} | entre " + " ".join(f"{x:+5.1f}" for x in q) + f" | dedans {np.median(M):+.1f} ({np.quantile(M, .1):+.1f}) | aire {np.mean(ai):.3f} (pire dixième {np.quantile(ai, .1):.3f})", flush=True)
    return {"confondus": float(np.mean(A > -1)), "quantiles": q.tolist(), "dedans": float(np.median(M)), "aire": float(np.mean(ai))}


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lots", nargs="*", default=[]), p.add_argument("--reels", default=""), p.add_argument("--racine", type=Path, default=Path.home() / "s/sonde_lu"), p.add_argument("--sous", default="avis/P9v")
    p.add_argument("--sortie", type=Path)
    a = p.parse_args()
    R, tous = {}, []
    for o in filter(None, a.reels.split(",")):
        from labo.reel.cotes import verite_de

        P, D = [], a.racine / "finale_j60" / o
        for f in sorted((D / "refs").glob(f"{o}_*__0.pt")):
            d = torch.load(f, weights_only=False)
            with np.load(D / a.sous / f"{f.stem}.npz") as z:
                P.append(couples(z["tete" if "tete" in z.files else "z"].astype(np.float32), float(z["biais"]), verite_de(f.stem.rsplit("__", 1)[0], d)[0]))
        R[o] = resumer(o, P)
        tous += P
    if tous:
        R["reels"] = resumer("TOUS LES RÉELS", tous)
    from labo.sim2.stockage import lire_lecture

    for x in a.lots:
        nom, lot, yeux = [x.split("=")[0], *x.split("=")[1].split(":")]
        P = []
        for f in sorted((Path(lot) / "rasters").glob("*.pt")):
            g = Path(yeux) / f"{f.stem}.npz"
            if g.exists():
                e = lire_lecture(f)["e"].numpy().astype(int) + 1
                with np.load(g) as z:
                    P.append(couples(z["tete"].astype(np.float32), float(z["biais"]), e))
        if P:
            R[nom] = resumer(nom, P)
    if a.sortie:
        a.sortie.write_text(json.dumps(R))


if __name__ == "__main__":
    principal()

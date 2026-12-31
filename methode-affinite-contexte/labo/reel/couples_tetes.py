"""Ce que des têtes visuelles disent de chaque couple de matières, vite, sur quelques objets : pour arrêter tôt un entraînement qui n'apprend pas ce qu'on attend.

    python -m labo.reel.couples_tetes P5=<avis> P7=<avis> --objets sneakers,minotaur [--rasters <dossier>]

Une tête nouvelle se lit au même zéro qu'une ancienne par sa cote **relative** : cote entre deux matières, moins la moyenne de leurs cotes internes. Un zéro qui glisse ne compte donc pas pour un gain.
`--rapport` la divise par la cote interne moyenne de la tête sur l'objet : deux têtes d'échelles différentes se comparent alors aussi (relecture du 2026-12-30).
"""

import argparse
import os
from pathlib import Path

import numpy as np
import torch

from labo.reel.avis import S


def cotes(z, biais, e, tirages=4000, graine=0):
    """{(a, b): cote moyenne} entre matières (a = b : à l'intérieur), et {(a, b): cote relative}. `z` [N, D], `e` [N], 0 ou moins : pas jugé."""
    h, z = np.random.default_rng(graine), np.asarray(z, np.float32)
    ms = [m for m in np.unique(e[e > 0]) if (e == m).sum() >= 20]
    C = {}
    for i, a in enumerate(ms):
        for b in ms[i:]:
            x, y = h.choice(np.flatnonzero(e == a), tirages), h.choice(np.flatnonzero(e == b), tirages)
            ok = x != y
            C[a, b] = float(np.clip(biais - ((z[x] - z[y])[ok] ** 2).sum(1), -6, 6).mean())
    return C, {(a, b): c - (C[a, a] + C[b, b]) / 2 for (a, b), c in C.items() if a != b}


def lire(objet, dossiers, rasters):
    """Descriptions de chaque tête, toutes vues bout à bout, et la matière de chaque cellule."""
    from labo.bords import avis_cellules
    from labo.reel import zones
    from labo.reel.frontieres import verite_pixels
    from labo.visuel import verite_cellules

    Z, E, B = {t: [] for t in dossiers}, [], {}
    for f in sorted(rasters.glob(f"{objet}_*_v8__0.pt")):
        cas, d = f.stem.removesuffix("__0"), torch.load(f, weights_only=False)
        p = d["place"]
        e = np.asarray(verite_cellules(verite_pixels(cas).astype(np.uint8), p["forme"], p["origine"], np.sort(p["cellules"]))).astype(int)
        e = np.where((e > 0) & (e < 255), e, 0)
        if objet == "sneakers":
            e = np.where(zones.cote(d["P"].float().numpy()) == -1, e, 0)
        E.append(e)
        for t, x in dossiers.items():
            r = avis_cellules(x, cas)
            Z[t].append(torch.cat([z * q**0.5 for q, z, _ in r], 1).numpy())
            B[t] = sum(q * b for q, _, b in r)
    return {t: np.concatenate(z) for t, z in Z.items()}, B, np.concatenate(E)


def noms_de(objet):
    import json

    from labo.reel.avis import DEV2, MESURES
    from labo.reel.frontieres import PELUCHES
    from labo.visuel import BANC, DEV3

    if objet in BANC:
        return {m.get("id", i): m["nom"] for i, m in enumerate(json.loads((Path(os.environ["MATERIALS_SEG_DATA"]) / "synthetic" / objet / "verite/materiaux.json").read_text(encoding="utf-8"))["materiaux"], 1)}
    if objet in (*DEV2, *DEV3, *MESURES, *PELUCHES):
        B = Path.home() / "donnees" / ("dev2-affinite" if objet in DEV2 else "dev3-affinite" if objet in DEV3 else "openillumination" if objet in PELUCHES else "bonn2012")
        return {m.get("id", i): m["nom"] for i, m in enumerate(json.loads((B / objet / "verite/materiaux.json").read_text(encoding="utf-8"))["materiaux"], 1)}
    from labo.reel.cotes import verite_de

    f = sorted((S / "e102/refs").glob(f"{objet}_*_v8__0.pt"))[0]
    return dict(enumerate(verite_de(f.stem.removesuffix("__0"), torch.load(f, weights_only=False))[1]))


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tetes", nargs="+")
    p.add_argument("--objets", type=lambda t: t.split(","), required=True)
    p.add_argument("--rasters", type=Path, default=S / "e102/refs")
    p.add_argument("--rapport", action="store_true", help="cote relative divisée par la cote interne moyenne de la tête")
    p.add_argument("--n", type=int, default=30, help="couples montrés, les plus proches d'abord")
    a = p.parse_args()
    assert not {"straw_hat", "obj_16_friends_cup", "obj_18_fabric_hat"} & set(a.objets), "preuve finale"
    tetes = dict(x.split("=", 1) for x in a.tetes)
    for o in a.objets:
        Z, B, e = lire(o, tetes, a.rasters)
        noms = noms_de(o)
        R = {t: cotes(Z[t], B[t], e) for t in tetes}
        for t in tetes if a.rapport else ():
            C, r = R[t]
            interne = np.mean([c for (x, y), c in C.items() if x == y])
            R[t] = C, {c: v / interne for c, v in r.items()}
        print(f"\n{o}, cote puis {'rapport' if a.rapport else 'cote relative'}\n{'':44s}" + "".join(f"{t:>8s}" for t in tetes) + "  |" + "".join(f"{t:>8s}" for t in tetes))
        premiers = R[next(iter(tetes))]
        for c in sorted(premiers[0], key=lambda c: (c[0] != c[1], -np.mean([R[t][0][c] for t in tetes])))[: a.n + len(noms)]:
            dire = lambda k: str(noms.get(int(k), k))[:20]
            rel = "".join(f"{R[t][1][c]:+8.{2 if a.rapport else 1}f}" for t in tetes) if c[0] != c[1] else ""
            print(f"  {(dire(c[0]) if c[0] == c[1] else dire(c[0]) + ' / ' + dire(c[1])):42s}" + "".join(f"{R[t][0][c]:+8.1f}" for t in tetes) + "  |" + rel, flush=True)


if __name__ == "__main__":
    principal()

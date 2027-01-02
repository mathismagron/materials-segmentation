"""E258 : les mêmes couples de matières, sur la photo et sur ses copies. Diagnostic : lit la vérité.

    python -m labo.jumeaux.confronter <sortie.json> --objets moka_pot,sneakers --versions photo,A,B,C,D --avis P9v=avis/P9v D1c=z/D1c [--racine ~/s]

Pour chaque objet, chaque couple de matières et chaque avis : la cote moyenne (« même matière » au-dessus de zéro) entre cellules d'une même photo, puis entre photos. `photo` lit `finale_j60/<objet>`, une copie `X` lit `finale_X_j60/<objet>`.
Puis le compte de la fiche E258 : parmi les couples que la photo confond (cote au-dessus de −1), la part que chaque copie confond aussi (au-dessus de −1, ou à moins de 1 de la photo).
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

SEUIL, TOLERANCE = -1.0, 1.0


def dossier(racine, version, objet):
    return racine / ("finale_j60" if version == "photo" else f"finale_{version}_j60") / objet


def cotes(racine, version, objet, avis, n=300, mini=60):
    """{avis: {(m, k): (cote dans la photo, cote entre photos, nombre de photos)}} et les noms."""
    from labo.reel.cotes import verite_de

    D, noms = dossier(racine, version, objet), None
    Z = {a: {} for a in avis}
    fichiers = sorted((D / "refs").glob(f"{objet}_*__0.pt"))
    assert fichiers, D
    dans = {a: {} for a in avis}
    for f in fichiers:
        d = torch.load(f, weights_only=False)
        e, noms = verite_de(f.stem.rsplit("__", 1)[0], d)
        alea = np.random.default_rng(int(d["ref"]))
        tirees = {int(m): alea.choice(np.flatnonzero(e == m), min(n, int((e == m).sum())), False) for m in np.unique(e[e > 0]) if (e == m).sum() >= mini}
        for a, sous in avis.items():
            g = D / sous / f"{f.stem}.npz"
            if not g.exists():
                raise FileNotFoundError(g)
            with np.load(g) as z:
                v, b = torch.from_numpy(z["tete" if "tete" in z.files else "z"].astype(np.float32)), float(z["biais"])
            assert len(v) == len(e), (len(v), len(e), g)
            for m in tirees:
                Z[a].setdefault(m, []).append(v[tirees[m][:150]])
                for k in tirees:
                    if m <= k:
                        dans[a].setdefault((m, k), []).append(float((b - torch.cdist(v[tirees[m]], v[tirees[k]]) ** 2).mean()))
            Z[a]["biais"] = b
    s = {}
    for a in avis:
        b, t = Z[a].pop("biais"), {m: torch.cat(x) for m, x in Z[a].items()}
        s[a] = {(m, k): (float(np.mean(dans[a][m, k])) if (m, k) in dans[a] else None, float((b - torch.cdist(t[m], t[k]) ** 2).mean()), len(dans[a].get((m, k), ()))) for m in t for k in t if m <= k}
    return s, noms


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets", required=True)
    p.add_argument("--versions", default="photo,A,B,C,D")
    p.add_argument("--avis", nargs="+", default=["P9v=avis/P9v", "D1c=z/D1c"])
    p.add_argument("--racine", type=Path, default=Path.home() / "s")
    a = p.parse_args()
    avis, versions, tout = dict(x.split("=") for x in a.avis), a.versions.split(","), {}
    for o in a.objets.split(","):
        R = {}
        for v in versions:
            try:
                R[v], noms = cotes(a.racine, v, o, avis)
            except (AssertionError, FileNotFoundError) as x:
                print("absent", o, v, str(x)[:120])
        if "photo" not in R:
            continue
        tout[o] = {"noms": noms, "cotes": {v: {n: {f"{m},{k}": c for (m, k), c in t.items()} for n, t in r.items()} for v, r in R.items()}}
        for n in avis:
            print(f"== {o} {n} (dans la photo)" + "".join(f"{v:>8s}" for v in R))
            for (m, k), c in sorted(R["photo"][n].items(), key=lambda x: (x[0][0] != x[0][1], x[0])):
                f = lambda v: R[v][n].get((m, k), (None,))[0]
                print(f"{noms[m][:22]:>22s} | {noms[k][:22]:22s}" + "".join(f"{f(v):8.1f}" if f(v) is not None else "       ." for v in R))
    print("\nparmi les couples confondus par la photo, part confondue aussi par la copie, puis cote moyenne de tous les couples et au sein d'une matière")
    for n in avis:
        for place, nom in ((0, "dans la photo"), (1, "entre photos")):
            l = []
            for v in versions:
                x = [(t["cotes"]["photo"][n][c][place], t["cotes"][v][n][c][place], c) for t in tout.values() if v in t["cotes"] for c in t["cotes"]["photo"][n] if c in t["cotes"][v][n]]
                x = [q for q in x if q[0] is not None and q[1] is not None]
                autre, meme = [q for q in x if len(set(q[2].split(","))) == 2], [q for q in x if len(set(q[2].split(","))) == 1]
                conf = [q for q in autre if q[0] > SEUIL]
                part = np.mean([q[1] > SEUIL or abs(q[1] - q[0]) < TOLERANCE for q in conf]) if conf else float("nan")
                faux = np.mean([q[1] > SEUIL for q in autre if q[0] <= SEUIL]) if any(q[0] <= SEUIL for q in autre) else float("nan")
                l.append(f"{v} {part:.2f} ({len(conf)}) faux {faux:.2f} autres {np.mean([q[1] for q in autre]):+.1f} même {np.mean([q[1] for q in meme]):+.1f}" if autre else f"{v} : aucun couple")
            print(f"{n} {nom} : " + " | ".join(l))
    a.sortie.write_text(json.dumps(tout, ensure_ascii=False))


if __name__ == "__main__":
    principal()

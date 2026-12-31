"""E197 : pour une faute, l'information existe-t-elle dans ce que nous lisons ? Une droite apprise sur l'objet lui-même, jugée sur des pièces qu'elle n'a pas vues.

    python -m labo.reel.sonde_fautes "d06_lanterne:cuivre_martele/nickel" "d09_radio:plastique_brillant/plastique_satine" ... --pieces <pièces> --tetes P9=<avis> L12=<avis> [--miroir <mesures de labo.miroir>]

Pour chaque famille de mesures : l'aire entre les deux matières sur des couples de pièces mis de côté, et en face la même aire entre deux moitiés, d'un seul tenant, d'une même matière. Une droite sépare toujours un peu deux endroits d'une même
matière : seul l'écart entre les deux nombres compte.
- information lue : 0,90 au moins, et 0,10 au-dessus des moitiés. La faute vient alors de l'interprétation (cause 2)
- sinon, elle n'est pas dans ces mesures-là. Reste à la chercher dans les photos (cause 1) ou à montrer qu'elle n'y est pas (cause 4)
Pour une matière coupée, la lecture s'inverse : une famille où l'aire entre les deux morceaux ne dépasse pas celle des moitiés dit « même matière ».
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from labo.examen import aire, droite
from labo.posterieur import COULEUR, REFLET

from affinite_contexte.descripteurs import N_TEXTURE, TRANCHES

TEXTURE = [*range(2 + 2 * len(TRANCHES), 2 + 2 * len(TRANCHES) + N_TEXTURE)]
FAMILLES = {"reflet des réseaux": REFLET, "relief des réseaux": TEXTURE, "couleur diffuse": COULEUR}


def separer(X, ga, gb, g, tours=30, graine=0):
    """Aire entre pièces : chaque couple de pièces (a, b) est jugé par une droite apprise sur les autres. Une pièce compte pour une, par sa moyenne sur la droite."""
    h, R = np.random.default_rng(graine), []
    if min(len(ga), len(gb)) < 3:
        return np.nan
    plis = min(5, len(ga), len(gb))
    for _ in range(max(1, tours // plis)):
        pa, pb = (np.array_split(h.permutation(x), plis) for x in (ga, gb))
        sa, sb = [], []
        for qa, qb in zip(pa, pb):
            A, B = np.isin(g, np.setdiff1d(ga, qa)), np.isin(g, np.setdiff1d(gb, qb))
            w = droite(np.r_[X[A], X[B]], np.r_[np.zeros(A.sum()), np.ones(B.sum())])
            c = (X[A].mean(0) + X[B].mean(0)) @ w / 2
            e = np.std(np.r_[X[A] @ w - X[A].mean(0) @ w, X[B] @ w - X[B].mean(0) @ w]) + 1e-9
            sa += [(X[g == k].mean(0) @ w - c) / e for k in qa]
            sb += [(X[g == k].mean(0) @ w - c) / e for k in qb]
        R.append(aire(np.array(sa), np.array(sb)))
    return float(np.mean(R))


def moities(P, G, g):
    c = np.array([P[g == k].mean(0) for k in G])
    s = (c - c.mean(0)) @ np.linalg.svd(c - c.mean(0), full_matrices=False)[2][0]
    o = np.asarray(G)[np.argsort(s)]
    return o[: len(o) // 2], o[len(o) // 2:]


def groupes(objet, pieces, cartes):
    """Groupe où la carte range chaque pièce, à la majorité de ses cellules."""
    D = np.zeros((600, 256))
    for f in sorted((pieces / objet / "3d").glob(f"{objet}_*_v8.npz")):
        with np.load(f) as z, np.load(cartes / objet / "3d" / f.name) as y:
            a, b = (dict(zip(x["cellules"].tolist(), x["e"].tolist())) for x in (z, y))
            c = [k for k in a if k in b]
            np.add.at(D, ([a[k] for k in c], [b[k] for k in c]), 1)
    return D.argmax(1)


def charger(objet, pieces, tetes, rasters, par=60):
    """Cellules tirées dans chaque pièce pure de chaque vue : {famille: X}, pièce, matière de la pièce, place."""
    from labo.bords import avis_cellules
    from labo.reel import zones
    from labo.reel.frontieres import verite_pixels
    from labo.sim2.stockage import lire_lecture

    V, D = [], np.zeros((600, 256))
    for f in sorted((pieces / objet / "3d").glob(f"{objet}_*_v8.npz")):
        d = lire_lecture(rasters / f"{f.stem}__0.pt")
        with np.load(f) as z:
            (h, w, q), (y0, x0) = (int(v) for v in z["forme"]), (int(v) for v in z["origine"])
            o = np.argsort(z["cellules"])
            c, e = z["cellules"].astype(np.int64)[o], z["e"].astype(np.int64)[o]
        v, M = verite_pixels(f.stem)[y0:y0 + h * q, x0:x0 + w * q], np.zeros((h * q, w * q), int)
        M[: v.shape[0], : v.shape[1]] = v
        m = M[q // 2::q, q // 2::q].ravel()[c]
        m[m == 255] = 0
        P = d["P"].float().numpy()
        if objet == "sneakers":
            m = np.where(zones.cote(P) == -1, m, 0)
        np.add.at(D, (e, m), 1)
        V.append((f.stem, d["x"].float().numpy(), P, e, m))
    D[:, 0] = 0
    pure = (D.max(1) >= 0.9 * np.maximum(D.sum(1), 1)) & (D.sum(1) > 40)
    h, S = np.random.default_rng(0), []
    for cas, x, P, e, m in V:
        i = np.concatenate([h.permutation(np.flatnonzero((e == k) & (m == D[k].argmax())))[:par] for k in np.unique(e) if pure[k]] or [np.zeros(0, int)]).astype(int)
        F = {n: x[l][:, i].T for n, l in FAMILLES.items()}
        for t, dossier in tetes.items():
            F[t] = torch.cat([z for _, z, _ in avis_cellules(dossier, cas)], 1).numpy()[i]
        S.append((F, e[i], P[i]))
    X = {n: np.concatenate([s[0][n] for s in S]).astype(np.float64) for n in S[0][0]}
    return {n: (v - np.median(v, 0)) / (np.subtract(*np.quantile(v, [0.9, 0.1], 0)) / 2.5 + 1e-3) for n, v in X.items()}, np.concatenate([s[1] for s in S]), D.argmax(1), np.concatenate([s[2] for s in S])


def principal(argv=None):
    from labo.reel.avis import S
    from labo.reel.couples_tetes import noms_de

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("fautes", nargs="+")
    p.add_argument("--pieces", type=Path, nargs="+", required=True)
    p.add_argument("--tetes", nargs="*", default=[])
    p.add_argument("--miroir", type=Path)
    p.add_argument("--rasters", type=Path, nargs="+", default=[S / "e102/refs"])
    p.add_argument("--cartes", type=Path, help="une matière coupée s'écrit objet:matière. Ses deux plus gros morceaux dans ces cartes sont alors comparés")
    p.add_argument("--json", type=Path)
    a = p.parse_args(argv)
    T, vus = {}, {}
    for f in a.fautes:
        objet, _, couple = f.partition(":")
        if objet not in vus:
            pieces = next(x for x in a.pieces if (x / objet / "3d").exists())
            rasters = next(x for x in a.rasters if list(x.glob(f"{objet}_*__0.pt")))
            vus = {objet: (*charger(objet, pieces, dict(t.split("=", 1) for t in a.tetes), rasters), {v: k for k, v in noms_de(objet).items()})}
        X, g, de, P, rang = vus[objet]
        if "/" in couple:
            ga, gb = (np.array([k for k in np.unique(g) if de[k] == rang[m]]) for m in couple.split("/"))
        else:
            siennes, dans = np.array([k for k in np.unique(g) if de[k] == rang[couple]]), groupes(objet, pieces, a.cartes)
            u, n = np.unique(dans[siennes], return_counts=True)
            ga, gb = (siennes[dans[siennes] == k] for k in u[np.argsort(-n)][:2])
        print(f"\n{objet} : {couple}, {len(ga)} et {len(gb)} pièces pures")
        T[f] = {}
        for n, x in X.items():
            deux = separer(x, ga, gb, g)
            memes = [separer(x, *moities(P, G, g), g) for G in (ga, gb) if len(G) >= 6]
            pire = max([v if v > 0.5 else 1 - v for v in memes if np.isfinite(v)], default=np.nan)
            T[f][n] = [deux, pire]
            print(f"    {n:22s} entre les deux {deux:.2f}, entre moitiés d'une même {pire:.2f}   {'INFORMATION LUE' if deux >= 0.9 and not deux - pire < 0.1 else ''}", flush=True)
        if a.miroir and (a.miroir / f"{objet}.npz").exists():
            from labo.miroir import par_piece

            G = par_piece(np.load(a.miroir / f"{objet}.npz")["fenetres"])
            za, zb = (np.array([G[k][0] for k in q if k in G]) for q in (ga, gb))
            if min(len(za), len(zb)) >= 2:
                s = aire(za, zb)
                T[f]["miroir"] = [max(s, 1 - s), float("nan")]
                print(f"    {'réponse au miroir':22s} entre les deux {max(s, 1 - s):.2f}, médianes {np.median(za):.2f} et {np.median(zb):.2f}, écart ordinaire {np.median(np.abs(za - np.median(za))):.2f} et {np.median(np.abs(zb - np.median(zb))):.2f}  ({len(za)} et {len(zb)} pièces)", flush=True)
    if a.json:
        a.json.write_text(json.dumps(T, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

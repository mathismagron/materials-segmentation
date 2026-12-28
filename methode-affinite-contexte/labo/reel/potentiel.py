"""E111 : le potentiel d'un objet. Un classifieur jetable, appris sur des morceaux de sa surface et lu sur d'autres morceaux, sépare-t-il ses matières, et avec quelles entrées ?

    python -m labo.reel.potentiel <sortie.json> --rasters ~/s/e102/refs --sources t13=<dossier> tetes=<dossier> dino=<dossier:couche_24> [a+b=nom1+nom2] [--objet sneakers]

Diagnostic : la vérité sert au classifieur, rien n'en sort vers la méthode. Pour `sneakers`, seule la zone de réglage est lue.
La surface se coupe en 40 morceaux. Quatre tours : apprendre sur trois quarts des morceaux, lire le quart restant, en laissant de côté les points d'apprentissage à moins de 4 mm d'un point lu.
Trois lectures par entrée : l'ARI des matières ainsi reconnues, l'aire moyenne entre deux matières qui comptent, et le **témoin** : la même aire entre deux moitiés d'une seule matière.
Une entrée qui sépare aussi bien deux moitiés d'une même matière reconnaît l'endroit, pas la matière.
"""

import argparse
import json
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
from scipy.cluster.vq import kmeans2
from scipy.spatial import cKDTree

from labo.reel.empiler import CLAIRS
from labo.reel.zones import ari_table, cote, table
from labo.visuel import aire

MORCEAUX, TOURS, ECART_MM, PAR_POSE, COMPOSANTES = 40, 4, 4.0, 250, 96


def lire(objet, rasters, sources):
    """Mesures par entrée, points et matière de cellules pures tirées dans chaque pose, à parts égales entre matières."""
    from labo.posterieur import COULEUR, FORME, cellules
    from labo.reel.cotes import verite_de

    h, G, P, E, noms = np.random.default_rng(0), {}, [], [], None
    for f in sorted(rasters.glob(f"{objet}_*__0.pt")):
        if not all((d / f"{f.stem}.npz").exists() for d, _ in sources.values()):
            continue
        d = torch.load(f, weights_only=False)
        e, noms = verite_de(f.stem.rsplit("__", 1)[0], d)
        x, p, e, pur = cellules(d, "cpu", e)
        e, p, pur = e.numpy().copy(), p.numpy(), pur.numpy()
        if objet == "sneakers":
            e[cote(p) != -1] = -1
        i = np.concatenate([h.choice(np.flatnonzero(e == m), min(PAR_POSE, int((e == m).sum())), False) for m in np.unique(e[e > 0])] or [np.zeros(0, int)])
        if not len(i):
            continue
        G.setdefault("mesures", []).append(x[i][:, [c for c in range(x.shape[1]) if c not in {*COULEUR, *FORME}]].numpy())
        G.setdefault("couleur", []).append(x[i][:, COULEUR].numpy())
        for nom, (dossier, cle) in sources.items():
            with np.load(dossier / f"{f.stem}.npz") as z:
                G.setdefault(nom, []).append(z[cle or ("tete" if "tete" in z.files else "z")][pur][i].astype(np.float32))
        P.append(p[i]), E.append(e[i])
    return {k: np.concatenate(v).astype(np.float32) for k, v in G.items()}, np.concatenate(P), np.concatenate(E), noms


def reduire(X):
    """Centre, réduit, puis garde les premières composantes si l'entrée est large. Sans la vérité."""
    X = (X - X.mean(0)) / (X.std(0) + 1e-6)
    if X.shape[1] <= COMPOSANTES:
        return X
    w, V = np.linalg.eigh(np.cov(X[:: max(1, len(X) // 20_000)].T))
    return X @ V[:, -COMPOSANTES:]


def discriminante(X, y, ks, retrait=0.1):
    """Analyse discriminante linéaire : rend de quoi projeter, et les centres projetés. À priors égaux."""
    M = np.stack([X[y == k].mean(0) for k in ks])
    S = np.mean([np.cov(X[y == k].T) for k in ks], 0)
    S = (1 - retrait) * S + retrait * np.eye(len(S)) * np.trace(S) / len(S)
    w, V = np.linalg.eigh(S)
    B = V / np.sqrt(w)
    return B, M @ B


def decouper(P, graine=0):
    _, morceau = kmeans2(P.astype(np.float64), MORCEAUX, minit="++", seed=graine)
    return morceau, np.random.default_rng(graine).permutation(MORCEAUX) % TOURS


def ecoles(P, morceau, tour):
    """(appris, lus) de chaque tour, avec l'écart."""
    for t in range(TOURS):
        lus = tour[morceau] == t
        if lus.any() and not lus.all():
            loin = cKDTree(P[lus]).query(P, distance_upper_bound=ECART_MM)[0] == np.inf
            yield ~lus & loin, lus


def aire_de(X, y, coupes):
    """Aire moyenne d'une sonde à deux classes, sur les tours où les deux classes sont des deux côtés."""
    r = []
    for a, l in coupes:
        if min((y[a] == 1).sum(), (y[a] == 0).sum()) < 60 or min((y[l] == 1).sum(), (y[l] == 0).sum()) < 30:
            continue
        B, M = discriminante(X[a], y[a], (0, 1))
        s = X[l] @ B @ (M[1] - M[0])
        r.append(aire(-s[y[l] == 1], -s[y[l] == 0]))
    return float(np.mean(r)) if r else None


def moities(P):
    """Deux moitiés d'une matière le long de sa plus grande étendue."""
    Q = P - P.mean(0)
    t = Q @ np.linalg.eigh(np.cov(Q.T))[1][:, -1]
    return (t > np.median(t)).astype(int)


def mesurer(X, P, e, noms, graines=3):
    X = reduire(X)
    ks = [k for k in np.unique(e) if (e == k).sum() >= 400]
    aris, justes, couples, temoins = [], [], {}, {}
    comptes = [(a, b) for a, b in combinations(ks, 2) if any({noms[a], noms[b]} <= set(g) for g in CLAIRS)] or list(combinations(ks, 2))
    for g in range(graines):
        morceau, tour = decouper(P, g)
        coupes = list(ecoles(P, morceau, tour))
        for a, l in coupes:
            ici = [k for k in ks if (e[a] == k).sum() >= 60]
            l = l & np.isin(e, ici)
            B, M = discriminante(X[a], e[a], ici)
            p = ((X[l] @ B)[:, None] - M[None])
            p = np.array(ici)[(p**2).sum(-1).argmin(1)]
            aris.append(ari_table(table(e[l], p)[0]))
            justes.append(np.mean([(p[e[l] == k] == k).mean() for k in np.unique(e[l])]))
        for a, b in comptes:
            i = np.isin(e, (a, b))
            couples.setdefault((a, b), []).append(aire_de(X[i], (e[i] == a).astype(int), [(x[i], y[i]) for x, y in coupes]))
        for k in {k for c in comptes for k in c}:
            i = e == k
            temoins.setdefault(k, []).append(aire_de(X[i], moities(P[i]), [(x[i], y[i]) for x, y in coupes]))
    m = lambda v: float(np.mean([x for x in v if x is not None])) if any(x is not None for x in v) else None
    C, T = {f"{noms[a]}|{noms[b]}": m(v) for (a, b), v in couples.items()}, {noms[k]: m(v) for k, v in temoins.items()}
    moyenne = lambda d: float(np.mean([v for v in d.values() if v is not None])) if any(v is not None for v in d.values()) else float("nan")
    return {"ari": float(np.mean(aris)), "juste": float(np.mean(justes)), "aire": moyenne(C), "temoin": moyenne(T), "couples": C, "temoins": T}


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--rasters", type=Path, required=True)
    p.add_argument("--sources", nargs="*", default=[])
    p.add_argument("--objet", default="sneakers")
    a = p.parse_args()
    simples = dict(x.split("=", 1) for x in a.sources if "+" not in x.split("=")[0])
    reunies = [x for x in a.sources if "+" in x.split("=")[0]] + ["mesures+couleur"]
    sources = {n: (Path(d.partition(":")[0]), d.partition(":")[2] or None) for n, d in simples.items()}
    G, P, e, noms = lire(a.objet, a.rasters, sources)
    print(a.objet, len(P), "points,", len(np.unique(e)), "matières")
    R = {}
    print(f"{'entrée':34s} {'ARI':>6s} {'juste':>6s} {'aire':>6s} {'témoin':>7s}   (aire : couples qui comptent, témoin : deux moitiés d'une même matière)")
    for nom in [*G, *(x.split("=")[0] for x in reunies)]:
        X = np.concatenate([reduire(G[n]) for n in nom.split("+")], 1) if "+" in nom else G[nom]
        R[nom] = r = mesurer(X, P, e, noms)
        print(f"{nom:34s} {r['ari']:6.3f} {r['juste']:6.3f} {r['aire']:6.3f} {r['temoin']:7.3f}", flush=True)
    a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")
    noms_c = list(next(iter(R.values()))["couples"])
    print("\n" + f"{'couple':48s}" + "".join(f"{n[:12]:>13s}" for n in R))
    for c in noms_c:
        print(f"{c[:48]:48s}" + "".join(f"{R[n]['couples'][c]:13.3f}" if R[n]["couples"][c] is not None else f"{'':13s}" for n in R))


if __name__ == "__main__":
    principal()

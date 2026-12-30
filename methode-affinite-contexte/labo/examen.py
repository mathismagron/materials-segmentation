"""E179 : l'examen d'une mesure fine, sur de vraies photos et avant tout entraînement.

    python -m labo.examen <fenêtres> <mesure>... --objets sneakers,Shoe [--couples "film_plastique/plastique_de_la_coque,..."] [--json f]

`mesure` : `module:fonction`, qui reçoit un `labo.fenetres.Banc` et rend un tableau [n fenêtres, D] sans lire `m`, `noms`, `P` ni `yx`. NaN : la mesure ne sait pas.

Chaque matière est coupée en morceaux d'un seul tenant (`morceaux`), toutes poses réunies. Deux questions, dans cet ordre :
1. L'information est-elle dans les photos ? (`info`) Une droite apprise sur cet objet entre deux matières, jugée sur un morceau de chacune qu'elle n'a pas vu : aire entre fenêtres. En face, la même droite entre les deux moitiés d'une
   même matière. Une mesure qui sépare aussi bien deux moitiés lit la place, la forme ou l'usure, pas la matière.
2. Peut-elle servir d'avis sur un objet jamais vu ? (`avis`) Distance entre les moyennes de deux morceaux, en unités de l'écart ordinaire entre deux morceaux d'une même matière sur les AUTRES objets. Aire entre les couples de morceaux
   de matières différentes et ceux d'une même matière.
Une mesure passe si, sur un couple encore confondu, `info` dépasse 0,80 et dépasse d'au moins 0,10 celle des moitiés, puis si `avis` dépasse 0,75 sur ce couple, et si elle ne sépare pas les moitiés mieux que le hasard ailleurs.
"""

import argparse
import importlib
import json
import warnings
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.stats import rankdata

CONFONDUS = {"sneakers": [("plastique_de_la_coque", "film_plastique"), ("daim_synthetique", "lacet"), ("bande_jaune", "maille_de_doublure"), ("mousse", "plastique_de_la_coque"), ("mousse", "film_plastique"), ("tissu_de_la_tige", "tissu_du_talon")]}
TAILLE = 25  # fenêtres par morceau, à peu près


def aire(a, b):
    """Probabilité qu'une valeur de `b` dépasse une valeur de `a`."""
    r = rankdata(np.concatenate([a, b]))
    return (r[len(a):].sum() - len(b) * (len(b) + 1) / 2) / (len(a) * len(b))


def morceaux(banc, graine=0):
    """Numéro de morceau de chaque fenêtre : chaque matière coupée en 4 à 12 paquets d'un seul tenant, sur la place et un peu sur la normale."""
    from scipy.cluster.vq import kmeans2

    g, n = np.zeros(len(banc), int), 0
    for k in np.unique(banc.m):
        i = np.flatnonzero(banc.m == k)
        X = np.c_[banc.P[i], 10 * banc.N[i]]
        K = int(np.clip(len(i) // TAILLE, 1, 12))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            l = kmeans2(X.astype(float), K, minit="++", seed=graine)[1] if K > 1 else np.zeros(len(i), int)
        l = np.unique(l, return_inverse=True)[1]
        g[i], n = n + l, n + l.max() + 1
    return g


def droite(X, y):
    """Direction d'une analyse discriminante, covariance adoucie."""
    a, b = X[y == 0], X[y == 1]
    S = (np.cov(a.T) * (len(a) - 1) + np.cov(b.T) * (len(b) - 1)).reshape(X.shape[1], -1) / (len(X) - 2)
    S = 0.8 * S + 0.2 * np.eye(len(S)) * np.trace(S) / len(S) + 1e-9 * np.eye(len(S))
    return np.linalg.solve(S, b.mean(0) - a.mean(0))


def separer(X, ga, gb, g, tours=24, graine=0):
    """Aire entre fenêtres de deux ensembles de morceaux, chaque couple jugé par une droite qui n'a vu ni l'un ni l'autre. NaN s'il n'en reste pas assez."""
    h = np.random.default_rng(graine)
    C = [(a, b) for a in ga for b in gb]
    if len(ga) < 2 or len(gb) < 2:
        return np.nan
    R = []
    for k in h.permutation(len(C))[:tours]:
        a, b = C[k]
        A, B = np.isin(g, [x for x in ga if x != a]), np.isin(g, [x for x in gb if x != b])
        ta, tb = X[g == a], X[g == b]
        if min(A.sum(), B.sum()) < X.shape[1] + 5 or min(len(ta), len(tb)) < 4:
            continue
        w = droite(np.r_[X[A], X[B]], np.r_[np.zeros(A.sum()), np.ones(B.sum())])
        R.append(aire(ta @ w, tb @ w))
    return float(np.mean(R)) if R else np.nan


def moities(banc, g, k):
    """Les morceaux d'une matière en deux moitiés d'un seul tenant, le long de son plus grand axe."""
    G = np.unique(g[(banc.m == k) & (g >= 0)])
    if len(G) < 4:
        return None
    c = np.array([banc.P[g == x].mean(0) for x in G])
    s = (c - c.mean(0)) @ np.linalg.svd(c - c.mean(0), full_matrices=False)[2][0]
    o = G[np.argsort(s)]
    return o[: len(o) // 2], o[len(o) // 2:]


def preparer(X):
    """Valeurs centrées réduites par la médiane et l'écart interquartile de l'objet. Une fenêtre où la mesure ne sait pas est retirée (`ok`)."""
    ok = np.isfinite(X).all(1)
    m, q = np.median(X[ok], 0), np.subtract(*np.quantile(X[ok], [0.75, 0.25], axis=0)) / 1.35 + 1e-9
    return np.clip((np.where(np.isfinite(X), X, 0) - m) / q, -6, 6), ok


def examiner(bancs, mesure):
    """{objet: {"info": {(a, b): aire}, "moitie": {a: aire}, "avis": {(a, b): aire}, "su": part de fenêtres mesurées}}."""
    D = {}
    for o, b in bancs.items():
        X, ok = preparer(np.asarray(mesure(b), float).reshape(len(b), -1))
        D[o] = (X, ok, morceaux(b))
    # l'écart ordinaire entre deux morceaux d'une même matière, objet par objet
    ecarts, M = {}, {}
    for o, b in bancs.items():
        X, ok, g = D[o]
        G = [x for x in np.unique(g) if (ok & (g == x)).sum() >= 4]
        M[o] = {x: X[ok & (g == x)].mean(0) for x in G}
        de = {x: int(b.m[g == x][0]) for x in G}
        ecarts[o] = [(M[o][x] - M[o][y]) ** 2 for x, y in combinations(G, 2) if de[x] == de[y]], de
    S = {}
    for o, b in bancs.items():
        X, ok, g = D[o]
        ks = [k for k in np.unique(b.m) if (ok & (b.m == k)).sum() >= 12]
        info, moitie, avis = {}, {}, {}
        go = np.where(ok, g, -1)
        de_k = {k: np.unique(go[(b.m == k) & ok]) for k in ks}
        for k in ks:
            if (h := moities(b, go, k)) is not None:
                moitie[b.noms[k]] = separer(X, *h, go)
        ailleurs = [e for p, (E, _) in ecarts.items() if p != o for e in E] or ecarts[o][0]
        sigma = np.sqrt(np.mean(ailleurs, 0)) + 1e-9
        de, L = ecarts[o][1], M[o]
        dist = {(x, y): float(np.sqrt((((L[x] - L[y]) / sigma) ** 2).mean())) for x, y in combinations(L, 2)}
        for a, c in combinations(ks, 2):
            info[b.noms[a], b.noms[c]] = separer(X, de_k[a], de_k[c], go)
            memes = [v for (x, y), v in dist.items() if de[x] == de[y] and de[x] in (a, c)]
            autres = [v for (x, y), v in dist.items() if {de[x], de[y]} == {a, c}]
            avis[b.noms[a], b.noms[c]] = aire(memes, autres) if len(memes) >= 3 and autres else np.nan
        tous_m, tous_a = [v for (x, y), v in dist.items() if de[x] == de[y]], [v for (x, y), v in dist.items() if de[x] != de[y]]
        S[o] = {"info": info, "moitie": moitie, "avis": avis, "avis_tous": aire(tous_m, tous_a) if tous_m and tous_a else np.nan, "su": float(ok.mean())}
    return S


def chercher(d, a, b):
    return next((v for (x, y), v in d.items() if {x, y} == {a, b}), np.nan)


def dire(nom, S, couples=None):
    f = lambda v: "  -  " if not np.isfinite(v) else f"{v:.2f} "
    print(f"\n=== {nom}")
    for o, s in S.items():
        m = [v for v in s["moitie"].values() if np.isfinite(v)]
        i = [v for v in s["info"].values() if np.isfinite(v)]
        print(f"{o:10s} su {s['su']:.0%}  info entre matières {np.mean(i) if i else np.nan:.2f}, entre moitiés d'une même matière {np.mean(m) if m else np.nan:.2f}  |  avis {s['avis_tous']:.2f}")
        for a, b in (couples or {}).get(o, CONFONDUS.get(o, [])):
            print(f"    {a[:22]:22s} / {b[:22]:22s} info {f(chercher(s['info'], a, b))} moitiés {f(s['moitie'].get(a, np.nan))}{f(s['moitie'].get(b, np.nan))}  avis {f(chercher(s['avis'], a, b))}")


def principal(argv=None):
    from labo.fenetres import Banc

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("fenetres", type=Path)
    p.add_argument("mesures", nargs="+")
    p.add_argument("--objets", type=lambda x: x.split(","), default=["sneakers", "Shoe", "Moulage", "moka_pot", "minotaur", "buddha"])
    p.add_argument("--poses", type=int)
    p.add_argument("--json", type=Path)
    a = p.parse_args(argv)
    bancs, T = {o: Banc(a.fenetres, o, a.poses) for o in a.objets}, {}
    for x in a.mesures:
        module, _, f = x.partition(":")
        S = examiner(bancs, getattr(importlib.import_module(module), f))
        dire(x, S)
        T[x] = {o: {k: ({"/".join(c) if isinstance(c, tuple) else c: w for c, w in v.items()} if isinstance(v, dict) else v) for k, v in s.items()} for o, s in S.items()}
    if a.json:
        a.json.write_text(json.dumps(T, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

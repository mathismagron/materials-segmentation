"""E039 : les paires de régions relues autrement séparent-elles mieux la même matière d'une autre ? La vérité trie, elle ne règle rien."""

import sys

from labo.commun import *


def fusion(M_, n, d=0.5):
    """Fusion des régions par log-cote moyenne, comme `en_deux_temps`."""
    M_, n, g = np.array(M_, float), np.array(n, float), np.arange(len(n))
    act = list(range(len(n)))
    while len(act) > 1:
        x = M_[np.ix_(act, act)].copy()
        np.fill_diagonal(x, -np.inf)
        x = np.where(np.isnan(x), -np.inf, x)
        i, j = sorted(divmod(int(x.argmax()), len(x)))
        if x[i, j] + d <= 0:
            break
        a, b = act[i], act[j]
        l = np.where(np.isnan(M_[a]), M_[b], np.where(np.isnan(M_[b]), M_[a], (n[a] * M_[a] + n[b] * M_[b]) / (n[a] + n[b])))
        M_[a], M_[:, a] = l, l
        n[a] += n[b]
        g[g == b] = a
        act.remove(b)
    return np.unique(g, return_inverse=True)[1]


def auc(x, y):
    x, y = np.asarray(x), np.asarray(y, bool)
    return float(np.mean([(a > b) + 0.5 * (a == b) for a in x[y] for b in x[~y]])) if y.any() and (~y).any() else float("nan")


if __name__ == "__main__":
    noms = sys.argv[2:] or [f.stem for f in sorted((RUNS / sys.argv[1]).glob("*.npz"))]
    tout, notes = {k: [] for k in ("entier", "alea", "paires", "moitie")}, {}
    for nom in noms:
        with np.load(RUNS / sys.argv[1] / f"{nom}.npz") as f:
            d = dict(f)
        v, e, n = verites()[nom], d["e"], d["taille"]
        k = len(n)
        d["paires"] = np.where(np.isnan(d["paires"]), d["entier"], d["paires"])
        d["moitie"] = (d["paires"] + d["entier"]) / 2
        T = np.zeros((k, v.max() + 1))
        np.add.at(T, (e, np.maximum(v, 0)), 1)
        T[:, 0] = 0 if (v > 0).any() else T[:, 0]
        vrai, pur = T.argmax(1), T.max(1) / np.maximum(T.sum(1), 1)
        i, j = np.triu_indices(k, 1)
        ok = (pur[i] > 0.7) & (pur[j] > 0.7) & (np.minimum(n[i], n[j]) > 0.004 * n.sum())
        i, j = i[ok], j[ok]
        meme = vrai[i] == vrai[j]
        print(f"{nom:30s} regions {k:2d} ", end="")
        for q in tout:
            x = d[q][i, j]
            tout[q] += [(a, b, min(n[p], n[r])) for a, b, p, r in zip(x, meme, i, j)]
            notes.setdefault(q, []).append(noter(fusion(d[q], n)[e], v))
            med = lambda s: f"{np.nanmedian(x[s]):5.1f}" if s.any() else "  -  "
            print(f"| {q} note {notes[q][-1]:.2f} meme {med(meme)} autre {med(~meme)} ", end="")
        print()
    for q, l in tout.items():
        x, y, w = map(np.array, zip(*l))
        ok = ~np.isnan(x.astype(float))
        print(f"{q:7s} AUC {auc(x[ok], y[ok]):.3f} note moyenne {np.mean(notes[q]):.3f}, paires mêmes sous -0,5 : {np.mean(x[ok & y] < -0.5):.2f}, autres au-dessus : {np.mean(x[ok & ~y] > -0.5):.2f}")

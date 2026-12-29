"""E135 : des mesures physiques prises sur une région entière aident-elles à décider si deux régions sont la même matière ?

    python -m labo.reel.couples preparer <dossier> --reglages <json de labo.reel.moyenner> --essai "t13+M1+L1~" --tetes L1=<avis> [--fils 5]
    python -m labo.reel.couples juger <dossier>

Régions fines d'après la chaîne (la surdécoupe de `labo.pyramide.deux_matrices`). Par couple de régions : la cote de la chaîne et celle de chaque avis, puis l'écart de profil de reflet, de trame et de teinte (`labo.reflets`),
mesurés sur toutes les cellules de la région et toutes les vues. Régression logistique apprise sur les autres objets, chaque objet laissé de côté à son tour. Témoin : la cote seule.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from labo.reel.avis import ANNOTES, DEV2, MESURES, S

TOUS = (*ANNOTES, *MESURES, *DEV2, "sneakers", "plate")
NOMS = ["chaine", "cotes des avis", "profil", "trame", "teinte", "brillance"]


def nappe_de(objet, essai, r, tetes, points=3000):
    """Comme `labo.reel.pile` : cote de la chaîne et de chaque avis entre points de surface, et vérité de ces points."""
    from labo.reel.cotes import verite_de
    from labo.reel.empiler import cote_reseau, lecture_de
    from labo.reel.moyenner import cote_moyenne, vecteurs
    from labo.reel.pile import refs_de
    from labo.reel.zones import cote
    from labo.surface import BORNE, nappe, vue

    m = essai.split("+")
    V, E, biais, noms = [], [], {}, None
    cas = sorted(f.stem for f in (lecture_de(objet, m[0]) / "lectures").glob(f"{objet}_*_v8.pt"))
    for c in cas:
        v = vue(lecture_de(objet, m[0]), refs_de(objet), c)
        for n in m:
            if n[-1] == "~":
                v[f"Z|{n}"], biais[n] = vecteurs(tetes[n[:-1]], c, v["ia"])
            else:
                v[f"S|{n}"] = cote_reseau(objet, n, c)[0].float()
        e, noms = verite_de(c, torch.load(S / "e102/refs" / f"{c}__0.pt", weights_only=False))
        V.append(v), E.append(np.where(e > 0, e, -1)[v["ia"]])
    P, N, pas, pool, s = nappe(V, [f"S|{n}" for n in m if n[-1] != "~"], points=points, valeurs=[f"Z|{n}" for n in biais])
    A = {n: cote_moyenne(s[f"Z|{n}"], biais[n]) if n[-1] == "~" else s[f"S|{n}"] for n in m}
    total = (sum(r["poids"][n] * A[n] for n in m) - r["zero"]).clamp(-BORNE, BORNE)
    e = np.array([E[k][i] for k, i in pool])
    if objet == "sneakers":
        e = np.where(cote(P) == -1, e, -1)
    return cas, V, P, N, pas, total, A, e, noms


def preparer_un(tache):
    from scipy.spatial import cKDTree

    from affinite_contexte.partition import SURDECOUPE, appuis_min, optimiser
    from labo import reflets
    from labo.pyramide import _arbre

    objet, essai, r, tetes, sortie = tache
    torch.set_num_threads(3)
    cas, V, P, N, pas, total, A, e, noms = nappe_de(objet, essai, r, tetes)
    g = np.asarray(optimiser(total, appuis_min(len(P), int(np.mean([v["n"] for v in V]))), SURDECOUPE, _arbre(total.numpy())))
    K = int(g.max()) + 1
    arbre, L, T = cKDTree(np.c_[P, 3 * pas * N]), [], []
    reflets.CELLULES_MIN = 60
    for c, v in zip(cas, V):
        x = torch.load(S / "e102/refs" / f"{c}__0.pt", weights_only=False)["x"].float().numpy()
        k = g[arbre.query(np.c_[v["Pc"], 3 * pas * v["Nc"]])[1]]
        L.append(reflets.lire_vue(x, k))
        T.append({int(j): x[28:34][:, k == j].mean(1) for j in np.unique(k) if (k == j).sum() >= 60})
    M, X = reflets.resumer(L), reflets.resumer(T)
    u = torch.zeros(len(g), K)
    u[torch.arange(len(g)), torch.as_tensor(g)] = 1
    n = u.sum(0)
    moyenne = lambda Y: ((u.T @ Y.float() @ u) / n[:, None] / n[None]).numpy()
    R, RA = moyenne(total), {m: moyenne(a) for m, a in A.items()}
    mat = np.zeros(K, int)
    for k in range(K):
        q = e[(g == k) & (e > 0)]
        if len(q) >= 5:
            a, b = np.unique(q, return_counts=True)
            mat[k] = a[b.argmax()] if b.max() >= 0.8 * len(q) else 0
    torch.save({"objet": objet, "R": R, "RA": RA, "n": n.numpy(), "mat": mat, "noms": noms, "profils": M, "trames": X}, sortie / f"{objet}.pt")
    return objet, K


def table(d):
    """(X [couples, colonnes], même, poids) d'un objet."""
    rms = lambda u: float(np.sqrt(np.mean(u[np.isfinite(u)] ** 2))) if np.isfinite(u).sum() >= 2 else np.nan
    X, y, w = [], [], []
    K, M, T = len(d["n"]), d["profils"], d["trames"]
    for a in range(K):
        for b in range(a + 1, K):
            if not d["mat"][a] or not d["mat"][b]:
                continue
            if a in M and b in M and a in T and b in T:
                u = M[a] - M[b]
                pic = [np.nanmax(M[k][:6]) if np.isfinite(M[k][:6]).any() else 0.0 for k in (a, b)]
                f = [rms(u[:8]), rms(T[a] - T[b]), rms(u[8:]), min(pic)]
            else:
                f = [np.nan] * 4
            X.append([d["R"][a, b], *(r[a, b] for r in d["RA"].values()), *f])
            y.append(d["mat"][a] == d["mat"][b])
            w.append(d["n"][a] * d["n"][b])
    X, y, w = np.array(X, np.float64), np.array(y, bool), np.array(w, np.float64)
    for s in (True, False):
        if (y == s).any():
            w[y == s] /= w[y == s].sum() * 2
    return X, y, w


def ajuster(X, y, w, retrait=1e-2):
    X, y, w = (torch.as_tensor(np.asarray(t, np.float64)) for t in (X, y, w))
    c = torch.zeros(X.shape[1] + 1, dtype=torch.double, requires_grad=True)
    opt = torch.optim.LBFGS([c], max_iter=200, line_search_fn="strong_wolfe")

    def tour():
        opt.zero_grad()
        p = (w * F.binary_cross_entropy_with_logits(X @ c[1:] + c[0], y, reduction="none")).sum() / w.sum() + retrait * (c[1:] ** 2).sum()
        p.backward()
        return p

    opt.step(tour)
    return c.detach().numpy()


def juger(a):
    from labo.visuel import aire

    D = {f.stem: table(torch.load(f, weights_only=False)) for f in sorted(a.dossier.glob("*.pt"))}
    D = {o: t for o, t in D.items() if len(t[1])}  # un objet d'une seule région n'a pas de couple
    k = next(iter(D.values()))[0].shape[1] - 5  # nombre d'avis
    propre = lambda X: np.c_[X[:, :1 + k], np.nan_to_num(X[:, 1 + k:], nan=0.5), np.nan_to_num(X[:, 1 + k:1 + k + 1], nan=0.5) * np.clip(np.nan_to_num(X[:, -1:]), 0, 3)]
    essais = {"chaîne": [0], "avis séparés": list(range(1, 1 + k)), "chaîne et physique": [0, *range(1 + k, 1 + k + 5)], "chaîne et trame": [0, 2 + k], "chaîne et profil": [0, 1 + k, 4 + k, 5 + k], "chaîne et teinte": [0, 3 + k]}
    appris = [o for o in D if o not in ("minotaur", "sneakers", "plate", "d12_jarre")]
    print(f"{'':22s}" + "".join(f"{o[:9]:>10s}" for o in D) + "   hors objet  aire")
    for nom, col in essais.items():
        p, r = {}, {}
        for o, (X, y, w) in D.items():
            autres = [D[q] for q in appris if q != o]
            c = ajuster(np.concatenate([propre(t[0])[:, col] for t in autres]), np.concatenate([t[1] for t in autres]), np.concatenate([t[2] / t[2].sum() for t in autres]))
            s = propre(X)[:, col] @ c[1:] + c[0]
            p[o] = float((w * np.logaddexp(0, np.where(y, -s, s))).sum() / w.sum())
            r[o] = aire(-s[y], -s[~y]) if y.any() and (~y).any() else np.nan
        print(f"{nom:22s}" + "".join(f"{p[o]:10.3f}" for o in D) + f"   {np.mean([p[o] for o in appris]):.4f}  {np.nanmean([r[o] for o in appris]):.4f}   sneakers {r['sneakers']:.3f} minotaur {r['minotaur']:.3f}", flush=True)


def preparer(a):
    a.dossier.mkdir(parents=True, exist_ok=True)
    r, tetes = json.loads(a.reglages.read_text(encoding="utf-8"))[a.essai], dict(x.split("=", 1) for x in a.tetes)
    with ProcessPoolExecutor(a.fils) as ex:
        for o, K in ex.map(preparer_un, [(o, a.essai, r, tetes, a.dossier) for o in TOUS]):
            print(o, K, "régions", flush=True)


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(required=True)
    q, j = s.add_parser("preparer"), s.add_parser("juger")
    q.add_argument("dossier", type=Path)
    q.add_argument("--reglages", type=Path, required=True)
    q.add_argument("--essai", required=True)
    q.add_argument("--tetes", nargs="+", required=True)
    q.add_argument("--fils", type=int, default=5)
    q.set_defaults(faire=preparer)
    j.add_argument("dossier", type=Path)
    j.set_defaults(faire=juger)
    a = p.parse_args()
    a.faire(a)


if __name__ == "__main__":
    principal()

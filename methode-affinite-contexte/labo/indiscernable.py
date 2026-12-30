"""E163 : deux groupes sont-ils indiscernables ? Une sonde jetable par couple, apprise et lue sur l'objet lui-même, sans aucune vérité.

    python -m labo.indiscernable mesurer <cartes>/mesures <sortie> [--essai "t13+M1+N115+q~"] [--objets ...] [--rasters ~/s/e102/refs] [--fils 5]

Aujourd'hui un avis mesure une distance dans une métrique apprise ailleurs, puis la compare à un seuil appris ailleurs. Ici la définition d'un matériau se lit comme un test :
existe-t-il, dans la réponse brute à la lumière, une différence entre les groupes A et B qui se retrouve à d'autres endroits de A et de B ?

1. Les pièces dont la cote dépasse `SURES` se réunissent d'abord : 99 % de ces réunions sont justes.
2. Pour chaque couple de grands groupes dont la cote laisse un doute, une discriminante linéaire apprend A contre B sur trois quarts de leurs carreaux de surface et se lit sur le quart restant, à 4 mm au moins.
3. L'entrée est faite des mesures physiques (profils de reflet, texture, relief), sans couleur ni forme, jamais des avis de la chaîne.
4. La même sonde entre deux moitiés d'un seul groupe dit ce que vaut « la même matière, ailleurs ».

Idée d'un agent d'invention du 2026-12-30, à partir d'E111 : sur `sneakers`, avec les vraies matières comme groupes, l'aire allait de 0,965 à 1 entre deux matières claires et de 0,59 à 0,89 entre deux moitiés d'une même.
C'est un test à deux échantillons par classifieur (Lopez-Paz et Oquab, https://arxiv.org/abs/1610.06545).
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
from scipy.cluster.vq import kmeans2

from labo.reel.potentiel import TOURS, aire_de, ecoles, moities

SURES, BASSE = 2.4, -2.0   # au-dessus, une réunion est sûre ; au-dessous, une coupe l'est
GRAND = 0.015              # part de la surface d'un groupe à partir de laquelle la sonde a de quoi lire
CARREAUX, PAR_VUE = 12, 250
SEUIL = 0.93               # écrit avant toute lecture : le milieu du trou d'E111


def lire_cellules(M, rasters, g, graine=0):
    """Mesures de cellules dont tout le voisinage est dans le même groupe : {famille: [n, D]}, points, groupe, matière vraie (0 inconnue)."""
    from labo.posterieur import COULEUR, FORME, cellules
    from labo.reel.cotes import verite_de
    from labo.reel.zones import cote
    from labo.sim2.stockage import lire_lecture

    h, X, P, G, E = np.random.default_rng(graine), {"mesures": [], "forme": [], "couleur": []}, [], [], []
    for cas, (t, place) in M["vues"].items():
        d = lire_lecture(Path(rasters) / f"{cas}__0.pt")
        groupe = g[np.asarray(t, np.int64)[np.argsort(place["cellules"])]]
        x, p, k, pur = cellules(d, "cpu", groupe)
        try:
            e = np.maximum(verite_de(cas, d)[0], 0)[pur.numpy()]
        except (FileNotFoundError, KeyError):
            e = np.zeros(len(p), np.int64)
        k, p = k.numpy(), p.numpy()
        if M["objet"] == "sneakers":  # la zone de contrôle ne sert ni à apprendre ni à lire
            k = np.where(cote(p) == -1, k, -1)
        i = np.concatenate([h.choice(np.flatnonzero(k == m), min(PAR_VUE, int((k == m).sum())), False) for m in np.unique(k[k >= 0])] or [np.zeros(0, int)])
        if not len(i):
            continue
        mesures = [c for c in range(x.shape[1]) if c not in {*COULEUR, *FORME}]
        for nom, c in (("mesures", mesures), ("forme", list(FORME)), ("couleur", list(COULEUR))):
            X[nom].append(x[i][:, c].numpy())
        P.append(p[i]), G.append(k[i]), E.append(e[i])
    return {n: np.concatenate(v).astype(np.float32) for n, v in X.items()}, np.concatenate(P), np.concatenate(G), np.concatenate(E)


def tours_de(P, y, graine):
    """Chaque classe se coupe en carreaux de surface, rangés dans `TOURS` tours : les deux classes sont toujours des deux côtés."""
    h, morceau, tour = np.random.default_rng(graine), np.zeros(len(P), int), []
    for c in np.unique(y):
        i = np.flatnonzero(y == c)
        k = min(CARREAUX, max(TOURS, len(i) // 60))
        m = kmeans2(P[i].astype(np.float64), k, minit="++", seed=graine + int(c))[1]
        morceau[i] = m + len(tour)
        tour += h.permutation(np.arange(k) % TOURS).tolist()
    return list(ecoles(P, morceau, np.array(tour)))


def sonde(X, P, y, graine=0):
    """Aire de la sonde qui distingue les deux classes, lue ailleurs que là où elle a appris."""
    Z = (X - X.mean(0)) / (X.std(0) + 1e-6)
    return aire_de(np.clip(Z, -5, 5), y, tours_de(P, y, graine))


def couples(M, X, P, G, E, T):
    """Une ligne par couple douteux : cote, aires de la sonde par famille de mesures, aires entre moitiés, et ce qu'en dit la vérité."""
    n, surface = np.asarray(M["n"], float), np.asarray(M["noeuds"], float)
    surface = surface / surface.sum()
    ks, g, L = np.unique(G), M["g"], []
    part = {k: surface[g == k].sum() for k in ks}
    grands = [k for k in ks if part[k] >= GRAND and (G == k).sum() >= 300]
    demi = {k: sonde(X["mesures"][i], P[i], moities(P[i]).astype(int)) for k in grands for i in [np.flatnonzero(G == k)]}

    def vraie(k):
        v = E[(G == k) & (E > 0)]
        c = np.bincount(v) if len(v) else np.zeros(1)
        return (int(c.argmax()), float(c.max() / max(c.sum(), 1))) if c.sum() >= 30 else (0, 0.0)

    vrai = {k: vraie(k) for k in grands}
    for a, b in combinations(grands, 2):
        ia, ib = g == a, g == b
        c = T[np.ix_(ia, ib)].sum() / max(n[ia].sum() * n[ib].sum(), 1e-9)
        if not BASSE < c < SURES:
            continue
        i = np.flatnonzero((G == a) | (G == b))
        y = (G[i] == b).astype(int)
        L.append({"a": int(a), "b": int(b), "cote": float(c), **{f: sonde(X[f][i], P[i], y) for f in X}, "moities": [demi[a], demi[b]], "parts": [float(part[a]), float(part[b])],
                  "vrai": [vrai[a][0], vrai[b][0]], "purete": min(vrai[a][1], vrai[b][1])})
    return L


def un(tache):
    from labo.reunir import par_la_cote

    fichier, rasters = tache
    torch.set_num_threads(1)
    M = torch.load(fichier, weights_only=False)
    M["g"] = np.asarray(par_la_cote(M["T"], M["n"], -SURES))[M["relais"]]
    X, P, G, E = lire_cellules(M, rasters, M["g"])
    return M["objet"], couples(M, X, P, G, E, np.asarray(M["T"]))


def bilan(R, noms=None):
    """La sonde contre la cote sur les mêmes couples, quand la vérité les connaît."""
    juste = lambda oui, meme: 0.5 * (np.mean(oui[meme]) if meme.any() else np.nan) + 0.5 * (np.mean(~oui[~meme]) if (~meme).any() else np.nan)
    tous = {}
    for o, L in R.items():
        for r in L:
            if min(r["vrai"]) > 0 and r["purete"] >= 0.8 and r["mesures"] is not None:
                tous.setdefault("sneakers" if o == "sneakers" else "autres", []).append((o, r))
    for lot, L in tous.items():
        meme = np.array([r["vrai"][0] == r["vrai"][1] for _, r in L])
        A = {f: np.array([np.nan if r[f] is None else r[f] for _, r in L]) for f in ("mesures", "forme", "couleur")}
        c, d = np.array([r["cote"] for _, r in L]), np.array([np.nanmax([x if x is not None else np.nan for x in r["moities"]] + [0.5]) for _, r in L])
        print(f"\n{lot} : {len(L)} couples douteux, {int(meme.sum())} d'une même matière")
        print(f"  justesse équilibrée : cote > 0,4 {juste(c > 0.4, meme):.3f}, sonde < {SEUIL} {juste(A['mesures'] < SEUIL, meme):.3f}, forme {juste(A['forme'] < SEUIL, meme):.3f}, couleur {juste(A['couleur'] < SEUIL, meme):.3f}, sonde sous ses moitiés + 0,05 {juste(A['mesures'] < d + 0.05, meme):.3f}")
        q = lambda x: " ".join(f"{v:.2f}" for v in np.nanquantile(x, (0.1, 0.25, 0.5, 0.75, 0.9))) if len(x) else "rien"
        print(f"  aire de la sonde, même matière {q(A['mesures'][meme])} | autre {q(A['mesures'][~meme])} | moitiés {q(d)}")
        if lot == "sneakers":
            for (_, r), m in sorted(zip(L, meme), key=lambda x: x[0][1]["mesures"]):
                n = [noms.get(v, v) if noms else v for v in r["vrai"]]
                print(f"    {'MEME ' if m else 'autre'} cote {r['cote']:+.2f} sonde {r['mesures']:.3f} moitiés {r['moities'][0] or np.nan:.3f} {r['moities'][1] or np.nan:.3f}  {n[0]} / {n[1]}  parts {r['parts'][0]:.3f} {r['parts'][1]:.3f}")


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="action", required=True)
    q = s.add_parser("mesurer")
    q.add_argument("mesures", nargs="+", type=Path, help="fichiers de `labo.reunir` : `<cartes>/mesures/<essai>/<objet>.pt`")
    q.add_argument("--sortie", type=Path, required=True)
    q.add_argument("--rasters", type=Path, default=Path.home() / "s/e102/refs")
    q.add_argument("--fils", type=int, default=5)
    a = p.parse_args()
    assert not any("straw_hat" in str(f) for f in a.mesures), "straw_hat ne se relit pas"
    with ProcessPoolExecutor(a.fils) as ex:
        R = {}
        for o, L in ex.map(un, [(f, a.rasters) for f in a.mesures]):
            R[o] = L
            print(f"{o:14s} {len(L)} couples douteux", flush=True)
    a.sortie.write_text(json.dumps(R, indent=1), encoding="utf-8")
    bilan(R)


if __name__ == "__main__":
    principal()

"""E106 : l'information qui sépare deux matières d'un vrai objet est-elle dans nos mesures, dans le réseau, dans la photo ? Une sonde linéaire, apprise sur une moitié de l'objet et lue sur l'autre.

    python -m labo.reel.sonde <sortie.json> --rasters ~/s/e102/refs --z P1=<dossier> tete=<dossier> dino=<dossier:couche_24> [--objets minotaur,Shoe]

Lit la vérité : c'est un diagnostic, rien n'en sort vers la méthode. Pour chaque couple de matières, l'objet se coupe en deux moitiés qui contiennent chacune les deux matières,
le long d'un axe perpendiculaire à celui qui les sépare. Forme, position et inclinaison ne sont jamais données à la sonde. Témoin : la même sonde sur deux moitiés d'une **même** matière,
coupée le long de l'axe qui sépare les deux matières. Il dit ce que l'endroit seul permet de deviner.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.descripteurs import N_CANAUX, N_TEXTURE
from labo.mesures2 import RETENUES
from labo.posterieur import B, COULEUR, FORME, REFLET, aire, cellules
from labo.reel.cotes import verite_de

TEXTURE = [*range(2 + 2 * B, 2 + 2 * B + N_TEXTURE)]
SONDES = 300  # cellules par matière et par pose


def lire_objet(objet, rasters, sources):
    """Vecteurs par groupe de mesures, points, matière et pose de cellules pures tirées au hasard."""
    h, L = np.random.default_rng(0), []
    for f in sorted(rasters.glob(f"{objet}_*__0.pt")):
        if not all((dossier / f"{f.stem}.npz").exists() for dossier, _ in sources.values()):
            continue  # les poses que toutes les sources ont lues, pour comparer à données égales
        d = torch.load(f, weights_only=False)
        e, noms = verite_de(f.stem.rsplit("__", 1)[0], d)
        x, P, e, pur = cellules(d, "cpu", e)
        e = e.numpy()
        i = np.concatenate([h.choice(np.flatnonzero(e == m), min(SONDES, int((e == m).sum())), False) for m in np.unique(e[e > 0])] or [np.zeros(0, int)])
        plus = [*range(N_CANAUX + 3, x.shape[1])]
        base = {"mesures": [c for c in range(x.shape[1]) if c not in {*COULEUR, *FORME}], "reflet": [*REFLET, *plus], "texture": TEXTURE, "couleur": COULEUR}
        G = {k: x[i][:, c].numpy() for k, c in base.items()}
        for nom, (dossier, cle) in sources.items():
            with np.load(dossier / f"{f.stem}.npz") as z:
                G[nom] = z[cle or ("tete" if "tete" in z.files else "z")][pur.numpy()][i].astype(np.float32)
        L.append((G, P[i].numpy(), e[i], noms))
    noms = L[0][3]
    return {k: np.concatenate([l[0][k] for l in L]) for k in L[0][0]}, np.concatenate([l[1] for l in L]), np.concatenate([l[2] for l in L]), noms


def discriminer(X, y, ecole, retrait=0.1):
    """Aire, sur les points hors de l'école, d'une analyse discriminante linéaire à covariance rétrécie."""
    a, b = X[ecole & y], X[ecole & ~y]
    moy, ec = X[ecole].mean(0), X[ecole].std(0) + 1e-6
    a, b, t = ((v - moy) / ec for v in (a, b, X[~ecole]))
    S = (np.cov(a.T) + np.cov(b.T)) / 2
    S = (1 - retrait) * S + retrait * np.eye(len(S)) * np.trace(S) / len(S)
    return aire(t @ np.linalg.solve(S, a.mean(0) - b.mean(0)), y[~ecole])


def couper(P, y):
    """Deux moitiés le long d'un axe perpendiculaire à celui qui sépare les deux classes, chaque classe étant coupée à sa médiane."""
    u = P[y].mean(0) - P[~y].mean(0)
    u /= np.linalg.norm(u) + 1e-9
    Q = P - P.mean(0)
    Q = Q - (Q @ u)[:, None] * u
    v = np.linalg.eigh(np.cov(Q.T))[1][:, -1]
    t = Q @ v
    return np.where(y, t > np.median(t[y]), t > np.median(t[~y])), u


def sonder(X, P, y):
    moitie, _ = couper(P, y)
    return float(np.mean([discriminer(X, y, m) for m in (moitie, ~moitie)]))


def un_objet(tache):
    objet, rasters, sources = tache
    torch.set_num_threads(2)
    G, P, e, noms = lire_objet(objet, rasters, sources)
    R = {}
    ks = [k for k in np.unique(e) if (e == k).sum() >= 600]
    for a, b in combinations(ks, 2):
        i = np.isin(e, (a, b))
        y = e[i] == a
        _, u = couper(P[i], y)
        r = {}
        for g, X in G.items():
            temoins = []
            for k in (a, b):  # une seule matière, coupée comme si elle en faisait deux
                Pk, Xk = P[e == k], X[e == k]
                temoins.append(sonder(Xk, Pk, Pk @ u > np.median(Pk @ u)))
            r[g] = [round(sonder(X[i], P[i], y), 3), round(max(temoins), 3)]
        R[f"{noms[a]} | {noms[b]}"] = r
    return objet, R


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--rasters", type=Path, required=True)
    p.add_argument("--z", nargs="*", default=[])
    p.add_argument("--objets", default="minotaur,buddha,moka_pot,Shoe,Moulage")
    a = p.parse_args()
    sources = {}
    for x in a.z:
        nom, _, reste = x.partition("=")
        dossier, _, cle = reste.partition(":")
        sources[nom] = (Path(dossier), cle or None)
    objets = a.objets.split(",")
    assert "sneakers" not in objets
    R = {}
    with ProcessPoolExecutor(3) as ex:
        for o, r in ex.map(un_objet, [(o, a.rasters, sources) for o in objets]):
            R[o] = r
            print(f"\n{o:42s}" + "".join(f"{g:>15s}" for g in next(iter(r.values()))) + "    (sonde, témoin une matière)")
            for c, v in r.items():
                print(f"{c[:42]:42s}" + "".join(f"{s:8.3f} ({t:.2f})" for s, t in v.values()), flush=True)
    a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

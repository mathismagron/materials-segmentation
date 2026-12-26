"""Référence « couleur seule » : couleur moyenne de chaque cellule (toutes LED), groupée sans connaître le nombre de groupes.

python -m labo.reel.couleur <sortie> [--objets a,b]

Traits : clarté (logarithme de la moyenne RVB) et teinte (part du rouge et du vert), sur la moyenne linéaire de toutes les LED, divisée
par la réponse RVB. Mélange de gaussiennes à covariances pleines, de 1 à 10 groupes, choisi par le BIC sur 2 000 cellules tirées au
hasard (au-delà, des cellules voisines ne sont pas des preuves indépendantes et le BIC prend toujours le maximum). Fixé avant toute note.

`<sortie>/vue` : chaque vue groupée seule. `<sortie>/3d` : la couleur de chaque cellule est d'abord moyennée sur les poses qui la voient,
puis un seul mélange sert à toutes les poses. Mêmes petites taches retirées que pour les réseaux (`partition.nettoyer`). Aucune vérité n'est lue.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from scipy.special import logsumexp

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.extraction import ECHELLE, extraire
from affinite_contexte.garde import GARDE_VERITE
from affinite_contexte.lecture import charger_scene
from affinite_contexte.partition import nettoyer

POSES = Path(__file__).with_name("poses.json")
ECHANTILLON = 2000


def _densites(X, w, mu, C):
    """Log-densité pondérée de chaque point sous chaque composante [n, K]."""
    s = []
    for p, m, c in zip(w, mu, C):
        L = np.linalg.cholesky(c)
        z = np.linalg.solve(L, (X - m).T)
        s.append(np.log(p) - 0.5 * (z**2).sum(0) - np.log(np.diag(L)).sum() - 0.5 * X.shape[1] * np.log(2 * np.pi))
    return np.stack(s, 1)


def _em(X, K, alea, pas=100):
    mu = X[[alea.integers(len(X))]]
    for _ in range(1, K):  # départ en k-moyennes++
        d = ((X[:, None] - mu[None]) ** 2).sum(-1).min(1)
        mu = np.vstack([mu, X[alea.choice(len(X), p=d / d.sum() if d.sum() > 0 else None)]])
    plancher = 1e-3 * np.diag(X.var(0) + 1e-12)
    r = np.eye(K)[((X[:, None] - mu[None]) ** 2).sum(-1).argmin(1)]
    avant = -np.inf
    for _ in range(pas):
        n = r.sum(0) + 1e-9
        mu = (r.T @ X) / n[:, None]
        C = [((r[:, k, None] * (X - mu[k])).T @ (X - mu[k])) / n[k] + plancher for k in range(K)]
        w = n / n.sum()
        s = _densites(X, w, mu, C)
        t = logsumexp(s, 1)
        r = np.exp(s - t[:, None])
        if t.sum() - avant < 1e-3:
            break
        avant = t.sum()
    return t.sum(), (w, mu, C)


def melange(X, maximum=10, graine=0, essais=3):
    """Ajuste 1 à `maximum` gaussiennes et garde le meilleur BIC. Rend une fonction qui donne le groupe de chaque point."""
    alea = np.random.default_rng(graine)
    centre, echelle = X.mean(0), X.std(0) + 1e-9
    Z = (X - centre) / echelle
    Z = Z[alea.choice(len(Z), min(ECHANTILLON, len(Z)), False)]
    d, meilleur = Z.shape[1], (np.inf, None)
    for K in range(1, maximum + 1):
        vrai, modele = max((_em(Z, K, alea) for _ in range(essais if K > 1 else 1)), key=lambda x: x[0])
        bic = -2 * vrai + (K - 1 + K * d + K * d * (d + 1) / 2) * np.log(len(Z))
        if bic < meilleur[0]:
            meilleur = (bic, modele)
    return lambda Y: _densites((Y - centre) / echelle, *meilleur[1]).argmax(1)


def traits(rvb):
    c = np.clip(rvb, 1e-5, None)
    s = c.sum(1, keepdims=True)
    return np.c_[np.log(s / 3), c[:, :2] / s]


def cellules(scene, pose):
    """Couleur moyenne, point et normale de chaque cellule de la référence, dans l'ordre du cache, et de quoi replacer la carte."""
    c = extraire(scene, pose, 1)
    h, w, q = (int(x) for x in c["forme"])
    px = c["px"].astype(np.int64)
    cel = np.searchsorted(c["cellules"], (px[:, 0] // q) * w + px[:, 1] // q)
    rvb = c["mesures"].astype(np.float32).mean(1) / ECHELLE / echelle_rvb()
    n = len(c["cellules"])
    poids = c["touche"].astype(float) + 1e-6
    somme = np.stack([np.bincount(cel, rvb[:, k] * poids, n) for k in range(3)], 1)
    i = c["rep"]
    N = c["normales"][i]
    vue = c["cameras"][0] - c["points"][i]
    return {"rvb": somme / np.bincount(cel, poids, n)[:, None], "P": c["points"][i].astype(np.float32), "N": N.astype(np.float32),
            "F": np.clip((vue * N).sum(1) / np.linalg.norm(vue, axis=1), 0.05, 1) ** 2,
            "place": {"forme": c["forme"], "origine": c["origine"], "cellules": c["cellules"]}}


def ecrire(dossier, cas, groupes, place):
    h, w, _ = (int(x) for x in place["forme"])
    m = np.zeros((h, w), bool)
    m.ravel()[place["cellules"]] = True
    e = nettoyer(groupes, m).astype(np.uint8)
    np.savez_compressed(dossier / f"{cas}.npz", e=e, tous=e[None], decalages=np.array([0.0]), **place)


def reunir(V, points=3000, graine=0):
    """Couleur de chaque cellule moyennée sur les poses qui voient son point, pesée par l'inclinaison."""
    arbres = [cKDTree(v["P"]) for v in V]
    pas = [np.median(a.query(v["P"][:: max(1, len(v["P"]) // 2000)], k=2)[0][:, 1]) for a, v in zip(arbres, V)]
    rvb = []
    for v in V:
        somme, poids = np.zeros((len(v["P"]), 3)), np.zeros(len(v["P"]))
        for j, u in enumerate(V):
            d, i = arbres[j].query(v["P"])
            ok = (d < 2.5 * pas[j]) & ((v["N"] * u["N"][np.minimum(i, len(u["N"]) - 1)]).sum(1) > 0.7)
            somme[ok] += u["rvb"][i[ok]] * u["F"][i[ok], None]
            poids[ok] += u["F"][i[ok]]
        rvb.append(np.where(poids[:, None] > 0, somme / np.maximum(poids, 1e-9)[:, None], v["rvb"]))
    return rvb


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets")
    a = p.parse_args()
    (a.sortie / "vue").mkdir(parents=True, exist_ok=True)
    (a.sortie / "3d").mkdir(exist_ok=True)
    table = json.loads(POSES.read_text(encoding="utf-8"))["objets"]
    with GARDE_VERITE:
        for objet in a.objets.split(",") if a.objets else table:
            d = table[objet]
            scene = charger_scene(d["jeu"], objet, d["tier"])
            V, noms = [], [f"{objet}_{d['tier']}_p{k:02d}_v8" for k in d["poses"]]
            for cas, pose in zip(noms, d["poses"]):
                V.append(cellules(scene, pose))
                X = traits(V[-1]["rvb"])
                ecrire(a.sortie / "vue", cas, melange(X)(X), V[-1]["place"])
            X = [traits(x) for x in reunir(V)]
            alea = np.random.default_rng(0)
            commun = np.vstack([x[alea.choice(len(x), min(len(x), 3000 // len(X) + 1), False)] for x in X])
            groupe = melange(commun)
            for cas, v, x in zip(noms, V, X):
                ecrire(a.sortie / "3d", cas, groupe(x), v["place"])
            print(objet, len(noms), "poses", flush=True)
    assert GARDE_VERITE.verite_open_count == 0

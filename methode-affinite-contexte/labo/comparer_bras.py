"""Juge un bras contre son témoin de même graine, d'après la règle écrite dans la fiche E085 avant tout calcul.

Sur la machine de calcul, sans aucune vérité du banc : python -m labo.comparer_bras <lectures> --paires N:B41,N2:B42 --rasters <refs>
Puis sur le PC, avec la vérité de `dev2` : python -m labo.comparer_bras <lectures> --dev2
`<lectures>/controle/<réseau>`, `<lectures>/dev2/<réseau>` et `<lectures>/reel/<réseau>` : dossiers de `labo.gpu`. `rasters` : dossier de `labo.refs`."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from donnees.evaluation import ari
from scipy.spatial import cKDTree

from labo.accord import accord

UNIES = ("rock", "lambertian", "specular")  # objets réels d'une seule matière
THEIERE = "d02"


def controle(dossier):
    """ARI de chaque lecture de contrôle à chaque décalage. Un objet d'une seule matière vaut 1 s'il reste entier."""
    R, dec = {}, None
    for f in sorted(Path(dossier).glob("9*_*.npz")):
        with np.load(f) as z:
            v, tous, dec = z["vrai"], z["tous"], [float(x) for x in z["decalages"]]
        m = v >= 0
        K = len(np.unique(v[m]))
        R[f.stem] = [float(ari(e[m], v[m])) if K > 1 else float(len(np.unique(e)) == 1) for e in tous]
    return R, dec


def choisir(R, dec):
    """La règle de la branche : le meilleur décalage sur les scènes de contrôle, et 0,5 à 0,005 près."""
    moy = np.mean(list(R.values()), 0)
    k = int(moy.argmax())
    return dec.index(0.5) if 0.5 in dec and moy[dec.index(0.5)] >= moy[k] - 0.005 else k


def cartes(dossier, k):
    par = {}
    for f in sorted(Path(dossier).glob("*_p*_v8.npz")):
        with np.load(f) as z:
            par.setdefault(f.stem.rsplit("_", 3)[0], {})[f.stem] = z["tous"][k].astype(int)
    return par


def accords(par, rasters):
    """Accord entre poses et nombre moyen de matières de chaque objet, sans étiquette."""
    s = {}
    for o, c in par.items():
        if len(c) < 3 or o in UNIES:
            continue
        P, N = [], []
        for cas in c:
            d = torch.load(Path(rasters) / f"{cas}__0.pt", weights_only=False)
            P.append(d["P"].float().numpy()), N.append(d["N"].float().numpy())
        pas = [np.median(cKDTree(x).query(x[:: max(1, len(x) // 2000)], k=2)[0][:, 1]) for x in P]
        s[o] = (accord(P, N, list(c.values()), pas), float(np.mean([len(np.unique(e)) for e in c.values()])))
    return s


def notes_dev2(dossier, k):
    from labo.noter_lot2 import BASE, noter

    par = {}
    for f in sorted(Path(dossier).glob("*_p*_v8.npz")):
        par.setdefault(f.stem.rsplit("_", 3)[0], []).append(noter(f, BASE["dev2"])[1][k][0])
    return {o: float(np.mean(v)) for o, v in par.items()}


def ecart(paires, n=10_000):
    """Écart moyen, et intervalle à 95 % en tirant les groupes (objets ou scènes) avec remise. `paires` : {groupe: [écarts]}."""
    x = np.array([np.mean(v) for v in paires.values()])
    t = x[np.random.default_rng(0).integers(0, len(x), (n, len(x)))].mean(1)
    return float(x.mean()), float(np.quantile(t, 0.025)), float(np.quantile(t, 0.975))


def grouper(couples, cle):
    """Écarts bras moins témoin, réunis sur les graines : {groupe: [écarts]}."""
    s = {}
    for bras, temoin in couples:
        assert bras.keys() == temoin.keys(), "le bras et son témoin n'ont pas lu les mêmes cas"
        for n in bras:
            s.setdefault(cle(n), []).append(bras[n] - temoin[n])
    return s


def juger(r):
    """La règle d'E085. `r` : écarts moyens (bras moins témoin, deux graines), et le nombre de lectures unies coupées en plus."""
    if not r["unis_lus"]:
        return "INCOMPLET : aucun objet réel d'une seule matière n'a été lu, le garde-fou ne mesure rien"
    perte = r["controle"][0] < -0.01 or r["coupes"] > 0 or r.get("dev2_sans_d02", (0,))[0] < -0.01
    stable = r["accord"][0] >= 0.03 and r["accord"][1] > 0 and min(r["accord_par_graine"]) > 0 and r["matieres"] > -1
    if perte:
        return "REJETÉ : il perd ailleurs"
    if stable:
        return "GARDÉ" if "dev2_sans_d02" in r else "GARDÉ sous réserve de dev2"
    if r.get("dev2_sans_d02", (0,))[0] >= 0.015:
        return "À REFAIRE avec une autre graine : gain sur dev2 sans gain de stabilité, ce que l'hypothèse n'annonçait pas"
    return "RÉFUTÉ"


def sans_verite(lectures, paires, rasters):
    """Contrôle, accord entre poses et objets unis : tout ce qui se juge sur la machine de calcul."""
    C, K, A, U = {}, {}, {}, {}
    for nom in [n for x in paires for n in x]:
        R, dec = controle(lectures / "controle" / nom)
        k = choisir(R, dec)
        C[nom], K[nom] = {n: v[k] for n, v in R.items()}, k
        reel, d2 = (cartes(lectures / lot / nom, k) for lot in ("reel", "dev2"))
        A[nom] = accords({**reel, **d2}, rasters)
        U[nom] = [len(np.unique(e)) > 1 for o in UNIES for e in reel.get(o, {}).values()]
        print(f"{nom:6} décalage {dec[k]}  contrôle {np.mean(list(C[nom].values())):.3f} ({len(R)} lectures)  objets unis coupés {sum(U[nom])} sur {len(U[nom])}  accord "
              + " ".join(f"{o.split('_')[0]} {v:.2f} ({m:.1f})" for o, (v, m) in A[nom].items()), flush=True)
    acc = [({o: v[0] for o, v in A[b].items()}, {o: v[0] for o, v in A[t].items()}) for t, b in paires]
    return {"controle": ecart(grouper([(C[b], C[t]) for t, b in paires], lambda n: n.split("_")[0])), "accord": ecart(grouper(acc, str)),
            "accord_par_graine": [float(np.mean([b[o] - t[o] for o in b])) for b, t in acc], "coupes": sum(sum(U[b]) - sum(U[t]) for t, b in paires), "unis_lus": min(len(u) for u in U.values()),
            "matieres": float(np.mean([A[b][o][1] - A[t][o][1] for t, b in paires for o in A[b]])), "decalages": K, "paires": paires, "accords": A}


def avec_dev2(lectures, r):
    """Ajoute les notes de `dev2`, au décalage déjà choisi sur les scènes de contrôle."""
    D = {n: notes_dev2(lectures / "dev2" / n, k) for n, k in r["decalages"].items()}
    for n, v in D.items():
        print(f"{n:6} dev2 {np.mean(list(v.values())):.3f}  " + " ".join(f"{o.split('_')[0]} {x:.2f}" for o, x in v.items()), flush=True)
    par = grouper([(D[b], D[t]) for t, b in r["paires"]], str)
    return r | {"notes_dev2": D, "dev2": ecart(par), "dev2_sans_d02": ecart({o: v for o, v in par.items() if not o.startswith(THEIERE)})}


def dire(r):
    for titre, cle in (("contrôle", "controle"), ("accord entre poses", "accord"), ("dev2", "dev2"), ("dev2 sans la théière", "dev2_sans_d02")):
        if cle in r:
            print(f"{titre + ', bras moins témoin':42} {r[cle][0]:+.3f} (de {r[cle][1]:+.3f} à {r[cle][2]:+.3f})")
    print("accord par graine", [round(x, 3) for x in r["accord_par_graine"]], "| matières en plus", round(r["matieres"], 2), "| objets unis coupés en plus", r["coupes"])
    print("VERDICT :", juger(r), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("lectures", type=Path)
    p.add_argument("--paires", type=lambda x: [y.split(":") for y in x.split(",")], help="témoin:bras, séparés par des virgules")
    p.add_argument("--rasters", type=Path)
    p.add_argument("--dev2", action="store_true", help="reprend `<lectures>/jugement.json` et y ajoute les notes de `dev2`")
    a = p.parse_args()
    if a.dev2:
        r = avec_dev2(a.lectures, json.loads((a.lectures / "jugement.json").read_text()))
    else:
        assert a.paires and a.rasters, "--paires et --rasters"
        r = sans_verite(a.lectures, a.paires, a.rasters)
    dire(r)
    (a.lectures / ("jugement_dev2.json" if a.dev2 else "jugement.json")).write_text(json.dumps(r, indent=1, default=float))

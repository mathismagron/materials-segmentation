"""E210 : la note attendue d'une version, au lieu de celle d'une seule carte.

    python -m labo.reel.note_attendue <nom>=<mesures de labo.reunir>:<poids.json>:<niveau>[:repare] ... --trame <dossier>... [--pic <dossier de labo.pic>...] [--tirages 20]

Une carte se joue sur une ou deux réunions par objet. Deux critiques l'ont mesuré : les mêmes avis, aux poids secoués de 10 %, donnent des moyennes qui vont du simple au double du gain qu'on cherche. Ici, chaque version est refaite sous vingt secousses
communes (poids de chaque avis à 10 % près, niveau à 0,1 près), puis comparée à la première version, objet par objet, avec un intervalle à 95 % par tirage des objets. Notes sur les points, avant la reprise des bords.
`<mesures>` : le dossier qui contient `<objet>.pt`, son nom est l'essai (`t13+M1+N115+z~`), les réseaux d'abord. `repare` : épreuve du décor resserrée sous la borne (E198) et veto des métaux (E201). Poids appris sans l'objet noté.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch


def separations(M, g):
    """(matières entières et pures) d'une partition sur les points."""
    e = np.asarray(M["e"])
    q = e > 0
    u, a = np.unique(e[q], return_inverse=True)
    b = np.unique(g[np.asarray(M["l"])][np.asarray(M["noeud"])][q], return_inverse=True)[1]
    C = np.zeros((len(u), b.max() + 1))
    np.add.at(C, (a, b), 1)
    return int(((C.max(1) >= 0.8 * C.sum(1)) & (C.max(1) >= 0.8 * C.sum(0)[C.argmax(1)])).sum()), len(u)


def secouer(M, poids, zero, d):
    """La somme des cotes quand chaque poids bouge de la part `d`. Les réseaux sont connus un par un, le reste est la part des têtes."""
    n, Q = np.asarray(M["n"], float), np.asarray(M["reseaux"], float)
    T = np.asarray(M["T"], float)
    tetes = T + zero * n[:, None] * n - sum(p * q for p, q in zip(poids, Q))
    return T + sum(x * p * q for x, p, q in zip(d, poids, Q)) + d[len(Q)] * tetes


def lecture_du_pic(dossiers, objet, pieces):
    """Le premier dossier de `labo.pic` qui a lu ces pièces-là."""
    for d in dossiers:
        if (f := d / f"{objet}.npz").exists():
            with np.load(f) as z:
                if str(z["pieces"]) == pieces:
                    return d
    raise ValueError(f"{objet} : aucune couleur de reflet lue sur ces pièces")


def un(tache):
    (nom, mesures, reglages, niveau, repare), objet, trames, pic, tirages = tache
    from labo import reunir, trame

    torch.set_num_threads(1)
    M = torch.load(mesures / f"{objet}.pt", weights_only=False)
    r = json.loads(Path(reglages).read_text(encoding="utf-8"))[mesures.name]
    r = r["sans"].get(objet, r)
    t = next(t for t in trames if (t / f"{objet}.npz").exists() and trame.cote_des_pieces(t / f"{objet}.npz")[2] == trame.empreinte(M["l"]))
    pic = lecture_du_pic(pic, objet, trame.empreinte(M["l"])) if repare else None
    h, L = np.random.default_rng(7), []
    for k in range(tirages):
        d, x = (h.normal(0, 0.1, len(M["reseaux"]) + 1), niveau + h.uniform(-0.1, 0.1)) if k else (np.zeros(len(M["reseaux"]) + 1), niveau)
        N = reunir.avec_serre(reunir.avec_pic(reunir.avec_trame({**M, "T": secouer(M, list(r["poids"].values()), r["zero"], d)}, t, 1), pic), reunir.SERRE if repare else 0)
        g = reunir.reunir(N, x, memo={}, contact=0.25)
        pures, matieres = separations(N, g)
        L.append(((reunir.entiere if matieres < 2 else reunir.ari)(N, g[N["l"]]), pures))
    return nom, objet, np.array(L, float)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("versions", nargs="+")
    p.add_argument("--trame", type=Path, nargs="+", required=True)
    p.add_argument("--pic", type=Path, nargs="+", default=[], help="le premier dossier qui a lu les pièces de la version : deux versions n'ont pas toujours les mêmes")
    p.add_argument("--tirages", type=int, default=20)
    p.add_argument("--fils", type=int, default=6)
    p.add_argument("--json", type=Path)
    a = p.parse_args(argv)
    V = []
    for v in a.versions:
        nom, _, reste = v.partition("=")
        mesures, reglages, niveau, *repare = reste.split(":")
        V.append((nom, Path(mesures), reglages, float(niveau), bool(repare)))
    O = sorted(f.stem for f in V[0][1].glob("*.pt"))
    with ProcessPoolExecutor(a.fils) as ex:
        D = {}
        for nom, o, x in ex.map(un, [(v, o, a.trame, a.pic, a.tirages) for v in V for o in O]):
            D.setdefault(nom, {})[o] = x
    tirage, reference, R = np.random.default_rng(1).integers(0, len(O), (4000, len(O))), None, {}
    for nom, d in D.items():
        A = np.stack([d[o] for o in O])  # [objets, tirages, 2]
        m = A.mean(1)
        R[nom] = {"carte": [float(A[:, 0, 0].mean()), int(A[:, 0, 1].sum())], "attendue": [float(m[:, 0].mean()), float(m[:, 1].sum())], "ecart_type": float(A.mean(0)[:, 0].std())}
        print(f"{nom:16s} une carte {R[nom]['carte'][0]:.3f} et {R[nom]['carte'][1]} pures. Attendue {m[:, 0].mean():.3f} et {m[:, 1].sum():.1f} pures, écart-type d'un tirage {R[nom]['ecart_type']:.4f}")
        if reference is None:
            reference = m
            continue
        x = m - reference
        b, c = x[tirage, 0].mean(1), x[tirage, 1].sum(1)
        bornes = lambda y: [float(np.quantile(y, q)) for q in (0.025, 0.975)]
        R[nom] |= {"gain_ari": [float(x[:, 0].mean()), *bornes(b)], "gain_pures": [float(x[:, 1].sum()), *bornes(c)], "hausses": int((x[:, 0] > 0.003).sum()), "baisses": int((x[:, 0] < -0.003).sum())}
        print("    contre la première : ARI {:+.4f} [{:+.4f}, {:+.4f}], ".format(*R[nom]["gain_ari"]) + "pures {:+.1f} [{:+.1f}, {:+.1f}], ".format(*R[nom]["gain_pures"]) + f"{R[nom]['hausses']} objets en hausse, {R[nom]['baisses']} en baisse", flush=True)
    if a.json:
        a.json.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

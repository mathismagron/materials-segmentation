"""E264 : de combien une même matière varie-t-elle d'un point à l'autre, en vrai et dans nos copies ?

    python -m labo.jumeaux.variations <jeu> <objet> <tier> <racine des copies> <sortie.json> --refs 0,43 [--versions photo,A,D,G] [--pas 0.2]

Le même relevé (`relever`) lit la photo puis chaque copie. Par matière et par distance (1 à 64 pixels) : écart-type de la différence de couleur entre deux points de la même matière, clarté puis teinte, et de l'inclinaison du relief.
Une copie dont les matières varient moins que les vraies est trop facile à découper.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.lire import brancher
from labo.jumeaux.objet import DEV, Objet
from labo.jumeaux.relever import matieres, relever

PAS = (1, 2, 4, 8, 16, 32, 64)


def variations(o, v, r):
    """{matière: {clarte: [d], teinte: [d], pente: [d]}} et la taille du pixel en mm."""
    c = v["cadre"]
    h, w = c[1] - c[0], c[3] - c[2]
    place = (v["pix"][:, 1].long() - c[0]) * w + v["pix"][:, 0].long() - c[2]
    plein = lambda x, d=0.0: torch.full((h * w, *x.shape[1:]), d, dtype=x.dtype, device=DEV).index_copy_(0, place, x).view(h, w, *x.shape[1:])
    l = r["rho"].clamp_min(2e-3).log()
    clarte, teinte = plein(l.mean(1)), plein(torch.stack([l[:, 0] - l[:, 1], l[:, 2] - l[:, 1]], 1))
    R = torch.as_tensor(o.camera(v["k"])[0], dtype=torch.float32, device=DEV)
    pente = plein(((r["n"] - v["N"]) @ R)[:, :2])
    bon = (v["ok"].sum(1) >= 6) & ((v["N"] * v["v"]).sum(1) > 0.35)
    m = plein(torch.where(bon, v["mat"], -1).long(), -1)
    mm = float((v["P"][v["face"] >= 0] - torch.as_tensor(o.camera(v["k"])[1], dtype=torch.float32, device=DEV)).norm(dim=1).median()) / o.camera(v["k"])[2][0]
    S = {}
    for i in range(o.K):
        s = {"clarte": [], "teinte": [], "pente": []}
        for d in PAS:
            A, B, T, P = [], 0, [], []
            for a, b in ((d, 0), (0, d)):
                u, t = (slice(0, h - a), slice(0, w - b)), (slice(a, h), slice(b, w))
                k = (m[u] == i) & (m[t] == i)
                if int(k.sum()) < 400:
                    continue
                e = lambda x: 1.4826 * (x - x.median(0).values).abs().median(0).values  # robuste : une arête mal lue ne compte pas
                A.append(float(e((clarte[u] - clarte[t])[k]))), T.append(float(e((teinte[u] - teinte[t])[k]).norm())), P.append(float(e((pente[u] - pente[t])[k]).norm()))
            for n, x in (("clarte", A), ("teinte", T), ("pente", P)):
                s[n].append(float(np.mean(x)) if x else None)
        S[i] = s
    return S, mm


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("jeu"), p.add_argument("objet"), p.add_argument("tier"), p.add_argument("copies", type=Path), p.add_argument("sortie", type=Path)
    p.add_argument("--refs", type=lambda x: [int(y) for y in x.split(",")], required=True), p.add_argument("--versions", default="photo,A,D,G"), p.add_argument("--pas", type=float)
    a = p.parse_args()
    o = Objet(a.jeu, a.objet, a.tier, a.pas)
    vraie, T = o.s.pile, {"noms": o.noms}
    for n in a.versions.split(","):
        o.s.pile = vraie
        if n != "photo":
            brancher(o.s, a.copies / n)
        b = json.loads((a.copies / (n if n != "photo" else "A") / a.objet / "bilan.json").read_text())
        o.poser(matieres(o, np.array(b["q"]), np.array(b["teinte"])), np.array(b["couleurs"]))
        L = []
        for k in a.refs:
            v = o.vue(k)
            s, mm = variations(o, v, relever(o, v, list(range(o.L))))
            L.append(s)
        T[n], T["mm"] = [{q: [None if all(x[i][q][j] is None for x in L) else float(np.nanmean([np.nan if x[i][q][j] is None else x[i][q][j] for x in L])) for j in range(len(PAS))] for q in ("clarte", "teinte", "pente")} for i in range(o.K)], mm
    print(a.objet, "pixel", round(mm, 3), "mm, distances en pixels", PAS)
    for i, nom in enumerate(o.noms):
        for q in ("clarte", "teinte", "pente"):
            print(f"{nom[:20]:20s} {q:7s} " + " | ".join(f"{n} " + " ".join("  . " if x is None else f"{x:.2f}" for x in T[n][i][q]) for n in a.versions.split(",")), flush=True)
    a.sortie.write_text(json.dumps(T))


if __name__ == "__main__":
    principal()

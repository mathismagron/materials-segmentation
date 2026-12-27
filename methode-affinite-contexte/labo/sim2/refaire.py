"""Refait des scènes depuis leur seule recette et compare, octet par octet : python -m labo.sim2.refaire <lot> --n 20 --refs 3

`--refs` est celui donné à `produire` pour ce lot."""

import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lot", type=Path)
    p.add_argument("--n", type=int, default=20)
    p.add_argument("--racine", default="~/s")
    p.add_argument("--spp", default="64,48")
    p.add_argument("--refs", type=int, default=4)
    a = p.parse_args()
    from labo.sim2 import traceur as T
    from labo.sim2.mesurer import prise_de
    from labo.sim2.stockage import lire_lecture
    from labo.sim2.produire import choisir_refs, empreinte_code, exemple, vues_du_tour
    from labo.sim2.usine import Ressources, fabriquer, poses_reparties

    L = [json.loads(l) for l in (a.lot / "recettes.jsonl").read_text(encoding="utf-8").splitlines()]
    L = [r for r in L if "echec" not in r and r["refs"]]
    res, bons, proches = Ressources(a.racine), 0, []
    for r in random.Random(0).sample(L, a.n):
        n = r["n"]
        assert r["commit"].split("+")[1] == empreinte_code(), "le code a changé depuis cette scène"
        desc, geo = fabriquer(r["graine"], res, r["famille"], r["jumeau"], r.get("tour", False), r.get("loi", "v1"))
        sc = T.Scene(desc, geo)
        prise, alea, V, identique, ecart = prise_de(desc, sc, geo), random.Random(n), len(desc["C"]), True, 0.0
        tour = desc.get("tour", False)
        for ref in poses_reparties(desc["C"], a.refs) if tour else choisir_refs(alea, V, a.refs):  # mêmes tirages que `produire`
            if tour:
                vues = vues_du_tour(alea, desc, ref)
            else:
                k = V if alea.random() < 0.8 else alea.choice([1, 2, 4, max(2, V // 2)])
                autres = [v for v in range(V) if v != ref]
                vues = [ref, *(autres if k >= V else sorted(alea.sample(autres, min(k - 1, len(autres)))))]
            d = exemple(sc, desc, prise, ref, vues, tuple(map(int, a.spp.split(","))), n, *([r["remede"]] if "remede" in r else []))
            f = a.lot / "rasters" / f"{n:05d}_{ref}.pt"
            if d is None or not f.exists():
                identique &= d is None and not f.exists()
                continue
            v = lire_lecture(f)
            meme = torch.equal(v["e"], d[0]["e"]) and torch.equal(v["masque"], d[0]["masque"]) and torch.equal(v["P"], d[0]["P"])
            identique &= meme
            ecart = max(ecart, float((v["x"].float() - d[0]["x"].float()).abs().max()) if meme else np.inf)
        bons += identique
        proches.append(ecart)
        print(n, r["famille"], "étiquettes, masque et points identiques" if identique else "DIFFÉRENT", f"| plus grand écart d'un canal {ecart:.4f}", flush=True)
    print(f"{bons} scènes sur {a.n} refaites à l'identique, écart des canaux : médiane {np.median(proches):.4f}, maximum {max(proches):.4f}")

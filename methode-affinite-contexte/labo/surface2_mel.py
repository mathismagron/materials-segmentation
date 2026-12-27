"""E085, suite : deux ensembles de réseaux sur les mêmes points (N+N2 et t13), leur A1 gardée, puis leurs mélanges.

python -m labo.surface2_mel lire <rasters> <sortie> --poids n.pt,n2.pt --t13 t13.pt [--objets a,b]
python -m labo.surface2_mel melanger <sortie> [--cales d_nn2,d_t13]

`lire` écrit `<sortie>/lu/<objet>.pt`, les cartes vue par vue (`vue`, `vue_t13`) et les points de chaque cellule (`points`).
`melanger` écrit `a1` (N+N2), `t13` et, avec `--cales`, `mel25`, `mel50`, `mel75` : la moyenne des deux log-cotes, chacune décalée de son niveau de
décision (celui que le simulé de contrôle lui donne), t13 pesant 0,25, 0,5 ou 0,75.
"""

import argparse
import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from labo.surface2 import DECALAGES, Objet, a1, charger, ecrire, garder_surface, lire_vues, mourir_avec_le_parent, objets_de, partager, traiter
from affinite_contexte.partition import appuis_min

CHAMPS = ("nom", "cas", "place", "P", "N", "pas", "pP", "pN", "idx", "pose", "cel", "L", "K")


def lire(a):
    from affinite_contexte.garde import GARDE_VERITE

    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ensembles = [("nn2", "vue", [charger(p, dev) for p in a.poids.split(",")]), ("t13", "vue_t13", [charger(a.t13, dev)])]
    (a.sortie / "lu").mkdir(parents=True, exist_ok=True)
    (a.sortie / "points").mkdir(exist_ok=True)
    with ProcessPoolExecutor(a.fils, mp_context=multiprocessing.get_context("spawn"), initializer=mourir_avec_le_parent) as ex, GARDE_VERITE, torch.no_grad():
        for objet, cas in objets_de(a.rasters, a.objets and a.objets.split(",")).items():
            f = a.sortie / "lu" / f"{objet}.pt"
            if f.exists() or len(cas) < 2:
                continue
            t = time.time()
            o = Objet([c for c, _ in cas], [x for _, x in cas], dev)
            o.nom = objet
            for c, p, n in zip(o.cas, o.P, o.N):
                np.savez_compressed(a.sortie / "points" / f"{c}.npz", P=p, N=n)
            garde = {k: getattr(o, k) for k in CHAMPS}
            for nom, dossier, reseaux in ensembles:
                lire_vues(o, reseaux, 8, ex)
                S, ok = a1(o)
                garde[nom] = {"S": S.half().cpu(), "ok": ok.cpu(), "vues": o.vues}
                ecrire(a.sortie / dossier, o, [v["cartes"].astype(np.uint8) for v in o.vues])
                garder_surface(a.sortie / dossier, o, np.zeros((len(DECALAGES), o.L), np.uint8), DECALAGES)
            torch.save(garde, f)
            print(objet, o.K, "poses", f"{time.time() - t:.0f} s, mémoire GPU au plus {torch.cuda.max_memory_allocated() / 2**30 if dev.type == 'cuda' else 0:.1f} Go", flush=True)
    assert GARDE_VERITE.verite_open_count == 0


def melanger(a):
    cales = [float(x) for x in a.cales.split(",")] if a.cales else None
    with ProcessPoolExecutor(a.fils, mp_context=multiprocessing.get_context("spawn"), initializer=mourir_avec_le_parent) as ex:
        for f in sorted((a.sortie / "lu").glob("*.pt")):
            d = torch.load(f, weights_only=False)
            o = SimpleNamespace(**{k: d[k] for k in CHAMPS})
            mini = appuis_min(o.L, int(np.mean([len(p) for p in o.P])))
            n, t = d["nn2"], d["t13"]
            approches = [("a1", n["S"].float(), n["ok"], n["vues"]), ("t13", t["S"].float(), t["ok"], t["vues"])]
            if cales:
                for w in (25, 50, 75):
                    x, y = n["S"].float() + cales[0], t["S"].float() + cales[1]
                    S = torch.where(n["ok"] & t["ok"], (1 - w / 100) * x + w / 100 * y, torch.where(n["ok"], x, y))
                    approches.append((f"mel{w}", S, n["ok"] | t["ok"], n["vues"]))
            travaux = [(nom, vues, ex.submit(partager, S, ok, mini, DECALAGES)) for nom, S, ok, vues in approches]
            for nom, vues, futur in travaux:
                o.vues = vues
                traiter(o, nom, futur.result(), a.sortie)
            print(o.nom, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    q = p.add_subparsers(dest="quoi", required=True)
    c = q.add_parser("lire")
    c.add_argument("rasters", type=Path)
    c.add_argument("sortie", type=Path)
    c.add_argument("--poids", required=True)
    c.add_argument("--t13", required=True)
    c.add_argument("--objets")
    c.add_argument("--fils", type=int, default=6)
    c.set_defaults(f=lire)
    c = q.add_parser("melanger")
    c.add_argument("sortie", type=Path)
    c.add_argument("--cales")
    c.add_argument("--fils", type=int, default=6)
    c.set_defaults(f=melanger)
    a = p.parse_args()
    a.f(a)

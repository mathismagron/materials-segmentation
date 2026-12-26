"""Loi d'échelle (E026) : plusieurs tailles de réseau apprennent en même temps, sur exactement les mêmes scènes.

La simulation prend la moitié du temps d'un entraînement : la partager rend la comparaison à la fois moins chère et appariée.
"""

import copy
import json
import random
import time
from collections import deque
from pathlib import Path

import torch

from .entrainement import perte_moyenne, scene, scenes_de_controle, tourner
from .maillages import Banque
from .modele import Reseau, perte
from .simulateur import creer_decor

TAILLES = {"petit": dict(c1=64, c2=96, d=192, couches=8, tetes=4, c_relief=16),
           "moyen": dict(c1=128, c2=192, d=384, couches=8, tetes=6, c_relief=32),
           "grand": dict(c1=192, c2=320, d=640, couches=12, tetes=10, c_relief=48)}


def comparer(sortie, banque, minutes=60.0, lot=8, taille=176, graine=30, reserve=250, rejeu=8, lr=4e-4, part_banque=0.6,
             photo=0.7, p_recolore=0.25, regions=0.5, n_controle=24, dev="cuda", tailles=None):
    tailles = tailles or TAILLES
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    alea, debut = random.Random(graine), time.time()
    torch.manual_seed(graine)
    fond, base = Banque(banque, dev, f"R{taille}"), 8 * 10**6
    controle = {"maillages": scenes_de_controle(10**6, n_controle, dev, taille, (8,), Banque(banque, dev, f"R{taille}", controle=True),
                                                photo=True, p_recolore=0.0),
                "formes": scenes_de_controle(10**6, n_controle, dev, taille, (8,), photo=True, p_recolore=0.0)}
    decors = [creer_decor(base + i, dev, taille) for i in range(reserve)]
    x = torch.cat([r.x[:, r.masque > 0][:, ::7] for s in controle.values() for _, r, _ in s], 1)
    etats = {}
    for nom, config in tailles.items():
        r = Reseau(**config).to(dev)
        r.moyenne[:], r.ecart[:] = x.mean(1), x.std(1).clamp_min(0.05)
        taux = lr * (384 / config["d"]) ** 0.5  # un réseau large supporte un taux plus bas
        opt = torch.optim.AdamW([{"params": [p for p in r.parameters() if p.ndim > 1], "weight_decay": 0.05},
                                 {"params": [p for p in r.parameters() if p.ndim <= 1], "weight_decay": 0}], lr=taux, betas=(0.9, 0.98))
        etats[nom] = dict(reseau=r, ema=copy.deepcopy(r).eval(), opt=opt, taux=taux, temps=0.0,
                          g=torch.Generator(dev).manual_seed(graine), n=sum(p.numel() for p in r.parameters()))
    journal = open(sortie / "echelle.jsonl", "a", encoding="utf-8")

    def noter(**k):
        k["min"] = round((time.time() - debut) / 60, 2)
        print(json.dumps(k), flush=True)
        journal.write(json.dumps(k) + "\n")
        journal.flush()

    noter(parametres={k: e["n"] for k, e in etats.items()})
    recentes, pas, prochain = deque(maxlen=32 * max(rejeu, 1)), 0, 200
    while (time.time() - debut) / 60 < minutes:
        neuves = [scene(fond.tirer(alea) if alea.random() < part_banque else alea.choice(decors), alea.randrange(2**31), alea,
                        photo=photo, p_recolore=p_recolore) for _ in range(lot)]
        vues = neuves + (alea.sample(recentes, rejeu) if len(recentes) >= 4 * rejeu else [])
        recentes.extend(neuves)
        rasters, cartes = zip(*[tourner(r, c, alea.randrange(8), alea.sample(range(3), 3)) for r, c in vues])
        pas += 1
        for e in etats.values():
            torch.cuda.synchronize() if dev == "cuda" else None
            t = time.time()
            for groupe in e["opt"].param_groups:
                groupe["lr"] = e["taux"] * min(1.0, pas / 300)
            with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
                s = e["reseau"](rasters)
            p = perte(s, cartes, e["reseau"], e["g"], regions=regions)
            e["opt"].zero_grad(set_to_none=True)
            p.backward()
            if torch.isfinite(torch.nn.utils.clip_grad_norm_(e["reseau"].parameters(), 1.0)):
                e["opt"].step()
            with torch.no_grad():
                d = min(0.998, (1 + pas) / (10 + pas))
                for a, b in zip(e["ema"].parameters(), e["reseau"].parameters()):
                    a.lerp_(b, 1 - d)
            torch.cuda.synchronize() if dev == "cuda" else None
            e["temps"] += time.time() - t
        if pas % 3 == 0:
            decors[alea.randrange(len(decors))] = creer_decor(base + reserve + pas, dev, taille)
        if pas >= prochain:
            prochain = int(prochain * 1.35)
            noter(pas=pas, s_par_pas={k: round(e["temps"] / pas, 3) for k, e in etats.items()},
                  **{f"{loi}/{k}": perte_moyenne(e["ema"], s, dev) for loi, s in controle.items() for k, e in etats.items()})
    noter(pas=pas, fin=True, **{f"{loi}/{k}": perte_moyenne(e["ema"], s, dev) for loi, s in controle.items() for k, e in etats.items()})
    for k, e in etats.items():
        torch.save({"config": e["ema"].config, "ema": e["ema"].state_dict(), "pas": pas}, sortie / f"{k}.pt")
    return [json.loads(l) for l in open(sortie / "echelle.jsonl", encoding="utf-8")]

"""Le tirage sous la surface change-t-il la moyenne ? Deux valeurs d'`ENTREE`, beaucoup de rayons, rapport des moyennes par matière.   python -m labo.jumeaux.biais_entree <jeu> <objet> <tier> <pose> <bilan.json>"""

import json
import sys

import numpy as np
import torch

from labo.jumeaux.objet import DEV, Objet
from labo.sim2 import traceur as T

jeu, objet, tier, pose, bilan = sys.argv[1:]
o, b = Objet(jeu, objet, tier, 0.3), json.load(open(bilan))
v = o.vue(int(pose), 20_000)
for rho in (0.012, 0.08, 0.5):
    o.poser([{"metal": False, "r1": 0.35, "r2": 0.35, "w2": 0.0, "f0": np.full(3, 0.04), "sigma": 0.0, "sheen": 0.0, "sss_mm": 1.0}] * o.K, np.full((o.K, 3), rho))
    S = []
    for entree in (0.0, 0.35):
        T.ENTREE = entree
        with torch.no_grad():
            S.append([float(o.tracer(v["k"], v["pix"], 512, g)[v["ok"]].mean()) for g in (1, 2)])
    print(rho, np.round(S, 6).tolist(), "rapport", round(np.mean(S[1]) / np.mean(S[0]), 4), flush=True)

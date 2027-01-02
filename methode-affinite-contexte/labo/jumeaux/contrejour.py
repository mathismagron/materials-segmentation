"""À contre-jour, qui se trompe ? (E273)   python -m labo.jumeaux.contrejour <sortie.json> <tirages> <jeu>:<objet>:<tier>:<pose>,... ...

Clarté rapportée à celle d'un mat pur dont l'albédo est lu sur les lampes de face, en logarithme, par angle entre la lampe et la caméra vues de l'objet (0 : lampe à côté de la caméra, 180 : derrière l'objet).
Ligne « photo », puis nos matières d'usine posées sur la même forme : médiane, et 10e et 90e centiles des tirages, par sorte."""

import json
import random
import sys
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.objet import DEV, Objet
from labo.sim2 import matieres as M

B = (0, 30, 60, 80, 100, 120, 140, 180)
SORTES = ("tissu", "tissu_duveteux", "daim", "papier", "pierre_brute", "bois_brut", "caoutchouc", "plastique_mat", "cuir_graine")


def courbe(v, I):
    """[7] médiane du logarithme de I sur le mat, par angle."""
    ok = v["ok"]
    cos, nv = (v["l"] * v["N"][:, None]).sum(2), (v["v"] * v["N"]).sum(1)
    a = torch.rad2deg(torch.acos((v["l"] * v["v"][:, None]).sum(2).clamp(-1, 1)))
    J0 = v["E"] * cos.clamp_min(0) / np.pi
    face = ok & (cos > 0.3) & (a < 80)
    rho = torch.nanmedian(torch.where(face, I / J0.clamp_min(1e-9), torch.nan), 1).values
    p = 0.01 * float(I[ok].mean())
    bon = ok & (cos > 0.3) & (rho > 1e-4)[:, None] & (face.sum(1) >= 3)[:, None]
    r = torch.log((I.clamp_min(0) + p) / (rho[:, None].clamp_min(0) * J0 + p))
    return np.array([float(r[m].median()) if int((m := bon & (a >= b) & (a < e) & (nv > 0.3)[:, None]).sum()) > 200 else np.nan for b, e in zip(B, B[1:])])


def principal():
    sortie, n, S = Path(sys.argv[1]), int(sys.argv[2]), {}
    dire = lambda nom, c: print(f"{nom:44s}" + "".join(f"{z:7.2f}" for z in c), flush=True)
    print("angle lampe-caméra", B)
    for i, x in enumerate(sys.argv[3:]):
        jeu, objet, tier, poses = x.split(":")
        o = Objet(jeu, objet, tier, 0.3)
        V = [o.vue(k, 15_000) for k in map(int, poses.split(","))]
        S[objet] = {"photo": np.nanmean([courbe(v, v["I"].mean(-1)) for v in V], 0).tolist()}
        dire(f"{objet} photo", S[objet]["photo"])
        if i:
            continue
        for sorte in SORTES:
            T = []
            for g in range(n):
                m = M.substance(random.Random(f"contrejour {sorte} {g}"), sorte, 0.15, None)
                f = {"metal": False, "r1": m["r"], "r2": min(1.0, m["r"] * m["ratio2"]), **{k: m[k] for k in ("w2", "sigma", "sheen", "sheen_r", "vernis", "vernis_r")}, "f0": np.array(m["f0"])}
                o.poser([f] * o.K, np.full((o.K, 3), float(np.exp(random.Random(g).uniform(np.log(0.05), np.log(0.6))))))
                T.append(courbe(V[0], o.tracer(V[0]["k"], V[0]["pix"], 16, 1).mean(-1)))
            q = np.nanpercentile(T, (10, 50, 90), 0)
            S[f"usine {sorte}"] = q.tolist()
            for c, z in zip(("10 %", "médiane", "90 %"), q):
                dire(f"   usine {sorte} {c}", z)
        sortie.write_text(json.dumps(S))
    sortie.write_text(json.dumps(S))


with torch.no_grad():
    principal()

"""L'écart photo / copie vient-il des lampes ? (E273)   python -m labo.jumeaux.lampes_fausses <copies> <version> <jeu>:<objet>:<tier>:<pose>,... ...

Par objet et pose, l'écart médian en logarithme de chaque lampe. Une lampe mal calibrée garde le même écart sur tous les objets, une forme ou une matière mal copiée non."""

import sys
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.objet import DEV, Objet
from labo.jumeaux.reste import robuste

copies, nom, T = Path(sys.argv[1]), sys.argv[2], {}
with torch.no_grad():
    for x in sys.argv[3:]:
        jeu, objet, tier, poses = x.split(":")
        o = Objet(jeu, objet, tier, 0.3)
        for k in map(int, poses.split(",")):
            v = o.vue(k)
            c = v["cadre"]
            y, xx = torch.as_tensor(v["y"] - c[0], device=DEV), torch.as_tensor(v["x"] - c[2], device=DEV)
            with np.load(copies / nom / objet / f"pose_{k:02d}.npz") as z:
                J = torch.as_tensor(z["I"].astype(np.float32), device=DEV)[:, y, xx].transpose(0, 1) / o.ech
            ok = v["ok"]
            p = 0.01 * float(v["I"].mean(-1)[ok].mean())
            d = torch.log(v["I"].mean(-1).clamp_min(0) + p) - torch.log(J.mean(-1).clamp_min(0) + p)
            cos = (v["l"] * v["N"][:, None]).sum(2)
            bon = ok & (cos > 0.3)
            g = np.array([float(d[bon[:, i], i].median()) if int(bon[:, i].sum()) > 300 else np.nan for i in range(o.L)])
            T[objet, k] = g
            r = (d - torch.as_tensor(np.nan_to_num(g), device=DEV, dtype=torch.float32))[bon]
            print(f"{objet:20s} pose {k:3d}  écart {robuste(d[bon]):.3f}  lampe par lampe {np.nanstd(g):.3f}  une fois les lampes corrigées {robuste(r):.3f}   sans exposant {np.round(g[:12], 2)}", flush=True)
C = list(T)
M = np.stack([T[c] for c in C])
M = M - np.nanmean(M, 1, keepdims=True)
for i, a in enumerate(C):
    L = []
    for j, b in enumerate(C):
        m = np.isfinite(M[i]) & np.isfinite(M[j])
        L.append(np.corrcoef(M[i][m], M[j][m])[0, 1] if m.sum() > 8 else np.nan)
    print(f"{a[0][:16]:16s} {a[1]:3d} " + " ".join(f"{z:5.2f}" for z in L))
import collections

print("par pose, lampes dont l'écart est le même sur tous les objets (médiane, plus petit écart en valeur absolue), et l'angle entre la lampe et l'axe de la caméra")
P = collections.defaultdict(list)
for a, k in C:
    P[k].append(T[a, k] - np.nanmedian(T[a, k]))
for k, L in P.items():
    R_, C_, _, _, Lp, _ = o.camera(k)
    d = Lp - C_
    a = np.degrees(np.arccos((d / np.linalg.norm(d, axis=1, keepdims=True)) @ R_[:, 2]))
    L = np.stack(L)
    print(k, " ".join(f"{i}:{np.median(L[:, i]):+.2f}({np.abs(L[:, i]).min():.2f};{a[i]:.0f})" for i in np.argsort(-np.abs(np.median(L, 0))) if np.isfinite(L[:, i]).all())[:900])

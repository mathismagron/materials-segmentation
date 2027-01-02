"""D'où viennent les points noirs d'une copie ?   python -m labo.jumeaux.noirs <jeu> <objet> <tier> <pose> <pas,...>     part des points éclairés (d'après la normale lissée) dont la facette tourne le dos à la lampe"""

import sys

import torch

from labo.jumeaux.objet import DEV, Objet

jeu, objet, tier, pose, P = sys.argv[1:]
with torch.no_grad():
    for pas in P.split(","):
        o = Objet(jeu, objet, tier, float(pas) or None)
        v = o.vue(int(pose), 40_000)
        mo = o.scene.maillage_objet
        s = mo.v[mo.f[v["face"].clamp_min(0)]]
        g = torch.nn.functional.normalize(torch.linalg.cross(s[:, 1] - s[:, 0], s[:, 2] - s[:, 0]), dim=1)
        g = torch.where((g * v["N"]).sum(1, keepdim=True) < 0, -g, g)
        y = o.ech.mean()
        cn, cg = (v["l"] * v["N"][:, None]).sum(2), (v["l"] * g[:, None]).sum(2)
        m = (cn > 0.15) & (v["face"] >= 0)[:, None]
        e = torch.rad2deg(torch.acos((g * v["N"]).sum(1).clamp(-1, 1)))
        print(f"pas {pas} faces {len(mo.f)}  facette contre normale lissée : médiane {float(e.median()):.1f} deg, 95 % {float(e.quantile(0.95)):.1f}   dos à la lampe {float((cg[m] <= 0).float().mean()):.4f}   dans l'ombre {float((~v['vu'][m]).float().mean()):.4f}", flush=True)

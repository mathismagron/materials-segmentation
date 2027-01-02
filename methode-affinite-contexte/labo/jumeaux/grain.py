"""Le grain du calcul (E259) : deux rendus de la même copie, graines différentes, par matière et par angle.   python -m labo.jumeaux.grain <jeu> <objet> <tier> <pose> <bilan.json> [spp, ...]

Une photo n'a pas ce grain. S'il dépasse celui de l'appareil, il trahit la simulation."""

import json
import sys

import numpy as np
import torch

from labo.jumeaux.objet import DEV, Objet, t
from labo.jumeaux.relever import matieres
from labo.jumeaux.reste import BORNES, robuste


@torch.no_grad()
def principal():
    jeu, objet, tier, pose, bilan, *S = sys.argv[1:]
    o, b = Objet(jeu, objet, tier, 0.3), json.load(open(bilan))
    v = o.vue(int(pose), 20_000)
    o.piece = tuple(b["piece"])
    ang = torch.rad2deg(torch.acos((torch.nn.functional.normalize(v["l"] + v["v"][:, None], dim=2) * v["N"][:, None]).sum(2).clamp(-1, 1)))
    q, teinte = np.array(b["q"]), np.array(b["teinte"])
    lisse = [{"metal": False, "r1": 0.35, "r2": 0.35, "w2": 0.0, "f0": np.full(3, 0.045), "sigma": 0.0, "sheen": 0.0, "sheen_r": 0.4, "vernis": 0.0}] * o.K
    from labo.jumeaux.relever import d_usine

    pas = float((v["P"] - t(o.camera(int(pose))[1])).norm(dim=1).median()) / o.camera(int(pose))[2][0]
    F, _ = d_usine(o, pas, 1)
    for f, n in zip(F, o.noms):
        print(n, {k: np.round(np.asarray(x, float), 3).tolist() if not isinstance(x, str) else x for k, x in f.items()})
    for nom, M in (("usine, sans tuile", F), ("usine, sans tuile ni diffusion sous la surface", [{k: x for k, x in f.items() if k != "sss_mm"} for f in F]), ("réglé", matieres(o, q, teinte)), ("plastique lisse r 0,35", lisse))[: 2 if "usine" in S else 4]:
        o.poser(M, np.array(b["couleurs"]))
        for spp in [s for s in S if s.isdigit()] or ("64",):
            A, B = (o.tracer(v["k"], v["pix"], int(spp), g, flou=0.45, mat=v["mat"] if "net" in S else None).mean(-1) for g in (1, 2))
            p = 0.01 * float(A[v["ok"]].mean())
            d = (torch.log(A + p) - torch.log(B + p)) / 2**0.5
            print(f"== {objet} {nom}, {spp} rayons par pixel", flush=True)
            for i in range(o.K):
                j = (v["mat"] == i)[:, None] & v["ok"]
                print(f"{o.noms[i][:20]:20s}" + "".join(f"{robuste(d[m]):7.3f}" if int((m := j & (ang >= a) & (ang < c)).sum()) > 200 else "      -" for a, c in zip(BORNES, BORNES[1:])), flush=True)


principal()

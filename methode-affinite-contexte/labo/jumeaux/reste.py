"""Ce qui manque à la copie (E259) : par matière et par angle du demi-vecteur, écart de niveau, dispersion, et finesse du détail, photo contre copies.

    python -m labo.jumeaux.reste <sortie.json> <copies> <versions> <jeu>:<objet>:<tier>:<pose>[,<pose>] ...

`niveau` : médiane de log(photo / copie). `ecart` : sa dispersion d'un pixel à l'autre. `fin` : force du détail d'un pixel à l'autre, photo et copie (écart-type robuste du logarithme, ôté de sa moyenne sur 3 x 3).
`accord` : corrélation entre les deux détails. `bruit` : la part du grain de l'appareil attendue dans `fin`.
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.objet import DEV, Objet, t
from labo.jumeaux.relever import BRUIT

BORNES = (0, 5, 10, 16, 24, 35, 50, 90)
robuste = lambda x: float((x - x.median()).abs().median() * 1.4826)


@torch.no_grad()
def fin(toile, ok):
    """Détail d'un pixel à l'autre [L, h, w], nul là où un voisin manque."""
    u = lambda z: torch.nn.functional.avg_pool2d(z[:, None], 3, 1, 1)[:, 0]
    m = u(ok.float())
    return (toile - u(toile * ok) / m.clamp_min(1e-6)) * ok, m > 0.99


@torch.no_grad()
def un(jeu, objet, tier, poses, copies, versions):
    o, L = Objet(jeu, objet, tier, 0.3), {}
    for k in poses:
        v = o.vue(k)
        c, n = v["cadre"], len(v["pix"])
        y, x = torch.as_tensor(v["y"] - c[0], device=DEV), torch.as_tensor(v["x"] - c[2], device=DEV)
        ouvrir = lambda z: torch.zeros(o.L, c[1] - c[0], c[3] - c[2], device=DEV).index_put_((torch.arange(o.L, device=DEV)[:, None], y[None], x[None]), z.T.float())
        ok = v["ok"]
        plancher = 0.01 * float(v["I"].mean(-1)[ok].mean())
        angle = torch.rad2deg(torch.acos((torch.nn.functional.normalize(v["l"] + v["v"][:, None], dim=2) * v["N"][:, None]).sum(2).clamp(-1, 1)))
        photo = torch.log(v["I"].mean(-1).clamp_min(0) + plancher)
        okt = ouvrir(ok) > 0
        fp, plein = fin(ouvrir(photo), okt)
        I = v["I"].clamp_min(0)
        b = (t(BRUIT[0]) + t(BRUIT[1]) * I).sqrt().norm(dim=-1) / 3 / (I.mean(-1) + plancher)
        for nom in versions:
            with np.load(copies / nom / objet / f"pose_{k:02d}.npz") as z:
                assert tuple(z["cadre"]) == tuple(c), (z["cadre"], c)
                J = torch.as_tensor(z["I"].astype(np.float32), device=DEV)[:, y, x].transpose(0, 1) / o.ech
            copie = torch.log(J.mean(-1).clamp_min(0) + plancher)
            fc, _ = fin(ouvrir(copie), okt)
            ferme = lambda z: z[:, y, x].T
            g, a, pl = ferme(fp), ferme(fc), ferme(plein)
            for i in range(o.K):
                j = (v["mat"] == i)[:, None] & ok & pl
                for p, q in zip(BORNES, BORNES[1:]):
                    m = j & (angle >= p) & (angle < q)
                    if int(m.sum()) > 400:
                        d = (photo - copie)[m]
                        L.setdefault((nom, o.noms[i], p), []).append((int(m.sum()), float(d.median()), robuste(d), robuste(g[m]), robuste(a[m]), float(torch.corrcoef(torch.stack([g[m], a[m]]))[0, 1]), float(b[m].median()) * 0.94))
    R = {}
    for (nom, mat, p), z in L.items():
        z = np.array(z)
        R.setdefault(nom, {}).setdefault(mat, {})[p] = dict(zip(("niveau", "ecart", "fin_photo", "fin_copie", "accord", "bruit"), np.round((z[:, 1:] * z[:, :1]).sum(0) / z[:, 0].sum(), 3).tolist()), n=int(z[:, 0].sum()))
    return R


if __name__ == "__main__":
    sortie, copies, versions, S = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].split(","), {}
    for x in sys.argv[4:]:
        jeu, objet, tier, poses = x.split(":")
        S[objet] = R = un(jeu, objet, tier, [int(p) for p in poses.split(",")], copies, versions)
        for nom in R:
            print(f"== {objet} copie {nom}   par angle {BORNES[:-1]}")
            for mat, r in R[nom].items():
                for c in ("niveau", "ecart", "fin_photo", "fin_copie", "accord", "bruit"):
                    print(f"{mat[:20]:20s} {c:10s}" + "".join(f"{r[p][c]:7.2f}" if p in r else "      -" for p in BORNES[:-1]))
        sortie.write_text(json.dumps(S, ensure_ascii=False, indent=1))

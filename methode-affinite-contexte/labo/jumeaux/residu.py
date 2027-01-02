"""D'où vient l'écart photo / copie d'un objet ? (E277)   python -m labo.jumeaux.residu <copies> <version> <jeu>:<objet>:<tier>:<pose>,... ...

Écart en logarithme par pixel et par lampe, pour la surface bien éclairée. On le découpe :
- `total`, puis `lampe` : ce qu'une constante par lampe et par vue explique (intensité mal calibrée)
- `pixel` : ce qu'une constante par pixel explique (couleur mal lue)
- `large` : ce qui reste après une moyenne sur 9 x 9 pixels (forme, direction des lampes, lumière renvoyée, reflet qui varie lentement), `fin` : le reste (bruit, grain, relief)
- `décalage` : le déplacement de l'image, en pixels, qui rapproche le mieux la copie de la photo, et ce qu'il fait gagner
Puis le bruit pur : écart entre deux pixels voisins de la photo, commun à aucune autre lampe.
"""

import sys
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.objet import DEV, Objet

F = torch.nn.functional


def rob(x, w):
    x = x[w]
    return float((x - x.median()).abs().median() * 1.4826)


@torch.no_grad()
def principal():
    copies, nom = Path(sys.argv[1]), sys.argv[2]
    for s in sys.argv[3:]:
        jeu, objet, tier, poses = s.split(":")
        o = Objet(jeu, objet, tier, 0.3)
        for k in map(int, poses.split(",")):
            v = o.vue(k)
            c = v["cadre"]
            h, w = c[1] - c[0], c[3] - c[2]
            y, x = torch.as_tensor(v["y"] - c[0], device=DEV), torch.as_tensor(v["x"] - c[2], device=DEV)
            carte = lambda z: torch.zeros(o.L, h, w, device=DEV).index_put_((torch.arange(o.L, device=DEV)[:, None], y[None], x[None]), z.T.float())
            with np.load(copies / nom / objet / f"pose_{k:02d}.npz") as z:
                J = torch.as_tensor(z["I"].astype(np.float32), device=DEV).permute(0, 3, 1, 2) / o.ech[None, :, None, None]
            I = torch.stack([carte(v["I"][..., i]) for i in range(3)], 1)
            cos = (v["l"] * v["N"][:, None]).sum(2)
            ok = carte(v["ok"] & (cos > 0.3)) > 0
            p = 0.01 * float(I.mean(1)[ok].mean())
            A, B = torch.log(I.mean(1).clamp_min(0) + p), torch.log(J.mean(1).clamp_min(0) + p)
            n = ok.float()
            d = (A - B) * n
            tot = rob(d, ok)
            g = torch.stack([d[i][ok[i]].median() if ok[i].sum() > 200 else d.new_zeros(()) for i in range(o.L)])
            d1 = (d - g[:, None, None]) * n
            m = (d1.sum(0) / n.sum(0).clamp_min(1))[None]
            d2 = (d1 - m) * n
            u = lambda z: F.avg_pool2d(z[:, None], 9, 1, 4)[:, 0]
            plein = ok & (u(n) > 0.9)
            gros = u(d2) / u(n).clamp_min(1e-6)
            # le bruit : écart au voisin, ôté de ce que toutes les lampes partagent
            dv = (A[:, :, 1:] - A[:, :, :-1]) * (ok[:, :, 1:] & ok[:, :, :-1])
            nv = (ok[:, :, 1:] & ok[:, :, :-1]).float()
            br = dv - dv.sum(0) / nv.sum(0).clamp_min(1)
            mieux = (tot, 0, 0)
            for dy in range(-3, 4):
                for dx in range(-3, 4):
                    B2, ok2 = torch.roll(B, (dy, dx), (1, 2)), ok & torch.roll(ok, (dy, dx), (1, 2))
                    mieux = min(mieux, (rob(A - B2, ok2), dy, dx))
            niveau = float(I.mean(1)[ok].median() * o.ech.mean())
            print(f"{objet:9s} {k:3d} niveau {niveau:.4f} | total {tot:.3f} | sans la lampe {rob(d1, ok):.3f} | sans le pixel {rob(d2, ok):.3f} | large {rob(gros, plein):.3f} fin {rob(d2 - gros, plein):.3f} | bruit de la photo {rob(br, nv > 0) / 2**0.5:.3f} | décalage {mieux[1:]} gagne {tot - mieux[0]:.3f} | lampes {np.round(g.cpu().numpy()[:: max(1, o.L // 10)], 2)}", flush=True)


if __name__ == "__main__":
    principal()

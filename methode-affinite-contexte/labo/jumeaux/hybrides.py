"""Des photos dont on retire, ou des copies auxquelles on rend, une seule composante de l'écart (E277).   python -m labo.jumeaux.hybrides <copies> <version> <sortie> <jeu>:<objet>:<tier>:<poses>

Écrit sous `<sortie>/<nom>/<objet>` des photos lisibles par la chaîne (`lire.py`) :
- `photo_lampe`, `photo_pixel`, `photo_large`, `photo_fin` : la photo, sans cette composante
- `copie_lampe`, `copie_large`, `copie_fin` : la copie, avec cette composante de la photo
- `gains` : la photo, chaque lampe ramenée à ce que prédit un mat pur de même forme, sans aucune copie. Seule version qu'une méthode pourrait faire
"""

import sys
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.lire import ecrire
from labo.jumeaux.objet import DEV, Objet

F = torch.nn.functional


@torch.no_grad()
def gains_sans_copie(v, tours=6):
    """Logarithme du gain de chaque lampe dans cette photo, par un mat pur : albédo de chaque pixel et gain de chaque lampe, tour à tour, en médianes. Ôté de sa médiane."""
    I, cos = v["I"].mean(-1), (v["l"] * v["N"][:, None]).sum(2)
    ok = v["ok"] & (cos > 0.35)
    r = torch.where(ok, torch.log(I.clamp_min(1e-6) / (v["E"] * cos.clamp_min(0.05) / np.pi)), torch.nan)
    g = torch.zeros(r.shape[1], device=DEV)
    for _ in range(tours):
        a = torch.nanquantile(r - g, 0.4, 1, keepdim=True)
        g = torch.nan_to_num(torch.nanmedian(r - a, 0).values)
        g = torch.where(ok.sum(0) > 300, g - g[ok.sum(0) > 300].median(), 0.0)
    return g


@torch.no_grad()
def principal():
    copies, nom, sortie = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    jeu, objet, tier, poses = sys.argv[4].split(":")
    o = Objet(jeu, objet, tier, 0.3)
    u = lambda z: F.avg_pool2d(z[:, None], 9, 1, 4)[:, 0]
    # toutes les poses que la copie possède : les mesures d'une référence lisent aussi ses vues voisines
    for k in sorted(int(f.stem[5:]) for f in (copies / nom / objet).glob("pose_*.npz")) if poses == "*" else map(int, poses.split(",")):
        v = o.vue(k)
        c = v["cadre"]
        h, w = c[1] - c[0], c[3] - c[2]
        y, x = torch.as_tensor(v["y"] - c[0], device=DEV), torch.as_tensor(v["x"] - c[2], device=DEV)
        pose = lambda z: torch.zeros(o.L, h, w, device=DEV).index_put_((torch.arange(o.L, device=DEV)[:, None], y[None], x[None]), z.T.float())
        with np.load(copies / nom / objet / f"pose_{k:02d}.npz") as z:
            J = torch.as_tensor(z["I"].astype(np.float32), device=DEV)
        I = torch.stack([pose(v["I"][..., i]) for i in range(3)], -1) * o.ech
        ok = pose(v["sain"]) > 0
        vu = pose(v["ok"]) > 0
        p = 0.01 * float(I.mean(-1)[vu].mean())
        d = (torch.log(I.mean(-1).clamp_min(0) + p) - torch.log(J.mean(-1).clamp_min(0) + p)).clamp(-2, 2) * ok
        n = ok.float()
        g = torch.stack([d[i][vu[i]].median() if vu[i].sum() > 200 else d.new_zeros(()) for i in range(o.L)])
        lampe = g[:, None, None] * n
        d1 = d - lampe
        pixel = (d1 * vu).sum(0) / vu.float().sum(0).clamp_min(1) * n
        d2 = d1 - pixel
        large = u(d2) / u(n).clamp_min(1e-6) * n
        fin = d2 - large
        m = gains_sans_copie(v)
        print(objet, k, "lampes, par la copie", np.round(g.cpu().numpy(), 2)[:12], "| sans copie", np.round(m.cpu().numpy(), 2)[:12], "accord", round(float(torch.corrcoef(torch.stack([g - g.median(), m]))[0, 1]), 2), flush=True)
        sans = lambda z: I * torch.exp(-z)[..., None]
        avec = lambda z: J * torch.exp(z)[..., None]
        for a, q in {"photo_lampe": sans(lampe), "photo_pixel": sans(pixel), "photo_large": sans(large), "photo_fin": sans(fin), "copie_lampe": avec(lampe), "copie_large": avec(large), "copie_fin": avec(fin), "gains": sans(m[:, None, None] * n)}.items():
            ecrire(sortie / a / objet, k, c, q.half().cpu().numpy())


if __name__ == "__main__":
    principal()

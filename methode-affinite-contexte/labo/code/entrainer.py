"""python -m labo.code.entrainer <sortie> --minutes 60 --banque <dossier>. Même simulateur que le reste."""

import argparse
import copy
import json
import math
import random
import time
from pathlib import Path

import torch

from labo.apprendre import Simulees
from labo.code.modele import Modele, prendre
from labo.points.reseau import points_de


def ensembles(x, e, B, n, g, alea):
    """`B` tirages d'une même matière d'un objet : un contexte et des cibles. Le contexte est tantôt épars, tantôt fait de voisins."""
    vals, compte = torch.unique(e[e >= 0], return_counts=True)
    vals = vals[compte >= 24]
    if not len(vals):
        return None
    s = []
    for _ in range(B):
        i = torch.nonzero(e == vals[alea.randrange(len(vals))])[:, 0]
        if alea.random() < 0.5:  # contexte pris dans un coin : la matière varie d'un endroit à l'autre
            d = (x["P"][i] - x["P"][i[alea.randrange(len(i))]]).norm(dim=1)
            c = i[d.argsort()[: max(n, len(i) // 3)]]
        else:
            c = i
        s.append(torch.cat([c[torch.randint(len(c), (n,), generator=g, device=c.device)], i[torch.randint(len(i), (n,), generator=g, device=i.device)]]))
    return torch.stack(s)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--minutes", type=float, default=60)
    p.add_argument("--graine", type=int, default=1)
    p.add_argument("--lr", type=float, default=5e-4)
    p.add_argument("--banque", type=Path)
    p.add_argument("--reserve", type=int, default=100)
    a = p.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    a.sortie.mkdir(parents=True, exist_ok=True)
    alea, g = random.Random(a.graine), torch.Generator(dev).manual_seed(a.graine)
    torch.manual_seed(a.graine)
    src, res = Simulees(alea, dev, a.banque, 0.6, a.reserve, a.graine, 0.7, 0.25), Modele().to(dev)
    ema, opt = copy.deepcopy(res).eval(), torch.optim.AdamW(res.parameters(), lr=a.lr, weight_decay=0.02, betas=(0.9, 0.98))
    debut, pas, cumul, garde, n = time.time(), 0, [], [], 24
    journal = open(a.sortie / "journal.jsonl", "a", encoding="utf-8")
    while (av := (time.time() - debut) / 60 / a.minutes) < 1:
        for x in opt.param_groups:
            x["lr"] = a.lr * min(1, pas / 300) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * av)))
        lots = []
        while len(lots) < 8:
            if len(garde) >= 96 and len(lots) >= 2:
                x, e = garde[alea.randrange(len(garde))]
            else:
                lot, e = src.lot(dev)
                x, _, e = points_de(lot, min(3000, len(lot.grille)), 48, g, e)
                garde.append((x, e))
                garde[:] = garde[-256:]
            i = ensembles(x, e, 4, n, g, alea)
            if i is not None:
                lots.append(prendre(x, i))
        x = {k: torch.cat([l[k] for l in lots]) for k in lots[0]}
        k = alea.choice([1, 2, 4, 8, 16, 24])
        ctx, cible = {c: v[:, :k] for c, v in x.items()}, {c: v[:, n:] for c, v in x.items()}
        with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            code = res.coder(ctx)
            m, t = res.cout(cible, code)
            mv, tv = res.cout(cible, res.sans_exemple(len(code)))
        nb = cible["ok"].sum()
        perte = m.sum() / nb + 0.05 * t.mean() + 0.3 * (mv.sum() / nb + 0.05 * tv.mean())
        opt.zero_grad(set_to_none=True)
        perte.backward()
        if torch.isfinite(torch.nn.utils.clip_grad_norm_(res.parameters(), 1.0)):
            opt.step()
        pas += 1
        with torch.no_grad():
            for u, v in zip(ema.parameters(), res.parameters()):
                u.lerp_(v, 1 - min(0.999, (1 + pas) / (10 + pas)))
        cumul.append(torch.stack([m.sum() / nb, mv.sum() / nb, t.mean(), tv.mean()]).detach())
        if pas % 200 == 0:
            c = [round(float(u), 3) for u in torch.stack(cumul).mean(0)]
            ligne = {"pas": pas, "mesure": c[0], "sans_exemple": c[1], "relief": c[2], "relief_sans": c[3], "min": round((time.time() - debut) / 60, 1)}
            print(json.dumps(ligne), flush=True)
            journal.write(json.dumps(ligne) + "\n"), journal.flush()
            cumul = []
        if pas % 1000 == 0:
            torch.save({"config": res.config, "ema": ema.state_dict(), "pas": pas}, a.sortie / "dernier.pt")
    torch.save({"config": res.config, "ema": ema.state_dict(), "pas": pas}, a.sortie / "dernier.pt")

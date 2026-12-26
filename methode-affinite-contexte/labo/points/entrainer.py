"""Entraîne la méthode à points sur le simulateur : python -m labo.points.entrainer <sortie> --minutes 90 --banque <dossier>. Reprend son état."""

import argparse
import copy
import json
import math
import os
import random
import time
from pathlib import Path

import torch

from labo.apprendre import Simulees
from labo.points.reseau import ReseauPoints, perte, points_de

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--minutes", type=float, default=90)
    p.add_argument("--graine", type=int, default=1)
    p.add_argument("--lot", type=int, default=12)
    p.add_argument("--points", type=int, default=2048)
    p.add_argument("--mesures", type=int, default=64)
    p.add_argument("--lr", type=float, default=4e-4)
    p.add_argument("--couches", type=int, default=6)
    p.add_argument("--banque", type=Path)
    p.add_argument("--reserve", type=int, default=200)
    a = p.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    a.sortie.mkdir(parents=True, exist_ok=True)
    etat = a.sortie / "etat.pt"
    avant = torch.load(etat, map_location=dev, weights_only=False) if etat.exists() else None
    deja = avant["minutes"] if avant else 0.0
    alea, g = random.Random(a.graine + int(1000 * deja)), torch.Generator(dev).manual_seed(a.graine + int(1000 * deja))
    torch.manual_seed(a.graine)
    debut = time.time() - 60 * deja
    src = Simulees(alea, dev, a.banque, 0.6, a.reserve, a.graine, 0.7, 0.25)
    res = ReseauPoints(couches=a.couches).to(dev)
    ema = copy.deepcopy(res).eval()
    opt = torch.optim.AdamW([{"params": [q for q in res.parameters() if q.ndim > 1], "weight_decay": 0.05},
                             {"params": [q for q in res.parameters() if q.ndim <= 1], "weight_decay": 0.0}], lr=a.lr, betas=(0.9, 0.98))
    pas = 0
    if avant:
        res.load_state_dict(avant["reseau"]), ema.load_state_dict(avant["ema"]), opt.load_state_dict(avant["opt"])
        pas = avant["pas"]
    journal = open(a.sortie / "journal.jsonl", "a", encoding="utf-8")

    def sauver(fait):
        commun = {"config": res.config, "ema": ema.state_dict(), "pas": pas, "minutes": fait}
        torch.save(commun, a.sortie / "dernier.pt")
        torch.save({**commun, "reseau": res.state_dict(), "opt": opt.state_dict()}, a.sortie / "etat.tmp")
        os.replace(a.sortie / "etat.tmp", etat)

    cumul, garde, t0, derniere, pas0 = [], [], time.time(), time.time(), pas
    while (av := (time.time() - debut) / 60 / a.minutes) < 1:
        for x in opt.param_groups:
            x["lr"] = a.lr * min(1, pas / 500) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * av)))
        lots, es = [], []
        while len(lots) < a.lot:  # la moitié du lot revient d'un pas récent, avec d'autres points et d'autres mesures
            if len(garde) >= 48 and len(lots) >= a.lot // 2:
                lot, e = garde[alea.randrange(len(garde))]
            else:
                lot, e = src.lot(dev)
                garde.append((lot, e))
                garde[:] = garde[-64:]
            if len(lot.grille) < a.points:
                continue
            x, _, ei = points_de(lot, a.points, a.mesures, g, e)
            Q = torch.linalg.qr(torch.randn(3, 3, generator=g, device=dev))[0]
            x["P"] = x["P"] @ Q
            x["stat"][:, -10:-7], x["stat"][:, -7:-4] = x["stat"][:, -10:-7] @ Q, x["P"]
            if (ei >= 0).any():
                lots.append(x), es.append(ei)
        with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            s = res(lots)
        q = perte(s, es)
        opt.zero_grad(set_to_none=True)
        q.backward()
        if torch.isfinite(torch.nn.utils.clip_grad_norm_(res.parameters(), 1.0)):
            opt.step()
        pas += 1
        with torch.no_grad():
            d = min(0.999, (1 + pas) / (10 + pas))
            for x, y in zip(ema.parameters(), res.parameters()):
                x.lerp_(y, 1 - d)
        cumul.append(q.detach())
        if pas % 100 == 0:
            ligne = {"pas": pas, "perte": round(float(torch.stack(cumul).mean()), 4), "s_par_pas": round((time.time() - t0) / (pas - pas0), 3),
                     "min": round((time.time() - debut) / 60, 1)}
            print(json.dumps(ligne), flush=True)
            journal.write(json.dumps(ligne) + "\n"), journal.flush()
            cumul = []
        if time.time() - derniere > 300:
            derniere = time.time()
            sauver(av * a.minutes)
    sauver(a.minutes)

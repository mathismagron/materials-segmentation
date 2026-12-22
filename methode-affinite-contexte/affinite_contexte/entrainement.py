"""Entraînement sur scènes simulées à la volée. Aucune image, aucune scène du banc ni de MARTINE n'est lue."""

import argparse
import copy
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch

from .modele import Reseau, perte, rasteriser, transformer
from .partition import partitionner, plongements
from .simulateur import creer_decor, habiller

VUES = ([1, 2, 4, 8], [0.28, 0.1, 0.17, 0.45])


def scene(decor, graine, alea):
    """Habille un décor. Réessaie une fois quand un seul matériau reste visible, pour garder des scènes utiles."""
    v = alea.choices(*VUES)[0]
    for essai in range(3):
        lot, _, e = habiller(decor, graine + 7919 * essai, v)
        compte = torch.bincount(e)
        if (compte > 0).sum() > 1 or alea.random() < 0.45:
            break
    r = rasteriser(lot)
    carte = torch.full(r.masque.shape, -1, dtype=torch.long, device=e.device)
    rare = compte[e] < 6  # traces invisibles : ni apprises, ni comptées
    e = torch.where(rare, -1, e)
    carte[lot.grille // lot.W, lot.grille % lot.W] = e
    return r, carte


def tourner(r, carte, k, perm):
    r = transformer(r, k, perm)
    if k & 1:
        carte = carte.flip(-1)
    if k & 2:
        carte = carte.flip(-2)
    if k & 4:
        carte = carte.T
    return r, carte


@torch.no_grad()
def evaluer(reseau, validation, essais=2):
    from donnees.evaluation import ari

    reseau.eval()
    lignes = []
    for v, r, carte in validation:
        zs = plongements(reseau, r, essais)
        p, _ = partitionner(zs, reseau.biais.detach(), r.masque)
        t = carte[r.masque > 0].cpu().numpy()
        k = t >= 0
        lignes.append((v, ari(p[k], t[k]), len(np.unique(p)), len(np.unique(t[k]))))
    reseau.train()
    bilan = {}
    for v in sorted({l[0] for l in lignes}):
        x = [l for l in lignes if l[0] == v]
        multi = [l for l in x if l[3] > 1]
        bilan[f"ari_v{v}"] = round(float(np.mean([l[1] for l in multi])), 3)
        bilan[f"k_exact_v{v}"] = round(float(np.mean([l[2] == l[3] for l in x])), 3)
        bilan[f"homogene_v{v}"] = round(float(np.mean([l[2] == 1 for l in x if l[3] == 1] or [1])), 3)
    return bilan


def entrainer(sortie, minutes=20.0, lot=8, taille=176, lr=4e-4, graine=1, reserve=300, depart=None, appareil=None,
              eval_toutes=5.0, config=None, n_val=60):
    dev = appareil or ("cuda" if torch.cuda.is_available() else "cpu")
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    debut = time.time()
    alea = random.Random(graine)
    torch.manual_seed(graine)
    reseau = Reseau(**(config or {})).to(dev)
    if depart:
        etat = torch.load(depart, map_location=dev, weights_only=False)
        reseau = Reseau(**etat["config"]).to(dev)
        reseau.load_state_dict(etat["ema"])
    journal = open(sortie / "journal.jsonl", "a", encoding="utf-8")

    def noter(**k):
        k["min"] = round((time.time() - debut) / 60, 2)
        print(json.dumps(k), flush=True)
        journal.write(json.dumps(k) + "\n")
        journal.flush()

    g_val, base = 10**6, 2 * 10**6 + graine * 10**5
    validation = []
    for i in range(n_val):
        r, carte = None, None
        v = (1, 8)[i % 2]
        lot_, _, e = habiller(creer_decor(g_val + i, dev, taille), g_val + i, v)
        r = rasteriser(lot_)
        carte = torch.full(r.masque.shape, -1, dtype=torch.long, device=dev)
        c = torch.bincount(e)
        carte[lot_.grille // lot_.W, lot_.grille % lot_.W] = torch.where(c[e] < 6, -1, e)
        validation.append((v, r, carte))
    decors = [creer_decor(base + i, dev, taille) for i in range(reserve)]
    suivant = base + reserve
    if not depart:
        x = torch.cat([r.x[:, r.masque > 0][:, ::7] for _, r, _ in validation], 1)
        reseau.moyenne.copy_(x.mean(1))
        reseau.ecart.copy_(x.std(1).clamp_min(0.05))
    noter(etape="prêt", parametres=sum(p.numel() for p in reseau.parameters()), decors=len(decors))
    ema = copy.deepcopy(reseau).eval()
    decroit = [p for n, p in reseau.named_parameters() if p.ndim > 1]
    libre = [p for n, p in reseau.named_parameters() if p.ndim <= 1]
    opt = torch.optim.AdamW([{"params": decroit, "weight_decay": 0.05}, {"params": libre, "weight_decay": 0}], lr=lr,
                            betas=(0.9, 0.98))
    g = torch.Generator(dev).manual_seed(graine)
    pas, t0, derniere, cumul = 0, time.time(), time.time(), []
    while True:
        avance = (time.time() - debut) / 60 / minutes
        if avance >= 1:
            break
        chauffe = min(1.0, pas / 300)
        taux = lr * chauffe * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * avance)))
        for x in opt.param_groups:
            x["lr"] = taux
        rasters, cartes = [], []
        while len(rasters) < lot:
            r, c = scene(alea.choice(decors), alea.randrange(2**31), alea)
            r, c = tourner(r, c, alea.randrange(8), alea.sample(range(3), 3))
            rasters.append(r)
            cartes.append(c)
        with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            s = reseau(rasters)
        p = perte(s, cartes, reseau, g)
        opt.zero_grad(set_to_none=True)
        p.backward()
        norme = torch.nn.utils.clip_grad_norm_(reseau.parameters(), 1.0)
        if torch.isfinite(norme):
            opt.step()
        pas += 1
        with torch.no_grad():
            d = min(0.999, (1 + pas) / (10 + pas))
            for a, b in zip(ema.parameters(), reseau.parameters()):
                a.lerp_(b, 1 - d)
        cumul.append(p.detach())
        if pas % 2 == 0:  # renouvelle la réserve de décors en continu
            decors[alea.randrange(len(decors))] = creer_decor(suivant, dev, taille)
            suivant += 1
        if pas % 100 == 0:
            noter(pas=pas, perte=round(float(torch.stack(cumul).mean()), 4), lr=round(taux, 6),
                  s_par_pas=round((time.time() - t0) / pas, 3))
            cumul = []
        if (time.time() - derniere) / 60 > eval_toutes:
            derniere = time.time()
            noter(pas=pas, **evaluer(ema, validation))
            torch.save({"config": ema.config, "ema": ema.state_dict(), "pas": pas}, sortie / "dernier.pt")
    bilan = evaluer(ema, validation, 4)
    noter(pas=pas, fin=True, **bilan)
    torch.save({"config": ema.config, "ema": ema.state_dict(), "pas": pas, "bilan": bilan}, sortie / "dernier.pt")
    return bilan


def charger_reseau(chemin, appareil="cpu"):
    etat = torch.load(chemin, map_location=appareil, weights_only=False)
    reseau = Reseau(**etat["config"]).to(appareil).eval()
    reseau.load_state_dict(etat["ema"])
    return reseau


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--minutes", type=float, default=20)
    p.add_argument("--lot", type=int, default=8)
    p.add_argument("--taille", type=int, default=176)
    p.add_argument("--lr", type=float, default=4e-4)
    p.add_argument("--graine", type=int, default=1)
    p.add_argument("--reserve", type=int, default=300)
    p.add_argument("--depart", type=Path)
    entrainer(**vars(p.parse_args()))

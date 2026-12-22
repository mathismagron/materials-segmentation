"""Entraînement sur scènes simulées à la volée. Aucune image, aucune scène du banc ni de MARTINE n'est lue."""

import argparse
import copy
import json
import math
import random
import time
from collections import deque
from pathlib import Path

import numpy as np
import torch

from .modele import CELLULES_MIN, Reseau, perte, rasteriser, transformer
from .partition import affinites, partitionner, plongements
from .simulateur import creer_decor, habiller

VUES = ([1, 2, 4, 8], [0.25, 0.1, 0.15, 0.5])


class Chrono:
    """Temps passé par étape, mesuré sur les premiers pas seulement."""

    def __init__(self, dev):
        self.dev, self.t, self.total = dev, None, {}

    def __call__(self, nom=None):
        if self.dev == "cuda":
            torch.cuda.synchronize()
        t = time.time()
        if nom:
            self.total[nom] = round(self.total.get(nom, 0) + t - self.t, 3)
        self.t = t


def scene(decor, graine, alea, chrono=lambda nom=None: None):
    """Habille un décor. Réessaie quand un seul matériau reste visible, pour garder des scènes utiles."""
    chrono()
    v = alea.choices(*VUES)[0]
    for essai in range(3):
        lot, _, e = habiller(decor, graine + 7919 * essai, v)
        compte = torch.bincount(e)
        if (compte > 0).sum() > 1 or alea.random() < 0.45:
            break
    chrono("habiller")
    r = rasteriser(lot)
    chrono("descripteurs")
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


def scenes_de_controle(depart, n, dev, taille):
    """Scènes simulées fixes, une vue et huit vues en alternance, jamais vues à l'entraînement."""
    liste = []
    for i in range(n):
        v = (1, 8)[i % 2]
        lot, _, e = habiller(creer_decor(depart + i, dev, taille), depart + i, v)
        r = rasteriser(lot)
        carte = torch.full(r.masque.shape, -1, dtype=torch.long, device=dev)
        carte[lot.grille // lot.W, lot.grille % lot.W] = torch.where(torch.bincount(e)[e] < CELLULES_MIN, -1, e)
        liste.append((v, r, carte))
    return liste


DECALAGES = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)


@torch.no_grad()
def evaluer(reseau, controle, essais=2, decalages=(0.0,)):
    """Scores moyens sur les scènes de contrôle, pour chaque décalage des log-cotes."""
    from donnees.evaluation import ari, miou_symetrique

    reseau.eval()
    lignes = []
    for v, r, carte in controle:
        zs = plongements(reseau, r, essais)
        pret = affinites(zs)
        t = carte[r.masque > 0].cpu().numpy()
        g = t >= 0
        kt = len(np.unique(t[g]))
        for w in decalages:
            p, _ = partitionner(zs, r.masque, w, pret)
            lignes.append((w, v, ari(p[g], t[g]), miou_symetrique(p[g], t[g]), len(np.unique(p)), kt))
    bilans = {}
    for w in decalages:
        b = {}
        for v in sorted({l[1] for l in lignes}):
            x = [l for l in lignes if l[0] == w and l[1] == v]
            multi, un = [l for l in x if l[5] > 1], [l for l in x if l[5] == 1]
            b.update({f"ari_v{v}": np.mean([l[2] for l in multi]), f"msym_v{v}": np.mean([l[3] for l in multi]),
                      f"k_exact_v{v}": np.mean([l[4] == l[5] for l in x]),
                      f"homogene_v{v}": np.mean([l[4] == 1 for l in un]) if un else 1.0})
        bilans[w] = {k: round(float(x), 3) for k, x in b.items()}
    return bilans


def regler(reseau, dev, taille, noter, n=160):
    """Choisit en simulation le décalage des log-cotes : somme de l'ARI, du mSym et du taux de K exact."""
    bilans = evaluer(reseau, scenes_de_controle(4 * 10**6, n, dev, taille), 4, DECALAGES)
    note = {w: sum(x for k, x in b.items() if not k.startswith("homogene")) for w, b in bilans.items()}
    for w, b in bilans.items():
        noter(reglage=w, note=round(note[w], 3), **b)
    return max(note, key=note.get)


def reprendre(reseau, poids):
    """Charge des poids en gardant à zéro l'effet des canaux d'entrée ajoutés en tête depuis. Rend leur nombre."""
    n = len(reseau.moyenne) - len(poids["moyenne"])
    poids = {k: v for k, v in poids.items() if k in reseau.state_dict()}
    if n:
        w = poids["entree.weight"]
        poids["entree.weight"] = torch.cat([w.new_zeros(w.shape[0], n, 1, 1), w], 1)
        for k, v in (("moyenne", 0.0), ("ecart", 1.0)):
            poids[k] = torch.cat([poids[k].new_full((n,), v), poids[k]])
    reseau.load_state_dict(poids)
    return n


def entrainer(sortie, minutes=20.0, lot=8, taille=176, lr=4e-4, graine=1, reserve=300, depart=None, appareil=None,
              eval_toutes=5.0, config=None, n_val=60, n_regle=160, deja=0.0, rejeu=0, regions=0.0):
    """`rejeu` : scènes récentes revues à chaque pas, sous une autre symétrie. Une scène revue coûte moitié moins."""
    dev = appareil or ("cuda" if torch.cuda.is_available() else "cpu")
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    debut = time.time() - 60 * deja  # minutes déjà faites avant une interruption
    alea = random.Random(graine + int(1000 * deja))
    torch.manual_seed(graine)
    reseau = Reseau(**(config or {})).to(dev)
    if depart:
        etat = torch.load(depart, map_location=dev, weights_only=False)
        reseau = Reseau(**etat["config"]).to(dev)
        nouveaux = reprendre(reseau, etat["ema"])
    journal = open(sortie / "journal.jsonl", "a", encoding="utf-8")

    def noter(**k):
        k["min"] = round((time.time() - debut) / 60, 2)
        print(json.dumps(k), flush=True)
        journal.write(json.dumps(k) + "\n")
        journal.flush()

    base = 2 * 10**6 + graine * 10**5
    validation = scenes_de_controle(10**6, n_val, dev, taille)
    decors = [creer_decor(base + i, dev, taille) for i in range(reserve)]
    suivant = base + reserve
    x = torch.cat([r.x[:, r.masque > 0][:, ::7] for _, r, _ in validation], 1)
    n = nouveaux if depart else len(x)
    reseau.moyenne[:n] = x[:n].mean(1)
    reseau.ecart[:n] = x[:n].std(1).clamp_min(0.05)
    noter(etape="prêt", parametres=sum(p.numel() for p in reseau.parameters()), decors=len(decors))
    ema = copy.deepcopy(reseau).eval()
    decroit = [p for n, p in reseau.named_parameters() if p.ndim > 1]
    libre = [p for n, p in reseau.named_parameters() if p.ndim <= 1]
    opt = torch.optim.AdamW([{"params": decroit, "weight_decay": 0.05}, {"params": libre, "weight_decay": 0}], lr=lr,
                            betas=(0.9, 0.98))
    g = torch.Generator(dev).manual_seed(graine)
    pas, t0, derniere, cumul = 0, time.time(), time.time(), []
    recentes = deque(maxlen=32 * max(rejeu, 1))
    chrono = Chrono(dev)
    muet = lambda nom=None: None
    while True:
        avance = (time.time() - debut) / 60 / minutes
        if avance >= 1:
            break
        chauffe = min(1.0, pas / 300)
        taux = lr * chauffe * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * avance)))
        for x in opt.param_groups:
            x["lr"] = taux
        tic = chrono if pas < 40 else muet
        neuves = [scene(alea.choice(decors), alea.randrange(2**31), alea, tic) for _ in range(lot)]
        vues = neuves + (alea.sample(recentes, rejeu) if len(recentes) >= 4 * rejeu else [])
        if rejeu:
            recentes.extend(neuves)
        rasters, cartes = zip(*[tourner(r, c, alea.randrange(8), alea.sample(range(3), 3)) for r, c in vues])
        tic()
        with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            s = reseau(rasters)
        p = perte(s, cartes, reseau, g, regions=regions)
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
        tic("reseau")
        if pas % 3 == 0:  # renouvelle la réserve de décors en continu
            decors[alea.randrange(len(decors))] = creer_decor(suivant, dev, taille)
            suivant += 1
        tic("decor")
        if pas == 40:
            noter(chrono=chrono.total)
        if pas % 100 == 0:
            noter(pas=pas, perte=round(float(torch.stack(cumul).mean()), 4), lr=round(taux, 6),
                  s_par_pas=round((time.time() - t0) / pas, 3))
            cumul = []
        if (time.time() - derniere) / 60 > eval_toutes:
            derniere = time.time()
            torch.save({"config": ema.config, "ema": ema.state_dict(), "pas": pas,
                        "minutes": (time.time() - debut) / 60}, sortie / "dernier.pt")
            noter(pas=pas, **evaluer(ema, validation)[0.0])
    del decors, validation, opt
    decalage = regler(ema, dev, taille, noter, n_regle)
    noter(pas=pas, fin=True, decalage=decalage)
    torch.save({"config": ema.config, "ema": ema.state_dict(), "pas": pas, "decalage": decalage,
                "minutes": minutes}, sortie / "dernier.pt")
    return decalage


class Ensemble(list):
    """Un ou plusieurs réseaux dont on moyenne les log-cotes, avec leurs réglages communs."""

    regle, decalage = "brut", 0.0


def charger_reseau(chemin, appareil="cpu"):
    """Lit un fichier de poids : un seul réseau, ou plusieurs sous la clé `membres`."""
    etat = torch.load(chemin, map_location=appareil, weights_only=False)
    ensemble = Ensemble()
    for m in etat.get("membres", [etat]):
        reseau = Reseau(**m["config"]).to(appareil).eval()
        reprendre(reseau, m["ema"])
        ensemble.append(reseau)
    ensemble.decalage, ensemble.regle = etat.get("decalage", 0.0), etat.get("regle", "brut")
    return ensemble


def reunir(chemins, sortie):
    """Écrit un seul fichier avec les poids de plusieurs entraînements."""
    lus = [torch.load(c, map_location="cpu", weights_only=False) for c in chemins]
    torch.save({"membres": [{k: e[k] for k in ("config", "ema", "pas")} for e in lus], "regle": "brut"}, sortie)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--minutes", type=float, default=20)
    p.add_argument("--lot", type=int, default=8)
    p.add_argument("--taille", type=int, default=176)
    p.add_argument("--lr", type=float, default=4e-4)
    p.add_argument("--graine", type=int, default=1)
    p.add_argument("--reserve", type=int, default=300)
    p.add_argument("--rejeu", type=int, default=0, help="scènes récentes revues à chaque pas")
    p.add_argument("--regions", type=float, default=0.0, help="poids de la perte sur les log-cotes entre régions")
    p.add_argument("--depart", type=Path, help="poids d'un entraînement précédent, à prolonger")
    entrainer(**vars(p.parse_args()))

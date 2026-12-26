"""Entraînement sur scènes simulées à la volée. Aucune image, aucune scène du banc ni de MARTINE n'est lue."""

import argparse
import copy
import hashlib
import json
import math
import os
import random
import time
from collections import deque
from pathlib import Path

import numpy as np
import torch
import torch.distributed as dist

from .maillages import Banque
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


def scene(decor, graine, alea, chrono=lambda nom=None: None, photo=0.0, p_recolore=0.5):
    """Habille un décor. Réessaie quand un seul matériau reste visible, pour garder des scènes utiles.

    `photo` : part des scènes qui reçoivent les défauts d'une vraie prise de vue (E022).
    """
    chrono()
    v = alea.choices(*VUES)[0]
    avec = photo > 0 and alea.random() < photo
    for essai in range(3):
        lot, _, e = habiller(decor, graine + 7919 * essai, v, photo=avec, p_recolore=p_recolore)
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


def scenes_de_controle(depart, n, dev, taille, vues=(1, 8), fond=None, **loi):
    """Scènes simulées fixes, une vue et huit vues en alternance, jamais vues à l'entraînement.

    `fond` : banque de décors à part (`Banque(..., controle=True)`). `loi` : options de `habiller`.
    """
    liste = []
    for i in range(n):
        v = vues[i % len(vues)]
        decor = creer_decor(depart + i, dev, taille) if fond is None else fond.tirer(random.Random(depart + i))
        lot, _, e = habiller(decor, depart + i, v, **loi)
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


@torch.no_grad()
def perte_moyenne(reseau, scenes, dev):
    g = torch.Generator(dev).manual_seed(0)
    return round(float(np.mean([float(perte(reseau([r]), [carte], reseau, g)) for _, r, carte in scenes])), 3)


@torch.no_grad()
def mesurer(reseaux, dev, banque=None, n=40, taille=176, essais=2, decalages=(0.0, 0.5, 1.0, 1.5)):
    """Perte et scores de plusieurs réseaux sur les mêmes scènes de trois lois : l'ancienne, avec défauts de photo, et vrais
    maillages. Huit vues, 40 scènes par loi : assez pour classer deux réseaux, pas pour un écart de 0,01."""
    lois = {"ancienne": {}, "photo": dict(photo=True, p_recolore=0.0)}
    if banque:
        lois["maillages"] = dict(photo=True, p_recolore=0.0, fond=Banque(banque, dev, f"R{taille}", controle=True))
    sortie = {}
    for loi, options in lois.items():
        scenes = scenes_de_controle(7 * 10**6, n, dev, taille, (8,), **options)
        for nom, reseau in reseaux.items():
            b = evaluer(reseau, scenes, essais, decalages)
            sortie[f"{loi}/{nom}"] = {"perte": perte_moyenne(reseau, scenes, dev), **{str(w): b[w] for w in decalages}}
    return sortie


def regler(reseau, dev, taille, noter, n=160):
    """Choisit en simulation le décalage des log-cotes : somme de l'ARI, du mSym et du taux de K exact."""
    bilans = evaluer(reseau, scenes_de_controle(4 * 10**6, n, dev, taille), 4, DECALAGES)
    # Une moyenne sans aucune scène vaut NaN : elle ne compte pas, au lieu d'effacer les autres
    note = {w: sum(x for k, x in b.items() if not k.startswith("homogene") and x == x) for w, b in bilans.items()}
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
              eval_toutes=5.0, config=None, n_val=60, n_regle=160, rejeu=0, regions=0.0, arret=None, photo=0.0,
              p_recolore=0.5, banque=None, part_banque=0.5, grande=0, part_grande=0.0, lot_grand=2,
              part_fine=0.0, partition=0.0):
    """Entraîne pendant `minutes` au total, en une ou plusieurs tâches : relancée, la même commande reprend son état.

    `rejeu` : scènes récentes revues à chaque pas, sous une autre symétrie. Une scène revue coûte moitié moins.
    `arret` : minutes de calcul au plus pour cette tâche. Rend le décalage réglé, ou None s'il reste à faire.
    `photo`, `p_recolore` : voir `scene`. `banque` : dossier de décors tirés de vrais maillages (`maillages.py`), pris dans
    une part `part_banque` des scènes. `grande` : côté d'une grille plus fine, lue dans une part `part_grande` des pas, avec
    `lot_grand` scènes. `part_fine` : part des scènes vues à 3 ou 4 pixels de relief par côté de cellule.
    `partition` : poids de la perte structurée sur la partition (E028).
    Lancé par `torchrun`, chaque GPU tire ses propres scènes et les gradients sont moyennés.
    """
    rang, monde = int(os.environ.get("RANK", 0)), int(os.environ.get("WORLD_SIZE", 1))
    dev = appareil or ("cuda" if torch.cuda.is_available() else "cpu")
    if monde > 1:
        if dev == "cuda":
            torch.cuda.set_device(int(os.environ["LOCAL_RANK"]))
        dist.init_process_group("nccl" if dev == "cuda" else "gloo")
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    etat = sortie / "etat.pt"
    avant = torch.load(etat, map_location=dev, weights_only=False) if etat.exists() else None
    deja = avant["minutes"] if avant else 0.0
    if deja >= minutes and "decalage" in avant:
        return avant["decalage"]
    lance = time.time()
    debut = lance - 60 * deja  # minutes déjà faites par les tâches précédentes
    alea = random.Random(graine + int(1000 * deja) + 7717 * rang)
    torch.manual_seed(graine)
    reseau = Reseau(**(avant["config"] if avant else config or {})).to(dev)
    if avant:
        reseau.load_state_dict(avant["reseau"])
    elif depart:
        lu = torch.load(depart, map_location=dev, weights_only=False)
        reseau = Reseau(**lu["config"]).to(dev)
        nouveaux = reprendre(reseau, lu["ema"])
    journal = open(sortie / "journal.jsonl", "a", encoding="utf-8") if rang == 0 else None

    def noter(**k):
        if rang:
            return
        k["min"] = round((time.time() - debut) / 60, 2)
        print(json.dumps(k), flush=True)
        journal.write(json.dumps(k) + "\n")
        journal.flush()

    base = 2 * 10**6 + graine * 10**5 + rang * 10**7 + int(1000 * deja)
    controle = dict(fond=Banque(banque, dev, f"R{taille}", controle=True), photo=True, p_recolore=0.0) if banque else {}
    validation = scenes_de_controle(10**6, n_val, dev, taille, **controle)
    decors = [creer_decor(base + i, dev, taille) for i in range(reserve)]
    suivant = base + reserve
    x = torch.cat([r.x[:, r.masque > 0][:, ::7] for _, r, _ in validation], 1)
    n = 0 if avant else nouveaux if depart else len(x)
    reseau.moyenne[:n] = x[:n].mean(1)
    reseau.ecart[:n] = x[:n].std(1).clamp_min(0.05)
    noter(etape="prêt", parametres=sum(p.numel() for p in reseau.parameters()), decors=len(decors))
    fonds = {R: Banque(banque, dev, f"R{R}") for R in {taille, *([grande] if part_grande else [])}} if banque else {}
    if banque and part_fine:
        fonds["fin"] = Banque(banque, dev, f"R{taille}q4")
    fins = [creer_decor(base + 6 * 10**6 + i, dev, taille, q_fixe=3 + i % 2) for i in range(reserve // 4)] if part_fine else []
    grands = [creer_decor(base + 5 * 10**6 + i, dev, grande) for i in range(reserve // 6)] if part_grande else []
    ema = copy.deepcopy(reseau).eval()
    decroit = [p for n, p in reseau.named_parameters() if p.ndim > 1]
    libre = [p for n, p in reseau.named_parameters() if p.ndim <= 1]
    opt = torch.optim.AdamW([{"params": decroit, "weight_decay": 0.05}, {"params": libre, "weight_decay": 0}], lr=lr,
                            betas=(0.9, 0.98))
    g = torch.Generator(dev).manual_seed(graine + rang)
    pas = 0
    if avant:
        ema.load_state_dict(avant["ema"])
        opt.load_state_dict(avant["opt"])
        pas = avant["pas"]
    pas0, t0, derniere, cumul = pas, time.time(), time.time(), []
    recentes = deque(maxlen=32 * max(rejeu, 1))
    chrono = Chrono(dev)
    muet = lambda nom=None: None

    def sauver(fait, **plus):
        """Poids lissés dans `dernier.pt`, et tout ce qu'il faut pour reprendre dans `etat.pt`."""
        if rang:
            return
        commun = {"config": ema.config, "ema": ema.state_dict(), "pas": pas, "minutes": fait, **plus}
        torch.save(commun, sortie / "dernier.pt")
        torch.save({**commun, "reseau": reseau.state_dict(), "opt": opt.state_dict()}, sortie / "etat.tmp")
        os.replace(sortie / "etat.tmp", etat)

    while True:
        horloge = torch.tensor([time.time() - debut, time.time() - lance], dtype=torch.float64, device=dev) / 60
        if monde > 1:
            dist.broadcast(horloge, 0)  # tous les GPU suivent la même heure, donc s'arrêtent au même pas
        fait, ici = horloge.tolist()
        avance = fait / minutes
        if avance >= 1:
            break
        if arret and ici >= arret:
            sauver(fait)
            noter(pas=pas, a_suivre=True)
            return None
        chauffe = min(1.0, pas / 300)
        taux = lr * chauffe * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * avance)))
        for x in opt.param_groups:
            x["lr"] = taux
        tic = chrono if pas - pas0 < 40 else muet
        fin = part_grande > 0 and alea.random() < part_grande

        def decor_au_hasard():
            dense = not fin and alea.random() < part_fine
            fond = fonds.get("fin" if dense else grande if fin else taille)
            if fond and alea.random() < part_banque:
                return fond.tirer(alea)
            return alea.choice(fins if dense else grands if fin else decors)

        neuves = [scene(decor_au_hasard(), alea.randrange(2**31), alea, tic, photo, p_recolore)
                  for _ in range(lot_grand if fin else lot)]
        vues = neuves + (alea.sample(recentes, rejeu) if not fin and len(recentes) >= 4 * rejeu else [])
        if rejeu and not fin:
            recentes.extend(neuves)
        rasters, cartes = zip(*[tourner(r, c, alea.randrange(8), alea.sample(range(3), 3)) for r, c in vues])
        tic()
        with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            s = reseau(rasters)
        p = perte(s, cartes, reseau, g, regions=regions, partition=partition)
        opt.zero_grad(set_to_none=True)
        p.backward()
        if monde > 1:
            grads = [q.grad for q in reseau.parameters()]
            plat = torch.cat([q.flatten() for q in grads])
            dist.all_reduce(plat)
            for q, x in zip(grads, plat.div_(monde).split([q.numel() for q in grads])):
                q.copy_(x.view_as(q))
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
            if fins and pas % 9 == 0:
                fins[alea.randrange(len(fins))] = creer_decor(suivant + 6 * 10**6, dev, taille, q_fixe=3 + suivant % 2)
            if grands and pas % 12 == 0:
                grands[alea.randrange(len(grands))] = creer_decor(suivant + 5 * 10**6, dev, grande)
        tic("decor")
        if pas - pas0 == 40:
            noter(chrono=chrono.total)
        if pas % 100 == 0:
            noter(pas=pas, perte=round(float(torch.stack(cumul).mean()), 4), lr=round(taux, 6),
                  s_par_pas=round((time.time() - t0) / (pas - pas0), 3))
            cumul = []
        if (time.time() - derniere) / 60 > eval_toutes:
            derniere = time.time()
            sauver(fait)
            if rang == 0:
                noter(pas=pas, perte_controle=perte_moyenne(ema, validation, dev), **evaluer(ema, validation, 2, (1.0,))[1.0])
    sauver(minutes)  # une coupure pendant le réglage ne perd rien : la relance ne refait que lui
    del decors, validation, recentes
    if rang:
        return None
    decalage = regler(ema, dev, taille, noter, n_regle)
    noter(pas=pas, fin=True, decalage=decalage)
    sauver(minutes, decalage=decalage)
    return decalage


class Ensemble(list):
    """Un ou plusieurs réseaux dont on moyenne les log-cotes, avec leurs réglages communs."""

    regle, decalage = "brut", 0.0
    cote = None  # plus grand côté de grille lu, en cellules. Au-delà, elles sont regroupées par blocs (E020)
    decision = "ancienne"  # ou "deux_temps" (E029, E030). L'ancienne garde le rattachement par moyenne des versions publiées
    aretes = False  # option d'E018, non retenue : les cellules d'arête ne servent pas d'appui


def empreinte(chemin):
    """Empreinte des poids seuls : elle ne change pas quand on recale le décalage."""
    etat, h = torch.load(chemin, map_location="cpu", weights_only=False), hashlib.sha256()
    for m in etat.get("membres", [etat]):
        for k in sorted(m["ema"]):
            h.update(k.encode() + m["ema"][k].float().numpy().tobytes())
    return h.hexdigest()[:12]


def charger_reseau(chemin, appareil="cpu"):
    """Lit un fichier de poids : un seul réseau, ou plusieurs sous la clé `membres`."""
    etat = torch.load(chemin, map_location=appareil, weights_only=False)
    ensemble = Ensemble()
    for m in etat.get("membres", [etat]):
        reseau = Reseau(**m["config"]).to(appareil).eval()
        reprendre(reseau, m["ema"])
        ensemble.append(reseau)
    ensemble.decalage, ensemble.regle = etat.get("decalage", 0.0), etat.get("regle", "brut")
    ensemble.aretes, ensemble.cote = etat.get("aretes", False), etat.get("cote")
    ensemble.decision = etat.get("decision", "ancienne")
    return ensemble


def options_partition(ensemble):
    return {"deux_temps": ensemble.decision == "deux_temps", "moyenne": ensemble.decision == "ancienne"}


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
    p.add_argument("--partition", type=float, default=0.0, help="poids de la perte structurée sur la partition")
    p.add_argument("--n_val", type=int, default=60)
    p.add_argument("--eval_toutes", type=float, default=5.0, help="minutes entre deux sauvegardes")
    p.add_argument("--arret", type=float, help="minutes au plus pour cette tâche, l'état est gardé pour la suivante")
    p.add_argument("--photo", type=float, default=0.0, help="part des scènes avec les défauts d'une vraie prise de vue")
    p.add_argument("--p_recolore", type=float, default=0.5, help="part des scènes recolorées dans l'image")
    p.add_argument("--banque", type=Path, help="décors tirés de vrais maillages")
    p.add_argument("--part_banque", type=float, default=0.5)
    p.add_argument("--grande", type=int, default=0, help="côté d'une grille plus fine, lue dans une part des pas")
    p.add_argument("--part_grande", type=float, default=0.0)
    p.add_argument("--lot_grand", type=int, default=2)
    p.add_argument("--part_fine", type=float, default=0.0, help="part des scènes à 3 ou 4 pixels par côté de cellule")
    p.add_argument("--depart", type=Path, help="poids d'un entraînement précédent, à prolonger")
    entrainer(**vars(p.parse_args()))

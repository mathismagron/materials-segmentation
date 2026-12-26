"""Tri des mesures de `mesures2` : sur des paires de cellules, ce que chacune dit que le réseau et les 119 canaux ne disent pas.

python -m labo.trier_mesures reels <sortie> --objets martine:d8:moka_pot:0,10,20 bonn2011:d8:minotaur:0,5        (GPU, aucune vérité lue)
python -m labo.trier_mesures etiquettes <dossier des faces> <sortie>                                           (PC : lit `verite/`)
python -m labo.trier_mesures tri <scènes simulées> <réels> <étiquettes> --poids N.pt,N2.pt --sortie tri.json    (GPU)

Critère : une candidate aide si, ajoutée à la log-cote du réseau et aux |différences| de ses 122 entrées, sa |différence| baisse la perte logistique
hors échantillon (objets réels laissés de côté un par un, scènes simulées en 5 groupes), et si ses valeurs simulées recouvrent les réelles.
"""

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np
import torch

from labo.mesures2 import K, NOMS, TEINTE_PLUS

# Les trois canaux de teinte se jugent ensemble, comme un vecteur
CANDIDATES = [(n, [i]) for i, n in enumerate(NOMS) if i not in TEINTE_PLUS] + [("teinte_vecteur", list(TEINTE_PLUS))]


def reels(a):
    """Rasters des vrais objets au format des scènes tracées, sans étiquette, avec la face de chaque cellule dans un fichier à part."""
    from affinite_contexte.descripteurs import depuis_cache
    from affinite_contexte.extraction import extraire
    from affinite_contexte.garde import GARDE_VERITE
    from affinite_contexte.lecture import charger_scene, choisir_vues
    from affinite_contexte.modele import rasteriser
    from labo.mesures2 import mesures2
    from labo.trace.extraire import compacter

    a.sortie.mkdir(parents=True, exist_ok=True)
    with GARDE_VERITE, torch.no_grad():
        for spec in a.objets:
            jeu, tier, objet, poses = spec.split(":")
            assert objet != "sneakers"
            scene = charger_scene(jeu, objet, tier)
            toutes = list(scene.poses)
            for k in (int(x) for x in poses.split(",")):
                scene.poses = toutes
                vues = choisir_vues(scene, k, 8)
                scene.poses = vues
                c = extraire(scene, k, len(vues))
                lot = depuis_cache(c, None, "cuda")
                r = rasteriser(lot)
                carte = torch.full(r.masque.shape, -1, dtype=torch.long, device="cuda")
                carte[lot.grille // lot.W, lot.grille % lot.W] = torch.arange(len(lot.grille), device="cuda")
                o = carte[r.masque > 0]
                d = {**compacter(r), "plus": mesures2(lot)[o].T.half().cpu(), "P": lot.P[lot.rep][o].half().cpu(), "N": lot.Ng[lot.rep][o].half().cpu()}
                nom = f"{objet}_{k:02d}"
                torch.save(d, a.sortie / f"{nom}.pt")
                np.save(a.sortie / f"{nom}.face.npy", np.asarray(c["face"])[o.cpu().numpy()])
                print(nom, vues, len(o), "cellules", flush=True)
    assert GARDE_VERITE.verite_open_count == 0


def etiquettes(a):
    """Étiquette de matière de chaque cellule, -1 hors note (0 sans avis, 255 incertain). Se lance sur le PC, `verite/` en lecture seule."""
    import os

    racine = Path(os.environ["MATERIALS_SEG_DATA"])
    a.sortie.mkdir(parents=True, exist_ok=True)
    for f in sorted(a.faces.glob("*.face.npy")):
        nom = f.name[: -len(".face.npy")]
        objet = nom.rsplit("_", 1)[0]
        assert objet != "sneakers"
        base = next(racine / j / objet / "verite" for j in ("martine", "bonn2011") if (racine / j / objet / "verite").exists())
        matiere = np.load(base / "materiau_faces.npy")
        face = np.load(f)
        e = np.where(face >= 0, matiere[np.maximum(face, 0)], 0).astype(np.int16)
        e[(e == 0) | (e == 255)] = -1
        np.save(a.sortie / f"{nom}.e.npy", e)
        print(nom, {int(v): int(c) for v, c in zip(*np.unique(e, return_counts=True))}, flush=True)


def _paires(e, n, g):
    """Deux moitiés : au hasard parmi les cellules étiquetées, puis à matières également représentées."""
    i = torch.nonzero(e >= 0)[:, 0]
    if len(i) < 50:
        return None
    a = i[torch.randint(len(i), (2, n // 2), generator=g, device=e.device)]
    mats = e[i].unique()
    poids = torch.zeros(len(i), device=e.device)
    for m in mats:
        ici = e[i] == m
        poids[ici] = 1 / int(ici.sum())
    b = i[torch.multinomial(poids, n, replacement=True, generator=g).view(2, n // 2)]
    return torch.cat([a, b], 1)


def lire_scene(d, reseaux, essais, n_paires, g):
    """Paires d'une vue : log-cote du réseau, vrai, |différences| des 122 entrées, et les mesures en plus de chaque côté."""
    from labo.apprendre import cadres_de
    from labo.gpu import lire_cadres

    dev = "cuda"
    cs = cadres_de([d], dev)
    c = cs[0]
    m = c.r.masque > 0
    e = c.e[m]
    ij = _paires(e, n_paires, g)
    if ij is None:
        return None
    i, j = ij
    logit = 0.0
    for res in reseaux:
        niveaux = lire_cadres(res, [c], essais)
        logit = logit + sum(torch.stack([b - ((z[t, i] - z[t, j]) ** 2).sum(-1) for t, b in enumerate(biais)]).mean(0)
                            for _, _, z, biais in niveaux) / len(niveaux)
    logit = logit / len(reseaux)
    res = reseaux[0]
    x = ((c.r.x[:, m] - res.moyenne[:, None]) / res.ecart[:, None]).clamp(-6, 6)
    plus = c.plus[:, m]
    return {"logit": logit.float(), "meme": (e[i] == e[j]).float(), "dx": (x[:, i] - x[:, j]).abs().T.half(),
            "vi": plus[:K, i].T.half(), "vj": plus[:K, j].T.half(), "ki": plus[K:, i].T.half(), "kj": plus[K:, j].T.half()}, plus[:, ::7].half()


def _patient(f, essais=40):
    """La carte est partagée : une lecture qui manque de mémoire attend et recommence."""
    for k in range(essais):
        try:
            return f()
        except torch.OutOfMemoryError:
            if k == essais - 1:
                raise
            torch.cuda.empty_cache()
            time.sleep(15)


def _auc(score, different):
    """Probabilité qu'une paire de matières différentes ait une plus grande différence de mesure qu'une paire de même matière."""
    if len(score) < 100 or different.sum() in (0, len(different)):
        return float("nan")
    ordre = torch.argsort(score)
    s = score[ordre]
    _, inverse, compte = torch.unique_consecutive(s, return_inverse=True, return_counts=True)
    rang = (compte.cumsum(0) - (compte - 1) / 2.0)[inverse]
    r = torch.empty_like(rang)
    r[ordre] = rang
    n1 = different.sum()
    return float((r[different > 0].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(score) - n1)))


def logistique(X, y, w, iterations=12, l2=1e-3):
    """Newton. `X` : [N, F] sans constante. Rend les coefficients, constante en dernier."""
    X = torch.cat([X, torch.ones_like(X[:, :1])], 1)
    w = w / w.sum()
    beta = X.new_zeros(X.shape[1])
    I = torch.eye(X.shape[1], device=X.device) * l2
    I[-1, -1] = 0
    for _ in range(iterations):
        p = torch.sigmoid(X @ beta)
        grad = X.T @ (w * (p - y)) + I @ beta
        H = X.T @ (X * (w * p * (1 - p)).clamp_min(1e-9)[:, None]) + I + 1e-6 * torch.eye(X.shape[1], device=X.device)
        beta = beta - torch.linalg.solve(H.cpu().double(), grad.cpu().double()).to(X)
    return beta


def _perte(beta, X, y, w):
    z = torch.cat([X, torch.ones_like(X[:, :1])], 1) @ beta
    return float((torch.nn.functional.binary_cross_entropy_with_logits(z, y, reduction="none") * w).sum() / w.sum())


def differences(p, ecarts, idx):
    """|différence| normée d'une candidate, pesée par la plus petite confiance, et cette confiance : [N, 2]."""
    k = torch.minimum(p["ki"][:, idx].float(), p["kj"][:, idx].float())
    v = ((p["vi"][:, idx].float() - p["vj"][:, idx].float()) / ecarts[idx]).clamp(-6, 6) * k
    return torch.stack([v.norm(dim=1) if len(idx) > 1 else v[:, 0].abs(), k.mean(1)], 1)


def _empiler(paquets, cles):
    return {c: torch.cat([p[c] for p in paquets]) for c in cles}


CLES = ("logit", "meme", "dx", "vi", "vj", "ki", "kj")


def paires(a):
    """Les paires de toutes les scènes, simulées puis réelles, avec la réponse du réseau et les mesures."""
    from labo.gpu import charger

    dev = "cuda"
    reseaux = _patient(lambda: [charger(x, dev) for x in a.poids.split(",")])
    g = torch.Generator(dev).manual_seed(0)
    fichiers = sorted(a.sim.glob("9*.pt"))[: a.scenes]
    sim, val_sim, groupes = [], [], []
    for n, f in enumerate(fichiers):
        d = torch.load(f, weights_only=False)
        r = _patient(lambda: lire_scene(d, reseaux, a.essais, 1500, g))
        if r:
            sim.append(r[0]), val_sim.append(r[1]), groupes.append(n % 5)
    print(len(sim), "scènes simulées lues", flush=True)
    reel, val_reel = {}, {}
    for f in sorted(a.reels.glob("*.pt")):
        d = torch.load(f, weights_only=False)
        d["e"] = torch.as_tensor(np.load(a.etiquettes / f"{f.stem}.e.npy"))
        objet = f.stem.rsplit("_", 1)[0]
        r = _patient(lambda: lire_scene(d, reseaux, a.essais, 6000, g))
        if r:
            reel.setdefault(objet, []).append(r[0]), val_reel.setdefault(objet, []).append(r[1])
    print({k: len(v) for k, v in reel.items()}, "vues réelles lues", flush=True)

    return sim, val_sim, groupes, reel, val_reel


def tri(a):
    dev = "cuda"
    if a.cache and a.cache.exists():  # les paires et les réponses du réseau, lues une fois : changer le tri ne coûte alors que les régressions
        sim, val_sim, groupes, reel, val_reel = torch.load(a.cache, map_location=dev, weights_only=False)
    else:
        sim, val_sim, groupes, reel, val_reel = paires(a)
        if a.cache:
            torch.save((sim, val_sim, groupes, reel, val_reel), a.cache)
    objets = list(reel)
    par_objet = {o: _empiler(reel[o], CLES) for o in objets}
    par_groupe = [_empiler([p for p, q in zip(sim, groupes) if q == k], CLES) for k in range(5)]
    tout_sim = _empiler(par_groupe, CLES)
    vs = torch.cat(val_sim, 1).float()
    ecarts = torch.stack([vs[j][vs[K + j] > 0.5].std() if int((vs[K + j] > 0.5).sum()) > 10 else vs.new_tensor(1.0) for j in range(K)]).clamp_min(0.03)

    def matrice(p, idx):
        base = torch.cat([p["logit"][:, None].clamp(-20, 20), p["dx"].float()], 1)
        return base if idx is None else torch.cat([base, differences(p, ecarts, idx)], 1)

    def apprendre(listes, idx):
        """`listes` : (paquet, poids total) ; chaque paquet est équilibré entre paires de même et de différente matière."""
        X = torch.cat([matrice(p, idx) for p, _ in listes])
        y = torch.cat([p["meme"] for p, _ in listes])
        w = torch.cat([torch.full_like(p["meme"], t / len(p["meme"])) for p, t in listes])
        return logistique(X, y, w)

    def erreur(beta, p, idx):
        return _perte(beta, matrice(p, idx), p["meme"], torch.ones_like(p["meme"]))

    def plis(idx):
        sortie = {}
        for o in objets:  # réel : l'objet noté est laissé de côté, la simulation et les autres objets s'apprennent à poids égaux
            autres = [q for q in objets if q != o]
            beta = apprendre([(tout_sim, 1.0)] + [(par_objet[q], 1.0 / len(autres)) for q in autres], idx)
            sortie[o] = erreur(beta, par_objet[o], idx)
            sortie[f"{o}/vues"] = [erreur(beta, p, idx) for p in reel[o]]
        s = []
        for k in range(5):
            beta = apprendre([(par_groupe[j], 1.0) for j in range(5) if j != k], idx)
            s.append(erreur(beta, par_groupe[k], idx) * len(par_groupe[k]["meme"]))
        sortie["sim"] = sum(s) / len(tout_sim["meme"])
        return sortie

    reference = plis(None)
    print("perte de base", {k: round(v, 4) for k, v in reference.items() if "/" not in k}, flush=True)

    def mauvaises(p):  # paires que le réseau classe mal
        return (p["logit"] > 0) != (p["meme"] > 0)

    quantiles = torch.linspace(0.1, 0.9, 9, device=dev)
    vr = {o: torch.cat(val_reel[o], 1).float() for o in objets}
    resultat = {}
    for nom, idx in CANDIDATES:
        pertes = plis(idx)
        ligne = {"gain": {k: round(reference[k] - pertes[k], 5) for k in pertes if "/" not in k},
                 "vues_en_gain": {o: round(float(np.mean([x > y for x, y in zip(reference[f"{o}/vues"], pertes[f"{o}/vues"])])), 2) for o in objets}}
        auc, vu = {}, {}
        for o, p in [("sim", tout_sim), *par_objet.items()]:
            d = differences(p, ecarts, idx)
            ou = mauvaises(p) & (d[:, 1] > 0.3)
            auc[o] = round(_auc(d[ou, 0], 1 - p["meme"][ou]), 3)
            vu[o] = round(float((d[:, 1] > 0.3).float().mean()), 2)
        rec, couverture = {}, {}
        for o in objets:
            e = []
            for j in idx:
                s, r = vs[j][vs[K + j] > 0.5], vr[o][j][vr[o][K + j] > 0.5]
                if len(s) < 100 or len(r) < 100:
                    e.append(float("nan"))
                    continue
                qs, qr = torch.quantile(s[::max(1, len(s) // 2_000_000)], quantiles), torch.quantile(r[::max(1, len(r) // 2_000_000)], quantiles)
                e.append(float((qs - qr).abs().mean() / (qs[-1] - qs[0]).clamp_min(0.02)))
            rec[o] = round(float(np.mean(e)), 2)
            couverture[o] = round(float((vr[o][[K + j for j in idx]] > 0.5).float().mean()), 2)
        couverture["sim"] = round(float((vs[[K + j for j in idx]] > 0.5).float().mean()), 2)
        ligne.update(auc_mal_classees=auc, paires_vues=vu, recouvrement=rec, cellules_vues=couverture)
        ligne["gardee"] = bool(sum(ligne["gain"][o] > 0.001 for o in objets) >= 2 and ligne["gain"]["sim"] > -0.001
                               and sum(rec[o] <= 0.35 for o in objets) >= 2)
        resultat[nom] = ligne
        print(nom, json.dumps(ligne), flush=True)
    resultat["_"] = {"perte_base": reference, "objets": objets, "ecarts": {n: round(float(x), 4) for n, x in zip(NOMS, ecarts)},
                     "scenes_sim": len(sim)}
    a.sortie.write_text(json.dumps(resultat, indent=1))


def options():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="quoi", required=True)
    r = s.add_parser("reels")
    r.add_argument("sortie", type=Path)
    r.add_argument("--objets", nargs="+", required=True)
    e = s.add_parser("etiquettes")
    e.add_argument("faces", type=Path)
    e.add_argument("sortie", type=Path)
    t = s.add_parser("tri")
    t.add_argument("sim", type=Path)
    t.add_argument("reels", type=Path)
    t.add_argument("etiquettes", type=Path)
    t.add_argument("--poids", required=True)
    t.add_argument("--sortie", type=Path, default=Path("tri.json"))
    t.add_argument("--scenes", type=int, default=150)
    t.add_argument("--essais", type=int, default=4)
    t.add_argument("--cache", type=Path)
    return p


if __name__ == "__main__":
    random.seed(0)
    a = options().parse_args()
    {"reels": reels, "etiquettes": etiquettes, "tri": tri}[a.quoi](a)

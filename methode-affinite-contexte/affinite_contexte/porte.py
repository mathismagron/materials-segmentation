"""Porte complète sur GPU : plusieurs lectures d'un ou de plusieurs réseaux, chacune calée, en quelques minutes.

Même calcul que `prediction.py` et `reglage.py`, avec les partitions faites en parallèle sur processeur. Chaque cas garde
ses étiquettes à plusieurs décalages, pour connaître la fenêtre où une version marche, et les plongements de ses cellules
d'appui, pour étudier la décision sans GPU. Aucune vérité n'est lue ici.

Une lecture est un dictionnaire : `poids` (noms de réseaux moyennés), `positions`, `attention`, `cotes` (tailles de grille
lues, None pour la grille pleine), `essais`, `rattache` (part des essais lus en grille pleine, qui ne décident pas des
matières mais rattachent chaque cellule à l'une d'elles, E024).
"""

import hashlib
import json
import multiprocessing
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from . import descripteurs
from .descripteurs import depuis_cache
from .entrainement import charger_reseau, empreinte
from .garde import GARDE_VERITE, scene_fermee
from .modele import Rasters, cote_a_cote, rasteriser
from .partition import _affinite, _appartenance, _arbre, affinites, appuis_min, nettoyer, optimiser, plongements

DECALAGES = (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
SPHERES = ("lambertian_d4_p00_v8", "specular_d4_p00_v8")
CALAGE = (*SPHERES, "rock_d8_p00_v8", "rock_d8_p24_v8", "rock_d8_p40_v8", "rock_d8_p60_v8")
LECTURE = {"positions": False, "attention": 0.0, "cotes": [None], "essais": 8, "rattache": 0}


def raster_de(chemins, vues, dossier, dev):
    """Raster d'un cas, ou de deux objets côte à côte. Gardé sur disque tant que les descripteurs ne changent pas."""
    cle = hashlib.sha256(Path(descripteurs.__file__).read_bytes().replace(b"\r", b"")).hexdigest()[:8]
    f = Path(dossier) / cle / ("+".join(c.stem for c in chemins) + f"__v{vues}.pt")
    if f.exists():
        d = torch.load(f, map_location=dev, weights_only=False)
        x = torch.zeros(d["x"].shape[0], *d["masque"].shape, device=dev)
        x[:, d["masque"] > 0] = d["x"].float()
        rel = torch.zeros(d["relief"].shape[0], *d["masque_px"].shape, device=dev)
        rel[:, d["masque_px"] > 0] = d["relief"].float()
        return Rasters(x, rel, d["masque"].float(), d["masque_px"].float(), d["q"]), d["objet"]
    lots = [depuis_cache(c, vues, dev) for c in chemins]
    r, objet = cote_a_cote(lots) if len(lots) > 1 else (rasteriser(lots[0]), None)
    f.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"x": r.x[:, r.masque > 0].half().cpu(), "relief": r.relief[:, r.masque_px > 0].half().cpu(), "q": r.q,
                "masque": r.masque.bool().cpu(), "masque_px": r.masque_px.bool().cpu(), "objet": objet}, f)
    return r, objet


def lire(reseaux, r, lecture):
    """Plongements d'un cas : les essais se partagent entre les réseaux et les tailles de grille.

    Rend ceux qui décident des matières, puis ceux qui rattachent les cellules (les mêmes sans `rattache`).
    """
    l = {**LECTURE, **lecture}
    if l["rattache"]:
        return (lire(reseaux, r, {**l, "essais": l["essais"] - l["rattache"], "rattache": 0})[0],
                lire(reseaux, r, {**l, "essais": l["rattache"], "rattache": 0, "cotes": [None], "positions": True})[0])
    n, zs = max(1, l["essais"] // (len(l["poids"]) * len(l["cotes"]))), []
    for nom in l["poids"]:
        reseau = reseaux[nom]
        reseau.positions, reseau.attention = l["positions"], l["attention"]
        for cote in l["cotes"]:
            zs += plongements(reseau, r, n, debut=len(zs), cote=cote, tous=True)
    return zs, zs


def partitions(S, cellules, decalages):
    """Partition des appuis à chaque décalage. Un seul arbre de liaison pour tous."""
    torch.set_num_threads(1)
    S = torch.as_tensor(S).float()
    arbre = _arbre(S.numpy())
    return [optimiser(S, appuis_min(len(S), cellules), d, arbre) for d in decalages]


def nettoyees(etiquettes, masque):
    return np.stack([nettoyer(e, masque) for e in etiquettes]).astype(np.uint8)


@torch.no_grad()
def rattacher(zs, ia, coupes):
    """Groupe de chaque cellule, pour toutes les partitions d'un coup : les affinités aux appuis ne se calculent qu'une fois."""
    u = [_appartenance(e, ia.device) for e in coupes]
    u = [x / x.sum(0) for x in u]
    tout, bornes = torch.cat(u, 1), np.cumsum([0] + [x.shape[1] for x in u])
    toutes = torch.arange(len(zs[0][0]), device=ia.device)
    M = torch.cat([_affinite(zs, t, ia) @ tout for t in toutes.split(8192)])
    return [M[:, a:b].argmax(1).cpu().numpy() for a, b in zip(bornes, bornes[1:])]


def principal(dossier_poids, caches, sortie, lectures, cas, decalages=DECALAGES, rasters="/vol/rasters", fils=15):
    """`cas` : liste de (nom de cache, vues). Rend le décalage calé de chaque lecture, écrit un fichier par cas."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    caches, sortie = Path(caches), Path(sortie)
    noms = sorted({n for l in lectures.values() for n in l["poids"]})
    reseaux = {n: charger_reseau(Path(dossier_poids) / n / "dernier.pt", dev)[0] for n in noms}
    bilan = {k: {"lecture": {**LECTURE, **l}, "empreintes": [empreinte(Path(dossier_poids) / n / "dernier.pt") for n in l["poids"]]}
             for k, l in lectures.items()}
    t0, lu = time.time(), 0.0
    attente, finis, vus = deque(), {}, set()
    faire = [(SPHERES, None)] + [((n,), None) for n in CALAGE] + [((n,), v) for n, v in cas if not scene_fermee(n)]

    def recolter(ex):
        k, cle, futur, fins, ia, masque, objet, z, biais = attente.popleft()
        finis[k, cle] = (ex.submit(nettoyees, rattacher(fins, ia, futur.result()), masque), objet, z, biais,
                         ia.cpu().numpy().astype(np.int32))

    with ProcessPoolExecutor(fils, mp_context=multiprocessing.get_context("spawn")) as ex, GARDE_VERITE:
        for noms_c, vues in faire:
            cle = "+".join(noms_c) + f"__v{vues or 8}"
            if cle in vus:
                continue
            vus.add(cle)
            t = time.time()
            r, objet = raster_de([caches / f"{n}.npz" for n in noms_c], vues or 8, rasters, dev)
            masque = r.masque.cpu().numpy()
            for k, l in lectures.items():
                zs, fins = lire(reseaux, r, l)
                ia, S = affinites(zs)
                z = torch.stack([z[ia] for z, _ in zs]).half().cpu().numpy()
                attente.append((k, cle, ex.submit(partitions, S.half().cpu().numpy(), len(zs[0][0]), decalages),
                                [(x.half(), b) for x, b in fins], ia, masque, objet, z, np.array([float(b) for _, b in zs])))
            lu += time.time() - t
            while attente and (attente[0][2].done() or len(attente) > 90):
                recolter(ex)
        while attente:
            recolter(ex)
        for (k, cle), (futur, objet, z, biais, ia) in finis.items():
            d, e = sortie / k, futur.result()
            d.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(d / f"{cle}.npz", e=e, decalages=np.array(decalages), appuis=ia, z=z, biais=biais,
                                objet=np.zeros(0) if objet is None else objet.cpu().numpy())
            finis[k, cle] = (e, objet)
    assert GARDE_VERITE.verite_open_count == 0
    for k in lectures:
        bilan[k]["decalage"], bilan[k]["K_calage"] = caler({c: v for (l, c), v in finis.items() if l == k}, decalages)
        bilan[k]["K"] = {c: (v[0].max(1) + 1).tolist() for (l, c), v in finis.items() if l == k}
        (sortie / k / "bilan.json").write_text(json.dumps(bilan[k]), encoding="utf-8")
    print("lecture", round(lu), "s, tout", round(time.time() - t0), "s", {k: b["decalage"] for k, b in bilan.items()}, flush=True)
    return {k: {"decalage": b["decalage"], "K_calage": b["K_calage"]} for k, b in bilan.items()}


def caler(partitions_par_cas, decalages):
    """Plus petit décalage non nul qui laisse les objets de calibration entiers et sépare les deux sphères (règle de `reglage`)."""
    from donnees.evaluation import ari

    paire, objet = partitions_par_cas["+".join(SPHERES) + "__v8"]
    seuls = {n: partitions_par_cas[f"{n}__v8"][0].max(1) + 1 for n in CALAGE}
    o = objet.cpu().numpy() if torch.is_tensor(objet) else objet
    ks = {n: v.tolist() for n, v in seuls.items()}
    ks["paire"] = [bool(e.max() == 1 and ari(e, o) >= 0.99) for e in paire]
    for i, d in enumerate(decalages):
        if d >= 0.5 and all(v[i] == 1 for v in seuls.values()) and ks["paire"][i]:
            return float(d), ks
    return None, ks

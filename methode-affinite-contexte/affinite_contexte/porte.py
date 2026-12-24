"""Porte complète sur GPU : plusieurs lectures d'un ou de plusieurs réseaux, chacune calée, en quelques minutes.

Même calcul que `prediction.py` et `reglage.py`, avec les partitions faites en parallèle sur processeur. Chaque cas garde
ses étiquettes à plusieurs décalages, pour connaître la fenêtre où une version marche, et les plongements de ses cellules
d'appui, pour étudier la décision sans GPU. Aucune vérité n'est lue ici.

Une lecture est un dictionnaire : `poids` (noms de réseaux moyennés), `positions`, `attention`, `cotes` (tailles de grille
lues, None pour la grille pleine), `essais`.
"""

import hashlib
import json
import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from . import descripteurs
from .descripteurs import depuis_cache
from .entrainement import charger_reseau, empreinte
from .garde import GARDE_VERITE, scene_fermee
from .modele import Rasters, cote_a_cote, rasteriser
from .partition import affinites, partitionner, plongements

DECALAGES = tuple(np.arange(0.0, 3.01, 0.25).tolist())
SPHERES = ("lambertian_d4_p00_v8", "specular_d4_p00_v8")
CALAGE = (*SPHERES, "rock_d8_p00_v8", "rock_d8_p24_v8", "rock_d8_p40_v8", "rock_d8_p60_v8")
LECTURE = {"positions": False, "attention": 0.0, "cotes": [None], "essais": 8}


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
    """Plongements d'un cas : les essais se partagent entre les réseaux et les tailles de grille."""
    l = {**LECTURE, **lecture}
    n, zs = max(1, l["essais"] // (len(l["poids"]) * len(l["cotes"]))), []
    for nom in l["poids"]:
        reseau = reseaux[nom]
        reseau.positions, reseau.attention = l["positions"], l["attention"]
        for cote in l["cotes"]:
            zs += plongements(reseau, r, n, debut=len(zs), cote=cote, tous=True)
    return zs


def partitions(zs, masque, decalages):
    """Étiquettes par cellule à chaque décalage [D, Nc], et cellules d'appui."""
    torch.set_num_threads(1)
    zs = [(torch.as_tensor(z).float(), torch.tensor(b)) for z, b in zs]
    ia, S = affinites(zs)
    e = np.stack([partitionner(zs, masque, d, (ia, S))[0] for d in decalages])
    return e.astype(np.uint8), ia.numpy().astype(np.int32)


def principal(dossier_poids, caches, sortie, lectures, cas, decalages=DECALAGES, rasters="/vol/rasters", fils=8):
    """`cas` : liste de (nom de cache, vues). Rend le décalage calé de chaque lecture, écrit un fichier par cas."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    caches, sortie = Path(caches), Path(sortie)
    noms = sorted({n for l in lectures.values() for n in l["poids"]})
    reseaux = {n: charger_reseau(Path(dossier_poids) / n / "dernier.pt", dev)[0] for n in noms}
    bilan = {k: {"lecture": {**LECTURE, **l}, "empreintes": [empreinte(Path(dossier_poids) / n / "dernier.pt") for n in l["poids"]]}
             for k, l in lectures.items()}
    travaux, t0 = {}, time.time()
    faire = [((SPHERES), None)] + [((n,), None) for n in CALAGE] + [((n,), v) for n, v in cas if not scene_fermee(n)]
    vus = set()
    with ProcessPoolExecutor(fils, mp_context=multiprocessing.get_context("spawn")) as ex, GARDE_VERITE:
        for noms_c, vues in faire:
            cle = "+".join(noms_c) + f"__v{vues or 8}"
            if cle in vus:
                continue
            vus.add(cle)
            r, objet = raster_de([caches / f"{n}.npz" for n in noms_c], vues or 8, rasters, dev)
            masque = r.masque.cpu().numpy()
            for k, l in lectures.items():
                zs = [(z.half().cpu().numpy(), float(b)) for z, b in lire(reseaux, r, l)]
                travaux[k, cle] = (ex.submit(partitions, zs, masque, decalages), zs, objet)
        fait = time.time() - t0
        for (k, cle), (f, zs, objet) in travaux.items():
            e, ia = f.result()
            d = sortie / k
            d.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(d / f"{cle}.npz", e=e, decalages=np.array(decalages), appuis=ia,
                                z=np.stack([z[ia] for z, _ in zs]), biais=np.array([b for _, b in zs]),
                                objet=np.zeros(0) if objet is None else objet.cpu().numpy())
            travaux[k, cle] = (e, objet)
    assert GARDE_VERITE.verite_open_count == 0
    for k in lectures:
        bilan[k]["decalage"], bilan[k]["K_calage"] = caler({c: v for (l, c), v in travaux.items() if l == k}, decalages)
        bilan[k]["K"] = {c: (v[0].max(1) + 1).tolist() for (l, c), v in travaux.items() if l == k}
        (sortie / k / "bilan.json").write_text(json.dumps(bilan[k]), encoding="utf-8")
    print("lecture", round(fait), "s, tout", round(time.time() - t0), "s", {k: b["decalage"] for k, b in bilan.items()}, flush=True)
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

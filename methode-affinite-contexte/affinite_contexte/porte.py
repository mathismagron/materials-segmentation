"""Porte complète sur GPU : plusieurs lectures d'un ou de plusieurs réseaux, chacune calée, en quelques minutes.

Même calcul que `prediction.py` et `reglage.py`, avec les partitions faites en parallèle sur processeur. Chaque cas garde
ses étiquettes à plusieurs décalages, pour connaître la fenêtre où une version marche, et les plongements de ses cellules
d'appui, pour étudier la décision sans GPU. Aucune vérité n'est lue ici.

Une lecture est un dictionnaire : `poids` (noms de réseaux moyennés), `positions`, `attention`, `cotes` (tailles de grille
lues, None pour la grille pleine), `essais`, `rattache` (part des essais lus en grille pleine, qui ne décident pas des
matières mais rattachent chaque cellule à l'une d'elles, E024), `deux_temps` (E029), `phases` (blocs décalés
d'un essai à l'autre, E031), `moyenne` (rattachement d'avant E030, pour refaire t09 tel que publié),
`natif` (cellules regroupées avant les descripteurs, E034), `debut` (numéro du premier essai de symétrie, pour refaire une note
avec d'autres essais).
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
from .descripteurs import depuis_cache, regrouper
from .entrainement import charger_reseau, empreinte
from .garde import GARDE_VERITE, scene_fermee
from .modele import Rasters, cote_a_cote, rasteriser
from .partition import (SURDECOUPE, _arbre, affinites, appuis_min, en_deux_temps, nettoyer, optimiser, plongements,
                        rattacher)

DECALAGES = (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
SPHERES = ("lambertian_d4_p00_v8", "specular_d4_p00_v8")
CALAGE = (*SPHERES, "rock_d8_p00_v8", "rock_d8_p24_v8", "rock_d8_p40_v8", "rock_d8_p60_v8")
LECTURE = {"positions": False, "attention": 0.0, "cotes": [None], "essais": 8, "rattache": 0, "deux_temps": False,
           "phases": False, "moyenne": False, "natif": False,
           "debut": 0}


COTE = 176  # côté de grille vu à l'entraînement


def facteur(lots, cote=COTE):
    """Regroupement qui ramène la plus grande grille à `cote` cellules."""
    quatre = lambda x: -(-x // 4) * 4  # `rasteriser` complète aux multiples de 4
    return max(-(-max(quatre(l.H), quatre(l.W)) // cote) for l in lots)


def raster_de(chemins, vues, dossier, dev, natif=False):
    """Raster d'un cas, ou de deux objets côte à côte, avec la cellule lue pour chaque cellule du cache.

    `natif` : les cellules se regroupent avant le calcul des descripteurs (E034). Gardé sur disque tant que ceux-ci ne changent
    pas.
    """
    cle = hashlib.sha256(Path(descripteurs.__file__).read_bytes().replace(b"\r", b"")).hexdigest()[:8]
    f = Path(dossier) / cle / ("+".join(c.stem for c in chemins) + f"__v{vues}{'n' if natif else ''}.pt")
    if f.exists():
        d = torch.load(f, map_location=dev, weights_only=False)
        x = torch.zeros(d["x"].shape[0], *d["masque"].shape, device=dev)
        x[:, d["masque"] > 0] = d["x"].float()
        rel = torch.zeros(d["relief"].shape[0], *d["masque_px"].shape, device=dev)
        rel[:, d["masque_px"] > 0] = d["relief"].float()
        return Rasters(x, rel, d["masque"].float(), d["masque_px"].float(), d["q"]), d["objet"], d.get("vers")
    lots, vers = [depuis_cache(c, vues, dev) for c in chemins], None
    if natif:
        k = facteur(lots)
        lots, vers = zip(*[regrouper(l, k) for l in lots])
        vers = vers[0].cpu().numpy() if len(vers) == 1 else None  # la paire de sphères ne sert qu'au calage
    r, objet = cote_a_cote(lots) if len(lots) > 1 else (rasteriser(lots[0]), None)
    f.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"x": r.x[:, r.masque > 0].half().cpu(), "relief": r.relief[:, r.masque_px > 0].half().cpu(), "q": r.q,
                "masque": r.masque.bool().cpu(), "masque_px": r.masque_px.bool().cpu(), "objet": objet, "vers": vers}, f)
    return r, objet, vers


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
            zs += plongements(reseau, r, n, debut=l["debut"] + len(zs), cote=cote, tous=True, phases=l["phases"])
    return zs, zs


def partitions(S, cellules, decalages, deux_temps=False):
    """Partition des appuis à chaque décalage, un seul arbre de liaison pour tous : [(étiquettes, décalage)], et la fusion des
    régions à chaque décalage en deux temps."""
    torch.set_num_threads(1)
    S = torch.as_tensor(S).float()
    arbre, mini = _arbre(S.numpy()), appuis_min(len(S), cellules)
    if deux_temps:
        regions, groupes = en_deux_temps(S, mini, decalages, arbre)
        return [(regions, SURDECOUPE)], groupes
    return [(optimiser(S, mini, d, arbre), d) for d in decalages], None


def etiquettes(coupes, groupes):
    return [g[coupes[0]] for g in groupes] if groupes is not None else coupes


def nettoyees(etiquettes, masque, vers=None):
    """Cartes sans îlots, rendues aux cellules du cache quand la lecture en a regroupé."""
    e = np.stack([nettoyer(e, masque) for e in etiquettes]).astype(np.uint8)
    return e if vers is None else e[:, vers]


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
        k, cle, futur, fins, ia, masque, objet, z, biais, vers = attente.popleft()
        coupes, groupes = futur.result()
        toutes = etiquettes(rattacher(fins, ia, coupes, lectures[k].get("moyenne", False))[0], groupes)
        finis[k, cle] = ex.submit(nettoyees, toutes, masque, vers), objet, z, biais, ia.cpu().numpy().astype(np.int32)

    with ProcessPoolExecutor(fils, mp_context=multiprocessing.get_context("spawn")) as ex, GARDE_VERITE:
        for noms_c, vues in faire:
            cle = "+".join(noms_c) + f"__v{vues or 8}"
            if cle in vus:
                continue
            vus.add(cle)
            t = time.time()
            lus = {n: raster_de([caches / f"{c}.npz" for c in noms_c], vues or 8, rasters, dev, n)
                   for n in {bool(l.get("natif")) for l in lectures.values()}}
            for k, l in lectures.items():
                r, objet, vers = lus[bool(l.get("natif"))]
                masque = r.masque.cpu().numpy()
                zs, fins = lire(reseaux, r, l)
                ia, S = affinites(zs)
                z = torch.stack([z[ia] for z, _ in zs]).half().cpu().numpy()
                attente.append((k, cle, ex.submit(partitions, S.half().cpu().numpy(), len(zs[0][0]), decalages, l.get("deux_temps", False)),
                                [(x.half(), b) for x, b in fins], ia, masque, objet, z, np.array([float(b) for _, b in zs]), vers))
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


def _noter_appuis(S, cellules, vrai, decalages, deux_temps=False):
    from donnees.evaluation import ari

    m, k = vrai >= 0, len(np.unique(vrai[vrai >= 0]))
    coupes, groupes = partitions(S, cellules, decalages, deux_temps)
    return [float(ari(e[m], vrai[m])) if k > 1 else float(e.max() == 0) for e in etiquettes([c for c, _ in coupes], groupes)], k


@torch.no_grad()
def caler_en_simulation(dossier_poids, lectures, banque, n=120, taille=176, decalages=DECALAGES, fils=15, depart=9 * 10**6):
    """Décalage qui donne le meilleur ARI moyen sur `n` scènes de vrais maillages jamais vus, défauts de photo compris.

    Un objet homogène vaut 1 s'il reste entier, 0 sinon. Ni le banc ni aucun objet réel n'est lu. L'ARI se lit aux cellules
    d'appui. À égalité, à 0,002 près, on prend le plus petit décalage.
    """
    from .entrainement import scenes_de_controle
    from .maillages import Banque

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    reseaux = {x: charger_reseau(Path(dossier_poids) / x / "dernier.pt", dev)[0] for l in lectures.values() for x in l["poids"]}
    fond, notes = Banque(banque, dev, f"R{taille}", controle=True), {k: [] for k in lectures}
    with ProcessPoolExecutor(fils, mp_context=multiprocessing.get_context("spawn")) as ex:
        for i in range(n):
            _, r, carte = scenes_de_controle(depart + i, 1, dev, taille, (8,), fond, photo=True, p_recolore=0.0)[0]
            vrai = carte[r.masque > 0].cpu().numpy()
            for k, l in lectures.items():
                zs, _ = lire(reseaux, r, l)
                ia, S = affinites(zs)
                notes[k].append(ex.submit(_noter_appuis, S.half().cpu().numpy(), len(vrai), vrai[ia.cpu().numpy()], decalages,
                                          l.get("deux_temps", False)))
        notes = {k: [f.result() for f in v] for k, v in notes.items()}
    bilan = {}
    for k, v in notes.items():
        a, ks = np.array([x[0] for x in v]), np.array([x[1] for x in v])
        moyenne = a.mean(0)
        i = int(np.flatnonzero(moyenne >= moyenne.max() - 0.002)[0])
        bilan[k] = {"decalage": float(decalages[i]), "ari": moyenne.round(3).tolist(), "multi": a[ks > 1].mean(0).round(3).tolist(),
                    "homogenes": a[ks == 1].mean(0).round(3).tolist(), "n_homogenes": int((ks == 1).sum())}
    return bilan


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

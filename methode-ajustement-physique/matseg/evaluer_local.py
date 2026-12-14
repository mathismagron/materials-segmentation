"""E051. Évaluation appariée sur la géométrie des tables d8, sans lire les intensités."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.spatial import cKDTree
import torch

from matseg.encodeur_local import Encodeur, decrire
from matseg.gains_locaux import corriger
from matseg.mesures import charger_scene, normer, racine
from matseg.simulation_locale import TAILLE, Zone, nuisances, partition, rendre


def voisinages(objet, corrige=False, reserve=False):
    """Un centre par tirage, voisins parmi les points visibles de la même pose."""
    dossier = racine() / "derived/mesures" / (objet + "_d8_50000")
    rng = np.random.default_rng(531 if reserve else 521 if corrige else 511)

    def lire(nom):
        return np.load(dossier / (nom+".npy"), mmap_mode="r")

    camera = charger_scene(objet, base=SimpleNamespace(maillage=None, rayons=None))
    pose, point = lire("obs_pose"), lire("obs_point")
    xyz, normales, led, drapeaux = map(lire, ("points", "normales", "l", "drapeaux"))
    depart = 3 if reserve else 2 if corrige else 1
    for k in range(depart, 84, 4):
        rows = np.flatnonzero(pose == k)
        p = xyz[point[rows]]
        centre = rng.choice(len(rows), 96, replace=False)
        _, voisins = cKDTree(p).query(p[centre], k=TAILLE)
        assert np.array_equal(voisins[:, 0], centre)
        j = rows[voisins]
        x = p[voisins]
        v = normer(camera.C[k]-x)
        n = normales[point[j]]
        assert np.allclose((v*n).sum(-1), lire("nv")[j], atol=1e-5)
        yield Zone(*(torch.tensor(a, dtype=torch.float32) for a in (x, n, v, led[j])),
                   torch.tensor((drapeaux[j] & 11) == 0))


def charger(dossier):
    modeles = {}
    for p in (0, 2):
        for g in range(3):
            modele = Encodeur()
            fichier = dossier / f"g{g}_p{p}.pt"
            modele.load_state_dict(torch.load(fichier, map_location="cpu", weights_only=True))
            modeles[f"p{p}_g{g}"] = modele.eval()
    return modeles


@torch.no_grad()
def comparer(modeles, zone, famille, mode, corrige=False):
    autres, ilot = partition(zone)
    defauts = nuisances(zone, deg=5. if mode == "normales5" else 1.5)
    initial = torch.zeros_like(ilot)
    if corrige:
        defauts = (*defauts[:2], defauts[2][:1], *defauts[3:])
        initial = torch.rand_like(ilot, dtype=torch.float32) > .5
    if mode == "peinture":
        # Recoloration totalement indépendante par point, y compris les ruptures de peinture.
        a = defauts[4]
        a[1] = torch.rand_like(a[1])*.8+.05
    elif mode == "gris":
        a = defauts[4]
        a[0], a[1], a[2] = .05, .85, .05
    preds = []
    for centre in (False, True):
        m = rendre(zone, autres ^ initial[:, None] ^ centre, defauts, famille)
        if corrige:
            f_brut, ok_brut, _, brut, _ = decrire(zone, m)
            m, _ = corriger(zone, m)
        f, valide, pres, point, local, plan = decrire(zone, m, temoin_plan=True)
        mesures = {"physique": point, "vote": local, "plan": plan}
        if corrige:
            mesures["brut"] = brut
        for nom, modele in modeles.items():
            seul, spatial = modele(zone, f, valide).sigmoid()
            mesures["point_"+nom] = seul
            mesures["spatial_"+nom] = spatial
            if corrige:
                mesures["sans_gain_"+nom] = modele(zone, f_brut, ok_brut)[1].sigmoid()
        preds.append(torch.stack(list(mesures.values())))
    proba = torch.stack(preds)  # classe x modèle x variante x centre
    decisions = proba > .5
    y = torch.arange(2)[:, None, None].bool() ^ initial
    ok = valide[:, 0]
    bord = autres.any(-1) & ~ilot
    groupes = {"tous": ok, "loin": ok & ~pres[:, 0], "pres": ok & pres[:, 0],
               "bord": ok & bord, "ilot": ok & ilot, "uniforme": ok & ~autres.any(-1)}
    totaux = {}
    for nom, masque in groupes.items():
        a, b, c = decisions[..., masque].unbind(2)
        totaux[nom] = (int(masque.sum()), torch.stack([
            (a == y[..., masque]).sum((0, 2)), (b == y[..., masque]).sum((0, 2)),
            (a != b).sum((0, 2)), (a != c).sum((0, 2)),
            (proba[:, :, 0, masque]-proba[:, :, 1, masque]).abs().sum((0, 2)),
        ], -1).double())
    return list(mesures), totaux


METRIQUES = ("exactitude", "apres_couleur", "bascule_couleur", "bascule_bruit", "ecart_proba")


def evaluer(modeles, zones, famille, mode, corrige=False, reserve=False):
    torch.manual_seed(532 if reserve else 522 if corrige else 512)
    bilan = {}
    for zone in zones:
        noms, totaux = comparer(modeles, zone, famille, mode, corrige)
        for groupe, (n, valeurs) in totaux.items():
            compte, somme = bilan.get(groupe, (0, 0))
            bilan[groupe] = (compte+n, somme+valeurs)
    return {g: {"centres": n, "scores": dict(zip(noms, (s/(2*n)).tolist()))}
            for g, (n, s) in bilan.items() if n}


def moyenne(objets, groupe, methode):
    noms = [methode] if methode in ("physique", "vote", "brut", "plan") else [f"{methode}_g{g}" for g in range(3)]
    return np.mean([d[groupe]["scores"][nom] for d in objets.values() for nom in noms], axis=0)


def resumer(resultats):
    passage = True
    resume = {}
    for cas, objets in resultats.items():
        lignes = {}
        for groupe in ("tous", "loin", "pres", "uniforme", "bord", "ilot"):
            lignes[groupe] = {m: moyenne(objets, groupe, m).tolist() for m in
                              ("physique", "vote", "plan", "point_p0", "spatial_p0", "point_p2", "spatial_p2")}
            if "brut" in next(iter(objets.values()))[groupe]["scores"]:
                lignes[groupe]["brut"] = moyenne(objets, groupe, "brut").tolist()
                lignes[groupe]["sans_gain_p2"] = moyenne(objets, groupe, "sans_gain_p2").tolist()
        resume[cas] = lignes
        if cas in ("ggx", "beckmann"):
            for g in ("tous", "loin"):
                ligne = lignes[g]
                passage &= ligne["spatial_p2"][0] > max(ligne["physique"][0], ligne["point_p2"][0])
            passage &= lignes["tous"]["spatial_p2"][2] <= lignes["tous"]["physique"][2]
    return {"metriques": METRIQUES, "passage": passage and {"ggx", "beckmann"} <= resultats.keys(),
            "moyennes": resume, "details": resultats}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corrige", action="store_true")
    ap.add_argument("--reserve", action="store_true", help="Poses réservées au pilote E053")
    ap.add_argument("--dossier", type=Path)
    args = ap.parse_args()
    if args.reserve and (not args.corrige or args.dossier is None):
        ap.error("--reserve requiert --corrige et --dossier")
    if args.dossier is None:
        args.dossier = Path("runs/E052" if args.corrige else "runs/E051")
    torch.set_num_threads(2)
    modeles = charger(args.dossier)
    resultats = {}
    for objet in ("lego", "moka_pot", "rock"):
        zones = list(voisinages(objet, args.corrige, args.reserve))
        for cas in ("ggx", "beckmann", "peinture", "gris", "normales5"):
            famille = "beckmann" if cas == "beckmann" else "ggx"
            r = evaluer(modeles, zones, famille, cas, args.corrige, args.reserve)
            resultats.setdefault(cas, {})[objet] = r
            print(objet, cas, r["tous"]["centres"], flush=True)
    bilan = resumer(resultats)
    fichier = "bilan_reserve.json" if args.reserve else "bilan.json"
    (args.dossier / fichier).write_text(json.dumps(bilan, indent=2), encoding="utf-8")
    print("Critères du pilote tenus", bilan["passage"])


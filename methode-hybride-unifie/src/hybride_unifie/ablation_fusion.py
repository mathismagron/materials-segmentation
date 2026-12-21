"""Ablation V8 à partir des cartes gelées par la commande champion."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.optimize import linear_sum_assignment

from hybride_unifie.ablation_corridor import noter
from hybride_unifie.cli import SCENES_BASE, _ecrire_json
from hybride_unifie.garde import GARDE_VERITE
from hybride_unifie.recoloration import MODES_P1, VERSION_P1


def confirmer_corridor(fusion, corridor, geo, masque):
    """N'accepte un déplacement que si le découpage géométrique confirme la destination."""
    m = np.asarray(masque, dtype=bool)
    if not m.any() or any(np.any(a[m] < 0) for a in (fusion, corridor, geo)):
        raise ValueError("Masque vide ou segmentation incomplète")
    labels, i = np.unique(corridor[m], return_inverse=True)
    autres, j = np.unique(geo[m], return_inverse=True)
    k = len(labels)
    if k <= 1 or k != len(autres):
        return corridor.copy()
    overlap = np.bincount(k * i + j, minlength=k * k).reshape(k, k)
    _, colonnes = linear_sum_assignment(overlap, maximize=True)
    sortie = corridor.copy()
    sortie[m] = np.where(colonnes[i] == j, corridor[m], fusion[m])
    return sortie


def reconcilier_groupes(hybride, m1, masque, pas_mm, corridor_mm=3.2):
    """Transfère les désaccords épais entre groupes associés par majorité réciproque."""
    m = np.asarray(masque, dtype=bool)
    if not m.any() or np.any(m1[m] < 0) or np.any(hybride[m] < 0) or pas_mm <= 0:
        raise ValueError("Mesures physiques incomplètes")
    p, i = np.unique(m1[m], return_inverse=True)
    h, j = np.unique(hybride[m], return_inverse=True)
    sortie = hybride.copy()
    if not 1 < len(p) < len(h):
        return sortie
    counts = np.bincount(len(h) * i + j, minlength=len(h) * len(p)).reshape(len(p), len(h))
    liens = (2 * counts > counts.sum(axis=0)) & (2 * counts > counts.sum(axis=1, keepdims=True))
    ip, ih = np.nonzero(liens)
    for source in ih:
        for parent, destination in zip(ip, ih):
            if source == destination or not counts[parent, source]:
                continue
            conflit = m & (hybride == h[source]) & (m1 == p[parent])
            composantes, _ = ndimage.label(conflit)
            interieur = ndimage.distance_transform_edt(conflit, sampling=pas_mm) > corridor_mm
            solides = np.unique(composantes[interieur])
            if solides.size:
                sortie[np.isin(composantes, solides)] = h[destination]
    return sortie


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--champion", type=Path, required=True)
    parser.add_argument("--sortie", type=Path, required=True)
    parser.add_argument("--physique", type=Path, help="Cartes V8 de l'ablation E005")
    parser.add_argument("--cache-m1", type=Path)
    args = parser.parse_args()
    if bool(args.physique) != bool(args.cache_m1):
        parser.error("--physique et --cache-m1 vont ensemble")
    source = json.loads((args.champion / "rapport_champion.json").read_text(encoding="utf-8"))
    if source["protocole_p1"] != VERSION_P1 or source["verite_open_count"] != 0:
        raise ValueError("Protocole source incompatible")
    if not {"geo", "geo_albedo"}.issubset(source["modes_v8"]):
        raise ValueError("Deux découpages sont nécessaires")
    pred = args.champion / "predictions"
    args.sortie.mkdir(parents=True, exist_ok=True)
    tiers = {obj: tier for _, obj, tier in SCENES_BASE}
    noms = list(tiers) + [f"s03_recol_{mode}" for mode in MODES_P1]
    variantes = ["gnn", "fusion", "carte_labels", "consensus"]
    if args.physique:
        physique = json.loads((args.physique / "rapport.json").read_text(encoding="utf-8"))
        if (physique["protocole_p1"] != VERSION_P1 or physique["verite_open_count"]
                or physique.get("energie_capteur", False)):
            raise ValueError("Ablation physique incompatible")
        variantes.append("reconciliation")
    with GARDE_VERITE:
        for nom in noms:
            with (np.load(pred / f"v8_geo_albedo__{nom}.npz") as a,
                  np.load(pred / f"v8_geo__{nom}.npz") as g):
                if not np.array_equal(a["masque"], g["masque"]):
                    raise ValueError(f"Masques différents pour {nom}")
                consensus = confirmer_corridor(a["fusion"], a["carte_labels"], g["carte_labels"], a["masque"])
                cartes = dict(a, consensus=consensus)
                if args.physique:
                    obj = "s03_croisement" if nom.startswith("s03_recol_") else nom
                    with np.load(args.cache_m1 / f"{obj}_{tiers[obj]}_v8.npz") as cache:
                        pas = json.loads(str(cache["meta_json"].item()))["pas_mm"]
                    with np.load(args.physique / f"{nom}.npz") as phys:
                        if not np.array_equal(a["masque"], phys["masque"]):
                            raise ValueError(f"Masque physique différent pour {nom}")
                        cartes["reconciliation"] = reconcilier_groupes(
                            cartes["carte_labels"], phys["m1"], cartes["masque"], pas)
                np.savez_compressed(args.sortie / f"{nom}.npz", **cartes)
        compte = GARDE_VERITE.verite_open_count
    if compte:
        raise RuntimeError("Lecture de vérité pendant la prédiction")
    rapport = {"protocole_p1": VERSION_P1, "verite_open_count": compte, "gnn_sha256": source["gnn_sha256"]}
    for variante in variantes:
        rapport[variante] = noter(args.sortie, variante)
        print(variante, rapport[variante]["synthese"])
    _ecrire_json(args.sortie / "rapport.json", rapport)


if __name__ == "__main__":
    main()

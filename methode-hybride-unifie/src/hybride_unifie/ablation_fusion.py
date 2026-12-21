"""Ablation V8 à partir des cartes gelées par la commande champion."""

import argparse
import json
from pathlib import Path

import numpy as np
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--champion", type=Path, required=True)
    parser.add_argument("--sortie", type=Path, required=True)
    args = parser.parse_args()
    source = json.loads((args.champion / "rapport_champion.json").read_text(encoding="utf-8"))
    if source["protocole_p1"] != VERSION_P1 or source["verite_open_count"] != 0:
        raise ValueError("Protocole source incompatible")
    if not {"geo", "geo_albedo"}.issubset(source["modes_v8"]):
        raise ValueError("Deux découpages sont nécessaires")
    pred = args.champion / "predictions"
    args.sortie.mkdir(parents=True, exist_ok=True)
    noms = [obj for _, obj, _ in SCENES_BASE] + [f"s03_recol_{mode}" for mode in MODES_P1]
    with GARDE_VERITE:
        for nom in noms:
            with (np.load(pred / f"v8_geo_albedo__{nom}.npz") as a,
                  np.load(pred / f"v8_geo__{nom}.npz") as g):
                if not np.array_equal(a["masque"], g["masque"]):
                    raise ValueError(f"Masques différents pour {nom}")
                consensus = confirmer_corridor(a["fusion"], a["carte_labels"], g["carte_labels"], a["masque"])
                np.savez_compressed(args.sortie / f"{nom}.npz", **a, consensus=consensus)
        compte = GARDE_VERITE.verite_open_count
    if compte:
        raise RuntimeError("Lecture de vérité pendant la prédiction")
    rapport = {"protocole_p1": VERSION_P1, "verite_open_count": compte, "gnn_sha256": source["gnn_sha256"]}
    for variante in ("gnn", "fusion", "carte_labels", "consensus"):
        rapport[variante] = noter(args.sortie, variante)
        print(variante, rapport[variante]["synthese"])
    _ecrire_json(args.sortie / "rapport.json", rapport)


if __name__ == "__main__":
    main()

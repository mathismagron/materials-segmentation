"""E059b. Appliquer le protocole de recoloration E032 à la segmentation ouverte."""
import json

import numpy as np
import torch

from matseg import controle_couleur as cc
from matseg.partition_ouverte import depuis_table, partition


def table_simulee(d, points, normales):
    """Réindexer les lignes E032 dans le tirage local. Conserver les points jamais vus."""
    local = d["local"]
    if np.any(np.diff(local) < 0) or np.any((local < 0) | (local >= len(points))):
        raise ValueError("Indices locaux incohérents")
    debut = np.searchsorted(local, np.arange(len(points)+1))
    return dict(points=points, normales=normales, debut=debut, rvb_E=d["m"],
                l=d["l"], nh=d["nh"], angle_lh=d["angle_lh"], drapeaux=d["drapeaux"])


@torch.no_grad()
def controle(sortie, net):
    sortie.mkdir(parents=True, exist_ok=False)
    for objet in ("rock_d8", "lego_d8"):
        d, p, n, vus = cc.donnees(objet)
        for scene in cc.PLASTIQUES:
            for peinture in cc.COLORATIONS:
                simulation, _, _ = cc.simuler(d, p, vus, scene, peinture)
                table = table_simulee(simulation, p, n)
                ids, xyz, normales, z, comptes = depuis_table(table, net, len(p))
                np.testing.assert_array_equal(ids, np.arange(len(p)))
                choix = {"base": None, "cinq": comptes[:, :3].sum(1) > 0, "premiere": comptes[:, 0] > 0}
                labels = {cle: partition(xyz, normales, z, comptes, candidats=masque)[0]
                          for cle, masque in choix.items()}
                np.savez_compressed(sortie/f"{objet}_{scene}_{peinture}.npz", points=p, **labels)
                print(objet, scene, peinture, flush=True)
    bilan = {}
    for objet in ("rock_d8", "lego_d8"):
        for scene in cc.PLASTIQUES:
            etiquettes = {k: {} for k in ("base", "cinq", "premiere")}
            for peinture in cc.COLORATIONS:
                with np.load(sortie/f"{objet}_{scene}_{peinture}.npz") as r:
                    if peinture == cc.COLORATIONS[0]:
                        p = r["points"]
                    np.testing.assert_array_equal(p, r["points"])
                    for k, e in etiquettes.items():
                        e[peinture] = r[k]
            bilan[f"{objet}/{scene}"] = {k: cc.noter(p, scene, e) for k, e in etiquettes.items()}
    (sortie/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False), encoding="utf-8")

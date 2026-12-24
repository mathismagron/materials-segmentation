"""Chacune des huit photos d'un cas devient une vue de référence, avec les sept autres pour l'aider : aucune photo de plus que la lecture ordinaire.

python -m labo.refs <sortie> [--part i/n] [--cas a,b]
Écrit `<sortie>/<cas>__<rang>.pt`, au format des scènes tracées, sans étiquette. Le rang 0 est la vue à noter. Aucune vérité n'est lue.
"""

import argparse
import time
from pathlib import Path

import torch

from affinite_contexte.descripteurs import depuis_cache
from affinite_contexte.extraction import extraire
from affinite_contexte.garde import GARDE_VERITE
from affinite_contexte.lecture import charger_scene, charger_sphere, choisir_vues
from affinite_contexte.modele import rasteriser
from affinite_contexte.plan import OBJETS
from labo.trace.extraire import compacter


@torch.no_grad()
def cadre(scene, ref, vues, dev):
    """Raster compact d'une vue de référence, avec le point et la normale de chaque cellule."""
    scene.poses = list(vues)
    lot = depuis_cache(extraire(scene, ref, len(vues)), None, dev)
    r = rasteriser(lot)
    carte = torch.full(r.masque.shape, -1, dtype=torch.long)
    g = lot.grille.cpu()
    carte[g // lot.W, g % lot.W] = torch.arange(len(g))
    o = carte[r.masque.cpu() > 0]
    return {**compacter(r), "P": lot.P[lot.rep].cpu()[o].half(), "N": lot.Ng[lot.rep].cpu()[o].half(), "ref": ref, "vues": len(vues)}


if __name__ == "__main__":
    from labo.gpu import cas_de_s

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--part", default="0/1")
    p.add_argument("--cas")
    p.add_argument("--dev", default="cpu")
    a = p.parse_args()
    i, n = map(int, a.part.split("/"))
    torch.set_num_threads(1 if n > 1 else 8)
    a.sortie.mkdir(parents=True, exist_ok=True)
    noms = a.cas.split(",") if a.cas else [c for c in cas_de_s() if c != "paire"]
    objets = {}
    for c in noms:
        objet, tier, pose, _ = c.rsplit("_", 3)
        objets.setdefault((objet, tier), []).append((int(pose[1:]), c))
    with GARDE_VERITE:
        for (objet, tier), poses in sorted(objets.items())[i::n]:
            poses = [x for x in poses if not (a.sortie / f"{x[1]}__7.pt").exists()]
            if not poses:
                continue
            scene = charger_sphere(objet) if objet in ("lambertian", "specular") else charger_scene(OBJETS.get(objet, ("synthetic",))[0], objet, tier)
            toutes = list(scene.poses)
            for pose, c in poses:
                t = time.time()
                scene.poses = toutes
                vues = choisir_vues(scene, pose, 8)
                for rang, ref in enumerate(vues):
                    torch.save(cadre(scene, ref, vues, a.dev), a.sortie / f"{c}__{rang}.pt")
                print(c, vues, f"{time.time() - t:.0f} s", flush=True)
    assert GARDE_VERITE.verite_open_count == 0

"""Chacune des huit photos d'un cas devient une vue de référence, avec les sept autres pour l'aider : aucune photo de plus que la lecture ordinaire.

python -m labo.refs <sortie> [--part i/n] [--lot s|validation|<objet>:<jeu>:<tier>:<poses>...] [--rangs 0,1,2] [--dev cuda]
Écrit `<sortie>/<cas>__<rang>.pt`, au format des scènes tracées, sans étiquette. Le rang 0 est la vue à noter. Aucune vérité n'est lue.
"""

import argparse
import os
import time
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.descripteurs import depuis_cache
from affinite_contexte.extraction import extraire
from affinite_contexte.garde import GARDE_VERITE
from affinite_contexte.lecture import charger_scene, charger_sphere, choisir_vues
from affinite_contexte.modele import rasteriser
from affinite_contexte.plan import OBJETS, validation
from labo.jetons import jetons, proches
from labo.mesures2 import RETENUES, mesures2
from labo.photos import au_hasard, choisir_par_reflet
from labo.trace.extraire import compacter


@torch.no_grad()
def cadre(scene, ref, vues, dev):
    """Raster compact d'une vue de référence, avec le point et la normale de chaque cellule."""
    scene.poses = list(vues)
    c = extraire(scene, ref, len(vues))
    lot, deja = depuis_cache(c, None, dev), {}
    if angle := float(os.environ.get("JETONS", 0)):  # E232 : les jetons lisent toutes les lampes, le reste seulement les proches de la caméra
        tout, lot = lot, proches(lot, angle)
    r = rasteriser(lot, garder=deja)
    carte = torch.full(r.masque.shape, -1, dtype=torch.long)
    g = lot.grille.cpu()
    carte[g // lot.W, g % lot.W] = torch.arange(len(g))
    o = carte[r.masque.cpu() > 0]
    jet = {"jet": jetons(tout, deja["nc"], deja["retour"])[:, o.to(dev)].cpu(), "angle": angle} if angle else {}
    return {**compacter(r), **jet, "plus": mesures2(lot, RETENUES).cpu()[o].T.half(), "plus_noms": RETENUES, "P": lot.P[lot.rep].cpu()[o].half(), "N": lot.Ng[lot.rep].cpu()[o].half(), "ref": ref, "vues": len(vues),
            "place": {"forme": c["forme"], "origine": c["origine"], "cellules": c["cellules"]}}


if __name__ == "__main__":
    from labo.gpu import cas_de_s

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--part", default="0/1")
    p.add_argument("--lot", default="s", help="s, validation, ou jeu:tier:poses:objet1,objet2 pour un autre lot")
    p.add_argument("--rangs", type=lambda x: [int(y) for y in x.split(",")], default=list(range(8)))
    p.add_argument("--dev", default="cpu")
    p.add_argument("--seules", action="store_true", help="les rangs 1 et plus se lisent sans les autres photos : assez pour leur relief (`labo.face`), et bien plus vite")
    p.add_argument("--vues", type=int, default=8)
    p.add_argument("--regle", default="loin", help="loin, reflet, ou hasard1, hasard2...")
    p.add_argument("--gains", type=Path, help="un facteur par LED du dispositif, appliqué à son intensité calibrée")
    a = p.parse_args()
    assert a.regle in ("loin", "reflet") or a.regle[:6] == "hasard" and a.regle[6:].isdigit(), a.regle
    i, n = map(int, a.part.split("/"))
    torch.set_num_threads(1 if n > 1 else 8)
    a.sortie.mkdir(parents=True, exist_ok=True)
    jeu_du_lot = None
    if a.lot == "s":
        noms = [c for c in cas_de_s() if c != "paire"]
    elif a.lot == "validation":
        noms = [c for c, _ in validation()]
    else:
        jeu_du_lot, tier, poses, objs = a.lot.split(":")
        noms = [f"{o}_{tier}_p{int(k):02d}_v8" for o in objs.split(",") for k in poses.split(",")]
    objets = {}
    for c in noms:
        objet, tier, pose, _ = c.rsplit("_", 3)
        objets.setdefault((objet, tier), []).append((int(pose[1:]), c))
    with GARDE_VERITE:
        for (objet, tier), poses in sorted(objets.items())[i::n]:
            poses = [x for x in poses if not all((a.sortie / f"{x[1]}__{k}.pt").exists() for k in a.rangs)]
            if not poses:
                continue
            scene = charger_sphere(objet) if objet in ("lambertian", "specular") else \
                charger_scene(jeu_du_lot or OBJETS.get(objet, ("synthetic",))[0], objet, tier)
            if a.gains:
                scene.leds["I0"] = scene.leds["I0"] * np.load(a.gains)
            toutes = list(scene.poses)
            for pose, c in poses:
                t = time.time()
                scene.poses = toutes
                if a.regle == "reflet":
                    vues = choisir_par_reflet(scene, pose, a.vues)
                elif a.regle.startswith("hasard"):
                    vues = au_hasard(scene, pose, a.vues, int(a.regle[6:]))
                else:
                    vues = choisir_vues(scene, pose, a.vues)
                for rang in [r for r in a.rangs if r < len(vues)]:
                    autres = [] if a.seules and rang else [k for k in vues if k != vues[rang]]
                    torch.save(cadre(scene, vues[rang], [vues[rang], *autres], a.dev) | {"regle": a.regle}, a.sortie / f"{c}__{rang}.pt")
                torch.cuda.empty_cache()
                print(c, vues, f"{time.time() - t:.0f} s", flush=True)
    assert GARDE_VERITE.verite_open_count == 0

"""Banc simulé pour régler sans toucher au vrai banc : grandes scènes (352 cellules de côté) tirées de vrais modèles 3D d'Objaverse et de
formes simples, avec les défauts d'une prise de vue. t13 n'a jamais vu aucun de ces modèles.

python -m labo.sim telecharger 90 | python -m labo.sim fabriquer <debut> <fin>
Écrit `runs/sim/scenes/<n>.pt` : raster compact, étiquette vraie par cellule (-1 : trop rare), points et normales des cellules.
"""

import random
import sys
import time

import torch

from labo.commun import RUNS
from affinite_contexte.modele import CELLULES_MIN, Rasters, rasteriser

SIM, COTE_SIM, GRAINE = RUNS / "sim", 352, 77
PART_FORMES = 4  # une scène sur quatre vient d'une forme simple


def compacter(r):
    return {"x": r.x[:, r.masque > 0].half(), "relief": r.relief[:, r.masque_px > 0].half(), "q": r.q, "masque": r.masque.bool(),
            "masque_px": r.masque_px.bool()}


def lire_scene(n):
    d = torch.load(SIM / f"scenes/{n:03d}.pt", weights_only=False)
    x = torch.zeros(d["x"].shape[0], *d["masque"].shape)
    x[:, d["masque"]] = d["x"].float()
    rel = torch.zeros(d["relief"].shape[0], *d["masque_px"].shape)
    rel[:, d["masque_px"]] = d["relief"].float()
    return Rasters(x, rel, d["masque"].float(), d["masque_px"].float(), d["q"]), d["e"].numpy(), d


def scenes():
    return sorted(int(f.stem) for f in (SIM / "scenes").glob("*.pt"))


def fabriquer(n, glb):
    from affinite_contexte.maillages import FormeMaille, lire_glb
    from affinite_contexte.simulateur import creer_decor, habiller

    alea = random.Random(1000 * GRAINE + n)
    if n % PART_FORMES == 0:
        decor = creer_decor(10**7 + n, "cpu", COTE_SIM)
        source = "forme"
    else:
        f = glb[(n - n // PART_FORMES - 1) % len(glb)]
        v, faces, nn, piece = lire_glb(f, alea)
        decor = creer_decor(alea.randrange(2**31), "cpu", COTE_SIM, forme_fixe=FormeMaille(v, faces, nn, piece, alea), essais_max=4)
        source = f.stem
    if decor is None or not decor.lum[:, 0].any():
        return None
    from affinite_contexte.maillages import deballer, emballer
    if source != "forme":
        decor = deballer(emballer(decor), "cpu")  # comme à l'entraînement : la forme gardée sait poser des taches de couleur
    lot, _, e = habiller(decor, 10**7 + n, 8, photo=True, p_recolore=0.0)
    r = rasteriser(lot)
    ordre = torch.full(r.masque.shape, -1, dtype=torch.long)  # étiquettes dans l'ordre du masque
    ordre[lot.grille // lot.W, lot.grille % lot.W] = torch.arange(len(lot.grille))
    o = ordre[r.masque > 0]
    e = torch.where(torch.bincount(e)[e] < 4 * CELLULES_MIN, -1, e)
    return {**compacter(r), "e": e[o].to(torch.int16), "P": lot.P[lot.rep][o].half(), "N": lot.Ng[lot.rep][o].half(), "source": source}


if __name__ == "__main__":
    if sys.argv[1] == "telecharger":
        from affinite_contexte.maillages import telecharger
        print(telecharger(int(sys.argv[2]), GRAINE, SIM / "glb", limite=15e6), "modèles")
    else:
        glb = sorted((SIM / "glb").rglob("*.glb"))
        (SIM / "scenes").mkdir(parents=True, exist_ok=True)
        torch.set_num_threads(7)
        for n in range(int(sys.argv[2]), int(sys.argv[3])):
            f = SIM / f"scenes/{n:03d}.pt"
            if f.exists() or f.with_suffix(".rate").exists():
                continue
            t = time.time()
            try:
                d = fabriquer(n, glb)
            except Exception as x:
                d, ech = None, f"{type(x).__name__} {x}"
                print(n, ech, flush=True)
            if d is None:
                f.with_suffix(".rate").touch()
                continue
            torch.save(d, f)
            print(n, d["source"][:8], "cellules", len(d["e"]), "grille", tuple(d["masque"].shape), "K", len(torch.unique(d["e"][d["e"] >= 0])), f"{time.time() - t:.0f} s", flush=True)

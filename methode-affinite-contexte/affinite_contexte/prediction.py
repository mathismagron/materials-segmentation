"""Carte de matériaux d'un cache, sous garde : aucune lecture de `verite/` n'est possible ici."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import torch

from .descripteurs import depuis_cache
from .entrainement import charger_reseau
from .garde import GARDE_VERITE
from .modele import Rasters, rasteriser
from .partition import partitionner, plongements
from .reglage import LECTURES, lire


def image_entiere(chemin, etiquettes):
    """Reporte les étiquettes de cellules sur l'image entière : 0 hors du masque, puis 1 à K."""
    with np.load(chemin) as z:
        h, w, q = (int(x) for x in z["forme"])
        px, origine, (hi, wi), cellules = z["px"], z["origine"], z["image"], z["cellules"]
    i = np.searchsorted(cellules, (px[:, 0] // q) * w + px[:, 1] // q)
    carte = np.zeros((hi, wi), np.uint8)
    carte[px[:, 0] + origine[0], px[:, 1] + origine[1]] = etiquettes[i] + 1
    return carte


def predire(reseau, chemin, vues, appareil, essais=8):
    with GARDE_VERITE:
        zs, masque = lire(reseau, depuis_cache(chemin, vues, appareil), reseau.regle, essais)
        e, confiance = partitionner(zs, reseau.biais.detach(), masque, reseau.decalage)
        carte = image_entiere(chemin, e)
    return carte, e, confiance


def predire_paire(reseau, chemins, appareil, essais=8):
    """Deux objets posés côte à côte dans une même scène : rend l'étiquette de chaque cellule et son objet d'origine."""
    lots, zs = [depuis_cache(c, None, appareil) for c in chemins], []
    for gris in LECTURES[reseau.regle]:
        rs = [rasteriser(lot, gris) for lot in lots]
        H = max(r.x.shape[1] for r in rs)
        assert rs[0].q == rs[1].q
        b = lambda t, h: torch.nn.functional.pad(t, (0, 4 * rs[0].q if h != H else 4, 0, h - t.shape[-2]))
        r = Rasters(torch.cat([b(r.x, H) for r in rs], -1), torch.cat([b(r.relief, H * r.q) for r in rs], -1),
                    torch.cat([b(r.masque, H) for r in rs], -1), torch.cat([b(r.masque_px, H * r.q) for r in rs], -1), rs[0].q)
        origine = torch.cat([b(r_.masque * (i + 1), H) for i, r_ in enumerate(rs)], -1)[r.masque > 0]
        zs += plongements(reseau, r, essais // len(LECTURES[reseau.regle]))
    e, _ = partitionner(zs, reseau.biais.detach(), r.masque, reseau.decalage)
    return e, origine.cpu().numpy().astype(int) - 1


def principal(poids, caches, sortie, cas, essais=8, regle=None):
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    reseau = charger_reseau(poids, dev)
    reseau.regle = regle or reseau.regle
    origine = {"poids": hashlib.sha256(Path(poids).read_bytes()).hexdigest()[:12], "regle": reseau.regle,
               "decalage": reseau.decalage, "essais": essais}
    bilan = {}
    for nom, vues in cas:
        t = time.time()
        carte, e, confiance = predire(reseau, Path(caches) / f"{nom}.npz", vues, dev, essais)
        np.savez_compressed(sortie / f"{nom}__v{vues}.npz", carte=carte, confiance=confiance.astype(np.float16),
                            origine=json.dumps(origine))
        bilan[f"{nom}__v{vues}"] = {"K": int(e.max() + 1), "s": round(time.time() - t, 2),
                                    "verite_open_count": GARDE_VERITE.verite_open_count}
        print(nom, vues, bilan[f"{nom}__v{vues}"], flush=True)
    spheres = [Path(caches) / f"{s}_d4_p00_v8.npz" for s in ("lambertian", "specular")]
    if any(n.startswith("lambertian") for n, _ in cas) and all(s.exists() for s in spheres):
        e, o = predire_paire(reseau, spheres, dev, essais)
        purete = [float(np.bincount(e[o == k]).max() / (o == k).sum()) for k in (0, 1)]
        principaux = [int(np.bincount(e[o == k]).argmax()) for k in (0, 1)]
        bilan["paire_spheres"] = {"K": int(e.max() + 1), "separees": principaux[0] != principaux[1], "purete": purete}
        print("paire", bilan["paire_spheres"], flush=True)
    (sortie / f"bilan_{cas[0][0]}_{len(cas)}.json").write_text(json.dumps(bilan, indent=1))
    return bilan


if __name__ == "__main__":
    from . import plan

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--poids", type=Path, required=True)
    p.add_argument("--caches", type=Path, default=Path("runs/caches"))
    p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--porte", choices=["rapide", "complet"], default="rapide")
    p.add_argument("--essais", type=int, default=8)
    p.add_argument("--regle", choices=list(LECTURES), help="lecture des images, par défaut celle réglée avec les poids")
    a = p.parse_args()
    principal(a.poids, a.caches, a.sortie, getattr(plan, a.porte)(), a.essais, a.regle)

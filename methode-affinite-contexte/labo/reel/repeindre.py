"""E109 : la tête visuelle lit-elle la matière ou la pièce ? Une matière d'une vraie photo est repeinte avec la texture d'une autre, puis la photo est relue.

    python -m labo.reel.repeindre <photos de labo.visuel> <rasters> <sortie> --objet minotaur --de couche_verte --vers marbre

Écrit `<sortie>/{couche_verte_sur_marbre,marbre_sur_marbre,...}/`, au format que lit `labo.tete_visuelle decrire`. `--de` donne la texture, `--vers` la zone repeinte.
Témoin : la même zone repeinte avec sa propre texture. Il dit ce que coûte le collage lui-même. Contours, silhouette et géométrie ne changent pas. Lit la vérité : diagnostic seulement.
"""

import argparse
import shutil
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy import ndimage

from labo.reel.cotes import verite_de
from labo.visuel import permettre


def repeindre(rgb, source, cible, rng, cote=26):
    """`cible` couverte de carrés pris dans `source`, fondus entre eux. Les pixels d'un carré viennent tous de la source."""
    r = cote // 2
    centres = np.argwhere(ndimage.distance_transform_cdt(np.pad(source, 1), "chessboard")[1:-1, 1:-1] > r)
    while len(centres) < 30:  # source étroite : des carrés plus petits
        r -= 2
        assert r >= 3, "zone source trop étroite"
        centres = np.argwhere(ndimage.distance_transform_cdt(np.pad(source, 1), "chessboard")[1:-1, 1:-1] > r)
    f = np.hanning(2 * r + 3)[1:-1]
    fenetre = np.outer(f, f)[..., None]
    H, W = cible.shape
    somme, poids = np.zeros((H + 4 * r, W + 4 * r, 3)), np.zeros((H + 4 * r, W + 4 * r, 1))
    for y in range(r, H + 3 * r, r):
        for x in range(r, W + 3 * r, r):
            cy, cx = centres[rng.integers(len(centres))]
            p = rgb[cy - r:cy + r + 1, cx - r:cx + r + 1].astype(float)
            p = np.rot90(p, rng.integers(4))
            zone = (slice(y - r, y + r + 1), slice(x - r, x + r + 1))
            if somme[zone].shape[:2] == p.shape[:2]:
                somme[zone] += p * fenetre
                poids[zone] += fenetre
    neuf = (somme / np.maximum(poids, 1e-6))[2 * r:2 * r + H, 2 * r:2 * r + W]
    # le fondu lisse la texture : on lui rend l'écart type de la source, autour de la même moyenne
    s = rgb[source].astype(float)
    m, e = neuf[cible].mean(0), neuf[cible].std(0) + 1e-6
    neuf = (neuf - m) / e * s.std(0) + s.mean(0)
    sortie = rgb.copy()
    sortie[cible] = np.clip(neuf[cible], 0, 255).astype(np.uint8)
    return sortie


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("photos", type=Path)
    p.add_argument("rasters", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objet", default="minotaur")
    p.add_argument("--de", required=True)
    p.add_argument("--vers", required=True)
    a = p.parse_args()
    permettre(a.objet)
    rng = np.random.default_rng(0)
    for f in sorted(a.photos.glob(f"{a.objet}_*__0.npz")):
        d = torch.load(a.rasters / f"{f.stem}.pt", weights_only=False)
        e, noms = verite_de(f.stem.rsplit("__", 1)[0], d)
        with np.load(f) as z:
            forme, cellules, masque = z["forme"], z["cellules"], z["masque"]
        assert forme[2] == 1
        carte = np.zeros(masque.shape, int)
        carte[cellules // forme[1], cellules % forme[1]] = np.maximum(e, 0)
        rgb = np.asarray(Image.open(f.with_name(f"{f.stem}_base.png")).convert("RGB"))
        cible = carte == noms.index(a.vers)
        if cible.sum() < 500 or (carte == noms.index(a.de)).sum() < 500:
            continue
        for texture in (a.de, a.vers):
            o = a.sortie / f"{texture}_sur_{a.vers}"
            o.mkdir(parents=True, exist_ok=True)
            Image.fromarray(repeindre(rgb, carte == noms.index(texture), cible, rng)).save(o / f"{f.stem}_base.png")
            shutil.copy(f, o / f.name)
        print(f.stem, flush=True)


if __name__ == "__main__":
    principal()

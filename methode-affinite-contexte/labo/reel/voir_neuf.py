"""Planche d'un objet sans vérité : photo sous une lampe, puis les groupes de chaque carte. Une couleur par groupe, la même dans toutes les poses.

    python -m labo.reel.voir_neuf <image.jpg> <photos de labo.lampes> <cas,cas,...> <nom>=<dossier 3d> [...] [--largeur 360]
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from labo.reel.voir_cartes import TEINTES


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("image", type=Path)
    p.add_argument("photos", type=Path)
    p.add_argument("cas")
    p.add_argument("cartes", nargs="+")
    p.add_argument("--largeur", type=int, default=360)
    a = p.parse_args()
    lignes = []
    for c in a.cas.split(","):
        ims = [np.asarray(Image.open(a.photos / f"{c}__0_l0.png").convert("RGB"))]
        for x in a.cartes:
            with np.load(Path(x.split("=", 1)[1]) / f"{c}.npz") as z:
                (h, w, q), e, cel = (int(v) for v in z["forme"]), z["e"].astype(int), z["cellules"]
            g = np.full((h * w, 3), 128, np.uint8)
            g[cel] = np.array(TEINTES, np.uint8)[e % len(TEINTES)]
            ims.append(g.reshape(h, w, 3).repeat(q, 0).repeat(q, 1))
        lignes.append([Image.fromarray(i).resize((a.largeur, round(i.shape[0] * a.largeur / i.shape[1]))) for i in ims])
    hauteurs = [max(i.height for i in l) for l in lignes]
    toile = Image.new("RGB", (a.largeur * len(lignes[0]), sum(hauteurs) + 18), (30, 30, 30))
    d, y = ImageDraw.Draw(toile), 18
    for k, n in enumerate(["photo, une lampe", *(x.split("=", 1)[0] for x in a.cartes)]):
        d.text((k * a.largeur + 4, 3), n, fill=(230, 230, 230))
    for l, h in zip(lignes, hauteurs):
        for k, i in enumerate(l):
            toile.paste(i, (k * a.largeur, y))
        y += h
    toile.save(a.image, quality=88)


if __name__ == "__main__":
    principal()

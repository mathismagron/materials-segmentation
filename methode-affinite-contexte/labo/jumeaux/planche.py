"""La photo et ses copies côte à côte, même pixel, même lampe, même exposition.

    python -m labo.jumeaux.planche <sortie.jpg> <jeu> <objet> <tier> <racine des copies> --poses 0,43 --lampes 3,15 [--versions A,B] [--cadre 0.2,0.5,0.3,0.6] [--largeur 420]
Une ligne par pose et par lampe. `--cadre` : haut, bas, gauche, droite en part du cadre de l'objet, pour un gros plan. Jamais pour un objet de Bonn hors de cette machine.
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.lecture import charger_scene
from labo.jumeaux.lire import _pile


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path), p.add_argument("jeu"), p.add_argument("objet"), p.add_argument("tier"), p.add_argument("copies", type=Path)
    nombres = lambda x: [int(y) for y in x.split(",")]
    p.add_argument("--poses", type=nombres, default=[0]), p.add_argument("--lampes", type=nombres, default=[3, 15]), p.add_argument("--versions", default="A,B")
    p.add_argument("--cadre", type=lambda x: [float(y) for y in x.split(",")], default=[0, 1, 0, 1])
    p.add_argument("--largeur", type=int, default=420)
    a = p.parse_args()
    s, lignes = charger_scene(a.jeu, a.objet, a.tier), []
    for k in a.poses:
        m = s.masque(k)
        y, x = np.nonzero(m)
        h, w = np.ptp(y), np.ptp(x)
        c = (int(y.min() + a.cadre[0] * h), int(y.min() + a.cadre[1] * h) + 1, int(x.min() + a.cadre[2] * w), int(x.min() + a.cadre[3] * w) + 1)
        photo, m = s.pile(k, c)[0], m[c[0]:c[1], c[2]:c[3]]
        piles = [photo] + [_pile(a.copies / v / a.objet, lambda q: 0, k, c)[0] for v in a.versions.split(",")]
        for l in a.lampes:
            expo = 0.85 / np.quantile((photo[l] / echelle_rvb())[m], 0.97)
            ims = []
            for q in piles:
                z = np.clip(q[l] / echelle_rvb() * expo, 0, 1) ** (1 / 2.2) * m[..., None]
                im = Image.fromarray((255 * z).astype(np.uint8))
                ims.append(im.resize((a.largeur, round(a.largeur * im.height / im.width)), Image.LANCZOS if im.width > a.largeur else Image.NEAREST))
            ligne = Image.new("RGB", (len(ims) * (a.largeur + 4), ims[0].height + 16))
            for i, im in enumerate(ims):
                ligne.paste(im, (i * (a.largeur + 4), 16))
                ImageDraw.Draw(ligne).text((i * (a.largeur + 4) + 4, 2), (["photo"] + a.versions.split(","))[i] + f"  pose {k} lampe {l}", fill=(255, 255, 255))
            lignes.append(ligne)
    t = Image.new("RGB", (max(x.width for x in lignes), sum(x.height for x in lignes)))
    h = 0
    for x in lignes:
        t.paste(x, (0, h))
        h += x.height
    t.save(a.sortie, quality=92)


if __name__ == "__main__":
    principal()

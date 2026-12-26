"""Planches de contrôle : python -m labo.sim2.voir <image.png> <dossier de scène>... [--prefixe pose] : chaque scène sous toutes les LED, puis sous trois LED seules."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from labo.trace.extraire import lire_pose


def tons(x, blanc=None):
    blanc = blanc or max(1e-6, float(np.quantile(x.max(-1), 0.985)))
    return (np.clip(x / blanc, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)


def ranger(vignettes, colonnes, cote=230):
    """Une grille d'images RVB, chacune ramenée dans un carré de `cote` pixels."""
    n = -(-len(vignettes) // colonnes)
    toile = np.full((n * cote, colonnes * cote, 3), 30, np.uint8)
    for i, v in enumerate(vignettes):
        im = Image.fromarray(v)
        im.thumbnail((cote - 4, cote - 4), Image.LANCZOS)
        y, x = divmod(i, colonnes)
        toile[y * cote + 2:y * cote + 2 + im.height, x * cote + 2:x * cote + 2 + im.width] = np.asarray(im)
    return Image.fromarray(toile)


def vues_blender(d, prefixe="pose", pose=0, leds=(0, 1, 2)):
    import json

    L = len(json.loads((Path(d) / "scene.json").read_text())["I0"])
    im, m = lire_pose(Path(d) / f"{prefixe}_{pose}.exr", L)
    y, x = np.nonzero(m)
    im = im[:, y.min():y.max() + 1, x.min():x.max() + 1].astype(np.float32)
    return [tons(im.mean(0)), *(tons(im[(k * L) // len(leds) + 1]) for k in leds)]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie")
    p.add_argument("scenes", nargs="+")
    p.add_argument("--prefixe", default="pose")
    p.add_argument("--colonnes", type=int, default=8)
    a = p.parse_args()
    ranger([v for d in a.scenes for v in vues_blender(d, a.prefixe)], a.colonnes).save(a.sortie)

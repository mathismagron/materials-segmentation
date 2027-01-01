"""E243 : les photos d'un objet où chaque pièce est repeinte du même gris, reflets gardés.

    python -m labo.gris <carte de pièces, labo.pieces3d decouper> <photos de labo.lampes> <sortie> --objets a,b

P1 dit que la couleur diffuse ne fait pas la matière. Nos avis la regardent pourtant : entre deux pièces d'une même matière, la cote perd environ quatre quand les couleurs diffèrent franchement (E241).
Ici la couleur est ôtée de la photo elle-même, avant toute lecture. La clarté moyenne de chaque pièce se lit sur l'image de base (sans reflet), sur toutes les vues à la fois. Sous chaque lampe, ce qui ne dépasse pas la base
prend la clarté `GRIS`, ce qui dépasse est du reflet et reste tel quel, blanc et à sa force. C'est le décor de `labo.tete_fine.poser_decor`, que les têtes ont vu à l'apprentissage, posé sur tout l'objet.
Un métal y perd la couleur de son reflet, qui fait partie de sa matière : cette lecture s'ajoute à l'ordinaire, elle ne la remplace pas. Aucune vérité n'est lue.
"""

import argparse
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from labo.robocloth import LINEAIRE

GRIS, GAIN_MAX = 0.3, 12.0  # un noir profond n'est pas poussé plus : ce serait du bruit
MARGE = 1.03                # au-delà de la base, c'est du reflet
CLARTE = np.float32([0.25, 0.6, 0.15])


def srgb(x):
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)


def clarte(f):
    return LINEAIRE[np.asarray(Image.open(f).convert("RGB"))] @ CLARTE


def pieces_au_pixel(z, forme):
    """Pièce de chaque pixel de la photo, -1 hors de l'objet. `z` : une vue de `labo.pieces3d decouper`."""
    H, W, q = (int(x) for x in z["forme"][:3])
    m = np.full(H * W, -1, np.int64)
    m[z["cellules"].astype(np.int64)] = z["e"].astype(np.int64)
    m = m.reshape(H, W).repeat(q, 0).repeat(q, 1)[: forme[0], : forme[1]]
    return np.pad(m, ((0, forme[0] - m.shape[0]), (0, forme[1] - m.shape[1])), constant_values=-1)


def gains(bases, cartes):
    """Ce qui amène la clarté moyenne de chaque pièce à `GRIS`. La dernière valeur sert aux pixels hors de l'objet."""
    k = 1 + max(int(m.max()) for m in cartes)
    s, n = np.zeros(k), np.zeros(k)
    for b, m in zip(bases, cartes):
        s += np.bincount(m[m >= 0], b[m >= 0], k)
        n += np.bincount(m[m >= 0], minlength=k)
    return np.append(np.minimum(GRIS / np.maximum(s / np.maximum(n, 1), 1e-3), GAIN_MAX), 1.0)


def repeindre(x, base, gain):
    """`x`, `base` : clartés linéaires, `gain` par pixel."""
    return np.minimum(x, MARGE * base) * gain + np.maximum(x - MARGE * base, 0)


def objet(nom, pieces, photos, sortie):
    vues = sorted((pieces / nom / "3d").glob("*_v8.npz"))
    cartes, bases = [], []
    for f in vues:
        bases.append(clarte(photos / f"{f.stem}__0_base.png"))
        with np.load(f) as z:
            cartes.append(pieces_au_pixel(z, bases[-1].shape))
    g = gains(bases, cartes)
    sortie.mkdir(parents=True, exist_ok=True)
    for f, m, b in zip(vues, cartes, bases):
        for p in sorted(photos.glob(f"{f.stem}__0_*.png")):
            brut = np.asarray(Image.open(p).convert("RGB"))
            y = np.round(255 * srgb(np.clip(repeindre(LINEAIRE[brut] @ CLARTE, b, g[m]), 0, 1)))[..., None]
            Image.fromarray(np.where((m >= 0)[..., None], y, brut).astype(np.uint8)).save(sortie / p.name)
        shutil.copy(photos / f"{f.stem}__0.npz", sortie)  # en dernier : sa présence dit que la vue est finie
    print(nom, len(vues), "vues repeintes", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pieces", type=Path)
    p.add_argument("photos", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets", required=True)
    a = p.parse_args()
    for o in a.objets.split(","):
        objet(o, a.pieces, a.photos, a.sortie)

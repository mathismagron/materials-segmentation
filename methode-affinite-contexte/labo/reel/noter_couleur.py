"""E136 : une note sans annotation pour deux objets d'OpenIllumination dont les matières se devinent à la couleur, et à elle seule.

    python -m labo.reel.noter_couleur <finale> <nom>=<motif de dossier, {o} pour l'objet> [...]

Champignon : feutre orange, pastilles de peluche blanche (chapeau), pied en tissu blanc. Hérisson : fourrure beige, tissu ras vert clair. Les cellules sûres sont prises par seuils sur l'image de base et par leur place,
réglés à l'oeil une fois, sans regarder aucune carte. Le reste n'est pas noté. Ce ne sont pas des annotations du groupe : ces notes comparent des chaînes, elles ne prouvent rien seules.
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from labo.reel.noter_mesure import ari

OBJETS = ("obj_13_mushroom", "obj_05_hedgehog")


def zones_sures(objet, base, lignes, h):
    """{matière: cellules}. `base` [N, 3] dans [0, 1], `lignes` : ligne de chaque cellule sur `h`."""
    s, l, (r, g, b) = base.max(1) - base.min(1), base.mean(1), base.T
    if "mushroom" in objet:
        blanc = (s < 0.18) & (l > 0.35)
        return {"pastilles": blanc & (lignes < 0.45 * h), "pied": blanc & (lignes > 0.75 * h), "feutre": (s > 0.3) & (lignes < 0.6 * h)}
    return {"fourrure": (r > g - 0.02) & (l > 0.35) & (l < 0.8), "ras": (g > r + 0.06) & (g > b + 0.02) & (l > 0.45)}


def lire_base(photos, cas):
    with np.load(photos / f"{cas}__0.npz") as z:
        (h, w, q), c = (int(v) for v in z["forme"]), z["cellules"].astype(np.int64)
    x = np.asarray(Image.open(photos / f"{cas}__0_base.png").convert("RGB"), np.float32)[: h * q, : w * q].reshape(h, q, w, q, 3).mean((1, 3))
    return x.reshape(-1, 3)[c] / 255, c // w, h


def noter(finale, objet, cartes):
    """ARI de toutes les cellules sûres de toutes les vues, chaque matière pesant par sa surface vue."""
    v, e = [], []
    for f in sorted(cartes.glob(f"{objet}_*_v8.npz")):
        base, lignes, h = lire_base(finale / objet / "photos", f.stem)
        m = np.zeros(len(base), int)
        for i, x in enumerate(zones_sures(objet, base, lignes, h).values(), 1):
            m[x] = i
        with np.load(f) as z:
            v.append(m[m > 0]), e.append(z["e"].astype(int)[m > 0])
    v, e = np.concatenate(v), np.concatenate(e)
    return ari(v, e), len(np.unique(e)), np.bincount(v)[1:] / len(v)


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("finale", type=Path)
    p.add_argument("cartes", nargs="+")
    a = p.parse_args()
    for x in a.cartes:
        nom, motif = x.split("=", 1)
        r = []
        for o in OBJETS:
            d = Path(motif.replace("{o}", o))
            r.append("absente" if not d.exists() else "{:.3f} ({} groupes)".format(*noter(a.finale, o, d)[:2]))
        print(f"{nom:24s} " + "   ".join(f"{o[7:]} {t}" for o, t in zip(OBJETS, r)), flush=True)


if __name__ == "__main__":
    principal()

"""E104 : les scènes simulées vues comme des photos étiquetées, au format que lit `labo.tete_visuelle apprendre --plus`.

    python -m labo.photos_simulees <sortie> <lot/rasters> [<lot/rasters> ...] [--fils 12]

Une lecture garde la couleur de base de chaque pixel (canaux `log_rgb`) et la matière de chaque pixel : c'est une photo de l'objet, sans reflet, sur fond gris.
Chaque matière est sa propre classe. Deux tissus mesurés différents comptent donc comme deux matières, ce que les photos DMS ne disent jamais.
Les graines de contrôle (90000 et plus) sont refusées, sauf avec `--controle`.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

from labo.sim2.stockage import lire_lecture
from labo.visuel import srgb

CONTROLE = 90000


def image_et_matieres(d):
    """Photo [h, w, 3] uint8 et numéro de matière [h, w] (0 dehors) d'une lecture, recadrées sur l'objet."""
    m = d["masque"].numpy() > 0
    x = d["x"][-3:].float().numpy().T
    rgb, e = np.zeros((*m.shape, 3), np.float32), np.zeros(m.shape, np.uint16)
    rgb[m], e[m] = np.exp(x), d["e"].numpy()
    noirs = m & (rgb.max(-1) <= np.exp(-3.99))  # pixels sans mesure au bord des pièces : le plus proche voisin mesuré
    if noirs.any() and (m & ~noirs).any():
        rgb = rgb[tuple(ndimage.distance_transform_edt(~(m & ~noirs), return_distances=False, return_indices=True))] * m[..., None]
    y, x = np.nonzero(m)
    cadre = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
    return srgb(rgb, m)[0][cadre], e[cadre]


def convertir(sortie, chemin):
    d = lire_lecture(chemin)
    if d["masque"].sum() < 4000:
        return None
    rgb, e = image_et_matieres(d)
    nom = f"{chemin.parent.parent.name}_{chemin.stem}"
    classes = [0, *(1000 + k for k in range(1, int(e.max()) + 1))]
    Image.fromarray(rgb).save(sortie / "photos" / f"{nom}.jpg", quality=97, subsampling=0)
    Image.fromarray(e).save(sortie / "morceaux" / f"{nom}.png")
    return {"id": nom, "classes": classes, "dossier": str(sortie), "matieres": int((np.bincount(e.ravel())[1:] >= 100).sum())}


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("lots", type=Path, nargs="+")
    p.add_argument("--fils", type=int, default=12)
    p.add_argument("--controle", action="store_true")
    a = p.parse_args()
    for d in ("photos", "morceaux"):
        (a.sortie / d).mkdir(parents=True, exist_ok=True)
    fichiers = [f for lot in a.lots for f in sorted(lot.glob("*.pt"))]
    assert fichiers and all((int(f.stem.split("_")[0]) >= CONTROLE) == a.controle for f in fichiers), "graines de contrôle et d'apprentissage mêlées"
    with ProcessPoolExecutor(a.fils) as ex:
        liste = [x for x in ex.map(partial(convertir, a.sortie), fichiers, chunksize=8) if x]
    (a.sortie / "liste.json").write_text(json.dumps(liste))
    print(len(liste), "photos,", sum(x["matieres"] >= 2 for x in liste), "à plusieurs matières")


if __name__ == "__main__":
    principal()

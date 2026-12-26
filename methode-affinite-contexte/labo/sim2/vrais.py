"""Cartes des réseaux sur de vraies photos, côte à côte, sans aucune vérité : python -m labo.sim2.vrais <sortie.jpg> --cas moka_pot_d8_p00_v8,... --lectures nom=dossier@décalage ... [--nuit]

Une couleur est un groupe. Les couleurs d'une carte suivent celles de la première quand les zones se recouvrent."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from affinite_contexte.lecture import lire_exr, racine
from labo.sim2 import figures as F
from labo.sim2.planche import TEINTES
from labo.sim2.voir import tons


def photo(objet, tier, pose):
    d = racine() / "martine" / objet / "mvps" / tier if not objet.startswith("sphere") else None
    if d is None:
        return None
    im = sum(lire_exr(d / "images" / f"pose_{pose:02d}" / f"lighting_{j:02d}.exr") for j in range(0, 24, 3)) / np.array([1.255, 1.023, 0.723])
    m = np.asarray(Image.open(d / "masks" / f"pose_{pose:02d}.png").convert("L")) > 127
    return im * m[..., None], m


def carte(f, decalage):
    with np.load(f) as z:
        e, (h, w, q), o, cel = z["tous"][list(z["decalages"]).index(decalage)].astype(int), z["forme"], z["origine"], z["cellules"]
    g = np.full(h * w, -1)
    g[cel] = e
    return g.reshape(h, w), int(q), o


def suivre(e, ref):
    """Numéros de `e` changés pour ceux de `ref` qu'ils recouvrent le mieux."""
    from scipy.optimize import linear_sum_assignment

    m = (e >= 0) & (ref >= 0)
    k = max(e.max(), ref.max()) + 1
    M = np.zeros((k, k))
    np.add.at(M, (e[m], ref[m]), 1)
    i, j = linear_sum_assignment(-M)
    return np.where(e >= 0, np.array([dict(zip(i, j))[v] for v in range(k)])[e], -1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie")
    p.add_argument("--cas", type=lambda x: x.split(","))
    p.add_argument("--lectures", nargs="+")
    p.add_argument("--nuit", action="store_true")
    p.add_argument("--separer", type=Path, help="dossier où écrire aussi chaque carte seule, pour une page")
    a = p.parse_args()
    if a.nuit:
        F.FOND, F.ENCRE = (0, 0, 0), (243, 241, 234)
    lignes, titres = [], ["photo"]
    for l in a.lectures:
        titres.append(l.split("=")[0])
    for cas in a.cas:
        objet, tier, pose, _ = cas.rsplit("_", 3)
        cartes = []
        for l in a.lectures:
            d, _, dec = l.split("=")[1].partition("@")
            f = Path(d).expanduser() / f"{cas}.npz"
            cartes.append(carte(f, float(dec)) if f.exists() else None)
        ref, q, (y0, x0) = next(c for c in cartes if c)
        h, w = ref.shape
        r = photo(objet, tier, int(pose[1:]))
        if r is None:
            im = np.full((h, w, 3), 128, np.uint8)
        else:
            x = r[0][y0:y0 + h * q, x0:x0 + w * q]
            im = tons(x, float(np.quantile(x[r[1][y0:y0 + h * q, x0:x0 + w * q]].max(-1), 0.985)))
        ims = [im]
        for c in cartes:
            if c is None:
                ims.append(None)
                continue
            e = suivre(c[0], ref) if c[0] is not ref else ref
            t = np.full((*e.shape, 3), 0 if a.nuit else 235, np.uint8)
            t[e >= 0] = TEINTES[e[e >= 0] % len(TEINTES)]
            ims.append(t.repeat(q, 0).repeat(q, 1))
        if a.separer:
            a.separer.mkdir(parents=True, exist_ok=True)
            for n, x in zip(titres, ims):
                if x is not None:
                    Image.fromarray(x).resize((min(640, 2 * w * q), round(h * q * min(640, 2 * w * q) / (w * q))), Image.LANCZOS if n == "photo" else Image.NEAREST).save(a.separer / f"{objet}_{int(pose[1:]):02d}_{n}.{'jpg' if n == 'photo' else 'png'}", quality=86)
        lignes.append((f"{objet}\npose {int(pose[1:])}", ims))
    F.tableau(lignes, titres, a.sortie)

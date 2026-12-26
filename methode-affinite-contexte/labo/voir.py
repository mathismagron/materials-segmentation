"""Planche de compréhension : photo, vérité, carte au décalage voulu, régions de la sur-découpe aux appuis. Lit la vérité.

python -m labo.voir sortie.png <dossier de porte> <nom de cas>[@decalage] ...
"""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from labo.commun import *
from affinite_contexte.planches import TEINTES


def cache_de(nom):
    for c in (M / "caches", W / "caches_validation", RUNS / "caches"):
        if (c / f"{nom}.npz").exists():
            return c / f"{nom}.npz"
    raise FileNotFoundError(nom)


def cellules_en_image(nom, valeurs):
    """Valeur par cellule, posée sur les pixels de la vue recadrée."""
    with np.load(cache_de(nom)) as z:
        h, w, q = (int(x) for x in z["forme"])
        v = np.zeros((h * w, *valeurs.shape[1:]), valeurs.dtype)
        v[z["cellules"]] = valeurs
    return v.reshape(h, w, *valeurs.shape[1:])


def photo(nom):
    with np.load(cache_de(nom)) as z:
        h, w, q = (int(x) for x in z["forme"])
        m = z["mesures"].astype(np.float32).mean(1)
        im = np.ones((h * q, w * q, 3), np.float32)
        im[z["px"][:, 0], z["px"][:, 1]] = np.clip(m / np.quantile(m, 0.98, axis=0), 0, 1) ** 0.45
    return im


def accorder(p, t):
    """Couleurs : chaque groupe prend le numéro de la vraie matière qu'il recouvre le mieux, les autres un numéro libre."""
    from scipy.optimize import linear_sum_assignment
    a, b = np.unique(p), np.unique(t[t > 0])
    C = np.array([[((p == i) & (t == j)).sum() for j in b] for i in a])
    l, c = linear_sum_assignment(-C)
    vers, libre = {a[i]: b[j] for i, j in zip(l, c)}, iter(k for k in range(1, 99) if k not in b)
    return np.array([vers.get(k) if k in vers else next(libre) for k in a])[np.searchsorted(a, p)]


if __name__ == "__main__":
    sortie, dossier, *noms = sys.argv[1:]
    fig, ax = plt.subplots(len(noms), 3, figsize=(15, 4.6 * len(noms)), squeeze=False)
    for x, s in zip(ax, noms):
        nom, _, d = s.partition("@")
        d = float(d or 0.5)
        f = np.load((W / "portes" / dossier if not Path(dossier).is_absolute() else Path(dossier)) / f"{nom}__v8.npz")
        e = f["e"][int(np.argmin(abs(f["decalages"] - d)))].astype(int) + 1
        t = verites()[nom].astype(int)
        x[0].imshow(photo(nom)); x[0].set_title(nom, fontsize=9)
        x[1].imshow(TEINTES[cellules_en_image(nom, np.maximum(t, 0)) % len(TEINTES)], interpolation="nearest"); x[1].set_title(f"vérité K {len(np.unique(t[t > 0]))}", fontsize=9)
        x[2].imshow(TEINTES[cellules_en_image(nom, accorder(e, t)) % len(TEINTES)], interpolation="nearest")
        x[2].set_title(f"d {d} K {e.max()} note {noter(e, t):.2f}", fontsize=9)
        for a in x: a.axis("off")
    fig.tight_layout(); fig.savefig(sortie, dpi=75)

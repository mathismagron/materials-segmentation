"""Planches de contrôle : image, vérité et prédiction côte à côte. Lit la vérité, donc jamais utilisé par la méthode."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from donnees.evaluation import contingence
from scipy.optimize import linear_sum_assignment

from .notation import noter, verite
from .plan import cas

# Fond blanc, puis teintes distinctes : les huit premières suffisent presque toujours
TEINTES = np.array([[255, 255, 255], [42, 120, 214], [235, 104, 52], [27, 175, 122], [237, 161, 0], [232, 123, 164],
                    [74, 58, 167], [0, 131, 0], [227, 73, 72], [120, 120, 120], [160, 200, 240], [250, 190, 150],
                    [150, 220, 190], [250, 220, 140], [190, 180, 230], [90, 60, 30], [180, 180, 60]], np.uint8)


def _accorder(p, t):
    """Donne à chaque groupe prédit la couleur du matériau auquel il correspond le mieux."""
    m = (p > 0) & (t > 0) & (t < 255)
    table, ip, it = contingence(p[m], t[m])
    lignes, colonnes = linear_sum_assignment(-table)
    vers = {int(ip[a]): int(it[b]) for a, b in zip(lignes, colonnes)}
    libres = iter([k for k in range(1, 60) if k not in it])
    q = np.zeros_like(p)
    for k in np.unique(p[p > 0]):
        q[p == k] = vers.get(int(k)) or next(libres)
    return q


def _image(caches, nom, forme):
    im = np.ones((*forme, 3))
    chemin = Path(caches) / f"{nom}.npz"
    if chemin.exists():
        with np.load(chemin) as z:
            m = z["mesures"].astype(np.float32).mean(1)
            y, x = z["px"][:, 0] + z["origine"][0], z["px"][:, 1] + z["origine"][1]
        im[y, x] = np.clip(m / np.quantile(m, 0.97, axis=0), 0, 1) ** 0.45
    return im


def planche(dossier, caches, lignes, sortie):
    """`lignes` : objet[:pose[:vues[:recoloration]]]."""
    fig, axes = plt.subplots(len(lignes), 3, figsize=(12, 3.4 * len(lignes)), squeeze=False)
    for ax, spec in zip(axes, lignes):
        objet, pose, vues, recoloration = (spec.split(":") + ["", "", ""])[:4]
        pose, vues, recoloration = int(pose or 0), int(vues or 8), recoloration or None
        nom, _ = cas(objet, pose, vues, recoloration)
        with np.load(Path(dossier) / f"{nom}__v{vues}.npz") as z:
            p = z["carte"]
        t = verite(objet, pose)
        y, x = np.nonzero(p)
        c = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
        n = noter(dossier, objet, pose, vues, recoloration)
        ax[0].imshow(_image(caches, nom, p.shape)[c])
        ax[0].set_title(f"{objet}, pose {pose}, {vues} vue{'s' if vues > 1 else ''}" + (f", {recoloration}" if recoloration else ""),
                        fontsize=9)
        ax[1].imshow(TEINTES[np.where(t == 255, 0, t)[c] % len(TEINTES)], interpolation="nearest")
        ax[1].set_title(f"vérité, {n['Kt']} matériaux", fontsize=9)
        ax[2].imshow(TEINTES[_accorder(p, t)[c] % len(TEINTES)], interpolation="nearest")
        ax[2].set_title(f"prédiction, K = {n['K']}, ARI = {n['ari']:.3f}", fontsize=9)
        for a in ax:
            a.axis("off")
    fig.tight_layout()
    fig.savefig(sortie, dpi=80)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("lignes", nargs="+", help="objet[:pose[:vues[:recoloration]]]")
    p.add_argument("--caches", type=Path, default=Path("runs/caches"))
    a = p.parse_args()
    planche(a.dossier, a.caches, a.lignes, a.sortie)

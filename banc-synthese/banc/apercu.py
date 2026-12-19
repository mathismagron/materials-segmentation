"""Planche d'aperçu d'une pose rendue : image toutes LED, trois LED seules, matériau par pixel, albédo."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from banc.commun import lire_exr
from banc.verifier import verite_pose


def tonal(image, quantile=99.5):
    echelle = np.percentile(image[image > 0], quantile) if np.any(image > 0) else 1.0
    return np.clip(image / echelle, 0, 1) ** (1 / 2.2)


def planche(brut, k, sortie, titre=""):
    d = Path(brut) / f"pose_{k:02d}"
    v = verite_pose(Path(brut), k)
    ys, xs = np.nonzero(v["objet"] > 0)
    y0, y1, x0, x1 = max(ys.min() - 20, 0), ys.max() + 20, max(xs.min() - 20, 0), xs.max() + 20
    vues = [("toutes LED", tonal(lire_exr(d / "toutes.exr"))),
            *[(f"LED {j}", tonal(lire_exr(d / f"led_{j:02d}.exr"))) for j in (0, 13, 27)],
            ("matériau", v["materiau"]), ("albédo", np.clip(v["albedo"][..., :3], 0, 1) ** (1 / 2.2))]
    fig, axes = plt.subplots(1, len(vues), figsize=(3 * len(vues), 3.2))
    for ax, (nom, image) in zip(axes, vues):
        ax.imshow(image[y0:y1, x0:x1], cmap="tab10" if nom == "matériau" else None,
                  vmin=0 if nom == "matériau" else None, vmax=9 if nom == "matériau" else None,
                  interpolation="nearest")
        ax.set_title(nom)
        ax.axis("off")
    fig.suptitle(titre or f"{Path(brut).parent.name} pose {k}")
    fig.tight_layout()
    fig.savefig(sortie, dpi=80)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("brut")
    ap.add_argument("--pose", type=int, default=40)
    ap.add_argument("--sortie", required=True)
    ap.add_argument("--titre", default="")
    a = ap.parse_args()
    planche(a.brut, a.pose, a.sortie, a.titre)

"""Cartes côte à côte : photo, vérité, puis une colonne par lecture. python -m labo.planche2 dev2|validation <sortie.png> <cas,cas> <dossier>..."""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
from scipy.optimize import linear_sum_assignment

from affinite_contexte.lecture import lire_exr, racine
from labo.noter_lot2 import RUNS, base_de, noter

COULEURS = np.array([[0, 0, 0], *(np.array(plt.get_cmap("tab20").colors)[[0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 1, 3, 5, 7, 9, 11, 13, 15, 17, 19]])])

if __name__ == "__main__":
    lot, sortie, cas, *dossiers = sys.argv[1:]
    cas = cas.split(",")
    fig, ax = plt.subplots(len(cas), 2 + len(dossiers), figsize=(2.6 * (2 + len(dossiers)), 2.5 * len(cas)), squeeze=False)
    for l, c in zip(ax, cas):
        objet, tier, pose, _ = c.rsplit("_", 3)
        k, d = int(pose[1:]), racine() / base_de(lot, objet) / objet
        v = next(x for x in (d / "verite" / tier / f"pose_{k:02d}", d / "verite" / f"pose_{k:02d}") if (x / "materiau.png").exists())
        t = np.asarray(Image.open(v / "materiau.png")).astype(int) % 255
        im = sum(lire_exr(d / "mvps" / tier / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr") for j in range(0, 24, 4))
        y, x = np.nonzero(t)
        cadre = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
        im = im[cadre] / np.array([1.255, 1.023, 0.723])
        l[0].imshow(np.clip(im / np.percentile(im[t[cadre] > 0], 97), 0, 1) ** 0.45)
        l[1].imshow(COULEURS[t[cadre]], interpolation="nearest")
        l[0].set_ylabel(f"{objet} p{k}", fontsize=8)
        for a, s in zip(l[2:], dossiers):
            f = RUNS / s / f"{c}.npz"
            if not f.exists():
                continue
            with np.load(f) as z:
                e, (h, w, q), (y0, x0), cel = z["e"], z["forme"], z["origine"], z["cellules"]
            g = np.zeros((h * w), int)
            g[cel] = e + 1
            p = np.zeros_like(t)
            b = g.reshape(h, w).repeat(q, 0).repeat(q, 1)
            hh, ww = min(b.shape[0], t.shape[0] - y0), min(b.shape[1], t.shape[1] - x0)
            p[y0:y0 + hh, x0:x0 + ww] = b[:hh, :ww]
            m = np.zeros((p.max() + 1, max(20, t.max() + 1)))
            np.add.at(m, (p[t > 0], t[t > 0]), 1)
            i, j = linear_sum_assignment(-m[1:, 1:])
            table = {a_ + 1: b_ + 1 for a_, b_ in zip(i, j)}
            q_ = np.array([0] + [table.get(n, 20) for n in range(1, p.max() + 1)])[p] * (t > 0)
            a.imshow(COULEURS[q_[cadre]], interpolation="nearest")
            K, notes, dec = noter(f, base_de(lot, objet))
            n = notes[list(dec).index(0.5)]
            a.set_title(f"{n[0]:.2f}, K {n[1]} sur {K}", fontsize=8)
        for a in l:
            a.set_xticks([]), a.set_yticks([])
    for a, s in zip(ax[0][2:], dossiers):
        a.set_title(s.replace(lot + "_", "") + "\n" + a.get_title(), fontsize=8)
    fig.tight_layout()
    fig.savefig(sortie, dpi=70)

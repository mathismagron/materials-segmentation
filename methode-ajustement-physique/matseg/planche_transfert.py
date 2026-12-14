"""E040. Comparaison sur la même photo de moka_pot. Aucune prédiction n'est recalculée."""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import linear_sum_assignment

from matseg import etape_c
from matseg.transfert_pics import ABSOLU, SORTIE, charger_table, tirage


def planche():
    objet, n = "moka_pot_d8", 20000
    dossier = SORTIE / objet / str(n)
    stats = json.loads((dossier / "scores.json").read_text(encoding="utf-8"))
    t = charger_table(etape_c.table(objet))
    idx = tirage(t, n)
    with np.load(dossier / "reference.npz") as f:
        y = f["y"]
        if not np.array_equal(f["points"], t["points"][idx]):
            raise ValueError("Tirages incompatibles")
    # Sélection après notation, sans regarder les prédictions. Montrer les deux parties annotées.
    lignes = np.flatnonzero(np.isin(t["obs_point"], idx))
    poses, points = t["obs_pose"][lignes], np.searchsorted(idx, t["obs_point"][lignes])
    effectifs = [np.bincount(poses[y[points] == c], minlength=t["meta"]["n_poses"]) for c in (0, 1)]
    k = int(np.minimum(*effectifs).argmax())
    xy = t["obs_pixel"][lignes[poses == k]]
    x0, y0 = np.maximum(xy.min(0).astype(int) - 12, 0)
    x1, y1 = xy.max(0).astype(int) + 12
    photo = etape_c.image_pose(objet, t, k)[0][y0:y1, x0:x1]
    photo = np.clip(photo / np.percentile(photo, 99.5), 0, 1) ** (1 / 2.2)
    fig, axes = plt.subplots(2, 3, figsize=(11, 8))
    fig.subplots_adjust(left=.025, right=.975, bottom=.08, top=.865, hspace=.23, wspace=.06)
    fig.text(.04, .94, "Du métal au plastique sur une cafetière MARTINE", size=18, weight="bold", color="#163447")
    nb = f"{(y >= 0).sum():,}".replace(",", " ")
    fig.text(.04, .9, f"Pose {k} pour l’affichage   /   {nb} points annotés sur 20 000   /   En bas, E039 à seuil absolu sans pondération",
             size=10, color="#456278")
    methodes = [(None, "Photo"), ("e020_modes", "E020 F"), ("e037_angles", "E037"),
                (ABSOLU + "_x0.5", "Échelle × 0,5"), (ABSOLU, "Échelle × 1"), (ABSOLU + "_x1.5", "Échelle × 1,5")]
    for ax, (m, titre) in zip(axes.flat, methodes):
        ax.imshow(photo)
        if m:
            z = np.load(dossier / f"{m}.npy")
            # Appariement des couleurs pour l'affichage uniquement.
            tab = np.zeros((2, z.max() + 1), int)
            avis = y >= 0
            np.add.at(tab, (y[avis], z[avis]), 1)
            a, b = linear_sum_assignment(-tab)
            palette = np.full(tab.shape[1], "#be4bb2")
            palette[b] = np.array(["#12a8d1", "#ffae25"])[a]
            ax.scatter(xy[:, 0] - x0, xy[:, 1] - y0, c=palette[z[points[poses == k]]], s=2, linewidths=0)
            titre += f"   ·   mIoU {stats[m]['miou']:.3f}".replace(".", ",")
        ax.set_title(titre, size=11, color="#163447")
        ax.axis("off")
    fig.text(.5, .03, "Bleu et orange selon l’annotation approximative du métal et du plastique. Photo MARTINE, CC BY 4.0, doi.org/10.7910/DVN/2BEPEH.",
             ha="center", color="#456278", size=10)
    fig.savefig(SORTIE / "moka.png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    planche()

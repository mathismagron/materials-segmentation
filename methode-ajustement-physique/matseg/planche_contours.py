"""E044 et E045. Confiance et erreurs sur une même pose de la cafetière aux deux densités."""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

from matseg import etape_c
from matseg.bilan_contours import BASE, SORTIE
from matseg.mesures import charger_table
from matseg.plafond_contours import SORTIE as PLAFOND
from matseg.tous_les_points import tirage

OBJET = "moka_pot_d8"
ENCRE, GRIS = "#153448", "#476174"
CONFIANCE = np.array(["#ae8bfa", "#ffbe48", "#2dd9c3"])
MATERIAUX = np.array(["#30bced", "#ff9529"])


def vue(t, points, pose=None):
    """Pose de plus forte visibilité globale pour le premier tirage, puis même pose pour le second."""
    idx = tirage(t, len(points))
    if not np.array_equal(points, t["points"][idx]):
        raise ValueError("Tirages incompatibles")
    lignes = np.flatnonzero(np.isin(t["obs_point"], idx))
    if pose is None:
        pose = int(np.bincount(t["obs_pose"][lignes]).argmax())
    lignes = lignes[t["obs_pose"][lignes] == pose]
    return pose, t["obs_pixel"][lignes], np.searchsorted(idx, t["obs_point"][lignes])


def planche(racine=SORTIE):
    dossier = racine / "reel" / OBJET
    t = charger_table(etape_c.table(OBJET))
    fig, axes = plt.subplots(2, 3, figsize=(12, 8.5))
    fig.subplots_adjust(left=.035, right=.965, bottom=.14, top=.855, hspace=.26, wspace=.08)
    fig.text(.04, .944, "Sur la cafetière, la plupart des erreurs sont classées « sûres »",
             size=18, weight="bold", color=ENCRE)
    pose = None
    for ligne, n in zip(axes, (6000, 20000)):
        chemin = dossier / str(n)
        bilan = json.loads((chemin / "scores.json").read_text(encoding="utf-8"))
        detail = json.loads((PLAFOND / f"moka_pot_{n}.json").read_text(encoding="utf-8"))
        with np.load(chemin / "cartes.npz") as f:
            pose, xy, i = vue(t, f["points"], pose)
            if n == 6000:
                photo = etape_c.image_pose(OBJET, t, pose)[0]
                x0, y0 = np.floor(xy.min(0) - 18).astype(int)
                x1, y1 = np.ceil(xy.max(0) + 18).astype(int)
                photo = np.clip(photo / np.percentile(photo[y0:y1, x0:x1], 99.5), 0, 1) ** (1 / 2.2)
                fig.text(.04, .905, f"MARTINE   /   Pose {pose}   /   La segmentation utilise les 84 poses. "
                         "La mIoU est mesurée sur les points annotés de l’objet entier.", size=10, color=GRIS)
            classe = f["expose"].astype(int) + f["sur"].astype(int)
            if bilan["methodes"][BASE]["k_tous"] != 2:
                raise ValueError("La palette de cette planche suppose les deux groupes de la cafetière")
            taille = 5 if n == 6000 else 2
            for ax, nom, titre in zip(ligne, (None, BASE, "erreurs"), ("Confiance", "Partition E042", "Erreurs figées")):
                ax.imshow(.53 * photo)
                loc = xy
                if nom == "erreurs":
                    y, z = f["y"], f[BASE]
                    avis = y >= 0
                    if (y[avis] == z[avis]).mean() < .5:
                        z = 1 - z
                    faux = avis & (z != y) & f["sur"]
                    loc, couleurs = xy[faux[i]], "#ff4971"
                    titre += f"   ·   {detail['erreurs']['surs']:,} sur {sum(detail['erreurs'].values()):,}".replace(",", " ")
                elif nom:
                    couleurs = MATERIAUX[f[nom][i]]
                    titre += f"   ·   mIoU {bilan['methodes'][nom]['miou']:.4f}".replace(".", ",")
                else:
                    couleurs = CONFIANCE[classe[i]]
                    titre += f"   ·   {n:,} points".replace(",", " ")
                ax.scatter(*loc.T, c=couleurs, s=taille, linewidths=0)
                ax.set(xlim=(x0, x1), ylim=(y1, y0))
                ax.set_title(titre, size=11, color=ENCRE)
                ax.axis("off")
    legende = ("Sans exposition", "Exposé, douteux", "Sûr selon la marge", "Groupe 1", "Groupe 2", "Erreur figée")
    symboles = [Line2D([], [], marker="o", linestyle="", color=c) for c in [*CONFIANCE, *MATERIAUX, "#ff4971"]]
    fig.legend(symboles, legende, loc="lower center", bbox_to_anchor=(.5, .072), ncol=6,
               handletextpad=.2, frameon=False, labelcolor=ENCRE, fontsize=10)
    fig.text(.5, .05, "Le seuil de confiance est conventionnel. L’annotation métal et plastique est approximative. "
             "La soupape est exclue du score.", ha="center", color=GRIS, size=9)
    fig.text(.5, .025, "Photo MARTINE, CC BY 4.0, doi.org/10.7910/DVN/2BEPEH. Somme des éclairages et points projetés.",
             ha="center", color=GRIS, size=9)
    fig.savefig(PLAFOND / "confiance_moka.png", dpi=135)
    plt.close(fig)


if __name__ == "__main__":
    planche()

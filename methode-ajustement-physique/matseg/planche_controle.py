"""Comparaison des deux orientations sur les nuages d'E036 et E037, une fois les calculs terminés."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matseg import banc_exr, pics
from matseg import controle_couleur as cc
from matseg.noter_exr import scores

ENCRE = "#153149"
SECONDAIRE = "#49657a"
COULEURS = np.array(["#007974", "#e6922b", "#9d5492", "#4266a2"])


def planche():
    fig, axes = plt.subplots(4, 5, figsize=(12, 9.5))
    fig.subplots_adjust(left=.126, right=.985, bottom=.102, top=.827, wspace=.1, hspace=.36)
    fig.text(.038, .942, "La frontière suit-elle le changement de matière ?", fontsize=20, color=ENCRE, weight="bold")
    fig.text(.038, .900, "Deux plastiques simulés sur chaque objet. Seule l’orientation du plan de séparation change entre les deux lignes.",
             color=SECONDAIRE, fontsize=11)
    for ax, titre in zip(axes[0], ("Vérité", "Position seule", "E018 · Morceaux", "E016 · Ajustement", "E037 · Angles")):
        fig.text(ax.get_position().x0 + ax.get_position().width / 2, .85, titre, color=ENCRE, ha="center",
                 weight="bold", fontsize=11)

    for j, objet in enumerate(banc_exr.GEOMETRIES_CONTROLE):
        source = cc.SORTIE_ETENDUE / objet
        essai = Path("runs/E037") / objet
        p = np.load(source / "points.npy")
        if not np.array_equal(p, np.load(essai / "points.npy")):
            raise ValueError(f"Tirages incompatibles pour {objet}")
        x = p - p.mean(0)
        xy = x @ np.linalg.svd(x, full_matrices=False)[2][:2].T
        position, _ = pics.decouper(p)
        for i, scene in enumerate(("deux_matieres", cc.TRANSVERSE)):
            ligne = axes[2 * j + i]
            milieu = ligne[0].get_position().y0 + ligne[0].get_position().height / 2
            fig.text(.038, milieu + .008, ("Facettes", "Rocher")[j], color=ENCRE, fontsize=12, weight="bold")
            fig.text(.038, milieu - .018, ("Plan 1", "Plan 2")[i], color=SECONDAIRE, fontsize=11)
            y = cc.matiere(p, scene)
            series = (y, position, np.load(source / scene / "A_e018.npy"), np.load(source / scene / "A_e016.npy"),
                      np.load(essai / scene / "A_e037_angles.npy"))
            for col, (ax, z) in enumerate(zip(ligne, series)):
                stats, labels = scores(y, z, np.ones(len(y), bool))
                ax.scatter(*xy.T, c=COULEURS[labels], s=2.2, linewidths=0, alpha=.77)
                ax.set_aspect("equal", adjustable="datalim")
                ax.set_axis_off()
                texte = "2 matières" if not col else f"ARI {stats['ari']:.3f}".replace(".", ",")
                if stats["k"] == 1:
                    texte = "1 groupe   ·   ARI 0"
                ax.text(.5, -.08, texte, ha="center", color=SECONDAIRE, fontsize=10, transform=ax.transAxes)
    fig.text(.038, .044, "Palette A   /   6 000 points par objet projetés sur les deux axes principaux   /   Les couleurs indiquent les groupes appariés à la vérité.",
             color=SECONDAIRE, fontsize=10)
    fig.text(.038, .020, "L’ARI mesure l’accord sur tous les points, y compris ceux jamais vus. Le témoin par position impose deux groupes.",
             color=SECONDAIRE, fontsize=10)
    fig.savefig(cc.SORTIE_ETENDUE / "comparaison.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    planche()

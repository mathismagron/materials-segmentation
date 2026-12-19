"""E056. Comparaison après notation, une vue orthographique de chaque nuage."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
import numpy as np
from scipy.optimize import linear_sum_assignment

from matseg import etape_c
from matseg.etape_c import MOKA_AXE
from matseg.noter_ouverte import reference_banc

SORTIE = Path("runs/E056")
COULEURS = np.array([to_rgb(c) for c in ("#2786B5", "#EF9F36", "#39AE87", "#9B74DC", "#D95883", "#875943")])
ENCRE = "#142D43"


def comparer(dossier, objet):
    a = np.load(SORTIE/dossier/"partition.npz")
    p, z = a["points"], a["labels"]
    if objet == "ellipsoide":
        y = np.load(SORTIE/"inedit/reference.npz")["y"]
        haut = np.array([0., 0., 1.])
    elif objet == "moka_pot":
        y, haut = etape_c.verite_moka(p), MOKA_AXE
    else:
        y = reference_banc(Path(dossier).name, a["ids"], p)
        haut = MOKA_AXE
    t = np.zeros((int(y.max())+1, int(z.max())+1))
    ok = y >= 0
    np.add.at(t, (y[ok], z[ok]), 1)
    iou = t/np.maximum(t.sum(0)+t.sum(1)[:, None]-t, 1)
    i, j = linear_sum_assignment(-iou)
    association = np.full(t.shape[1], len(t))
    association[j] = i
    couleurs = COULEURS[y]
    couleurs[~ok] = to_rgb("#FAE3AE")
    pred = association[z]
    erreur = np.where((y == pred)[:, None], to_rgb("#CDDAE3"), to_rgb("#D92943"))
    erreur[~ok] = to_rgb("#FAE3AE")
    droite = np.cross(haut, np.array([0., 1., -1.]))
    droite /= np.linalg.norm(droite)
    vers = np.cross(droite, haut)
    cam = .3*vers+.954*haut if objet == "s03_croisement" else .94*vers+.34*haut
    repere = np.stack([droite, np.cross(cam, droite), cam], 1)
    coord = (p-p.mean(0)) @ repere
    ordre = coord[:, 2].argsort()
    if objet != "moka_pot":
        ordre = ordre[(a["normales"][ordre] @ cam) > 0]
    ombre = np.clip(.72+.32*(a["normales"] @ (.7*cam+.3*haut-.25*droite)), .5, 1.)
    return coord[ordre], [(c*ombre[:, None])[ordre] for c in (couleurs, COULEURS[pred], erreur)], iou[i,j].sum()/len(t), t.shape


def planche():
    lignes = [("inedit/original", "ellipsoide", "Ellipsoïde inédit", "Simulation • 48 poses"),
              ("hybride/s03_croisement_d8_6000", "s03_croisement", "Couleurs croisées", "Blender • 84 poses"),
              ("hybride/s06a_reflets_d8_6000", "s06a_reflets", "Cinq finitions", "Blender • 84 poses"),
              ("hybride/moka_pot_d8_50000", "moka_pot", "Cafetière", "Photos • contrôle E037")]
    fig = plt.figure(figsize=(11, 12), facecolor="white")
    def texte(x, y, s, taille, couleur=ENCRE, gras=False, align="left"):
        fig.text(x, y, s, fontsize=taille, color=couleur, weight="bold" if gras else "normal",
                 ha=align, va="center")
    texte(.045, .963, "Segmentation sans nombre de matériaux fourni", 22, gras=True)
    texte(.045, .928, "6 000 points par objet   /   Une vue du nuage   /   Scores calculés sur toute la surface annotée", 11, "#476175")
    for x, nom in zip([.385, .625, .865], ["Référence", "Prédiction", "Désaccords"]):
        texte(x, .88, nom, 13, gras=True, align="center")
    for r, (dossier, objet, titre, detail) in enumerate(lignes):
        centre = .765-.193*r
        xyz, series, score, (k, khat) = comparer(dossier, objet)
        texte(.045, centre+.044, titre, 13, gras=True)
        texte(.045, centre+.019, detail, 10, "#476175")
        texte(.045, centre-.016, f"{khat} groupes trouvés sur {k}", 10)
        texte(.045, centre-.042, f"mIoU   {score:.3f}".replace(".", ","), 12, "#14715E", True)
        for x, couleur in zip([.385, .625, .865], series):
            ax = fig.add_axes([x-.114, centre-.086, .228, .172])
            ax.scatter(*xyz[:, :2].T, s=14 if objet == "moka_pot" else 23, c=couleur, linewidth=0)
            ax.set_aspect("equal")
            ax.set_axis_off()
        fig.add_artist(plt.Line2D([.045, .955], [centre+.095]*2, color="#DCE5EB", lw=1))
    texte(.045, .063, "Rouge = erreur après appariement des groupes. Beige = zone sans annotation fiable.", 10, "#476175")
    texte(.045, .039, f"Référence de la cafetière ({etape_c.VERITE_MOKA}). Les couleurs représentent les groupes.", 10, "#476175")
    fig.savefig(SORTIE/"comparaison.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    etape_c.option_verite(ap)
    etape_c.choisir_verite(ap.parse_args())
    planche()

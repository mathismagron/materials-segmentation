"""Visualiser les points déjà segmentés. La correspondance des couleurs sert uniquement à l'affichage."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
import numpy as np
from scipy.optimize import linear_sum_assignment

from matseg.confirmation import SORTIE
from matseg.explorer_s28 import references

ENCRE = "#153451"
GRIS = "#49657B"
PALETTE = ("#287DB7", "#EC672B", "#488A56", "#D7A72B", "#7959BA", "#21A7A4", "#BF4278",
           "#774E43", "#97BF46", "#6371D5", "#C94C44", "#745E9D", "#96702E", "#1491A1",
           "#D85DBE", "#64C288")
SUPPLEMENT = ("#9C53AD", "#DDA329", "#269876", "#C34860", "#726BDE")


def colorer(y, z):
    """Appariement un à un par IoU, comme pour le score de la méthode."""
    ok = y >= 0
    _, vrai = np.unique(y[ok], return_inverse=True)
    _, pred = np.unique(z, return_inverse=True)
    t = np.zeros((vrai.max()+1, pred.max()+1))
    np.add.at(t, (vrai, pred[ok]), 1)
    i, j = linear_sum_assignment(-t/(t.sum(1, keepdims=True)+t.sum(0)-t))
    palette = np.array([to_rgb(SUPPLEMENT[k % len(SUPPLEMENT)]) for k in range(t.shape[1])])
    palette[j] = [to_rgb(PALETTE[k % len(PALETTE)]) for k in i]
    couleurs = palette[pred]
    couleurs[~ok] = to_rgb("#BFC8CF")
    return couleurs


def projeter(p, objet):
    if objet == "moka":
        horizontal = np.array([.928, .263, -.264])
        haut = np.array([-.105, .865, .491])
    else:
        horizontal = np.array([-.675, .518, -.526])
        haut = np.array([.553, .826, .105])
    profondeur = np.cross(horizontal, haut)
    return (p-p.mean(0)) @ np.stack([horizontal, haut-.28*profondeur, profondeur+.28*haut]).T


def dessiner():
    fig = plt.figure(figsize=(16, 11), facecolor="white")

    def texte(x, y, s, taille=11, gras=False, couleur=ENCRE, align="left"):
        fig.text(x, y, s, ha=align, va="center", color=couleur, fontsize=taille,
                 weight="bold" if gras else "normal")

    texte(.037, .958, "Regroupement des signatures sur les photos MARTINE", 22, True)
    texte(.037, .918, "Chaque colonne utilise les mêmes points. Les scores portent sur toute la surface, y compris les faces cachées.", 13, couleur=GRIS)
    colonnes = [("e061", "E061   Modes"), ("pics", "E037   Pics"), ("e065", "E065   Vues"),
                ("e066", "E066   Fusion"), ("reference", "Annotation relue")]
    for j, (_, titre) in enumerate(colonnes):
        texte(.13+.185*j, .862, titre, 13, True, align="center")
    for ligne, (s, nom, cle, titre) in enumerate([
        ("densite", "moka_pot_d8", "moka", "Cafetière   /   20 000 points"),
        ("reserve", "moka_pot_d8", "moka", "Cafetière   /   6 000 points réservés"),
        ("densite", "sneakers_d4", "sneakers", "Chaussure   /   20 000 points")]):
        dossier = SORTIE/s
        bilan = json.loads((dossier/"bilan.json").read_text())[cle]
        with np.load(dossier/f"{nom}.npz") as r:
            p = r["points"]
            y = references(nom, p, r["ids"])[cle]
            x, h, d = projeter(p, cle).T
            ordre = d.argsort()
            haut = .818-.247*ligne
            texte(.037, haut, titre, 11, True, GRIS)
            for col, (m, _) in enumerate(colonnes):
                centre = .13+.185*col
                ax = fig.add_axes([centre-.088, haut-.183, .176, .172])
                ax.axis("off")
                ax.set_aspect("equal")
                couleurs = colorer(y, y if m == "reference" else r[m])
                intensite = .80+.20*(d-d.min())/np.ptp(d)
                ax.scatter(x[ordre], h[ordre], c=(couleurs*intensite[:, None])[ordre],
                           s=15 if s == "reserve" else 7, lw=0)
                if m == "reference":
                    legende = f"{bilan['e066']['cible']} matières notées"
                else:
                    b = bilan[m]
                    legende = f"{b['k']} gr.     {b['miou']:.3f}   /   {b['ari']:.3f}".replace(".", ",").replace("gr,", "gr.")
                texte(centre, haut-.198, legende, 11, m == "e066", align="center")
    texte(.037, .069, "Lecture des scores     Nombre de groupes, puis mIoU / ARI. Le laiton de la cafetière est exclu des scores et affiché en gris.", 11, couleur=GRIS)
    texte(.037, .038, "Les couleurs sont appariées après la prédiction. Sur la deuxième ligne, la fusion échoue et laisse cinq groupes.", 11, couleur=GRIS)
    fig.savefig(SORTIE/"comparaison.png", dpi=125)
    plt.close(fig)


if __name__ == "__main__":
    dessiner()

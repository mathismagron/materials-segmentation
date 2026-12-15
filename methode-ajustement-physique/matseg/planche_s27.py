"""Comparaison E056 et E061. Résultats de développement et contrôles réservés."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

DOSSIER = Path("runs/E061")
ENCRE, GRIS = "#162F44", "#4D6475"
BASE, GAIN, RECUL = "#8195A6", "#087864", "#C44827"


def nombre(x):
    return f"{x:.3f}".replace(".", ",")


def donnees():
    dev = json.loads((DOSSIER/"stabilite/developpement/bilan.json").read_text())
    reserve = json.loads((DOSSIER/"reserve/bilan.json").read_text())
    noms = {"s00_sphere_brillante": "Sphère brillante", "s01_sphere_coupee": "Sphère coupée",
            "s02a_tache_3": "Tache de 3 %", "s02b_tache_10": "Tache de 10 %",
            "s02c_bande": "Bande de 3 mm", "s03_croisement": "Couleurs croisées",
            "s06a_reflets": "Cinq finitions", "s07_bol": "Bol"}
    lignes = []
    for scene, nom in noms.items():
        v = dev[f"{scene}_d8_6000/banc"]
        lignes.append((nom, v["base"]["miou"], v["confiance_opposition"]["miou"]))
    tests = []
    for k, v in reserve.items():
        objet, scene = k.split("/")
        nom = {"rock_d8": "Roche", "lego_d8": "Briques", "moka_pot_d8": "Cafetière"}[objet]
        coupe = "transverse" if scene.endswith("transverse") else "courbe"
        tests.append((f"{nom}, {coupe}", *[np.mean(list(v[m]["ari_matiere"].values())) for m in ("base", "e061")]))
    return lignes, tests


def planche():
    fig = plt.figure(figsize=(13, 9.5), facecolor="white")

    def texte(x, y, s, taille=11, couleur=ENCRE, gras=False, align="left"):
        fig.text(x, y, s, ha=align, va="center", color=couleur, fontsize=taille,
                 weight="bold" if gras else "normal")

    def panneau(y, titre, description, lignes):
        texte(.05, y, titre, 15, gras=True)
        texte(.05, y-.034, description, 10.5, GRIS)
        for x, nom in ((.752, "E056"), (.842, "E061"), (.942, "Écart")):
            texte(x, y-.034, nom, 10, GRIS, True, "right")
        h = .039*len(lignes)
        haut = y-.058
        ax = fig.add_axes([.294, haut-h, .377, h])
        ax.set_xlim(0, 1)
        ax.set_ylim(len(lignes)-.5, -.5)
        ax.axis("off")
        for t in (0., .25, .5, .75, 1.):
            ax.axvline(t, color="#D9E3EA", linewidth=1)
        for i, (nom, a, b) in enumerate(lignes):
            cy = haut-.039*(i+.5)
            couleur = GAIN if b >= a else RECUL
            ax.plot([a, b], [i, i], lw=3, color=couleur)
            ax.scatter(a, i, s=46, color=BASE, clip_on=False, zorder=3)
            ax.scatter(b, i, s=62, color=couleur, edgecolor="white", linewidth=.7, clip_on=False, zorder=4)
            texte(.05, cy, nom)
            texte(.752, cy, nombre(a), couleur=GRIS, align="right")
            texte(.842, cy, nombre(b), gras=True, align="right")
            texte(.942, cy, ("+" if b >= a else "−")+nombre(abs(b-a)), 11, couleur, True, "right")

    lignes, tests = donnees()
    texte(.05, .949, "Le gain sur le banc vient surtout du bol et de la sphère brillante", 19, gras=True)
    texte(.05, .906, "Même Transformer et mêmes observations. Seuls le choix des groupes et la propagation changent.", 12, GRIS)
    panneau(.843, "Développement   /   mIoU sur les rendus Blender",
            "Les quatre autres scènes restent à 1,000 avec les deux méthodes.", lignes)
    panneau(.413, "Vérification réservée   /   ARI contre les deux matières simulées",
            "Moyenne des quatre acquisitions par forme et par coupe.", tests)
    texte(.05, .092, "Les deux graphiques vont de 0 à 1. Le point gris correspond à E056. Les reculs apparaissent en orange.", 10, GRIS)
    texte(.05, .059, "Les simulations réservées utilisent les formes de MARTINE. Sur les photos de la chaussure, la mIoU recule de 0,023 à 0,019.", 10, GRIS)
    fig.savefig(DOSSIER/"comparaison.png", dpi=125)
    plt.close(fig)


if __name__ == "__main__":
    planche()

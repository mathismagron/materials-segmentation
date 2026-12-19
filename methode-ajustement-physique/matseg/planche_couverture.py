"""E059. Trois contrôles de la découverte de centres, sur les mêmes points."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
import numpy as np
from scipy.optimize import linear_sum_assignment

from matseg.couverture_ouverte import SORTIE
from matseg.mesures import racine
from matseg.noter_ouverte import mesurer, reference_banc
from matseg.partition_ouverte import unitaire

ENCRE = "#172F46"
GRIS = "#476279"
PALETTE = np.array([to_rgb(x) for x in ("#3386B8", "#F5AB30", "#38A77F", "#8258AD", "#D65953", "#8B989D")])


def apparier(y, z):
    t = np.zeros((y.max()+1, z.max()+1))
    np.add.at(t, (y, z), 1)
    i, j = linear_sum_assignment(-t / np.maximum(1, t.sum(0)+t.sum(1)[:, None]-t))
    indice = np.full(t.shape[1], -1)
    indice[j] = i
    return indice[z]


def planche():
    lignes = [("s00_sphere_brillante", "Sphère brillante", "Une finition"),
              ("s02c_bande", "Bande de 3 mm", "Deux finitions"),
              ("s06a_reflets", "Deux métaux", "Cinq finitions au total")]
    fig = plt.figure(figsize=(12, 9.5), facecolor="white")

    def texte(x, y, s, taille, centre=False, gras=False):
        fig.text(x, y, s, fontsize=taille, weight="bold" if gras else "normal",
                 color=ENCRE if gras else GRIS, va="center", ha="center" if centre else "left")

    texte(.04, .952, "Quels points peuvent proposer un groupe de matériau ?", 20, gras=True)
    texte(.04, .909, "Transformer moyen  /  6 000 points par scène  /  Seule la sélection des candidats change.", 12)
    colonnes = [.293, .485, .677, .869]
    for x, titre in zip(colonnes, ["Vérité terrain", "E056", "À 1,5°", "À 1,5° avec saturation"]):
        texte(x, .852, titre, 11, True, True)
    for ligne, (scene, titre, description) in enumerate(lignes):
        nom = scene+"_d8_6000"
        with np.load(SORTIE/"premiere"/f"{nom}.npz") as r, np.load(SORTIE/"saturation"/f"{nom}.npz") as s:
            for k in ("points", "ids"):
                np.testing.assert_array_equal(r[k], s[k])
            p = r["points"]
            y = reference_banc(nom, r["ids"], p)
            series = (y, r["base"], r["proche"], s["labels"])
            n = np.load(racine()/"derived/mesures/synthetic-cluster"/nom/"normales.npy")[r["ids"]]
        haut = unitaire(np.array([.03, .746, .665]))
        if scene == "s02c_bande":
            haut = np.linalg.eigh(np.cov(p[y == 1].T))[1][:, 0]
        cam = unitaire(np.cross(haut, [0., 1., 0.]))
        xyz = (p-p.mean(0)) @ np.stack([np.cross(haut, cam), haut, cam], 1)
        ordre = xyz[:, 2].argsort()
        ordre = ordre[(n[ordre] @ cam) > 0]
        eclairage = np.clip(.64 + .38*(n @ (cam+.3*haut)), .45, 1)
        cy = .732 - ligne*.239
        texte(.04, cy+.012, titre, 12, gras=True)
        texte(.04, cy-.017, description, 10)
        for j, (cx, z) in enumerate(zip(colonnes, series)):
            ax = fig.add_axes([cx-.09, cy-.085, .18, .18])
            couleurs = PALETTE[apparier(y, z)]*eclairage[:, None]
            ax.scatter(*xyz[ordre, :2].T, s=14, c=couleurs[ordre], linewidth=0)
            ax.set_aspect("equal")
            ax.set_axis_off()
            if j:
                score = mesurer(y, z)
                texte(cx, cy-.096, f"mIoU   {score['miou']:.3f}".replace(".", ","), 10, True, True)
        fig.add_artist(plt.Line2D([.04, .96], [cy-.117]*2, color="#DCE5EB", lw=1))
    texte(.04, .086, "Chaque vue montre la face visible du nuage. La mIoU mesure la surface entière après appariement des groupes.", 10)
    texte(.04, .055, "Gris = groupe en trop. À droite, le drapeau de saturation peut rendre un point candidat sans utiliser sa valeur saturée.", 10)
    fig.savefig(SORTIE/"comparaison.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    planche()

"""E018. Carte de même aire des positions miroir sur la sphère coupée."""
import json
import os
import tarfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

from controle_pics import positions, sphere, unitaire


def carte():
    nom = "s01_sphere_coupee"
    dossier = Path("runs/E018_controle_pics")
    mesures = json.loads((dossier / f"{nom}.json").read_text(encoding="utf-8"))["mesures"]
    with tarfile.open(Path(os.environ["MATERIALS_SEG_DATA"]) / "cluster/banc.tar") as archive:
        desc, centre, rayon, axe = sphere(archive, nom)
    # Hauteur sur l'axe de la coupe et longitude. Aire proportionnelle à d(hauteur) × d(longitude).
    u = unitaire(np.cross(axe, [0, 0, 1]))
    v = np.cross(axe, u)
    poses = np.array([m["pose"] for m in mesures])
    points = {k: positions(desc, k, centre, rayon)[0] for k in np.unique(poses)}
    p = np.array([points[m["pose"]][m["led"]] for m in mesures]) - centre
    longitude = np.rad2deg(np.arctan2(p @ v, p @ u))
    hauteur = p @ axe
    utilisable = np.array(["rapport" in m and m["zone"] != "bord" for m in mesures])
    pic = np.array([m.get("rapport", 0) >= 3 for m in mesures])
    assert np.array_equal(hauteur[utilisable] > 0, np.array([m["zone"] == "brillant" for m in mesures])[utilisable])

    encre, gris, orange, bleu = "#122e40", "#465d6c", "#bc480d", "#136398"
    fig = plt.figure(figsize=(12, 6.4), facecolor="white")
    fig.text(.064, .915, "Où les LED permettent-elles de voir un reflet ?", size=21, weight="bold", color=encre)
    fig.text(.064, .853, "Une sphère de couleur uniforme, deux finitions de même aire. Chaque point représente un couple vue et LED.",
             size=12, color=gris)
    for i, (titre, sel) in enumerate([("Une vue  ·  pose 70", poses == 70), ("Douze vues  ·  ensemble du test", poses >= 0)]):
        a = fig.add_axes([.065 + .483*i, .287, .414, .433])
        a.set_title(titre, loc="left", color=encre, fontsize=14, fontweight="bold", pad=14)
        a.axhspan(6, rayon, color="#fff4e8")
        a.axhspan(-rayon, -6, color="#edf5fb")
        a.axhspan(-6, 6, color="#f0f2f3")
        a.axhline(0, color="#98a5ac", lw=1, ls="--")
        for haut, lib, y in ((True, "Côté brillant", .63), (False, "Côté mat", .37)):
            zone = utilisable & sel & ((hauteur > 0) == haut)
            n = int(np.sum(pic & zone))
            a.text(.98, y, f"{lib}   {n} / {zone.sum()} avec pic", transform=a.transAxes, ha="right", va="center",
                   fontsize=10, color=encre, bbox=dict(facecolor="white", alpha=.92, edgecolor="none", pad=3))
        for masque, c, marque in ((pic, orange, "o"), (~pic, bleu, "s")):
            zone = utilisable & sel & masque
            a.scatter(longitude[zone], hauteur[zone], s=27, c=c, marker=marque, lw=.5, edgecolors="white")
        a.set(xlim=(-180, 180), ylim=(-rayon, rayon), xticks=[-180, -90, 0, 90, 180], yticks=[-50, -25, 0, 25, 50])
        a.set_xlabel("Longitude (°)", color=gris, fontsize=10)
        if i == 0:
            a.set_ylabel("Hauteur (mm)", color=gris, fontsize=10)
        a.tick_params(labelsize=9, colors=gris, length=0, pad=5)
        for s in a.spines.values():
            s.set_visible(False)
    legende = [Line2D([], [], marker=m, color=c, linestyle="none", markersize=8, label=l)
               for m, c, l in (("o", orange, "Pic dans les deux demi-rendus"), ("s", bleu, "Pas de pic confirmé"),
                               ("s", "#dce1e4", "Bande écartée à ±6 mm de la coupe"))]
    fig.legend(handles=legende, ncol=3, loc="center", bbox_to_anchor=(.5, .15), frameon=False, labelcolor=encre, fontsize=11)
    fig.text(.064, .048, "E018   /   Projection à aire égale. Le fond indique la vérité terrain. Les zones vides ne sont pas classées par ce test.",
             size=10, color=gris)
    fig.savefig(dossier / "couverture.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    carte()

"""Visualisation après évaluation. Les vues illustrent les résultats globaux sur le nuage de points."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
from scipy.spatial import cKDTree

from matseg.banc_exr import DOSSIER, CORRIGE, NOMS, entrees
from matseg.noter_exr import scores, verite

COULEURS = ["#245783", "#f39831", "#a0468e", "#6db9c4", "#826447", "#50586a"]
ENCRE = "#142e43"


def projection(nom, y, d, res=390):
    """Vue réelle du banc qui montre le plus de points de la classe la moins visible des deux."""
    p = d["p"]
    freq = np.bincount(d["pose"]*2 + y[d["point"]], minlength=168).reshape(-1, 2)
    k = int(freq.min(1).argmax())
    _, _, _, _, rayons, cam, poses, _ = entrees(nom)
    c, r = np.array(poses[k]["C"]), np.array(poses[k]["R"])
    local = (p - c) @ r
    image = local[:, :2] / local[:, 2:]
    centre = (image.max(0)+image.min(0))/2
    demi = np.ptp(image, axis=0).max()*.525
    u, v = np.meshgrid(*[np.linspace(x-demi, x+demi, res) for x in centre])
    directions = np.stack([u.ravel(), v.ravel(), np.ones(u.size)], axis=1) @ r.T
    origine = np.tile(c, (u.size, 1))
    points, pixels, _ = rayons.intersects_location(origine, directions, multiple_hits=False)
    idx = cKDTree(p).query(points)[1]
    ombre = np.clip(.85 - .17*(d["n"][idx] @ r[:, 1]) - .11*(d["n"][idx] @ r[:, 2]), .6, 1.05)
    couleurs = np.array([matplotlib.colors.to_rgb(x) for x in COULEURS])

    def carte(labels):
        a = np.ones((u.size, 3))
        a[pixels] = np.clip(couleurs[labels[idx]] * ombre[:, None], 0, 1)
        return a.reshape(res, res, 3)
    return k, carte


def planche():
    fig = plt.figure(figsize=(12, 8.6), facecolor="white")
    fig.text(.055, .935, "Séparer deux finitions de même couleur", fontsize=22, weight="bold", color=ENCRE)
    fig.text(.055, .887, "84 vues et 30 LED par objet   /   6 000 points par surface   /   Nombre de groupes estimé",
             color="#456579", fontsize=12)
    for col, titre in enumerate(["Référence", "E016  ·  Ajustement", "E019  ·  Pics locaux", "E020  ·  Pics vérifiés"]):
        fig.text(.225 + col*.21, .805, titre, color=ENCRE, fontsize=12, ha="center", weight="bold")
    for ligne, nom in enumerate(NOMS[:2]):
        y = verite(nom)
        with np.load(DOSSIER / nom / "mesures.npz") as f:
            d = {cle: f[cle] for cle in ["p", "n", "pose", "point", "vus"]}
        k, carte = projection(nom, y, d)
        bas = .507 - .345 * ligne
        fig.text(.031, bas+.16, ["Sphère", "Tache\nde 3 %"][ligne], color=ENCRE, fontsize=12, weight="bold")
        fig.text(.031, bas+.115, f"Pose {k}", color="#526f84", fontsize=10)
        for col, methode in enumerate([None, "e016", "pics", "verifies"]):
            centre = .225+col*.21
            a = fig.add_axes([centre-.093, bas, .186, .26])
            if methode:
                z = np.load(CORRIGE / nom / (methode+".npy"))
                s, labels = scores(y, z, d["vus"])
                groupe = "groupe" if s["k"] == 1 else "groupes"
                texte = f'{s["k"]} {groupe}   ·   ARI {s["ari"]:.3f}'.replace(".", ",")
            else:
                labels, texte = y, "2 matériaux"
            a.imshow(carte(labels))
            a.set_axis_off()
            fig.text(centre, bas-.025, texte, ha="center", fontsize=11, color=ENCRE)
    leg = [Patch(color=c, label=l) for c, l in zip(COULEURS, ["Mat", "Brillant", "Groupe supplémentaire"])]
    fig.legend(handles=leg, bbox_to_anchor=(.52,.083), loc="center", ncol=3, frameon=False, labelcolor=ENCRE, fontsize=11)
    fig.text(.5, .023, "Une vue choisie après calcul par objet. Couleurs appariées sur tout le nuage. Affichage par plus proche point.",
             ha="center", color="#486578", fontsize=10)
    fig.savefig(CORRIGE / "comparaison.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    planche()

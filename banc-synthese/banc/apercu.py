"""Planches d'aperçu d'une pose rendue.

`planche` : image toutes LED, trois LED seules, matériau par pixel, albédo (rendu brut).
`planche_realiste` : pour les scènes finalisées (images bruitées au format de MARTINE), plusieurs LED à la même
échelle absolue que MARTINE, matériau, albédo, normale, un zoom par matériau à pleine résolution, et en option la vraie
image d'un objet de MARTINE à la même pose et sous les mêmes LED.
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from banc.commun import dossier_vue, lire_exr, martine, synthetique
from banc.verifier import verite_pose

COULEURS_MATERIAUX = np.array([[0, 0, 0], [0.90, 0.60, 0.10], [0.15, 0.55, 0.90], [0.20, 0.75, 0.30],
                               [0.85, 0.25, 0.25], [0.60, 0.35, 0.80], [0.95, 0.90, 0.30], [0.40, 0.80, 0.85],
                               [0.75, 0.75, 0.75], [0.55, 0.40, 0.25]])


def tonal(image, quantile=99.5):
    echelle = np.percentile(image[image > 0], quantile) if np.any(image > 0) else 1.0
    return np.clip(image / echelle, 0, 1) ** (1 / 2.2)


def planche(brut, k, sortie, titre=""):
    d = Path(brut) / f"pose_{k:02d}"
    v = verite_pose(Path(brut), k)
    ys, xs = np.nonzero(v["objet"] > 0)
    y0, y1, x0, x1 = max(ys.min() - 20, 0), ys.max() + 20, max(xs.min() - 20, 0), xs.max() + 20
    vues = [("toutes LED", tonal(lire_exr(d / "toutes.exr"))),
            *[(f"LED {j}", tonal(lire_exr(d / f"led_{j:02d}.exr"))) for j in (0, 13, 27)],
            ("matériau", v["materiau"]), ("albédo", np.clip(v["albedo"][..., :3], 0, 1) ** (1 / 2.2))]
    fig, axes = plt.subplots(1, len(vues), figsize=(3 * len(vues), 3.2))
    for ax, (nom, image) in zip(axes, vues):
        ax.imshow(image[y0:y1, x0:x1], cmap="tab10" if nom == "matériau" else None,
                  vmin=0 if nom == "matériau" else None, vmax=9 if nom == "matériau" else None,
                  interpolation="nearest")
        ax.set_title(nom)
        ax.axis("off")
    fig.suptitle(titre or f"{Path(brut).parent.name} pose {k}")
    fig.tight_layout()
    fig.savefig(sortie, dpi=80)
    plt.close(fig)


def image_led(dossier_mvps, k, j):
    noire = lire_exr(dossier_mvps / "dark" / f"pose_{k:02d}.exr")
    return np.maximum(lire_exr(dossier_mvps / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr") - noire, 0)


def cadre_objet(masque, marge):
    ys, xs = np.nonzero(masque)
    return max(ys.min() - marge, 0), ys.max() + marge, max(xs.min() - marge, 0), xs.max() + marge


def zooms_par_materiau(identifiant, taille, profondeur_min=None):
    """Centre d'un carré de `taille` px par matériau, au pixel le plus intérieur de sa plus grande zone visible. Un
    matériau vu seulement en tranche (moins de `profondeur_min` px du bord, taille / 6 par défaut) est sauté."""
    from scipy.ndimage import distance_transform_edt
    profondeur_min = taille / 6 if profondeur_min is None else profondeur_min
    centres = {}
    for m in np.unique(identifiant):
        if m == 0:
            continue
        d = distance_transform_edt(identifiant == m)
        y, x = np.unravel_index(np.argmax(d), d.shape)
        if d[y, x] >= profondeur_min:
            centres[int(m)] = (y, x, float(d[y, x]))
    return centres


def planche_realiste(scene, k, sortie, leds=(0, 9, 19, 28), echelle=None, objet_martine=None, zoom=96):
    dossier = synthetique() / scene
    verite = dossier / "verite"
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    noms = ["fond"] + [m["nom"] for m in desc["materiaux"]]
    tier = desc["tier"]
    mvps = dossier / "mvps" / tier
    vue = dossier_vue(verite, desc, k)
    import matplotlib.image as mpimg
    identifiant = np.rint(mpimg.imread(vue / "materiau.png") * (255 if mpimg.imread(vue / "materiau.png").max() <= 1
                                                                 else 1)).astype(int)
    albedo = lire_exr(vue / "albedo.exr")
    normale = lire_exr(vue / "normale.exr")
    images = {j: image_led(mvps, k, j) for j in leds}
    reel = None
    if objet_martine:
        mvps_reel = martine() / objet_martine / "mvps" / tier
        reel = {j: image_led(mvps_reel, k, j) for j in leds}
    if echelle is None:
        echelle = max(np.percentile(im[im > 0], 99.5) for im in images.values())
    y0, y1, x0, x1 = cadre_objet(identifiant > 0, 30)
    lignes = 3 if reel is None else 4
    colonnes = max(len(leds), 4)
    fig, axes = plt.subplots(lignes, colonnes, figsize=(4.2 * colonnes, 4.0 * lignes))
    for ax in axes.ravel():
        ax.axis("off")
    for c, j in enumerate(leds):
        axes[0, c].imshow(np.clip(images[j][y0:y1, x0:x1] / echelle, 0, 1) ** (1 / 2.2), interpolation="nearest")
        axes[0, c].set_title(f"{scene} pose {k}, LED {j}")
    ligne = 1
    if reel is not None:
        masque_reel = mpimg.imread(martine() / objet_martine / "mvps" / tier / "masks" / f"pose_{k:02d}.png")
        masque_reel = (masque_reel[..., 0] if masque_reel.ndim == 3 else masque_reel) > 0.5
        r0, r1, s0, s1 = cadre_objet(masque_reel, 30)
        for c, j in enumerate(leds):
            axes[1, c].imshow(np.clip(reel[j][r0:r1, s0:s1] / echelle, 0, 1) ** (1 / 2.2), interpolation="nearest")
            axes[1, c].set_title(f"MARTINE {objet_martine} pose {k}, LED {j}")
        ligne = 2
    axes[ligne, 0].imshow(COULEURS_MATERIAUX[identifiant[y0:y1, x0:x1] % len(COULEURS_MATERIAUX)],
                          interpolation="nearest")
    axes[ligne, 0].set_title("materiau.png")
    for m in np.unique(identifiant):
        if m:
            axes[ligne, 0].plot([], [], "s", color=COULEURS_MATERIAUX[m % len(COULEURS_MATERIAUX)], label=f"{m} {noms[m]}")
    axes[ligne, 0].legend(loc="lower left", fontsize=8, framealpha=0.8)
    axes[ligne, 1].imshow(np.clip(albedo[y0:y1, x0:x1, :3], 0, 1) ** (1 / 2.2), interpolation="nearest")
    axes[ligne, 1].set_title("albédo")
    axes[ligne, 2].imshow(np.clip(normale[y0:y1, x0:x1] * 0.5 + 0.5, 0, 1), interpolation="nearest")
    axes[ligne, 2].set_title("normale (monde)")
    toutes = sum(images.values())
    axes[ligne, 3].imshow(np.clip(toutes[y0:y1, x0:x1] / np.percentile(toutes[toutes > 0], 99.5), 0, 1) ** (1 / 2.2),
                          interpolation="nearest")
    axes[ligne, 3].set_title(f"somme des LED {list(leds)}")
    centres = zooms_par_materiau(identifiant, zoom)
    for c, (m, (y, x, _)) in enumerate(list(centres.items())[:colonnes]):
        h = zoom // 2
        morceau = images[leds[1]][max(y - h, 0):y + h, max(x - h, 0):x + h]
        axes[ligne + 1, c].imshow(np.clip(morceau / echelle, 0, 1) ** (1 / 2.2), interpolation="nearest")
        axes[ligne + 1, c].set_title(f"zoom {zoom} px, LED {leds[1]} : {m} {noms[m]}")
    fig.tight_layout()
    fig.savefig(sortie, dpi=60)
    plt.close(fig)
    return echelle


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("brut_ou_scene")
    ap.add_argument("--pose", type=int, default=40)
    ap.add_argument("--sortie", required=True)
    ap.add_argument("--titre", default="")
    ap.add_argument("--realiste", action="store_true", help="scène finalisée : planche_realiste")
    ap.add_argument("--leds", type=int, nargs="*", default=[0, 9, 19, 28])
    ap.add_argument("--martine", help="objet de MARTINE à montrer à la même pose")
    ap.add_argument("--zoom", type=int, default=96)
    a = ap.parse_args()
    if a.realiste:
        planche_realiste(a.brut_ou_scene, a.pose, a.sortie, tuple(a.leds), objet_martine=a.martine, zoom=a.zoom)
    else:
        planche(a.brut_ou_scene, a.pose, a.sortie, a.titre)

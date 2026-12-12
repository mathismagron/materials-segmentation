"""Image de couleur propre (albédo) d'une pose, sans ombre ni ombrage, sous l'hypothèse d'une surface mate."""

import argparse
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matseg.mesures import charger_scene, lisser_normales, mesures_pose, normer

NL_MINI = 0.15  # en dessous, la lumière est rasante et la division amplifie les erreurs


def albedo(scene, k, rayon_normale):
    """Renvoie la somme réelle des 30 LED, l'albédo par pixel et le rééclairage mat sans ombre portée."""
    ys, xs = np.nonzero(scene.masque(k))
    directions = normer(np.stack([(xs - scene.cx) / scene.f, (ys - scene.cy) / scene.f, np.ones(len(xs))], 1) @ scene.R[k].T)
    points, _, faces = scene.rayons.intersects_location(np.tile(scene.C[k], (len(xs), 1)), directions, multiple_hits=False)
    n_geo = np.asarray(scene.maillage.face_normals[faces])
    normales = lisser_normales(scene, points, n_geo, rayon_normale)
    tranches = [np.s_[i : i + 100_000] for i in range(0, len(points), 100_000)]
    blocs = [mesures_pose(scene, k, points[t], normales[t], n_geo[t])[1] for t in tranches]
    m = {nom: np.concatenate([bloc[nom] for bloc in blocs]) for nom in ("obs_pixel", "E", "nl", "rvb", "drapeaux")}

    eclaire = m["E"] * np.clip(m["nl"], 0, None)
    garde = (m["drapeaux"] == 0) & (m["nl"] > NL_MINI)
    rapport = np.where(garde[..., None], m["rvb"] / np.maximum(eclaire, 1e-12)[..., None], np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        couleur = np.nanmedian(rapport, axis=1)
    sans_valeur = np.isnan(couleur[:, 0])
    couleur = np.nan_to_num(couleur)

    x, y = np.rint(m["obs_pixel"]).astype(int).T
    cadre = np.s_[y.min() : y.max() + 1, x.min() : x.max() + 1]
    images = []
    for valeurs in (m["rvb"].sum(1), couleur, couleur * eclaire.sum(1)[:, None]):
        image = np.zeros((scene.hauteur, scene.largeur, 3))
        image[y, x] = valeurs
        images.append(image[cadre])
    return images, float(sans_valeur.mean()), float(garde.sum(1).mean())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--objet", default="lego")
    ap.add_argument("--tier", default="d8")
    ap.add_argument("--pose", type=int, default=5)
    ap.add_argument("--rayon-normale", type=float, default=0.25)
    ap.add_argument("--sortie", type=Path, default=Path("runs/albedo"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    images, sans_valeur, n_led = albedo(charger_scene(a.objet, a.tier), a.pose, a.rayon_normale)
    titres = ("somme réelle des 30 LED", "albédo (médiane sur les LED valides)", "rééclairage mat, sans ombre portée")
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5))
    for ax, image, titre in zip(axes, images, titres):
        gain = np.percentile(image[image.sum(-1) > 0], 99.5)
        ax.imshow(np.clip(image / gain, 0, 1) ** (1 / 2.2))
        ax.set_title(titre, fontsize=10)
        ax.axis("off")
    fig.suptitle(
        f"{a.objet}, {a.tier}, pose {a.pose}. {n_led:.1f} LED utilisées par pixel en moyenne, {100 * sans_valeur:.1f} % des pixels sans valeur",
        fontsize=9,
    )
    fig.tight_layout()
    chemin = a.sortie / f"albedo_{a.objet}_{a.tier}_pose{a.pose:02d}.png"
    fig.savefig(chemin, dpi=130)
    print(chemin, f"LED par pixel {n_led:.1f}, pixels sans valeur {100 * sans_valeur:.2f} %")

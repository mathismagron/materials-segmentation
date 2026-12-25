"""Planche d'un lot noté, dans le style de `figures/verdict.png` : photo, vérité et une carte par version. Lit la vérité, jamais utilisé par la méthode.

python -m verdict2.planche_verdict2 verdict2|dev2 <sortie.png> <dossier de runs/>...   (`@décalage` comme dans `noter_verdict2`)
Celle du verdict : figures/verdict2.png verdict_t09 verdict_actuelle verdict_finale_gpu@1.0
Pose 0 de chaque scène. Chaque groupe prend la couleur de la matière qu'il recouvre le mieux. Titre : K et ARI. Le lot du verdict doit déjà être noté."""

import argparse

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from affinite_contexte.lecture import lire_exr, racine
from affinite_contexte.planches import _accorder
from verdict2.noter_verdict2 import BASE, NOMS, NOTE, etiquettes, fichiers, noter

OBJETS = {"w01": "w01 réveil", "w02": "w02 coffret", "w03": "w03 pupitre", "w04": "w04 lanterne", "w05": "w05 panier",
          "w06": "w06 lampe de poche", "w07": "w07 jouet", "w08": "w08 pot à crayons"}


def couleurs(carte):
    """Fond blanc, puis la palette des autres planches : bleu, orange, vert, rouge..."""
    c = plt.get_cmap("tab20")(np.r_[np.arange(0, 20, 2), np.arange(1, 20, 2)])[:, :3]
    return np.where((carte > 0)[..., None], c[(carte.astype(int) - 1) % 20], 1.0)


def photo(d, tier, k, cadre):
    """Moyenne des images des LED, éclaircie pour l'œil."""
    fs = sorted((d / "mvps" / tier / "images" / f"pose_{k:02d}").glob("lighting_*.exr"))
    im = np.mean([lire_exr(f)[cadre] for f in fs], 0)
    return np.clip(im / np.quantile(im[im.max(-1) > 0], 0.97), 0, 1) ** 0.45


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("lot", choices=list(BASE))
    p.add_argument("sortie")
    p.add_argument("dossiers", nargs="+")
    a = p.parse_args()
    assert a.lot != "verdict2" or NOTE.exists(), "le verdict n'est pas encore noté"
    lus = [(fichiers(d.partition("@")[0])[0], d.partition("@")[2]) for d in a.dossiers]
    noms = NOMS if a.lot == "verdict2" else a.dossiers
    cas = [c for c in sorted(lus[0][0]) if "_p00_" in c]
    fig, axes = plt.subplots(len(cas), 2 + len(lus), figsize=(1.55 * (2 + len(lus)), 1.37 * len(cas)), squeeze=False)
    for ax, c in zip(axes, cas):
        objet, tier, _, _ = c.rsplit("_", 3)
        d = racine() / BASE[a.lot] / objet
        dedans = np.asarray(Image.open(d / f"mvps/{tier}/masks/pose_00.png").convert("L")) > 127
        v = next(x for x in (d / f"verite/{tier}/pose_00", d / "verite/pose_00") if x.exists())
        t = np.asarray(Image.open(v / "materiau.png")).astype(int)
        t = np.where(dedans & (t < 255), np.searchsorted(np.unique(t), t), 0)  # matières vues, numérotées sans trou
        y, x = np.nonzero(dedans)
        cadre = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
        ax[0].imshow(photo(d, tier, 0, cadre))
        ax[0].set_title(OBJETS.get(objet, objet), fontsize=6)
        ax[1].imshow(couleurs(t[cadre]), interpolation="nearest")
        ax[1].set_title(f"vérité K = {len(np.unique(t[t > 0]))}", fontsize=6)
        for case, nom, (fs, dec) in zip(ax[2:], noms, lus):
            ari, K, _ = noter(a.lot, c, fs[c], dec)
            e = np.zeros(dedans.shape, int)
            e[dedans] = etiquettes(fs[c], dedans, dec)[0].astype(int) + ("carte" not in np.load(fs[c]).files)
            case.imshow(couleurs(_accorder(e, t)[cadre]), interpolation="nearest")
            case.set_title(f"{nom} K = {K}, {ari:.2f}", fontsize=6)
        for case in ax:
            case.axis("off")
    fig.tight_layout(pad=0.4)
    fig.savefig(a.sortie, dpi=100)

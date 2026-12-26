"""Planche des trois objets de développement : photo, annotation, puis une carte par lecture. `sneakers` n'est jamais dessinée.

python -m labo.reel.planche <sortie.jpg> --mode vue|3d --cas minotaur:0,moka_pot:0 --lectures nom[@décalage] ...

Les cartes viennent de `$MATERIALS_SEG_DATA/e085/reel/lus/<nom>/<mode>`. Une couleur est un groupe, appariée à la matière annotée
qu'elle recouvre le mieux. Sur le PC seulement. 1 200 pixels de large.
"""

import argparse
import json

import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import linear_sum_assignment

from affinite_contexte.lecture import charger_scene
from labo.reel.noter import ICI, carte_pleine, racine

TEINTES = np.array([(230, 159, 0), (0, 114, 178), (0, 158, 115), (204, 121, 167), (213, 94, 0), (86, 180, 233), (240, 228, 66),
                    (120, 80, 200), (150, 150, 150), (130, 60, 20), (255, 140, 160), (60, 60, 60)], np.uint8)
LARGEUR, BANDE = 1200, 14


def photo(scene, pose, cadre):
    """Moyenne de toutes les lampes, ramenée à une échelle lisible."""
    pile, _ = scene.pile(pose, cadre)
    x = np.clip(pile.mean(0), 0, None) / np.array([1.255, 1.023, 0.723], np.float32)
    m = scene.masque(pose)[cadre[0]:cadre[1], cadre[2]:cadre[3]]
    x = np.clip(x / max(float(np.quantile(x[m].max(-1), 0.98)), 1e-9), 0, 1) ** (1 / 2.2)
    return (np.where(m[..., None], x, 1) * 255).astype(np.uint8)


def peindre(carte, vraie, m):
    """Couleurs des groupes d'après la matière annotée qu'ils recouvrent le mieux."""
    k = max(int(carte.max()), int(vraie[vraie != 255].max(initial=0))) + 1
    table = np.zeros((k, k))
    note = m & (vraie > 0) & (vraie != 255)
    np.add.at(table, (carte[note], vraie[note]), 1)
    i, j = linear_sum_assignment(-table)
    vers = np.zeros(k, int)
    vers[i] = j
    libres = iter(range(int(vraie[vraie != 255].max(initial=0)) + 1, 1000))
    for g in range(1, k):
        if table[g, vers[g]] == 0:
            vers[g] = next(libres)
    return np.where(m[..., None], TEINTES[(vers[carte] - 1) % len(TEINTES)], 255).astype(np.uint8)


def principal():
    from donnees import notation

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie")
    p.add_argument("--mode", default="vue", choices=["vue", "3d"])
    p.add_argument("--cas", required=True)
    p.add_argument("--lectures", nargs="+", required=True)
    a = p.parse_args()
    table = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"]
    titres = ["photo", "annotation", *(x.partition("@")[0] for x in a.lectures)]
    case = LARGEUR // len(titres)
    lignes, scenes = [], {}
    for cas in a.cas.split(","):
        objet, pose = cas.split(":")
        assert objet != "sneakers", "sneakers ne se regarde pas"
        d, pose = table[objet], int(pose)
        s = scenes.setdefault(objet, charger_scene(d["jeu"], objet, d["tier"]))
        m = s.masque(pose)
        y, x = np.nonzero(m)
        c = (max(y.min() - 4, 0), min(y.max() + 5, m.shape[0]), max(x.min() - 4, 0), min(x.max() + 5, m.shape[1]))
        coupe = lambda t: t[c[0]:c[1], c[2]:c[3]]
        _, vraie, _ = notation.verite(d["jeu"], objet, d["tier"], pose)
        images = [photo(s, pose, c)]
        v = coupe(vraie)
        images.append(np.where((coupe(m) & (v > 0))[..., None], np.where((v == 255)[..., None], 40, TEINTES[(v.astype(int) - 1) % len(TEINTES)]), 255).astype(np.uint8))
        for lecture in a.lectures:
            nom, _, dec = lecture.partition("@")
            f = racine() / "lus" / nom / a.mode / f"{objet}_{d['tier']}_p{pose:02d}_v8.npz"
            carte, _ = carte_pleine(f, m.shape, float(dec) if dec and a.mode == "vue" else None)
            images.append(peindre(coupe(carte).astype(int), v.astype(int), coupe(m)))
        h, w = images[0].shape[:2]
        e = min(case / w, 1.4 * case / h)
        taille = (max(1, int(w * e)), max(1, int(h * e)))
        lignes.append((f"{objet} {pose}", [Image.fromarray(i).resize(taille, Image.LANCZOS if n == 0 else Image.NEAREST) for n, i in enumerate(images)]))
    feuille = Image.new("RGB", (LARGEUR, BANDE + sum(r[1][0].height + BANDE for r in lignes)), "white")
    dessin = ImageDraw.Draw(feuille)
    for i, t in enumerate(titres):
        dessin.text((i * case + 3, 1), t, fill="black")
    y = BANDE
    for nom, images in lignes:
        dessin.text((3, y + 1), nom, fill="black")
        for i, im in enumerate(images):
            feuille.paste(im, (i * case + (case - im.width) // 2, y + BANDE))
        y += images[0].height + BANDE
    feuille.save(a.sortie, quality=88)
    print(a.sortie, feuille.size)


if __name__ == "__main__":
    principal()

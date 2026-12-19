"""Vignettes de la fiche du jeu sur Hugging Face : quelques images d'une vue, puis ses labels de matériaux.

Lancement : `uv run python -m donnees vignettes --sortie <dossier>`. Les images se publient ensuite dans `images/`
du dépôt de données, et la fiche (`README.md` du dépôt) les affiche.

Chaque vignette montre, pour une pose, quatre des 30 images (une par LED), puis la carte `materiau.png` de la même
pose, avec le nom des matériaux. Pour une scène du banc, une carte de la couleur (albédo) peut s'ajouter entre les
deux, pour montrer que les labels ne suivent pas la couleur.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import commun, geometrie, labels

FOND = (16, 18, 24)
CARTE = (24, 27, 35)
TEXTE = (236, 238, 243)
DISCRET = (150, 156, 170)
FOND_LABELS = (36, 40, 51)

PALETTE = np.array([
    [78, 121, 167], [242, 142, 43], [225, 87, 89], [118, 183, 178], [89, 161, 79], [237, 201, 72],
    [176, 122, 161], [255, 157, 167], [156, 117, 95], [186, 176, 172], [31, 119, 180], [174, 199, 232],
    [255, 127, 14], [152, 223, 138], [214, 39, 40], [197, 176, 213], [140, 86, 75], [227, 119, 194],
    [188, 189, 34], [23, 190, 207],
], np.uint8)


@dataclass
class Exemple:
    jeu: str
    objet: str
    tier: str
    titre: str
    legende: str
    pose: int | None = None
    couleur: bool = False
    teintes: tuple[int, ...] | None = None


EXEMPLES = [
    Exemple("martine", "sneakers", "d4", "sneakers",
            "MARTINE, objet réel. Matières toutes blanches, séparées par leur réponse aux LED (version 1)", pose=8),
    Exemple("martine", "lego", "d4", "lego",
            "MARTINE, objet réel. Toutes les couleurs, un seul plastique opaque (version 0, non relue)"),
    Exemple("synthetic-cluster", "s03_croisement", "d8", "s03_croisement",
            "Banc de synthèse. 3 couleurs et 3 matériaux qui se croisent : les labels ne suivent pas la couleur",
            couleur=True, teintes=(5, 6, 3)),
    Exemple("synthetic-cluster", "s07_bol", "d8", "s07_bol",
            "Banc de synthèse. Objet concave, ombres portées et inter-réflexions"),
]


def police(taille, gras=False):
    noms = ["segoeuib.ttf", "DejaVuSans-Bold.ttf"] if gras else ["segoeui.ttf", "DejaVuSans.ttf"]
    for nom in noms:
        try:
            return ImageFont.truetype(nom, taille)
        except OSError:
            pass
    return ImageFont.load_default(taille)


def chemin_carte(ex, k):
    verite = commun.racine() / ex.jeu / ex.objet / "verite"
    if ex.jeu == "martine":
        return verite / ex.tier / f"pose_{k:02d}" / "materiau.png"
    return verite / f"pose_{k:02d}" / "materiau.png"


def carte(ex, k):
    return np.asarray(Image.open(chemin_carte(ex, k)))


def noms_materiaux(ex):
    import json

    texte = (commun.racine() / ex.jeu / ex.objet / "verite" / "materiaux.json").read_text(encoding="utf-8")
    return [m["nom"].replace("_", " ") for m in json.loads(texte)["materiaux"]]


def albedo(ex, k):
    return geometrie.lire_exr(commun.racine() / ex.jeu / ex.objet / "verite" / f"pose_{k:02d}" / "albedo.exr")


def choisir_pose(ex, obj, seuil=0.004):
    """Pose qui montre le plus de matériaux (chacun sur au moins `seuil` du masque), puis le plus grand objet.

    Avec la couleur, on compte les couples (couleur, matériau) qui couvrent chacun au moins 4 % de l'objet, pour que
    le croisement se voie.
    """
    seuil = 0.04 if ex.couleur else seuil
    meilleure, cle = 0, None
    for k in range(obj.n_poses):
        c = carte(ex, k)
        objet = (c > 0) & (c != labels.NON_COUVERT)
        if not objet.any():
            continue
        classes = c[objet].astype(np.int64)
        if ex.couleur:
            classes = classes * 3 + np.argmax(albedo(ex, k)[objet], axis=-1)
        parts = np.bincount(classes) / objet.sum()
        candidat = (int((parts >= seuil).sum()), int(objet.sum()))
        if cle is None or candidat > cle:
            meilleure, cle = k, candidat
    return meilleure


def zone(masque, marge=0.08):
    v, u = np.nonzero(masque)
    h, w = v.max() - v.min() + 1, u.max() - u.min() + 1
    cote = int(max(h, w) * (1 + 2 * marge))
    cv, cu = (v.max() + v.min()) // 2, (u.max() + u.min()) // 2
    return cv - cote // 2, cu - cote // 2, cote


def recadrer(tableau, z, remplissage=0):
    v0, u0, cote = z
    forme = (cote, cote) + tableau.shape[2:]
    sortie = np.full(forme, remplissage, tableau.dtype)
    hv, hu = tableau.shape[:2]
    a, b = max(v0, 0), min(v0 + cote, hv)
    c, d = max(u0, 0), min(u0 + cote, hu)
    sortie[a - v0:b - v0, c - u0:d - u0] = tableau[a:b, c:d]
    return sortie


def eclairages(obj, k, n=4):
    """`n` LED aux images les plus différentes (tirage du point le plus éloigné), dans l'ordre des LED."""
    masque = obj.masque(k)
    noire = obj.noire(k)
    images = [np.maximum(obj.image(k, led) - noire, 0) for led in range(geometrie.N_LED)]
    signatures = []
    for im in images:
        s = im[masque].mean(axis=-1)
        signatures.append(s / (np.linalg.norm(s) + 1e-9))
    signatures = np.array(signatures)
    energie = np.array([im[masque].mean() for im in images])
    valides = np.nonzero(energie > 0.15 * np.median(energie))[0]
    choix = [int(valides[np.argmax(energie[valides])])]
    while len(choix) < n:
        distances = np.min([np.linalg.norm(signatures[valides] - signatures[c], axis=1) for c in choix], axis=0)
        choix.append(int(valides[np.argmax(distances)]))
    echelle = np.percentile(np.concatenate([images[c][masque].ravel() for c in choix]), 98)
    return [images[c] for c in sorted(choix)], echelle


def vers_srgb(lineaire, echelle):
    x = np.clip(lineaire / max(echelle, 1e-9), 0, 1)
    x = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return (x * 255 + 0.5).astype(np.uint8)


def photo(lineaire, echelle, masque, z, taille, fond=None):
    image = vers_srgb(lineaire, echelle).astype(np.float32)
    if fond is None:
        image[~masque] *= 0.12
    else:
        image[~masque] = fond
    image = recadrer(image.astype(np.uint8), z, remplissage=0 if fond is None else fond[0])
    return Image.fromarray(image).resize((taille, taille), Image.LANCZOS)


def grille(images, echelle, masque, z, taille, ecart=10):
    """Les images des LED en 2 x 2, dans un carré de `taille`."""
    cote = (taille - ecart) // 2
    sortie = Image.new("RGBA", (taille, taille), (0, 0, 0, 0))
    for i, im in enumerate(images[:4]):
        tuile = arrondir(photo(im, echelle, masque, z, cote), 10)
        sortie.alpha_composite(tuile, ((i % 2) * (cote + ecart), (i // 2) * (cote + ecart)))
    return sortie


def colorer(c, z, taille, couleurs):
    """Carte d'étiquettes agrandie sans escaliers : chaque classe est agrandie en niveaux de gris, puis argmax."""
    c = recadrer(c, z)
    classes = [e for e in np.unique(c)]
    poids = np.stack([
        np.asarray(Image.fromarray(((c == e) * 255).astype(np.uint8)).resize((taille, taille), Image.BILINEAR))
        for e in classes
    ])
    grand = np.array(classes, np.uint8)[np.argmax(poids, axis=0)]
    image = np.empty((taille, taille, 3), np.uint8)
    image[:] = FOND_LABELS
    for e in classes:
        if e == 0:
            continue
        if e == labels.NON_COUVERT:
            vv, uu = np.mgrid[:taille, :taille]
            rayure = ((vv + uu) // 6) % 2 == 0
            image[(grand == e) & rayure] = (95, 99, 112)
            image[(grand == e) & ~rayure] = (62, 66, 78)
        else:
            image[grand == e] = couleurs[e]
    bord = np.zeros_like(grand, bool)
    bord[1:] |= grand[1:] != grand[:-1]
    bord[:, 1:] |= grand[:, 1:] != grand[:, :-1]
    bord &= grand != 0
    image[bord] = (image[bord] * 0.45).astype(np.uint8)
    return Image.fromarray(image)


def arrondir(image, rayon):
    masque = Image.new("L", image.size, 0)
    ImageDraw.Draw(masque).rounded_rectangle((0, 0, image.size[0] - 1, image.size[1] - 1), rayon, fill=255)
    sortie = Image.new("RGBA", image.size, (0, 0, 0, 0))
    sortie.paste(image.convert("RGB"), (0, 0), masque)
    return sortie


def ombre(fond, boite, rayon, flou=10, decalage=6):
    calque = Image.new("RGBA", fond.size, (0, 0, 0, 0))
    x0, y0, x1, y1 = boite
    ImageDraw.Draw(calque).rounded_rectangle((x0, y0 + decalage, x1, y1 + decalage), rayon, fill=(0, 0, 0, 150))
    fond.alpha_composite(calque.filter(ImageFilter.GaussianBlur(flou)))


def poser(fond, image, xy, rayon=14, cadre=None):
    x, y = xy
    w, h = image.size
    if image.mode == "RGBA":
        fond.alpha_composite(image, (x, y))
        return
    ombre(fond, (x, y, x + w, y + h), rayon)
    fond.alpha_composite(arrondir(image, rayon), (x, y))
    if cadre:
        ImageDraw.Draw(fond).rounded_rectangle((x, y, x + w - 1, y + h - 1), rayon, outline=cadre, width=2)


def fleche(dessin, x, y, longueur=46):
    dessin.line((x, y, x + longueur - 12, y), fill=DISCRET, width=4)
    dessin.polygon([(x + longueur, y), (x + longueur - 16, y - 10), (x + longueur - 16, y + 10)], fill=DISCRET)


def legende(dessin, x, y, largeur, entrees, police_):
    """Pastilles de couleur et noms, sur autant de lignes qu'il faut. Rend la hauteur occupée."""
    cx, cy, ligne = x, y, police_.size + 14
    for couleur, nom in entrees:
        w = 22 + dessin.textlength(nom, font=police_) + 26
        if cx + w > x + largeur and cx > x:
            cx, cy = x, cy + ligne
        r = police_.size // 2
        centre = cy + ligne // 2 - 4
        dessin.rounded_rectangle((cx, centre - r, cx + 2 * r, centre + r), 4, fill=tuple(int(c) for c in couleur))
        dessin.text((cx + 2 * r + 8, centre), nom, font=police_, fill=TEXTE, anchor="lm")
        cx += w
    return cy + ligne - y


def vignette(ex, taille=360):
    obj = geometrie.charger(ex.jeu, ex.objet, ex.tier)
    k = choisir_pose(ex, obj) if ex.pose is None else ex.pose
    masque = obj.masque(k)
    z = zone(masque)
    images, echelle = eclairages(obj, k)
    c = carte(ex, k)
    noms = noms_materiaux(ex)
    teintes = ex.teintes or range(len(noms))
    couleurs = {e: PALETTE[t % len(PALETTE)] for e, t in zip(range(1, len(noms) + 1), teintes)}

    marge, ecart = 48, 70
    panneaux = 2 + ex.couleur
    largeur = 2 * marge + panneaux * taille + (panneaux - 1) * ecart
    titre, sous, petit = police(34, gras=True), police(19), police(17)
    haut = marge + 92
    mesure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    visibles = [e for e in np.unique(c) if 0 < e < labels.NON_COUVERT]
    entrees = [(couleurs[e], noms[e - 1]) for e in visibles]
    if (c == labels.NON_COUVERT).any():
        entrees.append(((78, 82, 95), "non couvert par le scan (255)"))
    h_legende = legende(mesure, 0, 0, largeur - 2 * marge, entrees, sous)
    hauteur = haut + taille + 56 + h_legende + marge

    fond = Image.new("RGBA", (largeur, hauteur), FOND + (255,))
    dessin = ImageDraw.Draw(fond)
    dessin.rounded_rectangle((8, 8, largeur - 9, hauteur - 9), 28, fill=CARTE)
    dessin.text((marge, marge), ex.titre, font=titre, fill=TEXTE)
    dessin.text((marge, marge + 46), ex.legende, font=sous, fill=DISCRET)

    x, y_panneau = marge, haut
    poser(fond, grille(images, echelle, masque, z, taille), (x, y_panneau))
    dessin.text((x, y_panneau + taille + 12), f"vue {k} sous 4 des 30 LED", font=petit, fill=DISCRET)
    x += taille + ecart
    if ex.couleur:
        fleche(dessin, x - ecart + 12, y_panneau + taille // 2)
        poser(fond, photo(albedo(ex, k), 1.0, masque, z, taille, fond=FOND_LABELS), (x, y_panneau))
        dessin.text((x, y_panneau + taille + 12), "couleur (albédo) : ne compte pas", font=petit, fill=DISCRET)
        x += taille + ecart
    fleche(dessin, x - ecart + 12, y_panneau + taille // 2)
    poser(fond, colorer(c, z, taille, couleurs), (x, y_panneau))
    dessin.text((x, y_panneau + taille + 12), f"labels : {len(visibles)} matériaux sur cette vue", font=petit,
                fill=DISCRET)

    legende(dessin, marge, y_panneau + taille + 56, largeur - 2 * marge, entrees, sous)
    return fond.convert("RGB"), k


def generer(sortie, exemples=EXEMPLES):
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    faites = []
    for ex in exemples:
        image, k = vignette(ex)
        chemin = sortie / f"{ex.objet}.png"
        image.save(chemin, optimize=True)
        faites.append((chemin, k))
        print(f"{chemin} (pose {k})")
    return faites

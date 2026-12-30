"""Images d'une pose, de près et graduées, pour dessiner un contour ou le vérifier.

    python -m donnees.regarder obj_13_mushroom --jeu openillumination --sortie p.png                       toutes les poses
    python -m donnees.regarder obj_13_mushroom --jeu openillumination --pose 3 --vues mediane ecart led4 --cadre 100 50 500 400 --sortie p.png
    python -m donnees.regarder ... --pose 3 --dessin dessin.json       contours d'un dessin (`contours.py`) par-dessus
    python -m donnees.regarder ... --pose 3 --zones cellules.npy       limites entre les zones de la surface par-dessus (`dessiner.py`)
    python -m donnees.regarder ... --pose 3 --cadre 460 220 680 440 --origine 6      six lampes sur la photo d'origine, OpenIllumination seulement

Les coordonnées sont celles de la photo recadrée sur l'objet (`cellules.cadre`), colonne puis ligne, comme dans l'atelier et les dessins.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import annotation, cellules, contours, dessiner, geometrie, photos, vignettes

PAS = (5, 10, 20, 25, 50, 100, 200)


class SansMaillage:
    """Ce qu'il faut d'une `cellules.Surface` pour regarder et dessiner un objet dont le maillage n'existe pas encore. Mêmes coordonnées."""

    def __init__(self, obj):
        self.obj = obj

    def zone(self, k):
        return cellules.cadre(self.obj.masque(k))

    def carte(self, k):
        return np.where(self.obj.masque(k)[self.zone(k)], 0, -1)


def ouvrir(jeu, objet, tier="d8"):
    obj = geometrie.charger(jeu, objet, tier)
    if isinstance(obj, geometrie.ObjetLibre) and not (obj.dossier / obj.contenu["maillage"]).exists():
        return SansMaillage(obj)
    return cellules.ouvrir(jeu, objet, tier)


def lire(surface, k, vue):
    dossier = photos.preparer_pose(surface.obj.jeu, surface.obj.nom, surface.obj.tier, k)
    with Image.open(dossier / f"{vue}.jpg") as im:
        return np.asarray(im.convert("RGB")).copy()


def eclaircir(image, cible=0.9):
    """Rend une vue lisible : son 98e centile, hors du fond noir, monte à `cible`."""
    clair = image.max(-1)
    haut = np.percentile(clair[clair > 8], 98) if (clair > 8).any() else 255
    return np.clip(image.astype(np.float32) * max(255 * cible / max(haut, 1), 1), 0, 255).astype(np.uint8)


def graduer(image, cadre, echelle, nom=""):
    """Règle sur deux bords et fines croix, en pixels de la photo recadrée."""
    u0, v0, u1, v1 = cadre
    pas = next(p for p in PAS if p * echelle >= 60 or p == PAS[-1])
    marge = 34
    sortie = Image.new("RGB", (image.width + marge, image.height + marge), (20, 20, 24))
    sortie.paste(image, (marge, marge))
    d, police = ImageDraw.Draw(sortie), vignettes.police(13)
    us, vs = (range(-(-a // pas) * pas, b + 1, pas) for a, b in ((u0, u1), (v0, v1)))
    for u in us:
        x = marge + (u - u0 + 0.5) * echelle
        d.line((x, marge - 6, x, marge), fill=(230, 230, 230))
        d.text((x, marge - 8), str(u), font=police, fill=(230, 230, 230), anchor="ms")
    for v in vs:
        y = marge + (v - v0 + 0.5) * echelle
        d.line((marge - 6, y, marge, y), fill=(230, 230, 230))
        d.text((marge - 8, y), str(v), font=police, fill=(230, 230, 230), anchor="rm")
        for u in us:
            x = marge + (u - u0 + 0.5) * echelle
            d.line((x - 4, y, x + 4, y), fill=(0, 255, 255))
            d.line((x, y - 4, x, y + 4), fill=(0, 255, 255))
    d.text((marge + 4, marge + 2), nom, font=police, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
    return sortie


def limites(carte, echelle):
    """Pixels de l'image agrandie qui bordent deux étiquettes différentes. Le trait tombe entre les deux pixels de la carte."""
    grand = np.repeat(np.repeat(carte, echelle, 0), echelle, 1)
    bord = np.zeros(grand.shape, bool)
    bord[1:] |= grand[1:] != grand[:-1]
    bord[:, 1:] |= grand[:, 1:] != grand[:, :-1]
    return bord


def pose(surface, k, vues=("mediane",), cadre=None, cote=900, etiquettes=None, clair=True, colonnes=None):
    """Les `vues` d'une pose côte à côte, agrandies d'un nombre entier de fois. `etiquettes` : carte dont on trace les limites."""
    h, w = surface.carte(k).shape
    u0, v0, u1, v1 = cadre or (0, 0, w, h)
    u0, v0, u1, v1 = max(u0, 0), max(v0, 0), min(u1, w), min(v1, h)
    echelle = max(round(cote / max(u1 - u0, v1 - v0)), 1)
    tuiles = []
    for vue in vues:
        image = lire(surface, k, vue)[v0:v1, u0:u1]
        grand = np.asarray(Image.fromarray(eclaircir(image) if clair else image).resize(((u1 - u0) * echelle, (v1 - v0) * echelle), Image.BICUBIC)).copy()
        if etiquettes is not None:
            morceau = etiquettes[v0:v1, u0:u1]
            for n in np.unique(morceau):
                bord = limites(np.where(morceau == n, 1, 0), echelle) & np.repeat(np.repeat(morceau == n, echelle, 0), echelle, 1)
                grand[bord] = vignettes.PALETTE[int(n) % len(vignettes.PALETTE)] if n else (255, 255, 255)
        tuiles.append(graduer(Image.fromarray(grand), (u0, v0, u1, v1), echelle, f"pose {k}, {vue}"))
    return mosaique(tuiles, colonnes or len(tuiles))


def origine(surface, k, cadre, combien=6, lampes=None, cote=640, colonnes=3):
    """Un morceau de la photo d'origine, sans réduction ni perte, sous `combien` lampes bien différentes : la trame d'un tissu s'y voit mieux."""
    from . import openillumination as jeu

    def lire_lampe(j):
        return jeu.morceau(surface.obj, k, j, cadre, surface.zone(k))

    if not lampes:
        petites = np.array([lire_lampe(j)[::8, ::8].mean(-1).ravel() for j in range(surface.obj.n_led)])
        clarte = petites.mean(1)
        bonnes = [int(i) for i in np.argsort(-clarte) if clarte[i] > 0.25 * clarte.max()]
        unites = petites / np.maximum(np.linalg.norm(petites, axis=1, keepdims=True), 1e-9)
        lampes = bonnes[:1]
        while len(lampes) < min(combien, len(bonnes)):
            lampes.append(max((i for i in bonnes if i not in lampes), key=lambda i: min(np.linalg.norm(unites[i] - unites[j]) for j in lampes)))
    tuiles = []
    for j in lampes:
        image = lire_lampe(j)
        ton = (np.clip(image / max(np.percentile(image, 99), 1), 0, 1) ** (1 / photos.GAMMA) * 255).astype(np.uint8)
        echelle = max(cote / max(ton.shape[:2]), 1)
        grand = Image.fromarray(ton).resize((round(ton.shape[1] * echelle), round(ton.shape[0] * echelle)), Image.BICUBIC)
        tuiles.append(graduer(grand, cadre, grand.width / (cadre[2] - cadre[0]), f"pose {k}, led{j}, photo d'origine"))
    return mosaique(tuiles, colonnes)


def mosaique(tuiles, colonnes):
    n = min(colonnes, len(tuiles))
    sortie = Image.new("RGB", (n * tuiles[0].width, -(-len(tuiles) // n) * tuiles[0].height))
    for i, t in enumerate(tuiles):
        sortie.paste(t, (i % n * t.width, i // n * t.height))
    return sortie


def planche(surface, vue="mediane", poses=None, cote=330, colonnes=6, etiquettes=None):
    """Toutes les poses en petit, numérotées. `etiquettes` : {pose: carte}, posées en transparence."""
    poses = list(range(surface.obj.n_poses)) if poses is None else poses
    sortie = Image.new("RGB", (colonnes * cote, -(-len(poses) // colonnes) * cote))
    for i, k in enumerate(poses):
        image = eclaircir(lire(surface, k, vue))
        if etiquettes is not None:
            e = etiquettes[k]
            teinte = np.where((e == 255)[..., None], 0, vignettes.PALETTE[e % len(vignettes.PALETTE)])
            image = np.where((e > 0)[..., None], 0.45 * image + 0.55 * teinte, image).astype(np.uint8)
        im = Image.fromarray(image)
        im.thumbnail((cote, cote), Image.LANCZOS)
        ImageDraw.Draw(im).text((4, 2), str(k), font=vignettes.police(18, True), fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
        sortie.paste(im, (i % colonnes * cote, i // colonnes * cote))
    return sortie


def carte_dessin(surface, k, dessin):
    """Étiquettes d'un dessin dans une pose, et leurs noms."""
    formes = dessin.get(str(k), [])
    noms = dessiner.noms_zones(dessin)
    return contours.carte(surface.obj.masque(k)[surface.zone(k)], formes, noms), noms


def carte_cellules(surface, k, valeurs):
    c = surface.carte(k)
    return np.where(c >= 0, np.asarray(valeurs)[np.maximum(c, 0)], 0)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("objet")
    p.add_argument("--jeu", default="martine")
    p.add_argument("--tier", default="d8")
    p.add_argument("--pose", type=int)
    p.add_argument("--vues", nargs="+", default=["mediane"], help="mediane, maximum, minimum, ecart, led0, led1...")
    p.add_argument("--cadre", nargs=4, type=int, metavar=("U0", "V0", "U1", "V1"))
    p.add_argument("--cote", type=int, default=900)
    p.add_argument("--colonnes", type=int)
    p.add_argument("--dessin", type=Path)
    p.add_argument("--zones", type=Path, help="tableau npy, une étiquette par cellule de la surface")
    p.add_argument("--proposition", help="annotation à zones déjà écrite (`claude`), au lieu de --zones")
    p.add_argument("--matieres", action="store_true", help="avec --proposition, une couleur par matière et non par zone. Noir : hors de la note")
    p.add_argument("--brut", action="store_true", help="sans éclaircir")
    p.add_argument("--origine", type=int, metavar="N", help="N lampes sur la photo d'origine, 0 pour celles de --lampes")
    p.add_argument("--lampes", nargs="+", type=int)
    p.add_argument("--sortie", required=True)
    a = p.parse_args()
    surface = ouvrir(a.jeu, a.objet, a.tier)
    if a.origine is not None:
        origine(surface, a.pose, a.cadre, a.origine, a.lampes, a.cote if a.cote != 900 else 640, a.colonnes or 3).save(a.sortie)
        return
    dessin = dessiner.lire(a.dessin) if a.dessin else None
    valeurs = np.load(a.zones) if a.zones else None
    if a.proposition:
        base = annotation.dossier(a.jeu, a.objet, a.proposition)
        valeurs = surface.depuis_faces(np.load(base / "zone_faces.npy"))
        legende = json.loads((base / "materiaux.json").read_text(encoding="utf-8"))
        if a.matieres:
            valeurs = annotation.zones.table(legende)[0][valeurs]
            print({i + 1: m["nom"] for i, m in enumerate(legende["materiaux"])})
        else:
            print({z["id"]: z["nom"] for z in legende["zones"]})

    def etiquettes(k):
        if dessin is not None:
            return carte_dessin(surface, k, dessin)[0]
        return None if valeurs is None else carte_cellules(surface, k, valeurs)

    if a.pose is None:
        toutes = None if dessin is None and valeurs is None else {k: etiquettes(k) for k in range(surface.obj.n_poses)}
        planche(surface, a.vues[0], etiquettes=toutes).save(a.sortie)
        return
    if dessin is not None:
        noms = carte_dessin(surface, a.pose, dessin)[1]
        print({i + 1: n for i, n in enumerate(noms)})
    pose(surface, a.pose, a.vues, a.cadre, a.cote, etiquettes(a.pose), not a.brut, a.colonnes).save(a.sortie)


if __name__ == "__main__":
    main()

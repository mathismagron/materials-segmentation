"""Les 10 scènes du lot dev3, e01 à e10 : quatre chaussures et six objets courants, tous de vrais modèles à pièces séparées.

Mêmes règles et mêmes outils que `dev2/scenes_dev2.py` : les frontières de matière suivent les pièces du modèle, les
couleurs et les matières d'origine ne servent pas, le relief fin est un vrai déplacement absent du maillage donné aux
méthodes. Longueurs en mm. Les choix viennent de `PROJET.md` seulement, sans avoir lu une note ni une carte de la méthode.
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "dev2"))

import scenes_dev2 as outils
from scenes_dev2 import ACIER, LAITON, NOIR, Matiere, Peau, assembler, grumeau, lire_modele, melange, veines

from banc import relief
from banc.commun import synthetique
from banc.scenes import bruit_3d

MODELES = json.loads((ICI / "modeles.json").read_text(encoding="utf-8"))["modeles"]
outils.MODELES.update(MODELES)  # `lire_modele` et `assembler` lisent ces deux dictionnaires
outils.ECHANTILLONS.update(e05_metre_ruban=16384, e06_besace=8192, e07_balance=16384, e08_appareil_photo=16384,
                           e09_jeep=8192, e10_lampe=16384)

ALU, CHROME = (0.91, 0.92, 0.92), (0.55, 0.56, 0.55)
BLANC = (0.74, 0.72, 0.67)


# Reliefs. Ceux des tissus vont vers l'intérieur seulement, pour ne pas crever une pièce cousue par-dessus.

def carte(nom, taille, creux):
    """Relief d'une carte de hauteur libre de `reliefs/`, plaquée selon les trois axes comme dans dev2."""
    chemin = next((synthetique() / "reliefs").glob(f"{nom}.*"))
    h = relief.lire_carte(chemin) if chemin.suffix == ".exr" else np.asarray(Image.open(chemin), float)
    h = h[..., 0] if h.ndim == 3 else h
    p1, p99 = np.percentile(h, [1, 99])
    return trois_axes(lambda u, v, h=(h - h.mean()) * creux / (p99 - p1): relief.echantillonner(h, taille, u, v))


def trois_axes(f):
    """Relief f(u, v) plaqué selon les trois axes, pour les pièces dont les UV sont étirées."""
    def fonction(p, n, uv):
        w = np.abs(n) ** 6
        w = w / w.sum(1, keepdims=True)
        return sum(w[:, i] * f(p[:, a], p[:, b]) for i, (a, b) in enumerate(((1, 2), (0, 2), (0, 1))))
    return fonction


def sur_uv(f):
    """Relief f(u, v) qui suit les UV du modèle, en mm."""
    return lambda p, n, uv: f(uv[:, 0], uv[:, 1])


def toile(periode, hauteur):
    return lambda u, v: relief.toile(u, v, periode, hauteur) - hauteur / 2


def serge(periode, hauteur):
    """Sergé : côtes en diagonale, coupées en points par les fils."""
    return lambda u, v: hauteur * (np.sqrt(np.abs(np.cos(np.pi * (u + v) / periode))) - 1.25
                                   + 0.25 * np.cos(2 * np.pi * (u - v) / periode)) / 1.5


def cotes(periode, hauteur):
    """Côtes droites d'un ruban ou d'un élastique, avec un léger retour de trame."""
    return lambda u, v: hauteur * (np.sqrt(np.abs(np.sin(np.pi * u / periode))) - 1.12
                                   + 0.12 * np.cos(2 * np.pi * v / (0.8 * periode)))


def filet(periode, hauteur):
    """Maille aérée d'une chaussure : trous ronds en quinconce."""
    def f(u, v):
        d = np.inf
        for du, dv in ((0, 0), (0.5, np.sqrt(3) / 2)):
            x = np.mod(u / periode - du + 0.5, 1) - 0.5
            y = np.mod(v / periode - dv + np.sqrt(3) / 2, np.sqrt(3)) - np.sqrt(3) / 2
            d = np.minimum(d, np.hypot(x, y))
        return -hauteur * np.exp(-(d / 0.27) ** 2)
    return f


def jersey(periode, hauteur):
    """Tricot fin : colonnes de mailles en V."""
    def f(u, v):
        x = np.mod(u / periode, 1) - 0.5
        return hauteur * (np.sqrt(1 - (2 * np.abs(x)) ** 1.5) - 1.35
                          + 0.35 * np.cos(2 * np.pi * (v / (0.8 * periode) - 1.2 * np.abs(x))))
    return f


def daim(graine, dehors=0.0):
    """Poil court d'un cuir velours : grain serré et irrégulier. `dehors` : épaisseur en plus, quand il recouvre une pièce."""
    return lambda p, n, uv: dehors + 0.055 * np.clip(bruit_3d(p, graine, (0.9, 1.4, 2.6)), -2.2, 2.2)


# Couleurs

def nuance(couleur, part, graine, longueurs=(6.0, 15.0, 40.0)):
    """Couleur à peine irrégulière : teinture, lavage, manipulation."""
    c = np.array(couleur, float)
    return lambda p: np.clip(c * (1 + part * np.clip(bruit_3d(p, graine, longueurs), -2.5, 2.5))[:, None], 0.004, 0.9)


def a_plat(p):
    """Coordonnées d'une pièce plate dans son plan : x horizontal, y vers le haut (ou vers +y si elle est couchée)."""
    c = (p.min(0) + p.max(0)) / 2
    n = np.linalg.svd(p[:: max(1, len(p) // 4000)] - p.mean(0), full_matrices=False)[2][2]
    n = n if n[2] >= 0 else -n  # vue de dessus, pour que l'écriture ne soit pas en miroir
    haut = np.array([0, 0, 1.0]) if abs(n[2]) < 0.9 else np.array([0, 1.0, 0])
    y = haut - (haut @ n) * n
    y /= np.linalg.norm(y)
    x = np.cross(y, n)
    return np.c_[(p - c) @ x, (p - c) @ y]


def imprime(dessin, taille=900):
    """Couleur lue dans une image dessinée par `dessin(crayon, taille)`, posée sur le plus grand côté d'une pièce plate."""
    im = Image.new("RGB", (taille, taille), "white")
    dessin(ImageDraw.Draw(im), taille)
    pixels = (np.asarray(im, float) / 255) ** 2.2 * 0.8 + 0.012

    def fonction(p):
        q = a_plat(p)
        q = q / np.abs(q).max() / 2 + 0.5
        i = (q * (taille - 1)).round().astype(int).clip(0, taille - 1)
        return pixels[taille - 1 - i[:, 1], i[:, 0]]
    return fonction


def ecrire(d, x, y, texte, corps, couleur):
    d.text((x, y), texte, fill=couleur, font=ImageFont.load_default(size=corps), anchor="mm")


# Chaussures

def e01_basket_basse(base, haut):
    blanc, vert, ecru = BLANC, (0.012, 0.075, 0.045), (0.63, 0.57, 0.47)
    grain = carte("Leather029", 60.0, 0.12)
    cuir = lambda c, g: Peau("cuir_lisse", nuance(c, 0.03, g), 0.8, grain)
    peaux = {"Plane.008": cuir(blanc, 1), "Plane.022": cuir(blanc, 2), "Plane.020": cuir(blanc, 3), "Plane.026": cuir(blanc, 3),
             "Plane.028": cuir(vert, 4), "Plane.004": cuir(vert, 5), "Plane.006": cuir(blanc, 6), "Plane.007": cuir(vert, 7),
             "Plane.010": Peau("daim", nuance(ecru, 0.06, 8), 0.6, daim(8, 0.22)),
             "Plane.014": Peau("maille", (0.70, 0.68, 0.63), 0.6, sur_uv(jersey(1.9, 0.30))),
             "Plane.015": Peau("maille", (0.70, 0.68, 0.63), 0.6, sur_uv(jersey(1.9, 0.30))),
             "Plane.001": Peau("maille", (0.70, 0.68, 0.63), 0.6, sur_uv(jersey(1.9, 0.30))),
             "Plane.029": Peau("coton_tresse", (0.72, 0.71, 0.67), 0.5),
             "Cube.001": Peau("coton_tresse", (0.72, 0.71, 0.67), 0.5, sur_uv(serge(1.5, 0.22)))}

    def peau(p):
        if p["slot"] == "SOLE":
            return Peau("gomme", nuance((0.29, 0.135, 0.048), 0.04, 9), 1.2)
        if p["noeud"].startswith("Stiches"):
            return Peau("coton_tresse", (0.72, 0.71, 0.67), 1.0)
        return peaux[p["noeud"].split("_")[0]]
    return assembler("e01_basket_basse", "même cuir en deux couleurs, daim et cuir de teintes voisines, deux textiles blancs",
                     ["tige, bandes et talon : un seul cuir lisse, blanc ou vert", "bout en daim écru, à poil court",
                      "doublure en maille et lacets tressés : deux tissus", "semelle de gomme crêpe"],
                     [(p, peau(p)) for p in lire_modele("basket_basse")],
                     [Matiere("cuir_lisse", rugosite=0.38, plage_rugosite=(0.31, 0.45), usure=0.5),
                      Matiere("daim", rugosite=0.90, rugosite_diffuse=0.7, sheen=0.5, sheen_rugosite=0.5, niveau_speculaire=0.25),
                      Matiere("maille", rugosite=0.80, rugosite_diffuse=0.5, sheen=0.3, niveau_speculaire=0.3),
                      Matiere("coton_tresse", rugosite=0.70, rugosite_diffuse=0.4, niveau_speculaire=0.35),
                      Matiere("gomme", rugosite=0.55, plage_rugosite=(0.49, 0.61), usure=0.5, micro_grain=0.05)],
                     base, haut, 215, 220)


def e02_bottine(base, haut):
    bois = veines((0.12, 0.05, 1), 5.0, 41)
    ruban = Peau("ruban", nuance((0.050, 0.046, 0.043), 0.05, 13), 0.5, sur_uv(cotes(1.6, 0.25)))
    peaux = {"Leather_Body": Peau("cuir_noir", nuance((0.034, 0.030, 0.028), 0.08, 11), 0.8, carte("Leather006", 70.0, 0.16)),
             "Belt_Front": Peau("cuir_noir", nuance((0.20, 0.028, 0.026), 0.06, 12), 0.7, carte("Leather006", 70.0, 0.12)),
             "Belt_Back": Peau("cuir_noir", nuance((0.20, 0.028, 0.026), 0.06, 12), 0.7, carte("Leather006", 70.0, 0.12)),
             "Rubber_Part": Peau("elastique", nuance((0.036, 0.034, 0.033), 0.04, 14), 0.4,
                                 lambda p, n, uv: cotes(2.4, 0.42)(p[:, 0], p[:, 2])),
             "Ribbon": ruban, "Buckle": Peau("laiton", arete=0.8),
             "Soul_heel": Peau("bois_cire", melange(bois, (0.30, 0.145, 0.060), (0.105, 0.042, 0.018)), 0.7,
                               rugosite=melange(bois, 0.42, 0.28)),
             "Soul": Peau("caoutchouc", (0.034, 0.033, 0.032), 1.2)}

    def peau(p):
        nom = p["noeud"]
        return peaux[max((k for k in peaux if nom.startswith(k)), key=len)]
    return assembler("e02_bottine", "cuir, élastique, ruban et semelle du même noir, cuir en deux couleurs, petite boucle",
                     ["tige noire et lanières bordeaux : un seul cuir", "élastique à côtes, ruban et cuir du même noir",
                      "talon en bois ciré dont les veines changent la teinte et le brillant (Q15)", "boucle en laiton"],
                     [(p, peau(p)) for p in lire_modele("bottine")],
                     [Matiere("cuir_noir", rugosite=0.36, plage_rugosite=(0.29, 0.43), usure=0.6),
                      Matiere("elastique", rugosite=0.75, rugosite_diffuse=0.5, sheen=0.3, niveau_speculaire=0.35),
                      Matiere("ruban", rugosite=0.50, rugosite_diffuse=0.3),
                      Matiere("bois_cire", rugosite=0.35, rugosite_variable=True, rugosite_diffuse=0.2),
                      Matiere("caoutchouc", rugosite=0.80, rugosite_diffuse=0.5, micro_grain=0.10),
                      Matiere("laiton", metal=1.0, couleur_metal=LAITON, rugosite=0.20)], base, haut, 185, 160)


def e03_running(base, haut):
    marine, brique, sable = (0.030, 0.042, 0.085), (0.33, 0.085, 0.040), (0.52, 0.42, 0.29)
    velours = lambda c, g: Peau("daim", nuance(c, 0.07, g), 0.6, daim(g))
    lisse = lambda c, g: Peau("cuir_lisse", nuance(c, 0.03, g), 0.8, carte("Leather029", 60.0, 0.12))
    doux = Peau("jersey", nuance((0.45, 0.44, 0.42), 0.04, 24), 0.6, sur_uv(jersey(1.8, 0.28)))
    mousse = lambda c: Peau("mousse", c, 1.0, grumeau(1.6, 0.030, 25))
    lacet = Peau("lacet", (0.70, 0.68, 0.62), 0.5, sur_uv(serge(1.4, 0.20)))
    par = {10: mousse(BLANC), 11: mousse(BLANC), 15: mousse((0.060, 0.140, 0.360)), 12: Peau("caoutchouc", NOIR, 1.2),
           13: Peau("caoutchouc", NOIR, 1.2), 14: Peau("caoutchouc", (0.40, 0.09, 0.03), 1.2), 16: Peau("caoutchouc", NOIR, 1.2),
           17: doux, 27: doux, 25: doux, 26: doux, 18: lisse(sable, 21), 28: lisse(sable, 21),
           20: velours(marine, 22), 22: velours(brique, 23), 29: velours(marine, 22),
           19: Peau("filet", (0.60, 0.58, 0.52), 0.5, sur_uv(filet(2.5, 0.60))), 21: lisse((0.60, 0.57, 0.50), 26),
           23: Peau("film_brillant", BLANC), 24: Peau("film_brillant", BLANC)}

    def peau(p):
        return par.get(int(p["noeud"].split("_")[0].removeprefix("polySurface")), lacet)
    return assembler("e03_running", "huit matières, dont plusieurs textiles clairs, daim en deux couleurs, mousse en deux couleurs",
                     ["bout en filet aéré, doublure en jersey, lacets tressés : trois tissus", "empiècement de cuir de la couleur du filet",
                      "daim marine et brique, une matière", "intercalaire en mousse blanche et bleue, une matière",
                      "initiales en film brillant, semelle en caoutchouc"],
                     [(p, peau(p)) for p in lire_modele("running")],
                     [Matiere("daim", rugosite=0.90, rugosite_diffuse=0.7, sheen=0.5, sheen_rugosite=0.5, niveau_speculaire=0.25),
                      Matiere("filet", rugosite=0.55, rugosite_diffuse=0.3, sheen=0.2),
                      Matiere("jersey", rugosite=0.80, rugosite_diffuse=0.5, sheen=0.3, niveau_speculaire=0.3),
                      Matiere("lacet", rugosite=0.65, rugosite_diffuse=0.4, niveau_speculaire=0.4),
                      Matiere("cuir_lisse", rugosite=0.36, plage_rugosite=(0.30, 0.42), usure=0.4),
                      Matiere("film_brillant", rugosite=0.09),
                      Matiere("mousse", rugosite=0.62, rugosite_diffuse=0.4),
                      Matiere("caoutchouc", rugosite=0.78, rugosite_diffuse=0.5, micro_grain=0.10)], base, haut, 215, 110)


def ecusson(d, t):
    """Étoile et cercle imprimés sur l'écusson de la chaussure en toile."""
    d.ellipse((0, 0, t, t), fill=(236, 232, 222))
    d.ellipse((t * 0.05, t * 0.05, t * 0.95, t * 0.95), outline=(168, 30, 34), width=t // 22)
    a = np.pi / 2 + np.arange(10) * np.pi / 5
    r = np.where(np.arange(10) % 2, 0.12, 0.31) * t
    d.polygon([(t / 2 + x, t / 2 - y) for x, y in zip(r * np.cos(a), r * np.sin(a))], fill=(24, 44, 108))


def e04_montante_toile(base, haut):
    ecru = (0.66, 0.63, 0.56)
    tissu = Peau("toile_coton", nuance(ecru, 0.04, 31), 0.6, sur_uv(toile(1.9, 0.42)))
    gomme = lambda c, a=1.2: Peau("caoutchouc", c, a)
    par = {15: tissu, 16: tissu, 11: Peau("toile_coton", (0.40, 0.030, 0.028), 0.6, sur_uv(toile(1.9, 0.42))),
           10: Peau("lacet", (0.68, 0.66, 0.60), 0.5, sur_uv(serge(1.5, 0.22))), 14: Peau("aluminium", arete=0.8),
           13: Peau("aluminium", arete=0.8), 12: Peau("aluminium", arete=0.8), 9: Peau("ecusson", imprime(ecusson), 0.5),
           20: gomme(ecru), 17: gomme(ecru), 8: gomme(ecru), 18: gomme(ecru), 19: gomme((0.40, 0.030, 0.028)),
           21: gomme((0.40, 0.030, 0.028))}

    def peau(p):
        n = p["noeud"].removeprefix("defaultMaterial").removeprefix("_")
        return par.get(int(n) if n else 0, gomme((0.26, 0.13, 0.055)))
    return assembler("e04_montante_toile", "toile, gomme et lacets du même blanc cassé, écusson imprimé, petits oeillets",
                     ["toile écrue et première rouge : un seul coton", "bout, bourrelet et liserés : une seule gomme, blanche ou rouge",
                      "écusson de plastique imprimé d'une étoile : le dessin ne compte pas"],
                     [(p, peau(p)) for p in lire_modele("montante")],
                     [Matiere("toile_coton", rugosite=0.80, rugosite_diffuse=0.5, sheen=0.2, niveau_speculaire=0.3),
                      Matiere("caoutchouc", rugosite=0.34, plage_rugosite=(0.28, 0.42), usure=0.7),
                      Matiere("lacet", rugosite=0.65, rugosite_diffuse=0.4, niveau_speculaire=0.4),
                      Matiere("aluminium", metal=1.0, couleur_metal=ALU, rugosite=0.25),
                      Matiere("ecusson", rugosite=0.10)], base, haut, 205, 40)


# Objets

def etiquette_metre(d, t):
    d.ellipse((0, 0, t, t), fill=(245, 190, 20))
    d.ellipse((t * 0.07, t * 0.07, t * 0.93, t * 0.93), fill=(22, 22, 24))
    d.rectangle((t * 0.12, t * 0.63, t * 0.88, t * 0.71), fill=(245, 190, 20))
    ecrire(d, t * 0.5, t * 0.42, "5m", int(t * 0.36), (240, 240, 236))
    ecrire(d, t * 0.5, t * 0.79, "19 mm", int(t * 0.10), (240, 240, 236))


def e05_metre_ruban(base, haut):
    jaune = (0.72, 0.40, 0.018)

    def ruban(p):
        x = (p - p.mean(0)) @ np.linalg.svd(p - p.mean(0), full_matrices=False)[2][0]
        c = np.tile([0.74, 0.55, 0.05], (len(p), 1))
        bord = np.abs((p - p.mean(0)) @ np.linalg.svd(p - p.mean(0), full_matrices=False)[2][1])
        c[(np.mod(x, 3.0) < 0.7) & (bord > np.quantile(bord, 0.55))] = 0.02
        c[np.mod(x, 15.0) < 0.9] = (0.45, 0.02, 0.02)
        return c

    def peau(p):
        s = p["slot"]
        if s.startswith("glass"):
            return Peau("polycarbonate", imprime(etiquette_metre), 0.5)
        if s.startswith("plastic_black2") or s.startswith("lambert"):
            return Peau("caoutchouc", (0.034, 0.033, 0.032), 1.0)
        if s.startswith("plastic"):
            return Peau("abs", (0.034, 0.033, 0.032) if "black" in s else jaune, 1.0)
        if s in ("ruler", "metal_white") and p["noeud"].startswith("polySurface"):
            return Peau("ruban_laque", ruban, 0.5)
        return Peau("acier", arete=1.0)
    return assembler("e05_metre_ruban", "plastique et caoutchouc du même noir, plastique en deux couleurs, pastille et ruban imprimés",
                     ["coque jaune et verrou noir : un seul plastique", "manchon et dragonne en caoutchouc du même noir que le verrou",
                      "ruban laqué gradué, pastille brillante imprimée, crochet et agrafe en acier"],
                     [(p, peau(p)) for p in lire_modele("metre", separer=True)],
                     [Matiere("caoutchouc", rugosite=0.76, plage_rugosite=(0.70, 0.82), usure=0.4, micro_grain=0.12, rugosite_diffuse=0.5),
                      Matiere("abs", rugosite=0.30, plage_rugosite=(0.25, 0.36), usure=0.4, micro_grain=0.02),
                      Matiere("polycarbonate", rugosite=0.06),
                      Matiere("ruban_laque", rugosite=0.48),
                      Matiere("acier", metal=1.0, couleur_metal=ACIER, rugosite=0.27, plage_rugosite=(0.21, 0.33), usure=0.5)],
                     base, haut, 180, 340)


def chevrons(clair, sombre, graine, pas=3.2, bande=11.0):
    """Tweed à chevrons : brins clairs et sombres en diagonale, qui changent de sens à chaque bande."""
    def fonction(p):
        x = p[:, 0] + p[:, 1]
        sens = np.abs(np.mod(x / bande, 2) - 1) * bande
        t = 0.5 + 0.42 * np.cos(2 * np.pi * (p[:, 2] + sens) / pas) + 0.16 * bruit_3d(p, graine, (1.0, 1.8))
        return np.array(sombre) + np.clip(t, 0, 1)[:, None] * (np.array(clair) - np.array(sombre))
    return fonction


def badge_rond(d, t):
    for i in range(12):
        d.pieslice((0, 0, t, t), i * 30, i * 30 + 30, fill=(205, 40, 84) if i % 2 else (240, 226, 210))
    d.ellipse((t * 0.3, t * 0.3, t * 0.7, t * 0.7), fill=(240, 196, 40))


def badge_raye(d, t):
    for i, c in enumerate([(24, 40, 110), (235, 232, 224), (190, 28, 34), (235, 232, 224), (24, 40, 110)]):
        d.rectangle((0, t * (0.25 + 0.1 * i), t, t * (0.35 + 0.1 * i)), fill=c)
    d.rectangle((0, 0, t, t * 0.25), fill=(24, 40, 110))
    d.rectangle((0, t * 0.75, t, t), fill=(24, 40, 110))


def e06_besace(base, haut):
    brun = (0.115, 0.052, 0.024)
    laine = Peau("laine", chevrons((0.36, 0.33, 0.27), (0.10, 0.094, 0.087), 61), 0.75, trois_axes(serge(2.6, 0.50)))

    def peau(p):
        n, s = p["noeud"], p["slot"]
        if s == "canvas":
            return laine
        if s in ("metal", "zipper"):
            return Peau("laiton", arete=0.8)
        if s in ("Material.001", "Material.002"):
            return Peau("vinyle", imprime(badge_raye if s == "Material.001" else badge_rond), 0.5)
        if s == "Dark_canvas" and n.startswith("NurbsPath"):
            return Peau("sangle_nylon", nuance(brun, 0.04, 63), 0.5, trois_axes(toile(1.9, 0.40)))
        if s == "Dark_canvas":
            return Peau("cuir", nuance(brun, 0.10, 62), 0.7, carte("Leather006", 60.0, 0.22))
    return assembler("e06_besace", "sangle et cuir du même brun, laine à chevrons, deux badges imprimés, petites pièces de laiton",
                     ["corps et rabat en laine à chevrons de deux gris : une seule matière",
                      "bas du rabat en cuir, bandoulière en nylon tissé du même brun", "boucles et fermeture en laiton"],
                     [(p, peau(p)) for p in lire_modele("besace") if peau(p)],
                     [Matiere("laine", rugosite=0.92, rugosite_diffuse=0.7, sheen=0.5, sheen_rugosite=0.6, niveau_speculaire=0.2),
                      Matiere("cuir", rugosite=0.40, plage_rugosite=(0.32, 0.48), usure=0.8),
                      Matiere("sangle_nylon", rugosite=0.58, rugosite_diffuse=0.4, sheen=0.3),
                      Matiere("vinyle", rugosite=0.12),
                      Matiere("laiton", metal=1.0, couleur_metal=LAITON, rugosite=0.28, plage_rugosite=(0.22, 0.34), usure=0.7)],
                     base, haut, 235, 330)


def cadran_balance(d, t):
    d.rectangle((0, 0, t, t), fill=(238, 233, 218))
    for i in range(100):
        a, r = np.radians(3.6 * i - 90), 0.40 if i % 10 == 0 else 0.43 if i % 5 == 0 else 0.45
        d.line([(t / 2 + k * t * np.cos(a), t / 2 + k * t * np.sin(a)) for k in (r, 0.475)], fill=(28, 28, 32), width=5 if i % 5 else 10)
        if i % 10 == 0:
            ecrire(d, t / 2 + 0.34 * t * np.cos(a), t / 2 + 0.34 * t * np.sin(a), str(i // 10), int(t * 0.075), (28, 28, 32))
    ecrire(d, t / 2, t * 0.68, "KILO", int(t * 0.085), (150, 26, 28))
    d.polygon([(t * 0.488, t * 0.56), (t * 0.512, t * 0.56), (t * 0.50, t * 0.13)], fill=(170, 22, 22))
    d.ellipse((t * 0.465, t * 0.465, t * 0.535, t * 0.535), fill=(28, 28, 32))


def e07_balance(base, haut):
    bleu, creme = (0.17, 0.36, 0.40), (0.68, 0.62, 0.47)

    def peau(p):
        s = p["slot"]
        if s.startswith("painted"):
            flanc = np.ptp(p["v"][:, 2]) > 0.35 * hauteur and np.ptp(p["v"][:, :2], axis=0).min() < 0.1 * largeur
            return Peau("email", nuance(creme if flanc else bleu, 0.02, 71), rond=0.0)
        if s.startswith("Prism"):
            return Peau("cadran", imprime(cadran_balance, 1400), 0.6, rond=0.0)
        if s.startswith(("stainless_steel_pl", "bronze", "Bronze", "tarnished")):
            return Peau("laiton")
        if s == "stainless_steel" and p["bas"][2] < 0.5 * hauteur and np.ptp(p["v"][:, 2]) > 0.2 * hauteur:
            return Peau("laiton", rond=0.6)
        return Peau("inox")
    pieces = lire_modele("balance", separer=True)
    tout = np.vstack([p["v"] for p in pieces])
    hauteur, largeur = np.ptp(tout[:, 2]), np.ptp(tout[:, 0])
    return assembler("e07_balance", "deux métaux, tôle émaillée en deux couleurs et usée, cadran imprimé",
                     ["corps bleu et flancs crème : un seul émail, plus terne là où il a servi (Q15)",
                      "cuvette en inox brossé au tour, lunette et plaque en laiton (Q14)", "cadran imprimé sous plastique brillant"],
                     [(p, peau(p)) for p in pieces],
                     [Matiere("email", rugosite=0.27, plage_rugosite=(0.18, 0.38), usure=0.9),
                      Matiere("inox", metal=1.0, couleur_metal=ACIER, rugosite=0.26, anisotropie=0.6),
                      Matiere("laiton", metal=1.0, couleur_metal=LAITON, rugosite=0.22, plage_rugosite=(0.16, 0.30), usure=0.7),
                      Matiere("cadran", rugosite=0.05)], base, haut, 180, 350)


def e08_appareil_photo(base, haut):
    noir = (0.032, 0.031, 0.030)
    peaux = {"Olympus_camera": Peau("similicuir", noir, 0.6, carte("Leather029", 38.0, 0.30)),
             "Up_panel_L": Peau("aluminium"), "Bottom": Peau("aluminium"), "Tag_front": Peau("aluminium"),
             "SD_door": Peau("caoutchouc", noir), "Screen": Peau("verre", (0.012, 0.012, 0.014), 1.5, rond=0.0),
             "Lens": Peau("verre", (0.016, 0.012, 0.024), 0.8), "Main_dial": Peau("chrome", arete=1.0),
             "Dent_dial": Peau("chrome", arete=1.0), "Holders": Peau("chrome", arete=0.8), "Sup_border": Peau("chrome", arete=1.0),
             "Selector": Peau("chrome", arete=1.0), "Screws": Peau("chrome", arete=1.0), "Zoom_select": Peau("chrome", arete=1.0)}

    def peau(p):
        if p["slot"] == "Up_panel_R":
            return Peau("aluminium") if p is plaque else Peau("chrome", arete=1.0)
        return peaux.get(p["slot"], Peau("plastique_satine", noir, 1.0))
    pieces = lire_modele("appareil_photo", separer=True)
    plaque = max((p for p in pieces if p["slot"] == "Up_panel_R"), key=lambda p: np.prod(np.sort(np.ptp(p["v"], axis=0))[1:]))
    return assembler("e08_appareil_photo", "similicuir, plastique, caoutchouc et verre du même noir, deux métaux clairs",
                     ["gainage grainé, objectif satiné, trappe en caoutchouc, écran et lentille en verre : tout est noir",
                      "capots en aluminium satiné, boutons et filet chromés (Q14)"],
                     [(p, peau(p)) for p in pieces],
                     [Matiere("similicuir", rugosite=0.52, plage_rugosite=(0.46, 0.58), usure=0.4),
                      Matiere("plastique_satine", rugosite=0.27, plage_rugosite=(0.22, 0.32), usure=0.3),
                      Matiere("caoutchouc", rugosite=0.82, rugosite_diffuse=0.5, micro_grain=0.10),
                      Matiere("verre", rugosite=0.03),
                      Matiere("aluminium", metal=1.0, couleur_metal=ALU, rugosite=0.38, plage_rugosite=(0.33, 0.43), usure=0.4),
                      Matiere("chrome", metal=1.0, couleur_metal=CHROME, rugosite=0.09)], base, haut, 190, 60)


def e09_jeep(base, haut):
    """Jouet d'un seul bois, teinté pièce par pièce : la couleur change partout, la matière jamais."""
    teintes = {"DarkBlueCeramic": ((0.115, 0.165, 0.060), (0.050, 0.082, 0.026)), "FushiaCeramic": ((0.42, 0.16, 0.055), (0.20, 0.062, 0.022)),
               "BrightRedCeramic": ((0.105, 0.058, 0.034), (0.036, 0.018, 0.011)), "GreyCeramic": ((0.40, 0.050, 0.030), (0.18, 0.018, 0.013)),
               "Yellow1Ceramic": ((0.66, 0.44, 0.10), (0.44, 0.25, 0.045))}
    naturel = ((0.62, 0.41, 0.22), (0.38, 0.215, 0.095))

    def etoile(couleur, capot):
        """Étoile claire au pochoir sur le capot, par-dessus la teinte."""
        def fonction(p):
            c = couleur(p)
            q = (p[:, :2] - capot[:2]) / capot[3]
            r, a = np.hypot(*q.T), np.arctan2(q[:, 1], -q[:, 0])
            pli = np.abs(np.mod(a + np.pi / 5, 2 * np.pi / 5) - np.pi / 5)
            branche = np.arctan2(0.382 * np.sin(np.pi / 5), 1 - 0.382 * np.cos(np.pi / 5))
            bord = np.sin(branche) / np.sin(np.pi - branche - pli)
            dedans = (r < bord) & (p[:, 2] > capot[2])
            c[dedans] = 0.25 * c[dedans] + (0.50, 0.46, 0.36)
            return c
        return fonction
    lots = []
    for i, p in enumerate(lire_modele("jeep", separer=True)):
        axe = [(1, 0.06, 0.1), (0.08, 1, 0.05)][int(np.ptp(p["v"][:, 1]) > np.ptp(p["v"][:, 0]))]
        t = veines(axe, 8.0, 90 + i % 17)
        couleur = melange(t, *teintes.get(p["slot"], naturel))
        if p["slot"] == "DarkBlueCeramic":
            couleur = etoile(couleur, CAPOT)
        lots.append((p, Peau("bois_cire", couleur, 1.0 if p["slot"] == "DarkBlueCeramic" else 1.4, rugosite=melange(t, 0.52, 0.34), rond=0.5)))
    return assembler("e09_jeep", "une seule matière en six teintes : bois ciré, veines, étoile au pochoir",
                     ["jouet de hêtre teinté pièce par pièce puis ciré, rugosité de 0,34 à 0,52 selon les veines (Q15)"], lots,
                     [Matiere("bois_cire", rugosite=0.43, rugosite_variable=True, rugosite_diffuse=0.25)], base, haut, 200, 215)


CAPOT = (53.0, 0.0, 50.0, 15.0)  # centre x, y de l'étoile, hauteur au-dessus de laquelle elle se pose, rayon


def e10_lampe(base, haut):
    peaux = {"Blue": Peau("laiton"), "Purple": Peau("laiton", arete=1.0), "Green": Peau("verre_opalin", (0.012, 0.19, 0.085)),
             "Orange": Peau("verre_opalin", (0.78, 0.77, 0.72)), "Yellow": Peau("verre_opalin", (0.78, 0.77, 0.72))}

    def peau(p):
        if p["slot"] != "material":
            return peaux[p["slot"]]
        if np.ptp(p["v"][:, 0]) > 0.5 * pied:
            return Peau("fonte_peinte", (0.036, 0.036, 0.038), 0.8, grumeau(3.2, 0.075, 101))
        if np.ptp(p["v"][:, 2]) > 0.1 * pied and p["bas"][2] < milieu:
            t = veines((0.05, 0.02, 1), 5.0, 102)
            return Peau("ebene", melange(t, (0.050, 0.040, 0.034), (0.022, 0.017, 0.015)), 0.8, rugosite=melange(t, 0.46, 0.36))
        return Peau("laiton", arete=1.0)
    pieces = lire_modele("lampe", separer=True)
    pied = max(np.ptp(p["v"][:, 0]) for p in pieces if p["slot"] == "material")
    milieu = np.mean([pieces[0]["bas"][2], max(p["haut"][2] for p in pieces)])
    return assembler("e10_lampe", "verre en deux couleurs, fonte et bois du même noir, laiton patiné",
                     ["abat-jour vert dehors et blanc dedans, tube blanc : un seul verre opalin", "pied en fonte peinte martelée",
                      "manche en ébène cirée du même noir", "laiton patiné par plaques"],
                     [(p, peau(p)) for p in pieces],
                     [Matiere("verre_opalin", rugosite=0.05),
                      Matiere("laiton", metal=1.0, couleur_metal=LAITON, rugosite=0.26, plage_rugosite=(0.18, 0.36), usure=0.9),
                      Matiere("fonte_peinte", rugosite=0.30, plage_rugosite=(0.25, 0.36), usure=0.4),
                      Matiere("ebene", rugosite=0.42, rugosite_variable=True, rugosite_diffuse=0.2)], base, haut, 180, 110)


SCENES_DEV3 = {s.__name__: s for s in (e01_basket_basse, e02_bottine, e03_running, e04_montante_toile, e05_metre_ruban,
                                       e06_besace, e07_balance, e08_appareil_photo, e09_jeep, e10_lampe)}

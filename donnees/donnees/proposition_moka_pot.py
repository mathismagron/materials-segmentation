"""Proposition d'annotation par zones de `moka_pot`. Lancement : `python -m donnees.proposition_moka_pot`.

Les limites sont posées sur la géométrie du scan, dans le repère de la cafetière : x va du bec vers la poignée, z monte,
en mm. Elles ont été contrôlées sur les photos. Les zones, leurs raisons et les mesures sont expliquées dans la fiche
écrite à côté (`FICHE`). Le résultat va dans `annotation/claude/`, jamais dans la vérité.
"""

import json

import numpy as np

from . import annotation, cellules, zones

JEU, OBJET, TIER, NOM = "martine", "moka_pot", "d8", "claude"
DATE = "2026-12-26"
REPERE = np.array([[-0.932640, -0.173573, 0.316315], [0.360792, -0.440155, 0.822249], [-0.003492, 0.880986, 0.473130]])
CENTRE = (-14.92, -0.43)  # axe de la bague, cercle ajusté sur le scan (rayon 37,5 mm)
FACETTE_SOUPAPE = (0.9946, 0.0280, 0.0997, 18.103)  # plan : a x + b y + c z = d
FACETTES_POIGNEE = ((0.9413, 0.3069, -0.1405, 27.348), (0.9411, -0.3073, -0.1409, 27.676))
CHEVRONS = [
    [(-52.5, 0.1), (-57.1, 5.15), (-60.2, 9.2), (-62.6, 10.6)], [(-52.7, -2.2), (-55.2, -5.6), (-58.6, -10.6), (-61.6, -13.4)],
    [(26.2, -0.1), (28.5, 4.5), (30.8, 8.0), (32.9, 10.3)], [(26.6, -1.2), (29.3, -5.8), (31.6, -9.3), (33.4, -11.2)],
]
OUVERTURE_BEC = [(-71.1, -1.2), (-72.2, 2.4), (-73.4, 3.8), (-78.7, 1.1), (-78.7, -2.7), (-74.5, -4.7), (-73.3, -5.1),
                 (-71.8, -3.3)]
CHAPEAU = [(26.8, -0.7), (28.5, 4.5), (30.8, 8.0), (32.4, 10.0), (33.4, 12.5), (47.4, 12.5), (47.4, 5.6), (48.35, 5.6),
           (48.35, -5.95), (47.4, -5.95), (47.4, -13.0), (33.6, -13.0), (31.6, -9.3), (29.3, -5.8)]
DEMI_NERVURE, DEMI_CHEVRON = 1.05, 1.15


def _vue(pose, note, led=None, vue=None):
    v = {"pose": pose, "note": note}
    if led is not None:
        v["led"] = led
    if vue is not None:
        v["vue"] = vue
    return v


ALU = {"texte": "Le même aluminium que le corps", "matiere": "aluminium"}
ZONES = [
    {"nom": "corps_du_bas", "matiere": "aluminium", "raison": "Métal nu : reflet net, sombre hors du reflet. Ses dix facettes ont un reflet un peu plus bleuté que les autres pièces, sans explication sûre."},
    {"nom": "corps_du_haut", "matiere": "aluminium",
     "raison": "Métal nu, un peu plus satiné que le corps du bas. Le bec en fait partie."},
    {"nom": "couvercle", "matiere": "aluminium", "raison": "Métal nu, le plus lisse des panneaux."},
    {"nom": "nervures", "matiere": "aluminium", "finition": "polie",
     "raison": "Filets bombés d'environ 0,3 mm de haut, et marches aux chevrons du bec et de la charnière. Reflet neutre. « Même "
               "métal » et « polie » restent supposés : rien dans les images ne dit le contraire."},
    {"nom": "bague", "matiere": "aluminium", "ordre": 1, "question": "La bague est-elle du même aluminium que le corps ?",
     "raison": "Le scan ne montre aucun joint entre elle et le corps du haut, et son reflet est aussi neutre que le sien. "
               "La tache jaune est le reflet de la soupape : elle glisse quand la caméra tourne.",
     "indices": "couleur du reflet rapportée aux lampes, rouge et bleu : bague 0,95 et 1,1, corps du haut 0,93 et 1,1, corps "
                "du bas 0,89 et 1,4. Un reflet neutre vaut 1 et 1",
     "reponses": [{"texte": "Oui, même aluminium", "matiere": "aluminium"}, {"texte": "Non, un autre métal (acier)", "matiere": "acier"}],
     "vues": [_vue(21, "traînées de reflet", 23), _vue(43, "entre les deux corps", 5), _vue(80, "sans reflet direct", vue="mediane")]},
    {"nom": "charniere", "matiere": "aluminium", "ordre": 2, "question": "Les pièces métalliques de la charnière sont-elles du même aluminium ?",
     "raison": "Le chapeau prolonge le couvercle sans joint et répond comme le dessus du bec. Le bloc du bas tient au corps. "
               "L'axe est à part, dans une zone incertaine.",
     "indices": "réflectance à 10-15 degrés du reflet : chapeau 0,28, dessus du bec 0,31, panneaux 0,16, plastique 0,10",
     "reponses": [{"texte": "Oui, même aluminium", "matiere": "aluminium"}, {"texte": "Non, un autre métal (acier)", "matiere": "acier"}],
     "vues": [_vue(0, "de côté"), _vue(25, "de dessus", 2), _vue(6, "de trois quarts")]},
    {"nom": "poignee", "matiere": "plastique_noir",
     "raison": "Reflet 25 à 70 fois plus faible que celui du métal, à la couleur des lampes : un plastique noir, au grain visible."},
    {"nom": "bouton", "matiere": "plastique_noir", "ordre": 3, "question": "Le bouton est-il du même plastique que la poignée ?",
     "raison": "Il paraît gris, mais il répond comme la poignée, avec un grain plus fin. Le bas de son flanc est éclairé "
               "par le couvercle, qui fait miroir.",
     "indices": "réflectance de 0 à 3, 10 à 15 et 22 à 32 degrés du reflet : dessus du bouton 0,30, 0,11 et 0,032, poignée 0,20, "
                "0,10 et 0,034, couvercle 8,0, 0,16 et 0,038",
     "reponses": [{"texte": "Oui, même plastique", "matiere": "plastique_noir"},
                  {"texte": "Non, un autre plastique", "matiere": "plastique_du_bouton"}, {"texte": "Non, du métal", "matiere": "aluminium"}],
     "vues": [_vue(50, "reflet large et faible", 1), _vue(6, "de dessus"), _vue(21, "à côté de la poignée")]},
    {"nom": "soupape", "matiere": "laiton", "ordre": 4,
     "question": "Le jaune qui prolonge la soupape sur la paroi est-il bien son reflet ?",
     "raison": "La soupape est jaune sous toutes les lampes. Les photos montrent un second écrou, accolé, là où le scan voit la "
               "paroi plate. C'est son image dans le métal poli : je l'ai laissée au corps du bas.",
     "indices": "59 à 83 % des pixels jaunes de la paroi renvoient un rayon qui touche la soupape, contre 0,2 à 2,5 % des autres (5 poses)",
     "reponses": [{"texte": "Oui, la soupape en laiton s'arrête à la limite tracée", "matiere": "laiton"}],
     "vues": [_vue(21, "le second écrou, à gauche"), _vue(21, "une lampe", 23), _vue(40, "de l'autre côté")]},
    {"nom": "logo", "statut": "incertain", "matiere": "aluminium", "ordre": 5,
     "raison": "Marque « Orbegozo » en noir. Un motif imprimé ne compte pas, d'après la règle. Mais ici le noir éteint une "
               "partie du reflet du métal, donc la réaction change. La zone contient aussi le métal nu entre les lettres.",
     "reponses": [{"texte": "Même aluminium, la marque ne compte pas", "matiere": "aluminium"},
                  {"texte": "Une encre ou une peinture, à part", "matiere": "encre_noire"}],
     "vues": [_vue(1, "bien de face"), _vue(0, "une lampe", 7), _vue(80, "de l'autre bout")]},
    {"nom": "rainure_du_joint", "statut": "incertain", "matiere": None, "ordre": 6,
     "raison": "Ligne claire entre la bague et le corps du bas, au fond d'un creux. Elle renvoie autant de lumière à tous les "
               "angles, comme une matière mate. C'est le joint, ou du métal éclairé par des rebonds dans le creux.",
     "reponses": [{"texte": "Un joint en caoutchouc ou en silicone", "matiere": "joint"}, ALU],
     "vues": [_vue(43, "ligne claire sous la bague", vue="mediane"), _vue(43, "une lampe", 5), _vue(61, "d'un autre côté", vue="mediane")]},
    {"nom": "rebord_sous_la_charniere", "matiere": "plastique_noir", "ordre": 7,
     "question": "Le petit rebord clair sous la charnière est-il en plastique, comme la poignée ?",
     "raison": "Il brille sur les photos et les deux autres annotateurs hésitaient. Mais le scan le montre d'un seul tenant avec la "
               "poignée, et il répond comme elle quand une lampe l'éclaire directement. Sa clarté vient du métal juste au-dessus.",
     "indices": "réflectance en lumière directe, de 0 à 3 et de 10 à 15 degrés : rebord 0,17 et 0,09, poignée 0,20 et 0,11, métal "
                "voisin 8 à 10",
     "reponses": [{"texte": "Oui, le plastique de la poignée", "matiere": "plastique_noir"},
                  {"texte": "Non, le métal de la charnière", "matiere": "aluminium"}],
     "vues": [_vue(21, "très clair", 17), _vue(6, "de dessus"), _vue(81, "deux éclats")]},
    {"nom": "bord_du_pied", "statut": "incertain", "matiere": "aluminium", "ordre": 8,
     "raison": "Bord rentrant tout en bas, sans aucun reflet net. Toutes les caméras sont au-dessus : on ne le voit que de biais et "
               "presque sans lumière. Le support de prise de vue commence juste en dessous.",
     "reponses": [ALU, {"texte": "Autre chose (dessous noirci, support)", "matiere": "dessous_noirci"}],
     "vues": [_vue(43, "bande sombre tout en bas", 6), _vue(17, "de l'autre côté")]},
    {"nom": "interieur_du_bec", "statut": "incertain", "matiere": "aluminium", "ordre": 9,
     "raison": "Creux éclairé par des rebonds, de teinte jaune-brun. Un dépôt de café, ou la couleur prise par la lumière "
               "à force de rebondir.",
     "reponses": [ALU, {"texte": "Un dépôt de café sur le métal", "matiere": "depot_de_cafe"}],
     "vues": [_vue(76, "dans l'ouverture", 4), _vue(70, "de face"), _vue(76, "sans les reflets", vue="mediane")]},
    {"nom": "axe_de_charniere", "statut": "incertain", "matiere": None, "ordre": 10,
     "raison": "Tête d'axe de 2,5 mm, des deux côtés. Reflet plus étalé que le métal autour, mais trop petite pour en lire la couleur.",
     "reponses": [ALU, {"texte": "De l'acier", "matiere": "acier"}],
     "vues": [_vue(0, "petit rond au milieu", 0), _vue(0, "sans les reflets", vue="mediane"), _vue(44, "l'autre côté")]},
    {"nom": "goupille", "statut": "incertain", "matiere": None, "ordre": 11,
     "raison": "Point clair de 1 à 2 mm entre la charnière et la poignée, du côté du logo. Une goupille, ou un reste de colle. De "
               "l'autre côté, au même endroit, on ne voit qu'un trou sombre.",
     "reponses": [{"texte": "Une goupille en acier", "matiere": "acier"}, {"texte": "Le plastique de la poignée", "matiere": "plastique_noir"}],
     "vues": [_vue(0, "point clair à droite", vue="mediane"), _vue(6, "de trois quarts")]},
    {"nom": "coeur_de_soupape", "statut": "incertain", "matiere": "laiton", "ordre": 12,
     "raison": "Trou de 2,5 mm au centre de la soupape, avec peut-être la tige ou la bille d'un autre métal au fond.",
     "reponses": [{"texte": "Le laiton de la soupape", "matiere": "laiton"}, {"texte": "Une tige en acier", "matiere": "acier"}],
     "vues": [_vue(21, "anneau pâle au centre", 23), _vue(21, "sous toutes les lampes")]},
    {"nom": "recoins_mal_vus", "statut": "incertain", "matiere": None, "ordre": 13,
     "raison": "Surfaces qu'aucune pose ne montre, et fente de la charnière : un fond sombre entre des parois très brillantes.",
     "reponses": [ALU, {"texte": "Le plastique de la poignée", "matiere": "plastique_noir"}],
     "vues": [_vue(25, "fente de la charnière")]},
    {"nom": "tache_claire", "statut": "incertain", "matiere": "aluminium", "ordre": 14,
     "raison": "Tache mate de 4 à 5 mm en bas d'une facette, 2 à 3 fois plus claire que le métal autour. Un dépôt collé, ou un éclat du métal.",
     "reponses": [ALU, {"texte": "Un dépôt (colle, calcaire)", "matiere": "depot"}],
     "vues": [_vue(45, "en bas"), _vue(43, "en bas, sans les reflets", vue="mediane")]},
]
TITRES = {
    "charniere": "charnière", "poignee": "poignée", "interieur_du_bec": "intérieur du bec", "axe_de_charniere": "axe de la charnière",
    "coeur_de_soupape": "cœur de la soupape", "rebord_sous_la_charniere": "rebord sous la charnière",
}
for _i, _z in enumerate(ZONES):
    _z["id"] = _i + 1
    _z.setdefault("statut", "sur")
    if _z["nom"] in TITRES:
        _z["titre"] = TITRES[_z["nom"]]
NUMERO = {z["nom"]: z["id"] for z in ZONES}
VARIANTES = [{
    "nom": zones.FINITIONS_SEPAREES, "fixee_le": DATE, "par_finition": True,
    "description": "Les nervures polies du couvercle comptent comme une matière à part. Admise pour toutes les méthodes, "
                   "toujours donnée avec la lecture principale.",
}]
MATERIAUX = [
    {"nom": "aluminium", "description": "corps, bague, couvercle et charnière : métal nu à reflet neutre. Le nom vient du fabricant"},
    {"nom": "plastique_noir", "description": "poignée et bouton : reflet faible et large, à la couleur des lampes"},
    {"nom": "laiton", "description": "soupape de sécurité : métal à reflet jaune"},
]
FICHE = """# Fiche d'annotation : moka_pot

Proposition du 2026-12-26, dossier `claude`, à relire. Photos d8 seulement (pixel de 0,5 mm) : le d4 n'était pas
téléchargeable ce jour-là. Lampes et poses sont numérotées à partir de 0.

## Sûr

| Matière | Zones | Vu | Mesuré |
|---|---|---|---|
| aluminium | corps du bas et du haut, bague, couvercle, nervures, charnière | reflet net et blanc, presque noir hors du reflet | au plein reflet, 25 à 70 fois la poignée. Nervures à part : environ 11 fois, car bombées |
| plastique noir | poignée, bouton, rebord sous la charnière | reflet large et faible | reflet à la couleur des lampes. Le dessus du bouton suit la poignée au-delà de 6 degrés |
| laiton | soupape | jaune sous toutes les lampes | bleu renvoyé trois fois moins que le vert, quatre fois moins que le rouge |

« Aluminium » vient du fabricant (la marque Orbegozo se lit sur la bague, ses cafetières de ce type sont vendues en
aluminium : https://orbegozo.com/productos/cocina/desayuno/cafe/cafeteras-italianas/cafetera-italiana-kf-600/, modèle
exact non vérifié). Que toutes ces pièces soient du même alliage est **supposé**. Leurs reflets vont du neutre au légèrement
bleuté : bleu rapporté aux lampes de 1,0 pour les nervures, 1,1 pour la bague et le corps du haut, 1,2 pour le couvercle et la
charnière, 1,4 pour le corps du bas. Cet écart n'est pas expliqué (finition, oxyde ou alliage). Aucune pièce n'est jaune.

## Finitions

Règle du groupe : un même métal, brut ici et poli là, fait une seule matière. Les nervures restent donc de l'aluminium, avec
la finition « polie ». Variante admise, fixée le 2026-12-26 avant toute note : `finitions_separees`, où elles comptent à part.
Les deux scores se donnent toujours ensemble.

Les nervures renvoient 7 à 9 fois plus de lumière que les panneaux loin du reflet, mais 3 fois moins au plein reflet. Leur
forme bombée y contribue sûrement. « Polie » est donc une supposition. Aucun des deux autres annotateurs ne les a séparées du
couvercle. Eux donnent des finitions différentes à d'autres pièces : corps du haut « brossée » ou « brute », corps du bas
« satinée », bague « mate » ou « tournée », couvercle « polie ». Ces écarts ne sont pas dans la variante : à décider.

## Incertain, hors de la note

Logo (encre ou métal noirci), rainure sous la bague (joint ou métal), bord du pied, intérieur du bec (dépôt de café ou rebonds
de lumière), axe de la charnière, goupille, cœur de la soupape, tache claire en bas d'une facette, recoins jamais vus. Raisons
et vues dans `materiaux.json`.

## Pièges vérifiés

- Le jaune sur la paroi à côté de la soupape, et la petite tache jaune en haut de la bague, sont des reflets de la soupape. La
  tache glisse quand la caméra tourne. Pour la paroi, 59 à 83 % des pixels jaunes renvoient un rayon vers la soupape, contre
  0,2 à 2,5 % des pixels voisins (poses 9, 13, 21, 29 et 40).
- Le bas du bouton paraît métallique parce que le couvercle s'y reflète, et l'inverse.
- Les taches bleues, jaunes ou ternes du métal suivent la surface. Elles restent de l'aluminium.

## Comment

- Deux annotateurs neufs ont dessiné l'objet séparément (15 et 13 poses), sans voir ni l'annotation existante ni celle de
  l'autre. Sur les zones que chacun juge sûres, ils s'accordent sur 99,7 % de la surface. Leurs doutes sont presque les mêmes et
  sont tous repris ici.
- Un troisième a cherché les erreurs de cette proposition. Vingt constats, tous vérifiés ou corrigés : limites de la rainure, du
  bloc de la charnière et du pied, trois paires mal placées, phrases trop affirmatives.
- Écarts tranchés par la mesure : fin du métal de la charnière, 2 mm plus tôt que les dessins de A et B (la réflectance y chute
  de 8 fois). Rebord sous la charnière, plastique en lumière directe.
- Limites posées sur la géométrie du scan (`donnees/proposition_moka_pot.py`). Mesures : réflectance selon l'angle au reflet,
  avec les lampes calibrées de MARTINE. Aucune carte de nos réseaux n'a servi.

## Questions

1. La bague et la charnière : d'accord pour le même aluminium ?
2. Le logo compte-t-il comme de la couleur (donc aluminium), ou comme une encre à part ?
3. Faut-il une deuxième variante qui sépare aussi le corps du haut, le corps du bas, la bague et le couvercle ?
"""


def _dans(polygone, x, y):
    dedans = np.zeros(len(x), bool)
    for (xa, ya), (xb, yb) in zip(polygone, polygone[-1:] + polygone[:-1], strict=True):
        dedans ^= ((ya > y) != (yb > y)) & (x < (xb - xa) * (y - ya) / (yb - ya + 1e-12) + xa)
    return dedans


def _segment(x, y, a, b):
    """Distance de chaque point au segment [a, b], vu de dessus."""
    d = np.subtract(b, a)
    t = np.clip(((x - a[0]) * d[0] + (y - a[1]) * d[1]) / (d @ d), 0, 1)
    return np.hypot(x - a[0] - t * d[0], y - a[1] - t * d[1])


def axes_nervures(points, normales):
    """Droite de chaque filet du couvercle, ajustée aux points en relief au-dessus des deux panneaux voisins."""
    x, y, z = points.T
    x, y = x - CENTRE[0], y - CENTRE[1]
    couvercle = (z > 49) & (np.hypot(x, y) > 12) & (np.hypot(x, y) < 45) & (normales[:, 2] > 0.6)
    axes = []
    for k in range(10):
        a = np.radians(36 * k)
        u, d = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a)
        ici = couvercle & (u > 13) & (u < 38) & (np.abs(d) < 5)
        relief = np.full(len(x), -9.0)
        for cote in (d < 0, d >= 0):
            panneau = ici & cote & (np.abs(d) > 2.5)
            plan = np.linalg.lstsq(np.column_stack([u, d, np.ones(len(u))])[panneau], z[panneau], rcond=None)[0]
            relief[ici & cote] = z[ici & cote] - np.column_stack([u, d, np.ones(len(u))])[ici & cote] @ plan
        filet = (relief > 0.25) & (np.abs(d) < 2.5)
        axes.append((k, *np.polyfit(u[filet], d[filet], 1)))
    return axes


def decouper(points, normales, nervures):
    """Numéro de zone de chaque point, donné dans le repère de la cafetière. L'ordre compte : la dernière règle gagne."""
    x, y, z = points.T
    nz = normales[:, 2]
    dx, dy = x - CENTRE[0], y - CENTRE[1]
    r, tour = np.hypot(dx, dy), np.degrees(np.arctan2(dy, dx))
    sortie = np.full(len(x), NUMERO["corps_du_haut"], np.uint8)

    def poser(nom, ou):
        sortie[ou] = NUMERO[nom]

    dessus = z > 51.3
    poser("corps_du_bas", z <= -38.6)
    poser("bague", (z > -38.6) & (z <= -24.3))
    poser("couvercle", dessus)
    for k, pente, decalage in nervures:
        a = np.radians(36 * k)
        u, d = dx * np.cos(a) + dy * np.sin(a), -dx * np.sin(a) + dy * np.cos(a)
        bout = {0: 41.8, 5: 37.8}.get(k, 50.0)  # celles du bec et de la charnière s'arrêtent au chevron
        poser("nervures", (u > 5.5) & (u < bout) & (np.abs(d - pente * u - decalage) < DEMI_NERVURE) & (z > 52) & (nz > 0.55))
    chapeau = _dans(CHAPEAU, x, y)
    poser("charniere", chapeau & dessus)
    for chevron in CHEVRONS:
        for a, b in zip(chevron[:-1], chevron[1:], strict=True):
            poser("nervures", (_segment(x, y, a, b) < DEMI_CHEVRON) & (z > 50.8) & (nz > 0.1))
    saillie = np.max([a * x + b * y + c * z - d for a, b, c, d in FACETTES_POIGNEE], axis=0) > 0.35
    poser("poignee", saillie & (z > 17) & (z <= 43.35) & (np.abs(y + 1) < 13) & (x > 26))
    poser("poignee", (x > 47.4) & (z > -46) & ~(chapeau & (z > 43.35)))
    poser("charniere", saillie & chapeau & (z > 43.35) & ~dessus & (np.abs(y + 1) < 12.4))
    poser("charniere", saillie & chapeau & (z > 42.65) & (z <= 43.35) & (normales[:, 1] > 0.6) & (y < 6))
    poser("bouton", ((r < 10.5) & (z > 66.65 - 0.244 * r)) | ((r < 6.4) & (z > 65.1)))
    a, b, c, d = FACETTE_SOUPAPE
    hauteur = a * x + b * y + c * z - d
    poser("soupape", (hauteur > 0.3) & (x < 36) & (np.hypot(y - 1.2, z + 52.3) < 6))
    poser("rainure_du_joint", (r < 37.1) & (z > -39.85) & (z < -37.55))
    poser("rebord_sous_la_charniere", saillie & (x > 32.6) & (x < 47.4) & (z > 41.8) & (z < 43.7) & (nz > 0.6) & (np.abs(y + 1) < 12.4))
    flanc = (np.abs(y + 1) > 8.6) & (np.abs(normales[:, 1]) > 0.6)
    poser("axe_de_charniere", flanc & np.where(y < 0, np.hypot(x - 41.6, z - 50.2) < 1.35, np.hypot(x - 41.5, z - 49.6) < 1.45))
    poser("goupille", (x > 48.4) & (x < 49.8) & (np.abs(z - 49) < 1.2) & (np.abs(y + 0.3) > 4.6) & (np.abs(y + 1) < 11))
    poser("recoins_mal_vus", (x > 34.1) & (x < 37.5) & (z > 43.4) & (z < 55.2)
          & (np.abs(y - 0.3) < np.where(z < 47.5, 3.7, 5.3)))
    poser("interieur_du_bec", _dans(OUVERTURE_BEC, x, y) & (z > 45) & (z < 52.3) & (nz > -0.2))
    poser("tache_claire", (np.hypot((tour - 76.0) * 0.785, z + 102.6) < 2.3) & (r > 40))
    poser("bord_du_pied", z < -106.3)
    e1 = np.array([0, 1, 0]) - np.multiply((a, b, c), b)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross((a, b, c), e1)
    poser("coeur_de_soupape", (hauteur > 2) & (x < 36) & (np.hypot(points @ e1 - 0.61, points @ e2 + 54.55) < 1.4))
    bague = (z > -38.6) & (z <= -24.3)
    poser("logo", bague & (z > -33.6) & (z < -28.7) & (tour > -122.3) & (tour < -104.6))
    poser("logo", bague & (z > -34.4) & (z < -27.7) & (tour > -103.2) & (tour < -55.6))
    return sortie


def poses_qui_voient(surface):
    """Nombre de poses qui voient chaque cellule."""
    compte = np.zeros(len(surface), np.uint8)
    for k in range(surface.obj.n_poses):
        compte[surface.visibles(k)[0]] += 1
    return compte


def cote(tour, z):
    """Cible sur le flanc : angle autour de l'axe en degrés, hauteur en mm."""
    return ("cote", tour, z)


def haut(x, y):
    return ("haut", x, y)


# (zone A, cible A, zone B, cible B, réponse, confiance, pose conseillée, raison)
PAIRES = [
    ("corps_du_bas", cote(108, -75), "corps_du_bas", cote(-72, -75), "meme", "sure", None, "Deux facettes opposées de la même pièce."),
    ("corps_du_bas", cote(108, -70), "corps_du_haut", cote(90, 5), "meme_finition_differente", "sure", None, "Métal nu des deux côtés. Le haut est plus satiné, le bas un peu plus bleuté."),
    ("corps_du_haut", cote(-55, 10), "couvercle", haut(-10, -28), "meme_finition_differente", "sure", None, "Métal nu des deux côtés. Le couvercle est plus lisse."),
    ("bague", cote(100, -31), "corps_du_haut", cote(100, -14), "meme_finition_differente", "moyenne", None, "Aucun joint entre les deux sur le scan, reflet aussi neutre. La bague est tournée."),
    ("bague", cote(-150, -31), "corps_du_bas", cote(-145, -55), "meme_finition_differente", "moyenne", None, "Reflets nets et neutres des deux côtés du joint."),
    ("nervures", haut(-4.4, 32), "couvercle", haut(-10, 32), "meme_finition_differente", "sure", None, "La nervure est coulée avec le panneau. Elle est polie et bombée."),
    ("nervures", haut(-4.4, 32), "nervures", haut(-25.5, -33), "meme", "sure", None, "Deux nervures opposées."),
    ("nervures", haut(-57, -8.2), "nervures", haut(18.5, 23), "meme", "sure", None, "Le chevron du bec est une marche, la nervure un filet : même bord bombé du couvercle."),
    ("poignee", ("cote", 0, 30), "poignee", ("bout", 0, 0), "meme", "sure", None, "Le dos et le bout de la poignée, une seule pièce."),
    ("poignee", haut(60, -1), "bouton", haut(-15, -8), "meme_finition_differente", "moyenne", None, "Même reflet faible et large. La poignée a un grain plus gros."),
    ("bouton", haut(-15, -0.4), "bouton", ("flanc", 90, 74), "meme", "sure", None, "Dessus et flanc du bouton."),
    ("bouton", ("flanc", -90, 68), "couvercle", haut(-15, -15), "differente", "sure", None, "Plastique contre métal, de part et d'autre du pied du bouton."),
    ("poignee", ("patte", 38, 30), "corps_du_haut", cote(35, 28), "differente", "sure", None, "La patte de la poignée contre la paroi. Mêmes gris sous beaucoup de lampes."),
    ("poignee", haut(70, -1), "corps_du_bas", cote(36, -70), "differente", "sure", None, "Plastique noir contre métal sombre hors de son reflet."),
    ("soupape", ("soupape", 3.6, 90), "corps_du_bas", cote(12, -56), "differente", "sure", 21, "Laiton jaune vissé dans le corps."),
    ("soupape", ("soupape", 3.2, 200), "poignee", ("bout", 0, 0), "differente", "sure", None, "Laiton contre plastique."),
    ("corps_du_bas", cote(-6, -49.3), "soupape", ("soupape", 3.4, 150), "differente", "sure", 21, "Le jaune de la paroi est l'image de la soupape dans le métal poli."),
    ("bague", ("pres", -12.9, -25.0), "soupape", ("soupape", 3.4, 150), "differente", "sure", 14, "Le jaune de la bague à cet endroit est le reflet de la soupape."),
    ("bague", ("pres", -12.9, -25.0), "bague", cote(60, -31), "meme", "sure", 14, "Le reflet jaune ne change pas la matière de la bague."),
    ("charniere", haut(31, 0), "couvercle", haut(16, 7), "meme", "sure", None, "Le chapeau de la charnière prolonge le couvercle."),
    ("charniere", haut(42, -1), "couvercle", haut(-30, 25), "meme", "moyenne", None, "Le bloc central répond comme le couvercle. Même métal supposé."),
    ("charniere", haut(44, -9), "poignee", haut(55, -8), "differente", "sure", None, "Métal contre plastique, de part et d'autre de la fente."),
    ("couvercle", haut(-67, -1), "couvercle", haut(-40, 10), "meme", "sure", None, "Le dessus du bec et un panneau, de chaque côté du chevron."),
    ("corps_du_haut", cote(172, 20), "corps_du_haut", cote(55, 10), "meme", "sure", None, "Le bec et une facette du corps."),
    ("couvercle", haut(-12, 40), "couvercle", haut(-20, -42), "meme", "sure", None, "Deux panneaux opposés. L'un brille quand l'autre est sombre."),
    ("corps_du_bas", cote(54, -90), "couvercle", haut(10, 25), "meme_finition_differente", "sure", None, "Deux pièces éloignées, même métal nu."),
    ("bouton", ("flanc", 60, 76), "corps_du_haut", cote(60, 25), "differente", "sure", None, "Gris voisins sans reflet, mais le métal a un reflet net et le bouton non."),
    ("poignee", ("arche", 0, 0), "poignee", haut(74, -1), "meme", "sure", None, "L'intérieur sombre de l'arche et le dos, une seule pièce."),
    ("logo", ("pres", -98.0, -30.3), "bague", cote(-135, -31), "ne_sait_pas", "sure", 1, "Encre ou métal noirci : question ouverte."),
    ("rainure_du_joint", ("pres", 120, -39.4), "bague", cote(120, -31), "ne_sait_pas", "sure", None, "Joint ou fond de rainure en métal."),
    ("rebord_sous_la_charniere", haut(40, -10), "poignee", ("patte", 38, 30), "meme", "moyenne", 6, "Même pièce sur le scan, et même réponse en lumière directe. Le rebord paraît clair à cause du métal au-dessus."),
    ("interieur_du_bec", haut(-73.5, -1), "corps_du_haut", cote(172, 20), "ne_sait_pas", "sure", 76, "Dépôt de café, ou métal éclairé par des rebonds."),
    ("axe_de_charniere", ("axe", 41.6, 50.2), "charniere", haut(44, -9), "ne_sait_pas", "sure", 0, "Acier ou aluminium, trop petit pour trancher."),
    ("coeur_de_soupape", ("soupape", 0, 0), "soupape", ("soupape", 3.4, 150), "ne_sait_pas", "sure", 21, "Le fond du trou est peut-être un autre métal."),
]


def _cibler(points, cible):
    """Distance de chaque point à une cible donnée en repère de la cafetière."""
    x, y, z = points.T
    dx, dy = x - CENTRE[0], y - CENTRE[1]
    r = np.hypot(dx, dy)
    genre, a, b = cible
    if genre in ("cote", "pres", "flanc"):
        ecart = np.radians((np.degrees(np.arctan2(dy, dx)) - a + 180) % 360 - 180)
        return np.hypot(ecart * (8.0 if genre == "flanc" else r), z - b)
    if genre == "haut":
        return np.hypot(x - a, y - b) + 0.05 * np.maximum(z.max() - z, 0)
    if genre == "bout":
        return np.hypot(np.hypot(x - 56, z + 32), np.minimum(np.abs(y - 6.5), np.abs(y + 12.2)))
    if genre == "patte":
        return np.hypot(np.hypot(x - a, z - b), np.minimum(np.abs(y - 10.2), np.abs(y + 12.2)))
    if genre == "arche":
        return np.hypot(np.hypot(x - 64, z - 5), y + 1)
    if genre == "axe":
        return np.hypot(np.hypot(x - a, z - b), y + 11)
    if genre == "soupape":
        return np.hypot(y - 1.2 - a * np.cos(np.radians(b)), z + 52.3 - a * np.sin(np.radians(b)))
    raise ValueError(genre)


def paires(surface, zone, points, vues):
    """Points des paires : la cellule la plus proche de la cible, dans sa zone, bien vue et loin d'un bord."""
    from scipy.spatial import cKDTree

    arbre = cKDTree(points)
    liste = []
    for i, (za, ca, zb, cb, reponse, confiance, pose, raison) in enumerate(PAIRES, start=1):
        bouts = []
        for nom, cible in ((za, ca), (zb, cb)):
            candidates = np.flatnonzero((zone == NUMERO[nom]) & (vues >= min(8, vues[zone == NUMERO[nom]].max())))
            ordre = candidates[np.argsort(_cibler(points[candidates], cible))[:400]]
            choix = ordre[0]
            for marge in (0.35,) if cible[0] == "pres" else (0.9, 0.6, 0.35):
                purs = [c for c in ordre if (zone[arbre.query_ball_point(points[c], marge)] == zone[c]).all()]
                if purs:
                    choix = purs[0]
                    break
            poses = [k for k in range(surface.obj.n_poses) if len(surface.visibles(k, [choix])[0])]
            bouts.append({"point": [round(float(v), 3) for v in surface.position[choix]],
                          "normale": [round(float(v), 3) for v in surface.normale[choix]], "zone": NUMERO[nom], "poses": poses})
        paire = {"id": i, "a": bouts[0], "b": bouts[1], "reponse": reponse, "confiance": confiance, "raison": raison, "auteur": NOM}
        if pose is not None:
            paire["pose"] = pose
        liste.append(paire)
    return liste


def generer():
    surface = cellules.ouvrir(JEU, OBJET, TIER)
    points, normales = surface.position @ REPERE.T, surface.normale @ REPERE.T
    nervures = axes_nervures(points, normales)
    vues = poses_qui_voient(surface)
    # Une cellule isolée peut manquer dans toutes les poses alors que ses voisines sont vues : on lisse avant de juger.
    from scipy.spatial import cKDTree

    voisines = cKDTree(surface.position).query(surface.position, k=20, workers=-1)[1]
    memes = np.einsum("ijk,ik->ij", normales[voisines], normales) > 0.3
    vue = ((vues[voisines] > 0) & memes).sum(1) / memes.sum(1) > 0.25
    sommets, triangles = np.asarray(surface.obj.maillage.vertices), np.asarray(surface.obj.maillage.faces)
    faces = np.empty(len(triangles), np.uint8)
    for debut in range(0, len(faces), cellules.BLOC):
        bloc = slice(debut, debut + cellules.BLOC)
        cellule = surface.face_cellule[bloc]
        faces[bloc] = decouper(sommets[triangles[bloc]].mean(1) @ REPERE.T, normales[cellule], nervures)
        faces[bloc][~vue[cellule]] = NUMERO["recoins_mal_vus"]
    legende = zones.verifier({
        "materiaux": MATERIAUX, "annotateur": NOM, "date": DATE, "tier": TIER, "ignorer_dos": True, "zones": ZONES,
        "variantes": VARIANTES, "doutes": [f"{z['nom']} : {z['raison']}" for z in ZONES if z["statut"] == "incertain"],
        "methode": "limites posées sur la géométrie du scan et contrôlées sur les photos d8, deux annotateurs indépendants, "
                   "voir fiche.md", "statut": "proposition à relire",
    })
    base = annotation.dossier(JEU, OBJET, NOM)
    base.mkdir(parents=True, exist_ok=True)
    np.save(base / "zone_faces.npy", faces)
    np.save(base / "materiau_faces.npy", zones.materiau_faces(legende, faces))
    (base / "materiaux.json").write_text(json.dumps(legende, indent=1, ensure_ascii=False), encoding="utf-8")
    (base / "fiche.md").write_text(FICHE, encoding="utf-8")
    zone = surface.depuis_faces(faces)
    contenu = {"format": 1, "paires": paires(surface, zone, points, vues)}
    (base / "paires.json").write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    aires = np.bincount(zone, surface.aire, len(ZONES) + 1) / surface.aire.sum()
    return base, {z["nom"]: round(100 * float(aires[z["id"]]), 2) for z in ZONES}


if __name__ == "__main__":
    dossier, parts = generer()
    print(dossier)
    for nom, part in parts.items():
        print(f"{nom:28} {part:6.2f} % de la surface")

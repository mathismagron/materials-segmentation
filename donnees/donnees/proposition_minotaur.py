"""Proposition d'annotation par zones de `minotaur` (base de Bonn). Lancement : `python -m donnees.proposition_minotaur`.

La limite entre le bronze à nu et la couche verte suit l'usure : aucune forme simple ne la décrit. Elle est tracée par deux
mesures de couleur prises sur les photos (`photometrie.py`), sans aucun réseau : la couleur hors du reflet et la couleur du
reflet. Là où elles hésitent ou se contredisent, la zone est incertaine. Le socle, le creux et les détails sont posés sur la
géométrie. Le résultat va dans `annotation/claude/`, jamais dans la vérité.

Repère de l'objet, en mm : x vers la gauche quand on regarde la tête de face, y vers l'avant, z vers le haut, 0 sur le
dessus du marbre, au centre du pied.
"""

import numpy as np

from . import cellules, photometrie, proposition
from .proposition import vue

JEU, OBJET, TIER, NOM = "bonn2011", "minotaur", "d8", "claude"
DATE = "2026-12-26"
REPERE = np.array([[0.102229, 0.99476, 0.001511], [0.994737, -0.102237, 0.00673], [0.006849, 0.000815, -0.999976]])
ORIGINE = np.array([-2.1655, 5.6468, 7.2321])
RAYON, RAYON_REFLET = 0.25, 0.4  # mm, voisinages sur lesquels la couleur du fond et celle du reflet sont moyennées
# Rouge / vert hors du reflet (32 à 50 degrés) : 1,17 et 1,35 bordent le creux entre les deux familles
COUCHE_FOND, BRONZE_FOND = 1.17, 1.35
# Rouge / bleu du reflet (0 à 15 degrés, fond retiré) : 95 % de la couche est sous 1,23, 95 % du bronze au-dessus de 1,42
COUCHE_REFLET, BRONZE_REFLET = 1.25, 1.50
JAUNE = (1.25, 0.72)  # reflet plus jaune que cuivré : rouge/vert et bleu/vert au plus
ILOT = 0.6  # mm2, plus petite tache gardée sûre


def mesurer(surface):
    """Couleurs de chaque cellule, NaN si trop peu de mesures.

    `hors` et `mi` : rouge/vert de la lumière reçue loin du reflet et à mi-chemin. `couleur` : rouge/bleu du reflet seul. `jaune` : part
    de reflet jaune autour. `fond` : couleur RVB loin du reflet. Au-delà de 50 degrés, la vue rase la surface et déborde sur les
    voisines : on ne s'en sert que faute de mieux.
    """
    reflectance, nombre = photometrie.mesurer(JEU, OBJET, TIER)
    pres = photometrie.voisinage(surface, RAYON)
    fond, n_fond = photometrie.lisser(reflectance, nombre, pres, 32, 50)
    rasant, n_rasant = photometrie.lisser(reflectance, nombre, pres, 32, 90)
    fond, n_fond = np.where((n_fond > 5)[:, None], fond, rasant), np.where(n_fond > 5, n_fond, n_rasant)
    milieu, n_milieu = photometrie.lisser(reflectance, nombre, pres, 6, 22)
    large = photometrie.voisinage(surface, RAYON_REFLET, 90)
    pic, n_pic = photometrie.lisser(reflectance, nombre, large, 0, 15)
    reflet = np.maximum(pic - photometrie.lisser(reflectance, nombre, large, 32, 90)[0], 1e-5)
    hors = np.where(n_fond > 5, fond[:, 0] / np.maximum(fond[:, 1], 1e-9), np.nan)
    mi = np.where(n_milieu > 8, milieu[:, 0] / np.maximum(milieu[:, 1], 1e-9), np.nan)
    vu = (n_pic > 8) & (reflet[:, 1] > 0.03)
    couleur = np.where(vu, reflet[:, 0] / reflet[:, 2], np.nan)
    jaune = vu & (reflet[:, 0] < JAUNE[0] * reflet[:, 1]) & (reflet[:, 2] < JAUNE[1] * reflet[:, 1])
    i, ok = photometrie.voisinage(surface, 0.6, 150)
    return {"hors": hors, "mi": mi, "couleur": couleur, "fond": fond, "reflet": np.where(vu[:, None], reflet, np.nan),
            "jaune": (jaune[i] & ok).sum(1) / np.maximum((vu[i] & ok).sum(1), 1)}


def usure(surface, m):
    """1 couche verte, 2 bronze à nu, 3 entre les deux. Une petite tache isolée n'est jamais dite sûre."""
    hors, mi, couleur = m["hors"], m["mi"], m["couleur"]
    # Les deux mesures doivent s'accorder. L'une peut être juste sous son seuil si l'autre est franche.
    vu = ~np.isnan(couleur)
    bronze = vu & (((couleur > BRONZE_REFLET) & (hors > 1.1)) | ((couleur > 1.35) & (hors > BRONZE_FOND)))
    couche = vu & (((couleur < COUCHE_REFLET) & ~(hors > 1.27)) | ((couleur < 1.4) & ~(hors > 1.1)))
    # Reflet jamais assez fort pour en lire la couleur : le fond et le milieu décident, s'ils disent la même chose.
    haut, bas = np.fmax(hors, mi), np.fmin(hors, mi)
    olive = (hors < 1.45) & (m["fond"][:, 2] < 0.64 * m["fond"][:, 1])
    bronze |= ~vu & (bas > 1.28) & (haut > BRONZE_FOND) & ~olive
    couche |= ~vu & (haut < COUCHE_FOND)
    genre = np.where(bronze, 2, np.where(couche, 1, 3))
    # D'abord les hésitations minuscules, qui sont du bruit de mesure : elles prennent la matière qui les entoure.
    i, ok = photometrie.voisinage(surface, 0.45, 60, 0.2)
    for _ in range(3):
        petite = (genre == 3) & (proposition.ilots(surface, genre) < ILOT / 2)
        votes = np.stack([((genre[i] == g) & ok & ~petite[i]).sum(1) for g in (1, 2, 3)])
        genre = np.where(petite & (votes.max(0) > 0), votes.argmax(0) + 1, genre)
        genre[(genre != 3) & (proposition.ilots(surface, genre) < ILOT)] = 3
    # Une tache rouge dont on n'a jamais vu le reflet peut être une couche rouge aussi bien que du métal.
    tache = proposition.taches(surface, genre)
    part = np.bincount(tache, surface.aire * vu) / np.bincount(tache, surface.aire)
    genre[(genre == 2) & (part[tache] < 0.1)] = 3
    return genre


def dessous(points):
    """Hauteur du bord inférieur du socle sous chaque point : un plan ajusté aux points les plus bas de chaque carré de 2 mm."""
    socle = points[points[:, 2] < -6]
    carre = np.unique(np.floor(socle[:, :2] / 2).astype(int), axis=0, return_inverse=True)[1].ravel()
    ordre = np.lexsort((socle[:, 2], carre))
    bas = socle[ordre[np.r_[True, np.diff(carre[ordre]) > 0]]]
    for _ in range(4):
        plan = np.linalg.lstsq(np.column_stack([bas[:, :2], np.ones(len(bas))]), bas[:, 2], rcond=None)[0]
        ecart = bas[:, 2] - np.column_stack([bas[:, :2], np.ones(len(bas))]) @ plan
        bas = bas[ecart < max(ecart.std(), 0.1)]
    return points[:, :2] @ plan[:2] + plan[2]


def decouper(surface):
    """Numéro de zone de chaque cellule. L'ordre compte : la dernière règle gagne."""
    from scipy.spatial import cKDTree

    points, normales = (surface.position - ORIGINE) @ REPERE.T, surface.normale @ REPERE.T
    x, y, z = points.T
    m = mesurer(surface)
    hors, fond, genre = m["hors"], m["fond"], usure(surface, m)
    sortie = np.full(len(surface), NUMERO["couche_verte"], np.uint8)

    def poser(nom, ou):
        sortie[ou] = NUMERO[nom]

    statue = z > 0.3
    poser("bronze", genre == 2)
    poser("metal_jaune", (genre == 2) & (m["jaune"] > 0.5))
    poser("usure", genre == 3)
    couche = genre == 1
    poser("poils", couche & (z > 54.6) & (np.abs(x - 0.4) < 9.7) & (y > -7) & (y < 5.5))
    poser("couche_brune", couche & (z > 9.3) & (z < 12.3) & (y > 0.6) & (np.abs(x) < 6.6) & (normales[:, 2] > 0.35))
    # Dos du cou : un brun continu, bien moins rouge que le bronze.
    poser("dos_du_cou", (couche | (hors < 1.3)) & (z > 13.5) & (z < 25.2) & (y < -3) & (normales[:, 1] < -0.8))
    poser("bande_turquoise", (hors < 0.82) & (z > 22.5) & (z < 30) & (y < -3.5) & (np.abs(x) < 4.2) & (normales[:, 1] < -0.3))
    olive = couche & (fond[:, 2] < 0.62 * fond[:, 1])
    poser("masse_olive", olive & (np.linalg.norm(points - [-9.5, -0.5, 51.6], axis=1) < 3.6))
    poser("masse_olive", olive & (np.linalg.norm(points - [11.0, -3.1, 51.5], axis=1) < 2.4))
    # L'intérieur du creux regarde vers son propre centre, à l'inverse de tout le reste de la tête.
    vers = np.array([-1.5, -2.0, 43.0]) - points
    dedans = (np.einsum("ij,ij->i", vers, normales) > 0) & (z > 28) & (z < 58) & (np.abs(x + 1.5) < 9) & (y > -7) & (y < 6)
    tache = proposition.taches(surface, dedans)
    dedans = tache == np.bincount(tache, surface.aire * dedans).argmax()  # sans la bouche ni les plis
    dedans |= (z > 36) & (z < 50) & (np.abs(x + 1) < 6) & (y > 1) & (y < 7.5) & (normales[:, 1] < -0.3)
    poser("interieur_du_creux", dedans & (couche | ~(hors > COUCHE_FOND)))
    poser("fond_du_creux", dedans & (z < 34) & ~(genre == 2))
    poser("arete_du_front", (genre != 2) & (np.abs(z - 51.75) < 0.65) & (y > 1) & ~dedans & (np.abs(x) < 9.8) & (normales[:, 2] > -0.6))
    poser("marbre", ~statue)
    face_avant = (points @ np.array([0.262, 0.965, 0])) > 20.5
    trainee = (fond[:, 2] / np.maximum(fond[:, 1], 1e-9) < 0.88) & face_avant & (z < -0.4) & (z > -8) & (x > -14) & (x < 8)
    poser("trainee_jaune", trainee)
    poser("bas_du_socle", ~statue & (z < dessous(points) + 0.95))
    pied = statue & (z < 0.6)
    distance = cKDTree(points[pied]).query(points, distance_upper_bound=0.45, workers=-1)[0]
    poser("joint_du_pied", (np.isfinite(distance) & ~statue) | (statue & (z < 0.55)))
    return sortie, {**m, "points": points, "normales": normales, "genre": genre}


COUCHE, BRONZE, MARBRE = "couche_verte", "bronze", "marbre"
R_COUCHE = {"texte": "La couche verte", "matiere": COUCHE}
R_BRONZE = {"texte": "Le bronze à nu", "matiere": BRONZE}
R_MARBRE = {"texte": "Le marbre du socle", "matiere": MARBRE}
ZONES = [
    {"nom": "couche_verte", "matiere": COUCHE,
     "raison": "Tout ce qui recouvre le métal, du vert vif au presque noir. La couleur du fond change beaucoup, mais le reflet est blanc "
               "partout où il se mesure (@M:couche_verte@ % de la zone). Le reste s'y rattache par la couleur du fond et la continuité."},
    {"nom": "poils", "matiere": COUCHE, "ordre": 1, "question": "Les poils bruns du dessus sont-ils de la même couche que le reste ?",
     "raison": "Brun-gris, avec du vert dans les creux. Le reflet est aussi blanc que celui de la couche verte. Il paraît plus faible, "
               "sans doute parce que chaque boucle est bombée. Contour approché.",
     "indices": "couleur du reflet, rouge et bleu pour un vert de 1 : @R:poils@, couche verte @R:couche_verte@, bronze @R:bronze@",
     "reponses": [{"texte": "Oui, la même couche", "matiere": COUCHE}, {"texte": "Non, une autre matière", "matiere": "couche_brune"}],
     "vues": [vue(13, "de dessus", vue="mediane"), vue(17, "de face", vue="mediane"), vue(13, "une lampe", 2)]},
    {"nom": "couche_brune", "titre": "marche brun olive du cou", "matiere": COUCHE, "ordre": 2,
     "question": "Le brun olive de la marche, à l'avant du cou, est-il la même couche que le vert ?",
     "raison": "Bande lisse, de la couleur d'un vernis brun. Son reflet est blanc et presque aussi fort que celui du vert sombre. Seule la "
               "couleur du fond change. Contour approché.",
     "indices": "couleur du reflet, rouge et bleu pour un vert de 1 : @R:couche_brune@, couche verte @R:couche_verte@",
     "reponses": [{"texte": "Oui, la même couche", "matiere": COUCHE}, {"texte": "Non, un vernis ou une patine à part", "matiere": "couche_brune"}],
     "vues": [vue(24, "la marche", vue="mediane"), vue(24, "ses reflets"), vue(17, "de face", vue="mediane")]},
    {"nom": "dos_du_cou", "titre": "dos du cou, brun", "matiere": COUCHE, "ordre": 3,
     "question": "Le brun du dos du cou est-il aussi la même couche ?",
     "raison": "Même brun que la marche avant, et il passe au vert sans bord franc vers le bas. Mais son plein reflet n'est presque jamais "
               "vu. Le peu qui s'en mesure est blanc, et plus faible que celui du vert. Les deux annotateurs le rattachent à la couche.",
     "indices": "lumière reçue de 6 à 10 degrés du reflet, fond retiré : 1,08 en rouge et 1,04 en bleu pour un vert de 1, quatre fois plus faible "
                "que sur la marche",
     "reponses": [{"texte": "Oui, la même couche", "matiere": COUCHE}, {"texte": "Non, un vernis ou une patine à part", "matiere": "couche_brune"}],
     "vues": [vue(14, "tout le dos du cou", vue="mediane"), vue(7, "un peu de reflet", 0), vue(26, "de côté", vue="mediane")]},
    {"nom": "bronze", "titre": "bronze à nu", "matiere": BRONZE,
     "raison": "Museau, menton, oreilles, pointes des cornes et bord du pied : là où la couche est usée, le reflet est fort et cuivré."},
    {"nom": "metal_jaune", "titre": "métal au reflet jaune", "statut": "incertain", "matiere": BRONZE, "ordre": 4,
     "raison": "Au bout des deux cornes, et par petites taches au dos des oreilles et à l'arrière du pied, le métal nu a un reflet jaune pâle "
               "au lieu de cuivré. Soit le même bronze, moins terni, soit un métal jaune sous une peau cuivrée. Le passage est continu.",
     "indices": "couleur du reflet, rouge et bleu pour un vert de 1 : @R:metal_jaune@, reste du métal nu @R:bronze@. Un des deux annotateurs "
                "y voit un autre métal, l'autre hésite",
     "reponses": [{"texte": "Le même bronze, moins terni", "matiere": BRONZE}, {"texte": "Un autre métal, plus jaune", "matiere": "metal_jaune"}],
     "vues": [vue(7, "les deux pointes de dos", vue="mediane"), vue(7, "sous toutes les lampes"), vue(26, "de trois quarts", vue="mediane")]},
    {"nom": "usure", "titre": "bords usés", "statut": "incertain", "matiere": None, "ordre": 5,
     "raison": "Entre le vert et le bronze, la couche s'amincit : une bande de 0,2 à 1 mm le plus souvent, jusqu'à 2 mm autour du museau et dans "
               "la bouche, et de petites taches sur les joues, les oreilles et le pied. Les mesures de couleur y hésitent ou se "
               "contredisent. Une tache rouge sombre sous une corne en fait partie : on ne l'a jamais vue en plein reflet.",
     "reponses": [R_COUCHE, R_BRONZE],
     "vues": [vue(17, "autour du museau", vue="mediane"), vue(7, "le pied, à l'arrière", vue="mediane"),
              vue(14, "tache rouge sous la corne", vue="mediane")]},
    {"nom": "arete_du_front", "titre": "arête du front", "statut": "incertain", "matiere": None, "ordre": 6,
     "raison": "Fin bourrelet au-dessus des yeux, un peu rose et jaune. Le métal affleure sans doute par endroits, mais en traits plus "
               "fins que ce que les photos montrent. Les deux annotateurs y voient la couche.",
     "reponses": [R_COUCHE, R_BRONZE],
     "vues": [vue(17, "de face", vue="mediane"), vue(6, "de dessus", vue="mediane")]},
    {"nom": "masse_olive", "titre": "masse olive sous les cornes", "statut": "incertain", "matiere": COUCHE, "ordre": 7,
     "raison": "Une masse olive, unie et mate, remplit l'angle entre la corne, l'œil et l'oreille, de chaque côté. Tout brille autour, pas elle. "
               "De la couche verte plus épaisse, ou un dépôt (cire, colle).",
     "indices": "réflectance presque plate, de 0,027 en plein reflet à 0,034 hors reflet",
     "reponses": [R_COUCHE, {"texte": "De la cire, de la colle ou un autre dépôt", "matiere": "depot"}],
     "vues": [vue(5, "sous la corne", vue="mediane"), vue(5, "sous toutes les lampes"), vue(11, "un autre angle", vue="mediane")]},
    {"nom": "interieur_du_creux", "titre": "intérieur de la tête", "statut": "incertain", "matiere": COUCHE, "ordre": 8,
     "raison": "La tête est creuse et ouverte à l'arrière. Dedans, le vert est plus vif et plus rugueux que dehors. Sans doute la même couche, "
               "jamais frottée, mais le haut n'est jamais vu en plein reflet et la lumière y rebondit d'une paroi à l'autre. La plaque "
               "claire du fond est sans doute une facette qui brille : sans reflet, elle ne se distingue plus.",
     "reponses": [R_COUCHE, {"texte": "Un dépôt vert à part", "matiere": "depot_vert"}],
     "vues": [vue(14, "la plaque claire", 0), vue(7, "sous une autre lampe", 1), vue(12, "de côté", 0)]},
    {"nom": "fond_du_creux", "titre": "bas de l'intérieur de la tête", "statut": "incertain", "matiere": COUCHE, "ordre": 9,
     "raison": "En bas du creux, une croûte brun-gris à gros grains, avec un peu de brun lisse et de vert. De la saleté ou une fonte brute sous la "
               "même couche ne changeraient pas la matière. De la terre du moule restée dedans, si. Contour approché.",
     "indices": "couleur du reflet, rouge et bleu pour un vert de 1 : @R:fond_du_creux@, comme la couche verte @R:couche_verte@",
     "reponses": [R_COUCHE, {"texte": "De la terre du moule, ou autre chose", "matiere": "terre"}],
     "vues": [vue(14, "en bas du creux", 6), vue(0, "d'en haut", 0), vue(7, "le bord", vue="mediane")]},
    {"nom": "bande_turquoise", "statut": "incertain", "matiere": COUCHE, "ordre": 10,
     "raison": "Bande turquoise de 6 mm sur 2, à bord franc, en haut du dos du cou, avec deux gouttes juste dessous. Elle paraît mate et "
               "poudreuse. Un dépôt de vert-de-gris, ou la couche verte plus épaisse.",
     "indices": "réflectance au centre à 10-15, 15-22 et 32-50 degrés du reflet : 0,039, 0,036 et 0,036, donc aucun reflet visible. Au-dessous "
                "de 10 degrés, presque aucune mesure",
     "reponses": [R_COUCHE, {"texte": "Un vert-de-gris poudreux, à part", "matiere": "vert_de_gris"}],
     "vues": [vue(14, "bande claire en haut du cou", vue="mediane"), vue(7, "une lampe", 1), vue(26, "de côté", vue="mediane")]},
    {"nom": "marbre", "matiere": MARBRE,
     "raison": "Pierre polie, blanche, noire et brune. Son reflet, vu surtout sur le dessus, est net et blanc. Les veines sont dans la pierre : "
               "elles ne changent pas la matière. Le cuivré du dessus, devant le pied, est le reflet du bronze."},
    {"nom": "trainee_jaune", "titre": "traînée jaune du marbre", "statut": "incertain", "matiere": MARBRE, "ordre": 11,
     "raison": "Traînée jaune de 15 mm sur un flanc, avec un petit relief et deux creux rosés. Son reflet est aussi fort que celui du marbre "
               "voisin, ce qui va plutôt dans le sens d'une veine de la pierre. La couleur et le relief laissent un doute.",
     "indices": "ce que le reflet ajoute à 6-10 degrés : 0,023 sur la traînée, 0,022 sur le marbre voisin",
     "reponses": [{"texte": "Une veine du marbre", "matiere": MARBRE}, {"texte": "Un mastic ou un dépôt", "matiere": "mastic"}],
     "vues": [vue(17, "de face", vue="mediane"), vue(10, "près du reflet", 0), vue(16, "de côté", vue="mediane")]},
    {"nom": "bas_du_socle", "titre": "bord du bas du socle", "statut": "incertain", "matiere": MARBRE, "ordre": 12,
     "raison": "Liseré rosé et grenu de moins de 1 mm, tout en bas. La tranche brute du marbre, de la colle ou un feutre. On ne le voit "
               "que de biais, au ras du plateau.",
     "reponses": [R_MARBRE, {"texte": "De la colle ou un feutre", "matiere": "colle"}],
     "vues": [vue(20, "en bas à droite", vue="mediane"), vue(7, "en bas à droite", vue="mediane")]},
    {"nom": "joint_du_pied", "titre": "contact du pied et du marbre", "statut": "incertain", "matiere": None, "ordre": 13,
     "raison": "Ligne sombre d'un demi-millimètre tout autour du pied : l'ombre, de la saleté ou de la colle.",
     "reponses": [R_MARBRE, R_COUCHE, {"texte": "De la colle", "matiere": "colle"}],
     "vues": [vue(7, "ligne sombre sous le pied", vue="mediane"), vue(24, "devant", vue="mediane")]},
    {"nom": "recoins_mal_vus", "statut": "incertain", "matiere": None, "ordre": 14,
     "raison": "Deux petites surfaces qu'aucune photo choisie ne montre : sous le socle, et au plafond du creux de la tête. Rien à voir, donc "
               "rien à décider : laisser incertain.",
     "reponses": [R_COUCHE, R_MARBRE], "vues": [vue(14, "le plafond du creux est caché en haut", vue="mediane")]},
]
NUMERO = proposition.numeroter(ZONES)
MATERIAUX = [
    {"nom": COUCHE, "couleur": [60, 200, 110],
     "description": "couche qui recouvre le métal, du vert vif au brun et au noir : reflet blanc. Les auteurs disent « green paint »"},
    {"nom": BRONZE, "couleur": [255, 140, 40], "description": "métal à nu là où la couche est usée : reflet jaune à cuivré"},
    {"nom": MARBRE, "couleur": [90, 150, 255], "description": "socle en pierre polie veinée : reflet blanc et net"},
]
# (zone, pose, colonne, ligne) de chaque point dans la photo de cette pose, puis réponse, confiance et raison.
PAIRES = [
    (("bronze", 17, 129, 294), ("bronze", 17, 145, 336), "meme", "sure", "Museau et lèvre du bas, cuivrés tous les deux."),
    (("bronze", 17, 129, 294), ("bronze", 17, 157, 482), "meme", "sure", "Museau et bord du pied, deux endroits usés."),
    (("bronze", 17, 145, 336), ("bronze", 17, 245, 224), "meme", "sure", "Lèvre du bas et bord d'une oreille."),
    (("bronze", 17, 129, 294), ("bronze", 7, 71, 62), "meme", "sure", "Museau et bas d'une pointe de corne, cuivrés tous les deux."),
    (("metal_jaune", 7, 71, 42), ("bronze", 7, 71, 62), "ne_sait_pas", "sure", "Jaune au bout de la corne, cuivré juste dessous : même bronze plus ou moins terni, ou deux métaux."),
    (("metal_jaune", 7, 71, 42), ("metal_jaune", 7, 248, 52), "meme", "sure", "Le bout jaune des deux cornes."),
    (("metal_jaune", 7, 48, 243), ("metal_jaune", 7, 71, 42), "meme", "moyenne", "Dos d'une oreille et bout de corne, même reflet jaune."),
    (("couche_verte", 17, 140, 250), ("bronze", 17, 129, 294), "differente", "sure", "Front couvert, museau usé : reflet blanc contre reflet cuivré."),
    (("bronze", 7, 71, 62), ("couche_verte", 7, 70, 82), "differente", "sure", "De part et d'autre du bord net de l'usure."),
    (("bronze", 17, 241, 222), ("couche_verte", 17, 238, 240), "differente", "sure", "Bord usé et intérieur de l'oreille."),
    (("bronze", 24, 150, 476), ("couche_verte", 24, 150, 440), "differente", "sure", "Bord du pied et vert du pied, quelques millimètres plus haut."),
    (("couche_verte", 17, 140, 250), ("couche_verte", 17, 190, 305), "meme", "sure", "Vert presque noir et vert clair : seule la couleur change."),
    (("couche_verte", 17, 155, 262), ("couche_verte", 17, 150, 385), "meme", "sure", "Bas du front et cou."),
    (("couche_verte", 17, 48, 135), ("couche_verte", 17, 250, 135), "meme", "sure", "Une corne olive, l'autre bleutée."),
    (("couche_verte", 17, 250, 135), ("poils", 17, 150, 183), "meme", "moyenne", "Le brun des poils a le même reflet blanc."),
    (("poils", 13, 150, 100), ("couche_verte", 24, 150, 440), "meme", "moyenne", "Brun contre vert, reflets de même couleur."),
    (("poils", 13, 150, 100), ("bronze", 17, 157, 482), "differente", "sure", "Le brun des poils n'est pas du métal nu : son reflet est blanc."),
    (("couche_brune", 24, 130, 405), ("couche_verte", 17, 135, 235), "meme", "moyenne", "Brun olive brillant et vert sombre brillant."),
    (("dos_du_cou", 14, 150, 395), ("couche_brune", 24, 130, 405), "meme", "moyenne", "Le même brun, derrière et devant le cou."),
    (("interieur_du_creux", 14, 110, 250), ("couche_verte", 17, 190, 305), "ne_sait_pas", "sure", "Le vert de l'intérieur et celui de la joue : même couche, ou dépôt plus épais."),
    (("interieur_du_creux", 14, 165, 262), ("interieur_du_creux", 14, 110, 250), "meme", "moyenne", "La plaque claire est sans doute une facette qui brille, pas une autre matière."),
    (("marbre", 17, 35, 515), ("marbre", 17, 118, 565), "meme", "sure", "Veine blanche et veine noire de la même pierre."),
    (("marbre", 21, 77, 536), ("marbre", 21, 208, 508), "meme", "sure", "Veine brune et veine blanche."),
    (("marbre", 17, 118, 565), ("couche_verte", 17, 48, 135), "differente", "sure", "Deux tons sombres, mais la pierre n'est pas la couche."),
    (("marbre", 17, 145, 503), ("marbre", 17, 35, 515), "meme", "sure", "Le cuivré sur le marbre est le reflet du pied."),
    (("marbre", 17, 145, 503), ("bronze", 17, 157, 482), "differente", "sure", "Le reflet du pied dans la pierre, et le pied lui-même."),
    (("trainee_jaune", 17, 175, 530), ("marbre", 17, 118, 565), "ne_sait_pas", "sure", "Veine de la pierre, ou mastic."),
    (("trainee_jaune", 17, 175, 530), ("metal_jaune", 7, 71, 42), "differente", "sure", "Deux jaunes, mais la traînée brille comme la pierre, pas comme un métal."),
    (("poils", 13, 150, 100), ("marbre", 21, 77, 536), "differente", "sure", "Deux bruns voisins, l'un sur le métal, l'autre dans la pierre."),
    (("arete_du_front", 17, 170, 217), ("couche_verte", 17, 155, 262), "ne_sait_pas", "sure", "L'arête est peut-être usée jusqu'au métal."),
    (("fond_du_creux", 14, 150, 332), ("couche_verte", 17, 150, 385), "ne_sait_pas", "sure", "Croûte brune à gros grains contre vert du dehors."),
    (("bas_du_socle", 7, 213, 578), ("marbre", 7, 60, 520), "ne_sait_pas", "sure", "Tranche brute de la pierre, colle ou feutre."),
    (("couche_verte", 17, 224, 60), ("bronze", 17, 235, 72), "differente", "moyenne", "Le côté gris de la pointe garde sa couche : son reflet est blanc."),
    (("couche_verte", 24, 120, 432), ("marbre", 24, 90, 480), "differente", "sure", "Le vert clair du pied et le blanc du marbre."),
    (("bande_turquoise", 14, 148, 356), ("couche_verte", 24, 150, 440), "ne_sait_pas", "sure", "Turquoise mat et vert clair du pied."),
    (("masse_olive", 5, 205, 222), ("couche_verte", 17, 48, 135), "ne_sait_pas", "sure", "Deux tons olive, mais la masse sous la corne ne brille pas."),
    (("usure", 14, 248, 204), ("bronze", 17, 129, 294), "ne_sait_pas", "sure", "Tache rouge sous la corne : jamais vue en plein reflet."),
]
FICHE = """# Fiche d'annotation : minotaur (base de Bonn, OBJECTS 2011)

Proposition du 2026-12-26, dossier `claude`, à relire. Statuette de 10 cm : une tête de taureau en bronze, creuse et ouverte à
l'arrière, sur un socle en marbre. 30 poses, 30 flashs par pose, un pixel de 0,19 mm. Lampes et poses sont numérotées à partir de 0.

« Reflet » : la lumière que la surface renvoie comme un miroir, quand la lampe et l'appareil sont placés de part et d'autre de sa
perpendiculaire. « Fond » : ce qu'elle renvoie loin de ce reflet.

## Sûr

| Matière | Où | Vu | Couleur du reflet mesurée (rouge et bleu pour un vert de 1) |
|---|---|---|---|
| couche verte | presque toute la tête, le cou et le pied | vert vif, vert sombre, brun olive, avec des reflets blancs | @R:couche_verte@, mesurable sur @M:couche_verte@ % de la zone |
| bronze à nu | museau, menton, oreilles, pointes des cornes, bord du pied | reflet fort et cuivré, sombre hors du reflet | @R:bronze@, sur @M:bronze@ % |
| marbre | socle | pierre veinée blanche, noire et brune, reflet net et blanc | @R:marbre@, sur @M:marbre@ % seulement |

Ce sont aussi les trois matières que donnent les auteurs : une statuette « en bronze, couverte de peinture verte, montée sur un bloc
de marbre » (https://cg.cs.uni-bonn.de/data/btfdbb-btf-database-bonn-and-measurement-lab, traduit de l'anglais).

« Bronze » vient des auteurs : les images montrent seulement un métal cuivré. Peinture ou patine chimique, les images ne le disent
pas : le nom neutre « couche verte » ne tranche pas.

- Vert, brun et noir font une seule matière : la couleur du fond change, celle du reflet non.
- Les poils et la marche brune du cou sont rattachés à la couche pour la même raison. Le dos du cou l'est surtout par la couleur et la
  continuité : son plein reflet n'est presque jamais vu.
- Les veines du marbre ne changent pas la matière : une même pierre en plusieurs couleurs.
- Règle des états : une matière sale, rayée ou ternie reste la même.

## Incertain, hors de la note (@INCERTAIN@ % de la surface, dont @CREUX@ % dans le creux de la tête)

| Zone | Pourquoi |
|---|---|
| bords usés | la couche s'amincit avant le métal, sur 0,2 à 2 mm, et par petites écailles. Une tache rouge sous une corne en fait partie |
| métal au reflet jaune | bouts des cornes, un peu de dos d'oreille et d'arrière du pied. Même bronze moins terni, ou autre métal |
| arête du front | métal qui affleure sans doute par endroits, en traits trop fins |
| masse olive sous les cornes | unie et mate au milieu de surfaces qui brillent : couche épaisse, cire ou colle |
| intérieur et bas de la tête creuse | sans doute la même couche, presque jamais vue en plein reflet. En bas, une croûte à gros grains |
| bande turquoise du cou | aucun reflet visible, peut-être un vert-de-gris poudreux |
| traînée jaune du marbre | plutôt une veine de la pierre, peut-être un mastic |
| bord du bas du socle, contact du pied | liseré rosé, ligne sombre |
| recoins mal vus | sous le socle et au plafond du creux |

## Le métal jaune et le métal cuivré

La règle du projet sépare deux métaux dont le reflet n'a pas la même couleur. Ici, le rouge du reflet va de @ETENDUE@ (pour un vert de
1) d'un millimètre à l'autre, sur 96 % du métal nu, avec une seule bosse. Les mesures ne montrent donc pas deux groupes séparés, ce
qui ne prouve pas qu'il n'y ait qu'un métal. Un annotateur sépare le métal jaune et s'en dit assez sûr (0,72 sur 1). L'autre hésite
(0,55). Toute tache nettement jaune sort donc de la note, où qu'elle soit.

## Pièges vérifiés

- La tache cuivrée sur le dessus du marbre, devant le pied, est le reflet du bronze dans la pierre polie.
- La plaque claire au fond du creux est sans doute une facette tournée vers l'appareil : on ne la voit que sous les lampes proches de
  l'axe.

## Comment

- Deux annotateurs neufs (des agents, pas des personnes) ont dessiné l'objet séparément, dans 12 et 10 poses, sans voir ni la description
  des auteurs ni le travail de l'autre. En comptant les deux métaux comme un seul, ils s'accordent sur 99,8 % de la surface que
  chacun juge sûre, et sur 96 % du métal nu. En séparant les deux métaux, l'accord sur le métal nu tombe à 89 %.
- Trois autres agents ont cherché les erreurs, sur les photos, dans les textes et dans le code. Leurs constats ont corrigé les limites
  autour de l'œil, des oreilles et du museau, ajouté la masse olive, et changé plusieurs phrases trop affirmatives.
- Les photos de Bonn étaient décalées de 0 à 1,3 pixel par rapport au maillage, selon l'appareil. Elles sont recalées
  (`donnees/recalage.py`).
- La limite entre bronze et couche suit des mesures de couleur prises sur les photos, dans un rayon de 0,25 et 0,4 mm : le fond, le
  reflet et l'entre-deux. Quand elles hésitent ou se contredisent, la zone est incertaine. Le reste est posé sur la géométrie. Tout est
  dans `donnees/proposition_minotaur.py` et `donnees/photometrie.py`.
- Aucune carte de nos réseaux n'a servi.

## Limites

- Une tache de moins de 0,6 mm2 n'est presque jamais dite sûre. Sous 0,3 mm2, elle est fondue dans la matière voisine : points rouges sur les
  poils, gouttes vert clair sur les cornes, grains blancs sur le marbre.
- Les flancs du socle ne sont presque jamais vus en plein reflet.
- Les contours des poils, de la marche brune et de l'intérieur de la tête sont approchés. Si l'un d'eux devient une matière à part, il
  faudra les retracer.

## Questions

1. Les poils et le brun olive : d'accord pour la même couche que le vert ?
2. Le métal jaune : même bronze moins terni, autre métal, ou incertain ?
3. L'intérieur de la tête : même couche, ou hors de la note ?
4. La masse olive, la bande turquoise et la traînée jaune : que vois-tu ?
"""


def chiffres(surface, zone, m):
    """Ce que citent les textes : couleur médiane du reflet de chaque zone et part de la zone où elle se mesure."""
    francais = lambda x, n=2: f"{x:.{n}f}".replace(".", ",")
    aire, valeurs = surface.aire, {}
    vu = ~np.isnan(m["reflet"][:, 0])
    for nom, numero in NUMERO.items():
        ici = zone == numero
        ok = ici & vu
        if ok.sum() > 50:
            rouge, bleu = (np.median(m["reflet"][ok, c] / m["reflet"][ok, 1]) for c in (0, 2))
            valeurs[f"R:{nom}"] = f"{francais(rouge)} et {francais(bleu)}"
            valeurs[f"M:{nom}"] = francais(100 * aire[ok].sum() / aire[ici].sum(), 0)
    incertaines = [z["id"] for z in ZONES if z["statut"] == "incertain"]
    valeurs["INCERTAIN"] = francais(100 * aire[np.isin(zone, incertaines)].sum() / aire.sum(), 0)
    creux = [NUMERO["interieur_du_creux"], NUMERO["fond_du_creux"]]
    valeurs["CREUX"] = francais(100 * aire[np.isin(zone, creux)].sum() / aire.sum(), 0)
    metal = vu & np.isin(zone, [NUMERO["bronze"], NUMERO["metal_jaune"]])
    valeurs["ETENDUE"] = " à ".join(francais(x) for x in np.percentile(m["reflet"][metal, 0] / m["reflet"][metal, 1], [2, 98]))
    return valeurs


def generer():
    surface = cellules.ouvrir(JEU, OBJET, TIER)
    zone, mesures = decouper(surface)
    zone[proposition.jamais_vues(surface, 0.45)] = NUMERO["recoins_mal_vus"]
    valeurs = chiffres(surface, zone, mesures)
    liste_zones, fiche = proposition.remplir(ZONES, valeurs), proposition.remplir(FICHE, valeurs)
    legende = {
        "materiaux": MATERIAUX, "annotateur": NOM, "date": DATE, "tier": TIER, "ignorer_dos": True, "zones": liste_zones,
        "variantes": [], "doutes": [f"{z['nom']} : {z['raison']}" for z in liste_zones if z["statut"] == "incertain"],
        "methode": "limite bronze et couche tracée par la couleur du reflet et du fond, le reste sur la géométrie, contrôle sur les "
                   "photos, deux annotateurs indépendants, voir fiche.md", "statut": "proposition à relire",
    }
    liste = proposition.paires(surface, zone, NUMERO, PAIRES, NOM)
    base, changes = proposition.ecrire(JEU, OBJET, NOM, legende, surface.vers_faces(zone), liste, fiche)
    aires = np.bincount(zone, surface.aire, len(ZONES) + 1) / surface.aire.sum()
    return base, changes, {z["nom"]: round(100 * float(aires[z["id"]]), 2) for z in ZONES}


if __name__ == "__main__":
    dossier, ecrits, parts = generer()
    print(dossier, "écrits :", ecrits or "rien, déjà à jour")
    for nom, part in parts.items():
        print(f"{nom:28} {part:6.2f} % de la surface")

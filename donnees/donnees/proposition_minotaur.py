"""Proposition d'annotation par zones de `minotaur` (base de Bonn). Lancement : `python -m donnees.proposition_minotaur`.

La limite entre le bronze à nu et la couche verte suit l'usure : aucune forme simple ne la décrit. Elle est tracée par deux
mesures de couleur prises sur les photos (`photometrie.py`), sans aucun réseau : la couleur hors du reflet et la couleur du
reflet. Là où elles hésitent ou se contredisent, la zone est incertaine. Le socle, le creux et les détails sont posés sur la
géométrie. Le résultat va dans `annotation/claude/`, jamais dans la vérité.

Repère de l'objet, en mm : x vers la gauche quand on regarde la tête de face, y vers l'avant, z vers le haut, 0 sur le
dessus du marbre, au centre du pied.
"""

import json

import numpy as np

from . import annotation, cellules, photometrie, zones

JEU, OBJET, TIER, NOM = "bonn2011", "minotaur", "d8", "claude"
DATE = "2026-12-26"
REPERE = np.array([[0.102229, 0.99476, 0.001511], [0.994737, -0.102237, 0.00673], [0.006849, 0.000815, -0.999976]])
ORIGINE = np.array([-2.1655, 5.6468, 7.2321])
RAYON, RAYON_REFLET = 0.25, 0.4  # mm, voisinages sur lesquels la couleur du fond et celle du reflet sont moyennées
# Rouge / vert hors du reflet (32 degrés et plus) : 1,17 et 1,35 bordent le creux entre les deux familles
COUCHE_FOND, BRONZE_FOND = 1.17, 1.35
# Rouge / bleu du reflet (0 à 15 degrés, fond retiré) : 95 % de la couche est sous 1,23, 95 % du bronze au-dessus de 1,42
COUCHE_REFLET, BRONZE_REFLET = 1.25, 1.50
JAUNE = (1.25, 0.72)  # reflet plus jaune que cuivré : rouge/vert et bleu/vert au plus
ILOT = 0.6  # mm2, plus petite tache gardée sûre


def mesurer(surface):
    """Rouge/vert hors du reflet, rouge/bleu du reflet (NaN si trop peu de mesures), part de reflet jaune autour, fond RVB."""
    reflectance, nombre = photometrie.mesurer(JEU, OBJET, TIER)
    fond, n_fond = photometrie.lisser(reflectance, nombre, photometrie.voisinage(surface, RAYON), 32, 90)
    large = photometrie.voisinage(surface, RAYON_REFLET, 90)
    pic, n_pic = photometrie.lisser(reflectance, nombre, large, 0, 15)
    reflet = np.maximum(pic - photometrie.lisser(reflectance, nombre, large, 32, 90)[0], 1e-5)
    hors = np.where(n_fond > 5, fond[:, 0] / np.maximum(fond[:, 1], 1e-9), np.nan)
    vu = (n_pic > 8) & (reflet[:, 1] > 0.03)
    couleur = np.where(vu, reflet[:, 0] / reflet[:, 2], np.nan)
    jaune = vu & (reflet[:, 0] < JAUNE[0] * reflet[:, 1]) & (reflet[:, 2] < JAUNE[1] * reflet[:, 1])
    i, ok = photometrie.voisinage(surface, 0.6, 150)
    return hors, couleur, (jaune[i] & ok).sum(1) / np.maximum((vu[i] & ok).sum(1), 1), fond


def taches(surface, genre, voisines=9):
    """Numéro de la tache d'un seul tenant à laquelle appartient chaque cellule : même `genre`, de proche en proche.

    On relie les plus proches voisines, pas les cellules à distance fixe : au fond du creux, le maillage est bien plus gros.
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    b = cKDTree(surface.position).query(surface.position, k=voisines, workers=-1)[1].ravel()
    a = np.repeat(np.arange(len(surface)), voisines)
    lien = (genre[a] == genre[b]) & (np.einsum("ij,ij->i", surface.normale[a], surface.normale[b]) > 0)
    n = len(surface)
    return connected_components(coo_matrix((np.ones(lien.sum()), (a[lien], b[lien])), (n, n)), directed=False)[1]


def ilots(surface, genre):
    """Aire de la tache à laquelle appartient chaque cellule."""
    tache = taches(surface, genre)
    return np.bincount(tache, surface.aire)[tache]


def usure(surface, hors, couleur):
    """1 couche verte, 2 bronze à nu, 3 entre les deux. Une petite tache isolée n'est jamais dite sûre."""
    # Les deux mesures doivent s'accorder. L'une peut être juste sous son seuil si l'autre est franche.
    vu = ~np.isnan(couleur)
    bronze = np.where(vu, ((couleur > BRONZE_REFLET) & (hors > 1.1)) | ((couleur > 1.35) & (hors > BRONZE_FOND)), hors > BRONZE_FOND)
    couche = np.where(vu, ((couleur < COUCHE_REFLET) & ~(hors > 1.27)) | ((couleur < 1.4) & ~(hors > 1.1)), ~(hors > COUCHE_FOND))
    genre = np.where(bronze, 2, np.where(couche, 1, 3))
    # D'abord les hésitations minuscules, qui sont du bruit de mesure : elles prennent la matière qui les entoure.
    i, ok = photometrie.voisinage(surface, 0.45, 60, 0.2)
    for _ in range(3):
        petite = (genre == 3) & (ilots(surface, genre) < ILOT / 2)
        votes = np.stack([((genre[i] == g) & ok & ~petite[i]).sum(1) for g in (1, 2, 3)])
        genre = np.where(petite & (votes.max(0) > 0), votes.argmax(0) + 1, genre)
        genre[(genre != 3) & (ilots(surface, genre) < ILOT)] = 3
    # Une tache rouge dont on n'a jamais vu le reflet peut être une couche rouge aussi bien que du métal.
    tache = taches(surface, genre)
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
    hors, couleur, jaune, fond = mesurer(surface)
    genre = usure(surface, hors, couleur)
    sortie = np.full(len(surface), NUMERO["couche_verte"], np.uint8)

    def poser(nom, ou):
        sortie[ou] = NUMERO[nom]

    statue = z > 0.3
    poser("bronze", genre == 2)
    poser("coeur_jaune", (genre == 2) & (z > 72) & (jaune > 0.5))
    poser("usure", genre == 3)
    couche = genre == 1
    poser("poils", couche & (z > 54.6) & (np.abs(x - 0.4) < 9.7) & (y > -7) & (y < 5.5))
    poser("couche_brune", couche & (z > 9.3) & (z < 12.3) & (y > 0.6) & (np.abs(x) < 6.6) & (normales[:, 2] > 0.35))
    # Dos du cou : aucun reflet mesurable, mais un brun continu, bien moins rouge que le bronze.
    poser("couche_brune", (couche | (hors < 1.3)) & (z > 13.5) & (z < 25.2) & (y < -3) & (normales[:, 1] < -0.8))
    poser("bande_turquoise", (hors < 0.82) & (z > 25) & (z < 30) & (y < -3.5) & (np.abs(x) < 4) & (normales[:, 1] < -0.3))
    # L'intérieur du creux regarde vers son propre centre, à l'inverse de tout le reste de la tête.
    vers = np.array([-1.5, -2.0, 43.0]) - points
    dedans = (np.einsum("ij,ij->i", vers, normales) > 0) & (z > 28) & (z < 58) & (np.abs(x + 1.5) < 9) & (y > -7) & (y < 6)
    tache = taches(surface, dedans)
    dedans = tache == np.bincount(tache, surface.aire * dedans).argmax()  # sans la bouche ni les plis
    dedans |= (z > 36) & (z < 50) & (np.abs(x + 1) < 6) & (y > 1) & (y < 7.5) & (normales[:, 1] < -0.3)
    poser("interieur_du_creux", dedans & (couche | ~(hors > COUCHE_FOND)))
    poser("fond_du_creux", dedans & (z < 34) & ~(genre == 2))
    poser("arete_du_front", (genre != 2) & (np.abs(z - 51.75) < 0.65) & (y > 0) & ~dedans & (np.abs(x - 0.4) < 10.5) & (normales[:, 2] > -0.6))
    poser("marbre", ~statue)
    face_avant = (points @ np.array([0.262, 0.965, 0])) > 20.5
    trainee = (fond[:, 2] / np.maximum(fond[:, 1], 1e-9) < 0.88) & face_avant & (z < -0.4) & (z > -8) & (x > -14) & (x < 8)
    poser("trainee_jaune", trainee)
    poser("bas_du_socle", ~statue & (z < dessous(points) + 0.95))
    pied = statue & (z < 0.6)
    distance = cKDTree(points[pied]).query(points, distance_upper_bound=0.45, workers=-1)[0]
    poser("joint_du_pied", (np.isfinite(distance) & ~statue) | (statue & (z < 0.55)))
    return sortie, {"points": points, "normales": normales, "hors": hors, "couleur": couleur, "fond": fond, "genre": genre}


def _vue(pose, note, led=None, vue=None):
    v = {"pose": pose, "note": note}
    if led is not None:
        v["led"] = led
    if vue is not None:
        v["vue"] = vue
    return v


COUCHE, BRONZE, MARBRE = "couche_verte", "bronze", "marbre"
R_COUCHE = {"texte": "La couche verte", "matiere": COUCHE}
R_BRONZE = {"texte": "Le bronze à nu", "matiere": BRONZE}
R_MARBRE = {"texte": "Le marbre du socle", "matiere": MARBRE}
ZONES = [
    {"nom": "couche_verte", "matiere": COUCHE,
     "raison": "Tout ce qui recouvre le métal, du vert vif au presque noir. La couleur change beaucoup, mais le reflet est blanc "
               "partout, donc ce n'est pas le métal qui brille."},
    {"nom": "poils", "matiere": COUCHE, "ordre": 1, "question": "Les poils bruns du dessus sont-ils de la même couche que le reste ?",
     "raison": "Brun-gris, avec du vert dans les creux. Le reflet est aussi blanc que celui de la couche verte. Il paraît plus faible "
               "parce que chaque boucle est bombée.",
     "indices": "couleur du reflet, rouge et bleu pour un vert de 1 : poils 1,04 et 0,94, couche verte 1,05 et 0,99, bronze 1,36 et 0,76",
     "reponses": [{"texte": "Oui, la même couche", "matiere": COUCHE}, {"texte": "Non, une autre matière", "matiere": "couche_brune"}],
     "vues": [_vue(13, "de dessus", vue="mediane"), _vue(17, "de face", vue="mediane"), _vue(13, "une lampe", 2)]},
    {"nom": "couche_brune", "titre": "parties brun olive", "matiere": COUCHE, "ordre": 2,
     "question": "Le brun olive du cou est-il la même couche que le vert ?",
     "raison": "Une bande lisse sur la marche avant du cou, et le dos du cou. La couleur est celle d'un vernis brun, mais le reflet est "
               "blanc et aussi fort que celui du vert sombre. On passe de l'un à l'autre sans bord. Le dos du cou n'a pas de reflet mesurable.",
     "indices": "couleur du reflet, rouge et bleu pour un vert de 1 : brun olive 1,06 et 1,02, couche verte 1,05 et 0,99",
     "reponses": [{"texte": "Oui, la même couche", "matiere": COUCHE}, {"texte": "Non, un vernis ou une patine à part", "matiere": "couche_brune"}],
     "vues": [_vue(24, "la marche avant", vue="mediane"), _vue(14, "le dos du cou", vue="mediane"), _vue(24, "les reflets")]},
    {"nom": "bronze", "titre": "bronze à nu", "matiere": BRONZE,
     "raison": "Museau, menton, oreilles, pointes des cornes et bord du pied : là où la couche est usée, le reflet est fort et cuivré."},
    {"nom": "coeur_jaune", "titre": "cœur jaune des pointes de cornes", "statut": "incertain", "matiere": BRONZE, "ordre": 3,
     "raison": "Au bout des deux cornes, le métal nu a un reflet jaune pâle, entouré d'une bande cuivrée. Soit le même bronze, plus "
               "ou moins terni, soit un métal jaune mis à nu sous une peau cuivrée. Le passage est continu : aucune limite à mesurer.",
     "indices": "couleur du reflet, rouge et bleu pour un vert de 1 : 1,13 et 0,64 au cœur, 1,36 et 0,76 sur le reste du métal nu. Sur tout "
                "le métal nu, le rouge va de 1,06 à 1,74 sans former deux groupes",
     "reponses": [{"texte": "Le même bronze, moins terni", "matiere": BRONZE}, {"texte": "Un autre métal, plus jaune", "matiere": "metal_jaune"}],
     "vues": [_vue(7, "les deux pointes de dos", vue="mediane"), _vue(7, "sous toutes les lampes"), _vue(26, "de trois quarts", vue="mediane")]},
    {"nom": "usure", "titre": "bords usés", "statut": "incertain", "matiere": None, "ordre": 4,
     "raison": "Entre le vert et le bronze, la couche s'amincit : bande de 0,2 à 1 mm autour du métal, et petites écailles sur les joues, "
               "autour des yeux et sur le pied. Les deux mesures de couleur hésitent ou se contredisent. Une tache rouge sombre sous une "
               "corne en fait partie : on ne l'a jamais vue en plein reflet.",
     "reponses": [R_COUCHE, R_BRONZE],
     "vues": [_vue(17, "autour du museau", vue="mediane"), _vue(7, "le pied, à l'arrière", vue="mediane"), _vue(14, "tache rouge sous la corne", vue="mediane")]},
    {"nom": "arete_du_front", "titre": "arête du front", "statut": "incertain", "matiere": None, "ordre": 5,
     "raison": "Fin bourrelet au-dessus des yeux, un peu rose et jaune. Le métal affleure sans doute par endroits, mais en traits plus "
               "fins que ce que les photos montrent.",
     "reponses": [R_COUCHE, R_BRONZE],
     "vues": [_vue(17, "de face", vue="mediane"), _vue(6, "de dessus", vue="mediane")]},
    {"nom": "interieur_du_creux", "titre": "intérieur du creux", "statut": "incertain", "matiere": COUCHE, "ordre": 6,
     "raison": "Vert plus vif et plus rugueux que dehors. Sans doute la même couche, jamais frottée, mais le haut n'est jamais vu en "
               "plein reflet et la lumière y rebondit d'une paroi à l'autre. La plaque claire du fond n'est qu'une facette qui brille.",
     "indices": "hors du reflet, rouge et bleu pour un vert de 1 : plaque claire 0,73 et 0,67, vert voisin 0,74 et 0,70, joue 0,75 et 0,69",
     "reponses": [R_COUCHE, {"texte": "Un dépôt vert à part", "matiere": "depot_vert"}],
     "vues": [_vue(14, "la plaque claire", 0), _vue(7, "sous une autre lampe", 1), _vue(12, "de côté", 0)]},
    {"nom": "fond_du_creux", "statut": "incertain", "matiere": COUCHE, "ordre": 7,
     "raison": "En bas du creux, une croûte brun-gris à gros grains, différente du vert lisse. Une fonte brute, de la terre du moule "
               "restée dedans, ou de la saleté.",
     "reponses": [R_COUCHE, {"texte": "Autre chose (terre, saleté)", "matiere": "depot_du_creux"}],
     "vues": [_vue(14, "en bas du creux", 6), _vue(0, "d'en haut", 0), _vue(7, "le bord", vue="mediane")]},
    {"nom": "bande_turquoise", "statut": "incertain", "matiere": COUCHE, "ordre": 8,
     "raison": "Bande turquoise de 6 mm sur 2, à bord franc, en haut du dos du cou. Elle paraît mate et poudreuse, alors que le cou brun "
               "juste en dessous brille un peu. Un dépôt de vert-de-gris, ou la couche verte plus épaisse.",
     "indices": "réflectance à 10-15, 15-22 et 32-50 degrés du reflet : 0,034, 0,030 et 0,032, donc aucun reflet visible. Au-dessous de 10 "
                "degrés, presque aucune mesure",
     "reponses": [R_COUCHE, {"texte": "Un vert-de-gris poudreux, à part", "matiere": "vert_de_gris"}],
     "vues": [_vue(14, "bande claire en haut du cou", vue="mediane"), _vue(7, "une lampe", 1), _vue(26, "de côté", vue="mediane")]},
    {"nom": "marbre", "matiere": MARBRE,
     "raison": "Pierre polie, blanche, noire et brune. Reflet net et blanc. Les veines sont dans la pierre : elles ne changent pas la "
               "matière. Le cuivré du dessus, devant le pied, est le reflet du bronze."},
    {"nom": "trainee_jaune", "titre": "traînée jaune du marbre", "statut": "incertain", "matiere": MARBRE, "ordre": 9,
     "raison": "Traînée jaune de 16 mm sur un flanc, avec un petit relief et deux creux rosés. Une veine naturelle, ou un trou bouché "
               "avec du mastic. Elle est mate là où la pierre brille.",
     "reponses": [{"texte": "Une veine du marbre", "matiere": MARBRE}, {"texte": "Un mastic ou un dépôt", "matiere": "mastic"}],
     "vues": [_vue(17, "de face", vue="mediane"), _vue(17, "une lampe", 9), _vue(16, "de côté", vue="mediane")]},
    {"nom": "bas_du_socle", "titre": "bord du bas du socle", "statut": "incertain", "matiere": MARBRE, "ordre": 10,
     "raison": "Liseré rosé et grenu de moins de 1 mm, tout en bas. La tranche brute du marbre, de la colle ou un feutre. On ne le voit "
               "que de biais, au ras du plateau.",
     "reponses": [R_MARBRE, {"texte": "De la colle ou un feutre", "matiere": "colle"}],
     "vues": [_vue(20, "en bas à droite", vue="mediane"), _vue(7, "en bas à droite", vue="mediane")]},
    {"nom": "joint_du_pied", "titre": "contact du pied et du marbre", "statut": "incertain", "matiere": None, "ordre": 11,
     "raison": "Ligne sombre d'un demi-millimètre tout autour du pied : l'ombre, de la saleté ou de la colle.",
     "reponses": [R_MARBRE, R_COUCHE, {"texte": "De la colle ou de la saleté", "matiere": "colle"}],
     "vues": [_vue(7, "ligne sombre sous le pied", vue="mediane"), _vue(24, "devant", vue="mediane")]},
    {"nom": "recoins_mal_vus", "statut": "incertain", "matiere": None, "ordre": 12,
     "raison": "Petites surfaces qu'aucune photo choisie ne montre : dessous du socle, plis de la bouche, fond des oreilles.",
     "reponses": [R_COUCHE, R_BRONZE, R_MARBRE],
     "vues": [_vue(17, "dans la bouche")]},
]
for _i, _z in enumerate(ZONES):
    _z["id"] = _i + 1
    _z.setdefault("statut", "sur")
NUMERO = {z["nom"]: z["id"] for z in ZONES}
MATERIAUX = [
    {"nom": COUCHE, "couleur": [60, 200, 110],
     "description": "couche qui recouvre le métal, du vert vif au brun et au noir : reflet blanc. Les auteurs disent « green paint »"},
    {"nom": BRONZE, "couleur": [255, 140, 40], "description": "métal à nu là où la couche est usée : reflet jaune à cuivré"},
    {"nom": MARBRE, "couleur": [90, 150, 255], "description": "socle en pierre polie veinée : reflet blanc et net"},
]
# (zone, pose, colonne, ligne) de chaque point dans la photo de cette pose, puis réponse, confiance et raison.
PAIRES = [
    (("bronze", 17, 140, 305), ("bronze", 17, 145, 336), "meme", "sure", "Museau et lèvre, même métal cuivré."),
    (("bronze", 17, 140, 305), ("bronze", 17, 157, 482), "meme", "sure", "Deux endroits usés, aux deux bouts de la statuette."),
    (("bronze", 17, 145, 336), ("bronze", 7, 52, 238), "meme", "sure", "Menton et dos d'une oreille."),
    (("bronze", 17, 140, 305), ("bronze", 17, 235, 72), "meme", "sure", "Museau et bas d'une pointe de corne, cuivrés tous les deux."),
    (("bronze", 17, 140, 305), ("coeur_jaune", 7, 66, 42), "ne_sait_pas", "sure", "Cuivré contre jaune pâle : le même bronze plus ou moins terni, ou deux métaux."),
    (("coeur_jaune", 7, 66, 42), ("coeur_jaune", 7, 248, 52), "meme", "sure", "Le cœur jaune des deux pointes."),
    (("couche_verte", 17, 140, 250), ("bronze", 17, 140, 305), "differente", "sure", "Front couvert, museau usé : reflet blanc contre reflet cuivré."),
    (("bronze", 7, 71, 62), ("couche_verte", 7, 70, 82), "differente", "sure", "De part et d'autre du bord net de l'usure."),
    (("bronze", 17, 241, 222), ("couche_verte", 17, 238, 240), "differente", "sure", "Bord usé et intérieur de l'oreille."),
    (("bronze", 24, 150, 476), ("couche_verte", 24, 150, 440), "differente", "sure", "Bord du pied et mousse verte juste au-dessus."),
    (("couche_verte", 17, 140, 250), ("couche_verte", 17, 190, 305), "meme", "sure", "Vert presque noir et vert clair : seule la couleur change."),
    (("couche_verte", 17, 140, 250), ("couche_verte", 17, 150, 385), "meme", "sure", "Front et cou."),
    (("couche_verte", 17, 48, 135), ("couche_verte", 17, 250, 135), "meme", "sure", "Une corne olive, l'autre bleutée."),
    (("couche_verte", 17, 250, 135), ("poils", 17, 150, 183), "meme", "moyenne", "Le brun des poils a le même reflet blanc."),
    (("poils", 13, 150, 100), ("couche_verte", 17, 150, 385), "meme", "moyenne", "Brun contre vert, reflets de même couleur."),
    (("couche_brune", 24, 130, 405), ("couche_verte", 17, 140, 250), "meme", "moyenne", "Brun olive brillant et vert sombre brillant."),
    (("couche_brune", 14, 150, 395), ("couche_brune", 24, 130, 405), "meme", "moyenne", "Le même brun, derrière et devant le cou."),
    (("interieur_du_creux", 14, 110, 250), ("couche_verte", 17, 190, 305), "ne_sait_pas", "sure", "Le vert de l'intérieur et celui de la joue : même couche, ou dépôt plus épais."),
    (("interieur_du_creux", 14, 165, 262), ("interieur_du_creux", 14, 110, 250), "meme", "sure", "La plaque claire est une facette qui brille, pas une autre matière."),
    (("marbre", 17, 35, 515), ("marbre", 17, 118, 565), "meme", "sure", "Veine blanche et veine noire de la même pierre."),
    (("marbre", 21, 77, 536), ("marbre", 21, 208, 508), "meme", "sure", "Veine brune et veine blanche."),
    (("marbre", 17, 118, 565), ("couche_verte", 17, 140, 250), "differente", "sure", "Deux gris sombres, mais la pierre n'est pas la couche."),
    (("marbre", 17, 145, 503), ("marbre", 17, 35, 515), "meme", "sure", "Le cuivré sur le marbre est le reflet du pied."),
    (("marbre", 17, 145, 503), ("bronze", 17, 157, 482), "differente", "sure", "Le reflet du pied dans la pierre, et le pied lui-même."),
    (("trainee_jaune", 17, 175, 530), ("marbre", 17, 118, 565), "ne_sait_pas", "sure", "Veine de la pierre, ou mastic."),
    (("trainee_jaune", 17, 175, 530), ("coeur_jaune", 7, 66, 42), "differente", "moyenne", "Deux jaunes, mais la traînée ne brille pas comme un métal."),
    (("poils", 13, 150, 100), ("marbre", 21, 77, 536), "differente", "sure", "Deux bruns voisins, l'un sur le métal, l'autre dans la pierre."),
    (("arete_du_front", 17, 170, 217), ("couche_verte", 17, 140, 250), "ne_sait_pas", "sure", "L'arête est peut-être usée jusqu'au métal."),
    (("fond_du_creux", 14, 150, 332), ("interieur_du_creux", 14, 110, 250), "ne_sait_pas", "sure", "Croûte brune à gros grains contre vert lisse."),
    (("bas_du_socle", 7, 213, 578), ("marbre", 7, 60, 520), "ne_sait_pas", "sure", "Tranche brute de la pierre, colle ou feutre."),
    (("couche_verte", 17, 224, 60), ("bronze", 17, 235, 72), "differente", "moyenne", "Le côté gris de la pointe garde sa couche : son reflet est blanc."),
    (("couche_brune", 24, 130, 405), ("bronze", 17, 157, 482), "differente", "sure", "Brun et cuivré, mais le brun a un reflet blanc."),
    (("couche_verte", 24, 120, 432), ("marbre", 24, 90, 480), "differente", "sure", "Le vert clair du pied et le blanc du marbre."),
    (("bande_turquoise", 14, 148, 356), ("couche_brune", 14, 150, 395), "ne_sait_pas", "sure", "Turquoise mat et brun lisse, l'un au-dessus de l'autre."),
    (("usure", 14, 248, 204), ("bronze", 17, 140, 305), "ne_sait_pas", "sure", "Tache rouge sous la corne : jamais vue en plein reflet."),
]
FICHE = """# Fiche d'annotation : minotaur (base de Bonn, OBJECTS 2011)

Proposition du 2026-12-26, dossier `claude`, à relire. Statuette de 10 cm : tête de taureau en bronze sur un socle en marbre.
30 poses, 30 flashs par pose, un pixel de 0,19 mm. Lampes et poses sont numérotées à partir de 0.

## Sûr

| Matière | Où | Vu | Mesuré : couleur du reflet (rouge, vert, bleu) |
|---|---|---|---|
| couche verte | presque toute la tête, le cou et le pied | vert vif, vert sombre, brun olive, avec un reflet blanc partout | 1,05 : 1 : 0,99 |
| bronze à nu | museau, menton, oreilles, pointes des cornes, bord du pied | reflet fort et cuivré, sombre hors du reflet | 1,36 : 1 : 0,76 |
| marbre | socle | pierre veinée blanche, noire et brune, reflet net et blanc | 1,00 : 1 : 1,01 |

Ces trois matières sont aussi celles que donnent les auteurs : « a bronze Minotaur statue, covered with green paint and mounted on
a marble block » (https://cg.cs.uni-bonn.de/data/btfdbb-btf-database-bonn-and-measurement-lab). Les annotateurs ne le savaient pas.

« Bronze » vient des auteurs : les images montrent seulement un métal cuivré. Peinture ou patine chimique, les images ne le disent
pas : le nom neutre « couche verte » ne tranche pas.

- Vert, brun et noir font une seule matière : la couleur du fond change, celle du reflet non.
- Les poils et le brun olive du cou sont rattachés à la couche pour la même raison. Le dos du cou est **supposé** : son plein reflet
  n'est presque jamais vu.
- Les veines du marbre ne changent pas la matière : une même pierre en plusieurs couleurs.

## Incertain, hors de la note (15 % de la surface, dont 9 % dans le creux de la tête)

| Zone | Pourquoi |
|---|---|
| bords usés | la couche s'amincit sur 0,2 à 1 mm avant le métal, et par petites écailles. Une tache rouge sous une corne en fait partie |
| cœur jaune des pointes de cornes | reflet plus jaune (1,13 : 1 : 0,64). Même bronze moins terni, ou autre métal sous une peau cuivrée |
| arête du front | métal qui affleure en traits trop fins |
| intérieur du creux | sans doute la même couche, mais seulement 28 % de sa surface est vue près du plein reflet |
| fond du creux | croûte brune à gros grains |
| bande turquoise du cou | aucun reflet visible, peut-être un vert-de-gris poudreux |
| traînée jaune du marbre | veine de la pierre, ou mastic |
| bord du bas du socle, contact du pied | liseré rosé, ligne sombre |
| recoins mal vus | hors des photos choisies |

## Le métal jaune et le métal cuivré

La règle du projet sépare deux métaux dont le reflet n'a pas la même couleur. Ici, le rouge du reflet va de 1,06 à 1,74 (pour un vert
de 1) d'un millimètre à l'autre, avec une seule bosse vers 1,3 : il n'y a pas deux groupes, donc aucune limite à tracer. Un même métal
plus ou moins terni l'explique bien. Les deux annotateurs penchent un peu pour deux métaux. Seul le cœur des pointes, où l'écart est
le plus net, sort donc de la note. Le dos des oreilles et l'arrière du pied ont aussi des points plus jaunes, laissés au bronze.

## Pièges vérifiés

- La tache cuivrée sur le dessus du marbre, devant le pied, est le reflet du bronze dans la pierre polie.
- La plaque claire au fond du creux est une facette tournée vers l'appareil. Hors du reflet, elle a la couleur du vert voisin.

## Comment

- Deux annotateurs neufs ont dessiné l'objet séparément (12 et 10 poses), sans voir ni la description des auteurs ni le travail de
  l'autre. Là où chacun est sûr, ils s'accordent sur 99,8 % de la surface. Cette proposition s'accorde à 99,9 % avec l'un et 99,7 %
  avec l'autre. Leurs doutes communs sont devenus des zones incertaines : le creux, le cœur jaune et la tache rouge étaient d'abord
  proposés comme sûrs.
- La limite entre bronze et couche suit deux mesures de couleur prises sur les photos, dans un rayon de 0,25 et 0,4 mm : celle du
  fond (à plus de 32 degrés du reflet) et celle du reflet (à moins de 15 degrés). Quand elles hésitent ou se contredisent, la zone est
  incertaine. Le reste est posé sur la géométrie. Tout est dans `donnees/proposition_minotaur.py` et `donnees/photometrie.py`.
- Aucune carte de nos réseaux n'a servi.

## Limites

- Les taches de moins de 0,6 mm2 ne sont jamais dites sûres. Celles de moins de 0,3 mm2 sont fondues dans la matière voisine : points
  rouges sous un œil et sur les poils, gouttes vert clair sur les cornes, grains blancs sur le marbre.
- Les flancs du socle ne sont presque jamais vus en plein reflet.

## Questions

1. Les poils et le brun olive : d'accord pour la même couche que le vert ?
2. Le cœur jaune des cornes : même bronze, autre métal, ou incertain ?
3. L'intérieur du creux : même couche, ou on le laisse hors de la note ?
4. La traînée jaune du marbre : veine ou mastic ?
"""


def paires(surface, zone):
    """Points des paires : la cellule du pixel donné, déplacée au besoin vers la plus proche loin d'un bord de sa zone."""
    from scipy.spatial import cKDTree

    arbre = cKDTree(surface.position)
    liste = []
    for i, (a, b, reponse, confiance, raison) in enumerate(PAIRES, start=1):
        bouts = []
        for nom, pose, colonne, ligne in (a, b):
            cadre = surface.zone(pose)
            carte = surface.carte(pose)
            vise = carte[ligne - cadre[0].start, colonne - cadre[1].start]
            if vise < 0:
                raise ValueError(f"paire {i} : le pixel ({colonne}, {ligne}) de la pose {pose} n'est pas sur l'objet")
            vues = surface.visibles(pose)[0]
            vues = vues[zone[vues] == NUMERO[nom]]
            ordre = vues[np.argsort(np.linalg.norm(surface.position[vues] - surface.position[vise], axis=1))[:3000]]
            choix = ordre[0]
            for marge in (0.8, 0.5, 0.3):
                purs = (c for c in ordre if (zone[arbre.query_ball_point(surface.position[c], marge)] == zone[c]).all())
                pur = next(purs, None)
                if pur is not None and np.linalg.norm(surface.position[pur] - surface.position[ordre[0]]) < 1.5:
                    choix = pur
                    break
            poses = [k for k in range(surface.obj.n_poses) if len(surface.visibles(k, [choix])[0])]
            bouts.append({"point": [round(float(v), 3) for v in surface.position[choix]],
                          "normale": [round(float(v), 3) for v in surface.normale[choix]], "zone": NUMERO[nom], "poses": poses})
            ecart = np.linalg.norm(surface.position[choix] - surface.position[vise])
            if ecart > 2:
                raise ValueError(f"paire {i} : {nom} est à {ecart:.1f} mm du pixel ({colonne}, {ligne}) de la pose {pose}")
        paire = {"id": i, "a": bouts[0], "b": bouts[1], "reponse": reponse, "confiance": confiance, "raison": raison, "auteur": NOM}
        communes = [k for k in bouts[0]["poses"] if k in bouts[1]["poses"]]
        if a[1] in communes:
            paire["pose"] = a[1]
        liste.append(paire)
    return liste


def generer():
    surface = cellules.ouvrir(JEU, OBJET, TIER)
    zone, _ = decouper(surface)
    vue = np.zeros(len(surface), bool)
    for k in range(surface.obj.n_poses):
        vue[surface.visibles(k)[0]] = True
    # Une cellule isolée peut manquer dans toutes les poses alors que ses voisines sont vues : on lisse avant de juger.
    i, ok = photometrie.voisinage(surface, 0.45, 20, 0.2)
    zone[(vue[i] & ok).sum(1) / np.maximum(ok.sum(1), 1) < 0.25] = NUMERO["recoins_mal_vus"]
    faces = surface.vers_faces(zone)
    legende = zones.verifier({
        "materiaux": MATERIAUX, "annotateur": NOM, "date": DATE, "tier": TIER, "ignorer_dos": True, "zones": ZONES,
        "variantes": [], "doutes": [f"{z['nom']} : {z['raison']}" for z in ZONES if z["statut"] == "incertain"],
        "methode": "limite bronze et couche tracée par la couleur du reflet et du fond, le reste sur la géométrie, contrôle sur les "
                   "photos, deux annotateurs indépendants, voir fiche.md", "statut": "proposition à relire",
    })
    base = annotation.dossier(JEU, OBJET, NOM)
    base.mkdir(parents=True, exist_ok=True)
    np.save(base / "zone_faces.npy", faces)
    np.save(base / "materiau_faces.npy", zones.materiau_faces(legende, faces))
    (base / "materiaux.json").write_text(json.dumps(legende, indent=1, ensure_ascii=False), encoding="utf-8")
    (base / "fiche.md").write_text(FICHE, encoding="utf-8")
    contenu = {"format": 1, "paires": paires(surface, zone)}
    (base / "paires.json").write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    aires = np.bincount(zone, surface.aire, len(ZONES) + 1) / surface.aire.sum()
    return base, {z["nom"]: round(100 * float(aires[z["id"]]), 2) for z in ZONES}


if __name__ == "__main__":
    dossier, parts = generer()
    print(dossier)
    for nom, part in parts.items():
        print(f"{nom:28} {part:6.2f} % de la surface")

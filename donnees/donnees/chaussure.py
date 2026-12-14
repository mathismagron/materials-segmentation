"""Tracés sur le scan de sneakers de MARTINE 4.0, à relire.

On repère les coutures dans trois cartes du même scan. Un tour des flancs déroulé depuis
le talon, une vue inclinée suivant le laçage et une vue de dessus de la pointe.
Les coordonnées ci-dessous décrivent ce seul objet, comme les polygones d'une peinture.
"""

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.interpolate import PchipInterpolator

from . import geometrie, peau, preannotation as pa

# Axes longitudinaux, transversaux et verticaux estimés sur les profils 0 et 44.
REPERE = np.array([[0.64638561, 0.76282495, 0.01684671],
                   [-0.54831994, 0.44904283, 0.70548266],
                   [0.53059489, -0.46525124, 0.70852691]])

NOMS = ["maille_avant", "mousse_semelle", "gomme", "renfort_lisse", "tissu_talon",
        "doublure", "lacets", "maille_languette", "bande_gaufree", "empiecement_duveteux",
        "maille_ajouree_avant", "coque_talon", "etiquette_tissee", "reebok_flanc", "nano_talon"]


def repere(points):
    x, y, z = (points @ REPERE).T
    return x, y - .025*x + 1, z - .065*x + .04*y


def flancs(x, y, z):
    # Deux segments et deux demi-cercles. Le terme en rayon déplie l'épaule de la tige.
    axe = np.clip(x, -98, 115)
    r = np.hypot(x - axe, y)
    angle = np.arctan2(x - axe, np.abs(y))
    u = 4 * (axe + 98 + 22*np.pi + np.where(angle > 0, 55, 44)*angle)
    v = 4 * (96 - z + .64*(r - 43)*np.clip((z + 40)/32, 0, 1))
    return u, v, r


# Suréchantillonnage du tracé pour ne pas quantifier les contours au pixel d4.
ECHELLE = 3


def polygone(dessin, numero, points):
    dessin.polygon([round(a * ECHELLE) for a in points], fill=numero)


def bord(points):
    """Interpole les lignes courbes sans dépasser leurs points d'appui."""
    u, v = np.reshape(points, (-1, 2)).T
    abscisses = np.arange(u[0], u[-1] + 1)
    return np.column_stack([abscisses, PchipInterpolator(u, v)(abscisses)]).ravel().tolist()


def lire(carte, u, v):
    i = np.clip(np.rint(u*ECHELLE).astype(int), 0, carte.shape[1]-1)
    j = np.clip(np.rint(v*ECHELLE).astype(int), 0, carte.shape[0]-1)
    return carte[j, i]


@lru_cache(None)
def profil(interne):
    """Fond en maille dense. Les deux côtés se rejoignent au talon et à la pointe."""
    im = Image.new("L", (1478*ECHELLE, 700*ECHELLE), 1)
    d = ImageDraw.Draw(im)
    if not interne:
        semelle = [0,364, 33,369, 64,395, 100,424, 138,444, 163,446, 222,435, 305,423,
                   372,410, 410,419, 485,446, 586,494, 650,519, 716,541, 757,548,
                   930,553, 1070,545, 1210,525, 1330,510, 1422,503, 1477,495]
        clip = [15,589, 27,534, 37,510, 57,495, 82,491, 190,490, 269,496, 360,511, 457,530,
                510,544, 567,565, 622,557, 712,549, 722,550]
        gomme = [0,586, 55,595, 184,608, 255,605, 310,594, 373,571, 458,531, 517,545, 567,565,
                 711,549, 764,570, 885,612, 937,619, 1030,614, 1136,600, 1227,577, 1345,542,
                 1406,520, 1423,506, 1455,458, 1477,453]
        bas_tissu = [66,390, 125,398, 254,396, 318,389, 400,370, 464,351, 552,321, 629,269]
        col = [0,155, 84,154, 147,153, 200,159, 235,171, 264,193, 296,241, 325,275,
               361,294, 390,296, 448,280, 505,259, 535,240, 585,194, 625,164, 680,155]
        feutre = [0,140, 206,148, 159,170, 114,197, 80,231, 59,258, 46,300, 39,367, 0,364]
        film = [387,400, 466,390, 526,366, 601,326, 658,297, 662,282, 647,256, 634,244,
                613,244, 559,249, 550,246, 538,237, 656,188, 810,208, 1047,385, 1026,410,
                958,401, 870,401, 772,403, 683,429, 584,443, 506,455]
        logo = [234,286, 240,280, 257,279, 293,286, 390,315, 481,338, 529,347, 467,379,
                433,369, 335,326, 249,295]
        gaufre = [503,454, 588,441, 694,424, 764,405, 865,398, 966,402, 1019,410,
                  937,456, 858,496, 796,518, 748,536, 708,539, 613,512]
        oeillets = [512,255, 544,212, 626,142, 752,108, 791,258, 713,281, 689,286,
                    673,277, 648,240, 622,234, 569,238, 538,245]
    else:
        semelle = [0,364, 45,366, 75,387, 127,423, 157,428, 216,422, 286,412, 379,391,
                   452,401, 572,442, 643,467, 715,501, 806,518, 902,523, 985,526, 1060,521,
                   1174,508, 1306,502, 1384,498, 1477,495]
        clip = [42,584, 50,534, 64,498, 84,483, 147,477, 221,476, 331,486, 413,495,
                466,502, 541,525, 577,538, 650,522, 717,516, 732,523]
        gomme = [0,586, 36,584, 81,589, 172,595, 240,590, 319,571, 383,547, 464,502, 537,523,
                 577,538, 658,521, 717,516, 796,550, 901,578, 968,583, 1066,575, 1196,549,
                 1270,531, 1308,517, 1356,464, 1400,455, 1438,451, 1477,453]
        bas_tissu = [62,378, 128,382, 247,377, 314,371, 383,354, 467,338, 557,295, 626,254]
        col = [0,155, 77,146, 150,137, 192,139, 223,150, 264,181, 294,224, 335,253,
               381,264, 428,255, 498,231, 549,203, 621,166, 667,171]
        feutre = [0,140, 209,135, 161,149, 116,175, 87,210, 68,245, 53,298, 49,362, 0,364]
        film = [388,391, 480,351, 600,304, 646,283, 642,269, 623,242, 553,244, 519,217,
                644,157, 785,192, 1054,379, 1018,408, 938,400, 729,396, 571,407, 480,409]
        logo = [241,276, 247,270, 264,269, 310,281, 389,306, 482,321, 525,324, 463,351,
                411,344, 332,318, 256,285]
        gaufre = [477,407, 562,401, 714,395, 915,399, 994,404, 908,443, 822,470, 753,485, 690,494]
        oeillets = [500,229, 613,138, 754,102, 790,250, 735,265, 681,280, 668,275,
                    646,238, 629,232, 568,234]

    polygone(d, 5, [0,0, 694,0, 694,340, 448,407, 0,465])
    polygone(d, 10, feutre)
    polygone(d, 4, bord(bas_tissu) + [630,315, 428,431, 119,454])
    polygone(d, 4, logo)
    polygone(d, 4, [534,242, 642,236, 694,274, 709,327, 536,371, 536,334, 622,287, 617,262, 560,258])
    polygone(d, 4, film)
    polygone(d, 10, oeillets)
    polygone(d, 9, gaufre)
    polygone(d, 6, bord(col) + [681,0, 0,0])
    polygone(d, 2, bord(semelle) + [1477,700, 0,700])
    polygone(d, 12, [0,610] + bord(clip) + np.reshape(bord(semelle), (-1, 2))[clip[-2]::-1].ravel().tolist())
    polygone(d, 3, bord(gomme) + [1477,700, 0,700])
    return np.asarray(im)


@lru_cache(None)
def dessus():
    """Laçage vu dans une direction proche de la normale moyenne de la languette."""
    im = Image.new("L", (800*ECHELLE, 1300*ECHELLE))
    d = ImageDraw.Draw(im)
    polygone(d, 4, [105,596, 696,585, 751,780, 750,1113, 672,1162, 602,1186,
                    481,1220, 369,1236, 274,1238, 201,1227, 149,1208, 105,1191, 49,888])
    polygone(d, 10, [100,270, 232,236, 250,638, 133,656, 104,582, 97,425])
    polygone(d, 10, [574,222, 682,210, 692,407, 695,651, 570,629])
    polygone(d, 8, [166,269, 170,46, 673,31, 669,222, 620,362, 596,429, 598,592, 630,940,
                    628,1077, 546,1113, 446,1141, 319,1160, 246,1157, 203,1144, 201,795,
                    207,570, 202,366])
    polygone(d, 10, [276,95, 501,87, 487,156, 471,250, 466,353, 474,425, 433,431, 437,499,
                     479,519, 485,550, 444,586, 444,672, 361,672, 361,587, 337,566, 337,533,
                     361,501, 353,431, 310,423, 297,310, 281,156])
    # Du dernier œillet vers la pointe. Les segments disjoints laissent voir la trame entre les lacets.
    for lacet in [
        [162,384, 180,354, 205,390, 236,412, 277,420, 353,428, 356,493, 277,482, 219,466, 187,439],
        [436,430, 520,436, 579,426, 612,411, 651,395, 675,415, 676,457, 623,470, 603,496, 540,511, 480,502, 440,497],
        [140,527, 161,502, 242,483, 352,492, 362,513, 219,541, 141,558],
        [216,554, 282,563, 359,590, 358,649, 305,638, 217,607],
        [447,585, 532,552, 603,511, 599,565, 536,604, 446,615],
        [445,595, 548,602, 624,596, 678,606, 695,634, 695,670, 645,654, 548,662, 445,658],
        [104,678, 133,649, 250,622, 350,647, 359,664, 184,690, 106,718],
        [211,692, 311,670, 444,674, 600,694, 657,705, 680,726, 681,771, 629,747, 520,745,
         315,734, 216,737],
        [122,795, 156,779, 361,745, 548,746, 458,780, 315,805, 172,827, 121,844],
        [212,833, 300,809, 462,828, 611,830, 675,854, 697,907, 616,889, 479,887, 321,876, 214,861],
        [123,936, 262,901, 345,882, 449,890, 351,926, 241,957, 125,984],
        [405,987, 530,932, 606,894, 619,941, 507,990],
        [216,960, 310,958, 481,982, 622,1006, 620,1050, 450,1027, 313,1015, 216,1002],
        [215,1072, 317,1023, 405,1029, 333,1065, 252,1095, 215,1091],
        [157,1104, 192,1093, 324,1082, 509,1063, 663,1034, 699,1035, 700,1090,
         649,1100, 475,1121, 332,1136, 159,1152],
    ]:
        polygone(d, 7, lacet)
    return np.asarray(im)


@lru_cache(None)
def pointe():
    im = Image.new("L", (560*ECHELLE, 475*ECHELLE))
    d = ImageDraw.Draw(im)
    polygone(d, 11, [101,122, 161,107, 235,103, 411,89, 461,110, 475,126, 481,164, 466,212, 428,255, 407,279,
                     386,327, 367,370, 343,393, 309,398, 279,391, 258,374, 229,324, 196,283,
                     155,245, 117,214, 96,185, 87,151])
    return np.asarray(im)


def etiqueter(points):
    x, y, z = repere(points)
    s, h, r = flancs(x, y, z)
    f = np.where(y < 0, lire(profil(False), s, h), lire(profil(True), s, h))
    # Doublure et fond. Les rayons passant par le trou du scan ne doivent pas peindre le côté opposé.
    dedans = (x < 19) & (r < np.interp(x, [-142,-96,-52,-20,19], [21,21,24,24,18]))
    f[dedans & (z > -43)] = 6
    # La paroi interne est visible du côté positif de y. Sa limite suit le creux du talon.
    limite_interieure = np.interp(x, [-108,-95,-83,-55,-33,-17,-8,3], [16,21,32,34,33,36,37,29])
    limite_interieure -= np.maximum(-z-4, 0)*.46
    f[(x < 2) & (y > 0) & (z > -34) & (r < limite_interieure) & (z < 37)] = 6
    f[(x < 15) & (z < -20) & (z > -41) & (r < 26)] = 6
    f[(x < -45) & (x > -95) & (z < -10) & (z > -34) & (r < 32)] = 6
    f[(x > -53) & (x < 15) & (z > -41) & (z < -27) & (y < 0) & (r < 32)] = 6
    # Étiquette rectangulaire cousue à l'intérieur du col, mesurée en pose 8.
    f[(x > -55) & (x < -30) & (z > -.11*(x+57)-5.8) & (z < -.11*(x+57)+18.3)
      & (y > 24) & (y < 33)] = 13

    avant = (x > 60) & (z > -29)
    f[avant & (lire(pointe(), (70+y)*4, (x-60)*4) == 11)] = 11
    u, v = 360 + 8*y, 620 + 5.656*(x-z)
    t = lire(dessus(), u, v)
    profondeur = x + z
    haut = (x > -16) & (v >= 40) & (v < 1250) & (profondeur > 22) & (z > -12)
    haut &= (f != 9) & (f != 12)
    haut &= (t != 4) | (profondeur > 47)
    f[haut & (t != 0)] = t[haut & (t != 0)]
    # Le revers de la languette se replie sur les côtés. Séparation suivant la profondeur.
    revers = (v < 492) & (u > 142) & (u < 687) & (z > 39) & (x > -22)
    limite = np.interp(u, [142,190,228,274,320,380,445,505,555,582,610,645,687],
                      [31,37,49,61,64,70,76,80,80,76,70,62,47])
    limite += np.clip((158-v)*.115, 0, 9)
    limite -= np.clip((v-245)*.066, 0, 14)
    dos = revers & (profondeur < limite) & ((z > 51) | (abs(y-6) < 22))
    # Couture rapportée du dessus et retour du lacet supérieur sur les œillets internes.
    f[(v > 260) & (v < 416) & (y > 29) & (z > 41) & (z < 50) & (h > 158)] = 10
    f[(z > 51) & (v > 197) & (v < 401) & (y > 28) & (x > -4)] = 8
    dos &= ~((u > 578) & (x > -3) & (v > 160))
    dos |= (u > 505) & (x < -4) & (y > 16) & (y < 39) & (z > 54) & (x > -20)
    # Côté extérieur, la maille ressort derrière le dernier œillet.
    f[(u > 155) & (u < 229) & (v > 260) & (v < 370) & (z > 43)] = 8
    f[(u > 195) & (u < 240) & (v > 420) & (v < 485) & (x + z < 49) & (z > 31)] = 8
    f[(x < -9) & (x > -32) & (y > 20) & (y < 29) & (z > 31) & (z < 41)] = 6
    f[dos] = 6
    f[dos & (u > 313) & (u < 514) & (v < 431)] = 13
    f[(u > 304) & (u < 510) & (v < 101) & (v > 54) & (x > -17) & (z > 74)] = 13
    # La petite languette arrière remonte jusqu'au bord retourné de la bande centrale.
    f[(u > 295) & (u < 513) & (v < 122) & (z > 73) & (x < -3)] = 13
    return f


@lru_cache(None)
def retours():
    """Profil 44 en d4. Les lacets plongent dans les œillets et disparaissent sur la carte du dessus."""
    im = Image.new("L", (740 * ECHELLE, 500 * ECHELLE))
    d = ImageDraw.Draw(im)
    # Fond de l'empiècement et renfort entre les œillets.
    polygone(d, 10, [553,200, 681,195, 715,201, 680,308, 534,315, 521,278])
    polygone(d, 4, [318,463, 375,413, 435,361, 512,305, 537,314, 677,314, 599,370, 460,442, 355,489])
    for lacet in (
        [538,172, 551,179, 589,188, 640,196, 676,200, 698,210, 696,219, 683,228, 662,230,
         613,225, 573,212, 542,205, 531,196],
        [533,188, 560,203, 620,237, 642,259, 643,266, 627,279, 616,276, 576,244, 529,220],
        [511,239, 537,242, 567,249, 550,279, 516,272],
        [501,250, 518,259, 537,292, 569,327, 596,346, 592,354, 579,363, 569,361,
         530,328, 494,288],
        [458,287, 471,288, 489,312, 523,372, 518,380, 505,386, 497,383, 469,352, 451,322],
        [407,348, 419,340, 429,354, 438,386, 455,413, 454,421, 441,432, 430,430, 409,396],
        [334,424, 346,418, 360,445, 378,470, 372,482, 357,488, 346,483, 329,452],
    ):
        polygone(d, 7, lacet)
    return np.asarray(im)


def corriger_retours(obj, points, faces):
    x, y, z = repere(points)
    seuil = np.interp(z, [12, 24, 34, 43, 52], [38, 35, 33, 30, 28])
    indices = np.flatnonzero((y > seuil) & (x > -11) & (x < 95) & (z > -4) & (z < 59))
    a, b, c = ((points[indices] - obj.C[44]) @ obj.R[44]).T
    u, v = obj.cx + obj.f*a/c - 506, obj.cy + obj.f*b/c - 105
    valeurs = lire(retours(), u, v)
    masque = (valeurs != 0) & (faces[indices] != 9)
    faces[indices[masque]] = valeurs[masque]


def reebok(obj):
    """Pose 0, flanc extérieur. Isoler les six lettres en relief sur le renfort, hors reflets saturés."""
    sl = np.s_[391:511, 1157:1309, 0]
    noir = obj.noire(0)[sl].copy()
    rouges = [obj.image(0, i)[sl] - noir for i in (0, 2, 5, 7, 10, 12, 15, 19, 21, 24, 26, 29)]
    # Rouge médian dans une zone délimitée à la main. Le relief et les reflets motivent la séparation.
    rouge = ndimage.zoom(np.maximum(np.median(rouges, axis=0), 0)**.5, 5, grid_mode=True, mode="nearest")
    groupes, n = ndimage.label(rouge < .126)
    tailles = np.bincount(groupes.ravel())
    if n < 6:
        raise ValueError("lettrage Reebok non résolu")
    garder = np.argsort(tailles[1:])[-6:] + 1
    return np.isin(groupes, garder)


def nano():
    """Tracé des deux N, du A ouvert et du O, en suivant le sillon même sur les portions usées."""
    image = Image.new("L", (365, 1135))
    d = ImageDraw.Draw(image)
    for trait in (
        [(164,86),(283,91),(300,96),(305,109),(303,122),(289,142),
         (165,189),(151,202),(149,222),(158,238),(171,244),(290,246)],
        [(152,317),(265,374),(279,384),(282,398),(278,414),(264,424),(136,470)],
        [(136,555),(245,562),(264,569),(273,586),(269,604),(256,617),
         (145,664),(128,676),(120,701),(123,724),(142,740),(247,745)],
        [(144,847),(190,845),(218,851),(238,866),(248,891),(238,990),(227,1021),
         (203,1041),(169,1044),(130,1038),(112,1026),(102,1005),(109,903),
         (114,875),(126,856),(144,847)],
    ):
        d.line(trait, 1, width=31, joint="curve")
        for x, y in (trait[0], trait[-1]):
            d.ellipse((x-15,y-15,x+15,y+15), 1)
    return ndimage.gaussian_filter(np.asarray(image, float), 3) > .5


def marquages(obj, points, faces, motifs):
    """Les boîtes en 3D empêchent un report à travers la chaussure."""
    x, y, z = repere(points)
    for masque, k, u0, v0, numero, zone in (
        (motifs[0], 0, 1157, 391, 14, (x > -5) & (x < 37) & (y < -31) & (z > -6) & (z < 21)),
        (motifs[1], 63, 1201, 742, 15, (x < -123) & (abs(y) < 14) & (z > -49) & (z < 3)),
    ):
        indices = np.flatnonzero(zone)
        a, b, c = ((points[indices] - obj.C[k]) @ obj.R[k]).T
        u = np.rint(5*(obj.cx + obj.f*a/c - u0) + 2).astype(int)
        v = np.rint(5*(obj.cy + obj.f*b/c - v0) + 2).astype(int)
        ok = (u >= 0) & (u < masque.shape[1]) & (v >= 0) & (v < masque.shape[0])
        faces[indices[ok][masque[v[ok], u[ok]]]] = numero


DOUTES = [
    "Les quinze finitions sont des hypothèses. Comparer les mailles et les renforts sous plusieurs LED.",
    "Contrôler la plongée des lacets dans les œillets et le pli du revers de la languette.",
    "Le lettrage du flanc est séparé du film. Le logo imprimé de la languette reste avec son support.",
    "Au talon, une partie du O de NANO est usée. Son contour suit le sillon encore visible.",
    "Intérieur incomplet sur le scan. Vérifier la doublure, le fond et le dessous de la semelle.",
]


def verifier(faces, adj):
    groupes = peau.composantes(faces, adj)
    tailles = np.bincount(groupes)
    if tailles.min() < 400:
        raise ValueError("petite composante résiduelle sur le scan")
    for numero, attendu in ((14, 6), (15, 4)):
        n = len(np.unique(groupes[faces == numero]))
        if n != attendu:
            raise ValueError(f"{NOMS[numero-1]} a {n} composantes au lieu de {attendu}")


def generer(obj):
    """Tracés propres au maillage original de MARTINE 4.0 et aux caméras d4."""
    if (obj.jeu, obj.nom, obj.tier) != ("martine", "sneakers", "d4"):
        raise ValueError("ces tracés sont réservés à sneakers en d4")
    motifs = reebok(obj), nano()
    faces = np.empty(len(obj.maillage.faces), np.uint8)
    for bloc in pa.blocs(obj):
        points = pa.centres(obj, bloc)
        faces[bloc] = etiqueter(points)
        corriger_retours(obj, points, faces[bloc])

    # Nettoyer les fragments des pièces avant de protéger les détails des lettres et leurs contreformes.
    adj = peau.voisins(np.asarray(obj.maillage.faces, dtype=np.int32))
    peau.nettoyer(faces, adj, minimum=4800)
    peau.lisser(faces, adj, pas=48)
    peau.nettoyer(faces, adj, minimum=3500)
    for bloc in pa.blocs(obj):
        marquages(obj, pa.centres(obj, bloc), faces[bloc], motifs)
    peau.nettoyer(faces, adj, minimum=400)
    verifier(faces, adj)
    return faces


if __name__ == "__main__":
    objet = geometrie.charger("martine", "sneakers", "d4")
    methode = ("Tracés dans le repère du scan, lissage par arête et lettrages des poses 0 et 63. "
               "Les dos de triangles sont masqués à la relecture.")
    print(pa.ecrire(objet, generer(objet), NOMS, DOUTES, methode, annotateur="preannotation_v2", ignorer_dos=True))


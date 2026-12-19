"""Pré-annotations du chapeau, de la chaussure et de la cafetière de MARTINE 4.0."""

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import cKDTree

from . import geometrie, labels
from . import preannotation as pa


def depuis_cartes(obj, cartes, noms, doutes, methode):
    """Vote comme dans relever, par blocs pour éviter de garder tous les triangles en mémoire."""
    points, valeurs, tailles = [], [], []
    for k, carte in cartes.items():
        v, u = np.nonzero(carte)
        indices = obj.lancer(k, v, u)
        ok = indices >= 0
        if obj.nom == "sneakers":
            # Écarter les dos de triangles vus à travers le trou du scan et les incidences rasantes.
            triangles = np.asarray(obj.maillage.vertices)[obj.maillage.faces[indices[ok]]]
            a, b, c = triangles.transpose(1, 0, 2)
            normales = np.cross(b - a, c - a)
            visees = obj.C[k] - a
            cos = np.sum(normales * visees, axis=1) / np.maximum(
                np.linalg.norm(normales, axis=1) * np.linalg.norm(visees, axis=1), 1e-12)
            ok[ok] = cos > 0.24
        # Le centre de la face touchée approche le point d'impact sur ces scans à pas très fin.
        centres = pa.centres(obj, indices[ok])
        points.append(centres)
        valeurs.append(carte[v[ok], u[ok]])
        tailles.append(((centres - obj.C[k]) @ obj.R[k][:, 2]) / obj.f)
    arbre = cKDTree(np.concatenate(points))
    valeurs = np.concatenate(valeurs)
    seuil = labels.SEUIL_ELOIGNE * np.median(np.concatenate(tailles))
    faces = np.empty(len(obj.maillage.faces), np.uint8)
    loin = np.empty(len(faces), bool)
    for bloc in pa.blocs(obj):
        centres = pa.centres(obj, bloc)
        if obj.nom == "sneakers":
            # Vote sur une grille de 0,4 mm pour atténuer les désaccords aux bords des polygones.
            cellules = np.rint(centres / 0.4).astype(np.int32)
            # Le scan d'origine tient dans un cube de 1024 cellules de côté (409,6 mm).
            if np.any(np.ptp(cellules, axis=0) >= 1024):
                raise ValueError("dimensions inattendues pour le scan de sneakers")
            cle = cellules @ np.array([1, 1024, 1024**2], np.int64)
            _, premiers, inverse = np.unique(cle, return_index=True, return_inverse=True)
            choix, _ = labels.vote_voisins(arbre, valeurs, cellules[premiers] * 0.4, voisins=21)
            faces[bloc] = choix[inverse]
            distance, _ = arbre.query(centres, distance_upper_bound=seuil, workers=-1)
        else:
            faces[bloc], distance = labels.vote_voisins(arbre, valeurs, centres)
        loin[bloc] = distance > seuil
    return pa.ecrire(obj, faces, noms, doutes, methode, loin)


def ruban(obj, k):
    """Le ruban sombre, ses liserés et ses coutures se détachent du tressage doré sur ces vues."""
    masque = obj.masque(k)
    rgb = np.maximum(sum(obj.image(k, i) for i in (2, 11, 20, 27)) - 4 * obj.noire(k), 0)
    candidat = masque & (rgb[:, :, 2] > 0.145 * rgb.sum(2))
    candidat = ndimage.binary_opening(candidat, iterations=2)
    candidat = ndimage.binary_closing(candidat, iterations=3)
    groupes, _ = ndimage.label(candidat)
    grands = np.bincount(groupes.ravel()) > 400
    grands[0] = False
    tissu = ndimage.binary_fill_holes(grands[groupes])
    return np.where(masque, 1 + tissu, 0).astype(np.uint8)


def straw_hat():
    obj = geometrie.charger("martine", "straw_hat", "d8")
    poses = (0, 4, 12, 20, 24, 28, 32, 36, 40, 44, 52, 64, 72, 76, 80)
    cartes = {k: ruban(obj, k) for k in poses}
    return depuis_cartes(obj, cartes, ["tressage", "ruban_textile"], [
        "Vérifier la couture du ruban et ses deux liserés, regroupés avec le tissu.",
        "Le dessous non visible est prolongé depuis les zones voisines.",
    ], "Trames distinctes sous les LED. Repérage du ruban par sa chromaticité sur 15 vues d8, "
       "nettoyage des petites taches puis vote sur le maillage.")


def cafetiere(points):
    """Coupe dans le repère du profil de la cafetière, en mm. x croît du bec vers la poignée."""
    x = points @ np.array([-0.932640, -0.173573, 0.316315])
    z = points @ np.array([-0.003492, 0.880986, 0.473130])
    # La limite entre la poignée et le corps suit la pente de la paroi octogonale.
    poignee = (x > 49.8) | ((z > 17.5) & (z < 42.8) & (x > 28.1 + 0.12 * (z - 10)))
    bouton = z > 65.2
    y = points @ np.array([0.360792, -0.440155, 0.822249])
    soupape = (abs(y - 1) < 5) & (z > -58) & (z < -46) & (x > 23.2 - 0.12 * (z + 48))
    return np.where(soupape, 3, np.where(poignee | bouton, 2, 1)).astype(np.uint8)


def moka_pot():
    obj = geometrie.charger("martine", "moka_pot", "d8")
    faces = np.empty(len(obj.maillage.faces), np.uint8)
    for bloc in pa.blocs(obj):
        faces[bloc] = cafetiere(pa.centres(obj, bloc))
    return pa.ecrire(obj, faces, ["aluminium", "plastique_noir", "laiton"], [
        "Vérifier les jonctions de la poignée avec la charnière et du bouton avec le couvercle.",
        "Bague et charnière regroupées avec le corps. Alliages non confirmés.",
        "Le reflet jaune de la soupape suggère du laiton, à confirmer.",
    ], "Profil du scan orienté selon la normale du fond et la direction de la poignée. "
       "Découpe des parties saillantes repérées sur les poses 1, 21, 50 et 69 en d8.")


def polygones(obj, k, zones):
    """Coordonnées (colonne, ligne) dans le cadre serré du masque d4, 0 pour les zones non tracées."""
    masque = obj.masque(k)
    x, y, droite, bas = Image.fromarray(masque).getbbox()
    image = Image.new("L", (droite - x, bas - y))
    dessin = ImageDraw.Draw(image)
    for valeur, points in zones:
        dessin.polygon(points, fill=valeur)
    carte = np.zeros(masque.shape, np.uint8)
    carte[y:bas, x:droite] = np.asarray(image)
    carte[~masque] = 0
    return carte


# 1 maille avant, 2 mousse, 3 gomme, 4 renforts lisses, 5 tissage du talon,
# 6 doublure, 7 lacets, 8 maille de la languette, 9 bande gaufrée, 10 empiècements duveteux.
PROFILS = {
    0: [
        (1, [0,400, 500,370, 835,346, 1030,445, 1260,420, 1260,745, 0,745]),
        (5, [38,374, 85,160, 130,129, 440,234, 512,305, 307,424]),
        (6, [127,125, 130,121, 233,74, 490,135, 555,217, 490,224, 385,273,
             274,292, 217,286, 187,263, 163,206]),
        (2, [0,370, 230,420, 522,583, 663,623, 811,651, 939,658, 1092,640, 1218,600,
             1258,745, 0,745]),
        (3, [0,502, 32,533, 81,547, 134,546, 267,513, 373,560, 504,581, 580,633, 658,685,
             724,709, 860,728, 988,719, 1094,696, 1169,664, 1207,624, 1223,554, 1245,485,
             1260,490, 1260,750, 0,750]),
        (4, [42,406, 57,292, 70,355, 170,366, 254,350, 316,369, 479,316, 453,289, 401,274,
             455,246, 597,304, 786,372, 896,483, 875,515, 584,442, 338,451, 520,584, 370,566,
             267,513, 163,462]),
        (4, [122,255, 360,344, 303,369, 119,270]),
        (9, [332,448, 488,433, 605,437, 734,461, 841,507, 565,580, 510,577]),
        (10, [414,264, 519,217, 613,231, 650,329, 541,327, 505,275]),
        (8, [494,168, 539,38, 620,0, 713,172, 788,277, 648,308, 579,224, 508,198]),
        (10, [545,44, 626,0, 671,0, 722,208, 672,239, 608,111]),
        (7, [507,229, 697,152, 715,192, 530,251]),
        (7, [574,280, 680,183, 703,196, 606,303]),
        (7, [609,359, 736,223, 761,257, 637,376]),
        (7, [681,383, 765,280, 796,271, 794,302, 711,397]),
        (7, [743,354, 836,301, 855,323, 771,382]),
        (7, [755,420, 796,341, 813,386, 785,442]),
        (7, [829,466, 902,367, 930,394, 861,490]),
    ],
    44: [
        (1, [0,454, 327,432, 539,460, 794,452, 636,720, 0,720]),
        (5, [712,262, 1000,139, 1101,54, 1173,76, 1244,286, 1180,357, 855,362]),
        (6, [640,122, 1028,0, 1138,22, 1130,81, 1095,91, 1064,172, 1040,204, 990,230,
             922,235, 835,224, 712,191, 650,195]),
        (10, [1134,72, 1180,38, 1252,230, 1230,258, 1191,157]),
        (2, [0,550, 68,642, 164,655, 252,651, 373,635, 497,591, 654,535, 879,425, 1235,295,
             1320,345, 1320,726, 0,726]),
        (3, [0,531, 30,598, 90,672, 146,698, 266,714, 435,691, 510,655, 683,524, 837,517,
             949,469, 1066,506, 1155,515, 1237,495, 1285,469, 1310,406, 1320,737, 0,737]),
        (4, [286,468, 536,238, 685,253, 828,222, 792,255, 730,272, 730,295, 935,342,
             973,315, 1097,321, 1180,302, 1233,263, 1244,342, 1181,388, 950,470,
             837,517, 683,524, 894,396, 500,456, 347,517, 310,492]),
        (4, [728,275, 901,302, 1115,209, 1132,219, 932,337, 818,320, 728,298]),
        (9, [370,504, 476,479, 641,428, 887,395, 648,522, 550,538, 467,530]),
        (10, [532,181, 682,185, 843,225, 715,248, 673,310, 548,316, 485,284]),
        (8, [544,176, 550,83, 592,0, 667,0, 714,97, 640,201]),
        (7, [535,170, 704,203, 687,231, 536,200]),
        (7, [540,205, 648,260, 621,285, 518,224]),
        (7, [505,240, 572,251, 556,282, 498,267]),
        (7, [486,281, 512,262, 600,346, 572,366, 523,326]),
        (7, [451,312, 477,290, 523,375, 495,393]),
        (7, [401,360, 427,325, 461,413, 435,434]),
        (7, [330,452, 364,402, 392,392, 366,452, 388,469, 359,492]),
    ],
}


DESSUS = {
    8: [
        (6, [56,235, 119,172, 261,174, 516,115, 498,286, 508,317, 376,404, 197,418, 125,350]),
    ],
    56: [
        (6, [479,205, 640,148, 782,252, 963,363, 916,411, 721,461, 605,364]),
    ],
    24: [
        (6, [162,162, 222,15, 375,15, 420,159, 265,168, 188,257]),
        (8, [206,284, 218,211, 278,170, 422,174, 491,233, 454,363, 426,780, 194,779]),
        (10, [275,171, 408,176, 340,503, 294,500]),
        (10, [178,258, 217,291, 204,430, 173,465, 145,397]),
        (7, [188,331, 205,308, 225,336, 303,364, 303,404, 224,382]),
        (7, [177,392, 260,369, 305,375, 298,407, 187,420]),
        (7, [351,368, 444,372, 473,346, 455,400, 371,417, 346,403]),
        (7, [217,419, 301,452, 297,483, 211,450]),
        (7, [347,456, 439,422, 433,455, 350,488]),
        (7, [147,472, 208,459, 296,473, 352,478, 478,475, 483,509, 387,513, 319,506, 226,493, 146,500]),
        (7, [214,498, 456,528, 472,543, 468,575, 416,559, 210,532]),
        (7, [154,540, 233,534, 380,545, 320,569, 155,572]),
        (7, [208,568, 294,576, 459,614, 472,629, 471,657, 385,638, 208,600]),
        (7, [149,623, 303,610, 361,605, 425,576, 420,604, 282,646, 149,657]),
        (7, [202,648, 429,707, 427,733, 369,725, 200,677]),
        (7, [199,698, 426,638, 429,673, 212,733]),
        (7, [160,721, 302,732, 479,726, 477,761, 274,768, 165,755]),
        (1, [38,814, 135,798, 216,827, 436,824, 471,808, 524,915, 454,1116, 226,1141, 73,981]),
        (4, [172,764, 315,781, 450,763, 450,810, 346,828, 204,814, 171,799]),
        (3, [165,1151, 241,1105, 417,1112, 452,1099, 455,1179, 197,1181]),
    ],
    68: [
        (6, [102,341, 314,350, 370,475, 430,665, 441,743, 392,780, 299,843, 217,789, 130,772, 94,684]),
        (8, [76,329, 101,244, 154,211, 293,255, 355,364, 338,399, 295,380, 256,336, 143,316, 134,353, 89,353]),
        (7, [250,402, 326,416, 322,444, 246,438]),
        (10, [220,800, 303,837, 388,785, 351,951, 342,1015, 268,1013]),
        (5, [117,792, 203,794, 264,1019, 183,987, 119,902]),
        (5, [396,790, 442,764, 402,922, 355,995]),
    ],
    64: [
        (8, [308,156, 290,67, 392,0, 508,56, 545,173, 500,255, 476,294, 338,256]),
        (6, [334,171, 341,206, 244,352, 411,441, 465,372, 479,258, 504,260, 488,439, 452,529,
             415,504, 388,450, 269,441, 197,364, 153,408, 186,313, 281,186]),
        (5, [162,410, 208,375, 351,548, 455,530, 472,497, 449,581, 375,675, 285,701, 222,657,
             158,649, 102,577]),
        (10, [218,371, 265,437, 387,447, 318,520, 229,667, 161,646]),
        (2, [0,727, 102,594, 284,762, 467,685, 369,950, 0,886]),
        (4, [88,608, 121,657, 182,638, 233,656, 295,738, 384,721, 470,619, 455,688, 356,781,
             221,801, 166,900, 90,871, 121,778, 105,708]),
        (3, [0,809, 68,851, 157,893, 249,923, 330,911, 360,952, 0,951]),
    ],
    20: [
        (1, [6,590, 86,494, 459,537, 537,582, 504,745, 374,748, 143,714]),
        (2, [0,587, 34,633, 95,690, 213,741, 451,753, 504,741, 525,812, 0,812]),
        (3, [0,657, 21,707, 105,746, 184,753, 237,682, 280,677, 424,701, 445,733, 452,777,
             473,792, 499,781, 498,823, 0,823]),
        (10, [321,7, 443,0, 410,153, 324,148]),
        (8, [258,143, 266,38, 321,2, 317,153]),
        (8, [442,1, 504,23, 521,105, 480,170, 416,149]),
    ],
}


def sneakers():
    obj = geometrie.charger("martine", "sneakers", "d4")
    cartes = {k: polygones(obj, k, zones) for k, zones in (PROFILS | DESSUS).items()}
    noms = ["maille_avant", "mousse_semelle", "gomme", "renfort_lisse", "tissu_talon",
            "doublure", "lacets", "maille_languette", "bande_gaufree", "empiecement_duveteux"]
    return depuis_cartes(obj, cartes, noms, [
        "Hypothèses de trames et finitions. Vérifier si plusieurs textiles sont à regrouper.",
        "Reprendre les croisements des lacets, les œillets, les bords des renforts et le talon.",
        "Semelle inférieure peu visible. Intérieur partiellement absent du scan, surtout en pose 68.",
        "Les logos imprimés sont regroupés avec le support. Les bandes lisses sont à vérifier sous plusieurs LED.",
    ], "Polygones sur les profils 0 et 44, le dessus, la pointe et le talon en poses 8, 20, 24, 56, 64 et 68 "
       "en d4. Vote 3D des 21 échantillons les plus proches sur une grille de 0,4 mm.")

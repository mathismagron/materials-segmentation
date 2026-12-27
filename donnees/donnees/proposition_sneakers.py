"""Proposition d'annotation par zones de `sneakers` (MARTINE). Lancement : `python -m donnees.proposition_sneakers`.

Trois agents ont dessiné les pièces de la chaussure à l'aveugle (`dessins/sneakers.json`). Là où ils sont unanimes, on garde le cœur
de chaque pièce. Les limites se calent ensuite sur les ruptures de couleur et de relief de la surface (`contours.py`). Quelques règles de
couleur séparent ce qu'un dessin ne peut pas suivre (logos, films noirs, maille entre les lacets), et quelques retouches corrigent le
reste. Enfin, chaque limite est recalée au milieu de la transition vue sur les photos, puis lissée (`frontieres.py`). Aucun réseau. Quelle pièce est faite de quelle matière est décidé ici, avec les raisons dans la légende et dans la fiche.
"""

import json
from importlib.resources import files

import numpy as np

from . import cellules, contours, frontieres, photometrie, proposition, relief
from .proposition import vue

JEU, OBJET, TIER, NOM = "martine", "sneakers", "d4", "claude"
DATE = "2026-12-26"
# Pièces dessinées, et largeur de la bande laissée libre le long de leurs bords (mm)
PIECES = {
    "tige_blanche": 1.0, "tige_jaune": 1.2, "noir_flanc": 1.0, "noir_talon": 0.6, "tissu_talon": 1.0, "bande_jaune": 1.0, "film": 1.2,
    "vert_pale": 0.8, "renfort": 1.0, "crochet": 0.7, "coque": 1.0, "lettres_nano": 0.2, "mousse": 1.0, "gomme_verte": 1.0,
    "gomme_jaune": 0.6, "daim_oeillet": 1.0, "daim_talon": 1.0, "daim_languette": 1.0, "logo_flanc": 0.25, "logo_languette": 0.25,
    "logo_renfort": 0.2, "maille_languette": 1.0, "doublure_languette": 1.0, "col": 1.0, "semelle_int": 1.0, "lacets": 0.8,
    "bande_verte": 0.5, "etiquette_noire": 0.8, "etiquette_blanche": 1.0, "etiquette_taille": 1.0, "bord_creme": 1.0, "recoins": 1.0,
    "rayures": 0.2, "logo_semelle": 0.4, "translucide_nu": 1.0,
}
NOMS = list(PIECES)
P = {n: i + 1 for i, n in enumerate(NOMS)}
ILOTS = {"logo_flanc": 0.6, "logo_languette": 0.8, "logo_renfort": 0.4, "lettres_nano": 0.5, "rayures": 0.6, "logo_semelle": 1.0}  # mm2, plus petite tache gardée, 3 par défaut
LOGO_FLANC = (0, 515, 338, 670, 465)  # pose et cadre du seul logo du flanc : ailleurs, le vert est vu à travers le film
# Parties rayées du film, sur chaque flanc : pose et contour
RAYURES = [
    (0, [(268, 418), (340, 390), (430, 374), (515, 367), (560, 385), (625, 400), (700, 416), (768, 466), (700, 463), (640, 453), (600, 457), (350, 466)]),
    (38, [(520, 366), (640, 358), (800, 366), (860, 408), (985, 498), (1015, 530), (985, 524), (900, 502), (800, 462), (690, 427), (600, 402)]),
]
# Corrections à la main : pose, contour en pixels du cadre, pièce à mettre, pièces qu'elle peut remplacer, et `True` pour ne jamais toucher à ce
# que les dessins donnent d'un commun accord à la pièce remplacée. La plupart viennent d'une relecture des limites, pose par pose.
OEILLETS, MAILLE = ("daim_oeillet", "daim_talon", "tissu_talon"), ("maille_languette",)
RETOUCHES = [
    # Le film dépasse au-dessus du crochet blanc, des deux côtés. Côté intérieur, le bras du haut du crochet est translucide.
    (38, [(831, 333), (854, 325), (876, 334), (890, 340), (918, 346), (944, 349), (968, 351), (976, 360), (954, 360), (935, 364),
          (916, 366), (891, 368), (869, 366), (859, 357), (849, 349), (848, 341)], "film", ("tissu_talon", "daim_oeillet", "col")),
    (38, [(842, 335), (848, 331), (862, 332), (880, 338), (900, 346), (915, 350), (928, 354), (931, 358), (926, 363), (915, 363),
          (900, 361), (880, 357), (865, 353), (852, 351), (847, 352), (849, 344)], "crochet", ("film", "tissu_talon")),
    (0, [(404, 293), (414, 288), (424, 284), (440, 283), (460, 283), (480, 284), (500, 285), (515, 287), (524, 291), (532, 299), (537, 306),
         (528, 306), (519, 306), (506, 296), (490, 290), (470, 290), (450, 290), (428, 290), (430, 298), (438, 301), (424, 298), (418, 292)],
     "film", OEILLETS),
    (83, [(449, 532), (478, 506), (498, 487), (510, 474), (520, 464), (534, 449), (545, 440), (554, 437), (558, 450), (543, 455), (522, 478),
          (507, 500), (492, 505), (470, 518), (457, 527)], "film", OEILLETS),
    (43, [(689, 341), (694, 344), (701, 352), (712, 361), (719, 366), (718, 372), (708, 366), (697, 357), (690, 351)], "film", ("bande_jaune",)),
    # Le tissu jaune entre les logos noirs, et sa première rangée de mailles sous le bord du film.
    (43, [(597, 461), (600, 452), (612, 447), (625, 452), (640, 457), (655, 462), (668, 466), (640, 463), (620, 464)], "tige_jaune",
     ("film", "rayures")),
    (43, [(682, 472), (695, 473), (706, 475), (716, 479), (728, 484), (740, 488), (752, 491), (764, 497), (775, 502), (775, 510), (740, 505),
          (700, 495), (684, 482)], "tige_jaune", ("film", "rayures")),
    # La dernière rangée de mailles de la pointe, au-dessus de la semelle blanche.
    (0, [(640, 622), (660, 633), (680, 641), (700, 647), (720, 653), (740, 658), (760, 663), (780, 667), (800, 669), (820, 671), (840, 673),
         (860, 675), (880, 676), (900, 676), (920, 676), (960, 675), (980, 673), (1000, 671), (1020, 669), (1040, 666), (1060, 664),
         (1080, 661), (1100, 657), (1120, 654), (1140, 651), (1160, 647), (1180, 642), (1200, 637), (1200, 625), (1100, 640), (1000, 655),
         (900, 662), (800, 652), (700, 632)], "tige_blanche", ("mousse",)),
    # La maille au bord du daim de la languette, et le R du logo, posé sur le daim.
    (14, [(391, 389), (405, 384), (408, 388), (409, 421), (391, 416)], "maille_languette", ("daim_languette",)),
    (14, [(493, 382), (501, 383), (502, 420), (492, 419)], "maille_languette", ("daim_languette",)),
    (26, [(545, 60), (555, 60), (548, 85), (540, 105), (534, 125), (531, 150), (528, 165), (525, 150), (527, 125), (533, 107), (539, 85)],
     "maille_languette", ("daim_languette",)),
    (0, [(580, 68), (589, 69), (600, 79), (612, 95), (606, 100), (596, 88), (584, 75)], "maille_languette", ("daim_languette",)),
    (0, [(620, 108), (632, 120), (645, 137), (654, 150), (659, 165), (660, 190), (654, 190), (648, 158), (634, 137), (618, 113)],
     "maille_languette", ("daim_languette",)),
    (0, [(674, 254), (682, 249), (690, 258), (694, 269), (688, 271), (680, 272)], "maille_languette", ("daim_languette",)),
    (17, [(319, 221), (329, 219), (335, 250), (325, 251)], "maille_languette", ("daim_languette",)),
    (14, [(396, 208), (405, 208), (406, 230), (399, 230)], "logo_languette", ("maille_languette", "daim_languette")),
    (14, [(390, 209), (396, 209), (399, 230), (394, 230)], "daim_languette", MAILLE),
    # Bords et revers de lacets à l'ombre, pris pour de la maille.
    (26, [(537, 315), (552, 320), (570, 333), (584, 350), (577, 350), (560, 337), (549, 326), (536, 320)], "lacets", MAILLE),
    (26, [(494, 347), (515, 350), (530, 359), (545, 375), (557, 394), (552, 394), (540, 380), (528, 367), (519, 361), (500, 352)], "lacets", MAILLE),
    (26, [(482, 406), (500, 408), (520, 424), (533, 450), (526, 451), (515, 437), (500, 421), (484, 415)], "lacets", MAILLE),
    (26, [(575, 257), (600, 260), (622, 268), (634, 280), (628, 288), (620, 285), (606, 273), (590, 264), (577, 262)], "lacets", MAILLE),
    (34, [(808, 211), (816, 213), (845, 233), (843, 235), (828, 226), (822, 224), (815, 229), (809, 227)], "lacets", MAILLE),
    (34, [(780, 229), (790, 231), (800, 240), (810, 248), (808, 249), (796, 242), (786, 237)], "lacets", MAILLE),
    (17, [(377, 229), (392, 226), (406, 240), (409, 248), (404, 256), (393, 246), (385, 234)], "lacets", MAILLE),
    (17, [(158, 276), (180, 265), (212, 250), (214, 253), (180, 270), (160, 281)], "lacets", MAILLE),
    (17, [(198, 322), (214, 319), (212, 332), (207, 345), (200, 341)], "lacets", MAILLE),
    (65, [(86, 240), (93, 225), (103, 206), (112, 197), (122, 194), (124, 197), (113, 204), (104, 216), (94, 235), (89, 245)], "lacets", MAILLE),
    (17, [(247, 510), (262, 505), (275, 502), (298, 500), (298, 507), (285, 509), (262, 512), (249, 513)], "maille_languette",
     ("vert_pale", "lacets")),
    # Morceaux de bande verte entre le daim et le lacet du haut.
    (17, [(174, 275), (181, 276), (187, 289), (187, 303), (182, 308), (179, 300), (181, 288), (178, 281)], "bande_verte", (*MAILLE, "lacets")),
    (17, [(374, 234), (380, 234), (391, 263), (382, 263)], "bande_verte", (*MAILLE, "lacets")),
    (26, [(571, 262), (578, 261), (571, 278), (567, 302), (562, 300), (565, 280)], "bande_verte", (*MAILLE, "lacets")),
    # Le petit bord crème et lisse qui dépasse du film, dans le prolongement des bandes vertes.
    (38, [(423, 303), (495, 286), (499, 303), (426, 319)], "bord_creme", ("film", "bande_verte")),
    (28, [(504, 493), (573, 444), (582, 465), (527, 505), (518, 512)], "bord_creme", ("film", "bande_verte")),
    (19, [(253, 527), (269, 527), (263, 555), (257, 583), (242, 585), (246, 556)], "bord_creme", ("film", "bande_verte")),
    (23, [(466, 674), (504, 725), (491, 733), (468, 697)], "bord_creme", ("renfort", *MAILLE)),
    # La première maille jaune, au bout du film, contre la coque.
    (80, [(514, 577), (520, 577), (530, 570), (540, 566), (553, 563), (554, 575), (560, 588), (540, 585), (525, 581)], "tige_jaune", ("film", "rayures", "coque")),
    # Le filet vert sous la coque, trop sombre pour la règle des lettres.
    (61, [(520, 790), (540, 784), (565, 778), (597, 770), (598, 777), (565, 786), (540, 793), (522, 796)], "gomme_verte", ("lettres_nano",)),
    (62, [(750, 784), (768, 784), (824, 752), (824, 742), (816, 742), (750, 774)], "gomme_verte", ("lettres_nano",)),
    # La semelle intérieure va jusqu'à sa couture : personne n'avait dessiné ses bords.
    (8, [(190, 304), (300, 303), (420, 301), (523, 294), (536, 326), (482, 348), (457, 373), (427, 394), (369, 413), (294, 423), (257, 416),
         (215, 393), (190, 372)], "semelle_int", ("col",), True),
    (23, [(125, 180), (258, 225), (246, 237), (234, 260), (224, 297), (224, 325), (190, 318), (160, 308), (140, 290), (125, 265)],
     "semelle_int", ("col",), True),
    (76, [(213, 552), (193, 610), (163, 677), (140, 728), (150, 749), (200, 749), (257, 742), (300, 650), (300, 560), (262, 480), (240, 490)],
     "semelle_int", ("col",), True),
    # Creux noirs sous le lacet du haut, bouchés par le scan : on n'y voit aucune matière.
    (17, [(147, 248), (153, 240), (168, 234), (169, 247), (160, 255), (151, 257), (146, 254)], "recoins", (*MAILLE, "daim_oeillet")),
    (0, [(575, 261), (600, 253), (602, 276), (596, 272), (590, 266), (588, 275), (580, 270)], "recoins", (*MAILLE, "daim_oeillet")),
    (26, [(606, 235), (629, 235), (622, 242), (617, 246), (612, 241)], "recoins", (*MAILLE, "daim_oeillet")),
    (38, [(780, 258), (786, 258), (794, 265), (790, 268), (781, 268)], "recoins", (*MAILLE, "daim_oeillet")),
    (34, [(783, 235), (790, 238), (798, 241), (794, 246), (786, 246)], "recoins", (*MAILLE, "daim_oeillet")),
]

# Dernières corrections, venues d'une seconde relecture, posées après la règle ci-dessous. Chacune a été revue sur la photo.
LANGUETTE_NOIRE = (*MAILLE, "recoins")
RETOUCHES_FINALES = [
    # La coque se prolonge en une fine languette crème entre la mousse et la semelle verte, sur les deux flancs.
    (38, [(662, 502), (640, 508), (600, 516), (560, 523), (520, 532), (480, 541), (440, 546), (400, 547), (360, 541), (320, 531), (304, 528),
          (320, 536), (360, 546), (400, 552), (440, 554), (480, 551), (520, 541), (560, 530), (600, 521), (640, 513), (660, 509)], "coque",
     ("mousse", "recoins")),
    (43, [(576, 541), (592, 538), (596, 547), (580, 551)], "coque", ("recoins",)),
    (0, [(547, 606), (580, 632), (620, 661), (660, 690), (690, 708), (720, 718), (760, 730), (800, 737), (840, 741), (849, 745), (840, 745),
         (800, 741), (760, 735), (720, 725), (690, 714), (660, 698), (620, 671), (580, 643), (547, 615)], "coque", ("mousse", "recoins")),
    # Panneau jaune, logos noirs et bord du film.
    (43, [(489, 497), (495, 494), (499, 491), (503, 498), (512, 502), (530, 504), (545, 511), (556, 514), (552, 514), (535, 508), (515, 503),
          (500, 500)], "noir_flanc", ("tige_jaune", "tige_blanche", "recoins")),
    (38, [(822, 327), (832, 322), (845, 321), (856, 323), (870, 328), (858, 327), (845, 328), (838, 331), (832, 334), (827, 331)], "film", OEILLETS),
    (43, [(666, 294), (678, 289), (690, 287), (705, 289), (715, 292), (700, 290), (692, 292), (685, 296), (676, 299), (670, 296)], "film", OEILLETS),
    (80, [(516, 574), (525, 567), (540, 561), (553, 556), (553, 563), (540, 566), (530, 570), (520, 577)], "film", ("tige_jaune", "recoins")),
    (43, [(770, 499), (780, 497), (795, 498), (805, 505), (814, 512), (806, 512), (798, 506), (785, 502)], "film", ("tige_jaune", "recoins")),
    (3, [(665, 445), (668, 440), (675, 437), (686, 436), (688, 439), (682, 443), (677, 448), (668, 448)], "tige_jaune", ("film", "recoins")),
    (43, [(476, 488), (484, 484), (498, 482), (499, 489), (490, 494), (478, 491)], "tige_jaune", ("recoins", "tige_blanche")),
    (43, [(562, 515), (570, 511), (577, 511), (579, 519), (574, 522), (566, 518)], "tige_jaune", ("recoins", "tige_blanche")),
    # Le film qui dépasse autour du crochet et sous le renfort, plus sombre que ces pièces blanches.
    (0, [(470, 289), (490, 287), (507, 290), (513, 298), (521, 306), (522, 313), (517, 309), (510, 302), (500, 296), (488, 293), (475, 292)],
     "film", ("crochet",)),
    (0, [(440, 298), (460, 302), (480, 307), (490, 312), (494, 316), (485, 317), (482, 312), (470, 308), (455, 304), (440, 301)], "film", ("crochet",)),
    (0, [(660, 473), (700, 478), (725, 482), (755, 489), (778, 496), (778, 499), (755, 493), (725, 486), (700, 483), (680, 479), (660, 476)],
     "film", ("renfort",)),
    # Fausses rayures : bord de la bande jaune, changement de teinte sous le film, tour du logo.
    (0, [(276, 416), (285, 411), (300, 408), (320, 403), (335, 399), (343, 398), (342, 401), (335, 404), (320, 407), (300, 412), (280, 417)],
     "film", ("rayures",)),
    (0, [(662, 408), (690, 418), (720, 430), (730, 438), (722, 436), (690, 423), (664, 412)], "film", ("rayures",)),
    (0, [(522, 353), (543, 353), (577, 385), (600, 396.7), (602, 398), (628, 416), (642, 425), (649, 433), (651, 439), (647.5, 445), (644, 452.5),
         (633, 452), (630, 449.7), (600, 429.7), (570, 412), (542, 394.7), (525, 384), (522, 375)], "film", ("rayures",)),
    (0, [(514, 453.5), (612, 453.5), (612, 462), (514, 462)], "film", ("rayures",)),
    # L'intérieur : la semelle est d'un seul tenant jusqu'à sa couture.
    (83, [(391, 458), (372, 472), (363, 480), (375, 498), (370, 521), (405, 517), (401, 500), (402, 478), (396, 476), (394, 460)], "semelle_int", ("col",)),
    # Lacets et maille de la languette.
    (17, [(145.6, 247.6), (157, 240.5), (168.5, 235.5), (168, 246.6), (160.6, 254.6), (154.6, 257.6), (148, 256.5)], "recoins",
     (*MAILLE, "lacets", "daim_oeillet")),
    (14, [(339, 359), (346, 361), (354, 363), (361, 365), (352, 367.5), (343, 369.5), (338, 370), (338.5, 364)], "maille_languette", ("lacets", "recoins")),
    (17, [(358, 374), (370, 370), (385, 368.5), (410, 368.5), (420, 369.5), (408, 373), (395, 376.5), (385, 379.5), (378, 383), (366, 384), (358, 380)],
     "lacets", LANGUETTE_NOIRE),
    (28, [(657.2, 350.8), (660.8, 352), (666.7, 355.4), (674.2, 359.6), (681.7, 364.6), (685.8, 366.7), (680.8, 370.8), (675, 372.9), (670, 373.3),
          (667.9, 368.3), (663.3, 362.5), (660.8, 356.7)], "lacets", LANGUETTE_NOIRE),
    (14, [(484, 594), (489, 591), (500, 591), (512, 594), (511, 602), (503, 604), (499, 603), (489, 606), (485, 602)], "maille_languette",
     ("lacets", "recoins")),
    (14, [(511, 618), (521, 607), (530, 601), (540, 601), (537, 606), (528, 612), (515, 619)], "maille_languette", ("lacets", "recoins")),
    (17, [(183, 269), (190, 265.5), (195, 262), (203, 259), (211, 256), (210, 259), (205, 264), (198, 267.5), (190, 269), (184, 272)],
     "maille_languette", ("lacets", "recoins")),
    (33, [(506, 545), (527.7, 555.8), (546, 568.3), (562.7, 575), (576, 579.2), (591, 585), (584.3, 600), (569.3, 606), (551, 600), (537.7, 593.3),
          (526, 575), (514.3, 556.7)], "lacets", LANGUETTE_NOIRE),
    (28, [(735, 336), (733, 332), (741, 327), (744, 319), (749, 314), (756, 314.5), (763, 315), (755, 320), (748, 326), (743, 331), (738, 337)],
     "lacets", ("bande_verte", *LANGUETTE_NOIRE)),
    # Derrière la languette, un bout de lacet éclairé d'un côté, dans le noir de l'autre.
    (76, [(183, 317), (194, 318), (192, 330), (187, 343), (183, 354), (178, 354), (180, 344), (183, 330)], "lacets", LANGUETTE_NOIRE),
    (76, [(194, 318), (199, 325), (199, 337), (192, 346), (183, 355), (187, 343), (192, 330)], "recoins", MAILLE),
]
# Une surface que personne n'a dessinée, à plus de 3 mm de tout cœur, n'est gardée que dans ces pièces, regardées une à une sur les photos
VERIFIEES = ("tige_blanche", "semelle_int", "col", "film", "crochet", "bande_verte", "maille_languette")
REGLES = ("logo_flanc", "logo_languette", "logo_renfort", "lettres_nano", "rayures", "logo_semelle", "bord_creme", "recoins", "translucide_nu")  # pièces sans dessin


# Endroits où les relecteurs des limites se contredisent, tranchés sur les photos : pose, pixel, rayon en pixels, pièce. Ailleurs, un
# désaccord reste incertain.
DESACCORDS = [
    (59, 224, 266, 60, "lacets"), (60, 423, 118, 45, "lacets"), (76, 509, 336, 45, "lacets"), (17, 180, 273, 30, "daim_oeillet"),
    (83, 676, 238, 35, "lacets"), (26, 295, 410, 30, "lacets"), (68, 117, 242, 25, "lacets"), (24, 463, 431, 30, "daim_oeillet"),
    (28, 640, 181, 25, "daim_oeillet"), (68, 428, 572, 25, "film"),
]
# Fente entre deux lacets : maille vue en pose 8, lacet blanc en pose 60. On ne sait pas.
FENTES = [
    {"pose": 60, "contour": [(420, 236), (428, 236), (457, 200), (453, 195), (445, 197)], "vers": "recoins", "depuis": ["maille_languette"]},
    # Le plastique translucide et brillant se voit aussi le long du crochet, et dans deux manques du blanc sur le renfort.
    {"pose": 38, "contour": [(846, 349), (858, 352), (852, 360), (846, 372), (846, 385), (856, 397), (880, 412), (902, 427), (912, 436), (908, 441),
                             (898, 434), (878, 424), (856, 410), (838, 394), (828, 376), (832, 360)], "vers": "translucide_nu", "depuis": ["film"]},
    {"pose": 38, "contour": [(447, 353), (446, 340), (450, 328), (456, 318), (464, 316), (463, 322), (456, 332), (453, 342), (453, 353)],
     "vers": "translucide_nu", "depuis": ["film"]},
    {"pose": 38, "contour": [(422, 362), (470, 362), (474, 384), (450, 380), (424, 378)], "vers": "translucide_nu", "depuis": ["film"]},
]
ANCRE = 5.0  # ce que coûte à la seconde passe de défaire une correction (une preuve de couleur franche vaut 12)


def _moyenne(voisins, x):
    i, ok = voisins
    ok = ok & np.isfinite(x)[i]
    return np.where(ok, np.nan_to_num(x)[i], 0).sum(1) / np.maximum(ok.sum(1), 1)


def _rendre_ilots(surface, piece, rayon, seuils, voisines=40, accord=-0.2):
    """Une tache plus petite que le seuil de sa pièce rejoint la pièce la plus présente autour d'elle."""
    from scipy.spatial import cKDTree

    petite = proposition.ilots(surface, piece) < seuils[piece]
    ids = np.flatnonzero(petite)
    if not len(ids):
        return piece
    d, i = cKDTree(surface.position).query(surface.position[ids], k=voisines, distance_upper_bound=rayon, workers=-1)
    ok = np.isfinite(d)
    i[~ok] = 0
    ok &= (np.einsum("ijk,ik->ij", surface.normale[i], surface.normale[ids]) > accord) & ~petite[i]
    votes = np.stack([((piece[i] == g) & ok).sum(1) for g in range(len(seuils))])
    sortie = piece.copy()
    sortie[ids] = np.where(votes.max(0) > 0, votes.argmax(0), piece[ids])
    return sortie


def mesurer(surface):
    """Couleur RVB de chaque cellule loin du reflet : `fond` (un demi-millimètre autour, NaN si inconnue) et `net` (plus près)."""
    reflectance, nombre = photometrie.mesurer(JEU, OBJET, TIER)
    pres = photometrie.voisinage(surface, 0.55, 24, 0.2)
    fond, n = photometrie.lisser(reflectance, nombre, pres, 22, 50)
    large, n_large = photometrie.lisser(reflectance, nombre, pres, 10, 90)
    fond = np.where((n > 4)[:, None], fond, np.where((n_large > 4)[:, None], large, np.nan))
    net, n_net = photometrie.lisser(reflectance, nombre, photometrie.voisinage(surface, 0.35, 12, 0.2), 15, 90)
    return {"fond": fond, "net": np.where((n_net > 3)[:, None], net, np.nan)}


def assembler(surface, m):
    """Pièce de chaque cellule d'après les trois dessins, limites calées sur les ruptures. Rend aussi les dessins et les liens."""
    dessins = json.loads(files("donnees").joinpath("dessins/sneakers.json").read_text(encoding="utf-8"))["dessins"]
    poses = np.stack([contours.poser(surface, d, NOMS) for d in dessins.values()])
    liens = contours.voisines(surface)
    graines = contours.coeurs(surface, liens, contours.unanimes(poses), [0, *PIECES.values()])
    fin = relief.mesurer(JEU, OBJET, TIER)
    log = np.log(np.maximum(m["fond"], 3e-3))
    traits = np.column_stack([
        2 * log.mean(1), 3 * (log[:, 0] - log[:, 1]), 3 * (log[:, 2] - log[:, 1]), np.log(np.maximum(fin["rugosite_1"], 4e-3)),
        0.6 * np.log(np.maximum(fin["grain"], 1e-3)), *(1.5 * surface.normale.T)])
    return contours.ajuster(surface, liens, graines, traits).astype(np.uint8), poses, graines, liens


def colorer(surface, piece, m):
    """Ce qui se voit à la couleur et qu'un dessin suit mal : films noirs, encres, lettres."""
    net = m["net"]
    vu = ~np.isnan(net[:, 0])
    clair, rouge, bleu = net.mean(1), net[:, 0] / np.maximum(net[:, 1], 1e-9), net[:, 2] / np.maximum(net[:, 1], 1e-9)

    def dans(*noms):
        return np.isin(piece, [P[x] for x in noms]) & vu

    panneau = dans("noir_flanc", "tige_jaune")
    piece[panneau] = np.where(clair[panneau] < 0.16, P["noir_flanc"], P["tige_jaune"])
    piece[dans("daim_languette") & (rouge < 0.8)] = P["logo_languette"]
    piece[dans("film", "logo_flanc") & (rouge < 0.62) & (clair < 0.5)] = P["logo_flanc"]
    piece[dans("logo_flanc") & (rouge > 0.8)] = P["film"]
    k, u0, v0, u1, v1 = LOGO_FLANC
    v, u, _ = surface.obj.projeter(k, surface.position)
    cadre = surface.zone(k)
    v, u = v - cadre[0].start, u - cadre[1].start
    piece[(piece == P["logo_flanc"]) & ~((u > u0) & (u < u1) & (v > v0) & (v < v1))] = P["film"]
    piece[dans("renfort") & (rouge < 0.92)] = P["logo_renfort"]
    piece[dans("coque") & (clair < 0.5)] = P["lettres_nano"]
    piece[dans("lettres_nano") & (clair > 0.62)] = P["coque"]
    piece[dans("semelle_int") & (clair > 0.15) & (bleu < 0.4)] = P["logo_semelle"]
    # Les rayures blanches du film : plus claires et moins jaunes que le film juste à côté. Seulement là où il y en a.
    film = np.zeros(len(surface), bool)
    for k, contour in RAYURES:
        ids, v, u = surface.visibles(k)
        film[ids[contours.carte(surface.obj.masque(k)[surface.zone(k)], [{"zone": "x", "points": contour}], ["x"])[v, u] > 0]] = True
    film &= dans("film")
    i, ok = photometrie.voisinage(surface, 1.6, 90, 0.2)
    i, ok = i[film], ok[film]
    raie = np.ones(film.sum(), bool)
    for valeur, ecart in ((np.log(np.maximum(net[:, 2], 1e-3)), 0.15), (clair, 0.03)):
        autour = np.where(ok & dans("film")[i], valeur[i], np.nan)
        haut, bas = np.nanpercentile(autour, [88, 12], axis=1)
        raie &= (haut - bas > ecart) & (valeur[film] > (haut + bas) / 2)
    piece[np.flatnonzero(film)[raie]] = P["rayures"]
    seuils = np.array([0.0, *(ILOTS.get(x, 3.0) for x in NOMS)])
    for _ in range(2):
        piece = _rendre_ilots(surface, piece, 1.2, seuils, accord=0.1)
    return piece


def demeler(surface, piece, m, poses, graines):
    """Entre les lacets, la maille de la languette est plus sombre, moins bleue, plus rugueuse, et percée de trous noirs."""
    fin = relief.mesurer(JEU, OBJET, TIER)
    fond = m["fond"]
    rond = photometrie.voisinage(surface, 1.3, 60, -0.2)
    mesures = np.column_stack([
        _moyenne(rond, np.log(np.maximum(fond.mean(1), 0.01))), _moyenne(rond, np.log(np.maximum(fond[:, 2] / np.maximum(fond[:, 1], 1e-6), 0.05))),
        _moyenne(rond, np.log(np.maximum(fin["rugosite_1"], 4e-3))), _moyenne(rond, np.log(np.maximum(fin["grain"], 1e-3))),
        _moyenne(rond, (fond.mean(1) < 0.45).astype(float))])
    lacet, maille = (mesures[graines == P[x]] for x in ("lacets", "maille_languette"))
    poids = np.linalg.solve((np.cov(lacet.T) + np.cov(maille.T)) / 2, lacet.mean(0) - maille.mean(0))
    cote = mesures @ poids - (lacet.mean(0) + maille.mean(0)) @ poids / 2  # positif : lacet
    i, ok = photometrie.voisinage(surface, 0.9, 30, -0.2)
    part = ((cote[i] < 0) & ok).sum(1) / np.maximum(ok.sum(1), 1)
    # Un lacet à l'ombre ressemble à la maille : là où deux dessins disent « lacet » et aucun « maille », on les suit.
    sur = ((poses == P["lacets"]).sum(0) >= 2) & ~(poses == P["maille_languette"]).any(0)
    piece[(piece == P["lacets"]) & (part > 0.55) & ~sur] = P["maille_languette"]
    piece[(piece == P["maille_languette"]) & (((part < 0.2) & (cote > 3)) | sur)] = P["lacets"]
    seuils = np.zeros(len(NOMS) + 1)
    seuils[[P["lacets"], P["maille_languette"]]] = 6
    for _ in range(2):
        piece = _rendre_ilots(surface, piece, 1.6, seuils)
    return piece


def _vues(surface, k, memoire):
    if k not in memoire:
        ids, v, u = surface.visibles(k)
        memoire[k] = ids.astype(np.int32), v.astype(np.int16), u.astype(np.int16), surface.obj.masque(k)[surface.zone(k)]
    return memoire[k]


def appliquer(surface, piece, corrections, memoire):
    """Applique des corrections de limites (`dessins/sneakers_limites.json`) dans l'ordre, sur une copie."""
    piece = piece.copy()
    for c in corrections:
        ids, v, u, masque = _vues(surface, c["pose"], memoire)
        ici = ids[contours.carte(masque, [{"zone": "x", "points": c["contour"]}], ["x"])[v, u] > 0]
        piece[ici[np.isin(piece[ici], [P[x] for x in c["depuis"]])]] = P[c["vers"]]
    return piece


def reunir(surface, piece, relectures, memoire):
    """Réunit les corrections de plusieurs relecteurs. Là où deux se contredisent, `DESACCORDS` tranche, sinon c'est un recoin."""
    avis = np.stack([appliquer(surface, piece, liste, memoire) for liste in relectures.values()])
    change = avis != piece
    haut, bas = np.where(change, avis, 0).max(0), np.where(change, avis, 255).min(0)
    sortie = np.where(change.any(0), haut, piece).astype(piece.dtype)
    desaccord = change.any(0) & (haut != bas)
    sortie[desaccord] = P["recoins"]
    for k, colonne, ligne, rayon, nom in DESACCORDS:
        ids, v, u, _ = _vues(surface, k, memoire)
        ici = ids[(np.hypot(u - float(colonne), v - float(ligne)) < rayon) & desaccord[ids]]
        sortie[ici] = P[nom]
    return sortie


def retoucher(surface, piece, poses, retouches):
    """Corrections à la main, dans l'ordre. Avec `True` en fin de retouche, ce que les dessins donnent d'accord ne change pas."""
    accord = contours.unanimes(poses)
    for k, contour, vers, depuis, *garder in retouches:
        cadre = surface.zone(k)
        ici = contours.carte(surface.obj.masque(k)[cadre], [{"zone": "x", "points": contour}], ["x"])
        ids, v, u = surface.visibles(k)
        ids = ids[ici[v, u] > 0]
        ids = ids[np.isin(piece[ids], [P[x] for x in depuis])]
        if garder:
            ids = ids[accord[ids] != piece[ids]]
        piece[ids] = P[vers]
    return piece


def ecarter(surface, piece, m, poses, graines, liens):
    """Met dans les recoins ce que personne n'a dessiné, loin de tout cœur, sauf ce qui a été vérifié à l'œil et n'est pas dans le noir."""
    loin = contours.distance(surface, liens, graines > 0, 50)[0] > 3
    seul = loin & ~(poses == piece).any(0) & ~np.isin(piece, [P[x] for x in REGLES])
    clarte = _moyenne(photometrie.voisinage(surface, 1.3, 60, -0.2), np.log(np.maximum(m["fond"].mean(1), 0.01)))
    for nom, numero in P.items():
        ici = piece == numero
        if (ici & seul).any():
            coeur = ici & ~loin
            sombre = clarte < np.median(clarte[coeur]) + np.log(0.6) if coeur.any() else np.ones(len(piece), bool)
            piece[ici & seul & (sombre | (nom not in VERIFIEES))] = P["recoins"]
    return piece


def decouper(surface):
    """Pièce de chaque cellule, liens entre cellules voisines et mesures de couleur."""
    m = mesurer(surface)
    piece, poses, graines, liens = assembler(surface, m)
    piece = demeler(surface, colorer(surface, piece, m), m, poses, graines)
    piece = ecarter(surface, retoucher(surface, piece, poses, RETOUCHES), m, poses, graines, liens)
    piece = retoucher(surface, piece, poses, RETOUCHES_FINALES)
    # Les poussières laissées au bord des retouches rejoignent leur voisine.
    return _rendre_ilots(surface, piece, 1.2, np.array([0.0, *(min(ILOTS.get(x, 1.0), 1.0) for x in NOMS)]), accord=0.1), liens, m


TIGE, TALON, BANDE, FILM, COQUE = "tissu_de_la_tige", "tissu_du_talon", "bande_jaune", "film_plastique", "plastique_de_la_coque"
MOUSSE, GOMME, NOIR, DAIM = "mousse", "caoutchouc", "film_noir", "daim_synthetique"
AJOUREE, DOUBLURE, SEMELLE, LACET, RUBAN = "maille_ajouree", "maille_de_doublure", "tissu_de_semelle", "lacet", "ruban_d_etiquette"
ENCRE = "encre_brillante"
R_ENCRE = {"texte": "Une encre brillante, matière à part", "matiere": ENCRE}
MICROFIBRE = "microfibre_mate"
# Chaque zone réunit des pièces du dessin.
ZONES = [
    {"nom": "pointe", "pieces": ["tige_blanche"], "matiere": TIGE,
     "raison": "Le tissu tricoté blanc de l'avant. Le tissage change plusieurs fois (côtes, grille, petits points), mais c'est une seule pièce, donc une "
               "seule matière."},
    {"nom": "panneaux_jaunes", "titre": "panneaux jaunes des flancs", "pieces": ["tige_jaune"], "matiere": TIGE, "ordre": 1,
     "question": "Les panneaux jaunes, autour des grands logos noirs, sont-ils le même tissu que la pointe blanche ?",
     "raison": "La même maille passe du jaune au blanc, fil par fil, sans couture. Seules la couleur et la taille des mailles changent. Les trois "
               "annotateurs répondent oui.",
     "indices": "presque aucune marche au passage du blanc au jaune (@H:tige_blanche/tige_jaune@). Le jaune paraît plus brillant (@S:tige_jaune@ contre "
                "@S:tige_blanche@), mais ce surplus est jaune lui aussi : ce n'est pas un reflet",
     "reponses": [{"texte": "Oui, le même tissu", "matiere": TIGE}, {"texte": "Non, un autre tissu", "matiere": "tissu_jaune"}],
     "vues": [vue(0, "le passage du jaune au blanc", vue="mediane", cadre=(740, 450, 960, 620)),
              vue(0, "le même endroit, sous une seule lampe", 9, cadre=(740, 450, 960, 620)), vue(38, "l'autre flanc", vue="mediane")]},
    {"nom": "tissu_du_talon", "pieces": ["tissu_talon"], "matiere": TALON, "ordre": 2,
     "question": "Le tissu blanc du talon est-il un autre tissu que celui de la pointe ?",
     "raison": "Au talon, une petite maille régulière, au relief presque trois fois plus faible. Le film plastique du flanc cache l'endroit où les deux se "
               "rejoignent : une seule pièce dont le tissage change reste possible. Les trois annotateurs penchent pour deux tissus, sans "
               "certitude.",
     "indices": "relief dans un rayon de 1 mm : @G:tissu_talon@ µm au talon, @G:tige_blanche@ µm à la pointe",
     "reponses": [{"texte": "Oui, un autre tissu", "matiere": TALON}, {"texte": "Non, le même, tissé autrement", "matiere": TIGE}],
     "vues": [vue(62, "le tissu du talon, de près", vue="mediane", cadre=(440, 380, 640, 540)),
              vue(0, "la pointe, de près", vue="mediane", cadre=(860, 540, 1160, 720)), vue(0, "les deux ensemble", vue="mediane")]},
    {"nom": "bande_jaune", "titre": "bande jaune vif du talon", "pieces": ["bande_jaune"], "matiere": BANDE, "ordre": 3,
     "question": "La bande jaune vif, au bas du talon, est-elle une matière à part ?",
     "raison": "Une pièce posée sur le tissu du talon, à bord net. De près, de fines stries régulières et aucun reflet : sans doute un tissu fin. Deux "
               "annotateurs n'excluent pas un film mat.",
     "indices": "dépasse le tissu du talon de @H:tissu_talon/bande_jaune@. Ce que le plein reflet ajoute : @S:bande_jaune@, donc rien, contre "
                "@S:film@ pour le film du flanc",
     "reponses": [{"texte": "Oui, à part (tissu fin ou film mat)", "matiere": BANDE}, {"texte": "Non, le tissu du talon en jaune", "matiere": TALON},
                  {"texte": "Non, la maille jaune de la languette, tendue", "matiere": DOUBLURE}],
     "vues": [vue(62, "de près", vue="mediane", cadre=(480, 540, 660, 660)),
              vue(62, "les fines stries, sans éclat", 9, cadre=(480, 540, 660, 660)),
              vue(62, "pour comparer : la maille jaune de la languette", vue="mediane", cadre=(340, 30, 460, 180))]},
    {"nom": "film_du_flanc", "titre": "film plastique du flanc", "pieces": ["film"], "matiere": FILM,
     "raison": "La couche translucide et satinée collée sur les deux flancs. On voit au travers le jaune, le vert et la trame du dessous : la couleur "
               "change, pas la matière."},
    {"nom": "bande_vert_pale", "titre": "bande vert pâle devant les lacets", "pieces": ["vert_pale"], "matiere": FILM, "ordre": 6,
     "question": "La bande vert pâle, devant les lacets, est-elle le même film que celui du flanc ?",
     "raison": "Lisse et translucide elle aussi, avec la trame du tissu visible dessous. Une pièce séparée, un peu plus brillante et un peu plus "
               "épaisse. Les trois annotateurs penchent pour le même film.",
     "indices": "ce que le plein reflet ajoute : @S:vert_pale@ ici, @S:film@ sur le film. Hauteur au-dessus de ce qu'elle recouvre : "
                "@H:tige_blanche/vert_pale@, contre @H:bande_jaune/film@ pour le film sur la bande jaune",
     "reponses": [{"texte": "Oui, le même film", "matiere": FILM}, {"texte": "Non, une autre matière", "matiere": "film_vert"}],
     "vues": [vue(19, "devant les lacets", vue="mediane"), vue(19, "ses reflets", vue="ecart"), vue(28, "de côté", vue="mediane")]},
    {"nom": "rayures_blanches", "titre": "rayures blanches du film", "pieces": ["rayures"], "statut": "incertain", "matiere": None, "ordre": 7,
     "question": "Les rayures blanches du film sont-elles une matière à part, ou seulement de la couleur ?",
     "raison": "Elles sont posées sur le film, à peine en relief, et brillent bien plus que lui. D'après la règle, un motif imprimé n'est que de la "
               "couleur, sauf s'il change le reflet. Ici il le change. Une encre, le film pressé plus lisse, ou le même plastique blanc que "
               "le crochet et le renfort.",
     "indices": "ce que le plein reflet ajoute : @S:rayures@ sur les rayures, @S:film@ sur le film entre elles, @S:crochet@ sur le crochet",
     "reponses": [{"texte": "De la couleur : le film dessous", "matiere": FILM}, R_ENCRE,
                  {"texte": "Le plastique blanc du crochet et de la coque", "matiere": COQUE}],
     "vues": [vue(0, "leurs reflets", vue="ecart", cadre=(300, 360, 640, 500)), vue(0, "sans les reflets", vue="mediane", cadre=(300, 360, 640, 500)),
              vue(38, "l'autre flanc", vue="ecart", cadre=(520, 340, 940, 500))]},
    {"nom": "logos_du_flanc", "titre": "logo vert du flanc", "pieces": ["logo_flanc"], "statut": "incertain", "matiere": None,
     "ordre": 8,
     "question": "L'encre verte du logo du flanc est-elle une matière à part, ou seulement de la couleur ?",
     "raison": "Elle brille bien plus que le plastique dessous et dépasse d'un vingtième de millimètre. Un motif imprimé n'est que de la couleur, sauf "
               "s'il change le reflet. Ici il le change.",
     "indices": "ce que le plein reflet ajoute : @S:logo_flanc@ sur le logo, @S:film@ sur le film. Épaisseur : @H:film/logo_flanc@",
     "reponses": [{"texte": "De la couleur : le film dessous", "matiere": FILM}, R_ENCRE],
     "vues": [vue(0, "les reflets du logo", vue="ecart", cadre=(510, 340, 670, 460)),
              vue(0, "sans les reflets", vue="mediane", cadre=(510, 340, 670, 460)), vue(80, "sous un autre angle", vue="ecart")]},
    {"nom": "logo_du_renfort", "titre": "petit logo vert du renfort", "pieces": ["logo_renfort"], "statut": "incertain", "matiere": None, "ordre": 9,
     "question": "Le petit logo vert, sur le renfort du premier œillet, est-il une matière à part, ou seulement de la couleur ?",
     "raison": "Sans doute la même encre que sur le flanc, posée ici sur le plastique blanc du renfort. La réponse devrait être la même que pour le logo "
               "du flanc.",
     "indices": "ce que le plein reflet ajoute : @S:logo_renfort@ sur le logo, @S:renfort@ sur le renfort",
     "reponses": [{"texte": "De la couleur : le renfort dessous", "matiere": COQUE}, R_ENCRE],
     "vues": [vue(0, "de près", vue="mediane", cadre=(800, 470, 910, 550)), vue(0, "ses reflets", vue="ecart", cadre=(800, 470, 910, 550))]},
    {"nom": "logo_de_la_languette", "pieces": ["logo_languette"], "statut": "incertain", "matiere": None, "ordre": 11,
     "question": "L'encre verte du logo de la languette est-elle une matière à part, ou seulement de la couleur ?",
     "raison": "Sans doute la même encre que sur le flanc, posée ici sur le daim très mat de la languette. Si c'est de la couleur, le logo prend la "
               "matière que vous avez donnée à ce daim, à la question précédente.",
     "indices": "ce que le plein reflet ajoute : @S:logo_languette@ sur le logo, @S:daim_languette@ sur le daim autour",
     "reponses": [{"texte": "De la couleur, sur le même daim que le talon", "matiere": DAIM},
                  {"texte": "De la couleur, sur une autre microfibre", "matiere": MICROFIBRE}, R_ENCRE],
     "vues": [vue(19, "ses reflets", vue="ecart", cadre=(400, 110, 560, 240)), vue(19, "sans les reflets", vue="mediane", cadre=(400, 110, 560, 240))]},
    {"nom": "logo_de_la_semelle", "titre": "logo jaune de la semelle intérieure", "pieces": ["logo_semelle"], "statut": "incertain", "matiere": None,
     "ordre": 12,
     "question": "Le logo jaune, au fond de la chaussure, est-il une matière à part, ou seulement de la couleur ?",
     "raison": "L'encre jaune est fine : on voit encore la trame du tissu noir à travers. Peu de lampes éclairent le fond de la chaussure, donc son "
               "reflet est mal connu. Même question que pour les autres logos.",
     "indices": "relief dans un rayon de 1 mm : @G:logo_semelle@ µm sur le logo, @G:semelle_int@ µm sur le tissu",
     "reponses": [{"texte": "De la couleur : le tissu dessous", "matiere": SEMELLE}, R_ENCRE],
     "vues": [vue(68, "au fond de la chaussure", vue="maximum", cadre=(230, 670, 400, 810)), vue(60, "un autre angle", vue="maximum")]},
    {"nom": "coque_et_pieces_blanches", "titre": "coque du talon, crochet et renfort", "pieces": ["coque", "crochet", "renfort"], "matiere": COQUE,
     "ordre": 4,
     "question": "Ce plastique blanc et rigide (coque du talon, crochet en V, renfort du premier œillet) est-il une autre matière que le film du flanc ?",
     "raison": "Les trois pièces sont une seule matière : c'est la décision de xelema, le 2026-12-26. Les mesures ne le prouvent "
               "pas, sans le contredire : le crochet et le renfort ont un reflet plus large que la coque, mais ce sont de petites pièces bombées, ce qui "
               "étale un reflet. Reste à dire si le film translucide du flanc en est aussi. Il est plus terne.",
     "indices": "ce que le plein reflet ajoute : @S:coque@ sur la coque, @S:crochet@ sur le crochet, @S:renfort@ sur le renfort, @S:film@ sur le film. Le "
                "crochet et le renfort dépassent le film de @H:film/crochet@ et @H:film/renfort@",
     "reponses": [{"texte": "Oui, un plastique à part", "matiere": COQUE}, {"texte": "Non, le même que le film", "matiere": FILM}],
     "vues": [vue(62, "la coque, ses reflets", vue="ecart"), vue(0, "les trois pièces et le film", vue="mediane"),
              vue(38, "le renfort : le translucide se voit dans les manques du blanc", vue="mediane", cadre=(420, 305, 520, 395))]},
    {"nom": "translucide_sans_blanc", "titre": "plastique translucide, là où le blanc s'arrête", "pieces": ["translucide_nu"], "statut": "incertain",
     "matiere": None, "ordre": 5,
     "question": "Côté intérieur, le bras du haut du crochet est translucide, sans blanc. De quel plastique est-il fait ?",
     "raison": "Il a la même forme en relief que de l'autre côté, moulée d'un seul tenant avec le bras blanc. Mais il brille bien plus que le blanc, et bien "
               "plus que le film autour. Le même plastique se voit dans les petits manques du blanc, le long du crochet et sur le renfort.",
     "indices": "ce que le plein reflet ajoute : @S:translucide_nu@ ici, @S:film@ sur le film, @S:crochet@ sur le crochet blanc",
     "reponses": [{"texte": "Le plastique du crochet, sans son blanc", "matiere": COQUE}, {"texte": "Le film du flanc", "matiere": FILM},
                  {"texte": "Un plastique translucide à part", "matiere": "plastique_translucide"}],
     "vues": [vue(38, "ses reflets, à droite du blanc", vue="ecart", cadre=(790, 310, 950, 410)),
              vue(38, "sans les reflets", vue="mediane", cadre=(790, 310, 950, 410)),
              vue(0, "le même bras, blanc, de l'autre côté", vue="mediane", cadre=(380, 270, 540, 370))]},
    {"nom": "lettres_nano", "titre": "lettres NANO de la coque", "pieces": ["lettres_nano"], "statut": "incertain", "matiere": COQUE, "ordre": 13,
     "question": "La peinture noire des lettres NANO est-elle une matière à part, ou seulement de la couleur ?",
     "raison": "Une peinture au fond de lettres moulées dans la coque. Elle est usée par endroits et montre le blanc de la coque. Trop fine pour "
               "mesurer son reflet.",
     "reponses": [{"texte": "De la couleur : la coque dessous", "matiere": COQUE}, {"texte": "Une peinture, matière à part", "matiere": "peinture_noire"}],
     "vues": [vue(62, "de près", vue="mediane", cadre=(690, 540, 820, 760)), vue(62, "les reflets", vue="ecart", cadre=(690, 540, 820, 760))]},
    {"nom": "semelle_blanche", "pieces": ["mousse"], "matiere": MOUSSE,
     "raison": "La mousse blanche, à l'avant et au talon : blanc un peu rosé, petits plis, reflet faible et large. La même mesure aux deux endroits. "
               "La chaussure contient une seconde mousse, en billes, sous le talon : on n'en voit aucune en surface."},
    {"nom": "semelle_verte", "pieces": ["gomme_verte"], "matiere": GOMME,
     "raison": "Le caoutchouc de la semelle, avec des points clairs dans la masse, qui remonte sur la pointe et sous la voûte."},
    {"nom": "gommes_jaunes", "titre": "petits blocs jaunes de la semelle", "pieces": ["gomme_jaune"], "statut": "incertain", "matiere": GOMME, "ordre": 14,
     "question": "Les petits blocs jaunes de la semelle sont-ils le même caoutchouc que le vert ?",
     "raison": "Encastrés dans la semelle verte, au même niveau, un sous la pointe et un sous la coque. Celui du talon porte un point clair, comme "
               "ceux du vert. On n'en voit pas sur celui de la pointe. On ne les voit que de biais, presque sans mesure de reflet. Les trois "
               "annotateurs répondent oui, sans conviction.",
     "reponses": [{"texte": "Oui, le même caoutchouc", "matiere": GOMME}, {"texte": "Non, une autre matière", "matiere": "plastique_jaune"}],
     "vues": [vue(62, "sous la coque", vue="mediane", cadre=(740, 730, 840, 800)), vue(17, "sous la pointe", vue="mediane")]},
    {"nom": "films_noirs", "titre": "bandes et logos noirs", "pieces": ["noir_flanc", "noir_talon"], "matiere": NOIR,
     "raison": "Un film noir satiné : les grands logos des flancs et la virgule du talon. Même courbe de reflet et même grain vu de près, sur trois "
               "supports différents. Les grosses côtes du panneau jaune se sentent encore sous le film."},
    {"nom": "daim", "titre": "daim du talon et des œillets", "pieces": ["daim_oeillet", "daim_talon"], "matiere": DAIM,
     "raison": "Une microfibre duveteuse, sans aucun fil visible : l'arrière du talon et le tour des œillets du haut. Le trait bleu et les salissures "
               "ne changent pas la matière."},
    {"nom": "daim_de_la_languette", "pieces": ["daim_languette"], "statut": "incertain", "matiere": DAIM, "ordre": 10,
     "question": "Le milieu de la languette et ses passants de lacet sont-ils le même daim que le talon ?",
     "raison": "Pour : le même blanc, le même relief duveteux sans fil, et l'avis des trois annotateurs. Contre : il brille trois à quatre fois moins "
               "en moyenne, avec de grands écarts d'un endroit à l'autre. De l'usure, la courbure, ou une autre microfibre.",
     "indices": "ce que le plein reflet ajoute : @S:daim_languette@ sur la languette, @S:daim_oeillet@ aux œillets, @S:daim_talon@ au talon. Relief : "
                "@G:daim_languette@, @G:daim_oeillet@ et @G:daim_talon@ µm",
     "reponses": [{"texte": "Oui, le même daim", "matiere": DAIM}, {"texte": "Non, une autre microfibre", "matiere": MICROFIBRE}],
     "vues": [vue(19, "la languette, ses reflets", vue="ecart"), vue(62, "le talon, ses reflets", vue="ecart", cadre=(500, 300, 780, 560)),
              vue(19, "la languette, sans reflets", vue="mediane")]},
    {"nom": "bandes_vertes", "titre": "bandes vertes sous les lacets", "pieces": ["bande_verte"], "statut": "incertain", "matiere": None, "ordre": 15,
     "question": "La bande vert vif, sous les lacets, est-elle un ruban, ou du daim teint en vert ?",
     "raison": "Elle dépasse du film, des deux côtés du laçage. Son relief est irrégulier, comme celui du daim, et sans fil visible. Elle est "
               "aussi mate que le daim de la languette, et bien plus que celui des œillets. Les trois annotateurs y ont vu un ruban. Le vert voilé "
               "juste à côté est la même bande sous le film.",
     "indices": "ce que le plein reflet ajoute : @S:bande_verte@ ici, @S:daim_languette@ sur le daim de la languette, @S:daim_oeillet@ sur celui des "
                "œillets. Relief : @G:bande_verte@, @G:daim_languette@ et @G:daim_oeillet@ µm",
     "reponses": [{"texte": "Un ruban textile à part", "matiere": "ruban_vert"}, {"texte": "Le même daim que les œillets, teint en vert", "matiere": DAIM},
                  {"texte": "La microfibre mate de la languette, en vert", "matiere": MICROFIBRE}],
     "vues": [vue(38, "de près", vue="mediane", cadre=(500, 250, 700, 350)), vue(28, "à côté du daim blanc", vue="mediane", cadre=(600, 330, 860, 460)),
              vue(19, "de dessus", vue="mediane")]},
    {"nom": "bords_creme", "titre": "bords crème sous les lacets", "pieces": ["bord_creme"], "statut": "incertain", "matiere": None, "ordre": 16,
     "question": "Le petit bord crème, dans le prolongement de la bande verte, est-il le plastique du film ?",
     "raison": "Lisse et translucide, il dépasse lui aussi du film. Sa tranche est verte : il recouvre sans doute la bande verte, qui est grenue. "
               "Une couche inférieure du même plastique, ou une autre couche lisse.",
     "reponses": [{"texte": "Oui, le même plastique", "matiere": FILM}, {"texte": "Non, une autre couche", "matiere": "sous_couche"}],
     "vues": [vue(38, "à gauche du vert", vue="mediane", cadre=(390, 260, 560, 350)), vue(28, "de près", vue="mediane", cadre=(470, 430, 620, 530))]},
    {"nom": "maille_de_la_languette", "pieces": ["maille_languette"], "matiere": AJOUREE,
     "raison": "Une grosse maille percée de trous noirs, avec quelques fils jaunes : les côtés de la languette et ce qu'on voit entre les lacets. Une "
               "pièce à part, au relief plus fort que celui de la pointe (@G:maille_languette@ µm contre @G:tige_blanche@)."},
    {"nom": "lacets", "pieces": ["lacets"], "matiere": LACET, "raison": "Une tresse plate et serrée, avec un reflet large et franc (@S:lacets@)."},
    {"nom": "doublure_du_col", "pieces": ["col"], "matiere": DOUBLURE,
     "raison": "La maille noire et rembourrée qui entoure la cheville : des creux réguliers en nid d'abeille, presque aucun reflet."},
    {"nom": "doublure_de_la_languette", "titre": "dos jaune de la languette", "pieces": ["doublure_languette"], "matiere": DOUBLURE, "ordre": 17,
     "question": "Le dos jaune de la languette est-il la même maille que le col noir, dans une autre couleur ?",
     "raison": "Les mêmes creux en nid d'abeille, au même pas, un peu plus d'un millimètre, et presque aucun reflet des deux côtés. Le pas seul ne "
               "prouve rien : la semelle intérieure, en damier, a presque le même. Les trois annotateurs répondent oui.",
     "indices": "relief dans un rayon de 1 mm : @G:doublure_languette@ µm ici, @G:col@ µm au col",
     "reponses": [{"texte": "Oui, la même maille", "matiere": DOUBLURE}, {"texte": "Non, une autre maille", "matiere": "maille_jaune"}],
     "vues": [vue(62, "la maille jaune, de près", vue="mediane", cadre=(340, 30, 460, 180)),
              vue(62, "la maille noire du col, éclaircie", vue="maximum", cadre=(520, 230, 640, 330)),
              vue(62, "les deux ensemble", vue="mediane", cadre=(150, 20, 640, 340))]},
    {"nom": "semelle_interieure", "pieces": ["semelle_int"], "matiere": SEMELLE,
     "raison": "Le tissu noir du fond, en damier serré, là où le col a des creux en quinconce. Le relief a presque la même hauteur "
               "(@G:semelle_int@ et @G:col@ µm) : c'est le motif qui change. Une couture claire les sépare."},
    {"nom": "etiquette_blanche", "titre": "étiquette du dos de la languette", "pieces": ["etiquette_blanche"], "matiere": RUBAN,
     "raison": "Un ruban lisse à texte vert, imprimé ou tissé. Son plein reflet n'est presque jamais vu."},
    {"nom": "etiquette_noire", "titre": "étiquette noire NANO.X4", "pieces": ["etiquette_noire"], "statut": "incertain", "matiere": None, "ordre": 18,
     "question": "La bande noire NANO.X4, en haut du dos de la languette, est-elle le même ruban que l'étiquette blanche juste dessous ?",
     "raison": "Elle est plus grenue que la partie blanche. Mais les deux ont les mêmes bords et le même niveau, sans marche entre elles : peut-être une "
               "seule étiquette, tissée en deux couleurs. Les trois annotateurs les séparent.",
     "indices": "relief dans un rayon de 1 mm : @G:etiquette_noire@ µm, contre @G:etiquette_blanche@ sur l'étiquette blanche. Elle dépasse le daim de la "
                "languette de @H:daim_languette/etiquette_noire@",
     "reponses": [{"texte": "Oui, le même ruban", "matiere": RUBAN}, {"texte": "Non, une autre étiquette", "matiere": "etiquette_tissee"}],
     "vues": [vue(62, "de face", vue="mediane", cadre=(190, 20, 380, 130)), vue(56, "de côté", vue="mediane")]},
    {"nom": "etiquette_de_taille", "titre": "étiquette de taille, dans la chaussure", "pieces": ["etiquette_taille"], "statut": "incertain",
     "matiere": None, "ordre": 19,
     "question": "L'étiquette de taille, à l'intérieur, est-elle le même ruban que l'étiquette de la languette ?",
     "raison": "Claire, lisse et imprimée. Aucune lampe ne donne son reflet. Le même ruban, ou un film collé.",
     "reponses": [{"texte": "Oui, le même ruban", "matiere": RUBAN}, {"texte": "Non, un film imprimé et collé", "matiere": "film_imprime"}],
     "vues": [vue(78, "à l'intérieur", vue="maximum"), vue(80, "un angle voisin", vue="maximum")]},
    {"nom": "recoins_mal_vus", "pieces": ["recoins"], "statut": "incertain", "matiere": None, "ordre": 20,
     "raison": "Surfaces que les photos ne montrent pas ou presque pas : dessous de la semelle, creux noirs sous les lacets, bords que personne n'a pu "
               "dessiner. Rien à voir, donc rien à décider : laisser incertain.",
     "reponses": [], "vues": [vue(17, "le dessous de la semelle, à l'avant", vue="mediane")]},
]
PIECES_DE = {z["nom"]: z.pop("pieces") for z in ZONES}
NUMERO = proposition.numeroter(ZONES)
VARIANTES = [
    {"nom": "talon_et_pointe", "fixee_le": DATE, "matieres": {TALON: TIGE},
     "description": "Le tissu du talon et celui de la pointe ne font qu'un, tissé autrement : l'endroit où ils se rejoignent est caché."},
    {"nom": "tissus_reunis", "fixee_le": DATE,
     "matieres": dict.fromkeys((TIGE, TALON, BANDE, AJOUREE, DOUBLURE, SEMELLE, LACET, "tissu_jaune", "maille_jaune"), "tissu"),
     "description": "Tout ce qui est tricoté ou tissé, lacets compris, ne fait qu'une matière. La bande jaune y est comptée comme un tissu, ce qui est "
                    "supposé. Le daim, sans fil, et les étiquettes restent à part. C'est l'autre lecture possible de la consigne sur les tissus."},
    {"nom": "plastiques_reunis", "fixee_le": DATE, "matieres": dict.fromkeys((FILM, COQUE), "plastique"),
     "description": "Le film et le plastique blanc de la coque, du crochet et du renfort ne font qu'un : les images ne l'excluent pas."},
]
MATERIAUX = [
    {"nom": TIGE, "couleur": [250, 120, 110], "description": "tissu tricoté de l'avant et des panneaux jaunes (Flexweave d'après Reebok)"},
    {"nom": TALON, "couleur": [70, 200, 235], "description": "tissu à petite maille du talon"},
    {"nom": BANDE, "couleur": [200, 215, 0], "description": "bande jaune vif à fines stries, sans reflet"},
    {"nom": FILM, "couleur": [120, 230, 90], "description": "film translucide des flancs et bande vert pâle"},
    {"nom": COQUE, "couleur": [225, 60, 220], "description": "plastique blanc et rigide : coque du talon (TPU d'après Reebok), crochet et renfort"},
    {"nom": MOUSSE, "couleur": [120, 160, 255], "description": "mousse blanche de la semelle"},
    {"nom": GOMME, "couleur": [190, 30, 50], "description": "caoutchouc vert de la semelle, à points clairs"},
    {"nom": NOIR, "couleur": [130, 60, 230], "description": "film noir satiné des bandes et des logos"},
    {"nom": DAIM, "couleur": [240, 170, 60], "description": "microfibre duveteuse, imitation de daim"},
    {"nom": AJOUREE, "couleur": [170, 95, 60], "description": "grosse maille ajourée de la languette"},
    {"nom": DOUBLURE, "couleur": [30, 160, 110], "description": "maille rembourrée à creux réguliers, noire au col, jaune à la languette"},
    {"nom": SEMELLE, "couleur": [240, 235, 120], "description": "tissu de la semelle intérieure"},
    {"nom": LACET, "couleur": [40, 120, 170], "description": "tresse des lacets"},
    {"nom": RUBAN, "couleur": [90, 80, 200], "description": "ruban lisse de l'étiquette"},
]


# (zone, pose, colonne, ligne) de chaque point dans la photo recadrée de cette pose, puis réponse, confiance et raison.
PAIRES = [
    (("pointe", 0, 840, 548), ("panneaux_jaunes", 0, 788, 517), "meme", "sure", "Le blanc de la pointe et le jaune du flanc : la même maille change de couleur, sans couture."),
    (("pointe", 5, 600, 683), ("pointe", 5, 992, 580), "meme", "sure", "Grille de petits points et côtes fines : le tissage change, pas le tissu."),
    (("tissu_du_talon", 0, 131, 337), ("tissu_du_talon", 62, 540, 450), "meme", "sure", "Les deux côtés du talon."),
    (("tissu_du_talon", 0, 131, 337), ("pointe", 0, 1100, 560), "differente", "moyenne", "Deux tissus blancs : petite maille plate au talon, grosse maille en relief à la pointe."),
    (("bande_jaune", 0, 160, 392), ("tissu_du_talon", 0, 131, 337), "differente", "moyenne", "La bande jaune est posée sur le tissu du talon."),
    (("bande_jaune", 0, 160, 392), ("bande_jaune", 0, 438, 338), "meme", "sure", "Les deux morceaux de bande jaune, de part et d'autre du film noir."),
    (("bande_jaune", 0, 438, 338), ("panneaux_jaunes", 0, 788, 517), "differente", "sure", "Deux jaunes : bande plate et mate, tissu à grosses mailles."),
    (("bande_jaune", 62, 560, 610), ("doublure_de_la_languette", 62, 400, 110), "differente", "moyenne", "Le même jaune vif, mais de fines stries d'un côté et des creux en nid d'abeille de l'autre."),
    (("film_du_flanc", 0, 575, 365), ("film_du_flanc", 0, 690, 405), "meme", "sure", "Partie jaune et partie crème du même film : la couleur est dessous."),
    (("film_du_flanc", 0, 575, 365), ("bande_jaune", 0, 160, 392), "differente", "sure", "Jaune sous un film satiné, et bande jaune mate."),
    (("film_du_flanc", 0, 690, 405), ("coque_et_pieces_blanches", 0, 830, 505), "differente", "moyenne", "Le film translucide et le renfort blanc : le renfort brille plus."),
    (("coque_et_pieces_blanches", 0, 504, 327), ("coque_et_pieces_blanches", 0, 830, 505), "meme", "sure", "Le crochet et le renfort du premier œillet : même blanc en relief, même reflet large."),
    (("translucide_sans_blanc", 38, 884, 348), ("coque_et_pieces_blanches", 38, 822, 372), "ne_sait_pas", "sure", "Les deux bras du même crochet, moulés d'un seul tenant, mais l'un est blanc et satiné, l'autre translucide et brillant."),
    (("translucide_sans_blanc", 38, 884, 348), ("film_du_flanc", 38, 557, 335), "ne_sait_pas", "sure", "Le bras translucide du crochet et le film : deux plastiques translucides, mais le bras brille bien plus."),
    (("bande_vert_pale", 19, 320, 685), ("film_du_flanc", 0, 690, 405), "meme", "moyenne", "Deux films lisses et translucides. Le vert dépasse un peu plus (@H:tige_blanche/vert_pale@ contre @H:bande_jaune/film@)."),
    (("bande_vert_pale", 19, 320, 685), ("pointe", 19, 330, 735), "differente", "sure", "Le film vert pâle et le tissu qu'il recouvre."),
    (("coque_et_pieces_blanches", 0, 199, 438), ("coque_et_pieces_blanches", 0, 504, 327), "meme", "sure", "Coque et crochet : un seul plastique blanc, d'après xelema."),
    (("coque_et_pieces_blanches", 0, 199, 438), ("semelle_blanche", 0, 110, 520), "differente", "sure", "Deux blancs lisses : plastique satiné et mousse rosée."),
    (("coque_et_pieces_blanches", 62, 700, 560), ("semelle_blanche", 62, 600, 700), "differente", "sure", "Coque et mousse, côte à côte à l'arrière."),
    (("semelle_blanche", 0, 110, 520), ("semelle_blanche", 0, 900, 720), "meme", "moyenne", "Mousse du talon et mousse de l'avant : même aspect et même mesure, mais deux morceaux séparés à l'œil."),
    (("semelle_blanche", 0, 900, 720), ("pointe", 0, 900, 640), "differente", "sure", "Mousse et tissu, deux blancs voisins."),
    (("semelle_verte", 13, 179, 519), ("semelle_verte", 13, 1090, 749), "meme", "sure", "Le caoutchouc sous la voûte et sur la pointe."),
    (("gommes_jaunes", 73, 53, 787), ("semelle_verte", 73, 530, 732), "ne_sait_pas", "sure", "Bloc jaune et semelle verte : même place, un point clair sur le bloc, mais aucune mesure de reflet."),
    (("semelle_verte", 0, 400, 640), ("bande_vert_pale", 19, 320, 685), "differente", "sure", "Deux verts : caoutchouc et film."),
    (("films_noirs", 0, 271, 332), ("films_noirs", 0, 620, 510), "meme", "sure", "La bande noire du talon et les logos noirs du flanc : même film sur deux tissus."),
    (("films_noirs", 0, 271, 332), ("doublure_du_col", 62, 560, 285), "differente", "sure", "Deux noirs : film satiné et maille mate."),
    (("films_noirs", 0, 620, 510), ("panneaux_jaunes", 0, 788, 517), "differente", "sure", "Le film noir et le tissu jaune qu'il recouvre."),
    (("daim", 73, 628, 337), ("daim", 73, 195, 416), "meme", "sure", "Le daim des œillets et celui du talon."),
    (("daim", 62, 600, 380), ("daim_de_la_languette", 19, 430, 200), "ne_sait_pas", "sure", "Le même relief duveteux au talon et sur la languette, mais nettement plus mat ici."),
    (("daim", 0, 566, 297), ("tissu_du_talon", 0, 131, 337), "differente", "sure", "Deux textiles blancs : duvet sans fil et maille régulière."),
    (("daim", 0, 566, 297), ("film_du_flanc", 0, 690, 405), "differente", "sure", "Le daim et le film, deux tons crème."),
    (("daim_de_la_languette", 19, 430, 200), ("maille_de_la_languette", 0, 570, 130), "differente", "sure", "Le milieu et le côté de la languette."),
    (("pointe", 0, 1100, 560), ("maille_de_la_languette", 0, 570, 130), "differente", "moyenne", "Deux tricots blancs : celui de la pointe, et une grosse maille percée de trous."),
    (("bandes_vertes", 25, 349, 532), ("daim", 25, 368, 461), "ne_sait_pas", "sure", "Bande verte et daim blanc : même relief sans fil, mais la bande ne brille pas."),
    (("bandes_vertes", 38, 560, 285), ("bande_vert_pale", 19, 320, 685), "differente", "sure", "Deux verts : une bande mate et grenue, un film lisse et translucide."),
    (("lacets", 13, 611, 447), ("lacets", 13, 645, 288), "meme", "sure", "Deux brins du même lacet."),
    (("lacets", 0, 600, 235), ("maille_de_la_languette", 0, 570, 130), "differente", "sure", "La tresse serrée et la maille ajourée."),
    (("lacets", 19, 330, 630), ("daim_de_la_languette", 19, 430, 200), "differente", "sure", "Le lacet et le daim, deux blancs."),
    (("doublure_du_col", 62, 560, 285), ("doublure_de_la_languette", 62, 400, 110), "meme", "moyenne", "La maille à creux en nid d'abeille, noire au col et jaune à la languette."),
    (("doublure_du_col", 66, 560, 545), ("semelle_interieure", 66, 480, 520), "differente", "sure", "Deux tissus noirs : creux en quinconce et damier serré."),
    (("etiquette_blanche", 62, 325, 112), ("daim_de_la_languette", 19, 430, 200), "differente", "sure", "Le ruban lisse et le daim, deux blancs."),
    (("etiquette_noire", 62, 244, 41), ("etiquette_blanche", 62, 325, 112), "ne_sait_pas", "sure", "Étiquette noire grenue et étiquette blanche lisse : un ruban ou deux."),
    (("etiquette_noire", 62, 244, 41), ("daim_de_la_languette", 19, 430, 200), "differente", "moyenne", "L'étiquette noire est posée sur le daim de la languette, dont elle dépasse."),
    (("etiquette_de_taille", 78, 343, 412), ("etiquette_blanche", 62, 325, 112), "ne_sait_pas", "sure", "Deux étiquettes lisses. Aucune des deux n'a une vraie mesure de son reflet."),
    (("logos_du_flanc", 0, 626, 431), ("logo_de_la_languette", 19, 442, 189), "ne_sait_pas", "sure", "Le même vert brillant sur du plastique et sur du daim : la même encre, ou deux couleurs sans matière."),
    (("logos_du_flanc", 0, 626, 431), ("film_du_flanc", 0, 575, 365), "ne_sait_pas", "sure", "L'encre brillante compte-t-elle comme une matière, ou comme de la couleur ?"),
    (("rayures_blanches", 0, 546, 432), ("film_du_flanc", 0, 575, 365), "ne_sait_pas", "sure", "Les rayures brillent plus que le film qui les porte : une matière, ou de la couleur ?"),
    (("lettres_nano", 62, 757, 689), ("coque_et_pieces_blanches", 62, 700, 560), "ne_sait_pas", "sure", "La peinture noire des lettres et la coque dessous : une matière, ou de la couleur ?"),
    (("bords_creme", 38, 455, 303), ("film_du_flanc", 0, 690, 405), "ne_sait_pas", "sure", "Le petit bord crème : le même plastique, ou une autre couche."),
]
FICHE = """# Fiche d'annotation : sneakers (MARTINE)

Proposition du 2026-12-26, dossier `claude`, à relire. Une Reebok Nano X4 blanche, verte et jaune. 84 poses en d4 (un pixel de 0,24 mm), 30
lampes, et le scan à 0,05 mm. Poses et lampes sont numérotées à partir de 0. Repartie de zéro : l'ancienne annotation (18 matières) n'a pas
servi.

Deux mesures reviennent partout :

- « Le reflet » : ce que la lampe ajoute quand elle se reflète comme dans un miroir, pour un blanc parfait à 1. Mesuré sur la moitié la plus plate de
  chaque pièce. Proche de zéro ou négatif : pas de reflet.
- « Dépasse de » : hauteur de la marche entre deux pièces voisines, mesurée sur le scan. Médiane d'au plus 300 points pris le long de leur limite.

## Proposé : 14 matières

@NOTE@ % de la surface compte dans la note : @SANS_QUESTION@ % sans question, et @CONFIRMER@ % dont la limite est sûre mais dont la matière reste
à confirmer par une question. Les @INCERTAIN@ % qui restent sont incertains, hors de la note.

| Matière | Où | Ce qui le montre |
|---|---|---|
| tissu de la tige | pointe blanche et panneaux jaunes | vu : la même maille change de couleur, sans couture. Mesuré : presque aucune marche (@H:tige_blanche/tige_jaune@) |
| tissu du talon | les deux côtés du talon | vu : petite maille plate. Mesuré : relief de @G:tissu_talon@ µm, contre @G:tige_blanche@ à la pointe |
| bande jaune | bas du talon et sous le crochet | vu : fines stries, bord net. Mesuré : dépasse le tissu de @H:tissu_talon/bande_jaune@, aucun reflet |
| film plastique | flancs et bande vert pâle | vu : translucide. Mesuré : reflet faible (@S:film@), dépasse la bande jaune de @H:bande_jaune/film@. Presque aucune marche avec les panneaux jaunes et le tissu du talon (@H:tige_jaune/film@ et @H:tissu_talon/film@) |
| plastique blanc rigide | coque du talon et sa fine languette sous la mousse de l'avant, crochet, renfort du premier œillet | décidé par xelema : une seule matière. Mesuré : reflet @S:coque@ sur la coque, @S:crochet@ et @S:renfort@ sur le crochet et le renfort, où il est plus large. Cela ne prouve rien, car ces deux pièces sont petites et bombées |
| mousse | semelle blanche | vu : blanc rosé, petits plis. Mesuré : reflet faible (@S:mousse@) |
| caoutchouc | semelle verte | vu : points clairs dans la masse. Mesuré : reflet fort (@S:gomme_verte@) |
| film noir | bandes du talon, logos des flancs | vu : même grain de près. Mesuré : reflet @S:noir_talon@ et @S:noir_flanc@. Le relief diffère (@G:noir_talon@ et @G:noir_flanc@ µm), car les grosses côtes du panneau jaune se sentent à travers |
| daim synthétique | talon et œillets | vu : duvet irrégulier, aucun fil. Mesuré : reflet @S:daim_talon@ et @S:daim_oeillet@ |
| maille ajourée | côtés de la languette | vu : trous noirs. Mesuré : relief de @G:maille_languette@ µm |
| maille de doublure | col noir, dos jaune de la languette | vu : creux en nid d'abeille. Mesuré : même pas, un peu plus d'un millimètre |
| tissu de semelle | fond de la chaussure | vu : damier serré, là où le col a des creux en quinconce. Le relief a presque la même hauteur, c'est le motif qui change |
| lacets | lacets | vu : tresse plate et serrée. Mesuré : reflet @S:lacets@ |
| ruban d'étiquette | dos de la languette | vu : ruban lisse à texte vert, imprimé ou tissé. Son reflet n'est presque jamais éclairé |

## Incertain, hors de la note (@INCERTAIN@ % de la surface)

- **Plastiques :** le plastique translucide et brillant là où le blanc s'arrête (bras du crochet côté intérieur, petits manques), et les petits bords crème.
- **Encres :** rayures blanches du film, logos verts du flanc, du renfort et de la languette, logo jaune de la semelle intérieure, lettres NANO. Matière ou simple
  couleur ?
- **Textiles :** daim de la languette (en moyenne trois à quatre fois moins brillant que l'autre daim), bandes vertes, étiquette noire, étiquette de taille.
- **Blocs jaunes de la semelle :** leur place, et un point clair sur celui du talon, les rapprochent du caoutchouc vert. Rien ne le mesure.
- **Recoins (@RECOINS@ %) :** ce que les photos ne montrent pas, ou si mal que personne n'a pu le dessiner. S'y ajoute un morceau de tissu noir au fond
  du premier œillet, sans doute la doublure du col, mais on ne les voit pas se rejoindre.

Raisons, réponses possibles et vues de chacune dans `materiaux.json`.

## Supposé, à trancher

- **Un ou deux tissus blancs ?** Le film cache l'endroit où le tissu du talon rejoint celui de la pointe.
- **Bande jaune :** une matière à part, d'après ses stries et sa marche. Un tissu fin plutôt qu'un film mat, sans certitude. Rien n'exclut le tissu du
  talon ou la maille de la languette, en plus tendu.
- **Mousse blanche :** l'avant et le talon sont deux morceaux séparés à l'œil. Même aspect et même mesure, donc une seule matière.
- **Maille de la languette :** une pièce à part, d'après ses trous et son relief. Son reflet est presque celui de la pointe, il ne prouve rien.
- **Plastique blanc et film :** deux matières, car le film est translucide et plus terne. Mais le blanc est une couche posée sur un plastique
  translucide, qu'on voit dans ses manques. Reebok parle de TPU pour la coque, et ne dit rien du film.
- **Doublures noire et jaune :** même maille d'après le motif. Leur reflet est trop faible pour le prouver.
- **Le scanner exagère sans doute le grain des surfaces noires et jaune vif.** On ne l'a pas mesuré. Aucune décision entre deux couleurs ne repose
  donc sur ce seul chiffre.

## Variantes, fixées le 2026-12-26 avant toute note

1. `talon_et_pointe` : le tissu du talon et celui de la pointe ne font qu'un.
2. `tissus_reunis` : tous les tissus et les lacets ne font qu'une matière. La consigne reçue était « une seule matière pour les tissus ». Elle est lue
   ici comme la règle écrite dans `PROJET.md` : un même tissu reste une matière quand son tissage change, deux tissus différents en font deux.
   Cette variante donne l'autre lecture.
3. `plastiques_reunis` : le film et le plastique blanc ne font qu'un.

Pas de variante `finitions_separees` : aucune matière n'a ici deux finitions. Le score principal et ceux des variantes se donnent toujours ensemble.

## Pièges vérifiés

- Le jaune et le vert du flanc sont sous le film : la couleur change, pas la matière.
- Le vert voilé à côté des bandes vertes est la même bande, vue à travers le film.
- Le jaune des panneaux paraît brillant (@S:tige_jaune@), mais ce surplus est jaune lui aussi. Ce n'est pas un reflet.
- Traces sombres sur les renforts et le talon, trait bleu sur le daim, plis de la pointe : des états, pas des matières.

## Comment

- Trois annotateurs neufs (des agents, pas des personnes) ont dessiné toutes les pièces séparément, dans 9 ou 10 poses, sans voir ni l'ancienne
  annotation ni le travail des autres. Deux dessins pris au hasard coïncident sur 93 % de ce qu'ils couvrent tous les deux, et les trois ensemble
  sur 90 %. Ces dessins sont dans `donnees/dessins/sneakers.json`.
- On garde le cœur des pièces où ils sont unanimes. Les limites se calent ensuite sur les ruptures de couleur et de relief
  (`donnees/contours.py`).
- Quatre relecteurs neufs, puis trois autres, ont cherché des erreurs dans les limites, les matières, les textes et le code. Leurs remarques ont été
  revues une à une sur les photos. Elles ont déplacé des limites (languette de la coque sous la mousse, dernière rangée de mailles de la pointe,
  haut du crochet, bord de la semelle intérieure, lacets à l'ombre) et rendu incertaines quatre zones dites sûres : rayures, logo de la semelle, blocs
  jaunes, daim de la languette.
- **Netteté des limites.** Chaque limite est posée au milieu de la transition de couleur vue sur les photos sans reflets, puis lissée
  (`donnees/frontieres.py`). Six autres relecteurs ont ensuite contrôlé toutes les limites et corrigé 2 % de la surface, surtout entre les lacets. Là
  où deux se contredisent, l'endroit a été tranché sur les photos ou laissé incertain. Leurs contours sont dans
  `donnees/dessins/sneakers_limites.json`.
- Le nom des pièces vient du fabricant et d'un test qui a coupé la chaussure en deux (https://runrepeat.com/reebok-nano-x4,
  https://news.reebok.com/latest-news/reebok-introduces-the-nano-x4-training-shoes/s/1fc3951e-ee04-449f-86fd-2b806b2e19df). Le modèle se lit sur
  la chaussure. Ces pages ne donnent pas la matière de chaque pièce.
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_sneakers`.

## Limites

- Dans une variante, une zone incertaine reste hors de la note.
- Les coutures, les bords coupés et les fils qui dépassent sont rattachés à la pièce voisine.
- Le fond de la chaussure n'est qu'en partie dans le scan.

## Questions principales

1. Tissu du talon et tissu de la pointe : un ou deux ?
2. Bande jaune vif : une matière à part ?
3. Film du flanc et plastique blanc de la coque, du crochet et du renfort : un ou deux plastiques ?
4. Encres, logos et rayures : une matière quand elles brillent, ou toujours de la couleur ?
5. « Une seule matière pour les tissus » : la lecture principale, ou la variante `tissus_reunis` ?
"""


def limites(surface, piece):
    """Recale et lisse toutes les limites, en deux passes, avec entre les deux les corrections des relecteurs. Rend la pièce de chaque cellule,
    les grains de surface qui bordent les limites et la pièce de chacun."""
    from scipy.spatial import cKDTree

    corrections, memoire = json.loads(files("donnees").joinpath("dessins/sneakers_limites.json").read_text(encoding="utf-8")), {}
    # Les vraies rayures s'arrêtent avant le crochet : celles qui le touchent sont son bord clair.
    raie, crochet = np.flatnonzero(piece == P["rayures"]), piece == P["crochet"]
    proche = np.isfinite(cKDTree(surface.position[crochet]).query(surface.position[raie], distance_upper_bound=0.8, workers=-1)[0])
    piece = piece.copy()
    piece[raie[proche]] = P["film"]
    piece = appliquer(surface, piece, corrections["preliminaires"], memoire)
    petites = np.array([0.0, *(min(ILOTS.get(x, 1.5), 1.5) for x in NOMS)])
    ancre = None
    for passe, portee in enumerate((0.6, 0.35)):
        grains, fine = frontieres.affiner(surface, piece, muettes=(P["recoins"],), portee=portee, ancre=ancre,
                                          garder=surface.dossier / f"couleurs_fines_{passe}.npz")
        fine = frontieres.nettoyer(grains, fine, petites)
        piece = frontieres.vers_cellules(surface, piece, grains, fine)
        if passe == 0:
            avant, piece = piece, reunir(surface, piece, corrections["relectures"], memoire)
            # Un contour tracé sur une photo peut déborder sur une surface cachée dans cette photo.
            debord = frontieres.trop_clair(surface, avant, piece, grains.couleur_cellules, grains.poids_cellules)
            piece[debord] = avant[debord]
            piece = appliquer(surface, piece, FENTES, memoire)
            ancre = np.where((piece != avant) & (piece != P["recoins"]), ANCRE, 0)
    return piece, grains, fine


def chiffres(surface, piece, liens):
    """Ce que citent les textes, mesuré sur les pièces : `S:` surplus du plein reflet, `G:` relief en µm, `H:dessous/dessus` marche."""
    reflectance, nombre = photometrie.mesurer(JEU, OBJET, TIER)
    fin = relief.mesurer(JEU, OBJET, TIER)
    valeurs = {}
    for nom, numero in P.items():
        ici = np.flatnonzero(piece == numero)
        if len(ici) < 50:
            continue
        valeurs[f"G:{nom}"] = proposition.nombre(1000 * np.nanmedian(fin["rugosite_1"][ici]), 0)
        # Le reflet se mesure sur la moitié la plus plate : ailleurs l'angle est faux d'un fil à l'autre.
        plat = fin["rugosite_2.5"][ici]
        plates = ici[plat <= np.nanmedian(plat)]
        pic, fond = ((np.nan_to_num(reflectance[a, plates]).mean(1) * nombre[a, plates]).sum() / max(nombre[a, plates].sum(), 1) for a in (0, 6))
        if nombre[0, plates].sum() > 200:
            valeurs[f"S:{nom}"] = proposition.nombre(pic - fond)
    for dessous, dessus in (("tige_blanche", "tige_jaune"), ("tissu_talon", "bande_jaune"), ("tige_blanche", "vert_pale"), ("bande_jaune", "film"),
                            ("tige_jaune", "film"), ("tissu_talon", "film"),
                            ("film", "crochet"), ("film", "renfort"), ("film", "logo_flanc"), ("daim_languette", "logo_languette"), ("daim_languette", "etiquette_noire"),
                            ("tissu_talon", "noir_talon"), ("tige_jaune", "noir_flanc")):
        mesure = contours.marche(surface, liens, piece, P[dessous], P[dessus])
        if mesure is not None:
            valeurs[f"H:{dessous}/{dessus}"] = f"{proposition.nombre(abs(mesure[0]) if abs(mesure[0]) < 0.005 else mesure[0])} mm"
    return valeurs


def generer(paires=True):
    surface = cellules.ouvrir(JEU, OBJET, TIER)
    piece, liens, m = decouper(surface)
    piece[proposition.jamais_vues(surface, 0.8) | np.isnan(m["fond"][:, 0])] = P["recoins"]
    vers = np.zeros(len(NOMS) + 1, np.uint8)
    for nom, morceaux in PIECES_DE.items():
        vers[[P[m] for m in morceaux]] = NUMERO[nom]
    piece, grains, fine = limites(surface, piece)
    faces = vers[frontieres.vers_faces(surface, piece, grains, fine)]
    zone = vers[piece]
    aires = np.bincount(zone, surface.aire, len(ZONES) + 1) / surface.aire.sum()
    valeurs = chiffres(surface, piece, liens)
    incertaines = [z["id"] for z in ZONES if z["statut"] == "incertain"]
    valeurs["INCERTAIN"] = proposition.nombre(100 * aires[incertaines].sum(), 0)
    valeurs["RECOINS"] = proposition.nombre(100 * aires[NUMERO["recoins_mal_vus"]], 0)
    a_confirmer = [z["id"] for z in ZONES if z["statut"] == "sur" and "question" in z]
    valeurs["CONFIRMER"] = proposition.nombre(100 * aires[a_confirmer].sum(), 0)
    valeurs["NOTE"] = str(100 - int(valeurs["INCERTAIN"]))
    valeurs["SANS_QUESTION"] = str(int(valeurs["NOTE"]) - int(valeurs["CONFIRMER"]))
    liste_zones, fiche = proposition.remplir(ZONES, valeurs), proposition.remplir(FICHE, valeurs)
    legende = {
        "materiaux": MATERIAUX, "annotateur": NOM, "date": DATE, "tier": TIER, "ignorer_dos": True, "zones": liste_zones, "variantes": VARIANTES,
        "doutes": [f"{z['nom']} : {z['raison']}" for z in liste_zones if z["statut"] == "incertain"],
        "methode": "pièces dessinées par trois agents indépendants, limites calées sur les ruptures de couleur et de relief, contrôle sur les "
                   "photos d4 et sur le relief du scan, voir fiche.md", "statut": "proposition à relire",
    }
    liste = proposition.remplir(proposition.paires(surface, zone, NUMERO, PAIRES if paires else [], NOM, dans_cadre=True), valeurs)
    base, changes = proposition.ecrire(JEU, OBJET, NOM, legende, faces, liste, fiche, limites=(grains, vers[fine]))
    return base, changes, {z["nom"]: round(100 * float(aires[z["id"]]), 2) for z in ZONES}, valeurs


if __name__ == "__main__":
    dossier, ecrits, parts, mesures = generer()
    print(dossier, "écrits :", ecrits or "rien, déjà à jour")
    for nom, part in parts.items():
        print(f"{nom:28} {part:6.2f} % de la surface")
    print(mesures)

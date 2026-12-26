"""Proposition d'annotation par zones de `sneakers` (MARTINE). Lancement : `python -m donnees.proposition_sneakers`.

Trois agents ont dessiné les pièces de la chaussure à l'aveugle (`annotation/claude/dessins.json`). Là où ils sont unanimes, on garde le cœur
de chaque pièce. Les limites se calent ensuite sur les ruptures de couleur et de relief de la surface (`contours.py`). Quelques règles de
couleur séparent ce qu'un dessin ne peut pas suivre (logos, films noirs, maille entre les lacets), et quelques retouches corrigent le
reste. Aucun réseau. Quelle pièce est faite de quelle matière est décidé ici, avec les raisons dans la légende et dans la fiche.
"""

import json

import numpy as np

from . import annotation, cellules, contours, photometrie, proposition, relief, zones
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
}
NOMS = list(PIECES)
P = {n: i + 1 for i, n in enumerate(NOMS)}
ILOTS = {"logo_flanc": 0.6, "logo_languette": 0.8, "logo_renfort": 0.4, "lettres_nano": 0.5}  # mm2, plus petite tache gardée, 3 par défaut
LOGO_FLANC = (0, 515, 338, 670, 465)  # pose et cadre du seul logo du flanc : ailleurs, le vert est vu à travers le film
# Corrections à la main : pose, contour en pixels du cadre, pièce à mettre, pièces qu'elle peut remplacer
RETOUCHES = [
    # Côté intérieur, le bras du haut du crochet est translucide : il fait partie du film, comme la bande qui le borde.
    (38, [(831, 333), (854, 325), (876, 334), (890, 340), (918, 346), (944, 349), (968, 351), (976, 360), (954, 360), (935, 364),
          (916, 366), (891, 368), (869, 366), (859, 357), (849, 349), (848, 341)], "film", ("tissu_talon", "daim_oeillet", "col")),
    (0, [(655, 289), (670, 284), (705, 283), (733, 285), (752, 291), (763, 306), (774, 304), (757, 290), (735, 281), (705, 279), (672, 279),
         (654, 284)], "film", ("tissu_talon", "daim_oeillet")),
    # Le petit bord crème et lisse qui dépasse du film, dans le prolongement des bandes vertes.
    (38, [(423, 303), (495, 286), (499, 303), (426, 319)], "bord_creme", ("film", "bande_verte")),
    (28, [(504, 493), (573, 444), (582, 465), (527, 505), (518, 512)], "bord_creme", ("film", "bande_verte")),
    (19, [(253, 527), (269, 527), (263, 555), (257, 583), (242, 585), (246, 556)], "bord_creme", ("film", "bande_verte")),
]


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


def decouper(surface):
    """Pièce de chaque cellule, et les mesures qui ont servi."""
    dessins = json.loads((annotation.dossier(JEU, OBJET, NOM) / "dessins.json").read_text(encoding="utf-8"))["dessins"]
    accord = contours.unanimes([contours.poser(surface, d, NOMS) for d in dessins.values()])
    liens = contours.voisines(surface)
    graines = contours.coeurs(surface, liens, accord, [0, *PIECES.values()])

    reflectance, nombre = photometrie.mesurer(JEU, OBJET, TIER)
    fin = relief.mesurer(JEU, OBJET, TIER)
    pres = photometrie.voisinage(surface, 0.55, 24, 0.2)
    fond, n = photometrie.lisser(reflectance, nombre, pres, 22, 50)
    large, n_large = photometrie.lisser(reflectance, nombre, pres, 10, 90)
    fond = np.where((n > 4)[:, None], fond, np.where((n_large > 4)[:, None], large, np.nan))
    log = np.log(np.maximum(fond, 3e-3))
    traits = np.column_stack([
        2 * log.mean(1), 3 * (log[:, 0] - log[:, 1]), 3 * (log[:, 2] - log[:, 1]), np.log(np.maximum(fin["rugosite_1"], 4e-3)),
        0.6 * np.log(np.maximum(fin["grain"], 1e-3)), *(1.5 * surface.normale.T)])
    piece = contours.ajuster(surface, liens, graines, traits).astype(np.uint8)

    # Ce qui se voit à la couleur : les films noirs, les logos verts et les lettres noires.
    net, n_net = photometrie.lisser(reflectance, nombre, photometrie.voisinage(surface, 0.35, 12, 0.2), 15, 90)
    clair, rouge, vu = net.mean(1), net[:, 0] / np.maximum(net[:, 1], 1e-9), n_net > 3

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
    seuils = np.array([0.0, *(ILOTS.get(x, 3.0) for x in NOMS)])
    for _ in range(2):
        piece = _rendre_ilots(surface, piece, 1.2, seuils, accord=0.1)

    # Entre les lacets : la maille de la languette est plus sombre, moins bleue, plus rugueuse, et percée de trous noirs.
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
    piece[(piece == P["lacets"]) & (part > 0.55)] = P["maille_languette"]
    piece[(piece == P["maille_languette"]) & (part < 0.2) & (cote > 3)] = P["lacets"]
    seuils[:] = 0
    seuils[[P["lacets"], P["maille_languette"]]] = 6
    for _ in range(2):
        piece = _rendre_ilots(surface, piece, 1.6, seuils)

    for k, contour, vers, depuis in RETOUCHES:
        cadre = surface.zone(k)
        ici = contours.carte(surface.obj.masque(k)[cadre], [{"zone": "x", "points": contour}], ["x"])
        ids, v, u = surface.visibles(k)
        ids = ids[ici[v, u] > 0]
        piece[ids[np.isin(piece[ids], [P[x] for x in depuis])]] = P[vers]
    return piece, liens, fond


TIGE, TALON, BANDE, FILM, COQUE = "tissu_de_la_tige", "tissu_du_talon", "bande_jaune", "film_plastique", "plastique_de_la_coque"
MOUSSE, GOMME, NOIR, DAIM = "mousse", "caoutchouc", "film_noir", "daim_synthetique"
AJOUREE, DOUBLURE, SEMELLE, LACET, RUBAN = "maille_ajouree", "maille_de_doublure", "tissu_de_semelle", "lacet", "ruban_d_etiquette"
ENCRE = "encre_verte_brillante"
# Chaque zone réunit des pièces du dessin.
ZONES = [
    {"nom": "pointe", "pieces": ["tige_blanche"], "matiere": TIGE,
     "raison": "Le tissu tricoté de l'avant. Le tissage change plusieurs fois (côtes, grille, petits points), mais c'est une seule pièce, donc une "
               "seule matière."},
    {"nom": "panneaux_jaunes", "titre": "panneaux jaunes des flancs", "pieces": ["tige_jaune"], "matiere": TIGE, "ordre": 1,
     "question": "Les panneaux jaunes sont-ils le même tissu que la pointe blanche ?",
     "raison": "Les fils jaunes se fondent dans le blanc, sans couture. Seules la couleur et la taille des mailles changent.",
     "indices": "aucune marche au passage du blanc au jaune (@H:tige_blanche/tige_jaune@). Reebok dit avoir tricoté cette aération dans la tige",
     "reponses": [{"texte": "Oui, le même tissu", "matiere": TIGE}, {"texte": "Non, un autre tissu", "matiere": "tissu_jaune"}],
     "vues": [vue(0, "le passage du jaune au blanc", vue="mediane", cadre=(740, 450, 960, 620)), vue(0, "sous une seule lampe", 9, cadre=(740, 450, 960, 620)), vue(38, "l'autre flanc", vue="mediane")]},
    {"nom": "tissu_du_talon", "pieces": ["tissu_talon"], "matiere": TALON, "ordre": 2,
     "question": "Le tissu blanc du talon est-il un autre tissu que celui de la pointe ?",
     "raison": "Une petite maille régulière, au relief presque trois fois plus faible que celui de la pointe, qui brille un peu plus. Le film cache l'endroit où les "
               "deux se rejoignent : une seule pièce dont le tissage change reste possible. Les trois annotateurs penchent pour deux tissus, sans "
               "certitude.",
     "indices": "relief dans un rayon de 1 mm : @G:tissu_talon@ µm au talon, @G:tige_blanche@ µm à la pointe",
     "reponses": [{"texte": "Oui, un autre tissu", "matiere": TALON}, {"texte": "Non, le même, tissé autrement", "matiere": TIGE}],
     "vues": [vue(62, "le tissu du talon, de près", vue="mediane", cadre=(440, 380, 640, 540)), vue(0, "la pointe, de près", vue="mediane", cadre=(860, 540, 1160, 720)), vue(0, "les deux ensemble", vue="mediane")]},
    {"nom": "bande_jaune", "titre": "bande jaune vif du talon", "pieces": ["bande_jaune"], "matiere": BANDE, "ordre": 3,
     "question": "La bande jaune vif du talon est-elle une matière à part ?",
     "raison": "Une pièce posée sur le tissu du talon : fines côtes, aucun reflet, bord net. Un tissu rapporté ou un film très mat. Elle est plus "
               "mate que tous les films de la chaussure, et n'a pas les bosses de la doublure jaune.",
     "indices": "dépasse le tissu du talon de @H:tissu_talon/bande_jaune@. Ce que le plein reflet ajoute : @S:bande_jaune@, contre @S:film@ "
                "pour le film du flanc",
     "reponses": [{"texte": "Oui, une matière à part", "matiere": BANDE}, {"texte": "Non, le tissu du talon en jaune", "matiere": TALON},
                  {"texte": "Non, le même film que le flanc", "matiere": FILM}],
     "vues": [vue(62, "de près", vue="mediane", cadre=(480, 540, 660, 660)), vue(62, "sous une seule lampe", 9, cadre=(480, 540, 660, 660)), vue(0, "l'autre côté", vue="mediane", cadre=(60, 280, 480, 440))]},
    {"nom": "film_du_flanc", "pieces": ["film"], "matiere": FILM,
     "raison": "Un film de plastique translucide collé sur le tissu, satiné. On voit au travers le jaune, le vert et la trame du dessous. Les "
               "rayures blanches imprimées dessus en font partie."},
    {"nom": "bande_vert_pale", "titre": "bande vert pâle devant les lacets", "pieces": ["vert_pale"], "matiere": FILM, "ordre": 4,
     "question": "La bande vert pâle est-elle le même film que celui du flanc ?",
     "raison": "Lisse et translucide elle aussi, avec la trame du tissu visible dessous. Une pièce séparée, à peine plus brillante.",
     "indices": "épaisseur au-dessus du tissu : @H:tige_blanche/vert_pale@. Film du flanc au-dessus de la bande jaune : @H:bande_jaune/film@",
     "reponses": [{"texte": "Oui, le même film", "matiere": FILM}, {"texte": "Non, une autre matière", "matiere": "film_vert"}],
     "vues": [vue(19, "devant les lacets", vue="mediane"), vue(19, "ses reflets", vue="ecart"), vue(28, "de côté", vue="mediane")]},
    {"nom": "pieces_blanches", "titre": "pièces blanches en relief", "pieces": ["crochet", "renfort"], "matiere": FILM,
     "finition": "blanche et moulée", "ordre": 5,
     "question": "Les pièces blanches (crochet et renfort du laçage) sont-elles le même plastique que le film ?",
     "raison": "Côté intérieur, le bras du haut du crochet n'est pas blanc : il est translucide, moulé d'un seul tenant avec le film. Sur le "
               "renfort, le blanc s'écaille et laisse voir un plastique translucide, avec le tissu jaune au travers. Le blanc n'est donc "
               "qu'une couleur sur le même plastique, plus épais.",
     "indices": "dépassent le film de @H:film/crochet@ et @H:film/renfort@",
     "reponses": [{"texte": "Oui, le même plastique, blanchi", "matiere": FILM}, {"texte": "Non, un plastique blanc à part", "matiere": "plastique_blanc"},
                  {"texte": "Le même que la coque du talon", "matiere": COQUE}],
     "vues": [vue(38, "le crochet : bras du haut translucide, bras du bas blanc", vue="mediane", cadre=(770, 315, 1000, 500)),
              vue(38, "le renfort : le blanc s'écaille", vue="mediane", cadre=(370, 300, 560, 410)),
              vue(38, "les deux bras brillent pareil", vue="ecart", cadre=(770, 315, 1000, 500))]},
    {"nom": "coque_du_talon", "pieces": ["coque"], "matiere": COQUE, "ordre": 6,
     "question": "La coque du talon est-elle un autre plastique que le film et les pièces blanches ?",
     "raison": "Une pièce rigide, injectée, très lisse, au reflet plus étroit. Le fabricant dit TPU. Les pièces blanches ont la même teinte et un "
               "reflet proche : le même plastique dans une autre épaisseur est possible. Aucun des trois annotateurs n'a pu trancher.",
     "indices": "ce que le plein reflet ajoute : @S:coque@ sur la coque, @S:renfort@ sur le renfort blanc, @S:film@ sur le film",
     "reponses": [{"texte": "Oui, un plastique à part", "matiere": COQUE}, {"texte": "Non, le même que le film", "matiere": FILM}],
     "vues": [vue(62, "la coque", vue="ecart"), vue(56, "coque, mousse et film", vue="mediane"), vue(0, "de côté", vue="mediane")]},
    {"nom": "semelle_blanche", "pieces": ["mousse"], "matiere": MOUSSE,
     "raison": "Une mousse, à l'avant et au talon : blanc un peu rosé, petits plis, reflet faible et large. Même mesure aux deux endroits."},
    {"nom": "semelle_verte", "pieces": ["gomme_verte"], "matiere": GOMME,
     "raison": "Le caoutchouc de la semelle, avec des points clairs dans la masse, qui remonte sur la pointe et sous la voûte."},
    {"nom": "gommes_jaunes", "titre": "petits blocs jaunes de la semelle", "pieces": ["gomme_jaune"], "matiere": GOMME, "ordre": 7,
     "question": "Les petits blocs jaunes de la semelle sont-ils le même caoutchouc que le vert ?",
     "raison": "Encastrés dans la semelle verte, au même niveau. On ne les voit que de biais. Les trois annotateurs répondent oui, sans mesure "
               "solide. Un vendeur décrit une semelle « en caoutchouc de deux couleurs ».",
     "reponses": [{"texte": "Oui, le même caoutchouc", "matiere": GOMME}, {"texte": "Non, une autre matière", "matiere": "plastique_jaune"}],
     "vues": [vue(62, "sous la coque", vue="mediane"), vue(17, "sous la pointe", vue="mediane")]},
    {"nom": "films_noirs", "titre": "bandes et logos noirs", "pieces": ["noir_flanc", "noir_talon"], "matiere": NOIR,
     "raison": "Un film noir satiné, posé sur trois tissus différents. Il a partout le même grain fin et la même courbe de reflet, et il efface les "
               "mailles du dessous."},
    {"nom": "daim", "titre": "daim du talon et des œillets", "pieces": ["daim_oeillet", "daim_talon"], "matiere": DAIM,
     "raison": "Une microfibre duveteuse, sans aucun fil visible. La tache bleue et les salissures ne changent pas la matière."},
    {"nom": "daim_de_la_languette", "pieces": ["daim_languette"], "matiere": DAIM, "ordre": 8,
     "question": "Le milieu de la languette et ses passants sont-ils le même daim que le talon ?",
     "raison": "Même blanc, même relief duveteux sans fil. Mais il brille nettement moins.",
     "indices": "ce que le plein reflet ajoute : @S:daim_languette@ sur la languette, @S:daim_oeillet@ aux œillets, @S:daim_talon@ au talon",
     "reponses": [{"texte": "Oui, le même daim", "matiere": DAIM}, {"texte": "Non, une autre microfibre", "matiere": "microfibre_mate"}],
     "vues": [vue(19, "la languette", vue="mediane"), vue(62, "le talon", vue="mediane"), vue(19, "les reflets", vue="ecart")]},
    {"nom": "bandes_vertes", "titre": "bandes vertes sous les lacets", "pieces": ["bande_verte"], "statut": "incertain", "matiere": DAIM, "ordre": 9,
     "raison": "Une bande vert vif dépasse du film, des deux côtés du laçage. Son relief est irrégulier, comme celui du daim, et sans fil visible. "
               "Mais elle est très mate, et les trois annotateurs y ont vu un ruban. Le vert voilé juste à côté est la même bande sous le film.",
     "reponses": [{"texte": "Le même daim, teint en vert", "matiere": DAIM}, {"texte": "Un ruban textile à part", "matiere": "ruban_vert"}],
     "vues": [vue(38, "de près", vue="mediane", cadre=(500, 250, 700, 350)), vue(28, "à côté du daim blanc", vue="mediane", cadre=(600, 330, 860, 460)), vue(19, "de dessus", vue="mediane")]},
    {"nom": "bords_creme", "titre": "bords crème sous les lacets", "pieces": ["bord_creme"], "statut": "incertain", "matiere": None, "ordre": 10,
     "raison": "Dans le prolongement des bandes vertes, vers l'avant, un petit bord crème et lisse dépasse lui aussi du film. Une couche "
               "inférieure du même plastique, ou la suite de la bande verte dans une autre couleur.",
     "reponses": [{"texte": "Le même plastique que le film", "matiere": FILM}, {"texte": "Une autre couche", "matiere": "sous_couche"}],
     "vues": [vue(38, "à gauche du vert", vue="mediane", cadre=(390, 260, 560, 350)), vue(28, "de près", vue="mediane", cadre=(470, 430, 620, 530))]},
    {"nom": "maille_de_la_languette", "pieces": ["maille_languette"], "matiere": AJOUREE,
     "raison": "Une grosse maille ajourée, avec des trous noirs et quelques fils jaunes. Une pièce à part, bien plus épaisse que les autres tissus."},
    {"nom": "doublure_du_col", "pieces": ["col"], "matiere": DOUBLURE,
     "raison": "La maille noire et rembourrée du col : des bosses régulières, presque aucun reflet."},
    {"nom": "doublure_de_la_languette", "titre": "dos jaune de la languette", "pieces": ["doublure_languette"], "matiere": DOUBLURE, "ordre": 11,
     "question": "Le dos jaune de la languette est-il la même maille que le col noir, dans une autre couleur ?",
     "raison": "Les mêmes bosses, alignées pareil, au même pas d'environ 1,1 mm. Presque aucun reflet des deux côtés. Le noir et le jaune vif "
               "rendent la comparaison des reflets difficile.",
     "indices": "relief dans un rayon de 1 mm : @G:doublure_languette@ µm ici, @G:col@ µm au col",
     "reponses": [{"texte": "Oui, la même maille", "matiere": DOUBLURE}, {"texte": "Non, une autre maille", "matiere": "maille_jaune"}],
     "vues": [vue(62, "la maille jaune, de près", vue="mediane", cadre=(340, 30, 460, 180)), vue(66, "la maille noire du col, éclaircie", vue="maximum", cadre=(480, 440, 660, 600)), vue(62, "les deux ensemble", vue="mediane", cadre=(150, 20, 640, 340))]},
    {"nom": "semelle_interieure", "pieces": ["semelle_int"], "matiere": SEMELLE,
     "raison": "Un tissu noir plat, en damier serré, avec un logo jaune imprimé. Ses fils brillent plus que ceux du col."},
    {"nom": "lacets", "pieces": ["lacets"], "matiere": LACET, "raison": "Une tresse plate et serrée, avec un reflet large et franc."},
    {"nom": "etiquette_blanche", "titre": "étiquette du dos de la languette", "pieces": ["etiquette_blanche"], "matiere": RUBAN,
     "raison": "Un ruban lisse et satiné, imprimé en vert."},
    {"nom": "etiquette_noire", "titre": "étiquette noire NANO.X4", "pieces": ["etiquette_noire"], "statut": "incertain", "matiere": None, "ordre": 12,
     "raison": "Bande noire en haut du dos de la languette, au relief grenu. Elle est au même niveau que l'étiquette blanche, sans marche. Une étiquette "
               "tissée à part, le même ruban tissé en noir, ou la languette imprimée.",
     "reponses": [{"texte": "Une étiquette tissée à part", "matiere": "etiquette_tissee"}, {"texte": "Le même ruban que l'étiquette blanche", "matiere": RUBAN},
                  {"texte": "La languette en daim, imprimée", "matiere": DAIM}],
     "vues": [vue(62, "de face", vue="mediane"), vue(56, "de côté", vue="mediane")]},
    {"nom": "etiquette_de_taille", "titre": "étiquette de taille, dans la chaussure", "pieces": ["etiquette_taille"], "statut": "incertain",
     "matiere": RUBAN, "ordre": 13,
     "raison": "Une étiquette claire et lisse, imprimée, à l'intérieur. Aucune lampe ne donne son reflet. Le même ruban que celui de la languette, "
               "ou un film collé.",
     "reponses": [{"texte": "Le même ruban que la languette", "matiere": RUBAN}, {"texte": "Un film imprimé et collé", "matiere": "film_imprime"}],
     "vues": [vue(78, "à l'intérieur", vue="maximum"), vue(80, "de l'autre côté", vue="maximum")]},
    {"nom": "logos_du_flanc", "titre": "logos verts du flanc", "pieces": ["logo_flanc", "logo_renfort"], "statut": "incertain", "matiere": ENCRE,
     "ordre": 14,
     "raison": "Une encre verte qui brille bien plus que le film et dépasse d'un vingtième de millimètre. Un motif imprimé n'est que de la couleur, "
               "sauf s'il change le reflet. Ici il le change.",
     "indices": "ce que le plein reflet ajoute : @S:logo_flanc@ sur le logo du flanc, @S:logo_languette@ sur celui de la languette, @S:film@ sur "
                "le film. Épaisseur : @H:film/logo_flanc@ et @H:daim_languette/logo_languette@",
     "reponses": [{"texte": "Une encre brillante, matière à part", "matiere": ENCRE}, {"texte": "De la couleur : le plastique dessous", "matiere": FILM}],
     "vues": [vue(0, "les reflets du logo", vue="ecart", cadre=(510, 340, 670, 460)), vue(0, "sans les reflets", vue="mediane", cadre=(510, 340, 670, 460)), vue(80, "sous un autre angle", vue="ecart")]},
    {"nom": "logo_de_la_languette", "pieces": ["logo_languette"], "statut": "incertain", "matiere": ENCRE, "ordre": 15,
     "raison": "La même encre verte et brillante que sur le flanc, posée sur le daim, qui est très mat. La réponse devrait être la même que pour le "
               "logo du flanc.",
     "reponses": [{"texte": "Une encre brillante, matière à part", "matiere": ENCRE}, {"texte": "De la couleur : le daim dessous", "matiere": DAIM}],
     "vues": [vue(19, "de face", vue="ecart"), vue(19, "sans les reflets", vue="mediane")]},
    {"nom": "lettres_nano", "titre": "lettres NANO de la coque", "pieces": ["lettres_nano"], "statut": "incertain", "matiere": COQUE, "ordre": 16,
     "raison": "Une peinture noire brillante au fond de lettres moulées dans la coque. Elle est usée par endroits et montre le blanc de la coque. Trop "
               "fine pour mesurer son reflet.",
     "reponses": [{"texte": "De la couleur : la coque dessous", "matiere": COQUE}, {"texte": "Une peinture, matière à part", "matiere": "peinture_noire"}],
     "vues": [vue(62, "de près", vue="mediane"), vue(62, "les reflets", vue="ecart")]},
    {"nom": "recoins_mal_vus", "pieces": ["recoins"], "statut": "incertain", "matiere": None, "ordre": 17,
     "raison": "Surfaces que les photos ne montrent pas ou presque pas : dessous de la semelle, fond de la chaussure, dessous des lacets. Rien à voir, "
               "donc rien à décider : laisser incertain.",
     "reponses": [{"texte": "Le caoutchouc de la semelle", "matiere": GOMME}], "vues": [vue(66, "le fond de la chaussure", vue="maximum")]},
]
PIECES_DE = {z["nom"]: z.pop("pieces") for z in ZONES}
NUMERO = proposition.numeroter(ZONES)
VARIANTES = [
    {"nom": zones.FINITIONS_SEPAREES, "fixee_le": DATE, "par_finition": True,
     "description": "Les pièces blanches moulées comptent à part du film translucide. C'est la règle du groupe pour toute finition."},
    {"nom": "tissus_reunis", "fixee_le": DATE,
     "zones": {n: "tissu" for n in ("pointe", "panneaux_jaunes", "tissu_du_talon", "bande_jaune", "maille_de_la_languette", "doublure_du_col",
                                    "doublure_de_la_languette", "semelle_interieure", "lacets")},
     "description": "Tous les tissus, lacets compris, ne font qu'une matière. C'est l'autre lecture possible de la règle des tissus."},
    {"nom": "plastiques_reunis", "fixee_le": DATE,
     "zones": {n: "plastique" for n in ("film_du_flanc", "bande_vert_pale", "pieces_blanches", "coque_du_talon")},
     "description": "Le film, les pièces blanches et la coque du talon ne font qu'un plastique : les images ne l'excluent pas."},
]
MATERIAUX = [
    {"nom": TIGE, "couleur": [250, 120, 110], "description": "tissu tricoté de l'avant et des panneaux jaunes (Flexweave d'après Reebok)"},
    {"nom": TALON, "couleur": [70, 200, 235], "description": "tissu à petite maille du talon"},
    {"nom": BANDE, "couleur": [200, 215, 0], "description": "bande jaune vif à fines côtes, sans reflet"},
    {"nom": FILM, "couleur": [120, 230, 90], "description": "film et pièces moulées de plastique, translucides ou blanchis"},
    {"nom": COQUE, "couleur": [225, 60, 220], "description": "plastique rigide de la coque du talon (TPU d'après Reebok)"},
    {"nom": MOUSSE, "couleur": [120, 160, 255], "description": "mousse blanche de la semelle"},
    {"nom": GOMME, "couleur": [190, 30, 50], "description": "caoutchouc de la semelle, vert à points clairs, et jaune"},
    {"nom": NOIR, "couleur": [130, 60, 230], "description": "film noir satiné des bandes et des logos"},
    {"nom": DAIM, "couleur": [240, 170, 60], "description": "microfibre duveteuse, imitation de daim"},
    {"nom": AJOUREE, "couleur": [170, 95, 60], "description": "grosse maille ajourée de la languette"},
    {"nom": DOUBLURE, "couleur": [30, 160, 110], "description": "maille à bosses rembourrée, noire au col, jaune à la languette"},
    {"nom": SEMELLE, "couleur": [240, 235, 120], "description": "tissu de la semelle intérieure"},
    {"nom": LACET, "couleur": [40, 120, 170], "description": "tresse des lacets"},
    {"nom": RUBAN, "couleur": [90, 80, 200], "description": "ruban lisse et satiné des étiquettes"},
]


# (zone, pose, colonne, ligne) de chaque point dans la photo recadrée de cette pose, puis réponse, confiance et raison.
PAIRES = [
    (("pointe", 0, 1100, 560), ("panneaux_jaunes", 0, 730, 500), "meme", "sure", "Le blanc de la pointe et le jaune du flanc : un seul tissu tricoté."),
    (("pointe", 19, 330, 800), ("pointe", 0, 900, 640), "meme", "sure", "Petits points et grille : le tissage change, pas le tissu."),
    (("tissu_du_talon", 0, 131, 337), ("tissu_du_talon", 62, 540, 450), "meme", "sure", "Les deux côtés du talon."),
    (("tissu_du_talon", 0, 131, 337), ("pointe", 0, 1100, 560), "differente", "moyenne", "Deux tissus blancs : petite maille plate au talon, grosse maille en relief à la pointe."),
    (("bande_jaune", 0, 160, 392), ("tissu_du_talon", 0, 131, 337), "differente", "moyenne", "La bande jaune est posée sur le tissu du talon."),
    (("bande_jaune", 0, 160, 392), ("bande_jaune", 0, 438, 338), "meme", "sure", "Les deux morceaux de bande jaune, de part et d'autre du film noir."),
    (("bande_jaune", 0, 438, 338), ("panneaux_jaunes", 0, 730, 500), "differente", "sure", "Deux jaunes : bande plate et mate, tissu à grosses mailles."),
    (("bande_jaune", 62, 560, 610), ("doublure_de_la_languette", 62, 400, 110), "differente", "sure", "Le même jaune vif, mais des côtes fines d'un côté et des bosses de l'autre."),
    (("film_du_flanc", 0, 520, 385), ("film_du_flanc", 0, 690, 440), "meme", "sure", "Partie jaune et partie crème du même film : la couleur est dessous."),
    (("film_du_flanc", 0, 520, 385), ("bande_jaune", 0, 160, 392), "differente", "sure", "Jaune sous un film satiné, et bande jaune mate."),
    (("film_du_flanc", 0, 690, 440), ("pieces_blanches", 0, 830, 505), "meme_finition_differente", "moyenne", "Le film et le renfort blanc moulé : même plastique, blanchi et plus épais."),
    (("pieces_blanches", 0, 504, 327), ("pieces_blanches", 0, 830, 505), "meme", "sure", "Le crochet et le renfort du laçage."),
    (("film_du_flanc", 38, 884, 348), ("pieces_blanches", 38, 806, 362), "meme_finition_differente", "moyenne", "Les deux bras du même crochet : l'un translucide, l'autre blanc."),
    (("bande_vert_pale", 19, 320, 685), ("film_du_flanc", 0, 690, 440), "meme", "moyenne", "Deux films translucides de même épaisseur."),
    (("bande_vert_pale", 19, 320, 685), ("pointe", 19, 330, 735), "differente", "sure", "Le film vert pâle et le tissu qu'il recouvre."),
    (("coque_du_talon", 0, 199, 438), ("pieces_blanches", 0, 504, 327), "ne_sait_pas", "sure", "Coque et crochet : deux plastiques blancs très proches, le même ou deux."),
    (("coque_du_talon", 0, 199, 438), ("semelle_blanche", 0, 110, 520), "differente", "sure", "Deux blancs lisses : plastique brillant et mousse rosée."),
    (("coque_du_talon", 62, 700, 560), ("semelle_blanche", 62, 600, 700), "differente", "sure", "Coque et mousse, côte à côte à l'arrière."),
    (("semelle_blanche", 0, 110, 520), ("semelle_blanche", 0, 900, 720), "meme", "sure", "Mousse du talon et mousse de l'avant."),
    (("semelle_blanche", 0, 900, 720), ("pointe", 0, 900, 640), "differente", "sure", "Mousse et tissu, deux blancs voisins."),
    (("semelle_verte", 0, 400, 640), ("semelle_verte", 19, 300, 950), "meme", "sure", "Le caoutchouc sous la voûte et sur la pointe."),
    (("gommes_jaunes", 62, 787, 777), ("semelle_verte", 0, 400, 640), "meme", "moyenne", "Bloc jaune et semelle verte : sans doute le même caoutchouc."),
    (("semelle_verte", 0, 400, 640), ("bande_vert_pale", 19, 320, 685), "differente", "sure", "Deux verts : caoutchouc et film."),
    (("films_noirs", 0, 271, 332), ("films_noirs", 0, 620, 510), "meme", "sure", "La bande noire du talon et les logos noirs du flanc : même film sur deux tissus."),
    (("films_noirs", 0, 271, 332), ("doublure_du_col", 62, 560, 285), "differente", "sure", "Deux noirs : film satiné et maille mate."),
    (("films_noirs", 0, 620, 510), ("panneaux_jaunes", 0, 730, 500), "differente", "sure", "Le film noir et le tissu jaune qu'il recouvre."),
    (("daim", 0, 566, 297), ("daim", 62, 600, 380), "meme", "sure", "Le daim des œillets et celui du talon."),
    (("daim", 62, 600, 380), ("daim_de_la_languette", 19, 430, 200), "meme", "moyenne", "Le même daim au talon et sur la languette, un peu plus mat ici."),
    (("daim", 0, 566, 297), ("tissu_du_talon", 0, 131, 337), "differente", "sure", "Deux textiles blancs : duvet sans fil et maille régulière."),
    (("daim", 0, 566, 297), ("film_du_flanc", 0, 690, 440), "differente", "sure", "Le daim et le film, deux tons crème."),
    (("daim_de_la_languette", 19, 430, 200), ("maille_de_la_languette", 0, 570, 130), "differente", "sure", "Le milieu et le côté de la languette."),
    (("bandes_vertes", 38, 560, 285), ("daim", 0, 566, 297), "ne_sait_pas", "sure", "Bande verte et daim blanc : même relief, mais la bande ne brille pas."),
    (("lacets", 0, 600, 235), ("lacets", 19, 330, 630), "meme", "sure", "Deux brins du même lacet."),
    (("lacets", 0, 600, 235), ("maille_de_la_languette", 0, 570, 130), "differente", "sure", "La tresse serrée et la maille ajourée."),
    (("lacets", 19, 330, 630), ("daim_de_la_languette", 19, 430, 200), "differente", "sure", "Le lacet et le daim, deux blancs."),
    (("doublure_du_col", 62, 560, 285), ("doublure_de_la_languette", 62, 400, 110), "meme", "moyenne", "La maille à bosses, noire au col et jaune à la languette."),
    (("doublure_du_col", 66, 560, 545), ("semelle_interieure", 66, 480, 520), "differente", "sure", "Deux tissus noirs : bosses rembourrées et damier plat."),
    (("etiquette_blanche", 62, 270, 130), ("daim_de_la_languette", 19, 430, 200), "differente", "sure", "Le ruban lisse et le daim, deux blancs."),
    (("etiquette_noire", 62, 250, 48), ("etiquette_blanche", 62, 270, 130), "ne_sait_pas", "sure", "Étiquette noire et étiquette blanche : un ruban ou deux."),
    (("etiquette_de_taille", 78, 350, 401), ("etiquette_blanche", 62, 270, 130), "ne_sait_pas", "sure", "Deux étiquettes lisses, l'une jamais vue dans son reflet."),
    (("logos_du_flanc", 0, 578, 401), ("logo_de_la_languette", 19, 453, 153), "meme", "moyenne", "La même encre verte, sur du plastique et sur du daim."),
    (("logos_du_flanc", 0, 578, 401), ("film_du_flanc", 0, 520, 385), "ne_sait_pas", "sure", "L'encre brillante compte-t-elle comme une matière, ou comme de la couleur ?"),
    (("bords_creme", 38, 455, 303), ("film_du_flanc", 0, 690, 440), "ne_sait_pas", "sure", "Le petit bord crème : le même plastique, ou une autre couche."),
]
FICHE = """# Fiche d'annotation : sneakers (MARTINE)

Proposition du 2026-12-26, dossier `claude`, à relire. Une Reebok Nano X4 blanche, verte et jaune. 84 poses en d4 (un pixel de 0,24 mm), 30
lampes, et le scan à 0,05 mm. Poses et lampes sont numérotées à partir de 0. Repartie de zéro : l'ancienne annotation (18 matières) n'a pas
servi.

« Ce que le plein reflet ajoute » : la lumière renvoyée comme par un miroir, en plus du reste, pour un blanc parfait à 1.

## Sûr : 14 matières

| Matière | Où | Ce qui le montre |
|---|---|---|
| tissu de la tige | pointe blanche et panneaux jaunes | fils jaunes et blancs mêlés, aucune marche entre les deux (@H:tige_blanche/tige_jaune@) |
| tissu du talon | les deux côtés du talon | petite maille plate, relief de @G:tissu_talon@ µm contre @G:tige_blanche@ à la pointe |
| bande jaune | bas du talon et sous le crochet | posée sur le tissu du talon (@H:tissu_talon/bande_jaune@), fines côtes, aucun reflet |
| film plastique | flancs, bande vert pâle, pièces blanches | translucide, environ @H:bande_jaune/film@ d'épaisseur. Le blanc s'écaille et montre le même plastique dessous |
| plastique de la coque | tour du talon | rigide, reflet étroit et fort (@S:coque@) |
| mousse | semelle blanche | blanc rosé, petits plis, reflet faible (@S:mousse@) |
| caoutchouc | semelle verte, blocs jaunes | points clairs dans la masse, reflet fort (@S:gomme_verte@) |
| film noir | bandes du talon, logos des flancs | même grain et même reflet (@S:noir_talon@ et @S:noir_flanc@) sur trois tissus |
| daim synthétique | talon, œillets, milieu de la languette | duvet irrégulier, aucun fil |
| maille ajourée | côtés de la languette | trous noirs, relief de @G:maille_languette@ µm |
| maille de doublure | col noir, dos jaune de la languette | mêmes bosses au même pas, 1,1 mm environ |
| tissu de semelle, lacets, ruban d'étiquette | | |

## Incertain, hors de la note (@INCERTAIN@ % de la surface, dont @RECOINS@ % que les photos ne montrent pas)

Bandes vertes sous les lacets (daim teint ou ruban), petits bords crème, étiquette noire, étiquette de taille, logos verts (encre brillante ou
simple couleur), lettres NANO, recoins mal vus. Raisons et vues dans `materiaux.json`.

## Supposé, à trancher

- **Un ou deux tissus blancs ?** Le film cache l'endroit où le tissu du talon rejoint celui de la pointe.
- **Coque, film et pièces blanches :** peut-être le même plastique. Le fabricant parle de TPU pour la coque.
- **Blocs jaunes de la semelle :** même caoutchouc que le vert, d'après leur place seulement.
- **Doublures noire et jaune, daims mat et brillant :** même matière d'après le relief. Les reflets ne le prouvent pas.

## Variantes, fixées le 2026-12-26 avant toute note

1. `finitions_separees` : les pièces blanches moulées comptent à part du film.
2. `tissus_reunis` : tous les tissus et les lacets ne font qu'une matière. C'est l'autre lecture de la règle « une seule matière pour les tissus ».
3. `plastiques_reunis` : film, pièces blanches et coque ne font qu'un plastique.

Le score principal et ceux des variantes se donnent toujours ensemble.

## Pièges vérifiés

- Le jaune et le vert du flanc sont sous le film : la couleur change, pas la matière.
- Le vert voilé à côté des bandes vertes est la même bande, vue à travers le film.
- Le scanner voit mal le noir et le jaune vif : leur grain mesuré est un peu exagéré. Les comparaisons de relief entre deux couleurs reposent donc sur
  les motifs visibles, pas sur ce chiffre.
- Traces sombres sur les renforts et le talon, trait bleu sur le daim, plis de la pointe : des états, pas des matières.

## Comment

- Trois annotateurs neufs (des agents, pas des personnes) ont dessiné toutes les pièces séparément, dans 9 ou 10 poses, sans voir ni l'ancienne
  annotation ni le travail des autres. Leurs pièces coïncident sur 93 % de la surface, et leurs réponses sur « même matière ou non » sont
  presque toutes les mêmes. Leurs désaccords sont les questions posées ici.
- On garde le cœur des pièces où ils sont unanimes. Les limites se calent ensuite sur les ruptures de couleur et de relief
  (`donnees/contours.py`), puis elles ont été contrôlées sur les photos.
- « Dépasse de » : hauteur de la marche au bord d'une pièce, mesurée sur le scan le long de tout son contour.
- Le nom des pièces vient du fabricant et d'un test qui a coupé la chaussure en deux (https://runrepeat.com/reebok-nano-x4,
  https://news.reebok.com/latest-news/reebok-introduces-the-nano-x4-training-shoes/s/1fc3951e-ee04-449f-86fd-2b806b2e19df). Le modèle se lit sur
  la chaussure. Ces pages ne donnent pas la matière de chaque pièce.
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_sneakers`.

## Limites

- Les coutures, les bords coupés et les fils qui dépassent sont rattachés à la pièce voisine.
- Le fond de la chaussure n'est qu'en partie dans le scan.

## Questions principales

1. Tissu du talon et tissu de la pointe : un ou deux ?
2. Bande jaune vif : une matière à part ?
3. Film, pièces blanches, coque : un, deux ou trois plastiques ?
4. « Une seule matière pour les tissus » : la lecture principale, ou la variante `tissus_reunis` ?
"""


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
                            ("film", "crochet"), ("film", "renfort"), ("film", "logo_flanc"), ("daim_languette", "logo_languette"),
                            ("tissu_talon", "noir_talon"), ("tige_jaune", "noir_flanc")):
        mesure = contours.marche(surface, liens, piece, P[dessous], P[dessus])
        if mesure is not None:
            valeurs[f"H:{dessous}/{dessus}"] = f"{proposition.nombre(abs(mesure[0]) if abs(mesure[0]) < 0.005 else mesure[0])} mm"
    return valeurs


def generer(paires=True):
    surface = cellules.ouvrir(JEU, OBJET, TIER)
    piece, liens, fond = decouper(surface)
    piece[proposition.jamais_vues(surface, 0.8) | np.isnan(fond[:, 0])] = P["recoins"]
    vers = np.zeros(len(NOMS) + 1, np.uint8)
    for nom, morceaux in PIECES_DE.items():
        vers[[P[m] for m in morceaux]] = NUMERO[nom]
    zone = vers[piece]
    aires = np.bincount(zone, surface.aire, len(ZONES) + 1) / surface.aire.sum()
    valeurs = chiffres(surface, piece, liens)
    incertaines = [z["id"] for z in ZONES if z["statut"] == "incertain"]
    valeurs["INCERTAIN"] = proposition.nombre(100 * aires[incertaines].sum(), 0)
    valeurs["RECOINS"] = proposition.nombre(100 * aires[NUMERO["recoins_mal_vus"]], 0)
    liste_zones, fiche = proposition.remplir(ZONES, valeurs), proposition.remplir(FICHE, valeurs)
    legende = {
        "materiaux": MATERIAUX, "annotateur": NOM, "date": DATE, "tier": TIER, "ignorer_dos": True, "zones": liste_zones, "variantes": VARIANTES,
        "doutes": [f"{z['nom']} : {z['raison']}" for z in liste_zones if z["statut"] == "incertain"],
        "methode": "pièces dessinées par trois agents indépendants, limites calées sur les ruptures de couleur et de relief, contrôle sur les "
                   "photos d4 et sur le relief du scan, voir fiche.md", "statut": "proposition à relire",
    }
    liste = proposition.paires(surface, zone, NUMERO, PAIRES if paires else [], NOM, dans_cadre=True)
    base, changes = proposition.ecrire(JEU, OBJET, NOM, legende, surface.vers_faces(zone), liste, fiche)
    return base, changes, {z["nom"]: round(100 * float(aires[z["id"]]), 2) for z in ZONES}, valeurs


if __name__ == "__main__":
    dossier, ecrits, parts, mesures = generer()
    print(dossier, "écrits :", ecrits or "rien, déjà à jour")
    for nom, part in parts.items():
        print(f"{nom:28} {part:6.2f} % de la surface")
    print(mesures)

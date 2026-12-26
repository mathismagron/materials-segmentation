"""Proposition d'annotation par zones de `buddha` (base de Bonn). Lancement : `python -m donnees.proposition_buddha`.

Trois matières : la dorure, la peinture rouge qu'elle recouvre, et le bois dans quelques éclats. La dorure s'écaille en taches de toutes
tailles : la limite est tracée par la couleur du fond et celle du reflet, mesurées sur les photos (`photometrie.py`), sans aucun
réseau. Là où or et rouge se mêlent plus finement que la mesure, la zone est incertaine. Les détails sont posés à la main.

Repère de l'objet, en mm : x vers la gauche quand on regarde le visage, y vers l'avant, z vers le haut, 0 en bas de la statue.
"""

import numpy as np

from . import cellules, photometrie, proposition
from .proposition import vue

JEU, OBJET, TIER, NOM = "bonn2011", "buddha", "d8", "claude"
DATE = "2026-12-26"
RAYON, RAYON_REFLET = 0.25, 0.4  # mm, voisinages sur lesquels la couleur du fond et celle du reflet sont moyennées
# Fond (32 à 50 degrés) : bleu / vert de 0,30 à 0,45 pour l'or et de 0,65 à 1 pour le rouge, presque rien entre les deux
OR_BLEU, ROUGE_BLEU = 0.50, 0.60
OR_ROUGE, ROUGE_ROUGE = 2.25, 2.50  # fond, rouge / vert
OR_REFLET, ROUGE_REFLET = 0.70, 0.72  # reflet, bleu / vert : jaune pour l'or, blanc pour la peinture
ILOT = 0.6  # mm2, plus petite tache gardée sûre


def mesurer(surface):
    """Couleurs RVB de chaque cellule, NaN si trop peu de mesures : loin du reflet (`fond`), et le reflet seul."""
    reflectance, nombre = photometrie.mesurer(JEU, OBJET, TIER)
    pres = photometrie.voisinage(surface, RAYON)
    fond, n_fond = photometrie.lisser(reflectance, nombre, pres, 32, 50)
    rasant, n_rasant = photometrie.lisser(reflectance, nombre, pres, 32, 90)
    net = n_fond > 5
    fond = np.where(net[:, None], fond, np.where((n_rasant > 5)[:, None], rasant, np.nan))
    large = photometrie.voisinage(surface, RAYON_REFLET, 60)
    pic, n_pic = photometrie.lisser(reflectance, nombre, large, 0, 15)
    reflet = np.maximum(pic - photometrie.lisser(reflectance, nombre, large, 32, 90)[0], 1e-5)
    return {"net": net, "fond": fond, "reflet": np.where(((n_pic > 8) & (reflet[:, 1] > 0.02))[:, None], reflet, np.nan)}


def matieres(surface, m):
    """1 or, 2 rouge, 3 mêlé ou contradictoire. Une petite tache isolée n'est jamais dite sûre."""
    rouge, bleu = (m["fond"][:, c] / np.maximum(m["fond"][:, 1], 1e-9) for c in (0, 2))
    bleu_reflet = m["reflet"][:, 2] / m["reflet"][:, 1]
    vu = ~np.isnan(bleu_reflet)
    dore = (bleu < OR_BLEU) & (rouge < OR_ROUGE) & (~vu | (bleu_reflet < OR_REFLET))
    peint = (bleu > ROUGE_BLEU) & (rouge > ROUGE_ROUGE) & (~vu | (bleu_reflet > ROUGE_REFLET))
    # Dans un pli doré, la lumière rebondit d'or en or et rougit : le reflet, s'il est franchement jaune, suffit.
    dore |= vu & (bleu_reflet < 0.55) & (rouge < 2.6) & (bleu < 0.55)
    # De même, l'or voisin jaunit le rouge au fond des plis : il reste bien plus rouge que l'or.
    peint |= (rouge > 3.3) & (bleu > 0.40) & (~vu | (bleu_reflet > 0.66))
    # Jamais « or » sans une vraie mesure : au ras de la surface, un rouge éclairé par l'or voisin prend la couleur de l'or.
    dore &= vu | m["net"]
    # Là où des traits rouges alternent avec l'or, la couleur moyenne reste celle d'un or un peu rouge : regarder tout autour.
    j, pres = photometrie.voisinage(surface, 0.7, 120, 0.2)
    teinte = (rouge > 1.95) & (bleu > 0.42)
    dore &= (teinte[j] & pres).sum(1) < 0.3 * np.maximum(pres.sum(1), 1)
    genre = np.where(dore, 1, np.where(peint, 2, 3))
    i, ok = photometrie.voisinage(surface, 0.45, 40, 0.2)
    for _ in range(3):
        petite = (genre == 3) & (proposition.ilots(surface, genre) < ILOT / 2)
        votes = np.stack([((genre[i] == g) & ok & ~petite[i]).sum(1) for g in (1, 2, 3)])
        genre = np.where(petite & (votes.max(0) > 0), votes.argmax(0) + 1, genre)
        genre[(genre != 3) & (proposition.ilots(surface, genre) < ILOT)] = 3
    return genre


REPERE = np.array([[0.0, 1, 0], [1, 0, 0], [0, 0, -1]])
ORIGINE = np.array([0.0, -2.6, 59.0])


def decouper(surface):
    """Numéro de zone de chaque cellule. L'ordre compte : la dernière règle gagne."""
    points = (surface.position - ORIGINE) @ REPERE.T
    x, y, z = points.T
    m = mesurer(surface)
    genre = matieres(surface, m)
    rouge, bleu = (m["fond"][:, c] / np.maximum(m["fond"][:, 1], 1e-9) for c in (0, 2))
    sortie = np.full(len(surface), NUMERO["peinture_rouge"], np.uint8)

    def poser(nom, ou):
        sortie[ou] = NUMERO[nom]

    poser("dorure", genre == 1)
    poser("or_et_rouge_meles", genre == 3)
    corps = (z < 58) | ((np.abs(x) > 21) & (z < 80))
    poser("rouge_sous_la_dorure", (genre == 2) & corps)
    arriere = ((z > 79) & (z < 92) & (y < -10)) | ((z >= 92) & (z < 121) & (y < -7))
    poser("rouge_brillant", (genre == 2) & arriere)
    # Taches claires qui ne sont ni de l'or ni du rouge franc : du bois, un apprêt, ou du rouge blanchi.
    pale = (genre == 3) & (bleu > 0.52) & (rouge > 1.2) & (rouge < 2.6)
    tete = z > 88
    poser("facettes_claires", pale & tete & (bleu > 0.78))
    pres = lambda centre, rayon: np.linalg.norm(points - np.array(centre), axis=1) < rayon
    chaud = (genre != 1) & (rouge < 2.75) & (bleu < 0.84)
    for centre, rayon in PETITS_ECLATS:
        poser("petits_eclats", chaud & pres(centre, rayon))
    crane = chaud & pres((-6.7, -6.1, 128.6), 3.3)
    franc = crane & (rouge > 1.72) & (bleu < 0.68)
    poser("petits_eclats", crane)  # la tranche plus blanche de l'éclat : bois ou apprêt
    poser("bois", franc)
    bas = pres((-9.8, 31.4, 2.8), 5.4)
    poser("or_et_rouge_meles", bas & (bleu > 0.42))  # fin bord rouge sombre entre l'éclat et l'or
    poser("eclat_du_bas", bas & (bleu > 0.55) & (rouge < 1.85))
    # Un filet d'or court sur le bord d'une oreille.
    poser("or_et_rouge_meles", (sortie == NUMERO["rouge_brillant"]) & (rouge < 2.4) & (bleu < 0.6) & pres((-20.9, -9.4, 106), 5))
    return sortie, {**m, "points": points, "genre": genre}


PETITS_ECLATS = [((3.5, 16.0, 117.2), 3.2), ((6.3, 11.9, 120.7), 2.6), ((-8.8, 13.5, 106.7), 3.2), ((-14.6, 7.6, 108.1), 1.7),
                 ((-6.8, 16.4, 113.1), 1.1), ((2.7, -7.6, 131.2), 1.4)]
OR, ROUGE, BOIS = "dorure", "peinture_rouge", "bois"
R_OR = {"texte": "La dorure", "matiere": OR}
R_ROUGE = {"texte": "La peinture rouge", "matiere": ROUGE}
R_BOIS = {"texte": "Le bois, comme l'éclat du crâne", "matiere": BOIS}
R_APPRET = {"texte": "Un apprêt blanc sous la peinture", "matiere": "appret"}
ZONES = [
    {"nom": "dorure", "matiere": OR,
     "raison": "Une couche de métal jaune sur presque tout le corps, avec quelques paillettes dans les cheveux. Son reflet est jaune et très fort. "
               "Les plages brunes ou olive du dos et des plis sont de l'or loin de son reflet."},
    {"nom": "peinture_rouge", "matiere": ROUGE,
     "raison": "Visage, cou, haut du torse et dessus des cheveux : une peinture rouge plutôt mate, au reflet blanc. Les fines stries claires sont "
               "des traces de pinceau ou de frottement. Le jaune sous le menton est la lumière renvoyée par l'or."},
    {"nom": "rouge_brillant", "titre": "rouge brillant de l'arrière", "matiere": ROUGE, "finition": "brillante", "ordre": 1,
     "question": "Le rouge très brillant de la nuque et des boucles arrière est-il la même peinture que le visage ?",
     "raison": "Une surface bien plus lisse, avec de petits éclats blancs, et un rouge un peu moins bleu que celui du visage. Le visage peut être "
               "le même rouge, frotté et couvert d'un voile pâle. L'arrière peut aussi avoir reçu un vernis ou une colle à dorer. Les deux "
               "annotateurs y voient la même peinture. On passe du mat au brillant sans bord net : la zone est coupée par un plan.",
     "indices": "réflectance (1 pour un blanc parfait) en plein reflet : 0,3 en moyenne sur la nuque, 0,1 sur les boucles arrière, 0,06 sur le visage. "
                "Loin du reflet, 0,03 partout, avec un bleu de 0,79 derrière et 0,94 sur le visage, pour un vert de 1",
     "reponses": [{"texte": "Oui, la même peinture, plus lisse", "matiere": ROUGE}, {"texte": "Non, un vernis par-dessus", "matiere": "vernis"}],
     "vues": [vue(14, "la nuque et les boucles"), vue(14, "sans les reflets", vue="mediane"), vue(3, "le reflet blanc de la nuque", 0)]},
    {"nom": "rouge_sous_la_dorure", "titre": "rouge du genou et des plis", "matiere": ROUGE, "ordre": 2,
     "question": "Le rouge mis à nu sous l'or est-il la même peinture que le visage ?",
     "raison": "Au genou surtout, et dans quelques plis, l'or a sauté ou n'a pas été posé. Le rouge qui apparaît est proche de celui du visage, "
               "avec un reflet blanc bien plus fort et un peu moins de bleu. C'est le même écart qu'à l'arrière de la tête.",
     "indices": "réflectance en plein reflet : 0,15 au genou, 0,06 sur le visage. Loin du reflet et loin de l'or, bleu de 0,79 au genou, 0,79 sur les "
                "boucles arrière et 0,94 sur le visage, pour un vert de 1",
     "reponses": [{"texte": "Oui, la même peinture", "matiere": ROUGE}, {"texte": "Non, une sous-couche à part", "matiere": "sous_couche"}],
     "vues": [vue(9, "le genou", vue="mediane"), vue(9, "ses reflets"), vue(3, "le pli de la manche", vue="mediane")]},
    {"nom": "bois", "titre": "éclat au sommet du crâne", "matiere": BOIS, "ordre": 3,
     "question": "L'éclat beige au sommet du crâne, vers l'arrière, montre-t-il bien le bois ?",
     "raison": "Ni or, ni rouge : une tache beige de 5 mm, mate, à bord net, avec des fibres parallèles. Les auteurs citent le bois parmi "
               "les matières.",
     "indices": "réflectance presque plate : 0,09 en plein reflet et 0,07 loin du reflet au centre de l'éclat",
     "reponses": [{"texte": "Oui, le bois de la statue", "matiere": BOIS}, {"texte": "Non, un apprêt sous la peinture", "matiere": "appret"}],
     "vues": [vue(7, "en haut, de près", vue="mediane"), vue(14, "un autre angle", vue="mediane"), vue(7, "les fibres", 0)]},
    {"nom": "or_et_rouge_meles", "titre": "or et rouge mêlés", "statut": "incertain", "matiere": None, "ordre": 4,
     "raison": "Là où l'or s'écaille en traits et en grains plus fins que les photos, ou change en dégradé : milieu du torse, bord du genou, creux des "
               "plis, tour des paillettes des cheveux. Chaque point y est de l'or ou du rouge, sans qu'on puisse dire lequel.",
     "reponses": [R_OR, R_ROUGE],
     "vues": [vue(0, "le torse", vue="mediane"), vue(3, "la manche et le genou", vue="mediane"), vue(14, "les paillettes des cheveux", vue="mediane")]},
    {"nom": "eclat_du_bas", "titre": "éclat pâle au bas du devant", "statut": "incertain", "matiere": None, "ordre": 5,
     "raison": "Une tache blanc rosé de 9 mm sur 3, tout en bas, au milieu, avec un fin bord rouge sombre. Ni or, ni rouge. Plus pâle que l'éclat du "
               "crâne et sans fibres visibles : un apprêt (couche blanche posée sur le bois avant la peinture), du bois plus clair, ou un "
               "dépôt.",
     "indices": "couleur loin du reflet, rouge et bleu pour un vert de 1 : @F:eclat_du_bas@, éclat du crâne @F:bois@",
     "reponses": [R_APPRET, R_BOIS, {"texte": "Un dépôt posé dessus", "matiere": "depot"}],
     "vues": [vue(13, "en bas, au milieu", vue="mediane"), vue(10, "une lampe", 0), vue(0, "un autre angle", vue="mediane")]},
    {"nom": "petits_eclats", "titre": "petits éclats de la tête", "statut": "incertain", "matiere": None, "ordre": 6,
     "raison": "Six petites marques beiges de 1 à 4 mm : trois sur les boucles de devant, une sur un sourcil, une à la tempe, une au sommet. S'y ajoute "
               "la tranche plus blanche de l'éclat du crâne. Le bois ou l'apprêt, trop petites pour en voir le grain.",
     "reponses": [R_BOIS, R_APPRET],
     "vues": [vue(0, "boucles de devant", vue="mediane"), vue(13, "le sourcil", vue="mediane"), vue(8, "un autre angle", vue="mediane")]},
    {"nom": "facettes_claires", "titre": "dessus pâle de certaines boucles", "statut": "incertain", "matiere": ROUGE, "ordre": 7,
     "raison": "Le dessus de plusieurs boucles est gris rosé, en dégradé : la limite est un seuil. De la peinture rouge usée ou couverte de poussière resterait de la peinture rouge. Un "
               "apprêt blanc mis à nu par le frottement, non.",
     "reponses": [{"texte": "La peinture rouge, usée ou poussiéreuse", "matiere": ROUGE}, R_APPRET],
     "vues": [vue(6, "de dessus", vue="mediane"), vue(11, "un autre angle", vue="mediane"), vue(3, "de côté", vue="mediane")]},
    {"nom": "recoins_mal_vus", "statut": "incertain", "matiere": None, "ordre": 8,
     "raison": "Dessous de la statue et fond de quelques plis qu'aucune photo choisie ne montre. Rien à voir, donc rien à décider : laisser incertain.",
     "reponses": [R_OR, R_ROUGE, R_BOIS], "vues": [vue(0, "le dessous est caché", vue="mediane")]},
]
NUMERO = proposition.numeroter(ZONES)
MATERIAUX = [
    {"nom": OR, "couleur": [240, 190, 40], "description": "couche de métal jaune : reflet jaune et fort. Les auteurs disent « gold leaf », "
                                                         "feuille d'or"},
    {"nom": ROUGE, "couleur": [230, 60, 60], "description": "peinture rouge, mate à brillante : reflet blanc"},
    {"nom": BOIS, "couleur": [90, 170, 255], "description": "support mis à nu par un éclat : beige, mat, fibreux"},
]
# (zone, pose, colonne, ligne) de chaque point dans la photo de cette pose, puis réponse, confiance et raison.
PAIRES = [
    (("dorure", 0, 420, 385), ("dorure", 14, 300, 650), "meme", "sure", "Torse et dos : le même or, clair devant et plus sourd derrière."),
    (("dorure", 0, 350, 660), ("dorure", 0, 555, 700), "meme", "sure", "La robe et un genou."),
    (("dorure", 14, 240, 520), ("dorure", 14, 220, 610), "meme", "sure", "Un pli olive et une bosse très claire : l'or loin de son reflet, puis en plein reflet."),
    (("dorure", 0, 430, 470), ("dorure", 0, 380, 505), "meme", "sure", "L'or orangé sous la poitrine est éclairé par l'or voisin. C'est le même que celui du ventre."),
    (("dorure", 14, 402, 162), ("dorure", 14, 300, 650), "meme", "sure", "Une paillette dans les cheveux et le dos."),
    (("peinture_rouge", 0, 365, 245), ("peinture_rouge", 0, 440, 90), "meme", "sure", "Visage et cheveux du dessus."),
    (("peinture_rouge", 0, 365, 245), ("peinture_rouge", 0, 345, 330), "meme", "sure", "Visage et haut du torse."),
    (("peinture_rouge", 0, 475, 245), ("peinture_rouge", 0, 446, 322), "meme", "moyenne", "Joue rouge et bas du visage jauni par la lumière de l'or."),
    (("rouge_brillant", 14, 345, 270), ("peinture_rouge", 0, 365, 245), "meme_finition_differente", "moyenne", "Nuque brillante et visage mat : le même rouge, plus lisse derrière."),
    (("rouge_brillant", 14, 345, 270), ("rouge_brillant", 14, 384, 245), "meme", "moyenne", "Nuque et boucles arrière, deux rouges brillants."),
    (("rouge_brillant", 14, 384, 245), ("peinture_rouge", 0, 440, 90), "meme_finition_differente", "moyenne", "Boucles de l'arrière et du dessus : surtout le brillant change."),
    (("rouge_sous_la_dorure", 9, 430, 690), ("peinture_rouge", 0, 365, 245), "meme", "moyenne", "Rouges proches, le genou est un peu moins bleu et plus brillant : même peinture supposée."),
    (("rouge_sous_la_dorure", 9, 430, 690), ("rouge_brillant", 14, 345, 270), "meme", "moyenne", "Genou et nuque, deux rouges au reflet blanc."),
    (("rouge_sous_la_dorure", 9, 330, 700), ("dorure", 9, 250, 700), "differente", "sure", "Le genou rouge et l'or juste à côté."),
    (("peinture_rouge", 0, 385, 370), ("dorure", 0, 440, 385), "differente", "sure", "De part et d'autre du bord net de l'or, sur le torse."),
    (("rouge_brillant", 14, 345, 270), ("dorure", 14, 345, 320), "differente", "sure", "Nuque et épaule : deux surfaces très brillantes, l'une à reflet blanc, l'autre jaune."),
    (("rouge_sous_la_dorure", 9, 430, 690), ("rouge_brillant", 14, 384, 245), "meme", "moyenne", "Genou et boucle arrière : même teinte, même brillant."),
    (("bois", 14, 324, 47), ("peinture_rouge", 14, 335, 30), "differente", "sure", "L'éclat beige et la peinture qui l'entoure."),
    (("bois", 14, 324, 47), ("dorure", 14, 402, 162), "differente", "sure", "Beige mat et paillette d'or : couleurs proches, mais l'éclat n'a aucun reflet."),
    (("eclat_du_bas", 13, 401, 751), ("bois", 14, 324, 47), "ne_sait_pas", "sure", "Deux éclats : du bois en haut, du bois ou un apprêt blanc en bas."),
    (("eclat_du_bas", 13, 401, 751), ("dorure", 0, 350, 660), "differente", "sure", "Blanc rosé et mat, contre or."),
    (("eclat_du_bas", 13, 401, 751), ("peinture_rouge", 0, 365, 245), "differente", "sure", "Trop pâle pour être de la peinture rouge."),
    (("petits_eclats", 0, 380, 118), ("bois", 14, 324, 47), "ne_sait_pas", "sure", "Petit éclat d'une boucle de devant : bois ou apprêt."),
    (("petits_eclats", 6, 384, 90), ("bois", 14, 324, 47), "ne_sait_pas", "sure", "Second éclat beige du sommet, trop petit pour en voir le grain."),
    (("or_et_rouge_meles", 0, 335, 400), ("peinture_rouge", 0, 345, 330), "ne_sait_pas", "sure", "Bas du torse griffé et rouge du torse."),
    (("facettes_claires", 6, 480, 117), ("peinture_rouge", 6, 385, 112), "ne_sait_pas", "sure", "Dessus gris d'une boucle : peinture usée, ou apprêt mis à nu."),
    (("or_et_rouge_meles", 0, 355, 396), ("dorure", 0, 440, 385), "ne_sait_pas", "sure", "Traits d'or et de rouge trop fins pour savoir où tombe le point."),
    (("rouge_sous_la_dorure", 3, 348, 416), ("peinture_rouge", 0, 345, 330), "meme", "moyenne", "Rouge du pli de la manche, jauni par l'or voisin, et rouge du torse."),
    (("rouge_sous_la_dorure", 3, 348, 416), ("dorure", 3, 385, 420), "differente", "sure", "Le pli rouge et l'or de la manche."),
]
FICHE = """# Fiche d'annotation : buddha (base de Bonn, OBJECTS 2011)

Proposition du 2026-12-26, dossier `claude`, à relire. Statuette assise de 13 cm, en bois peint et doré. 15 poses, 28 lampes par pose,
un pixel de 0,19 mm. Poses et lampes sont numérotées à partir de 0.

« Reflet » : la lumière que la surface renvoie comme un miroir. « Fond » : ce qu'elle renvoie loin de ce reflet.

## Sûr

| Matière | Où | Vu | Mesuré (rouge et bleu pour un vert de 1) |
|---|---|---|---|
| dorure | tout le corps, quelques paillettes dans les cheveux | reflet jaune et très fort, sombre ailleurs | reflet @R:dorure@, sur @M:dorure@ % de la zone |
| peinture rouge | tête, cou, haut du torse, un genou, plis | rouge, de mat à brillant, reflet blanc | reflet @R:peinture_rouge@, mesurable sur @M:peinture_rouge@ % de la zone, trop faible ailleurs |
| bois | un éclat de 5 mm au sommet du crâne | beige, mat, fibres parallèles | aucun reflet, fond @F:bois@ |

Ce sont les trois matières que donnent les auteurs : « red paint/gold leaf/wood » (peinture rouge, feuille d'or, bois), dans
https://cg.cs.uni-bonn.de/btf/OBJECTS2011/Buddha/Buddha.txt. Les annotateurs ne le savaient pas.

- « Or » n'est pas prouvé : les images montrent un métal jaune, or, laiton ou peinture métallique.
- **Tous les rouges sont une seule peinture : c'est supposé.** Le genou, la nuque et les boucles arrière sont plus brillants et un peu
  moins bleus (0,79 contre 0,94 pour un vert de 1) que le visage et le dessus des cheveux. Un voile pâle ou un frottement sur le visage
  l'explique, un vernis ou une autre couche aussi. L'or voisin n'y est pour rien. Les deux annotateurs y voient la même peinture.
- Règle des états : une matière sale, rayée ou usée reste la même.

## Incertain, hors de la note (@INCERTAIN@ % de la surface)

| Zone | Pourquoi |
|---|---|
| or et rouge mêlés (@P:or_et_rouge_meles@ %) | écailles plus fines que les photos, ou limite en dégradé |
| dessus pâle de certaines boucles | peinture usée ou poussiéreuse, ou apprêt blanc mis à nu. Limite dans un dégradé |
| éclat pâle au bas du devant | apprêt blanc, ou bois plus clair que celui du crâne |
| petits éclats de la tête | bois ou apprêt, trop petits |
| recoins mal vus | dessous de la statue, fond de quelques plis |

## Pas de variante

Le rouge passe du mat au brillant sans bord net. C'est une rugosité qui varie dans l'espace, et la règle du projet
dit qu'elle ne sépare pas deux matières. Une variante « finitions séparées » demanderait un contour que les images ne donnent pas.

## Pièges vérifiés

- Le jaune sous le menton et l'orange sous la poitrine sont de la lumière renvoyée par l'or voisin.
- Les plages olive du dos sont de l'or loin de son reflet.

## Comment

- Deux annotateurs neufs (des agents, pas des personnes) ont dessiné l'objet séparément, dans 10 et 9 poses, sans voir ni la description des
  auteurs ni le travail de l'autre. Là où les deux sont sûrs (94 % de la surface), ils s'accordent à 99,4 %. Leurs contours du bois se
  recouvrent mal (55 %), tant l'éclat est petit.
- Deux autres agents ont cherché les erreurs, sur les photos et dans les textes. Leurs constats ont fait passer en incertain le bas du
  torse griffé, quelques éclats et le bord d'une oreille.
- Les photos étaient décalées de 0,1 à @DECALAGE@ pixel par rapport au maillage. Elles sont recalées (`donnees/recalage.py`).
- La limite entre or et rouge suit la couleur du fond et celle du reflet, mesurées sur les photos dans un rayon de 0,25 et 0,4 mm. Le bleu du
  fond sépare très bien les deux : presque aucun point entre l'or et le rouge. Tout est dans `donnees/proposition_buddha.py`.
- Aucune carte de nos réseaux n'a servi.

## Limites

- Entre 0,3 et 0,6 mm2, une écaille est incertaine. Plus petite, elle est comptée avec la matière voisine, donc à tort : cela touche moins
  de 1 % de l'or sur les cinq photos contrôlées.
- Le rouge brillant est coupé par un plan à l'arrière de la tête, sans suivre le brillant. S'il devient une matière à part, il faudra le
  retracer.
- 15 poses seulement : le fond de certains plis n'est vu que de biais.

## Questions

1. Le rouge brillant de l'arrière et celui du genou : d'accord pour la même peinture que le visage ?
2. L'éclat du crâne : du bois ?
3. L'éclat pâle du bas : le même bois, ou un apprêt ?
4. Le dessus pâle des boucles : de la peinture usée ou poussiéreuse ?
"""


def generer():
    surface = cellules.ouvrir(JEU, OBJET, TIER)
    zone, m = decouper(surface)
    zone[proposition.jamais_vues(surface, 0.45)] = NUMERO["recoins_mal_vus"]
    decalage = max(max(abs(v) for v in p.get("recalage", [0])) for p in surface.obj.contenu["poses"])
    valeurs = proposition.couleurs(surface, zone, ZONES, m["reflet"], m["fond"])
    valeurs["DECALAGE"] = proposition.nombre(decalage, 1)
    liste_zones, fiche = proposition.remplir(ZONES, valeurs), proposition.remplir(FICHE, valeurs)
    legende = {
        "materiaux": MATERIAUX, "annotateur": NOM, "date": DATE, "tier": TIER, "ignorer_dos": True, "zones": liste_zones,
        "variantes": [], "doutes": [f"{z['nom']} : {z['raison']}" for z in liste_zones if z["statut"] == "incertain"],
        "methode": "limite or et rouge tracée par la couleur du fond et du reflet, détails posés à la main, contrôle sur les photos, "
                   "deux annotateurs indépendants, voir fiche.md", "statut": "proposition à relire",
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

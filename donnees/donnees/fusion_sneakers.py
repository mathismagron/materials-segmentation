"""Transfert sur le scan des retouches de sneakers faites sur la V3 en pose 26 et sur la V2 en pose 8."""

import argparse

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from . import annotation, geometrie, labels, peau, peinture, reprise_sneakers as v3

CIBLE = "preannotation_v4"
RELECTURE = "relecture_v4"
PROTEGES = (14, 15, 16, 18)


def lire(obj, source, k):
    chemin = annotation.chemin_carte(obj.jeu, obj.nom, source, obj.tier, k)
    carte = annotation.lire_carte(chemin)
    touche = annotation.lire_carte(chemin.with_name(chemin.stem + "_touche.png"))
    if carte is None or touche is None or carte.shape != touche.shape or carte.shape != obj.masque(k).shape:
        raise ValueError(f"pose {k} ou retouches absentes ou incompatibles")
    if k == 8:
        carte = v3.nettoyer_peinture(carte, touche > 0)
    if not set(np.unique(carte)).issubset(v3.ACTIFS | {0}):
        raise ValueError(f"matière inattendue en pose {k}")
    return carte, touche > 0


def reperes(obj, source, k, avant):
    """Associer les coups de pinceau aux premières faces visibles, sans franchir les replis."""
    carte, touche = lire(obj, source, k)
    v, u = obj.pixels_masque(k)
    faces = obj.lancer(k, v, u)
    ids = np.flatnonzero((faces >= 0) & (carte[v, u] != 0))
    p = obj.maillage.vertices[obj.maillage.faces[faces[ids]]]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    direction = obj.C[k] - p[:, 0]
    cos = np.einsum("ij,ij->i", n, direction) / np.maximum(
        np.linalg.norm(n, axis=1) * np.linalg.norm(direction, axis=1), 1e-10)
    bon = cos > 0
    i = ids[bon]
    f, valeurs, peints = faces[i], carte[v[i], u[i]], touche[v[i], u[i]]
    # La vue 8 fixe les limites de l'autre côté. Ne pas réintroduire le brouillon V2 dans les zones intactes.
    poids = np.where(peints, 1.95, 1.1) if k == 26 else np.where(peints, 2.20, .34)
    poids *= .55 + .45 * np.minimum(1, cos[bon] * 1.6)
    if k == 8:
        valeurs = np.where(peints, valeurs, avant[f])
    changement = peints & (valeurs != avant[f])
    return f, valeurs, poids.astype(np.float32), changement


def voisinage(adj, departs, limite):
    """Bande du maillage obtenue en traversant les arêtes, même là où deux lacets se touchent en image."""
    distance = np.full(len(adj), 255, np.uint8)
    distance[departs] = 0
    front = departs
    for pas in range(1, limite+1):
        proches = adj[front].ravel()
        front = np.unique(proches[distance[proches] == 255])
        distance[front] = pas
        if not len(front):
            break
    ids = np.flatnonzero(distance < 255).astype(np.int32)
    inverse = np.full(len(adj), -1, np.int32)
    inverse[ids] = np.arange(len(ids), dtype=np.int32)
    voisins = inverse[adj[ids]]
    voisins = np.where(voisins < 0, np.arange(len(ids), dtype=np.int32)[:, None], voisins)
    return ids, inverse, voisins, distance[ids]


def fermer_lacets(valeurs, adj, pas=9):
    """Refermer les fentes plus petites que le pas de projection entre deux brins."""
    zone = valeurs == 7
    for _ in range(pas):
        zone = zone | zone[adj[:, 0]] | zone[adj[:, 1]] | zone[adj[:, 2]]
    for _ in range(pas):
        zone = zone & zone[adj[:, 0]] & zone[adj[:, 1]] & zone[adj[:, 2]]
    valeurs[zone & (valeurs == 8)] = 7


def votes(avant, adj, observations, rayon=22, tours=62):
    departs = []
    for k, (f, valeurs, _, diff) in observations.items():
        if k != 8:
            cible = diff & ~np.isin(avant[f], PROTEGES) & ~np.isin(valeurs, PROTEGES)
            departs.append(f[cible])
    if not any(len(d) for d in departs):
        return avant.copy()
    ids, inverse, voisins, distance = voisinage(adj, np.concatenate(departs), rayon)
    ancien = avant[ids]
    meilleur = np.zeros(len(ids), np.float32)
    sortie = ancien.copy()
    prior = .0015 + .052 * np.clip((distance.astype(np.float32) - 7) / (rayon - 8), 0, 1)**2
    votes_locaux = []
    for faces, mat, poids, _ in observations.values():
        idx = inverse[faces]
        ok = idx >= 0
        votes_locaux.append((idx[ok], mat[ok], poids[ok]))
    for m in np.unique(np.concatenate([ancien] + [v[1] for v in votes_locaux])):
        if m in PROTEGES:
            continue
        score = np.zeros(len(ids), np.float32)
        for idx, mat, poids in votes_locaux:
            ok = mat == m
            np.add.at(score, idx[ok], poids[ok])
        for _ in range(tours):
            score = (score + score[voisins[:, 0]] + score[voisins[:, 1]] + score[voisins[:, 2]]) * .25
        score += prior * (ancien == m)
        gagne = score > meilleur
        sortie[gagne] = m
        np.maximum(score, meilleur, out=meilleur)
    a_changer = (distance < rayon-2) & ~np.isin(ancien, PROTEGES)
    sortie[~a_changer] = ancien[~a_changer]
    fermer_lacets(sortie, voisins)
    peau.lisser(sortie, voisins, pas=54)
    a_changer &= ~np.isin(sortie, PROTEGES)
    resultat = avant.copy()
    resultat[ids[a_changer]] = sortie[a_changer]
    return resultat


def nettoyer(f, avant, adj):
    # Écarter les fragments créés par la fusion, en conservant les lettres et leurs contreformes.
    groupes = peau.composantes(f, adj)
    tailles = np.bincount(groupes)
    petits = np.flatnonzero(tailles[groupes] < 5200)
    voisins = adj[petits]
    val = f[voisins]
    valide = (tailles[groupes[voisins]] >= 5200) & ~np.isin(val, PROTEGES)
    cle = groupes[petits, None]*19 + val
    scores = np.bincount(cle[valide], minlength=len(tailles)*19).reshape(-1, 19)
    suivant = scores.argmax(1)[groupes[petits]]
    # Les contreformes des inscriptions ne touchent que les lettres, exclues du vote.
    changer = (suivant > 0) & ~np.isin(avant[petits], PROTEGES)
    f[petits[changer]] = suivant[changer]
    modifie = avant != f
    if np.isin(f[modifie], PROTEGES).any() or np.isin(avant[modifie], PROTEGES).any():
        raise ValueError("un marquage a changé")
    return f


def traces(k):
    """Points relevés sur les vues d4 recadrées. Les zones non tracées ne votent pas."""
    if k == 24:
        # La maille ajourée réapparaît entre les croisements, de chaque côté du passant central.
        return [
            (8,[216,409, 301,403, 299,450, 253,430, 216,417]),
            (8,[350,405, 435,414, 435,428, 405,443, 350,459]),
            (8,[201,501, 290,505, 398,520, 428,507, 431,551, 206,548]),
            (8,[202,556, 424,554, 421,629, 202,626]),
            (8,[201,636, 431,630, 432,748, 199,752]),
            (8,[208,746, 432,748, 427,769, 388,777, 335,780, 277,777, 212,767]),
            (17,[213,402, 220,402, 214,452, 205,466, 198,467, 210,436]),
            (17,[437,410, 444,409, 446,479, 437,475]),
            (17,[178,486, 209,488, 201,557, 200,613, 193,650, 191,722, 183,722, 183,668, 169,638]),
            (17,[434,486, 461,490, 461,618, 452,654, 446,729, 431,735, 432,650, 421,626, 423,563]),
            (4,[448,654, 461,656, 466,669, 456,683, 455,726, 443,729]),
            (12,[457,680, 462,676, 474,700, 484,700, 481,738, 456,730]),
            (7,[195,321, 207,303, 226,340, 255,350, 302,363, 300,406, 235,414,
                182,417, 177,410, 182,390, 212,382, 228,381, 201,359]),
            (7,[352,373, 400,374, 436,371, 455,350, 466,333, 462,364, 454,385, 477,376,
                482,408, 454,418, 390,420, 350,404]),
            (7,[217,418, 263,435, 303,453, 301,482, 262,474, 216,455]),
            (7,[347,458, 395,445, 436,426, 436,456, 416,479, 349,484]),
            (7,[148,497, 151,472, 175,465, 208,462, 248,462, 300,468, 301,491, 263,496,
                216,496, 170,497]),
            (7,[349,460, 396,471, 449,474, 478,481, 483,512, 439,507, 404,508, 346,498]),
            (10,[299,414, 352,412, 349,464, 345,502, 296,498, 302,450]),
            (7,[215,493, 278,498, 325,505, 396,520, 430,514, 437,533, 456,536,
                472,544, 468,575, 446,563, 390,557, 321,547, 248,532, 213,521]),
            (7,[158,540, 180,537, 270,539, 339,539, 391,554, 361,561, 280,572, 207,570,
                154,568, 154,550]),
            (7,[208,566, 260,573, 316,585, 377,599, 454,612, 474,620, 475,653, 458,643,
                400,635, 303,618, 208,595]),
            (7,[325,591, 369,589, 419,573, 420,603, 397,610]),
            (7,[150,627, 173,620, 215,619, 252,615, 291,609, 342,619, 315,632, 244,648,
                154,656, 150,652]),
            (7,[209,651, 258,644, 307,665, 370,686, 429,702, 428,730, 390,726, 323,708,
                245,687, 209,675]),
            (7,[200,703, 253,691, 282,681, 333,704, 283,718, 231,727, 200,727]),
            (7,[315,673, 367,654, 428,639, 428,671, 373,691]),
            (7,[163,722, 177,720, 231,726, 304,731, 421,730, 471,725, 475,735,
                469,758, 421,764, 310,763, 230,760, 164,755]),
        ]
    # Profil intérieur. Les lacets passent devant la bande verte et descendent dans le renfort.
    return [
        (17,[472,271, 594,241, 638,232, 647,255, 560,277, 503,297, 481,298]),
        (4,[421,302, 475,280, 505,293, 575,279, 637,263, 660,268, 651,283, 550,308,
            494,324, 479,337, 459,337, 473,300, 424,321]),
        (12,[411,320, 473,301, 454,337, 486,349, 486,360, 419,358]),
        (7,[380,282, 401,264, 411,265, 416,301, 435,334, 407,345, 394,329, 381,301]),
        (7,[414,268, 454,259, 482,253, 493,261, 485,279, 423,301, 410,301]),
        (7,[469,238, 493,226, 502,234, 551,259, 533,274, 473,252]),
        (7,[488,259, 505,235, 541,226, 523,244, 526,270, 531,306, 516,314, 501,314, 495,286]),
        (7,[540,208, 565,202, 575,220, 603,234, 598,247, 565,243, 540,224]),
        (7,[572,218, 604,199, 626,186, 632,186, 620,203, 609,225, 602,257, 609,297,
            604,307, 584,312, 576,293, 568,240]),
        (7,[614,205, 640,187, 665,203, 694,220, 691,233, 662,240, 617,219]),
        (7,[608,217, 619,202, 634,193, 651,190, 641,211, 652,243, 687,303, 684,315,
            664,319, 652,309, 620,249]),
    ]


def controle(obj, k, avant):
    u0, v0, u1, v1 = Image.fromarray(obj.masque(k)).getbbox()
    cadre = Image.new("L", (u1-u0, v1-v0))
    dessin = ImageDraw.Draw(cadre)
    for m, trace in traces(k):
        dessin.polygon(trace, fill=m)
    v, u = obj.pixels_masque(k)
    faces = obj.lancer(k, v, u)
    valeurs = np.asarray(cadre)[v-v0, u-u0]
    garder = (faces >= 0) & (valeurs > 0) & np.isin(avant[faces], [4, 7, 8, 10, 12, 17])
    x, y = u-u0, v-v0
    if k == 34:
        garder &= (y <= 290) & (x > 408) & (x < 659) & (y >= 185)
        garder &= (valeurs == 7) | (valeurs == 17)
    else:
        garder &= (y > 405) & (x > 192) & (x < 467)
        garder &= (valeurs != 10) | (y > 452)
        garder &= (y > 455) | (x < 282) | (x > 382)
        garder &= (y < 657) | (x > 196)
        garder &= (x < 452) | ((y >= 658) & (y <= 727) & (valeurs != 7))
        garder &= (valeurs != 17) | (x > 198) | (y > 664)
    f, valeurs = faces[garder], valeurs[garder]
    tri = obj.maillage.vertices[obj.maillage.faces[f]]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    devant = np.einsum("ij,ij->i", n, obj.C[k] - tri[:, 0]) > 0
    poids = np.full(len(f), .36 if k == 24 else .34, np.float32)
    if k == 24:
        # Reflet sur le renfort au bord du dernier œillet, bien visible de dessus.
        oeillet = (x[garder] >= 451) & (y[garder] >= 658) & (y[garder] <= 727)
        poids[oeillet] = 1.95
    return f[devant], valeurs[devant], poids[devant], (valeurs != avant[f])[devant]


# Dans l'ouverture, les rubans passent devant une doublure claire. Les fenêtres limitent la
# recherche aux trajets visibles. Leur origine est le coin des lacunes de 160 pixels ou plus.
PASSAGES = {
    45: [[46,0, 90,0, 78,48, 46,37]],
    46: [[65,117, 98,89, 128,74, 102,147]],
    47: [[0,77, 80,94, 103,82, 129,49, 146,64, 125,100, 91,117, 8,132]],
    48: [[0,92, 48,96, 75,70, 72,38, 101,44, 80,101, 51,124, 4,128]],
    49: [[0,95, 29,104, 24,147, 0,150]],
    50: [[29,17, 47,23, 45,82, 5,91, 23,58]],
    51: [[6,74, 38,49, 46,4, 66,1, 44,80, 14,104]],
    52: [[46,135, 95,102, 138,85, 121,134, 83,160]],
    53: [[49,131, 135,110, 178,95, 161,133, 138,150, 68,166, 83,218, 48,184]],
    54: [[91,122, 170,77, 153,135, 120,159]],
    55: [[69,135, 105,106, 129,54, 150,72, 131,115, 107,154]],
    56: [[0,108, 107,123, 154,100, 182,74, 175,108, 147,142, 84,164,
          105,173, 180,171, 195,187, 83,192, 36,142]],
    57: [[55,153, 129,116, 188,95, 159,141, 80,175, 113,223, 81,214],
         [108,230, 193,238, 195,262, 113,253]],
    58: [[0,70, 100,121, 186,114, 167,155, 132,160, 153,177, 127,203,
          201,260, 196,279, 0,191, 0,164, 71,181, 56,134, 0,106]],
    59: [[0,54, 128,85, 131,54, 160,66, 131,100, 206,76, 182,118, 234,149,
          223,165, 154,128, 96,130, 0,107]],
    60: [[0,29, 151,33, 161,61, 117,113, 41,138, 0,91]],
    61: [[106,148, 193,88, 212,109, 186,143, 133,179, 138,231, 112,225]],
    62: [[120,144, 217,73, 203,125, 137,175, 183,196, 254,209, 240,275, 80,293]],
    63: [[0,72, 48,109, 46,203, 0,227],
         [103,139, 195,105, 206,133, 128,165, 202,236, 101,238]],
    64: [[55,76, 94,64, 110,117, 98,193, 91,200, 202,268, 170,288, 41,208,
          71,185, 66,112], [159,146, 242,135, 238,265, 172,226]],
    65: [[0,89, 75,127, 145,100, 215,94, 265,210, 265,263, 0,250]],
    66: [[0,115, 112,117, 212,76, 282,161, 130,183, 0,206]],
    67: [[0,72, 94,124, 119,141, 163,89, 226,117, 226,257, 21,178]],
    68: [[0,17, 112,39, 208,90, 211,161, 0,172]],
    69: [[0,54, 58,95, 92,141, 19,155], [133,91, 199,54, 199,192, 146,136]],
    70: [[8,100, 35,78, 70,118, 95,164, 145,164, 158,123, 200,111,
          198,209, 83,201, 49,160]],
    71: [[27,77, 59,61, 110,162, 162,193, 174,121, 185,115, 185,252, 123,224,
          101,205, 79,202, 53,154]],
    72: [[72,35, 101,35, 109,117, 119,146, 94,167, 75,126]],
    73: [[53,66, 86,55, 121,156, 162,185, 143,211, 96,187, 72,142]],
    74: [[37,95, 68,71, 108,155, 149,174, 166,145, 198,138, 197,192,
          101,191, 60,158]],
    75: [[272,58, 306,46, 315,133, 368,154, 395,141, 409,182, 308,153, 285,121]],
    76: [[21,127, 52,94, 91,139, 102,113, 90,96, 171,42, 200,60, 200,209,
          141,174, 124,126, 111,165, 76,171, 35,151]],
    77: [[287,0, 338,0, 338,44, 295,60]],
    78: [[247,36, 285,25, 333,113, 316,130, 279,106]],
    79: [[154,47, 184,25, 234,100, 205,128]],
    80: [[282,20, 319,0, 328,92, 303,95]],
    81: [[376,66, 402,36, 402,121, 382,113]],
    82: [[388,0, 431,0, 428,73, 411,90]],
    83: [[217,61, 253,29, 283,85, 332,111, 314,127, 261,108]],
}


def lumiere_interieure(obj, k):
    masque = obj.masque(k)
    x, y, x1, y1 = Image.fromarray(masque).getbbox()
    noire = obj.noire(k)[y:y1, x:x1]
    maxi = np.zeros_like(noire)
    for led in range(geometrie.N_LED):
        np.maximum(maxi, obj.image(k, led)[y:y1, x:x1] - noire, out=maxi)
    niveau = np.percentile(maxi[masque[y:y1, x:x1]], 99.8)
    return (255*np.sqrt(np.clip(maxi / max(niveau, 1e-10), 0, 1))).astype(np.uint8)


def interieur(carte, photo, k):
    """Séparer les bouts de lacets des pièces de doublure dans les lacunes du scan uniquement."""
    if k not in PASSAGES:
        return v3.combler(carte, photo)
    ids, _ = ndi.label(carte == 255, np.ones((3, 3)))
    grands = (ids > 0) & (np.bincount(ids.ravel())[ids] >= 160)
    if not grands.any():
        return v3.combler(carte, photo)
    zone = ndi.find_objects(grands.astype(np.uint8))[0]
    dedans = grands[zone]
    cadre = Image.new("L", dedans.shape[::-1])
    dessin = ImageDraw.Draw(cadre)
    for trace in PASSAGES[k]:
        dessin.polygon(trace, fill=1)
    r, g, b = [ndi.gaussian_filter(c.astype(np.float32), 1.3) for c in photo[zone].transpose(2, 0, 1)]
    clair = (g > 53) & (r > .78*g) & (b > .61*g) & (np.asarray(cadre) > 0)
    # La couture noire et les petites ombres ne découpent pas le ruban en pointillés.
    clair = ndi.gaussian_filter(clair.astype(np.float32), 2.3) > .45
    groupes, _ = ndi.label(clair & dedans)
    lacets = (groupes > 0) & (np.bincount(groupes.ravel())[groupes] >= 95)
    cible = carte[zone]
    cible[dedans] = 6
    cible[lacets] = 7
    if (carte == 13).any():
        proche = ndi.distance_transform_edt(carte != 13)[zone] < 19
        proche[105:] = False
        cible[dedans & proche & (g > 57) & (r > .76*g) & (b > .55*g) & ~lacets] = 13
    return v3.combler(carte, None)


METHODE = ("V3 corrigée depuis les poses 26 et 8. Contrôle du laçage en 24 et 34. "
           "Diffusion par arête et compléments en image sous 30 éclairages pour les vues intérieures.")


def generer(obj, source, adj=None):
    if (obj.jeu, obj.nom, obj.tier, obj.n_poses) != ("martine", "sneakers", "d4", 84):
        raise ValueError("les tracés de reprise sont propres aux 84 poses de sneakers en d4")
    if source in (CIBLE, RELECTURE, v3.CIBLE):
        raise ValueError("source manuelle requise")
    for nom in (source, v3.CIBLE):
        noms = [m["nom"] for m in annotation.materiaux(obj.jeu, obj.nom, nom)["materiaux"]]
        if noms != v3.NOMS:
            raise ValueError(f"légende incompatible dans {nom}")
    avant = annotation.faces_annotateur(obj.jeu, obj.nom, v3.CIBLE)
    if len(avant) != len(obj.maillage.faces) or set(np.unique(avant)) != v3.ACTIFS:
        raise ValueError("brouillon V3 incompatible")
    observations = {k: reperes(obj, source, k, avant) for k in (26, 8)}
    observations.update({k: controle(obj, k, avant) for k in (24, 34)})
    if adj is None:
        adj = peau.voisins(obj.maillage.faces)
    f = nettoyer(votes(avant, adj, observations), avant, adj)
    print("Régions et taille minimale", v3.verifier(f, adj))
    return f


def enregistrer(obj, f):
    v3.enregistrer(obj, f, destination=CIBLE, methode=METHODE)
    peinture.reprendre_legende(obj.jeu, obj.nom, RELECTURE, CIBLE)


def exporter_vue(obj, k, brute, image):
    return v3.exporter_vue(obj, k, brute, image, destination=CIBLE, relecture=RELECTURE, completer=interieur)


def exporter(obj, f):
    enregistrer(obj, f)
    for k in range(obj.n_poses):
        brute = labels.projeter(obj, f, k, ignorer_dos=True)
        if k in PASSAGES:
            image = lumiere_interieure(obj, k)
        else:
            image = (v3.photo(obj, k) * 255).astype(np.uint8)
            masque = obj.masque(k)
            x, y, x1, y1 = Image.fromarray(masque).getbbox()
            image[~masque[y:y1, x:x1]] = 0
        exporter_vue(obj, k, brute, image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="annotation manuelle des poses 8 et 26, avec leurs masques de retouches")
    args = parser.parse_args()
    objet = v3.Scan(**vars(geometrie.charger("martine", "sneakers", "d4")))
    exporter(objet, generer(objet, args.source))

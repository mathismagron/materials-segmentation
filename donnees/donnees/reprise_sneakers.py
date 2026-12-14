"""Relecture de sneakers en d4. Les coordonnées sont propres au scan original de MARTINE 4.0."""

import argparse
import json
from functools import cached_property, lru_cache
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from . import annotation, chaussure, geometrie, labels, peau, peinture, preannotation as pa

NOMS = chaussure.NOMS + ["bande_noire", "feutrine", "reebok_languette"]
# Origine des recadrages utilisés pour tracer les pièces sur les vues de contrôle.
ORIGINES = {0: (662, 68), 8: (535, 154), 20: (1004, 99), 24: (999, 0), 34: (666, 152),
            44: (506, 105), 63: (1018, 94)}
ECHELLE = 3


class Scan(geometrie.Objet):
    """Les coordonnées du PLY restent en simple précision, sans recentrage avant le lancer."""

    @cached_property
    def maillage(self):
        chemin = self.racine_objet / "gt" / "gt.ply"
        with chemin.open("rb") as fichier:
            entete, fin, _ = fichier.read(1024).partition(b"end_header\n")
        lignes = [l for l in entete.splitlines() if not l.startswith(b"comment ")]
        if not fin or lignes != [
            b"ply", b"format binary_little_endian 1.0", b"element vertex 14028272",
            b"property float x", b"property float y", b"property float z", b"element face 28020517",
            b"property list uchar int vertex_indices",
        ]:
            raise ValueError("format de maillage différent de sneakers 4.0")
        debut = len(entete) + len(fin)
        v = np.memmap(chemin, mode="r", offset=debut, dtype="<f4", shape=(14_028_272, 3))
        t = np.memmap(chemin, mode="r", offset=debut + v.nbytes, dtype="u1,3<i4", shape=(28_020_517,))
        if not np.all(t["f0"] == 3):
            raise ValueError("faces non triangulaires")
        return SimpleNamespace(vertices=v, faces=t["f1"])

    @cached_property
    def rayons(self):
        from embreex.mesh_construction import TriangleMesh
        from embreex.rtcore_scene import EmbreeScene

        scene = EmbreeScene()
        triangles = TriangleMesh(scene, self.maillage.vertices.copy(), self.maillage.faces.copy())
        return scene, triangles

    def lancer(self, k, v, u, points=False):
        if points:
            raise NotImplementedError("seul l’indice de la première face est utilisé ici")
        directions = self.directions(k, v, u).astype(np.float32)
        origines = np.broadcast_to(self.C[k], directions.shape).astype(np.float32)
        return self.rayons[0].run(origines, directions)


def photo(obj, k):
    """Même exposition pour tous les points d'une vue, maximum de quatre directions d'éclairage."""
    masque = obj.masque(k)
    x, y, x1, y1 = Image.fromarray(masque).getbbox()
    image = obj.noire(k)
    maxi = np.zeros_like(image)
    for led in (2, 11, 20, 27):
        np.maximum(maxi, obj.image(k, led) - image, out=maxi)
    echelle = np.percentile(maxi[masque], 99.8)
    if not echelle > 0:
        raise ValueError(f"éclairage manquant pour la pose {k}")
    return np.sqrt(np.clip(maxi[y:y1, x:x1] / echelle, 0, 1))


def grandes(mask, n):
    ids, nombre = ndi.label(mask)
    if nombre < n:
        raise ValueError("motif non résolu")
    plus = np.argsort(np.bincount(ids.ravel())[1:])[-n:] + 1
    return np.isin(ids, plus)


def inscription(obj):
    """En pose 20, les reflets saturent moins le R que sur la vue de dessus."""
    rouge, vert = photo(obj, 20)[32:93, 318:420, :2].transpose(2, 0, 1)
    rapport = ndi.zoom(rouge / np.maximum(vert, .01), 5, mode="nearest", grid_mode=True)
    return grandes(ndi.gaussian_filter(rapport, 2.4) < .813, 10)


def polygones(largeur, hauteur, traces):
    im = Image.new("L", (largeur * ECHELLE, hauteur * ECHELLE))
    d = ImageDraw.Draw(im)
    for valeur, trace in traces:
        d.polygon([round(a * ECHELLE) for a in trace], fill=valeur)
    return np.asarray(im)


def bandes(obj, k):
    """Les bandes noires sont franches à l'intérieur des trois fenêtres, sur chaque flanc."""
    if k == 0:
        zones = [(103,245, 237,280, 380,320, 377,347, 310,379, 114,284),
                 (397,443, 502,432, 652,431, 738,479, 724,553, 564,587, 523,577)]
    else:
        zones = [(886,371, 1060,378, 1196,376, 1208,419, 960,443),
                 (494,441, 605,394, 700,386, 844,438, 758,496, 610,513)]
    image = photo(obj, k)
    result = np.zeros(image.shape[:2], np.uint8)
    for trace, n in zip(zones, (1, 2), strict=True):
        cadre = Image.new("L", image.shape[1::-1])
        ImageDraw.Draw(cadre).polygon(trace, fill=1)
        verts = ndi.gaussian_filter(image[:, :, 1], 1.15)
        noir = grandes((verts < .414) & (np.asarray(cadre) > 0), n)
        result[ndi.gaussian_filter(noir.astype(np.float32), 1.45) > .5] = 16
    return result


@lru_cache(None)
def profils(k):
    if k == 0:
        # Deux inserts brillants contournent le panneau souple, un à chaque extrémité.
        return polygones(1000, 600, [
            (12, [408,269, 479,266, 495,270, 507,282, 515,304, 511,325, 497,334,
                  448,342, 309,374, 301,365, 445,329, 471,318, 479,311, 479,302,
                  475,295, 463,289, 411,278]),
            (12, [583,437, 640,438, 723,445, 802,466, 812,463, 807,439, 815,434,
                  848,452, 879,483, 892,502, 884,508, 859,513, 805,493, 739,471,
                  654,454, 594,444]),
        ])
    if k == 34:
        return polygones(1100, 540, [
            (12, [794,315, 798,301, 813,285, 827,278, 867,285, 918,296, 916,305,
                  879,300, 849,297, 838,303, 833,317, 840,330, 870,353, 927,393,
                  972,424, 964,428, 910,396, 861,362, 812,333, 797,324]),
            (12, [364,345, 373,337, 418,317, 467,305, 475,308, 461,325, 454,337,
                  460,345, 497,352, 573,371, 655,395, 684,403, 678,409, 568,389,
                  485,376, 438,370, 390,371]),
            (17, [472,269, 545,254, 621,240, 644,263, 549,288, 491,302]),
            (17, [310,301, 364,281, 391,342, 363,347, 371,368, 343,370]),
        ])
    if k == 63:
        return polygones(430, 460, [
            (6, [35,66, 192,0, 282,29, 352,101, 303,195, 273,235, 203,267, 121,265, 109,192]),
            (13,[156,4, 216,26, 277,52, 263,90, 254,149, 248,193, 224,218, 172,204, 135,181, 142,102, 144,59]),
        ])
    if k != 24:
        raise ValueError(k)
    return polygones(530, 870, [
        (8, [206,254, 230,184, 273,173, 415,180, 465,213, 482,290, 434,389,
             425,499, 433,702, 439,768, 384,782, 272,781, 196,757, 205,630, 213,467, 219,394]),
        (10, [272,171, 412,176, 387,268, 375,371, 371,440, 350,443, 344,503, 298,496,
              299,454, 305,365, 278,357, 275,273]),
        (17, [208,389, 218,391, 210,468, 216,507, 202,573, 200,727, 165,737,
              165,632, 173,486, 204,472]),
        (17, [437,404, 443,402, 444,460, 460,500, 459,614, 445,717, 432,741,
              427,682, 423,554, 433,528, 435,511, 435,446]),
        (17, [172,733, 230,763, 283,774, 350,778, 416,769, 464,754, 475,811,
              386,821, 260,830, 181,819, 153,800]),
        (12, [123,659, 140,683, 149,690, 162,686, 186,655, 181,696, 182,783, 172,795,
              140,777, 130,755]),
        (12, [442,647, 471,689, 478,698, 485,688, 497,729, 490,771, 462,795, 450,792, 450,732]),
        (7, [186,327, 200,303, 221,340, 256,350, 306,364, 306,408, 244,388, 206,362]),
        (7, [176,398, 190,385, 237,379, 302,386, 302,405, 224,412, 174,419]),
        (7, [350,371, 401,380, 440,371, 466,338, 468,382, 455,400, 480,380, 484,409,
             423,422, 387,419, 350,405]),
        (7, [219,414, 265,426, 302,447, 298,482, 216,447]),
        (7, [351,459, 400,447, 437,423, 435,456, 408,479, 344,479]),
        (7, [151,469, 227,459, 294,466, 296,485, 219,495, 149,501]),
        (7, [348,464, 422,475, 465,472, 484,476, 486,514, 453,506, 401,509, 345,496]),
        (7, [210,495, 258,492, 314,504, 409,525, 455,530, 471,539, 472,574,
             434,561, 369,549, 272,531, 207,523]),
        (7, [154,546, 183,536, 247,538, 311,537, 384,539, 342,559, 231,569, 153,568]),
        (7, [211,573, 230,566, 294,582, 396,597, 457,611, 476,622, 477,651, 426,637,
             306,622, 211,596]),
        (7, [151,628, 159,622, 242,620, 294,610, 337,620, 260,645, 152,656]),
        (7, [335,594, 420,567, 420,605, 378,616]),
        (7, [206,646, 251,648, 349,670, 431,700, 429,730, 337,704, 243,673, 209,662]),
        (7, [199,698, 299,681, 335,702, 251,727, 197,726]),
        (7, [336,668, 428,638, 429,670, 375,685]),
        (7, [164,717, 251,726, 344,731, 433,730, 474,723, 475,750, 449,762,
             367,767, 273,763, 165,754]),
    ])


def grille_profondeur(obj, k, sommets, triangles, intersections):
    """Profondeur de la première intersection. Les trous et les dos restent sans valeur."""
    v, u = obj.pixels_masque(k)
    faces = intersections(k, v, u)
    tri = sommets[triangles[faces]].astype(float)
    normales = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    rayons = obj.directions(k, v, u)
    denom = np.einsum("ij,ij->i", normales, rayons)
    numer = np.einsum("ij,ij->i", normales, tri[:, 0] - obj.C[k])
    ok = (denom < -1e-10) & (faces >= 0)
    z = np.zeros((obj.hauteur, obj.largeur), np.float32)
    z[v[ok], u[ok]] = numer[ok] / denom[ok]
    return z


def nettoyer_peinture(manuelle, touche):
    """Garder la légende de la pose 8. Les quelques restes 5 et 11 non repeints rejoignent la maille."""
    carte = manuelle.copy()
    for ancienne in (5, 11):
        if np.any((carte == ancienne) & touche):
            raise ValueError("la légende de la pose 8 a changé")
        carte[carte == ancienne] = 1
    # Les bords de coups de pinceau ne définissent pas de nouvelles pièces.
    meilleur = np.zeros(carte.shape, np.float32)
    propre = carte.copy()
    for i in np.unique(carte):
        if i == 0:
            continue
        poids = np.where(carte == i, np.where(touche, 1., .78), 0.).astype(np.float32)
        score = ndi.gaussian_filter(poids, 1.15)
        gagne = score > meilleur
        propre[gagne] = i
        np.maximum(meilleur, score, out=meilleur)
    propre[carte == 0] = 0
    return propre


def preparer(obj, source, sommets, triangles, intersections):
    carte = annotation.lire_carte(source / "d4/pose_08.png")
    touche = annotation.lire_carte(source / "d4/pose_08_touche.png")
    if carte is None or touche is None:
        raise ValueError("la pose 8 et son masque de retouches sont nécessaires")
    touche = touche > 0
    if not set(np.unique(carte)).issubset(set(range(len(NOMS) + 1))):
        raise ValueError("étiquette inconnue dans la pose 8")
    if not (carte.shape == touche.shape == (obj.hauteur, obj.largeur)):
        raise ValueError("la pose 8 doit être en pleine résolution d4")
    controle = nettoyer_peinture(carte, touche)
    profondeur = {k: grille_profondeur(obj, k, sommets, triangles, intersections) for k in (8, 24, 63)}
    return controle, touche, profondeur, {k: bandes(obj, k) for k in (0, 34)}, inscription(obj)


def pixels(obj, points, k, zone, profondeur=None):
    ii = np.flatnonzero(zone)
    a, b, d = ((points[ii] - obj.C[k]) @ obj.R[k]).T
    u, v = obj.cx + obj.f*a/d, obj.cy + obj.f*b/d
    if profondeur is not None:
        x = np.clip(np.rint(u).astype(int), 0, obj.largeur-1)
        y = np.clip(np.rint(v).astype(int), 0, obj.hauteur-1)
        ok = (u >= -.5) & (v >= -.5) & (u < obj.largeur-.5) & (v < obj.hauteur-.5)
        ok &= (d > 0) & (profondeur[k][y, x] > 0) & (abs(profondeur[k][y, x] - d) < .64)
        ii, u, v = ii[ok], u[ok], v[ok]
    return ii, u, v


def finitions(obj, points, f, avant):
    x, y, z = chaussure.repere(points)
    # Le retour du lacet dans l'œillet intérieur se voit de profil. De dessus, il cache le bord.
    haut = (x > -13) & (x < 32) & (y > 30) & (z > 20) & (z < 54)
    haut &= ~np.isin(f, [12, 16, 17])
    f[haut] = avant[haut]
    f[(x > -22) & (x < -5.5) & (y > 20) & (y < 32) & (z > 34) & (z < 53)
      & (avant == 8)] = 6

    # À la couture de la languette, séparer recto et verso sur les profils de la tranche.
    for k, zone in [(44, (y > 21) & (x > -20) & (x < 17) & (z > 46)),
                    (0, (y < -12) & (x > -18) & (x < 8) & (z > 43))]:
        ids, u, v = pixels(obj, points, k, zone & np.isin(f, [6, 8]))
        u -= ORIGINES[k][0]
        v -= ORIGINES[k][1]
        if k == 44:
            limite = np.interp(v, [0,20,42,72,113,144,167,196], [610,605,615,633,651,652,647,637])
            dos = (u > limite) | (x[ids] < -7)
        else:
            limite = np.interp(v, [0,45,78,118,152,176,206], [560,551,535,517,505,510,544])
            dos = (u < limite) | (x[ids] < -12.8)
        f[ids] = np.where(dos, 6, 8)

    # La lèvre noire dessine une courbe continue au-dessus de la pièce du talon.
    ids, u, v = pixels(obj, points, 63, (x < -102) & (abs(y) < 26) & (z > -5))
    u -= ORIGINES[63][0]
    v -= ORIGINES[63][1]
    bord = np.interp(u, [80,109,128,145,163,197,225,249,277,309,342,360],
                    [410,387,365,359,368,389,401,403,398,386,380,391])
    ok = (u >= 118) & (u <= 336) & (v <= bord+12)
    val = np.where(v < bord, 6, np.where(avant[ids] == 10, 10, 1))
    milieu = (u >= 163) & (u <= 323) & (v >= bord)
    val[milieu] = 10
    f[ids[ok]] = val[ok]
    # Les bords de la pièce duveteuse doivent rester d'un seul tenant.
    exterieur = (x < -107) & (z < 39) & (avant == 10)
    f[exterieur] = 10


def appliquer(obj, points, avant, guides):
    manuel, touche, zbuf, noirs, marque = guides
    x, y, z = chaussure.repere(points)
    f = avant.copy()
    f[(f == 5) | (f == 11)] = 1
    # Les deux panneaux blancs à bords recourbés et les bandes sont homologues sur les deux flancs.
    for k, zone in [(0, y < -16), (34, y > 25)]:
        ii, u, v = pixels(obj, points, k, zone & (x > -110) & (x < 105) & (z > -42) & (z < 39))
        u -= ORIGINES[k][0]
        v -= ORIGINES[k][1]
        m = chaussure.lire(profils(k), u, v)
        i, j = np.rint(u).astype(int), np.rint(v).astype(int)
        dedans = (i >= 0) & (j >= 0) & (i < noirs[k].shape[1]) & (j < noirs[k].shape[0])
        sombre = np.zeros(len(ii), bool)
        sombre[dedans] = noirs[k][j[dedans], i[dedans]] == 16
        mat = f[ii]
        mat[(m == 12) & np.isin(mat, [1, 4, 9, 10])] = 12
        mat[(m == 17) & (mat == 4)] = 17
        mat[sombre & np.isin(mat, [1, 4, 9])] = 16
        f[ii] = mat

    # Languette et laçage. Ne pas plaquer le recto sur le revers ni le col sur le fond.
    for k, zone in [(24, (x > -16) & (x < 108) & (z > -16) & (x + z > 26)),
                    (63, (x > -21) & (x < 22) & (z > 35))]:
        ii, u, v = pixels(obj, points, k, zone, zbuf)
        u -= ORIGINES[k][0]
        v -= ORIGINES[k][1]
        m = chaussure.lire(profils(k), u, v)
        mat = f[ii]
        if k == 24:
            ok = np.isin(m, [7, 8, 10]) & np.isin(mat, [4, 7, 8, 10, 13, 17])
            ok &= (u < 448) | (v > 449)
            ok &= (u > 177) | (v > 440)
            ok |= (m == 17) & np.isin(mat, [4, 8, 17]) & ((v >= 466) | (mat != 8))
            ok |= (m == 12) & np.isin(mat, [1, 4, 17])
            ok &= (v > 184) | (avant[ii] != 13)
        else:
            ok = (m != 0) & np.isin(mat, [6, 8, 13])
        f[ii[ok]] = m[ok]

    # Les coups de pinceau de la pose 8 priment sur les tracés. Garder les reliefs fins des inscriptions.
    ii, u, v = pixels(obj, points, 8, np.ones(len(points), bool), zbuf)
    i, j = np.rint(u).astype(int), np.rint(v).astype(int)
    m = manuel[j, i]
    peints = touche[j, i]
    # Les portions laissées en place délimitent aussi le pourtour des nouveaux empiècements.
    reperes = (y[ii] < -4) & np.isin(m, [4, 7, 8, 10, 13]) & (f[ii] != 16)
    reperes |= (m == 13) & (z[ii] > 51)
    ok = (peints | reperes) & (m > 0) & ~np.isin(m, [14, 15, 18]) & ~np.isin(avant[ii], [14, 15])
    f[ii[ok]] = m[ok]

    finitions(obj, points, f, avant)
    # La tranche est vue presque de profil en 0 et 44. La pose 63 tranche les deux replis au dos.
    ii, u, v = pixels(obj, points, 63, (z > 39) & (x > -21) & (x < 21) & (f == 8), zbuf)
    u -= ORIGINES[63][0]
    v -= ORIGINES[63][1]
    bord_gauche = np.interp(v, [0,20,45,77,115,148,185,225], [150,116,94,77,69,76,92,116])
    bord_droit = np.interp(v, [0,43,78,108,151,183,213,225], [170,258,291,310,320,317,305,295])
    revers = (v > 0) & (v < 225) & (u >= bord_gauche) & (u <= bord_droit)
    f[ii[revers]] = 6

    # La pointe blanche du renfort se termine au dernier œillet, sous la bande verte.
    ii, u, v = pixels(obj, points, 34, (y > 34) & (x > 64) & (x < 89) & (z > 0) & (z < 17))
    u -= ORIGINES[34][0]
    v -= ORIGINES[34][1]
    bord = np.interp(u, [394,423,453,472,486], [332,316,309,305,296])
    limite = np.interp(v, [303, 309, 328, 341, 348, 360], [471, 474, 457, 455, 479, 480])
    zone = (u >= 398) & (u <= limite) & (v >= bord) & (v < 356) & np.isin(f[ii], [4, 17, 12])
    f[ii[zone]] = 12

    # Entre les deux derniers passages, la bande de feutrine se rétrécit de chaque côté.
    # Sur la tranche relevée, la vue 8 confond le bord du renfort avec le fond de la gorge.
    for interieur in (True, False):
        cote = y > 28 if interieur else y < -12
        ii, u, v = pixels(obj, points, 24, (x > 53) & (x < 89) & cote & (z > -9) & (z < 22))
        u -= ORIGINES[24][0]
        v -= ORIGINES[24][1]
        pont = (v >= 637) & (v < 733) & np.isin(f[ii], [4, 8, 12, 17])
        if interieur:
            pont &= (u >= 427) & (u < 480)
            blanc = np.interp(v, [637, 661, 677, 700, 722], [461, 461, 459, 475, 480])
            vert = np.interp(v, [637, 665, 707, 732], [457, 453, 449, 449])
            bord = np.interp(v, [637, 670, 732], [432, 432, 429])
            val = np.where(u < bord, 8, np.where(u <= vert, 17, np.where(u < blanc, 12, 4)))
        else:
            pont &= (u > 177) & (u <= 202)
            blanc = np.interp(v, [637, 660, 681, 726], [155, 164, 183, 183])
            val = np.where(u <= blanc, 12, np.where(u < 190, 4, np.where(u < 199, 17, 8)))
        f[ii[pont]] = val[pont]

    # Les deux ailettes hautes de la bande restent plaquées contre la languette.
    ii, u, v = pixels(obj, points, 8, (z > 41) & (z < 68) & (y < -5) & (x > -18) & (x < 28), zbuf)
    m = manuel[np.rint(v).astype(int), np.rint(u).astype(int)]
    f[ii[m == 10]] = 10

    # Lettrage de face et symbole en quatre traits. Contraindre aussi la profondeur du devant.
    ii, u, v = pixels(obj, points, 20, (x > -1) & (x < 18) & (z > 64) & (x+z > 74) & (abs(y) < 17))
    i = np.rint((u - ORIGINES[20][0] - 318)*5 + 2).astype(int)
    j = np.rint((v - ORIGINES[20][1] - 32)*5 + 2).astype(int)
    ok = (i >= 0) & (j >= 0) & (i < marque.shape[1]) & (j < marque.shape[0])
    logo = np.zeros(len(f), bool)
    logo[ii[ok]] = marque[j[ok], i[ok]]
    return f, logo


def lisser(f, avant, logo, adj):
    # Le support des inscriptions doit être continu pendant la diffusion.
    f[avant == 14] = 4
    f[avant == 15] = 12
    peau.nettoyer(f, adj, minimum=5200)
    peau.lisser(f, adj, pas=96)
    peau.nettoyer(f, adj, minimum=5800)
    f[avant == 14] = 14
    f[avant == 15] = 15
    f[logo] = 18
    peau.nettoyer(f, adj, minimum=130)
    nettoyer_revers(f, adj)
    return f


def nettoyer_revers(f, adj):
    """Le tissu du recto ne forme pas de pièces enclavées dans la doublure du revers."""
    ids = peau.composantes(f, adj)
    bord = peau.bord(f, adj)
    bord = bord[f[bord] == 8]
    autres = f[adj[bord]]
    garder = np.any((autres != 8) & (autres != 6), axis=1)
    enclaves = np.setdiff1d(ids[bord], ids[bord[garder]])
    f[np.isin(ids, enclaves)] = 6


def combler(carte, photo):
    """Complément en image uniquement. Un rayon sans surface n'est jamais réinjecté dans le scan."""
    trous = carte == 255
    if not np.any(trous):
        return carte
    ids, _ = ndi.label(trous, np.ones((3, 3)))
    grands = trous & (np.bincount(ids.ravel())[ids] >= 160)
    if grands.any():
        # Les grands manques du scan sont dans l'ouverture. Les lacets y passent sous la languette.
        carte[grands] = 6
        region = ndi.find_objects(grands.astype(np.uint8))[0]
        if photo is not None:
            r, g, b = [ndi.gaussian_filter(c.astype(np.float32), 1.15)
                       for c in photo[region].transpose(2, 0, 1)]
            dedans = grands[region]
            ruban = (g > 53) & (b > .57*g) & (r > .78*g) & dedans
            groupes, _ = ndi.label(ruban)
            for i, cadre in enumerate(ndi.find_objects(groupes), 1):
                piece = groupes[cadre] == i
                if piece.sum() < 80:
                    continue
                if np.percentile(g[cadre][piece], 75) < 70:
                    continue
                carte[region][cadre][piece] = 7
            # Le bord du cartouche imprimé peut dépasser le dernier triangle du revers.
            if (carte == 13).any():
                distance = ndi.distance_transform_edt(carte != 13)
                proche = distance[region] < 17
                carte[region][ruban & proche] = 13
                carte[region][dedans & (distance[region] <= 24) & (carte[region] == 7)] = 13

    # Défauts ponctuels du scan. Copier seulement une matière de l'objet.
    petits = carte == 255
    if petits.any():
        ij = ndi.distance_transform_edt((carte == 0) | petits, return_distances=False, return_indices=True)
        carte[petits] = carte[ij[0][petits], ij[1][petits]]
    return carte


def nettoyer_vue(carte):
    """Enlever les poussières dues aux incidences rasantes, sans épaissir les inscriptions."""
    surface = carte > 0
    for _ in range(2):
        residus = np.zeros_like(surface)
        for m in np.unique(carte):
            if m == 0:
                continue
            ids, n = ndi.label(carte == m, np.ones((3, 3)))
            if n > 1:
                tailles = np.bincount(ids.ravel())
                seuil = 3 if m in (14, 15, 18) else 18
                residus |= (ids > 0) & (tailles[ids] < seuil)
        if not residus.any():
            break
        indices = ndi.distance_transform_edt(~surface | residus, return_distances=False, return_indices=True)
        carte[residus] = carte[indices[0][residus], indices[1][residus]]
    return carte


CIBLE = "preannotation_v3"
RELECTURE = "relecture_v3"
ACTIFS = set(range(1, 19)) - {5, 11}
DOUTES = [
    "Les indices 5 et 11 sont conservés dans la légende. La maille 1 les remplace sur les deux flancs et la pointe.",
    "Vérifier la limite entre feutrine et renfort autour du dernier œillet et les plis de la languette.",
    "Le O usé de NANO suit le creux du talon. Le petit signe imprimé près du bout reste avec le renfort.",
    "Certaines portions intérieures et le dessous ne sont pas scannés. Les compléments en image sont repérés séparément.",
]


def verifier(faces, adj):
    if set(np.unique(faces)) != ACTIFS:
        raise ValueError("matières incompatibles avec la relecture")
    ids = peau.composantes(faces, adj)
    tailles = np.bincount(ids)
    if tailles.min() < 250:
        raise ValueError("fragment isolé sur le scan")
    for numero, attendu in [(14, 6), (15, 4), (16, 6), (18, 10)]:
        nombre = len(np.unique(ids[faces == numero]))
        if nombre != attendu:
            raise ValueError(f"{NOMS[numero-1]} a {nombre} composantes au lieu de {attendu}")
    return len(tailles), int(tailles.min())


def generer(obj, source, adj=None):
    if (obj.jeu, obj.nom, obj.tier) != ("martine", "sneakers", "d4"):
        raise ValueError("ces tracés sont réservés au scan sneakers en d4")
    noms = [m["nom"] for m in annotation.materiaux(obj.jeu, obj.nom, source)["materiaux"]]
    if noms != NOMS or source in (CIBLE, RELECTURE):
        raise ValueError("source ou légende incompatible avec la reprise")
    avant = annotation.faces_annotateur(obj.jeu, obj.nom, "preannotation_v2")
    triangles = np.asarray(obj.maillage.faces)
    if len(avant) != len(triangles):
        raise ValueError("maillage incompatible avec la V2")
    depart = annotation.dossier(obj.jeu, obj.nom, source)
    guides = preparer(obj, depart, np.asarray(obj.maillage.vertices), triangles, obj.lancer)
    f = avant.copy()
    logo = np.zeros(len(f), bool)
    for bloc in pa.blocs(obj):
        f[bloc], logo[bloc] = appliquer(obj, pa.centres(obj, bloc), avant[bloc], guides)
    if adj is None:
        adj = peau.voisins(triangles.astype(np.int32, copy=False))
    lisser(f, avant, logo, adj)
    print("Régions et taille minimale", verifier(f, adj))
    return f


def enregistrer(obj, faces, *, destination=CIBLE, methode=None):
    # La légende de l'atelier a des numéros stables, même pour les deux entrées désormais inactives.
    if len(faces) != len(obj.maillage.faces) or set(np.unique(faces)) != ACTIFS:
        raise ValueError("couverture ou légende incorrecte")
    dossier = annotation.dossier(obj.jeu, obj.nom, destination)
    contenu = annotation.materiaux(obj.jeu, obj.nom, destination)
    contenu.update(materiaux=[{"nom": nom, "description": ""} for nom in NOMS],
                   doutes=DOUTES, statut="à relire", ignorer_dos=True, inactifs=[5, 11],
                   methode=methode or "Pose 8 corrigée, profils 0 et 34, laçage 24, revers 63 et lettrage 20. Lissage par arête.")
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "materiaux.json").write_text(json.dumps(contenu, ensure_ascii=False, indent=1), encoding="utf-8")
    np.save(dossier / "materiau_faces.npy", faces)
    np.save(dossier / "faces_eloignees.npy", np.zeros(len(faces), bool))


def exporter_vue(obj, k, brute, image, *, destination=CIBLE, relecture=RELECTURE, completer=None):
    """Deux cartes de départ identiques. La copie de travail n'est créée qu'une fois."""
    masque = obj.masque(k)
    x, y, x1, y1 = Image.fromarray(masque).getbbox()
    recadrage = np.s_[y:y1, x:x1]
    initiale = brute[recadrage].copy()
    manque = brute == 255
    carte = brute.copy()
    remplie = completer(initiale, image, k) if completer else combler(initiale, image)
    carte[recadrage] = nettoyer_vue(remplie)
    if not np.array_equal(carte > 0, masque) or not set(np.unique(carte)).issubset(ACTIFS | {0}):
        raise ValueError(f"pose {k} incomplète")
    dossier = annotation.dossier(obj.jeu, obj.nom, destination)
    nom = f"pose_{k:02d}.png"
    annotation.ecrire_carte(dossier / "complements" / obj.tier / nom, manque)
    annotation.ecrire_carte(dossier / obj.tier / nom, carte)
    vierge = np.zeros_like(carte)
    annotation.ecrire_carte(dossier / obj.tier / f"pose_{k:02d}_touche.png", vierge)
    cible = annotation.chemin_carte(obj.jeu, obj.nom, relecture, obj.tier, k)
    touche = cible.with_name(f"pose_{k:02d}_touche.png")
    if not cible.exists() and not touche.exists():
        annotation.ecrire_carte(cible, carte)
        annotation.ecrire_carte(touche, vierge)
    return carte[recadrage]


def exporter(obj, faces):
    peinture.reprendre_legende(obj.jeu, obj.nom, RELECTURE, CIBLE)
    for k in range(obj.n_poses):
        brute = labels.projeter(obj, faces, k, ignorer_dos=True)
        im = photo(obj, k)
        masque = obj.masque(k)
        x, y, x1, y1 = Image.fromarray(masque).getbbox()
        im[~masque[y:y1, x:x1]] = 0
        exporter_vue(obj, k, brute, (im * 255).astype(np.uint8))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="nom de l'annotation contenant la pose 8 et son masque de retouches")
    args = parser.parse_args()
    objet = Scan(**vars(geometrie.charger("martine", "sneakers", "d4")))
    resultat = generer(objet, args.source)
    enregistrer(objet, resultat)
    exporter(objet, resultat)


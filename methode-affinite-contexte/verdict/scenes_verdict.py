"""Les 9 scènes du verdict gelé, v01 à v09 : formes et matières neuves, une seule bonne réponse par scène.

Le piège, la famille de forme et le nombre de matières de chaque scène sont écrits ici. Tout le reste (dimensions,
rugosités, couleurs, métaux, relief, découpes, orientation) est tiré de `GRAINE`, dans des plages écrites ici. Aucune
valeur n'est retouchée à la main après le tirage.

Deux matières déclarées différentes le sont toujours nettement, selon PROJET.md (« Ce qu'est un matériau ») :
- deux diélectriques lisses ont au moins `ECART_RUGOSITE` d'écart de rugosité Blender
- un métal contre un diélectrique
- deux métaux, un gris et un coloré
- un relief en vrai déplacement, vu par l'image, contre une surface lisse
"""

import colorsys

import numpy as np
from trimesh import Trimesh
from trimesh.ray.ray_pyembree import RayMeshIntersector

import formes as fo
from banc.commun import cameras_banc, normer
from banc.modele import Materiau, Scene, repere
from banc.relief import normales_sommets, rampe
from banc.scenes import bruit_3d
from banc.verifier import rayons_pixels

GRAINE = 20261224
ECART_RUGOSITE = 0.28
RUGOSITES = (0.08, 0.92)
PERIODE_RELIEF_MM = (2.7, 3.6)
PENTE_RELIEF = (0.38, 0.50)
PAS_RELIEF_MM = 0.26
RAMPE_RELIEF_MM = 1.2
ECHANTILLONS_CAVITE = 16384
PART_VISIBLE_MIN = 0.03
PART_DE_FACE_MIN = 0.005
ANGLE_DE_FACE = 25.0
POSE_REFERENCE = 0

# Réflectances à incidence normale, valeurs linéaires usuelles des tables de rendu, non revérifiées en ligne.
METAUX_GRIS = {"aluminium": (0.91, 0.92, 0.92), "nickel": (0.66, 0.61, 0.53)}
METAUX_COLORES = {"cuivre": (0.95, 0.64, 0.54), "bronze": (0.71, 0.43, 0.18)}


def hasard(numero):
    return np.random.default_rng([GRAINE, numero])


def plan_commun():
    """Tirages partagés entre scènes : familles de relief de v05 et v09, couples de métaux de v04 et v09."""
    h = hasard(0)
    return {"reliefs": h.permutation(fo.FAMILLES_RELIEF), "gris": h.permutation(list(METAUX_GRIS)),
            "colores": h.permutation(list(METAUX_COLORES))}


def tirer_rugosites(h, n):
    """n rugosités dans un ordre quelconque, écartées deux à deux d'au moins ECART_RUGOSITE."""
    bas, haut = RUGOSITES
    libre = haut - bas - (n - 1) * ECART_RUGOSITE
    r = bas + np.sort(h.uniform(0, libre, n)) + ECART_RUGOSITE * np.arange(n)
    return [round(float(x), 3) for x in h.permutation(r)]


def tirer_couleurs(h, n, ecart=0.38, clair=(0.45, 0.92), sature=(0.30, 0.85)):
    """n albédos linéaires, écartés deux à deux d'au moins `ecart` en RVB affiché."""
    couleurs = []
    while len(couleurs) < n:
        c = np.array(colorsys.hsv_to_rgb(h.random(), h.uniform(*sature), h.uniform(*clair)))
        if all(np.linalg.norm(c - x) > ecart for x in couleurs):
            couleurs.append(c)
    return np.round(np.array(couleurs) ** 2.2, 3)


def tirer_parts(h, n, minimum):
    """n parts de somme 1, chacune d'au moins `minimum`."""
    return minimum + (1 - n * minimum) * h.dirichlet(np.full(n, 2.0))


def metal(nom, rugosite):
    return Materiau(nom, rugosite=rugosite, metal=1.0, couleur_metal={**METAUX_GRIS, **METAUX_COLORES}[nom])


def dielectrique(r, nom="plastique"):
    return Materiau(f"{nom}_r{round(100 * r):02d}", rugosite=r)


def tirer_azimut(h, v, f, matiere, n_matieres, base, haut, essais=200):
    """Premier azimut tiré au hasard où, à la pose 0, chaque matière couvre au moins PART_VISIBLE_MIN des pixels de
    l'objet, et PART_DE_FACE_MIN avec une normale à moins de ANGLE_DE_FACE degrés de la caméra. Les LED de MARTINE sont
    autour de la caméra : ailleurs, aucun reflet ne peut apparaître et la bonne réponse ne serait pas dans l'image. La
    règle ne regarde que la géométrie, jamais le résultat d'une méthode."""
    cam = cameras_banc("d8")
    x, y = (a.ravel().astype(float) for a in np.meshgrid(np.arange(0, cam.largeur, 3), np.arange(0, cam.hauteur, 3)))
    rayons = rayons_pixels(cam, POSE_REFERENCE, x, y)
    e1, e2 = repere(haut)
    maillage = Trimesh(v, f, process=False)
    moteur = RayMeshIntersector(maillage)
    for _ in range(essais):
        angle = h.uniform(0, 2 * np.pi)
        axes = np.stack([np.cos(angle) * e1 + np.sin(angle) * e2, np.cos(angle) * e2 - np.sin(angle) * e1, haut])
        origine = axes @ (cam.C[POSE_REFERENCE] - base) + [0, 0, v[:, 2].min()]
        d = rayons @ axes.T
        touche = moteur.intersects_first(np.broadcast_to(origine, d.shape), d)
        d, touche = d[touche >= 0], touche[touche >= 0]
        de_face = -(d * maillage.face_normals[touche]).sum(1) > np.cos(np.radians(ANGLE_DE_FACE))
        vus = np.bincount(matiere[touche], minlength=n_matieres)
        faces_camera = np.bincount(matiere[touche[de_face]], minlength=n_matieres)
        if vus.min() >= PART_VISIBLE_MIN * len(touche) and faces_camera.min() >= PART_DE_FACE_MIN * len(touche):
            return angle, axes
    raise RuntimeError(f"aucun azimut ne montre toutes les matières en {essais} essais")


def scene(h, nom, piege, notes, v, f, matiere, couleur, materiaux, base, haut, donne=None, normales=None, **options):
    """Pose l'objet sur le plateau à un azimut tiré au hasard. `donne` : sommets sans relief, mêmes faces."""
    matiere = np.asarray(matiere, int)
    couleur = np.array(couleur, float)
    for i, m in enumerate(materiaux):
        if m.metal:
            couleur[matiere == i] = m.couleur_metal
    angle, axes = tirer_azimut(h, v, f, matiere, len(materiaux), base, haut)
    decalage = base - v[:, 2].min() * haut
    normales = (normales_sommets(v, f) if normales is None else normales) @ axes
    return Scene(nom=nom, piege=piege, sommets=v @ axes + decalage, faces=f, materiau_face=matiere,
                 couleur_face=couleur, materiaux=materiaux, normales_sommets=normales,
                 notes=[*notes, f"graine {GRAINE}, azimut {np.degrees(angle):.1f} degrés"],
                 maillage_donne=None if donne is None else (donne @ axes + decalage, f), **options)


def v01_corne(base, haut):
    """Corne courbe et effilée posée à plat, un bout relevé : trois tronçons de matière, une seule couleur."""
    h = hasard(1)
    ouverture, rayon_axe = np.radians(h.uniform(130, 190)), h.uniform(42, 52)
    rayon, effilement, plat = h.uniform(19, 25), h.uniform(0.25, 0.45), h.uniform(0.78, 0.95)
    bout, montee = h.uniform(2.6, 3.6), h.uniform(8, 20)
    s = (1 - np.cos(np.pi * np.linspace(0, 1, 260))) / 2
    a = ouverture * s
    centre = np.c_[rayon_axe * np.cos(a), rayon_axe * np.sin(a), montee * s ** 2]
    r = rayon * (1 - effilement * s) * (1 - np.abs(2 * s - 1) ** bout) ** (1 / bout)
    radial = np.c_[np.cos(a), np.sin(a), np.zeros(len(a))]
    section = fo.cercle(180)
    anneaux = (centre[:, None] + r[:, None, None] * (section[None, :, :1] * radial[:, None]
                                                     + plat * section[None, :, 1:] * [0.0, 0.0, 1.0]))
    forme = fo.coque(anneaux[1:-1], centre[0], centre[-1])
    parts = tirer_parts(h, 3, 0.24)
    zone = h.permutation(3)[fo.couper_rangs(forme, parts)]
    rugosites = tirer_rugosites(h, 3)
    couleur = tirer_couleurs(h, 1)[0]
    return scene(h, "v01_corne", "même couleur partout, trois matières sur une surface lisse sans arête",
                 [f"corne d'axe courbe sur {np.degrees(ouverture):.0f} degrés, tronçons de {np.round(parts, 2).tolist()} "
                  "de l'aire", f"couleur unique {couleur.tolist()}"],
                 forme.v, forme.f, zone, np.tile(couleur, (len(forme.f), 1)), [dielectrique(x) for x in rugosites],
                 base, haut)


def v02_etoile(base, haut):
    """Tour de trois troncs de pyramide en étoile, emboîtés, à faces planes : une matière, cinq couleurs."""
    h = hasard(2)
    v, f, facette = [], [], []

    def ajouter(sommets, faces, numeros):
        decalage = sum(len(x) for x in v)
        v.append(np.asarray(sommets, float))
        f.append(np.asarray(faces) + decalage)
        facette.append(np.asarray(numeros) + (max(facette[-1]) + 1 if facette else 0))

    rayon, z, dernier = h.uniform(70, 82), 0.0, None
    details = []
    for etage in range(3):
        branches, creux = int(h.integers(5, 8)), h.uniform(0.66, 0.80)
        t = np.pi * np.arange(2 * branches) / branches + h.uniform(0, 2 * np.pi)
        contour = (np.where(np.arange(2 * branches) % 2, creux, 1.0) * rayon)[:, None] * np.c_[np.cos(t), np.sin(t)]
        n = len(contour)
        bas = np.c_[contour, np.full(n, z)]
        if dernier is None:
            dessous = fo.plan_perce(contour, [], z)
            ajouter(dessous.v, dessous.f[:, ::-1], np.zeros(len(dessous.f), int))
        else:
            marche = fo.plan_perce(dernier, [contour], z)
            ajouter(marche.v, marche.f, np.zeros(len(marche.f), int))
        i, j = np.arange(n), (np.arange(n) + 1) % n
        if etage == 2:
            hauteur = h.uniform(42, 56)
            ajouter(np.vstack([bas, [[0, 0, z + hauteur]]]), np.c_[i, j, np.full(n, n)], i)
        else:
            hauteur, reste = h.uniform(26, 38), h.uniform(0.70, 0.88)
            haut_ = np.c_[contour * reste, np.full(n, z + hauteur)]
            ajouter(np.vstack([bas, haut_]), np.stack([np.c_[i, j, n + j], np.c_[i, n + j, n + i]], 1).reshape(-1, 3),
                    np.repeat(i, 2))
            dernier = contour * reste
            rayon = rayon * reste * creux * h.uniform(0.84, 0.93)
        details.append(f"{branches} branches, {hauteur:.0f} mm")
        z += hauteur
    v, f, facette = np.vstack(v), np.vstack(f), np.concatenate(facette)
    couleurs = tirer_couleurs(h, 5)
    choix = h.integers(0, 5, facette.max() + 1)
    r = round(float(h.uniform(0.20, 0.50)), 3)
    return scene(h, "v02_etoile", "objet homogène à arêtes, une seule matière en cinq couleurs",
                 ["trois étages en étoile, du bas vers le haut : " + ", ".join(details),
                  "ombrage plat, une couleur tirée au hasard par facette", "bonne réponse : une seule matière"],
                 v, f, np.zeros(len(f), int), couleurs[choix[facette]], [dielectrique(r, "plastique")], base, haut,
                 lisse=False)


def arcs(h, n, minimum):
    """n arcs d'un tour, bornes croissantes en fraction de tour, chacun d'au moins `minimum`."""
    return np.mod(h.random() + np.cumsum(tirer_parts(h, n, minimum)), 1)


def numero_arc(bornes, t):
    """Arc de chaque paramètre t (fraction de tour). Les arcs suivent l'ordre des bornes."""
    n = len(bornes)
    debut = bornes[-1]
    longueurs = np.mod(bornes - debut, 1)
    longueurs[-1] = 1.0
    return np.minimum(np.searchsorted(longueurs, np.mod(t - debut, 1), side="right"), n - 1)


def v03_noeud(base, haut):
    """Nœud de trèfle en boudin : trois arcs de matière et sept arcs de couleur, découpés indépendamment."""
    h = hasard(3)
    echelle, relief_z = h.uniform(22, 25), h.uniform(0.85, 1.10)
    t = np.linspace(0, 1, 900, endpoint=False)
    a = 2 * np.pi * t
    axe = echelle * np.c_[np.sin(a) + 2 * np.sin(2 * a), np.cos(a) - 2 * np.cos(2 * a), -relief_z * np.sin(3 * a)]
    tangente = normer(np.roll(axe, -1, 0) - np.roll(axe, 1, 0))
    e = normer(np.array([0.0, 0.0, 1.0]) - tangente[:, 2:] * tangente)
    b = np.cross(tangente, e)
    ecart = np.abs(t[:, None] - t[None])
    loin = np.minimum(ecart, 1 - ecart) > 0.12
    distance = np.where(loin, np.linalg.norm(axe[:, None] - axe[None], axis=-1), np.inf).min()
    rayon = min(h.uniform(11.5, 14.5), 0.44 * distance)
    section = fo.cercle(120, rayon)
    forme = fo.coque(axe[:, None] + section[None, :, :1] * b[:, None] + section[None, :, 1:] * e[:, None], boucle=True)
    milieu = (forme.rang + 0.5) / len(t)
    while True:
        bornes_m, bornes_c = arcs(h, 3, 0.24), arcs(h, 7, 0.09)
        suite = h.integers(0, 4, 7)
        if np.any(suite == np.roll(suite, 1)):
            continue
        matiere, couleur = numero_arc(bornes_m, milieu), suite[numero_arc(bornes_c, milieu)]
        table = np.zeros((3, 4))
        np.add.at(table, (matiere, couleur), 1 / len(milieu))
        if np.all((table > 0.04).sum(1) >= 2) and np.all((table > 0.04).sum(0) >= 2):
            break
    couleurs = tirer_couleurs(h, 4)
    matiere = h.permutation(3)[matiere]
    return scene(h, "v03_noeud", "couleurs et matières qui se croisent sur un objet percé",
                 [f"nœud de trèfle, boudin de {rayon:.1f} mm de rayon, brins à {distance:.0f} mm au plus près",
                  "trois arcs de matière et sept arcs de couleur, bornes indépendantes",
                  "chaque matière porte au moins deux couleurs, chaque couleur au moins deux matières",
                  f"part de longueur par matière (lignes, avant permutation) et couleur : {np.round(table, 2).tolist()}"],
                 forme.v, forme.f, matiere, couleurs[couleur], [dielectrique(x) for x in tirer_rugosites(h, 3)], base,
                 haut)


def v04_colonne(base, haut):
    """Colonne torse à lobes, coiffée d'un dôme : deux métaux de couleurs différentes à même rugosité et un plastique."""
    h, commun = hasard(4), plan_commun()
    lobes, creux = int(h.integers(3, 6)), h.uniform(0.08, 0.15)
    torsion, rayon, hauteur = np.radians(h.uniform(60, 140)), h.uniform(38, 46), h.uniform(105, 130)
    pied, taille = h.uniform(0.80, 0.95), h.uniform(0.72, 0.86)
    dome = rayon * h.uniform(0.7, 0.95)
    z = np.linspace(6, hauteur - dome, 160)
    q = (z - 6) / (hauteur - dome - 6)
    cote = pied + (1 - pied) * q - (1 - taille) * np.sin(np.pi * q) ** 2 * 0.8
    profil = np.vstack([fo.ligne([[0.5, 0], [rayon * pied - 6, 0]], 2.0),
                        fo.conge((rayon * pied - 6, 6), 6, -90, 0)[1:-1],
                        np.c_[rayon * cote, z],
                        np.c_[rayon * np.cos(np.linspace(0, np.pi / 2, 70)),
                              hauteur - dome + dome * np.sin(np.linspace(0, np.pi / 2, 70))][1:-1]])
    n = 300
    phi = np.linspace(0, 2 * np.pi, n, endpoint=False)
    tour = torsion * profil[:, 1:] / hauteur
    r = profil[:, :1] * (1 + creux * np.cos(lobes * (phi[None] - tour)))
    anneaux = np.stack([r * np.cos(phi), r * np.sin(phi), np.broadcast_to(profil[:, 1:], r.shape)], -1)
    forme = fo.coque(anneaux, [0, 0, 0], [0, 0, hauteur])
    parts = tirer_parts(h, 3, 0.26)
    zone = h.permutation(3)[fo.couper_rangs(forme, parts)]
    r_metal, r_plastique = round(float(h.uniform(0.20, 0.42)), 3), round(float(h.uniform(0.10, 0.85)), 3)
    couleur = tirer_couleurs(h, 1)[0]
    gris, colore = str(commun["gris"][0]), str(commun["colores"][0])
    return scene(h, "v04_colonne", "deux métaux de couleurs différentes à même rugosité, et un plastique",
                 [f"colonne torse à {lobes} lobes, {hauteur:.0f} mm de haut, coupée en trois étages de "
                  f"{np.round(parts, 2).tolist()} de l'aire, du bas vers le haut",
                  f"{gris} et {colore} à rugosité {r_metal} : deux matériaux, la couleur du reflet compte (Q14)"],
                 forme.v, forme.f, zone, np.tile(couleur, (len(forme.f), 1)),
                 [metal(gris, r_metal), metal(colore, r_metal), dielectrique(r_plastique)], base, haut)


def v05_berlingot(base, haut):
    """Prisme couché à section triangulaire arrondie : une bande en relief fin, même couleur et même rugosité partout."""
    h, commun = hasard(5), plan_commun()
    rayon, arrondi, longueur = h.uniform(43, 51), h.uniform(9, 13), h.uniform(118, 145)
    t = np.radians([90, 210, 330])
    brut = fo.polygone_arrondi(1.25 * rayon * np.c_[np.cos(t), np.sin(t)], arrondi, 2000)[1]
    n = int(np.ceil(brut / PAS_RELIEF_MM))
    section, perimetre = fo.polygone_arrondi(1.25 * rayon * np.c_[np.cos(t), np.sin(t)], arrondi, n)
    apotheme = np.linalg.norm(section, axis=1).min()
    part = h.uniform(0.42, 0.55)
    bout = 8.0
    libre = longueur - 2 * bout - part * longueur - 16
    x0 = bout + 8 + h.uniform(0, 1) * libre
    x1 = x0 + part * longueur
    milieu = np.concatenate([fo.ligne([[bout, 0], [x0, 0]], 1.2)[:, 0], fo.ligne([[x0, 0], [x1, 0]], PAS_RELIEF_MM)[1:, 0],
                             fo.ligne([[x1, 0], [longueur - bout, 0]], 1.2)[1:, 0]])
    angles = np.radians(np.linspace(0, 90, 10))
    e_bout, x_bout = 1 - bout * (1 - np.sin(angles)) / apotheme, bout * (1 - np.cos(angles))
    fond = np.linspace(0.02, e_bout[0], 12)[:-1]
    echelle = np.concatenate([fond, e_bout[:-1], np.ones(len(milieu)), e_bout[:-1][::-1], fond[::-1]])
    x = np.concatenate([np.zeros(len(fond)), x_bout[:-1], milieu, longueur - x_bout[:-1][::-1],
                        np.full(len(fond), longueur)])
    anneaux = np.stack([np.broadcast_to(x[:, None] - longueur / 2, (len(x), n)), echelle[:, None] * section[None, :, 0],
                        echelle[:, None] * section[None, :, 1]], -1)
    forme = fo.coque(anneaux, [-longueur / 2, 0, 0], [longueur / 2, 0, 0])
    x_anneau = np.r_[x, 0, longueur]
    x_face = x_anneau[np.clip(forme.rang, 0, len(x) - 2)] / 2 + x_anneau[np.clip(forme.rang, 0, len(x) - 2) + 1] / 2
    bande = (x_face > x0) & (x_face < x1)
    x_sommet = np.r_[np.repeat(x, n), 0, longueur]
    u = np.r_[np.tile(np.arange(n) * perimetre / n, len(x)), 0, 0]
    periode, pente = h.uniform(*PERIODE_RELIEF_MM), h.uniform(*PENTE_RELIEF)
    famille = str(commun["reliefs"][0])
    hauteur, creux, periode = fo.relief(famille, periode, pente, u, x_sommet - x0, perimetre)
    hauteur = hauteur * rampe(np.minimum(x_sommet - x0, x1 - x_sommet), RAMPE_RELIEF_MM)
    lisse = forme.v
    exact = lisse + hauteur[:, None] * normales_sommets(lisse, forme.f)
    r = round(float(h.uniform(0.35, 0.75)), 3)
    couleur = tirer_couleurs(h, 1)[0]
    return scene(h, "v05_berlingot", "relief fin contre surface lisse, à même couleur et même rugosité",
                 [f"prisme couché de {longueur:.0f} mm, bande en relief sur {part:.0%} de la longueur",
                  f"relief « {famille} » en vrai déplacement, période {periode:.2f} mm, {creux:.2f} mm crête à creux, "
                  f"ramené à zéro sur {RAMPE_RELIEF_MM} mm au bord", "le maillage donné n'a pas le relief"],
                 exact, forme.f, bande, np.tile(couleur, (len(forme.f), 1)),
                 [Materiau("lisse", rugosite=r), Materiau("relief", rugosite=r)], base, haut, donne=lisse)


def v06_ramequin(base, haut):
    """Récipient clair à section carrée arrondie et parois évasées : dedans et dehors en deux matières."""
    h = hasard(6)
    demi, rapport, exposant = h.uniform(58, 68), h.uniform(0.80, 1.0), h.uniform(3.0, 5.0)
    pied, hauteur, paroi = h.uniform(0.72, 0.86), h.uniform(48, 62), h.uniform(5, 7)
    section = fo.superellipse(1.0, rapport, exposant, 480)
    r0, r1, m = demi * pied, demi - paroi / 2, paroi / 2
    fond = 10.0
    dehors = np.vstack([fo.ligne([[0.5, 0], [r0 - 8, 0]], 2.0), fo.conge((r0 - 8, 8), 8, -90, -8)[1:],
                        fo.ligne([[r0 + 0.2, 8], [demi, hauteur - m]], 1.0)[1:]])
    levre = fo.conge((r1, hauteur - m), m, 0, 180, 13)[1:]
    dedans = np.vstack([fo.ligne([[demi - paroi, hauteur - m], [r0 - paroi, paroi + fond]], 1.0)[1:],
                        fo.conge((r0 - paroi - fond, paroi + fond), fond, 0, -90, 12)[1:],
                        fo.ligne([[r0 - paroi - fond, paroi], [0.5, paroi]], 1.0)[1:]])
    profil = np.vstack([dehors, levre, dedans])
    forme = fo.coque(fo.tourner(profil, section), [0, 0, 0], [0, 0, paroi])
    interieur = forme.rang >= len(dehors) + len(levre) - 1
    rugosites = tirer_rugosites(h, 2)
    couleur = np.round(h.uniform(0.70, 0.78) * np.array([1.0, *np.sort(h.uniform(0.86, 0.99, 2))[::-1]]), 3)
    return scene(h, "v06_ramequin", "cavité claire à deux matières de même couleur, avec inter-réflexions",
                 [f"récipient de {2 * demi:.0f} x {2 * demi * rapport:.0f} x {hauteur:.0f} mm, paroi de {paroi:.1f} mm",
                  "dehors et lèvre d'une matière, dedans de l'autre", f"couleur unique {couleur.tolist()}"],
                 forme.v, forme.f, interieur, np.tile(couleur, (len(forme.f), 1)),
                 [dielectrique(rugosites[0], "dehors"), dielectrique(rugosites[1], "dedans")], base, haut,
                 echantillons=ECHANTILLONS_CAVITE)


def v07_arche(base, haut):
    """Arche debout à section rectangulaire arrondie, veinée comme un bois : une matière, rugosité et teinte variables."""
    h = hasard(7)
    rayon, epaisseur, largeur = h.uniform(43, 54), h.uniform(22, 28), h.uniform(32, 42)
    jambe, coin = h.uniform(12, 24), h.uniform(5, 8)
    n = 220
    rectangle = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * [epaisseur / 2, largeur / 2]
    section = fo.polygone_arrondi(rectangle, coin, n)[0]
    a = np.linspace(0, np.pi, 180)
    axe = np.vstack([fo.ligne([[rayon, 0], [rayon, jambe]], 1.0)[:-1],
                     np.c_[rayon * np.cos(a), jambe + rayon * np.sin(a)],
                     fo.ligne([[-rayon, jambe], [-rayon, 0]], 1.0)[1:]])
    dehors = np.vstack([np.tile([1.0, 0.0], (len(axe) - len(a) - (len(axe) - len(a)) // 2, 1)),
                        np.c_[np.cos(a), np.sin(a)], np.tile([-1.0, 0.0], ((len(axe) - len(a)) // 2, 1))])
    ailes = np.concatenate([np.linspace(0.05, 0.95, 10), np.ones(len(axe)), np.linspace(0.95, 0.05, 10)])
    axe = np.vstack([np.repeat(axe[:1], 10, 0), axe, np.repeat(axe[-1:], 10, 0)])
    dehors = np.vstack([np.repeat(dehors[:1], 10, 0), dehors, np.repeat(dehors[-1:], 10, 0)])
    plan = axe[:, None] + ailes[:, None, None] * section[None, :, :1] * dehors[:, None]
    anneaux = np.stack([plan[..., 0], ailes[:, None] * section[None, :, 1], plan[..., 1]], -1)
    forme = fo.coque(anneaux, [axe[0, 0], 0, 0], [axe[-1, 0], 0, 0])
    source, f = fo.separer_aretes(forme.v, forme.f)
    v = forme.v[source]
    direction = normer(h.normal(size=3))
    periode, centre = h.uniform(9, 14), h.normal(size=3) * 25
    p = v - centre
    distance = np.linalg.norm(p - (p @ direction)[:, None] * direction, axis=1)
    phase = 2 * np.pi * distance / periode + 0.9 * bruit_3d(v, int(h.integers(1, 10000)), longueurs=(28.0, 55.0))
    veine = 0.5 + 0.5 * np.cos(phase)
    milieu, demi_ecart = h.uniform(0.40, 0.55), h.uniform(0.09, 0.115)
    rugosite = milieu + demi_ecart * (2 * veine - 1)
    couleur = tirer_couleurs(h, 1)[0]
    sommets_couleur = couleur * (1 - h.uniform(0.35, 0.50) * veine[:, None])
    return scene(h, "v07_arche", "une seule matière dont la rugosité et la teinte varient par veines (Q15)",
                 [f"arche de {2 * rayon + epaisseur:.0f} mm de large et {rayon + jambe + epaisseur / 2:.0f} mm de haut",
                  f"rugosité {milieu - demi_ecart:.3f} à {milieu + demi_ecart:.3f}, veines de {periode:.1f} mm de période",
                  "l'écart total de rugosité reste sous 0,25, bonne réponse : une seule matière"],
                 v, f, np.zeros(len(f), int), sommets_couleur[f].mean(1),
                 [Materiau("matiere_veinee", rugosite=round(float(milieu), 3), rugosite_variable=True)], base, haut,
                 rugosite_coin=rugosite[f], couleur_coin=sommets_couleur[f])


class Assemblage:
    """Pièces posées les unes sur les autres. Les plans sont percés sous chaque pièce : aucune face cachée au contact."""

    def __init__(self):
        self.v, self.f, self.matiere, self.piece, self.compte = [], [], [], [], 0

    def ajouter(self, forme, matiere, piece):
        self.v.append(forme.v)
        self.f.append(forme.f + self.compte)
        self.matiere.append(np.broadcast_to(matiere, len(forme.f)))
        self.piece.append(np.full(len(forme.f), piece))
        self.compte += len(forme.v)

    def rendre(self):
        return np.vstack(self.v), np.vstack(self.f), np.concatenate(self.matiere), np.concatenate(self.piece)


def v08_flacon(base, haut):
    """Flacon : socle rond, corps prismatique, bague de métal minoritaire, bouchon renflé de la couleur du corps."""
    h = hasard(8)
    cotes, rayon = int(h.integers(5, 9)), h.uniform(36, 42)
    h_socle, h_corps, chanfrein = h.uniform(9, 13), h.uniform(46, 60), h.uniform(4, 6)
    r_bague, h_bouchon = h.uniform(17, 20), h.uniform(32, 42)
    r_col = r_bague - h.uniform(2.5, 4)
    r_boule = r_bague + h.uniform(3, 7)
    cible = h.uniform(0.035, 0.09)
    angle = np.pi * np.arange(cotes) / cotes * 2
    corps = rayon * np.c_[np.cos(angle), np.sin(angle)]
    contour = np.vstack([fo.ligne([p, q], 2.0)[:-1] for p, q in zip(corps, np.roll(corps, -1, 0))])
    r_socle = rayon + h.uniform(5, 8)
    apotheme = rayon * np.cos(np.pi / cotes)
    c = fo.cercle(240)

    def monter(h_bague):
        a = Assemblage()
        profil = np.vstack([fo.ligne([[1, 0], [r_socle, 0]], 2.0), fo.ligne([[r_socle, 0], [r_socle, h_socle - 4]], 1.0)[1:],
                            fo.conge((r_socle - 4, h_socle - 4), 4, 0, 90)[1:]])
        a.ajouter(fo.coque(fo.tourner(profil, c), [0, 0, 0]), 0, 0)
        a.ajouter(fo.plan_perce((r_socle - 4) * c, [contour], h_socle), 0, 0)
        z = h_socle + h_corps
        reduit = 1 - chanfrein / apotheme
        profil = np.vstack([fo.ligne([[1, h_socle], [1, z - chanfrein]], 1.5),
                            fo.ligne([[1, z - chanfrein], [reduit, z]], 1.0)[1:]])
        a.ajouter(fo.coque(fo.tourner(profil, contour)), 1, 1)
        a.ajouter(fo.plan_perce(reduit * contour, [r_bague * c], z), 1, 1)
        t = np.linspace(0, np.pi, 24)
        profil = np.c_[r_bague + 0.22 * h_bague * np.sin(t), z + h_bague * (1 - np.cos(t)) / 2]
        a.ajouter(fo.coque(fo.tourner(profil, c)), 2, 2)
        z += h_bague
        a.ajouter(fo.plan_perce(r_bague * c, [r_col * c], z), 2, 2)
        debut = np.arcsin(r_col / r_boule)
        t = np.linspace(debut, np.pi, 90)[:-1]
        profil = np.c_[r_boule * np.sin(t), z + h_bouchon * (np.cos(debut) - np.cos(t)) / (np.cos(debut) + 1)]
        a.ajouter(fo.coque(fo.tourner(profil, c), None, [0, 0, z + h_bouchon]), 3, 3)
        return a.rendre()

    def part(h_bague):
        v, f, matiere, _ = monter(h_bague)
        a = fo.aires(v, f)
        return a[matiere == 2].sum() / a.sum()

    bas, haut_ = 2.0, 40.0
    for _ in range(12):
        milieu = (bas + haut_) / 2
        bas, haut_ = (milieu, haut_) if part(milieu) < cible else (bas, milieu)
    v, f, matiere, _ = monter(bas)
    source, f = fo.separer_aretes(v, f)
    v = v[source]
    r = tirer_rugosites(h, 3)
    couleurs = tirer_couleurs(h, 2)
    nom = str(h.choice([*METAUX_GRIS, *METAUX_COLORES]))
    return scene(h, "v08_flacon", "matière minoritaire sur un objet assemblé, corps et bouchon de même couleur",
                 [f"socle, corps à {cotes} pans, bague de {nom} haute de {bas:.1f} mm ({part(bas):.3f} de l'aire), bouchon",
                  "le corps et le bouchon ont la même couleur et pas la même matière"],
                 v, f, matiere, couleurs[np.array([0, 1, 0, 1])][matiere],
                 [dielectrique(r[0], "socle"), dielectrique(r[1], "corps"),
                  metal(nom, round(float(h.uniform(0.20, 0.42)), 3)), dielectrique(r[2], "bouchon")], base, haut)


def v09_jeu(base, haut):
    """Plateau de jeu : une dalle et cinq pièces. Trois plastiques lisses, un relief fin et deux métaux."""
    h, commun = hasard(9), plan_commun()
    r_place, h_dalle = h.uniform(41, 44), h.uniform(10, 14)
    demi = r_place + h.uniform(26, 29)
    lisses = h.permutation(3)
    a, places = Assemblage(), h.permutation(5)
    phase = h.uniform(0, 2 * np.pi)
    centres = [r_place * np.array([np.cos(x), np.sin(x)]) for x in phase + 2 * np.pi * places / 5 + h.uniform(-0.06, 0.06, 5)]
    trous = []

    def poser(profil, section, k, matiere, piece, pole):
        trous.append(profil[0][0] * section + centres[k])
        forme = fo.coque(fo.tourner(profil, section) + [*centres[k], h_dalle], None, [*centres[k], h_dalle + pole])
        a.ajouter(forme, matiere, piece)
        return forme

    # Cylindre en relief (matière 3), coiffé d'une calotte lisse dans une des trois matières lisses.
    r, hh, calotte = h.uniform(17, 19.5), h.uniform(28, 38), h.uniform(9, 13)
    n = int(np.ceil(2 * np.pi * r / PAS_RELIEF_MM))
    mur = fo.ligne([[r, 0], [r, hh]], PAS_RELIEF_MM)
    t = np.linspace(0, np.pi / 2, 40)[1:-1]
    profil = np.vstack([mur, np.c_[r * np.cos(t), hh + calotte * np.sin(t)]])
    forme = fo.coque(fo.tourner(profil, fo.cercle(n)) + [*centres[0], h_dalle], None,
                     [*centres[0], h_dalle + hh + calotte])
    trous.append(fo.cercle(n, r) + centres[0])
    a.ajouter(forme, np.where(forme.rang < len(mur) - 1, 3, lisses[0]), 1)
    n_relief, sommets_relief = len(mur) * n, len(forme.v)

    # Cône tronqué à pointe arrondie.
    r, hh, pointe = h.uniform(16, 19), h.uniform(42, 54), h.uniform(4, 6)
    pente = np.arctan2(r - pointe, hh - pointe)
    profil = np.vstack([fo.ligne([[r, 0], [pointe * np.cos(pente), hh - pointe + pointe * np.sin(pente)]], 0.8),
                        fo.conge((0, hh - pointe), pointe, np.degrees(pente), 88, 10)[1:]])
    poser(profil, fo.cercle(180), 1, lisses[1], 2, hh)

    # Cube aux arêtes arrondies.
    cote, hh, coin = h.uniform(14, 16), h.uniform(26, 34), h.uniform(3.5, 5)
    biais = h.uniform(0, np.pi / 2)
    carre = cote * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    section = fo.polygone_arrondi(carre, coin, 200)[0] / cote
    section = section @ np.array([[np.cos(biais), np.sin(biais)], [-np.sin(biais), np.cos(biais)]])
    profil = np.vstack([fo.ligne([[cote, 0], [cote, hh - 3]], 1.0), fo.conge((cote - 3, hh - 3), 3, 0, 90)[1:],
                        fo.ligne([[cote - 3, hh], [0.5, hh]], 1.0)[1:]])
    poser(profil, section, 2, lisses[2], 3, hh)

    # Dôme et œuf en métal.
    metaux = h.permutation(2) + 4
    r, hh = h.uniform(17, 20), h.uniform(17, 24)
    t = np.linspace(0, np.pi / 2, 50)[:-1]
    poser(np.c_[r * np.cos(t), hh * np.sin(t)], fo.cercle(180), 3, metaux[0], 4, hh)
    r, hh, assise = h.uniform(16, 19), h.uniform(36, 46), h.uniform(0.55, 0.70)
    t = np.linspace(np.arcsin(assise), np.pi, 80)[:-1]
    z = (np.cos(t[0]) - np.cos(t)) / (np.cos(t[0]) + 1)
    poser(np.c_[r * np.sin(t) * (1 + 0.12 * np.cos(t)), hh * z], fo.cercle(180), 4, metaux[1], 5, hh)

    # Dalle carrée arrondie, percée sous chaque pièce.
    carre = demi * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    contour = fo.polygone_arrondi(carre, h.uniform(20, 32), 420)[0]
    haut_dalle = 1 - 3 / demi
    profil = np.vstack([fo.ligne([[0.02, 0], [1, 0]], 0.04), fo.ligne([[1, 0], [1, h_dalle - 3]], 1.0)[1:],
                        np.c_[1 - 3 / demi * (1 - np.cos(np.radians(np.linspace(0, 90, 7)))),
                              h_dalle - 3 + 3 * np.sin(np.radians(np.linspace(0, 90, 7)))][1:]])
    matiere_dalle = int(h.integers(0, 3))
    a.ajouter(fo.coque(fo.tourner(profil, contour), [0, 0, 0]), matiere_dalle, 0)
    a.ajouter(fo.plan_perce(haut_dalle * contour, trous, h_dalle), matiere_dalle, 0)

    v, f, matiere, piece = a.rendre()
    source, f = fo.separer_aretes(v, f)
    lisse = v[source]
    # Relief : le cylindre est la première pièce, ses sommets de mur sont les n_relief premiers.
    famille = str(commun["reliefs"][1])
    mur_z = np.repeat(mur[:, 1], n)
    tour = 2 * np.pi * mur[0, 0]
    hauteur_mur, creux, periode = fo.relief(famille, h.uniform(*PERIODE_RELIEF_MM), h.uniform(*PENTE_RELIEF),
                                            np.tile(np.arange(n) * tour / n, len(mur)), mur_z, tour)
    hauteur = np.zeros(len(v))
    hauteur[:n_relief] = hauteur_mur * rampe(np.minimum(mur_z, mur[-1, 1] - mur_z), RAMPE_RELIEF_MM)
    exact = lisse + hauteur[source][:, None] * normales_sommets(lisse, f)

    r = tirer_rugosites(h, 3)
    couleurs = tirer_couleurs(h, 3)
    palette = np.array([0, 0, 1, 2, 0, 0])
    palette[0] = h.integers(0, 3)
    r_relief = r[int(lisses[0])]
    r_metal = [round(float(x), 3) for x in h.uniform(0.20, 0.42, 2)]
    gris, colore = str(commun["gris"][1]), str(commun["colores"][1])
    return scene(h, "v09_jeu", "objet assemblé à six matières : trois plastiques, un relief fin, deux métaux",
                 ["dalle percée sous cinq pièces : cylindre en relief à calotte lisse, cône, cube arrondi, dôme, œuf",
                  f"relief « {famille} » en vrai déplacement, période {periode:.2f} mm, {creux:.2f} mm crête à creux",
                  "le mur en relief a la rugosité et la couleur de sa calotte lisse",
                  f"la dalle a la matière lisse {matiere_dalle + 1}, sa couleur est celle d'une des trois pièces lisses"],
                 exact, f, matiere, couleurs[palette[piece]],
                 [*(dielectrique(x) for x in r), Materiau("relief", rugosite=r_relief), metal(gris, r_metal[0]),
                  metal(colore, r_metal[1])], base, haut, donne=lisse)


SCENES_VERDICT = {s.__name__: s for s in (v01_corne, v02_etoile, v03_noeud, v04_colonne, v05_berlingot, v06_ramequin,
                                          v07_arche, v08_flacon, v09_jeu)}

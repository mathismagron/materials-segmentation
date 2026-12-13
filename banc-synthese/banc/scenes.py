"""Description des scènes du banc : géométrie exacte, matériau et couleur de chaque face, paramètres des matériaux.

Le monde est le repère de `martine/rock/gt/gt.ply`, en mm. Chaque scène reçoit `base`, le point du plateau sous le
centre de `rock`, et `haut`, l'axe du plateau tournant. Elle renvoie une `Scene`.
"""

from dataclasses import dataclass, field

import numpy as np
import trimesh

from banc.commun import normer


@dataclass
class Materiau:
    nom: str
    modele: str = "principled"
    rugosite: float = 0.5
    metal: float = 0.0
    couleur_metal: tuple = (0.0, 0.0, 0.0)
    ior: float = 1.5
    niveau_speculaire: float = 0.5
    rugosite_variable: bool = False


@dataclass
class Scene:
    nom: str
    piege: str
    sommets: np.ndarray
    faces: np.ndarray
    materiau_face: np.ndarray
    couleur_face: np.ndarray
    materiaux: list
    normales_sommets: np.ndarray | None = None
    lisse: bool = True
    notes: list = field(default_factory=list)
    couleur_coin: np.ndarray | None = None
    rugosite_coin: np.ndarray | None = None


def repere(haut):
    """Deux vecteurs horizontaux qui complètent l'axe du plateau."""
    e1 = normer(np.cross(haut, [1.0, 0.0, 0.0] if abs(haut[0]) < 0.9 else [0.0, 1.0, 0.0]))
    return e1, np.cross(haut, e1)


def sphere(base, haut, rayon, subdivisions=6):
    s = trimesh.creation.icosphere(subdivisions=subdivisions, radius=rayon)
    centre = base + rayon * haut
    return np.asarray(s.vertices) + centre, np.asarray(s.faces), centre


def couper(sommets, faces, point, normale):
    """Coupe exacte le long d'un plan : les faces traversées sont redécoupées, aucune n'est à cheval."""
    m = trimesh.Trimesh(sommets, faces, process=False)
    a = trimesh.intersections.slice_mesh_plane(m, normale, point, cap=False)
    b = trimesh.intersections.slice_mesh_plane(m, -normale, point, cap=False)
    tout = trimesh.util.concatenate([a, b])
    tout.merge_vertices(digits_vertex=6)
    cote = (tout.triangles_center - point) @ normale > 0
    return np.asarray(tout.vertices), np.asarray(tout.faces), cote


RAYON_SPHERE = 50.0


def s00_sphere_mate(base, haut):
    v, f, centre = sphere(base, haut, RAYON_SPHERE)
    return Scene(
        nom="s00_sphere_mate", piege="contrôle radiométrique", sommets=v, faces=f,
        materiau_face=np.zeros(len(f), int), couleur_face=np.tile([0.5, 0.5, 0.5], (len(f), 1)),
        materiaux=[Materiau("lambert_gris", modele="lambert", rugosite=1.0, niveau_speculaire=0.0)],
        normales_sommets=normer(v - centre),
        notes=["Lambert pur (Diffuse BSDF, rugosité 0), albédo 0,5, pour comparer au calcul analytique"],
    )


def s00_sphere_brillante(base, haut):
    v, f, centre = sphere(base, haut, RAYON_SPHERE)
    return Scene(
        nom="s00_sphere_brillante", piege="contrôle des reflets", sommets=v, faces=f,
        materiau_face=np.zeros(len(f), int), couleur_face=np.tile([0.3, 0.3, 0.3], (len(f), 1)),
        materiaux=[Materiau("vernis", rugosite=0.05)],
        normales_sommets=normer(v - centre),
        notes=["vernis brillant gris, analogue de la sphère brillante de calibration"],
    )


def s01_sphere_coupee(base, haut):
    v, f, centre = sphere(base, haut, RAYON_SPHERE)
    e1, _ = repere(haut)
    normale = normer(np.cos(np.radians(40)) * haut + np.sin(np.radians(40)) * e1)
    v, f, cote = couper(v, f, centre, normale)
    couleur = [0.45, 0.30, 0.20]
    return Scene(
        nom="s01_sphere_coupee", piege="1 : deux matières sur une surface lisse, frontière sans arête",
        sommets=v, faces=f, materiau_face=cote.astype(int), couleur_face=np.tile(couleur, (len(f), 1)),
        materiaux=[Materiau("plastique_mat", rugosite=0.7), Materiau("plastique_brillant", rugosite=0.15)],
        normales_sommets=normer(v - centre),
        notes=["plan de coupe passant par le centre, incliné de 40 degrés sur l'axe du plateau",
               "même couleur de base des deux côtés"],
    )


def poser(local, base, haut):
    """Coordonnées locales (e1, e2, haut) vers le monde, l'objet posé sur le plateau au-dessus de `base`."""
    e1, e2 = repere(haut)
    monde = local[:, :1] * e1 + local[:, 1:2] * e2 + local[:, 2:3] * haut
    return base + monde - (monde @ haut).min() * haut


def bosselee(base, haut, axes, graine, subdivisions=6, amplitude=0.05):
    """Ellipsoïde déformé par une somme de quelques ondes lentes sur la sphère : une forme lisse, sans arête."""
    s = trimesh.creation.icosphere(subdivisions=subdivisions, radius=1.0)
    d = np.asarray(s.vertices)
    hasard = np.random.default_rng(graine)
    rayon = np.ones(len(d))
    for _ in range(8):
        u = normer(hasard.normal(size=3))
        rayon += amplitude * np.cos(2 * np.pi * hasard.uniform(0.5, 1.4) * (d @ u) + hasard.uniform(0, 2 * np.pi))
    local = d * rayon[:, None] * np.asarray(axes)
    return poser(local, base, haut), np.asarray(s.faces)


def couper_plusieurs(v, f, plans):
    """Coupes exactes par plusieurs plans (point, normale). Renvoie le côté de chaque face pour chaque plan."""
    for point, normale in plans:
        v, f, _ = couper(v, f, point, normale)
    centres = v[f].mean(1)
    cotes = np.stack([(centres - point) @ normale > 0 for point, normale in plans], 1)
    return v, f, cotes


def seuil_aire(v, f, direction, fraction):
    """Décalage h tel que les faces où centre·direction > h couvrent `fraction` de l'aire."""
    m = trimesh.Trimesh(v, f, process=False)
    proj = m.triangles_center @ direction
    ordre = np.argsort(-proj)
    cumul = np.cumsum(m.area_faces[ordre]) / m.area
    return proj[ordre][np.searchsorted(cumul, fraction)]


def fraction_aire(v, f, selection):
    m = trimesh.Trimesh(v, f, process=False)
    return float(m.area_faces[selection].sum() / m.area)


def normales(v, f):
    return np.asarray(trimesh.Trimesh(v, f, process=False).vertex_normals)


def bruit_3d(p, graine, longueurs=(4.0, 9.0, 20.0), ondes=64):
    """Bruit lisse à moyenne nulle et écart type 1, somme d'ondes planes à plusieurs échelles (mm)."""
    hasard = np.random.default_rng(graine)
    total = np.zeros(len(p))
    for longueur in longueurs:
        for _ in range(ondes):
            u = normer(hasard.normal(size=3))
            total += np.cos(2 * np.pi * (p @ u) / longueur + hasard.uniform(0, 2 * np.pi))
    return (total - total.mean()) / total.std()


AXES_BOSSELEE = (70.0, 55.0, 48.0)
COULEUR_UNIQUE = [0.45, 0.30, 0.20]
DIRECTION_TACHE_DEG = 50


def tache(nom, fraction, base, haut):
    v, f = bosselee(base, haut, AXES_BOSSELEE, graine=2)
    e1, _ = repere(haut)
    centre = v.mean(0)
    d = normer(np.cos(np.radians(DIRECTION_TACHE_DEG)) * haut + np.sin(np.radians(DIRECTION_TACHE_DEG)) * e1)
    h = seuil_aire(v, f, d, fraction)
    v, f, cote = couper(v, f, d * h, d)
    reelle = fraction_aire(v, f, cote)
    return Scene(
        nom=nom, piege=f"2 : matière minoritaire, tache de {fraction:.0%} de la surface", sommets=v, faces=f,
        materiau_face=cote.astype(int), couleur_face=np.tile(COULEUR_UNIQUE, (len(f), 1)),
        materiaux=[Materiau("plastique_mat", rugosite=0.6), Materiau("plastique_brillant", rugosite=0.12)],
        normales_sommets=normales(v, f),
        notes=[f"tache brillante de {reelle:.4f} de l'aire, découpée par un plan, du côté visible",
               "même couleur partout", f"centre de l'objet {np.round(centre, 1).tolist()}"],
    )


def s02a_tache_3(base, haut):
    return tache("s02a_tache_3", 0.03, base, haut)


def s02b_tache_10(base, haut):
    return tache("s02b_tache_10", 0.10, base, haut)


def s02c_bande(base, haut, largeur=3.0):
    v, f = bosselee(base, haut, AXES_BOSSELEE, graine=2)
    e1, e2 = repere(haut)
    d = normer(0.5 * haut + e1)
    centre = v.mean(0)
    plans = [(centre - largeur / 2 * d, d), (centre + largeur / 2 * d, -d)]
    v, f, cotes = couper_plusieurs(v, f, plans)
    bande = cotes.all(1)
    return Scene(
        nom="s02c_bande", piege=f"2 : matière minoritaire, bande de {largeur:g} mm entre deux frontières",
        sommets=v, faces=f, materiau_face=bande.astype(int), couleur_face=np.tile(COULEUR_UNIQUE, (len(f), 1)),
        materiaux=[Materiau("plastique_mat", rugosite=0.6), Materiau("plastique_brillant", rugosite=0.12)],
        normales_sommets=normales(v, f),
        notes=[f"bande brillante de {largeur:g} mm (environ 6 px en d8), {fraction_aire(v, f, bande):.4f} de l'aire",
               "plans perpendiculaires à une direction inclinée de 63 degrés sur l'axe du plateau",
               "même couleur partout"],
    )


COULEURS_S03 = [[0.60, 0.12, 0.08], [0.12, 0.45, 0.15], [0.10, 0.16, 0.55]]


def s03_croisement(base, haut):
    v, f = bosselee(base, haut, (75.0, 75.0, 60.0), graine=3)
    e1, e2 = repere(haut)
    centre = v.mean(0)
    angles = np.radians([0, 120, 240])
    plans = [(centre, normer(-np.sin(a) * e1 + np.cos(a) * e2)) for a in angles] + [(centre, haut)]
    v, f, _ = couper_plusieurs(v, f, plans)
    c = v[f].mean(1) - centre
    azimut = np.mod(np.arctan2(c @ e2, c @ e1), 2 * np.pi)
    secteur = np.minimum((azimut // (2 * np.pi / 3)).astype(int), 2)
    bande = (c @ haut > 0).astype(int)
    couleur = (secteur + bande) % 3
    return Scene(
        nom="s03_croisement", piege="3 : 3 zones de couleur et 3 de matériau qui se croisent",
        sommets=v, faces=f, materiau_face=secteur, couleur_face=np.array(COULEURS_S03)[couleur],
        materiaux=[Materiau("brillant", rugosite=0.12), Materiau("satine", rugosite=0.35),
                   Materiau("mat", rugosite=0.8)],
        normales_sommets=normales(v, f),
        notes=["matériau = secteur de 120 degrés autour de l'axe, couleur = (secteur + moitié haute) modulo 3",
               "chaque matériau couvre 2 couleurs, chaque couleur 2 matériaux, 6 zones",
               "couleurs rouge, vert, bleu (albédo linéaire)"],
    )


COULEURS_S04 = [[0.60, 0.05, 0.04], [0.05, 0.15, 0.55], [0.70, 0.55, 0.05], [0.05, 0.40, 0.10], [0.75, 0.75, 0.72]]


def s04_facettes(base, haut, n_points=26):
    hasard = np.random.default_rng(4)
    d = normer(hasard.normal(size=(n_points, 3)))
    d[:, 2] = np.abs(d[:, 2])
    haut_local = d * [60.0, 45.0, 55.0]
    t = np.linspace(0, 2 * np.pi, 9, endpoint=False) + 0.2
    bas = np.c_[60.0 * np.cos(t), 45.0 * np.sin(t), np.zeros(len(t))]
    coque = trimesh.convex.convex_hull(np.vstack([haut_local, bas]))
    v = poser(np.asarray(coque.vertices), base, haut)
    f = np.asarray(coque.faces)
    couleur = hasard.integers(0, len(COULEURS_S04), len(f))
    return Scene(
        nom="s04_facettes", piege="4 : faces planes, une seule matière brillante en plusieurs couleurs (lego)",
        sommets=v, faces=f, materiau_face=np.zeros(len(f), int), couleur_face=np.array(COULEURS_S04)[couleur],
        materiaux=[Materiau("plastique_brillant", rugosite=0.15)], lisse=False,
        notes=[f"enveloppe convexe de {n_points} points d'un demi-ellipsoïde et d'une base plane, {len(f)} faces",
               "ombrage plat, 5 couleurs tirées au hasard par face", "bonne réponse : un seul matériau"],
    )


def rock_nettoye(chemin_rock=None):
    """Maillage de rock décimé, sans faces dégénérées ni doublons : les sommets de s05_rock."""
    from banc.commun import sources
    rock = trimesh.load(chemin_rock or sources() / "rock_decime.ply", process=True)
    rock.update_faces(rock.nondegenerate_faces())
    rock.update_faces(rock.unique_faces())
    rock.remove_unreferenced_vertices()
    return np.asarray(rock.vertices), np.asarray(rock.faces)


def s05_rock(base, haut, chemin_rock=None):
    from banc.commun import sources
    v, f = rock_nettoye(chemin_rock)
    albedo = np.load(sources() / "rock_albedo.npy")
    if len(albedo) != len(v):
        raise ValueError("rock_albedo.npy ne correspond pas au maillage : relancer banc.albedo_rock")
    return Scene(
        nom="s05_rock", piege="5 : objet mat d'une seule matière (rock)", sommets=v, faces=f,
        materiau_face=np.zeros(len(f), int), couleur_face=albedo[f].mean(1),
        materiaux=[Materiau("pierre", rugosite=0.85)], normales_sommets=normales(v, f),
        couleur_coin=albedo[f],
        notes=[f"vrai maillage de martine/rock décimé, {len(f)} faces après retrait des faces dégénérées, à sa place réelle",
               "albédo de chaque sommet mesuré sur les vraies images de rock (banc.albedo_rock), rock supposé mat",
               "bonne réponse : un seul matériau"],
    )


F0_ACIER = (0.56, 0.57, 0.58)
F0_OR = (1.00, 0.71, 0.29)


def s06a_reflets(base, haut):
    v, f = bosselee(base, haut, (90.0, 50.0, 45.0), graine=6)
    e1, _ = repere(haut)
    m = trimesh.Trimesh(v, f, process=False)
    proj = m.triangles_center @ e1
    ordre = np.argsort(proj)
    cumul = np.cumsum(m.area_faces[ordre]) / m.area
    seuils = [proj[ordre][np.searchsorted(cumul, q)] for q in (0.2, 0.4, 0.6, 0.8)]
    v, f, cotes = couper_plusieurs(v, f, [(e1 * s, e1) for s in seuils])
    zone = cotes.sum(1)
    return Scene(
        nom="s06a_reflets", piege="6 : reflet net, reflet large, mat, deux métaux de couleurs différentes (Q14)",
        sommets=v, faces=f, materiau_face=zone, couleur_face=np.tile([0.40, 0.40, 0.40], (len(f), 1)),
        materiaux=[Materiau("reflet_net", rugosite=0.05), Materiau("reflet_large", rugosite=0.4),
                   Materiau("mat", rugosite=0.9), Materiau("acier", rugosite=0.2, metal=1.0, couleur_metal=F0_ACIER),
                   Materiau("or", rugosite=0.2, metal=1.0, couleur_metal=F0_OR)],
        normales_sommets=normales(v, f),
        notes=["5 bandes de même aire le long du grand axe, coupées par des plans",
               "diélectriques gris 0,4, métaux : F0 de l'acier et de l'or (valeurs linéaires usuelles, table de "
               "Real-Time Rendering reprise par Hoffman 2013, non revérifiée)",
               "acier et or à même rugosité : deux matériaux (Q14)"],
    )


def s06b_rugosite_variable(base, haut):
    v, f = bosselee(base, haut, AXES_BOSSELEE, graine=7)
    rugosite = 0.35 + 0.10 * np.clip(bruit_3d(v, 8, longueurs=(12.0, 25.0)) / 2, -1, 1)
    return Scene(
        nom="s06b_rugosite_variable", piege="6 : une seule matière dont la rugosité varie dans l'espace (Q15)",
        sommets=v, faces=f, materiau_face=np.zeros(len(f), int), couleur_face=np.tile(COULEUR_UNIQUE, (len(f), 1)),
        materiaux=[Materiau("plastique_veine", rugosite=0.35, rugosite_variable=True)],
        normales_sommets=normales(v, f), rugosite_coin=rugosite[f],
        notes=["rugosité 0,35 plus ou moins 0,10, bruit lisse aux échelles 12 et 25 mm, par sommet",
               "bonne réponse : un seul matériau (Q15)"],
    )


def revolution(r, z, nr, nz, n_tour, haut, base):
    """Surface de révolution d'un profil (r, z) avec ses normales (nr, nz). Un sommet unique si r = 0 au départ."""
    e1, e2 = repere(haut)
    t = np.linspace(0, 2 * np.pi, n_tour, endpoint=False)
    sommets, normales_, faces = [], [], []
    pole = r[0] == 0
    debut = 1 if pole else 0
    if pole:
        sommets.append(base + z[0] * haut)
        normales_.append(nz[0] * haut)
    for i in range(debut, len(r)):
        for a in t:
            radial = np.cos(a) * e1 + np.sin(a) * e2
            sommets.append(base + r[i] * radial + z[i] * haut)
            normales_.append(nr[i] * radial + nz[i] * haut)
    anneau = lambda i, j: (1 if pole else 0) + (i - debut) * n_tour + j % n_tour
    if pole:
        for j in range(n_tour):
            faces.append((0, anneau(1, j), anneau(1, j + 1)))
    for i in range(debut, len(r) - 1):
        for j in range(n_tour):
            a, b, c, d = anneau(i, j), anneau(i, j + 1), anneau(i + 1, j), anneau(i + 1, j + 1)
            faces += [(a, c, b), (b, c, d)]
    return np.array(sommets), np.array(faces), normer(np.array(normales_))


def orienter(v, f, n):
    geo = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    inverse = (geo * n[f].mean(1)).sum(1) < 0
    f = f.copy()
    f[inverse] = f[inverse][:, ::-1]
    return f


def s07_bol(base, haut, Ro=75.0, Ho=60.0, e=5.0, n_profil=90, n_tour=256):
    Ri, Hi = Ro - e, Ho - e
    t = np.linspace(0, np.pi / 2, n_profil)
    morceaux = []
    ext = (Ro * np.sin(t), Ho * (1 - np.cos(t)), Ho * np.sin(t), -Ro * np.cos(t))
    inte = (Ri * np.sin(t), e + Hi * (1 - np.cos(t)), -Hi * np.sin(t), Ri * np.cos(t))
    bord = (np.linspace(Ri, Ro, 4), np.full(4, Ho), np.zeros(4), np.ones(4))
    for i, (r, z, nr, nz) in enumerate((ext, bord, inte)):
        nn = np.hypot(nr, nz)
        vv, ff, no = revolution(r, z, nr / nn, nz / nn, n_tour, haut, base)
        morceaux.append((vv, orienter(vv, ff, no), no, np.full(len(ff), 1 if i == 2 else 0)))
    decal = np.cumsum([0] + [len(m[0]) for m in morceaux[:-1]])
    v = np.vstack([m[0] for m in morceaux])
    f = np.vstack([m[1] + d for m, d in zip(morceaux, decal)])
    n = np.vstack([m[2] for m in morceaux])
    mat = np.concatenate([m[3] for m in morceaux])
    return Scene(
        nom="s07_bol", piege="7 : objet concave, ombres portées et inter-réflexions", sommets=v, faces=f,
        materiau_face=mat, couleur_face=np.tile([0.75, 0.72, 0.68], (len(f), 1)),
        materiaux=[Materiau("ceramique_mate", rugosite=0.6), Materiau("email_brillant", rugosite=0.08)],
        normales_sommets=n,
        notes=[f"bol de révolution : rayon {Ro:g} mm, hauteur {Ho:g} mm, paroi {e:g} mm, normales analytiques",
               "extérieur et bord mats, intérieur émaillé brillant, même couleur claire pour les inter-réflexions"],
    )


SCENES = {s.__name__: s for s in (s00_sphere_mate, s00_sphere_brillante, s01_sphere_coupee, s02a_tache_3,
                                  s02b_tache_10, s02c_bande, s03_croisement, s04_facettes, s05_rock, s06a_reflets,
                                  s06b_rugosite_variable, s07_bol)}
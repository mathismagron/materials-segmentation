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


SCENES = {s.__name__: s for s in (s00_sphere_mate, s00_sphere_brillante, s01_sphere_coupee)}

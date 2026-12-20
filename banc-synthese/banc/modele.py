"""Description d'une scène du banc : matériaux, géométrie, étiquettes. Partagé par les scènes paramétriques et
les scènes réalistes."""

from dataclasses import dataclass, field

import numpy as np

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
    rugosite_diffuse: float = 0.0
    sheen: float = 0.0
    sheen_rugosite: float = 0.5
    sheen_teinte: tuple = (1.0, 1.0, 1.0)
    sss: float = 0.0
    sss_rayon_mm: tuple = (1.0, 1.0, 1.0)
    sss_echelle: float = 1.0
    decalage_rugosite: float = 0.0
    verre: bool = False
    ombre_transparente: bool = False
    transmission_ombre: float = 0.92
    force_normales: float = 1.0
    plage_rugosite: tuple = ()
    usure: float = 0.0
    micro_grain: float = 0.0
    echelle_grain: float = 2.0
    utiliser_arm: bool = True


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
    tier: str = "d8"
    blender: str = "4.2"
    verite_par_tier: bool = False
    echantillons: int | None = None
    maillage_donne: tuple | None = None
    uv_coin: np.ndarray | None = None
    variantes: list | None = None
    variante_face: np.ndarray | None = None
    textures: dict | None = None
    rebonds_transmission: int = 0
    par_led: bool = False
    flou_brillant: float = 0.0
    ecretage_indirect: float = 0.0
    adaptatif_seuil: float = 0.0
    adaptatif_min: int = 0


def repere(haut):
    """Deux vecteurs horizontaux qui complètent l'axe du plateau."""
    e1 = normer(np.cross(haut, [1.0, 0.0, 0.0] if abs(haut[0]) < 0.9 else [0.0, 1.0, 0.0]))
    return e1, np.cross(haut, e1)


def poser(local, base, haut):
    """Coordonnées locales (e1, e2, haut) vers le monde, l'objet posé sur le plateau au-dessus de `base`."""
    e1, e2 = repere(haut)
    monde = local[:, :1] * e1 + local[:, 1:2] * e2 + local[:, 2:3] * haut
    return base + monde - (monde @ haut).min() * haut

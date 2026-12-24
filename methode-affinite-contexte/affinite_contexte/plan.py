"""Cas d'évaluation : quels objets, quelles poses de référence, quelles recolorations. Aucune vérité n'est lue ici."""

MODES = ("iso", "gains", "noniso3x")
POSES = [0, 10, 20, 30, 40, 50, 60]
# objet : (jeu, résolution, poses de référence, recolorations à la pose 0)
OBJETS = {
    **{s: ("synthetic", "d8", POSES, []) for s in
       ("s01_sphere_coupee", "s02a_tache_3", "s02b_tache_10", "s02c_bande", "s04_facettes", "s05_rock",
        "s06b_rugosite_variable", "s07_bol")},
    "s00_sphere_mate": ("synthetic", "d8", [0], []),
    "s00_sphere_brillante": ("synthetic", "d8", [0], []),
    "s03_croisement": ("synthetic", "d8", POSES, list(MODES)),
    "s06a_reflets": ("synthetic", "d8", [0], []),
    "s09_relief": ("synthetic", "d4", [0], []),
    "s10_sneaker": ("synthetic", "d4", [0], []),
    "s11_camera_cinema": ("synthetic", "d4", [0, 24], []),
    "s12_montre": ("synthetic", "d4", [0, 24], []),
    "s13_moulin_cafe": ("synthetic", "d4", [0], []),
    "s14_polaroid": ("synthetic", "d4", [0, 24], []),
    "s15_tore_croisement": ("synthetic", "d4", [0], list(MODES)),
    "rock": ("martine", "d8", [0, 24, 40, 60], []),
    "moka_pot": ("martine", "d8", POSES, []),
    "lego": ("martine", "d8", [0], []),
    "sneakers": ("martine", "d4", [0], []),
    "lambertian": ("sphere", "d4", [0], []),
    "specular": ("sphere", "d4", [0], []),
}
MULTI_D8 = ("s01_sphere_coupee", "s02b_tache_10", "s02c_bande", "s03_croisement", "s07_bol")
BANC_POSES = ([(s, p) for s in MULTI_D8 for p in POSES] + [("s02a_tache_3", p) for p in POSES if p]
              + [("s06a_reflets", 0), ("moka_pot", 0)])
REALISTES = ("s09_relief", "s10_sneaker", "s11_camera_cinema", "s12_montre", "s13_moulin_cafe", "s14_polaroid",
             "s15_tore_croisement")
SIX_D8 = ("s01_sphere_coupee", "s02c_bande", "s03_croisement", "s06a_reflets", "s07_bol", "moka_pot")
HOMOGENES = ("rock", "lambertian", "specular", "s04_facettes", "s06b_rugosite_variable")

# Lots de la mission du 2026-12-24, notés à part : une fois par version candidate, et une seule fois à la fin
POSES_VALIDATION = (8, 10, 13, 73, 77, 83)
VERDICT = ("v01_corne", "v02_etoile", "v03_noeud", "v04_colonne", "v05_berlingot", "v06_ramequin", "v07_arche", "v08_flacon",
           "v09_jeu")
POSES_VERDICT = (0, 24, 77)


def nom_cache(nom, tier, reference, n_vues, recoloration=None):
    return f"{nom}_{tier}_p{reference:02d}_v{n_vues}" + (f"_{recoloration}" if recoloration else "")


def cas(objet, pose=0, vues=8, recoloration=None):
    """Nom du cache et nombre de vues à en lire. La vue unique relit le cache à huit vues."""
    return nom_cache(objet, OBJETS[objet][1], pose, 8, recoloration), vues


def validation():
    return [cas(o, p) for o in REALISTES for p in POSES_VALIDATION]


def verdict():
    return [(nom_cache(o, "d8", p, 8), 8) for o in VERDICT for p in POSES_VERDICT]


def rapide():
    """Porte rapide : homogènes, recolorations, un objet réel et trois scènes réalistes."""
    liste = [cas(o) for o in HOMOGENES] + [cas("moka_pot")]
    for o in ("s03_croisement", "s15_tore_croisement"):
        liste += [cas(o)] + [cas(o, recoloration=m) for m in MODES]
    return liste + [cas(o) for o in ("s09_relief", "s12_montre")]


def pour_s():
    """Les cas qui entrent dans S, et les recolorations. La porte complète ajoute la vue unique et le verre."""
    liste = [cas(o) for o in REALISTES] + [cas(o, p) for o, p in BANC_POSES] + [cas("moka_pot", p) for p in POSES]
    liste += [cas(o, p) for o in ("s04_facettes", "s05_rock", "s06b_rugosite_variable") for p in POSES] + [cas("s02a_tache_3", 0)]
    liste += [cas("rock", p) for p in OBJETS["rock"][2]] + [cas("sneakers"), cas("lego")]
    liste += [cas(o, recoloration=m) for o in ("s03_croisement", "s15_tore_croisement") for m in MODES]
    return list(dict.fromkeys(liste))


def complet():
    liste = rapide()
    liste += [cas(o, p) for o, p in BANC_POSES] + [cas("moka_pot", p) for p in POSES]
    liste += [cas(o, p) for o in ("s04_facettes", "s05_rock", "s06b_rugosite_variable") for p in POSES]
    liste += [cas("s02a_tache_3", 0)] + [cas("rock", p) for p in OBJETS["rock"][2]]
    liste += [cas(o) for o in REALISTES] + [cas(o, 24) for o in ("s11_camera_cinema", "s12_montre", "s14_polaroid")]
    liste += [cas(o, vues=1) for o in REALISTES + SIX_D8 + HOMOGENES]
    liste += [cas("sneakers"), cas("lego")]
    return list(dict.fromkeys(liste))

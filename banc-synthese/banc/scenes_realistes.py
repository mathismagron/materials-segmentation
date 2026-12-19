"""Scènes réalistes du banc, en d4 et avec Blender 5.2 : piège du relief fin (s09) et basket multi-matières (s10).

Le relief fin est un vrai déplacement géométrique calculé par `banc.relief`, le même à toutes les poses. Le maillage
donné aux méthodes (`gt/gt.ply`) est le même maillage sans relief (P2 : un modèle 3D approximatif), le maillage exact
déplacé reste dans `verite/`. Une face garde une seule étiquette, ses filles aussi.
"""

import numpy as np

from banc import relief
from banc.modele import Materiau, Scene, poser

BLANC = (0.78, 0.78, 0.78)
ENCRE = (0.05, 0.08, 0.25)
RUGOSITE_DIFFUSE = 0.5


def grille_revolution(profil, n_tour):
    """Maillage d'une surface de révolution autour de z à partir d'un profil (r, z) : une rangée de n_tour sommets par
    point du profil, un seul sommet là où r = 0. Renvoie (sommets locaux, faces, rangée de chaque face, colonne de
    chaque face, rangée et colonne de chaque sommet)."""
    r, z = profil[:, 0], profil[:, 1]
    t = 2 * np.pi * np.arange(n_tour) / n_tour
    sommets, rangee_s, colonne_s, debut = [], [], [], []
    for i in range(len(r)):
        debut.append(sum(len(x) for x in sommets))
        if r[i] == 0:
            sommets.append(np.array([[0.0, 0.0, z[i]]]))
            rangee_s.append([i])
            colonne_s.append([-1])
        else:
            sommets.append(np.c_[r[i] * np.cos(t), r[i] * np.sin(t), np.full(n_tour, z[i])])
            rangee_s.append(np.full(n_tour, i))
            colonne_s.append(np.arange(n_tour))
    faces, rangee_f, colonne_f = [], [], []
    j = np.arange(n_tour)
    jp = (j + 1) % n_tour
    for i in range(len(r) - 1):
        a, b = debut[i], debut[i + 1]
        if r[i] == 0:
            faces.append(np.c_[np.full(n_tour, a), b + j, b + jp])
        elif r[i + 1] == 0:
            faces.append(np.c_[a + j, np.full(n_tour, b), a + jp])
        else:
            faces.append(np.c_[a + j, b + j, b + jp])
            faces.append(np.c_[a + j, b + jp, a + jp])
        n = len(faces[-1]) * (1 if (r[i] == 0 or r[i + 1] == 0) else 2)
        rangee_f.append(np.full(n, i))
        colonne_f.append(np.tile(j, n // n_tour))
    return (np.vstack(sommets), np.vstack(faces)[:, ::-1].copy(), np.concatenate(rangee_f), np.concatenate(colonne_f),
            np.concatenate(rangee_s), np.concatenate(colonne_s))


def profil_galet(rayon, conge, flanc, pas_flanc, pas_courbe):
    """Profil (r, z) d'un galet : fond plat, congé, flanc vertical, congé, dessus plat. Renvoie le profil et les
    indices de la première et de la dernière rangée du flanc."""
    r_fond = np.linspace(0, rayon - conge, int(np.ceil((rayon - conge) / pas_courbe)) + 1)
    fond = np.c_[r_fond, np.zeros(len(r_fond))]
    n_conge = int(np.ceil(np.pi * conge / 2 / pas_courbe))
    phi = np.linspace(-np.pi / 2, 0, n_conge + 1)[1:]
    conge_bas = np.c_[rayon - conge + conge * np.cos(phi), conge + conge * np.sin(phi)]
    z_flanc = conge + np.linspace(0, flanc, int(round(flanc / pas_flanc)) + 1)[1:]
    cote = np.c_[np.full(len(z_flanc), rayon), z_flanc]
    phi = np.linspace(0, np.pi / 2, n_conge + 1)[1:]
    conge_haut = np.c_[rayon - conge + conge * np.cos(phi), conge + flanc + conge * np.sin(phi)]
    hauteur = 2 * conge + flanc
    dessus = np.c_[np.linspace(rayon - conge, 0, int(np.ceil((rayon - conge) / pas_courbe)) + 1)[1:],
                   np.full(int(np.ceil((rayon - conge) / pas_courbe)), hauteur)]
    dessus[-1, 0] = 0.0
    profil = np.vstack([fond, conge_bas, cote, conge_haut, dessus])
    premier = len(fond) + len(conge_bas) - 1
    dernier = premier + len(z_flanc)
    return profil, premier, dernier


S09 = dict(rayon=70.0, conge=15.0, flanc=60.0, pas_flanc=0.1, pas_courbe=0.5, n_tour=4400, periode=1.0,
           hauteur=0.35, rampe=1.0, tuile=32.0, n_tuile=1024, rayures=6.0, encre=2.0)
ORDRE_S09 = ["a", "b", "c", "e", "d"]


def s09_relief(base, haut, p=S09):
    profil, premier, dernier = profil_galet(p["rayon"], p["conge"], p["flanc"], p["pas_flanc"], p["pas_courbe"])
    n_tour = p["n_tour"]
    local, f, rangee_f, colonne_f, rangee_s, colonne_s = grille_revolution(profil, n_tour)
    par_secteur = n_tour // len(ORDRE_S09)
    sur_flanc = (rangee_f >= premier) & (rangee_f < dernier)
    secteur_f = np.where(sur_flanc, colonne_f // par_secteur, len(ORDRE_S09))
    etiquette = {"a": 0, "d": 0, "b": 1, "c": 2, "e": 3}
    materiau_face = np.array([etiquette[x] for x in ORDRE_S09] + [0])[secteur_f]

    theta = 2 * np.pi * np.maximum(colonne_s, 0) / n_tour
    u = p["rayon"] * theta
    v = local[:, 2] - p["conge"]
    sommet_flanc = (rangee_s >= premier) & (rangee_s <= dernier)
    secteur_s = np.where(sommet_flanc, colonne_s // par_secteur, -1)
    reste = np.mod(colonne_s, par_secteur) * 2 * np.pi * p["rayon"] / n_tour
    distance = np.minimum.reduce([reste, p["rayon"] * 2 * np.pi / len(ORDRE_S09) - reste, v, p["flanc"] - v])
    poids = np.where(sommet_flanc, relief.rampe(distance, p["rampe"]), 0.0)
    radiale = np.c_[np.cos(theta), np.sin(theta), np.zeros(len(theta))]

    reference = relief.tuile(lambda x, y: relief.toile(x, y, p["periode"], p["hauteur"]), p["tuile"], p["n_tuile"])
    isotrope = relief.isotrope_apparie(reference, graine=9)
    h = np.zeros(len(local))
    tissage = secteur_s == ORDRE_S09.index("b")
    alea = secteur_s == ORDRE_S09.index("c")
    h[tissage] = relief.toile(u[tissage], v[tissage], p["periode"], p["hauteur"])
    h[alea] = relief.echantillonner(isotrope, p["tuile"], u[alea], v[alea])
    deplace = local + (h * poids)[:, None] * radiale
    faces_b = secteur_f == ORDRE_S09.index("b")
    faces_c = secteur_f == ORDRE_S09.index("c")
    for _ in range(3):
        rapport = relief.pente_rms(local, deplace, f, faces_b) / relief.pente_rms(local, deplace, f, faces_c)
        h[alea] *= rapport
        deplace = local + (h * poids)[:, None] * radiale
    pente_b = relief.pente_rms(local, deplace, f, faces_b)
    pente_c = relief.pente_rms(local, deplace, f, faces_c)

    centres = local[f].mean(1)
    uc = p["rayon"] * np.arctan2(centres[:, 1], centres[:, 0])
    vc = centres[:, 2] - p["conge"]
    rayure = np.mod((uc + vc) / np.sqrt(2), p["rayures"]) < p["encre"]
    imprime = np.isin(secteur_f, [ORDRE_S09.index("d"), ORDRE_S09.index("e")]) & rayure
    couleur = np.where(imprime[:, None], ENCRE, BLANC).astype(np.float32)

    monde = poser(deplace, base, haut) + 0.02 * haut
    donne = poser(local, base, haut) + 0.02 * haut
    caoutchouc = dict(rugosite=0.65, rugosite_diffuse=RUGOSITE_DIFFUSE)
    return Scene(
        nom="s09_relief", piege="relief fin : même blanc, même matière de base, seuls le relief et le brillant changent",
        sommets=monde, faces=f, materiau_face=materiau_face, couleur_face=couleur,
        materiaux=[Materiau("caoutchouc_mat_lisse", **caoutchouc), Materiau("toile_deplacee", **caoutchouc),
                   Materiau("relief_isotrope_apparie", **caoutchouc),
                   Materiau("satine_imprime", rugosite=0.35, rugosite_diffuse=RUGOSITE_DIFFUSE)],
        normales_sommets=np.zeros((0, 3)), tier="d4", blender="5.2", verite_par_tier=True,
        maillage_donne=(donne, f),
        notes=[f"galet de révolution : rayon {p['rayon']:g} mm, congés {p['conge']:g} mm, flanc {p['flanc']:g} mm, "
               f"hauteur {2 * p['conge'] + p['flanc']:g} mm, posé sur le plateau",
               "flanc en 5 secteurs de 72 degrés, dans l'ordre a, b, c, e, d. Dessus, dessous et congés en (a)",
               "(a) caoutchouc mat lisse, (b) toile en vrai déplacement, (c) relief isotrope de même spectre radial que "
               "(b), (d) rayures imprimées sur le caoutchouc de (a), (e) mêmes rayures sur un satiné",
               "étiquettes : (a) et (d) sont un seul matériau (un motif imprimé n'est que de la couleur), (b), (c), "
               "(e) sont distincts : 4 matériaux",
               f"toile : fils espacés de {p['periode']:g} mm, {p['hauteur']:g} mm crête à creux, fils de chaîne "
               "verticaux",
               f"pente quadratique moyenne mesurée sur le maillage : (b) {pente_b:.3f}, (c) {pente_c:.3f}",
               f"relief nul au bord des secteurs, raccordé sur {p['rampe']:g} mm",
               f"maillage du flanc au pas de {p['pas_flanc']:g} mm, {len(f)} faces",
               f"albédo {BLANC[0]:g} partout, encre {ENCRE} sur les rayures de {p['encre']:g} mm tous les "
               f"{p['rayures']:g} mm",
               f"rugosité diffuse (Oren-Nayar) {RUGOSITE_DIFFUSE:g} pour les 4 matériaux"],
    )


SCENES_REALISTES = {s.__name__: s for s in (s09_relief,)}

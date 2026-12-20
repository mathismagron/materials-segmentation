"""Scènes réalistes du banc, en d4 et avec Blender 5.2 : piège du relief fin (s09) et basket multi-matières (s10).

Le relief fin est un vrai déplacement géométrique calculé par `banc.relief`, le même à toutes les poses. Le maillage
donné aux méthodes (`gt/gt.ply`) est le même maillage sans relief (P2 : un modèle 3D approximatif), le maillage exact
déplacé reste dans `verite/`. Une face garde une seule étiquette, ses filles aussi.
"""

import numpy as np

from banc import relief
from banc.modele import Materiau, Scene, poser

BLANC = (0.90, 0.90, 0.90)
ENCRE = (0.05, 0.08, 0.25)
RUGOSITE_DIFFUSE = 0.5
ECHANTILLONS_REALISTES = 4096
REGLAGES_REALISTES = dict(echantillons=ECHANTILLONS_REALISTES, par_led=True, flou_brillant=1.0, ecretage_indirect=10.0,
                          adaptatif_seuil=0.005, adaptatif_min=256)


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
        maillage_donne=(donne, f), **REGLAGES_REALISTES,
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


BLANC_S10 = (0.90, 0.90, 0.90)
JAUNE = (0.55, 0.62, 0.04)
VERT = (0.035, 0.20, 0.07)
JAUNE_PALE = (0.70, 0.62, 0.30)
GRIS_FONCE = (0.07, 0.07, 0.07)
NOIR = (0.04, 0.04, 0.04)
MATERIAUX_S10 = [
    Materiau("cuir_lisse", rugosite=0.45, rugosite_diffuse=0.3),
    Materiau("caoutchouc_semelle", rugosite=0.6, rugosite_diffuse=0.5, sss=1.0, sss_rayon_mm=(0.30, 0.22, 0.15)),
    Materiau("nylon_tisse", rugosite=0.45, rugosite_diffuse=0.3, sheen=0.3, sheen_rugosite=0.3),
    Materiau("textile_doublure", rugosite=0.8, rugosite_diffuse=0.6, sheen=0.5, sheen_rugosite=0.5),
    Materiau("fil_polyester", rugosite=0.55, rugosite_diffuse=0.5, sheen=0.4, sheen_rugosite=0.4),
    Materiau("plastique_noir", rugosite=0.3),
]
SEMELLE_BLANCHE = {"Object_4", "Object_6"}
CUIR_VERT = {"Object_73", "Object_83", "Object_87"}
CUIR_JAUNE = {"Object_69", "Object_77", "Object_79", "Object_81", "Object_99"}
RELIEFS_S10 = {
    "cuir_lisse": dict(carte="leather_white", echelle=1.0, amplitude=0.12, passe_haut_mm=3.0, arete=0.2),
    "nylon_tisse": dict(periode=0.6, amplitude=0.10, arete=0.09),
    "textile_doublure": dict(carte="cotton_jersey", echelle=1.6, amplitude=0.20, arete=0.2),
    "lacets": dict(carte="bi_stretch", echelle=2.0, amplitude=0.30, arete=0.15),
}
S10 = dict(uid="9b2d0dcb628e4457a709d52817eda679", longueur=300.0, rampe=0.5, objet_martine="sneakers")
GLTF_VERS_LOCAL = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])


def materiau_et_couleur_s10(slot, objet):
    """Matériau (indice dans MATERIAUX_S10) et couleur d'une pièce de BlueHills, d'après son slot et son objet."""
    if slot == "PELLE_BIANCA":
        return (1, BLANC_S10) if objet in SEMELLE_BLANCHE else (0, BLANC_S10)
    if slot == "GIALLO_RIGATO":
        return 0, VERT if objet in CUIR_VERT else JAUNE
    if slot == "SUOLA_GIALLA":
        return 1, GRIS_FONCE
    if slot == "LINGUETTA_BIANCO":
        return 2, BLANC_S10
    if slot in ("INTERNO_GIALLO", "SOLETTA"):
        return 3, JAUNE_PALE
    if slot in ("LACCI", "CUCITURE", "Material", "Material.002"):
        return 4, BLANC_S10
    if slot == "SMILE":
        return 5, NOIR
    raise ValueError(f"slot inconnu : {slot} ({objet})")


def lire_bluehills(uid):
    """Pièces du GLB : nom de l'objet, slot, sommets (repère glTF), faces, UV et normales par sommet."""
    import trimesh
    from banc.commun import racine
    scene = trimesh.load(racine() / "sources" / "objaverse" / f"{uid}.glb", force="scene", process=False)
    pieces = []
    for noeud in scene.graph.nodes_geometry:
        T, nom_geo = scene.graph[noeud]
        g = scene.geometry[nom_geo]
        v = trimesh.transform_points(np.asarray(g.vertices, float), T)
        n = np.asarray(g.vertex_normals, float) @ T[:3, :3].T
        uv = getattr(g.visual, "uv", None)
        pieces.append(dict(objet=noeud, slot=g.visual.material.name, v=v, f=np.asarray(g.faces),
                           n=relief.normer(n), uv=None if uv is None or len(uv) == 0 else np.asarray(uv, float)))
    return pieces


def axe_et_talon(xy, z, bout=0.15):
    """Direction de la pointe dans le plan horizontal : grand axe des points, orienté vers le bout le plus bas. Les
    15 % de longueur à chaque bout sont comparés par leur hauteur maximale : le talon (contrefort, col) monte plus haut
    que la pointe. Le point le plus haut de toute la chaussure ne suffit pas : sur une basket basse, c'est souvent le
    haut de la languette. Renvoie (direction unitaire, centre)."""
    centre = xy.mean(0)
    _, vecteurs = np.linalg.eigh(np.cov((xy - centre).T))
    axe = vecteurs[:, -1]
    t = (xy - centre) @ axe
    bas, haut = np.percentile(t, [100 * bout, 100 * (1 - bout)])
    if z[t > haut].max() > z[t < bas].max():
        axe = -axe
    return axe, centre


def placement_martine(objet, base, haut, n_points=400000):
    """Où et dans quel sens la vraie basket de MARTINE est posée, dans le repère local du banc (e1, e2, haut autour de
    `base`). Les poses de MARTINE sont les mêmes d'un objet à l'autre : la similitude entre les centres des caméras
    de l'objet et ceux de rock (résidu médian 3 mm, orientations à 1,4 degré près pour sneakers, mesuré le 2026-12-19)
    porte le nuage de points de l'objet dans le repère de rock. Renvoie (direction de la pointe, centre, longueur)."""
    from banc.commun import OBJET_MODELE, lire_sfm, martine
    from banc.modele import repere
    tier = "d4" if (martine() / objet / "mvps" / "d4" / "sfm.json").exists() else "d8"
    a = lire_sfm(martine() / objet / "mvps" / tier / "sfm.json").C
    b = lire_sfm(martine() / OBJET_MODELE / "mvps" / "d8" / "sfm.json").C
    ma, mb = a.mean(0), b.mean(0)
    U, S, Vt = np.linalg.svd((a - ma).T @ (b - mb))
    D = np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))])
    R = Vt.T @ D @ U.T
    echelle = S.sum() / ((a - ma) ** 2).sum()
    points = np.load(martine() / objet / "gt" / "gt_pcd.npy", mmap_mode="r")
    points = np.asarray(points[:: max(1, len(points) // n_points)], float)
    monde = echelle * points @ R.T + (mb - echelle * R @ ma)
    e1, e2 = repere(haut)
    d = monde - base
    xy, z = np.c_[d @ e1, d @ e2], d @ haut
    axe, centre = axe_et_talon(xy, z)
    projection = (xy - centre) @ axe
    return axe, centre, float(np.percentile(projection, 99.9) - np.percentile(projection, 0.1))


def orienter_pieces(pieces, slots, distance=40.0, n_essais=3000, graine=0):
    """Retourne les pièces dont la plupart des faces regardent vers l'intérieur de la chaussure : depuis le centre
    d'une face, un rayon le long de la normale retombe sur la chaussure et le rayon opposé s'échappe. Les pièces vues
    des deux côtés (doublure) restent indécises et ne bougent pas. Renvoie les objets retournés."""
    import trimesh
    from trimesh.ray.ray_pyembree import RayMeshIntersector
    tout = trimesh.util.concatenate([trimesh.Trimesh(p["v"], p["f"], process=False) for p in pieces])
    rayons = RayMeshIntersector(tout)
    hasard = np.random.default_rng(graine)
    retournees = []
    for p in pieces:
        if p["slot"] not in slots:
            continue
        m = trimesh.Trimesh(p["v"], p["f"], process=False)
        i = hasard.choice(len(m.faces), min(n_essais, len(m.faces)), replace=False)
        c, n = m.triangles_center[i], m.face_normals[i]
        def touche(signe):
            o = c + signe * 1e-3 * n
            loc, idx, _ = rayons.intersects_location(o, signe * n, multiple_hits=False)
            proche = np.zeros(len(c), bool)
            proche[idx[np.linalg.norm(loc - o[idx], axis=1) < distance]] = True
            return proche
        avant, arriere = touche(1.0), touche(-1.0)
        dedans = np.mean(avant & ~arriere)
        dehors = np.mean(~avant & arriere)
        if dedans > 0.5 and dedans > 3 * dehors:
            p["f"] = p["f"][:, ::-1].copy()
            p["n"] = -p["n"]
            retournees.append(p["objet"])
    return retournees


def souder_avec_normales(v, f, n, uv, tolerance=1e-4):
    """Fusionne les sommets confondus qui ont la même normale : les coutures d'UV se ferment, les arêtes vives du
    modèle (normales différentes) restent ouvertes. Renvoie (v, f, n, uv par coin)."""
    cle = np.c_[np.round(v / tolerance), np.round(n * 200)].astype(np.int64)
    _, premier, nouveau = np.unique(cle, axis=0, return_index=True, return_inverse=True)
    nouveau = nouveau.ravel()
    uv_coin = uv[f] if uv is not None else None
    return v[premier], nouveau[f], n[premier], uv_coin


def distance_au_bord(v, f, limite):
    """Distance géodésique (le long des arêtes) au bord ouvert le plus proche, tronquée à `limite` mm."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    e, ef = relief.aretes(f)
    compte = np.bincount(ef.ravel(), minlength=len(e))
    bord = np.unique(e[compte == 1].ravel())
    if len(bord) == 0:
        return np.full(len(v), np.inf)
    longueur = np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1)
    n = len(v) + 1
    lignes = np.r_[e[:, 0], e[:, 1], np.full(len(bord), len(v))]
    colonnes = np.r_[e[:, 1], e[:, 0], bord]
    poids = np.r_[longueur, longueur, np.full(len(bord), 1e-9)]
    graphe = coo_matrix((poids, (lignes, colonnes)), shape=(n, n)).tocsr()
    return dijkstra(graphe, indices=len(v), limit=limite)[: len(v)]


def tuile_carte(nom, passe_haut_mm=None):
    """Carte de hauteur Poly Haven (moyenne nulle) et sa taille en mm, filtrée des périodes plus longues que
    `passe_haut_mm` si demandé (on ne garde que le grain, pas les plis)."""
    import json
    from banc.commun import racine
    dossier = racine() / "sources" / "polyhaven" / nom
    chemin = next(dossier.glob("*_disp_*.exr"))
    licence = json.loads(chemin.with_name(chemin.name + ".licence.json").read_text(encoding="utf-8"))
    h = relief.lire_carte(chemin)
    n = min(h.shape)
    taille = float(licence["taille_mm"][0]) * n / h.shape[1]
    h = h[:n, :n]
    if passe_haut_mm:
        k = np.fft.fftfreq(n) * n / taille
        kx, ky = np.meshgrid(k, k, indexing="xy")
        F = np.fft.fft2(h)
        F[np.hypot(kx, ky) < 1 / passe_haut_mm] = 0
        h = np.real(np.fft.ifft2(F))
    return h - h.mean(), taille


def hauteurs(piece_v, f, uv_coin, n_sommets, regle):
    """Hauteur de relief de chaque sommet (mm) selon la règle de la pièce : carte Poly Haven ou toile procédurale,
    plaquée par les UV du modèle remises à l'échelle métrique."""
    echelle = relief.echelle_uv(piece_v, f, uv_coin)
    uv = relief.uv_par_sommet(f, uv_coin, n_sommets) * echelle
    if "carte" in regle:
        h_tuile, taille = tuile_carte(regle["carte"], regle.get("passe_haut_mm"))
        p1, p99 = np.percentile(h_tuile, [1, 99])
        h_tuile = h_tuile * regle["amplitude"] / (p99 - p1)
        return relief.echantillonner(h_tuile, taille * regle["echelle"], uv[:, 0], uv[:, 1]), echelle
    return relief.toile(uv[:, 0], uv[:, 1], regle["periode"], regle["amplitude"]), echelle


def s10_sneaker(base, haut, p=S10):
    pieces = lire_bluehills(p["uid"])
    for piece in pieces:
        piece["v"] = piece["v"] @ GLTF_VERS_LOCAL.T
        piece["n"] = piece["n"] @ GLTF_VERS_LOCAL.T
    tout = np.vstack([q["v"] for q in pieces])
    axe_b, centre_b = axe_et_talon(tout[:, :2], tout[:, 2])
    longueur_b = np.ptp((tout[:, :2] - centre_b) @ axe_b)
    axe_m, centre_m, longueur_m = placement_martine(p["objet_martine"], base, haut)
    angle = np.arctan2(axe_m[1], axe_m[0]) - np.arctan2(axe_b[1], axe_b[0])
    c, s_ = np.cos(angle), np.sin(angle)
    rotation = np.array([[c, -s_, 0], [s_, c, 0], [0, 0, 1.0]])
    echelle = p["longueur"] / longueur_b
    for piece in pieces:
        local = (piece["v"] - np.r_[centre_b, 0]) @ rotation.T * echelle
        piece["v"] = local + np.r_[centre_m, 0]
        piece["n"] = piece["n"] @ rotation.T
    retournees = orienter_pieces(pieces, {"PELLE_BIANCA", "GIALLO_RIGATO", "SUOLA_GIALLA", "SMILE"})

    morceaux, rapport = [], []
    for piece in pieces:
        m, couleur = materiau_et_couleur_s10(piece["slot"], piece["objet"])
        nom = MATERIAUX_S10[m].nom
        if piece["slot"] == "LACCI":
            regle = RELIEFS_S10["lacets"]
        elif piece["slot"] in ("CUCITURE", "Material", "Material.002"):
            regle = None
        else:
            regle = RELIEFS_S10.get(nom)
        v, f, n, uv = souder_avec_normales(piece["v"], piece["f"], piece["n"], piece["uv"])
        passes = 0
        if regle is not None and uv is not None:
            aire = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1).mean() / 2
            passes = max(0, int(round(np.log(aire / (0.433 * regle["arete"] ** 2)) / np.log(4))))
            for _ in range(passes):
                v, f, n, uv = relief.subdiviser(v, f, normales=n, uv=uv)
                n = relief.normer(n)
            h, echelle_uv = hauteurs(v, f, uv, len(v), regle)
            poids = relief.rampe(distance_au_bord(v, f, p["rampe"]), p["rampe"])
            deplace = v + (h * poids)[:, None] * n
        else:
            deplace = v
            echelle_uv = None
        morceaux.append((deplace, v, f, m, couleur))
        rapport.append((piece["objet"], piece["slot"], nom, passes, len(f), echelle_uv))

    decalages = np.cumsum([0] + [len(x[0]) for x in morceaux[:-1]])
    sommets = np.vstack([x[0] for x in morceaux])
    donnes = np.vstack([x[1] for x in morceaux])
    faces = np.vstack([x[2] + d for x, d in zip(morceaux, decalages)])
    materiau_face = np.concatenate([np.full(len(x[2]), x[3]) for x in morceaux])
    couleur_face = np.concatenate([np.tile(np.array(x[4], np.float32), (len(x[2]), 1)) for x in morceaux])
    monde = poser(sommets, base, haut)
    donne = poser(donnes, base, haut)
    donne += ((monde - donne) @ haut).mean() * haut
    notes = [f"BlueHills de tr3vix (Sketchfab, CC BY 4.0, Objaverse {p['uid']}), mise à l'échelle : {p['longueur']:g} mm "
             f"de long (vraie {p['objet_martine']} : {longueur_m:.0f} mm)",
             f"posée comme la vraie {p['objet_martine']} de MARTINE : même centre et même sens de la pointe dans le "
             "repère des caméras de rock, pour comparer pose par pose",
             f"pièces retournées (normales vers l'intérieur dans le modèle) : {retournees}",
             "matériaux : " + ", ".join(f"{i + 1} {m.nom}" for i, m in enumerate(MATERIAUX_S10)),
             "pièges : cuir, caoutchouc et nylon du même blanc, trois matériaux ; un même cuir en blanc, vert et jaune ; "
             "un même caoutchouc en blanc et gris foncé",
             f"albédo du blanc {BLANC_S10[0]:g}, plus clair que les scènes paramétriques, pour approcher la luminosité "
             "des blancs de sneakers",
             f"relief : {RELIEFS_S10}",
             f"{len(faces)} faces en tout"] + [f"{o} ({s}) -> {n} : {k} passes, {nf} faces, {e if e is None else round(e, 3)} mm "
                                               "par unité d'UV" for o, s, n, k, nf, e in rapport]
    return Scene(
        nom="s10_sneaker", piege="basket réaliste multi-matières, dominante blanche, pièges de couleur",
        sommets=monde, faces=faces, materiau_face=materiau_face, couleur_face=couleur_face,
        materiaux=MATERIAUX_S10, normales_sommets=np.zeros((0, 3)), tier="d4", blender="5.2",
        verite_par_tier=True, maillage_donne=(donne, faces), notes=notes, **REGLAGES_REALISTES,
    )


S15 = dict(R=65.0, r=25.0, n_u=1800, n_v=600, periode=1.4, hauteur=0.28, rampe=1.5)
COULEURS_S15 = [
    (0.62, 0.16, 0.10),  # brique / terre cuite
    (0.09, 0.26, 0.48),  # bleu pétrole
    (0.76, 0.72, 0.62),  # ivoire / crème
]


def s15_tore_croisement(base, haut, p=S15):
    """Tore réaliste en d4 : 3 matériaux bien distincts (vernis brillant, plastique satiné, tissu mat tissé en vrai
    déplacement) croisés avec 3 couleurs. Chaque matériau porte exactement 2 couleurs et chaque couleur apparaît sur
    exactement 2 matériaux : couleur = (secteur_materiau + moitie_ext_int) mod 3, la séparation extérieur / intérieur
    passant par la crête supérieure pour que les 6 zones soient visibles depuis toutes les élévations de MARTINE."""
    R, r, n_u, n_v = p["R"], p["r"], p["n_u"], p["n_v"]
    assert n_u % 3 == 0 and n_v % 4 == 0
    u = 2 * np.pi * np.arange(n_u) / n_u
    v = 2 * np.pi * np.arange(n_v) / n_v  # v=0 extérieur, pi/2 crête haute, pi intérieur, 3pi/2 sol
    U, V = np.meshgrid(u, v, indexing="ij")
    cu, su = np.cos(U), np.sin(U)
    cv, sv = np.cos(V), np.sin(V)

    x = (R + r * cv) * cu
    y = (R + r * cv) * su
    z = r * (1.0 + sv)
    local = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    normale = np.stack([cv * cu, cv * su, sv], axis=-1).reshape(-1, 3)

    # Maillage en triangles le long exact des lignes (i, j) : aucune face à cheval sur une frontière
    iu = np.arange(n_u)[:, None]
    iv = np.arange(n_v)[None, :]
    iup = (iu + 1) % n_u
    ivp = (iv + 1) % n_v
    a = (iu * n_v + iv).ravel()
    b = (iup * n_v + iv).ravel()
    c = (iup * n_v + ivp).ravel()
    d = (iu * n_v + ivp).ravel()
    f = np.vstack([np.c_[a, b, c], np.c_[a, c, d]]).astype(np.int32)

    # Secteur de matériau m in {0, 1, 2} selon u (3 secteurs de 120°), moitié h in {0, 1} extérieur vs intérieur
    par_sec = n_u // 3
    q_v = n_v // 4
    sec_q = (iu // par_sec * np.ones_like(iv)).ravel()
    # Extérieur : iv in [0, q_v) U [3*q_v, 4*q_v) ; Intérieur : iv in [q_v, 3*q_v)
    int_q = ((iv >= q_v) & (iv < 3 * q_v) & np.ones_like(iu, dtype=bool)).ravel().astype(np.int32)
    materiau_face = np.r_[sec_q, sec_q].astype(np.int32)
    moitie_face = np.r_[int_q, int_q].astype(np.int32)
    couleur_idx = (materiau_face + moitie_face) % 3
    palette = np.array(COULEURS_S15, np.float32)
    couleur_face = palette[couleur_idx]

    # Déplacement géométrique tissé réel sur le secteur 2 (tissu_mat_tisse), ramené à 0 aux frontières
    sec_s = (iu // par_sec * np.ones_like(iv)).ravel()
    tissu_s = sec_s == 2
    u_arc = (R + r * cv).ravel() * (np.mod(U.ravel(), 2 * np.pi / 3))
    u_rem = (R + r * cv).ravel() * (2 * np.pi / 3 - np.mod(U.ravel(), 2 * np.pi / 3))
    dist_bord = np.minimum(u_arc, u_rem)
    poids = np.where(tissu_s, relief.rampe(dist_bord, p["rampe"]), 0.0)
    h = np.zeros(len(local), dtype=np.float64)
    su_m = (R * U).ravel()[tissu_s]
    sv_m = (r * V).ravel()[tissu_s]
    h[tissu_s] = relief.toile(su_m, sv_m, p["periode"], p["hauteur"])
    deplace = local + (h * poids)[:, None] * normale

    monde = poser(deplace, base, haut) + 0.02 * haut
    donne = poser(local, base, haut) + 0.02 * haut

    materiaux = [
        Materiau("vernis_brillant", rugosite=0.08, plage_rugosite=(0.06, 0.11), usure=0.35, utiliser_arm=False),
        Materiau("plastique_satine", rugosite=0.38, plage_rugosite=(0.33, 0.43), rugosite_diffuse=0.25, usure=0.45,
                 micro_grain=0.04, echelle_grain=4.0, utiliser_arm=False),
        Materiau("tissu_mat_tisse", rugosite=0.82, plage_rugosite=(0.76, 0.88), rugosite_diffuse=0.60, sheen=0.40,
                 sheen_rugosite=0.45, usure=0.30, utiliser_arm=False),
    ]
    variantes = [{"materiau": i, "textures": {}} for i in range(len(materiaux))]
    return Scene(
        nom="s15_tore_croisement",
        piege="tore croisé 3 matériaux × 3 couleurs : chaque matériau porte 2 couleurs, chaque couleur apparaît sur 2 matériaux",
        sommets=monde, faces=f, materiau_face=materiau_face, couleur_face=couleur_face, materiaux=materiaux,
        normales_sommets=np.zeros((0, 3)), tier="d4", blender="5.2", verite_par_tier=True,
        maillage_donne=(donne, f), **REGLAGES_REALISTES,
        variantes=variantes, variante_face=materiau_face,
        notes=[f"tore posé à plat : grand rayon {R:g} mm, petit rayon {r:g} mm (diamètre {2*(R+r):g} mm, hauteur {2*r:g} mm)",
               "3 secteurs de 120° autour de l'anneau (matériaux) × 2 moitiés extérieur / intérieur séparées à la crête "
               "supérieure : couleur = (matériau + moitié) mod 3",
               "matériau 1 vernis_brillant (couleurs 0, 1), matériau 2 plastique_satine (couleurs 1, 2), "
               "matériau 3 tissu_mat_tisse (couleurs 2, 0, toile en vrai déplacement géométrique "
               f"période {p['periode']:g} mm, hauteur {p['hauteur']:g} mm)",
               "3 couleurs réalistes : brique (0,62, 0,16, 0,10), bleu pétrole (0,09, 0,26, 0,48), ivoire (0,76, 0,72, 0,62)",
               f"{len(f)} faces, maillage sans relief dans gt/gt.ply"],
    )


SCENES_REALISTES = {s.__name__: s for s in (s09_relief, s10_sneaker, s15_tore_croisement)}

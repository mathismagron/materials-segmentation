"""Labels de matériaux : des masques 2D peints vers le maillage, et du maillage vers les cartes de chaque vue.

Étiquettes : 0 pour le fond (ou « non annoté » dans un masque peint), `k` pour le matériau `k`, 255 pour un pixel du
masque de l'objet que le maillage ne couvre pas.
"""

import numpy as np
from scipy.ndimage import maximum_filter, minimum_filter
from scipy.spatial import cKDTree

NON_COUVERT = 255
VOISINS = 5
SEUIL_ELOIGNE = 3.0


def echantillons(objet, cartes):
    """Points 3D touchés par les pixels peints. `cartes` : {pose: carte uint8 pleine taille, 0 = non peint}.

    Rend les points, leur étiquette et la taille d'un pixel à leur distance (en mm).
    """
    points, etiquettes, tailles = [], [], []
    for k, carte in cartes.items():
        v, u = np.nonzero(carte)
        faces, lieux = objet.lancer(k, v, u, points=True)
        touche = faces >= 0
        points.append(lieux[touche])
        etiquettes.append(carte[v[touche], u[touche]])
        profondeur = (lieux[touche] - objet.C[k]) @ objet.R[k][:, 2]
        tailles.append(profondeur / objet.f)
    if not points:
        raise ValueError("aucune vue peinte")
    return np.concatenate(points), np.concatenate(etiquettes), np.concatenate(tailles)


def vote_voisins(arbre, etiquettes, requetes, voisins=VOISINS):
    distances, indices = arbre.query(requetes, k=voisins, workers=-1)
    choix = etiquettes[indices]
    n_etiquettes = int(etiquettes.max()) + 1
    lignes = np.repeat(np.arange(len(requetes)), voisins)
    comptes = np.bincount(lignes * n_etiquettes + choix.ravel(), minlength=len(requetes) * n_etiquettes)
    return comptes.reshape(-1, n_etiquettes).argmax(1).astype(np.uint8), distances[:, 0]


def relever(objet, cartes):
    """Étiquette de chaque face du maillage, par vote des 5 points peints les plus proches de son centre.

    Rend aussi un booléen par face : vrai si son centre est à plus de 3 tailles de pixel du point peint le plus proche,
    c'est-à-dire si aucune vue peinte ne la voit. Son étiquette vient alors de ses voisines, elle est à contrôler.
    """
    points, etiquettes, tailles = echantillons(objet, cartes)
    arbre = cKDTree(points)
    centres = objet.maillage.triangles_center
    faces = np.empty(len(centres), np.uint8)
    eloignees = np.empty(len(centres), bool)
    seuil = SEUIL_ELOIGNE * float(np.median(tailles))
    for debut in range(0, len(centres), 2_000_000):
        tranche = slice(debut, debut + 2_000_000)
        faces[tranche], distance = vote_voisins(arbre, etiquettes, centres[tranche])
        eloignees[tranche] = distance > seuil
    return faces, eloignees


def projeter(objet, faces_etiquettes, k, *, ignorer_dos=False):
    """Carte de la pose `k` : étiquette de la face vue au centre de chaque pixel du masque."""
    masque = objet.masque(k)
    carte = np.zeros(masque.shape, np.uint8)
    v, u = np.nonzero(masque)
    faces = objet.lancer(k, v, u)
    valeurs = np.full(len(faces), NON_COUVERT, np.uint8)
    vus = np.flatnonzero(faces >= 0)
    if ignorer_dos:
        # Un rayon peut traverser un trou du scan et atteindre le dos de la paroi opposée.
        for debut in range(0, len(vus), 200_000):
            ids = vus[debut:debut + 200_000]
            triangles = np.asarray(objet.maillage.vertices)[objet.maillage.faces[faces[ids]]]
            a, b, c = triangles.transpose(1, 0, 2)
            normale = np.cross(b - a, c - a)
            devant = np.einsum("ij,ij->i", normale, objet.C[k] - a) > 0
            valeurs[ids[devant]] = faces_etiquettes[faces[ids[devant]]]
    else:
        valeurs[vus] = faces_etiquettes[faces[vus]]
    carte[v, u] = valeurs
    return carte


def purete(carte):
    """1 si les 3 × 3 pixels voisins ont la même étiquette, comme dans le banc de synthèse."""
    return (maximum_filter(carte, 3, mode="nearest") == minimum_filter(carte, 3, mode="nearest")).astype(np.uint8)


def reporter_points(maillage, faces_etiquettes, points):
    """Étiquette de chaque point de référence (`gt_pcd.npy`) : celle de la face dont le centre est le plus proche."""
    arbre = cKDTree(maillage.triangles_center)
    sortie = np.empty(len(points), faces_etiquettes.dtype)
    for debut in range(0, len(points), 1_000_000):
        _, indices = arbre.query(points[debut:debut + 1_000_000], workers=-1)
        sortie[debut:debut + 1_000_000] = faces_etiquettes[indices]
    return sortie

"""Rend nettes les limites d'un découpage : chacune se pose au milieu de la transition vue sur les photos, puis se lisse.

`contours.py` trouve quelle pièce va où. Ici, on ne change que le tracé des limites, d'au plus `portee`. Le long d'une limite, une photo est
un peu floue : la couleur passe d'une pièce à l'autre en deux ou trois pixels, et le vrai bord est au milieu de ce passage, en lumière
linéaire. On procède ainsi :

1. près des limites, la surface est redécoupée en grains deux fois plus fins que les cellules
2. chaque grain prend la couleur moyenne des photos qui le voient de face, sans reflets, lue entre les pixels
3. il va à la pièce voisine dont la couleur, mesurée au cœur de cette pièce et tout près de là, est la plus proche. Le relief fin du scan
   aide quand les couleurs se ressemblent : un film est lisse, un tissu ne l'est pas. Et ce qui dépasse nettement du plan d'une pièce n'en
   fait pas partie : le flanc d'un lacet, à l'ombre, n'est pas la maille du dessous
4. un lissage efface les dents de la ligne : à couleurs égales, un grain suit ses voisins

Aucun réseau, aucun apprentissage. Là où deux pièces ont la même couleur et le même relief, la limite reste où elle était, seulement lissée.
"""

import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from . import cellules, commun, contours, photos, relief

VERSION = 1
FINESSE = 2  # côté d'une cellule divisé par celui d'un grain
COS_MIN = 0.35
SAUT = 0.7  # unités du maillage : au-delà, deux pixels voisins ne montrent pas la même surface
PLANCHER = np.array([0.02, 0.02, 0.02, 0.25], np.float32)  # écart type minimal : couleur pour un blanc à 1, puis logarithme du relief fin
PLAFOND = 12.0
DESSUS = 0.6  # unités du maillage : une pièce plus haute que cela au-dessus d'une autre est posée dessus, et son flanc lui appartient
PIED = 0.35  # hauteur à partir de laquelle on n'est plus sur la pièce du dessous


class Grains:
    """Grains d'une bande de surface : position, normale, aire, cellule d'origine, et grain de chaque face de la bande."""

    def __init__(self, position, normale, aire, cellule, faces, grain_de_face):
        self.position, self.normale, self.aire, self.cellule = position, normale, aire, cellule
        self.faces, self.grain_de_face = faces, grain_de_face
        self.couleur_cellules = self.poids_cellules = None  # couleur de toutes les cellules, remplie par `affiner`

    def __len__(self):
        return len(self.aire)


def decouper(surface, bande):
    """Grains des cellules où `bande` est vrai. Un grain ne déborde jamais de sa cellule."""
    sommets, faces = np.asarray(surface.obj.maillage.vertices), np.asarray(surface.obj.maillage.faces)
    ids = np.flatnonzero(bande[surface.face_cellule])
    bas, taille = sommets.min(0), surface.taille / FINESSE
    cles = np.empty(len(ids), np.int64)
    etendue = np.floor((sommets.max(0) - bas) / taille).astype(np.int64) + 1
    for debut in range(0, len(ids), cellules.BLOC):
        c = np.floor((sommets[faces[ids[debut:debut + cellules.BLOC]]].mean(1) - bas) / taille).astype(np.int64)
        cles[debut:debut + cellules.BLOC] = (c[:, 0] * etendue[1] + c[:, 1]) * etendue[2] + c[:, 2]
    _, premiere, grain = np.unique(cles, return_index=True, return_inverse=True)
    grain = grain.ravel()
    n = len(premiere)
    aire, position, normale = np.zeros(n), np.zeros((n, 3)), np.zeros((n, 3))
    for debut in range(0, len(ids), cellules.BLOC):
        g = grain[debut:debut + cellules.BLOC]
        a, b, c = sommets[faces[ids[debut:debut + cellules.BLOC]]].transpose(1, 0, 2)
        croix = np.cross(b - a, c - a) / 2
        aires = np.linalg.norm(croix, axis=1)
        aire += np.bincount(g, aires, n)
        for i in range(3):
            position[:, i] += np.bincount(g, (a[:, i] + b[:, i] + c[:, i]) / 3 * aires, n)
            normale[:, i] += np.bincount(g, croix[:, i], n)
    position /= np.maximum(aire, 1e-30)[:, None]
    normale /= np.maximum(np.linalg.norm(normale, axis=1, keepdims=True), 1e-30)
    return Grains(position.astype(np.float32), normale.astype(np.float32), aire.astype(np.float32),
                  np.asarray(surface.face_cellule[ids[premiere]]).astype(np.int64), ids, grain.astype(np.int32))


def lire(image, v, u):
    """Valeur de `image` (lignes, colonnes, canaux) entre les pixels, aux lignes `v` et colonnes `u` réelles."""
    h, w = image.shape[:2]
    v, u = np.clip(v, 0, h - 1.001), np.clip(u, 0, w - 1.001)
    i, j = v.astype(np.int64), u.astype(np.int64)
    a, b = (v - i).astype(np.float32)[:, None], (u - j).astype(np.float32)[:, None]
    haut = image[i, j] * (1 - b) + image[i, j + 1] * b
    return haut * (1 - a) + (image[i + 1, j] * (1 - b) + image[i + 1, j + 1] * b) * a


def _continue(surface, k):
    """Pixels de la pose `k` dont tous les voisins montrent la même surface : ailleurs, un pixel mélange deux objets."""
    from scipy import ndimage

    carte = surface.carte(k)
    profondeur = np.full(carte.shape, np.nan, np.float32)
    vus = carte >= 0
    profondeur[vus] = surface.obj.projeter(k, surface.position[carte[vus]])[2]
    loin = float(np.nanmax(profondeur)) + 100
    pleine = np.where(vus, profondeur, loin)
    return ndimage.maximum_filter(pleine, 3) - ndimage.minimum_filter(pleine, 3) < SAUT


def couleurs(surface, position, normale, cellule, fils=4, vue="mediane"):
    """Couleur moyenne (RVB linéaire, blanc à 1) de points de la surface dans les photos sans reflets, et poids total des photos.
    `vue` : `mediane`, ou `eclairee` (`photos.eclairee`) pour un objet mat à plis.

    Une photo compte d'autant plus qu'elle voit le point de face. Elle ne compte presque pas au bord d'un objet qui en cache un autre.
    """
    somme, poids = np.zeros((len(position), 3), np.float32), np.zeros(len(position), np.float32)

    def pose(k):
        vues = np.zeros(len(surface), bool)
        vues[surface.visibles(k)[0]] = True
        vers = surface.obj.C[k].astype(np.float32) - position
        cos = np.einsum("ij,ij->i", vers, normale) / np.maximum(np.linalg.norm(vers, axis=1), 1e-9)
        ids = np.flatnonzero(vues[cellule] & (cos > COS_MIN))
        if not len(ids):
            return None
        nom = surface.obj.jeu, surface.obj.nom, surface.obj.tier, k
        chemin = photos.eclairee(*nom) if vue == "eclairee" else photos.preparer_pose(*nom) / f"{vue}.jpg"
        image = (np.asarray(Image.open(chemin)).astype(np.float32) / 255) ** photos.GAMMA
        v, u, _ = surface.obj.projeter(k, position[ids])
        zone = surface.zone(k)
        v, u = v - zone[0].start, u - zone[1].start
        net = _continue(surface, k)
        p = cos[ids] ** 2 * np.where(net[np.clip(np.rint(v).astype(int), 0, net.shape[0] - 1), np.clip(np.rint(u).astype(int), 0, net.shape[1] - 1)], 1, 0.01)
        return ids, lire(image, v, u) * p[:, None], p

    with ThreadPoolExecutor(fils) as executeur:
        for debut in range(0, surface.obj.n_poses, fils):
            for r in executeur.map(pose, range(debut, min(debut + fils, surface.obj.n_poses))):
                if r is not None:
                    somme[r[0]] += r[1]
                    poids[r[0]] += r[2]
    return somme / np.maximum(poids, 1e-9)[:, None], poids


def coeurs_locaux(surface, liens, zone, profondeur=0.55, part=0.6, rayon=1.2):
    """Cellules au cœur de leur zone : à `profondeur` de la limite, ou près de l'axe quand la zone est plus fine que cela."""
    a, b = liens
    differe = zone[a] != zone[b]
    bord = np.zeros(len(surface), bool)
    bord[a[differe]] = bord[b[differe]] = True
    fond = np.minimum(contours.distance(surface, liens, bord, 3.0)[0], 3.0)
    axe = fond.copy()
    pas = 0.0
    meme = ~differe
    while pas < rayon:  # plus grande profondeur atteinte dans la même zone, de proche en proche
        suivant = axe.copy()
        np.maximum.at(suivant, a[meme], axe[b[meme]])
        np.maximum.at(suivant, b[meme], axe[a[meme]])
        axe, pas = suivant, pas + surface.taille
    return (fond >= np.minimum(profondeur, part * axe)) & ~bord | ((fond >= part * axe) & (axe < 2 * surface.taille)), fond


def affiner(surface, zone, muettes=(), portee=0.6, lissage=0.3, raideur=3.0, moyennage=0.7, tours=15, ancre=None, garder=None,
            relief_fin=True, posees=True, vue="mediane"):
    """Grains de la bande autour des limites de `zone` (une valeur par cellule) et zone de chacun, limites recalées et lissées.

    `muettes` : zones sans couleur propre (surfaces mal vues), dont les limites sont seulement lissées. `portee` : déplacement le plus grand.
    `lissage` : rayon du lissage. `raideur` : poids du lissage face à la couleur.
    `moyennage` : part de la preuve qui vient des voisins. `ancre` : pour chaque cellule, ce qu'il en coûte à un de ses grains de changer de
    zone, là où quelqu'un a vérifié sur la photo. `relief_fin` et `posees` : à couper quand le maillage n'est pas un scan. Reconstruit à partir de
    photos, il n'a ni la trame des tissus ni les vraies marches entre deux pièces.
    """
    zone = np.asarray(zone)
    liens = contours.voisines(surface)
    coeur, fond = coeurs_locaux(surface, liens, zone)
    bande = fond <= portee + 2 * surface.taille
    grains = decouper(surface, bande)
    couleur, poids = _couleurs_gardees(surface, grains, garder, vue)
    n = len(grains)
    grains.couleur_cellules, grains.poids_cellules = couleur[n:], poids[n:]
    traits = np.column_stack([couleur, _relief(surface, grains) if relief_fin else np.zeros(len(couleur), np.float32)])
    traits_cellule, poids_cellule, traits, poids = traits[n:], poids[n:], traits[:n], poids[:n]
    # Candidates : pour chaque grain, les zones présentes à moins de `portee`. Une ligne par couple (grain, zone).
    noms = np.unique(zone)
    qui, laquelle, loin, moyenne, variance, hauteur = [], [], [], [], [], []
    for c, nom in enumerate(noms):
        ici = np.flatnonzero((zone == nom) & (fond <= 3.0))
        d, i = cKDTree(surface.position[ici]).query(grains.position, distance_upper_bound=portee + surface.taille, workers=-1)
        g = np.flatnonzero(np.isfinite(d))
        g = g[(np.einsum("ij,ij->i", surface.normale[ici[i[g]]], grains.normale[g]) > -0.2) | (zone[grains.cellule[g]] == nom)]
        source = ici[coeur[ici] & (poids_cellule[ici] > 0.3)]
        m, v = _voisinage_moyen(surface.position[source], traits_cellule[source], grains.position[g]) if nom not in muettes and len(source) >= 12 \
            else (np.full((len(g), 4), np.nan, np.float32),) * 2
        qui.append(g)
        laquelle.append(np.full(len(g), c))
        loin.append(np.where(zone[grains.cellule[g]] == nom, 0, np.maximum(d[g] - surface.taille / 2, 0.01)).astype(np.float32))
        moyenne.append(m)
        variance.append(v)
        hauteur.append(_hauteur(surface.position[source], surface.normale[source], grains.position[g]) if nom not in muettes and len(source) >= 12
                       else np.full(len(g), np.nan, np.float32))
    ordre = np.argsort(np.concatenate(qui), kind="stable")
    qui, laquelle, loin, moyenne, variance, hauteur = (np.concatenate(x)[ordre] for x in (qui, laquelle, loin, moyenne, variance, hauteur))
    debuts = np.searchsorted(qui, np.arange(n))
    # Écart à chaque candidate, rapporté à la dispersion commune des candidates du grain.
    connue = ~np.isnan(moyenne[:, 0]) & (poids[qui] > 0.3)
    combien = np.maximum(np.add.reduceat(connue.astype(np.float32), debuts), 1)
    commune = np.add.reduceat(np.where(connue[:, None], variance, 0), debuts) / combien[:, None] + PLANCHER**2
    # Une ombre ou une arête, le long du bord, sort de ce que valent les pièces voisines : on la ramène à la plus proche.
    bas = np.minimum.reduceat(np.where(connue[:, None], moyenne, np.inf), debuts)
    haut = np.maximum.reduceat(np.where(connue[:, None], moyenne, -np.inf), debuts)
    traits = np.where(np.isfinite(bas), np.clip(traits, bas, np.maximum(bas, haut)), traits)
    cout = np.where(connue, ((traits[qui] - np.nan_to_num(moyenne)) ** 2 / commune[qui]).sum(1), np.inf)
    mieux = np.minimum.reduceat(cout, debuts)
    cout = np.minimum(np.where(connue, cout - np.where(np.isfinite(mieux), mieux, 0)[qui], 0), PLAFOND)
    # Lissage : chaque grain compte ses voisins, y compris les cellules restées hors de la bande.
    fixe = np.flatnonzero(~bande & (fond <= portee + 2 * surface.taille + 2 * lissage))
    points, normales = np.concatenate([grains.position, surface.position[fixe]]), np.concatenate([grains.normale, surface.normale[fixe]])
    rang = np.searchsorted(noms, zone[np.concatenate([grains.cellule, fixe])])
    voisinage = _voisinage(points, normales, np.concatenate([grains.aire, surface.aire[fixe]]), n, lissage)
    lignes = [np.flatnonzero(laquelle == c) for c in range(len(noms))]
    # Un fil ou un trou de maille ne décide pas seul : la preuve est moyennée sur les voisins qui ont la même candidate.
    for ligne in lignes:
        somme, present = np.zeros(len(points), np.float32), np.zeros(len(points), np.float32)
        somme[qui[ligne]], present[qui[ligne]] = cout[ligne], 1
        cout[ligne] = (1 - moyennage) * cout[ligne] + moyennage * (voisinage @ somme)[qui[ligne]] / np.maximum((voisinage @ present)[qui[ligne]], 1e-6)
    if posees:
        cout += _posee(hauteur, qui, debuts)
    cout += 0.6 * loin / portee  # sans preuve, la limite ne bouge pas
    if ancre is not None:
        cout += np.where(zone[grains.cellule[qui]] == noms[laquelle], 0, np.asarray(ancre, np.float32)[grains.cellule[qui]])
    for _ in range(tours):
        total = cout.copy()
        for c, ligne in enumerate(lignes):
            total[ligne] -= 2 * raideur * (voisinage @ (rang == c).astype(np.float32))[qui[ligne]]
        choix = np.lexsort((total, qui))[debuts]  # la candidate la moins chère de chaque grain
        nouveau = laquelle[choix]
        change = int((nouveau != rang[:n]).sum())
        rang[:n] = nouveau
        if change < 2e-4 * n:
            break
    return grains, noms[rang[:n]]


def _hauteur(position, normale, points, voisins=30, rayon=3.0, minimum=8, bloc=200_000):
    """Hauteur de chaque point au-dessus du plan des `position` les plus proches. NaN s'il y en a trop peu à portée."""
    arbre = cKDTree(position)
    sortie = np.full(len(points), np.nan, np.float32)
    for debut in range(0, len(points), bloc):
        tranche = slice(debut, debut + bloc)
        d, i = arbre.query(points[tranche], k=min(voisins, len(position)), distance_upper_bound=rayon, workers=-1)
        pris = np.isfinite(d)
        i[~pris] = 0
        nombre = np.maximum(pris.sum(1), 1)[:, None]
        centre = (position[i] * pris[..., None]).sum(1) / nombre
        n = (normale[i] * pris[..., None]).sum(1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        h = np.einsum("ij,ij->i", points[tranche] - centre, n)
        sortie[tranche] = np.where(pris.sum(1) >= minimum, h, np.nan)
    return sortie


def _posee(hauteur, qui, debuts):
    """Coût de chaque candidate d'après la hauteur du grain au-dessus de son plan, quand une candidate est posée sur une autre."""
    connue = np.isfinite(hauteur)
    dessous = np.maximum.reduceat(np.where(connue, hauteur, -np.inf), debuts)[qui]  # au-dessus du plan le plus bas
    epaisseur = np.where(connue, dessous - np.where(connue, hauteur, 0), 0)  # hauteur du plan de la candidate au-dessus de ce plan
    empile = np.maximum.reduceat(epaisseur, debuts)[qui] > DESSUS
    bas = np.where(connue & empile & (epaisseur <= DESSUS), np.maximum(dessous - epaisseur - PIED, 0), 0)
    haut = np.where(connue & empile & (epaisseur > DESSUS), np.maximum(PIED - dessous, 0), 0)
    return np.minimum(((bas + haut) / 0.12) ** 2, PLAFOND).astype(np.float32)


def _relief(surface, grains, rayon=0.25, voisins=12):
    """Logarithme du relief fin des grains puis des cellules, moyenné autour de chacun."""
    fin = np.log(np.maximum(relief.mesurer(surface.obj.jeu, surface.obj.nom, surface.obj.tier)["grain"], 1e-4))
    d, i = cKDTree(surface.position).query(np.concatenate([grains.position, surface.position]), k=voisins, distance_upper_bound=3 * rayon, workers=-1)
    pris = np.isfinite(d)
    i[~pris] = 0
    w = np.where(pris, np.exp(-0.5 * (np.where(pris, d, 0) / rayon) ** 2), 0).astype(np.float32)
    return ((fin[i] * w).sum(1) / np.maximum(w.sum(1), 1e-9)).astype(np.float32)


def trop_clair(surface, avant, apres, couleur, poids, exces=1.3, ecart=15.0):
    """Cellules passées de `avant` à `apres` alors que les photos s'y opposent : leur couleur est celle de l'ancienne zone, et bien plus claire
    que la nouvelle. Le contraire ne prouve rien : une ombre assombrit une surface, rien ne l'éclaircit."""
    coeur = coeurs_locaux(surface, contours.voisines(surface), avant)[0] & (avant == apres) & (poids > 0.3)
    change = np.flatnonzero((avant != apres) & (poids > 0.3))
    distance, clarte = np.full((2, len(change)), np.nan), np.full(len(change), np.inf)
    for c, zone in enumerate((avant[change], apres[change])):
        for nom in np.unique(zone):
            ici, source = np.flatnonzero(zone == nom), np.flatnonzero(coeur & (avant == nom))
            if len(source) < 12:
                continue
            m, v = _voisinage_moyen(surface.position[source], couleur[source], surface.position[change[ici]], voisins=60, rayon=8.0)
            distance[c, ici] = ((couleur[change[ici]] - m) ** 2 / (v + 0.04**2)).sum(1)
            if c:
                clarte[ici] = m.mean(1)
    refus = np.zeros(len(surface), bool)
    refus[change] = (distance[1] - distance[0] > ecart) & (couleur[change].mean(1) > exces * np.nan_to_num(clarte, nan=np.inf) + 0.02)
    return refus


def nettoyer(grains, zone, minimum=1.0):
    """Une tache plus petite que `minimum` (aire) rejoint la zone la plus présente autour d'elle."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    zone = zone.copy()
    d, b = cKDTree(grains.position).query(grains.position, k=10, workers=-1)
    a = np.repeat(np.arange(len(grains)), 9)
    b, proche = b[:, 1:].ravel(), d[:, 1:].ravel() < 4 * np.median(d[:, 1])
    face = proche & (np.einsum("ij,ij->i", grains.normale[a], grains.normale[b]) > 0)
    a, b = a[face], b[face]
    for _ in range(3):
        meme = zone[a] == zone[b]
        tache = connected_components(coo_matrix((np.ones(meme.sum(), np.int8), (a[meme], b[meme])), (len(zone), len(zone))), directed=False)[1]
        petite = np.bincount(tache, grains.aire)[tache] < (minimum if np.isscalar(minimum) else minimum[zone])
        lien = petite[a] & ~meme
        if not lien.any():
            break
        # Pour chaque petite tache, la zone voisine avec laquelle elle a le plus de contacts.
        cle, compte = np.unique(tache[a[lien]].astype(np.int64) * 256 + zone[b[lien]], return_counts=True)
        ordre = np.lexsort((-compte, cle // 256))
        premiere = np.unique(cle[ordre] // 256, return_index=True)[1]
        vers = np.zeros(int(tache.max()) + 1, zone.dtype)
        vers[cle[ordre][premiere] // 256] = cle[ordre][premiere] % 256
        change = petite & (vers[tache] > 0)
        zone[change] = vers[tache[change]]
    return zone


def _voisinage_moyen(position, valeurs, points, voisins=40, rayon=2.6, minimum=8, bloc=200_000):
    """Moyenne et variance des `valeurs` les plus proches de chaque point. NaN s'il y en a moins de `minimum` à portée."""
    arbre = cKDTree(position)
    moyenne, variance = (np.full((len(points), valeurs.shape[1]), np.nan, np.float32) for _ in range(2))
    for debut in range(0, len(points), bloc):
        tranche = slice(debut, debut + bloc)
        d, i = arbre.query(points[tranche], k=min(voisins, len(position)), distance_upper_bound=rayon, workers=-1)
        pris = np.isfinite(d)
        i[~pris] = 0
        nombre = pris.sum(1)
        v = valeurs[i] * pris[..., None]
        m = v.sum(1) / np.maximum(nombre, 1)[:, None]
        e = ((v - m[:, None]) ** 2 * pris[..., None]).sum(1) / np.maximum(nombre, 1)[:, None]
        assez = nombre >= minimum
        moyenne[tranche] = np.where(assez[:, None], m, np.nan)
        variance[tranche] = np.where(assez[:, None], e, np.nan)
    return moyenne, variance


def _voisinage(points, normales, aires, n, lissage, voisins=28, bloc=300_000):
    """Matrice creuse des poids de lissage : part de chaque point dans le voisinage des `n` premiers, du même côté de la surface."""
    from scipy.sparse import csr_matrix

    arbre = cKDTree(points)
    indices, poids = np.zeros((n, voisins), np.int32), np.zeros((n, voisins), np.float32)
    for debut in range(0, n, bloc):
        tranche = slice(debut, min(debut + bloc, n))
        d, i = arbre.query(points[tranche], k=voisins, distance_upper_bound=2.5 * lissage, workers=-1)
        pris = np.isfinite(d)
        i[~pris] = 0
        w = np.where(pris, np.exp(-0.5 * (np.where(pris, d, 0) / lissage) ** 2), 0) * aires[i]
        w *= np.einsum("ijk,ik->ij", normales[i], normales[tranche]) > 0.1
        indices[tranche], poids[tranche] = i, w / np.maximum(w.sum(1, keepdims=True), 1e-12)
    return csr_matrix((poids.ravel(), indices.ravel(), np.arange(0, n * voisins + 1, voisins)), (n, len(points)))


def _couleurs_gardees(surface, grains, garder, vue="mediane"):
    """Couleurs des grains puis des cellules. `garder` : fichier où les relire si rien n'a changé, car leur mesure prend une minute."""
    marque = f"{VERSION}{'' if vue == 'mediane' else '_' + vue}_{len(grains)}_{float(grains.position.sum()):.1f}_{json.loads((surface.dossier / 'pret.json').read_text())['empreinte']}"
    if garder is not None and garder.exists():
        with np.load(garder) as z:
            if str(z["marque"]) == marque:
                return z["couleur"], z["poids"]
    couleur, poids = couleurs(surface, np.concatenate([grains.position, surface.position]), np.concatenate([grains.normale, surface.normale]),
                              np.concatenate([grains.cellule, np.arange(len(surface))]), vue=vue)
    if garder is not None:
        commun.remplacer(garder, lambda f: np.savez(f, marque=marque, couleur=couleur, poids=poids))
    return couleur, poids


class Fines:
    """Limites fines d'une proposition (`limites.npz`), pour les montrer plus nettes que le pixel dans l'atelier."""

    def __init__(self, surface, chemin):
        self.surface = surface
        with np.load(chemin) as z:
            self.zone, cellule, self.arbre = z["zone"], z["cellule"], cKDTree(z["position"])
        self.bande = np.zeros(len(surface), bool)
        self.bande[cellule] = True

    def carte(self, k, zone, touchees, finesse=2):
        """Zone de chaque `finesse`-ième de pixel de la pose `k`. `zone` : celle de chaque cellule. `touchees` : cellules repeintes depuis."""
        s = self.surface
        cellule = np.repeat(np.repeat(s.carte(k), finesse, 0), finesse, 1)
        sortie = np.zeros(cellule.shape, np.uint8)
        vus = cellule >= 0
        sortie[vus] = zone[cellule[vus]]
        vus[vus] = (self.bande & ~touchees)[cellule[vus]]
        v, u = np.nonzero(vus)
        if not len(v):
            return sortie
        cadre, c = s.zone(k), cellule[v, u]
        # Point de la surface sous chaque morceau de pixel : le rayon coupe le plan de la cellule que montre ce pixel.
        rayon = s.obj.directions(k, (v + 0.5) / finesse - 0.5 + cadre[0].start, (u + 0.5) / finesse - 0.5 + cadre[1].start)
        point, normale = s.position[c], s.normale[c]
        pente = np.einsum("ij,ij->i", rayon, normale)
        t = np.einsum("ij,ij->i", point - s.obj.C[k], normale) / np.where(np.abs(pente) < 1e-3, 1e-3, pente)
        touche = s.obj.C[k] + t[:, None] * rayon
        loin = np.linalg.norm(touche - point, axis=1) > 2.5 * s.taille
        touche[loin] = point[loin]
        sortie[v, u] = self.zone[self.arbre.query(touche, workers=-1)[1]]
        return sortie


def vers_faces(surface, zone, grains, zone_grains):
    """Zone de chaque face du maillage : celle de son grain près des limites, celle de sa cellule ailleurs."""
    faces = surface.vers_faces(zone)
    faces[grains.faces] = zone_grains[grains.grain_de_face]
    return faces


def vers_cellules(surface, zone, grains, zone_grains):
    """Zone la plus étendue de chaque cellule après recalage."""
    sortie = np.asarray(zone).copy()
    noms = np.unique(zone_grains)
    aires = np.stack([np.bincount(grains.cellule[zone_grains == nom], grains.aire[zone_grains == nom], len(surface)) for nom in noms])
    touchees = aires.max(0) > 0
    sortie[touchees] = noms[aires.argmax(0)[touchees]]
    return sortie

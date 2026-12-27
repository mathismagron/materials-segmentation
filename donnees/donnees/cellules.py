"""Surface découpée en petites cellules, pour annoter un maillage de millions de faces sans attendre.

Une cellule réunit les faces dont le centre tombe dans le même petit cube. L'atelier peint des cellules : une correction
faite sur une photo se voit aussitôt dans toutes les autres. La découpe ne dépend que du maillage, pas de la résolution
des photos : une relecture commencée en d8 se reprend en d4. Le maillage n'est lu qu'une fois, au premier lancement. Tout est gardé sous `MATERIALS_SEG_DATA/.donnees/cache/cellules/` et se recalcule si
on l'efface.

    surface.npz          position, normale et aire de chaque cellule, réglages
    face_cellule.npy     cellule de chaque face
    pose_KK.npy          cellule vue par chaque pixel du cadre de la pose, -1 si aucune
"""

import json

import numpy as np

from . import commun, geometrie

VERSION = 2
FINESSE = 1_500_000  # côté d'une cellule : racine de l'aire de l'objet divisée par ce nombre
BLOC = 2_000_000
MARGE = 20


def cadre(masque, marge=MARGE):
    """Rectangle (lignes, colonnes) qui entoure le masque, avec une marge."""
    v, u = np.nonzero(masque)
    if not len(v):
        return slice(0, masque.shape[0]), slice(0, masque.shape[1])
    return (slice(max(int(v.min()) - marge, 0), min(int(v.max()) + marge + 1, masque.shape[0])),
            slice(max(int(u.min()) - marge, 0), min(int(u.max()) + marge + 1, masque.shape[1])))


def taille_pixel(obj, sommets):
    """Taille d'un pixel sur l'objet, en unités du maillage, à la distance médiane des caméras."""
    centre = (sommets.min(0) + sommets.max(0)) / 2
    return float(np.median(np.linalg.norm(obj.C - centre, axis=1) / obj.focales()))


def decouper(sommets, faces, taille):
    """Cellule de chaque face, puis position, normale et aire de chaque cellule."""
    n = len(faces)
    bas = sommets.min(0)
    etendue = np.floor((sommets.max(0) - bas) / taille).astype(np.int64) + 1
    cles = np.empty(n, np.int64)
    for debut in range(0, n, BLOC):
        centres = sommets[faces[debut:debut + BLOC]].mean(1)
        c = np.floor((centres - bas) / taille).astype(np.int64)
        cles[debut:debut + BLOC] = (c[:, 0] * etendue[1] + c[:, 1]) * etendue[2] + c[:, 2]
    _, cellule = np.unique(cles, return_inverse=True)
    del cles
    k = int(cellule.max()) + 1
    aire, position, normale = np.zeros(k), np.zeros((k, 3)), np.zeros((k, 3))
    for debut in range(0, n, BLOC):
        ids = cellule[debut:debut + BLOC]
        a, b, c = sommets[faces[debut:debut + BLOC]].transpose(1, 0, 2)
        croix = np.cross(b - a, c - a) / 2
        aires = np.linalg.norm(croix, axis=1)
        aire += np.bincount(ids, aires, k)
        for i in range(3):
            position[:, i] += np.bincount(ids, (a[:, i] + b[:, i] + c[:, i]) / 3 * aires, k)
            normale[:, i] += np.bincount(ids, croix[:, i], k)
    position /= np.maximum(aire, 1e-30)[:, None]
    normale /= np.maximum(np.linalg.norm(normale, axis=1, keepdims=True), 1e-30)
    return cellule.astype(np.uint32), position.astype(np.float32), normale.astype(np.float32), aire.astype(np.float32)


class Surface:
    """Cellules d'un objet et cartes pixel vers cellule. Voir `ouvrir`."""

    def __init__(self, obj, dossier):
        self.obj, self.dossier = obj, dossier
        with np.load(dossier / "surface.npz") as z:
            self.position, self.normale, self.aire = z["position"], z["normale"], z["aire"]
            self.taille, self.pixel, self.n_faces = float(z["taille"]), float(z["pixel"]), int(z["n_faces"])
            self.cadres = z["cadres"]
        self._cartes = {}

    def __len__(self):
        return len(self.aire)

    @property
    def face_cellule(self):
        return np.load(self.dossier / "face_cellule.npy", mmap_mode="r")

    def zone(self, k):
        v0, v1, u0, u1 = (int(x) for x in self.cadres[k])
        return slice(v0, v1), slice(u0, u1)

    def carte(self, k):
        """Cellule vue par chaque pixel du cadre de la pose `k`, -1 hors de l'objet ou dans un trou du maillage."""
        if k not in self._cartes:
            self._cartes[k] = np.load(self.dossier / f"pose_{k:02d}.npy")
        return self._cartes[k]

    def visibles(self, k, ids=None):
        """Cellules vues dans la pose `k` et leur pixel (ligne, colonne) dans le cadre.

        Une cellule est vue si elle fait face à la caméra et si aucune surface plus proche ne la cache.
        """
        ids = np.arange(len(self)) if ids is None else np.asarray(ids)
        points = self.position[ids]
        devant = np.einsum("ij,ij->i", self.normale[ids], self.obj.C[k] - points) > 0
        ids, points = ids[devant], points[devant]
        v, u, z = self.obj.projeter(k, points)
        carte = self.carte(k)
        zone = self.zone(k)
        v, u = np.rint(v).astype(np.int64) - zone[0].start, np.rint(u).astype(np.int64) - zone[1].start
        dedans = (v >= 0) & (u >= 0) & (v < carte.shape[0]) & (u < carte.shape[1])
        ids, v, u, z = ids[dedans], v[dedans], u[dedans], z[dedans]
        vue = carte[v, u]
        touche = vue >= 0
        ids, v, u, z, vue = ids[touche], v[touche], u[touche], z[touche], vue[touche]
        _, _, z_vue = self.obj.projeter(k, self.position[vue])
        proche = z - z_vue < 3 * self.pixel
        return ids[proche], v[proche], u[proche]

    def sous(self, k, masque):
        """Cellules peintes par `masque` (booléen, au format du cadre) dans la pose `k`."""
        lignes, colonnes = np.nonzero(masque)
        if not len(lignes):
            return np.zeros(0, np.int64)
        vues = self.carte(k)[lignes, colonnes]
        vues = np.unique(vues[vues >= 0])
        if not len(vues):
            return vues.astype(np.int64)
        marge = 3 * self.pixel
        bas, haut = self.position[vues].min(0) - marge, self.position[vues].max(0) + marge
        proches = np.flatnonzero(np.all((self.position >= bas) & (self.position <= haut), axis=1))
        ids, v, u = self.visibles(k, proches)
        return np.union1d(ids[masque[v, u]], vues).astype(np.int64)

    def vers_faces(self, valeurs):
        """Une valeur par cellule devient une valeur par face du maillage."""
        return np.asarray(valeurs)[self.face_cellule]

    def depuis_faces(self, valeurs):
        """Valeur la plus fréquente, en nombre de faces, dans chaque cellule. `valeurs` : uint8 par face."""
        valeurs = np.asarray(valeurs)
        classes = np.unique(valeurs)
        meilleur, sortie = np.zeros(len(self), np.int64), np.zeros(len(self), valeurs.dtype)
        cellule = self.face_cellule
        for c in classes:
            compte = np.bincount(cellule[valeurs == c], minlength=len(self))
            mieux = compte > meilleur
            meilleur[mieux], sortie[mieux] = compte[mieux], c
        return sortie


def dossier_cache(jeu, objet, tier):
    return commun.interne("cache", "cellules", f"{jeu}_{objet}_{tier}", "x").parent


def pret(obj):
    """Vrai si le cache existe et date des caméras, du maillage et des masques actuels."""
    chemin = dossier_cache(obj.jeu, obj.nom, obj.tier) / "pret.json"
    if not chemin.exists():
        return False
    contenu = json.loads(chemin.read_text())
    return contenu["version"] == VERSION and contenu.get("empreinte") == commun.empreinte(obj.fichiers_geometrie())


def preparer(obj, avancement=lambda part, texte: None):
    """Calcule les cellules et les cartes des poses, si elles manquent. Environ une minute pour 16 millions de faces."""
    base = dossier_cache(obj.jeu, obj.nom, obj.tier)
    if pret(obj):
        return base
    base.mkdir(parents=True, exist_ok=True)
    (base / "pret.json").unlink(missing_ok=True)
    avancement(0.0, "lecture du maillage")
    sommets = np.asarray(obj.maillage.vertices, np.float64)
    faces = np.asarray(obj.maillage.faces)
    pixel = taille_pixel(obj, sommets)
    avancement(0.15, "découpe de la surface")
    aire = sum(float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()) / 2 for a, b, c in
               (sommets[faces[d:d + BLOC]].transpose(1, 0, 2) for d in range(0, len(faces), BLOC)))
    taille = float(np.sqrt(aire / FINESSE))
    cellule, position, normale, aires = decouper(sommets, faces, taille)
    np.save(base / "face_cellule.npy", cellule)
    avancement(0.3, "préparation des rayons")
    cadres = []
    for k in range(obj.n_poses):
        masque = obj.masque(k)
        zone = cadre(masque)
        v, u = np.nonzero(masque)
        touchees = obj.lancer(k, v, u)
        carte = np.full(masque.shape, -1, np.int32)
        ok = touchees >= 0
        v, u, touchees = v[ok], u[ok], touchees[ok]
        a, b, c = sommets[faces[touchees]].transpose(1, 0, 2)
        # Un rayon peut traverser un trou du scan et toucher le dos de la paroi opposée.
        devant = np.einsum("ij,ij->i", np.cross(b - a, c - a), obj.C[k] - a) > 0
        carte[v[devant], u[devant]] = cellule[touchees[devant]]
        np.save(base / f"pose_{k:02d}.npy", carte[zone])
        cadres.append([zone[0].start, zone[0].stop, zone[1].start, zone[1].stop])
        avancement(0.4 + 0.6 * (k + 1) / obj.n_poses, f"pose {k + 1} sur {obj.n_poses}")
    np.savez(base / "surface.npz", position=position, normale=normale, aire=aires, taille=taille, pixel=pixel,
             n_faces=len(faces), cadres=np.array(cadres))
    (base / "pret.json").write_text(json.dumps({
        "version": VERSION, "cellules": len(aires), "taille_mm": taille,
        "empreinte": commun.empreinte(obj.fichiers_geometrie())}))
    return base


def ouvrir(jeu, objet, tier="d8", avancement=lambda part, texte: None):
    obj = geometrie.charger(jeu, objet, tier)
    return Surface(obj, preparer(obj, avancement))

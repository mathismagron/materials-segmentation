"""Modèles Poly Haven des scènes réalistes s11 à s14 : lecture du glTF, subdivision, échantillonnage des textures,
étiquettes par face et nettoyage des petites îles.

Les textures d'un modèle mélangent plusieurs matières dans un même slot (métal et peinture). Les étiquettes viennent
des objets du modèle et des cartes de métal, de rugosité et de couleur, lues au centre de chaque face d'un maillage
subdivisé. Au rendu, chaque étiquette a sa métallicité constante, la couleur, la rugosité et les normales des
textures, si bien que l'aspect suit exactement les étiquettes.
"""

import json
from pathlib import Path

import numpy as np

from banc import relief

GLTF_VERS_LOCAL = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])


def dossier_modele(nom):
    from banc.commun import racine
    return racine() / "sources" / "polyhaven_modeles" / nom


def textures_du_gltf(gltf):
    """Pour chaque matériau du glTF : chemins relatifs des textures couleur, ARM (occlusion, rugosité, métal) et
    normales (OpenGL)."""
    def uri(t):
        return gltf["images"][gltf["textures"][t["index"]]["source"]]["uri"] if t else None
    sortie = {}
    for m in gltf["materials"]:
        p = m.get("pbrMetallicRoughness", {})
        sortie[m["name"]] = {"couleur": uri(p.get("baseColorTexture")), "arm": uri(p.get("metallicRoughnessTexture")),
                             "normale": uri(m.get("normalTexture")),
                             "transmission": "KHR_materials_transmission" in m.get("extensions", {})}
    return sortie


def charger(nom):
    """Pièces du modèle dans le repère local du banc (z vers le haut, mm) : nœud, slot, sommets, faces, UV et normales
    par sommet, textures du slot."""
    import trimesh
    dossier = dossier_modele(nom)
    chemin = next(dossier.glob("*.gltf"))
    textures = textures_du_gltf(json.loads(chemin.read_text(encoding="utf-8")))
    scene = trimesh.load(chemin, force="scene", process=False)
    pieces = []
    for noeud in scene.graph.nodes_geometry:
        T, nom_geo = scene.graph[noeud]
        g = scene.geometry[nom_geo]
        v = trimesh.transform_points(np.asarray(g.vertices, float), T) * 1000.0
        n = np.asarray(g.vertex_normals, float) @ T[:3, :3].T
        uv = getattr(g.visual, "uv", None)
        slot = g.visual.material.name
        pieces.append(dict(noeud=noeud, slot=slot, v=v @ GLTF_VERS_LOCAL.T, f=np.asarray(g.faces),
                           n=relief.normer(n @ GLTF_VERS_LOCAL.T),
                           uv=None if uv is None or len(uv) == 0 else np.asarray(uv, float),
                           textures=textures.get(slot, {})))
    return pieces


def souder_avec_normales(v, f, n, uv, tolerance=1e-4):
    cle = np.c_[np.round(v / tolerance), np.round(n * 200)].astype(np.int64)
    _, premier, nouveau = np.unique(cle, axis=0, return_index=True, return_inverse=True)
    nouveau = nouveau.ravel()
    return v[premier], nouveau[f], n[premier], (uv[f] if uv is not None else None)


def subdiviser_piece(piece, arete):
    """Soude les coutures d'UV, puis subdivise avec lissage de Phong jusqu'à environ `arete` mm. Renvoie
    (v, f, n, uv par coin)."""
    v, f, n, uv = souder_avec_normales(piece["v"], piece["f"], piece["n"], piece["uv"])
    if uv is None:
        uv = np.zeros((len(f), 3, 2))
    aire = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1).mean() / 2
    passes = max(0, int(round(np.log(aire / (0.433 * arete ** 2)) / np.log(4))))
    for _ in range(passes):
        v, f, n, uv = relief.subdiviser(v, f, normales=n, uv=uv)
    return v, f, n, uv


class Textures:
    """Cartes d'un modèle chargées une fois, échantillonnées au plus proche texel (u, v du glTF, v vers le haut)."""

    def __init__(self, nom):
        self.dossier = dossier_modele(nom)
        self.cache = {}

    def image(self, relatif):
        if relatif not in self.cache:
            from PIL import Image
            self.cache[relatif] = np.asarray(Image.open(self.dossier / relatif).convert("RGB"), np.float32) / 255
        return self.cache[relatif]

    def lisse(self, relatif, sigma):
        """Copie floutée d'une carte (sigma en texels, sur l'image 4k) : les décisions par zone ignorent l'usure fine."""
        cle = (relatif, sigma)
        if cle not in self.cache:
            from scipy.ndimage import gaussian_filter
            a = self.image(relatif)
            self.cache[cle] = np.stack([gaussian_filter(a[..., c], sigma, mode="wrap") for c in range(3)], -1)
        return self.cache[cle]

    def energie_normales(self, relatif, uv, rayon=9):
        """Écart local de la carte de normales (grain fin d'un gainage ou d'un cuir), moyenné sur `rayon` texels."""
        cle = (relatif, "energie", rayon)
        if cle not in self.cache:
            from scipy.ndimage import uniform_filter
            a = self.image(relatif)
            nx, ny = a[..., 0] - 0.5, a[..., 1] - 0.5
            haute = (nx - uniform_filter(nx, 5)) ** 2 + (ny - uniform_filter(ny, 5)) ** 2
            self.cache[cle] = np.sqrt(np.maximum(uniform_filter(haute, rayon), 0))
        a = self.cache[cle]
        h, w = a.shape
        x = np.clip(np.mod(uv[:, 0], 1) * w, 0, w - 1).astype(int)
        y = np.clip((1 - np.mod(uv[:, 1], 1)) * h, 0, h - 1).astype(int)
        return a[y, x]

    def lire(self, relatif, uv, sigma=0):
        a = self.lisse(relatif, sigma) if sigma else self.image(relatif)
        h, w = a.shape[:2]
        x = np.clip(np.mod(uv[:, 0], 1) * w, 0, w - 1).astype(int)
        y = np.clip((1 - np.mod(uv[:, 1], 1)) * h, 0, h - 1).astype(int)
        return a[y, x]


def echantillonner(textures, piece, uv_coin, sigma=0):
    """Métal, rugosité et couleur linéaire au centre de chaque face, sur les cartes floutées de `sigma` texels."""
    c = uv_coin.mean(1)
    t = piece["textures"]
    if not t.get("arm"):
        return np.zeros(len(c)), np.zeros(len(c)), np.ones((len(c), 3))
    arm = textures.lire(t["arm"], c, sigma)
    couleur = textures.lire(t["couleur"], c, sigma) ** 2.2 if t.get("couleur") else np.ones((len(c), 3))
    return arm[:, 2], arm[:, 1], couleur


def voisins_faces(f):
    """Paires de faces qui partagent une arête."""
    e, ef = relief.aretes(f)
    faces = np.repeat(np.arange(len(f)), 3)
    ordre = np.argsort(ef.ravel(), kind="stable")
    arete = ef.ravel()[ordre]
    face = faces[ordre]
    debut = np.r_[0, np.flatnonzero(np.diff(arete)) + 1]
    compte = np.diff(np.r_[debut, len(arete)])
    deux = debut[compte == 2]
    return np.c_[face[deux], face[deux + 1]]


def nettoyer(v, f, etiquette, aire_min, passes=5, fusionnables=None):
    """Fond les îles d'une étiquette plus petites que `aire_min` mm² dans l'étiquette voisine (usure de peinture,
    bavures de texture). Avec `fusionnables` (ensemble d'étiquettes), seules ces étiquettes sont touchées, et
    seulement entre elles. Renvoie les étiquettes et le nombre de faces changées."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    aire = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2
    paires = voisins_faces(f)
    etiquette = etiquette.copy()
    change = 0
    for _ in range(passes):
        meme = etiquette[paires[:, 0]] == etiquette[paires[:, 1]]
        p = paires[meme]
        graphe = coo_matrix((np.ones(len(p)), (p[:, 0], p[:, 1])), shape=(len(f), len(f)))
        n, ile = connected_components(graphe, directed=False)
        aire_ile = np.bincount(ile, aire, minlength=n)
        petite = aire_ile[ile] < aire_min
        if fusionnables is not None:
            petite &= np.isin(etiquette, list(fusionnables))
        if not petite.any():
            break
        bord = paires[~meme]
        nouveau = etiquette.copy()
        for a, b in ((0, 1), (1, 0)):
            s = petite[bord[:, a]]
            if fusionnables is not None:
                s &= np.isin(etiquette[bord[:, b]], list(fusionnables))
            cible = bord[s, a]
            voisine = etiquette[bord[s, b]]
            for face, lab in zip(cible, voisine):
                nouveau[face] = lab
        change += int((nouveau != etiquette).sum())
        if np.array_equal(nouveau, etiquette):
            break
        etiquette = nouveau
    return etiquette, change


def poser_modele(pieces, azimut_face=None):
    """Centre le modèle sur l'axe du plateau. `azimut_face` (radians) tourne le modèle autour de la verticale pour que
    sa face avant (+y local du glTF, vers l'observateur dans Poly Haven) regarde dans cette direction."""
    tout = np.vstack([p["v"] for p in pieces])
    centre = (tout.min(0) + tout.max(0)) / 2
    angle = 0.0 if azimut_face is None else azimut_face - np.pi / 2
    c, s = np.cos(angle), np.sin(angle)
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
    for p in pieces:
        p["v"] = (p["v"] - np.r_[centre[:2], 0]) @ R.T
        p["n"] = p["n"] @ R.T
    return pieces

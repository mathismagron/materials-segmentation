"""Objets « OBJECTS 2012 » de Bonn (apparence mesurée en BTF compressée) rendus sous une lampe à la fois, au format `objet.json`.

    python -m labo.reel.btf2012 Shoe <source> <sortie> --vues 24 --lampes 30 --largeur 1100 --dev cuda

Fichier `.btf` (DFMF, d'après l'en-tête C++ `btf.hh` du paquet `btf-extractor` et lecture des fichiers) : `!DFMF08FCR`, en-tête de taille annoncée,
151 directions (theta, phi) où chaque vue répète les 151 lumières, taille des textures, puis par canal `U` [151 x 151, k] et `V` [H x W, k]
en half, rangés par lignes. La ligne `vue * 151 + lumière` de `U` fois la ligne `y * W + x` de `V` donne C1 = ln(Y + 1e-5), C2 = U / (Y + 1e-5),
C3 = V / (Y + 1e-5) (README de la base).

Mesuré sur `Shoe` :
- la valeur est BRDF x cos(lumière) : réciproque à 5 % une fois divisée par ce cosinus. `pi * valeur / cos` du papier blanc vaut 0,8 à 0,96 ;
- la ligne de la texture est `v * H` (pas `1 - v`) ;
- repère tangent : voir `REPERE`.
"""

import argparse
import json
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import Delaunay

from affinite_contexte.lecture import Rayons

EPS = 1e-5
DISTANCE_REFERENCE = 650.0
DIAMETRE_DOME = 850.0
# (rotation en degrés, sens) du repère de la BTF par rapport à (t, n x t), avec t la direction des u croissants.
# Mesuré : les pentes ajustées par texel ne sont intégrables que si x suit les u à 180 degrés près et y = n x x, que les UV soient en miroir
# (`Shoe`) ou non (`Moulage`). Le signe vient de l'ombrage d'une sangle en relief et concorde avec un excès de lumière venue d'en bas sur les
# flancs de `Shoe`. Il n'est vérifié que sur `Shoe`. Un indice de courbure, faible, disait l'inverse.
REPERE = (0.0, 1)


@dataclass
class BTF:
    U: list                  # 3 tableaux [D * D, k] float32, ligne `vue * D + lumière`
    V: list                  # 3 tableaux [H * W, k] half
    directions: np.ndarray   # [D, 3] dans le repère tangent
    largeur: int
    hauteur: int


def lire_btf(chemin):
    """Facteurs et directions. `V` reste projeté depuis le disque, le tableau complet n'est jamais développé."""
    def entiers(f, n):
        return struct.unpack(f"<{n}I", f.read(4 * n))

    with open(chemin, "rb") as f:
        if f.read(10) != b"!DFMF08FCR":
            raise ValueError(f"pas un BTF DFMF à rotations : {chemin}")
        f.seek(entiers(f, 1)[0] - 4, 1)  # la taille annoncée compte son propre champ
        n_vues = entiers(f, 1)[0]
        angles = None
        for _ in range(n_vues):
            f.seek(8, 1)
            lu = np.frombuffer(f.read(8 * entiers(f, 1)[0]), "<f4").reshape(-1, 2)
            angles = lu if angles is None else angles
            assert len(lu) == n_vues and np.array_equal(lu, angles), "vues et lumières différentes"
        largeur, hauteur, rotations = entiers(f, 3)
        f.seek(36 * rotations, 1)
        _, modele = entiers(f, 2)
        assert modele == 11, f"modèle de couleur inconnu : {modele}"
        f.seek(48, 1)  # moyenne et matrice de couleur, neutres ici
        U, V = [], []
        for _ in range(3):
            octets = f.read(1)[0]
            k, lignes, colonnes = entiers(f, 3)
            assert lignes == n_vues**2 and colonnes == largeur * hauteur
            type_ = {2: "<f2", 4: "<f4"}[octets]
            f.seek(k * octets, 1)  # valeurs singulières, déjà comprises dans `V`
            U.append(np.fromfile(f, type_, lignes * k).reshape(lignes, k).astype(np.float32))
            V.append(np.memmap(chemin, type_, "r", f.tell(), (colonnes, k)))
            f.seek(colonnes * k * octets, 1)
    theta, phi = angles[:, 0].astype(float), angles[:, 1].astype(float)
    directions = np.stack([np.sin(theta) * np.cos(phi), np.sin(theta) * np.sin(phi), np.cos(theta)], 1)
    return BTF(U, V, directions, largeur, hauteur)


class Directions:
    """Interpolation barycentrique sur le disque (x, y) des directions de l'hémisphère."""

    def __init__(self, directions):
        self.d = directions
        self.triangles = Delaunay(directions[:, :2])
        rayons = np.linalg.norm(directions[:, :2], axis=1)
        bord = np.sum(rayons > rayons.max() - 1e-3)
        self.rayon_max = rayons.max() * np.cos(np.pi / bord) - 1e-6  # cercle inscrit dans le bord

    def __call__(self, locales):
        """Indices [N, 3] et poids [N, 3]. Au-delà de la dernière couronne (75 degrés), la direction est ramenée au bord."""
        xy = locales[:, :2].copy()
        r = np.linalg.norm(xy, axis=1)
        dehors = (r > self.rayon_max) | (locales[:, 2] <= 0)
        xy[dehors] *= (self.rayon_max / np.maximum(r[dehors], 1e-9))[:, None]
        s = self.triangles.find_simplex(xy)
        assert (s >= 0).all()
        T = self.triangles.transform[s]
        b = np.einsum("nij,nj->ni", T[:, :2], xy - T[:, 2])
        return self.triangles.simplices[s], np.concatenate([b, 1 - b.sum(1, keepdims=True)], 1)


class Evaluateur:
    """Valeur de la BTF, en numpy (`cpu`) ou en torch (`cuda`)."""

    def __init__(self, btf, dev="cpu"):
        self.btf, self.dev = btf, dev
        self.dirs = Directions(btf.directions)
        self.D = len(btf.directions)
        if dev == "cpu":
            self.U, self.V, self.exp = btf.U, btf.V, np.exp
            self._t = lambda a: a
        else:
            import torch

            self._t = lambda a: torch.as_tensor(np.ascontiguousarray(a), device=dev)
            self.U = [self._t(u) for u in btf.U]
            self.V = [self._t(np.array(v)) for v in btf.V]
            self.exp = torch.exp
        # texels hors des morceaux de la texture : tous la même ligne de remplissage
        echantillon = np.asarray(btf.V[0][:: max(1, len(btf.V[0]) // 4000)], np.float32)
        lignes, compte = np.unique(echantillon, axis=0, return_counts=True)
        fond = lignes[compte.argmax()] if compte.max() > 0.02 * len(echantillon) else None
        plein = np.ones(len(btf.V[0]), bool)
        if fond is not None:
            for i in range(0, len(plein), 1 << 17):
                plein[i:i + (1 << 17)] = (np.asarray(btf.V[0][i:i + (1 << 17)], np.float32) != fond).any(1)
        self.plein = plein

    def texels(self, uv):
        """Facteurs de chaque point, interpolés bilinéairement entre les texels pleins voisins."""
        w, h = self.btf.largeur, self.btf.hauteur
        x, y = uv[:, 0] * w - 0.5, uv[:, 1] * h - 0.5
        x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
        fx, fy = x - x0, y - y0
        indices, poids = [], []
        for dy, py in ((0, 1 - fy), (1, fy)):
            for dx, px in ((0, 1 - fx), (1, fx)):
                indices.append(np.clip(y0 + dy, 0, h - 1) * w + np.clip(x0 + dx, 0, w - 1))
                poids.append(px * py)
        indices, poids = np.stack(indices, 1), np.stack(poids, 1)
        poids = poids * np.where(self.plein[indices], 1.0, 1e-6)
        poids /= np.maximum(poids.sum(1, keepdims=True), 1e-12)
        p, i = self._t(poids.astype(np.float32)), self._t(indices)
        sortie = []
        for V in self.V:
            somme = 0
            for j in range(4):
                lu = V[i[:, j]]
                lu = lu.astype(np.float32) if self.dev == "cpu" else lu.float()
                somme = somme + p[:, j:j + 1] * lu
            sortie.append(somme)
        return sortie

    def brdf(self, texels, vues, lumieres):
        """BRDF [N, 3] en RVB, pour des directions [N, 3] unitaires dans le repère tangent."""
        iv, pv = self.dirs(vues)
        il, pl = self.dirs(lumieres)
        total = 0
        for a in range(3):
            for b in range(3):
                ligne = self._t(iv[:, a] * self.D + il[:, b])
                poids = self._t((pv[:, a] * pl[:, b] / self.btf.directions[il[:, b], 2]).astype(np.float32))
                c1, c2, c3 = ((U[ligne] * t).sum(1) for U, t in zip(self.U, texels))
                e = self.exp(c1)
                y, u, v = e - EPS, c2 * e, c3 * e
                rvb = (y + 1.13983 * v, y - 0.39465 * u - 0.5806 * v, y + 2.03211 * u)
                total = total + self._empiler([(c * (c > 0)) * poids for c in rvb])
        return total if self.dev == "cpu" else total.cpu().numpy()

    def _empiler(self, colonnes):
        if self.dev == "cpu":
            return np.stack(colonnes, 1)
        import torch

        return torch.stack(colonnes, 1)


class RayonsNumpy(Rayons):
    """Repli sans Embree (processeur ARM) : arbre de boîtes parcouru par paquets de rayons. Lent, pour les essais."""

    FEUILLE = 24

    def __init__(self, sommets, faces):
        self.sommets, self.faces = sommets, faces
        T = sommets[faces].astype(np.float64)
        centres = T.mean(1)
        self.A, self.E1, self.E2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]

        def construire(ids):
            boite = T[ids].reshape(-1, 3)
            noeud = [boite.min(0) - 1e-4, boite.max(0) + 1e-4, ids, None]
            if len(ids) > self.FEUILLE:
                axe = np.ptp(centres[ids], 0).argmax()
                ids = ids[np.argsort(centres[ids, axe])]
                noeud[3] = (construire(ids[: len(ids) // 2]), construire(ids[len(ids) // 2:]))
            return noeud

        self.racine = construire(np.arange(len(faces)))

    def _parcourir(self, o, d, loin, premier_venu):
        face = np.full(len(o), -1)
        inverse = 1.0 / np.where(np.abs(d) < 1e-12, 1e-12, d)

        def visiter(noeud, r):
            lo, hi, ids, enfants = noeud
            t1, t2 = (lo - o[r]) * inverse[r], (hi - o[r]) * inverse[r]
            entree = np.minimum(t1, t2).max(1)
            r = r[(np.maximum(t1, t2).min(1) >= np.maximum(entree, 0)) & (entree < loin[r])]
            if premier_venu:
                r = r[face[r] < 0]
            if not len(r):
                return
            if enfants:
                for e in enfants:
                    visiter(e, r)
                return
            E1, E2, dr = self.E1[ids], self.E2[ids], d[r][:, None]
            p = np.cross(dr, E2[None])
            det = (p * E1).sum(-1)
            inv = 1.0 / np.where(np.abs(det) < 1e-12, np.inf, det)
            s = o[r][:, None] - self.A[ids][None]
            u = (s * p).sum(-1) * inv
            q = np.cross(s, E1[None])
            v = (q * dr).sum(-1) * inv
            t = (q * E2[None]).sum(-1) * inv
            t = np.where((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-6), t, np.inf)
            j = t.argmin(1)
            t = t[np.arange(len(r)), j]
            mieux = t < loin[r]
            loin[r[mieux]], face[r[mieux]] = t[mieux], ids[j[mieux]]

        for i in range(0, len(o), 4096):
            visiter(self.racine, np.arange(i, min(i + 4096, len(o))))
        return face, loin

    def premier(self, origines, directions):
        face, t = self._parcourir(np.asarray(origines, float), np.asarray(directions, float), np.full(len(origines), np.inf), False)
        return face, t

    def occulte(self, origines, directions, distances):
        return self._parcourir(np.asarray(origines, float), np.asarray(directions, float), np.array(distances, float), True)[0] >= 0


def lanceur(sommets, faces):
    try:
        import embreex  # noqa: F401
    except ImportError:
        return RayonsNumpy(sommets, faces)
    return Rayons(sommets, faces)


def _unitaire(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-20)


class Maillage:
    """Maillage OBJ avec UV et normales, et la direction des u croissants par sommet de texture."""

    def __init__(self, sommets, uv, normales, faces, faces_uv, faces_n):
        self.sommets, self.uv, self.normales = sommets, uv, normales
        self.faces, self.faces_uv, self.faces_n = faces, faces_uv, faces_n
        e = sommets[faces[:, 1:]] - sommets[faces[:, :1]]
        d = uv[faces_uv[:, 1:]] - uv[faces_uv[:, :1]]
        signe = np.sign(d[:, 0, 0] * d[:, 1, 1] - d[:, 0, 1] * d[:, 1, 0])
        tu = _unitaire((e[:, 0] * d[:, 1, 1:] - e[:, 1] * d[:, 0, 1:]) * signe[:, None])
        aire = np.linalg.norm(np.cross(e[:, 0], e[:, 1]), axis=1)
        self.tangentes = np.zeros((len(uv), 3))
        for j in range(3):
            np.add.at(self.tangentes, faces_uv[:, j], tu * aire[:, None])
        self.rayons = lanceur(sommets.astype(np.float32), faces.astype(np.int32))

    def points(self, faces, b1, b2, repere=REPERE):
        """Point, UV et repère [N, 3, 3] (lignes x, y, n de la BTF) aux coordonnées barycentriques données."""
        b = np.stack([1 - b1 - b2, b1, b2], 1)[:, :, None]
        P = (self.sommets[self.faces[faces]] * b).sum(1)
        uv = (self.uv[self.faces_uv[faces]] * b).sum(1)
        n = _unitaire((self.normales[self.faces_n[faces]] * b).sum(1))
        t = (self.tangentes[self.faces_uv[faces]] * b).sum(1)
        t = _unitaire(t - n * (t * n).sum(1, keepdims=True))
        s = np.cross(n, t)
        c, si = np.cos(np.radians(repere[0])), np.sin(np.radians(repere[0]))
        return P, uv, np.stack([c * t + si * s, repere[1] * (c * s - si * t), n], 1)

    def toucher(self, origine, directions):
        """Rayons partis d'un même point : masque des touchés, faces et coordonnées barycentriques."""
        o = np.broadcast_to(origine, directions.shape)
        face, _ = self.rayons.premier(o, directions)
        touche = face >= 0
        face, d = face[touche], directions[touche]
        A = self.sommets[self.faces[face, 0]]
        E1, E2 = self.sommets[self.faces[face, 1]] - A, self.sommets[self.faces[face, 2]] - A
        p = np.cross(d, E2)
        inv = 1.0 / (p * E1).sum(1)
        s = origine - A
        b1 = np.clip((s * p).sum(1) * inv, 0, 1)
        b2 = np.clip((np.cross(s, E1) * d).sum(1) * inv, 0, 1 - b1)
        return touche, face, b1, b2


def lire_obj(chemin):
    v, vt, vn, f = [], [], [], []
    with open(chemin) as fichier:
        for ligne in fichier:
            mots = ligne.split()
            if not mots:
                continue
            if mots[0] in ("v", "vt", "vn"):
                {"v": v, "vt": vt, "vn": vn}[mots[0]].append(mots[1:4 if mots[0] != "vt" else 3])
            elif mots[0] == "f":
                f.append([x.split("/") for x in mots[1:4]])
    f = np.array(f, np.int64) - 1
    return Maillage(np.array(v, float), np.array(vt, float), _unitaire(np.array(vn, float)), f[..., 0], f[..., 1], f[..., 2])


def cameras(maillage, n, largeur, distance, remplissage):
    """`n` poses (K, R, C) réparties en azimut, entre 10 et 70 degrés d'élévation, z vers le haut."""
    hauteur = round(largeur * 2 / 3)
    utiles = maillage.sommets[np.unique(maillage.faces)]
    centre = (utiles.min(0) + utiles.max(0)) / 2
    bas, haut = np.sin(np.radians([10, 70]))
    poses = []
    for k in range(n):
        el = np.arcsin(bas + (haut - bas) * ((k * 0.754877666) % 1.0 if n > 1 else 0.5))
        az = 2 * np.pi * k / n
        vers = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
        C, z = centre + distance * vers, -vers
        x = _unitaire(np.cross(z, [0, 0, 1.0]))
        R = np.stack([x, np.cross(z, x), z], 1)
        # le point principal centre la silhouette, la focale lui fait remplir la part demandée de la largeur ou de la hauteur
        c = (utiles - C) @ R
        p = c[:, :2] / c[:, 2:]
        f = remplissage * (np.array([largeur, hauteur]) / np.ptp(p, axis=0)).min()
        cx, cy = (np.array([largeur, hauteur]) - 1) / 2 - f * (p.max(0) + p.min(0)) / 2
        K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1]])
        poses.append((K, R, C))
    return poses, (hauteur, largeur)


def dome(n, distance):
    """`n` lampes dans le repère de la caméra, sur une calotte de 85 cm d'ouverture centrée sur l'objet (spirale dorée)."""
    r = np.sqrt(np.linspace(0.04, 1.0, n)) * min(DIAMETRE_DOME / 2, 0.95 * distance)
    a = np.arange(n) * np.pi * (3 - np.sqrt(5))
    return np.stack([r * np.cos(a), r * np.sin(a), distance - np.sqrt(distance**2 - r**2)], 1)


def rendre(maillage, evaluateur, camera, taille, lampes):
    """Images [h, w, 3] float32 d'une pose sous chaque lampe (repère du maillage, mm), et le masque de l'objet.

    1 est ce que renvoie un diffuseur blanc à 650 mm, face à la lampe : `pi * BRDF * cos * (650 / d)^2`.
    """
    K, R, C = camera
    h, w = taille
    y, x = np.mgrid[:h, :w]
    d = _unitaire(np.stack([x.ravel(), y.ravel(), np.ones(h * w)], 1) @ np.linalg.inv(K).T @ R.T)
    touche, faces, b1, b2 = maillage.toucher(C, d)
    P, uv, base = maillage.points(faces, b1, b2)
    vue = np.einsum("nij,nj->ni", base, _unitaire(C - P))
    texels = evaluateur.texels(uv)
    # la normale géométrique, tournée vers la caméra, décolle les points de départ des rayons d'ombre
    ng = maillage.rayons.normales(faces)
    ng *= np.where((ng * (C - P)).sum(1, keepdims=True) < 0, -1.0, 1.0)
    depart = P + 0.2 * ng
    masque = touche.reshape(h, w)

    def images():
        for lampe in lampes:
            vers = lampe - P
            r = np.linalg.norm(vers, axis=1)
            vers = vers / r[:, None]
            cos = (vers * base[:, 2]).sum(1)
            eclaire = (cos > 0) & ((vers * ng).sum(1) > 0)
            i = np.flatnonzero(eclaire)
            eclaire[i] = ~maillage.rayons.occulte(depart[i], vers[i], r[i])
            local = np.einsum("nij,nj->ni", base, vers)
            f = evaluateur.brdf(texels, vue, local)
            image = np.zeros((h * w, 3), np.float32)
            image[touche] = np.pi * f * (cos * eclaire * (DISTANCE_REFERENCE / r) ** 2)[:, None]
            yield image.reshape(h, w, 3)

    return images(), masque


def ecrire_ply(chemin, sommets, faces):
    f = np.empty(len(faces), [("n", "u1"), ("i", "<i4", (3,))])
    f["n"], f["i"] = 3, faces
    entete = (f"ply\nformat binary_little_endian 1.0\nelement vertex {len(sommets)}\nproperty float x\nproperty float y\nproperty float z\n"
              f"element face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n")
    with open(chemin, "wb") as sortie:
        sortie.write(entete.encode() + sommets.astype("<f4").tobytes() + f.tobytes())


def ecrire_exr(chemin, image):
    import OpenEXR

    entete = {"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage}
    OpenEXR.File(entete, {"RGB": np.ascontiguousarray(np.minimum(image, 6e4).astype(np.float16))}).write(str(chemin))


def planche(maillage, evaluateur, poses, taille, chemin, titre):
    """6 vues sous une lampe près de la caméra (en haut), les mêmes sous une lampe rasante, à gauche (en bas)."""
    choisies = [poses[i] for i in np.linspace(0, len(poses) - 1, min(6, len(poses))).astype(int)]
    lignes = [[], []]
    for K, R, C in choisies:
        distance = np.linalg.norm(C - (maillage.sommets.min(0) + maillage.sommets.max(0)) / 2)
        a = np.radians(75)
        lampes = C + np.array([[40.0, -40.0, 0.0], [-distance * np.sin(a), 0.0, distance * (1 - np.cos(a))]]) @ R.T
        images, _ = rendre(maillage, evaluateur, (K, R, C), taille, lampes)
        for ligne, image in zip(lignes, images):
            ligne.append(image)
    blanc = np.percentile(np.concatenate([i[i.sum(-1) > 0] for i in lignes[0]]), 99)
    rangs = [np.concatenate(ligne[j:j + 3], 1) for ligne in lignes for j in (0, 3) if ligne[j:j + 3]]
    largeur = max(r.shape[1] for r in rangs)
    toile = np.concatenate([np.pad(r, ((0, 0), (0, largeur - r.shape[1]), (0, 0))) for r in rangs])
    image = Image.fromarray((np.clip(toile / blanc, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))
    milieu = image.height // 2
    crayon = ImageDraw.Draw(image)
    crayon.line([(0, milieu), (image.width, milieu)], fill=(255, 255, 0))
    crayon.text((4, 4), f"{titre} : lampe de face", fill=(255, 255, 0))
    crayon.text((4, milieu + 4), "lampe rasante, a gauche", fill=(255, 255, 0))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    image.save(chemin, quality=92)


def trouver(source, objet, suffixe):
    """Le fichier `<objet><suffixe>` sous `source`, extrait de `<objet><suffixe>.zip` au besoin."""
    def chercher():
        return next((p for p in sorted(source.rglob("*")) if p.name.lower() == (objet + suffixe).lower()), None)

    trouve = chercher()
    if trouve is None:
        with zipfile.ZipFile(source / f"{objet}{suffixe}.zip") as z:
            z.extractall(source / f"{objet}_{suffixe[1:]}")
        trouve = chercher()
    return trouve


def main(arguments=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("objet")
    a.add_argument("source", type=Path)
    a.add_argument("sortie", type=Path)
    a.add_argument("--vues", type=int, default=24)
    a.add_argument("--lampes", type=int, default=30)
    a.add_argument("--largeur", type=int, default=1100)
    a.add_argument("--distance", type=float, default=600.0, help="de la caméra au centre de l'objet, en mm")
    a.add_argument("--remplissage", type=float, default=0.85)
    a.add_argument("--dev", choices=("cuda", "cpu"), default="cpu")
    a.add_argument("--planche", type=Path, default=Path.home() / "matseg/e095/btf")
    a.add_argument("--planche-seule", action="store_true")
    o = a.parse_args(arguments)
    maillage = lire_obj(trouver(o.source, o.objet, ".obj"))
    evaluateur = Evaluateur(lire_btf(trouver(o.source, o.objet, ".btf")), o.dev)
    poses, taille = cameras(maillage, o.vues, o.largeur, o.distance, o.remplissage)
    planche(maillage, evaluateur, poses, taille, o.planche / f"{o.objet}.jpg", o.objet)
    if o.planche_seule:
        return
    (o.sortie / "images").mkdir(parents=True, exist_ok=True)
    (o.sortie / "masques").mkdir(exist_ok=True)
    ecrire_ply(o.sortie / "maillage.ply", maillage.sommets, maillage.faces)
    relatives = dome(o.lampes, o.distance)
    contenu = []
    for k, (K, R, C) in enumerate(poses):
        lampes = C + relatives @ R.T
        images, masque = rendre(maillage, evaluateur, (K, R, C), taille, lampes)
        dossier = o.sortie / "images" / f"vue_{k:03d}"
        dossier.mkdir(exist_ok=True)
        noms = []
        for j, image in enumerate(images):
            noms.append(f"images/vue_{k:03d}/lampe_{j:02d}.exr")
            ecrire_exr(o.sortie / noms[-1], image)
        Image.fromarray(masque.astype(np.uint8) * 255).save(o.sortie / f"masques/vue_{k:03d}.png")
        contenu.append({"K": K.tolist(), "R": R.tolist(), "C": C.tolist(), "images": noms,
                        "masque": f"masques/vue_{k:03d}.png", "lumieres": lampes.tolist()})
        print(f"vue {k + 1}/{len(poses)}", flush=True)
    (o.sortie / "objet.json").write_text(json.dumps({
        "source": f"https://cg.cs.uni-bonn.de/btf/OBJECTS2012/{o.objet}", "licence": "recherche et enseignement, citer la base",
        "unite": "mm", "gamma": 1.0, "distance_reference": DISTANCE_REFERENCE, "maillage": "maillage.ply", "poses": contenu}))


if __name__ == "__main__":
    main()

"""Objets de la base « OBJECTS 2011 » de l'université de Bonn, au format `objet.json` (`geometrie.ObjetLibre`).

    python -m donnees.bonn2011 Buddha --vues 15 --flashs 28 --plan      ce qui serait téléchargé, sans rien prendre
    python -m donnees.bonn2011 Buddha --vues 15 --flashs 28

Source : https://cg.cs.uni-bonn.de/btf/OBJECTS2011/README.txt. Un dôme de 151 appareils photo, dont chaque flash sert de
lampe. Les photos HDR sont linéaires et déjà ramenées à la même échelle : 1 est ce que renvoie un diffuseur blanc parfait
à 65 cm du flash, face à lui. L'archive d'un objet pèse 144 à 350 Go, mais chaque photo se lit à part dans le ZIP.

Chaque photo est réduite de moitié et recadrée sur l'objet avant d'être écrite. La photo d'origine n'est pas gardée.
L'objet n'a pas de masque : on prend la silhouette du maillage. Les longueurs passent des centimètres aux millimètres.

Licence : usage, modification et redistribution libres pour la recherche et l'enseignement. Citer C. Schwartz, M. Weinmann,
R. Ruiters et R. Klein, « Integrated High-Quality Acquisition of Geometry and Appearance for Cultural Heritage », VAST 2011.
"""

import argparse
import io
import json
import re
import struct
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from . import commun

SERVEUR = "https://cg.cs.uni-bonn.de/btf/OBJECTS2011"
ENTETES = {"User-Agent": "matseg-donnees/0.1"}
JEU = "bonn2011"
NOM_PHOTO = re.compile(r"cl(\d+)_cv(\d+)_pl[\d.]+_pv[\d.]+_tl[\d.]+_tv[\d.]+\.exr$")
# Flash dans le repère de son appareil, en cm : milieu de la fenêtre donnée par le README, profondeur estimée par les auteurs.
FLASH = np.array([(0.946 + 3.15) / 2, (3.64 + 3.19) / 2, 2.5])
# Appareils mal calibrés ou mal alignés, d'après le fichier de l'objet. Un appareil mal calibré l'est aussi comme flash.
A_ECARTER = {"Buddha": {"vues": {4, 9, 15, 27, 28, 45, 69, 86, 90, 108, 109, 110, 131, 147},
                        "flashs": {4, 9, 27, 45, 69, 90, 108, 109, 131, 136, 147}}}
DISTANCE_REFERENCE = 650.0  # mm, distance où un diffuseur blanc face au flash vaut 1
REDUCTION = 2
MARGE = 24


def _lire(url, debut=None, taille=None):
    entetes = dict(ENTETES) if debut is None else {**ENTETES, "Range": f"bytes={debut}-{debut + taille - 1}"}
    for essai in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=entetes), timeout=120) as reponse:
                octets = reponse.read()
            if debut is None or len(octets) == taille:
                return octets
            raise OSError(f"{len(octets)} octets reçus, {taille} attendus")
        except OSError as erreur:
            derniere = erreur
            time.sleep(2 * (essai + 1))
    raise derniere


def sommaire(octets_fin, lire):
    """Contenu d'un ZIP64 distant : {nom: (position, taille compressée, méthode)}. `lire(debut, taille)` rend des octets."""
    i = octets_fin.rfind(b"PK\x06\x07")
    fin = lire(struct.unpack("<Q", octets_fin[i + 8:i + 16])[0], 56)
    _, taille, debut = struct.unpack("<QQQ", fin[32:56])
    table, p, contenu = lire(debut, taille), 0, {}
    while table[p:p + 4] == b"PK\x01\x02":
        methode, = struct.unpack("<H", table[p + 10:p + 12])
        compresse, clair = struct.unpack("<II", table[p + 20:p + 28])
        n, x, c = struct.unpack("<HHH", table[p + 28:p + 34])
        position, = struct.unpack("<I", table[p + 42:p + 46])
        nom, extra, q = table[p + 46:p + 46 + n].decode(), table[p + 46 + n:p + 46 + n + x], 0
        while q + 4 <= len(extra):
            genre, longueur = struct.unpack("<HH", extra[q:q + 4])
            if genre == 1:  # valeurs sur 64 bits, seulement pour les champs saturés, dans cet ordre
                valeurs = list(struct.unpack(f"<{longueur // 8}Q", extra[q + 4:q + 4 + longueur // 8 * 8]))
                if clair == 0xFFFFFFFF:
                    valeurs.pop(0)
                if compresse == 0xFFFFFFFF:
                    compresse = valeurs.pop(0)
                if position == 0xFFFFFFFF:
                    position = valeurs.pop(0)
            q += 4 + longueur
        contenu[nom] = (position, compresse, methode)
        p += 46 + n + x + c
    return contenu


def extraire(lire, position, compresse, methode):
    n, x = struct.unpack("<HH", lire(position + 26, 4))
    octets = lire(position + 30 + n + x, compresse)
    return zlib.decompress(octets, -15) if methode == 8 else octets


def rodrigues(r):
    angle = np.linalg.norm(r)
    if angle < 1e-12:
        return np.eye(3)
    x, y, z = np.asarray(r) / angle
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * K + (1 - np.cos(angle)) * K @ K


def cameras(xml):
    """{numéro: K (3 x 3, photo entière), R (caméra vers maillage), C (mm), flash (mm)} au zoom de la prise de vue."""
    racine = ET.fromstring(xml)
    zoom, sortie = racine.get("zoom"), {}
    for config in racine.iter("camconfig"):
        bloc = next((z for z in config.iter("zoom") if z.get("zoom") == zoom), None)
        if bloc is None:
            continue
        v = [float(x) for x in bloc.text.split("OpenCV")[1].split()]
        K, t, r = np.array(v[:9]).reshape(3, 3), np.array(v[13:16]), np.array(v[16:19])
        R = rodrigues(r).T
        sortie[int(config.get("camera"))] = {"K": K, "R": R, "C": -R @ t * 10, "flash": R @ (FLASH - t) * 10}
    return sortie


def maillage(octets):
    """Maillage OBJ en cm, rendu en mm, sans ses coordonnées de texture."""
    import trimesh

    sommets, faces = [], []
    for ligne in io.TextIOWrapper(io.BytesIO(octets), encoding="latin-1"):
        if ligne.startswith("v "):
            sommets.append(ligne.split()[1:4])
        elif ligne.startswith("f "):
            faces.append([m.split("/")[0] for m in ligne.split()[1:4]])
    return trimesh.Trimesh(np.array(sommets, float) * 10, np.array(faces, np.int64) - 1, process=False)


def choisir_vues(mesh, cams, n, points=6000):
    """Vues qui, ensemble, montrent le mieux toute la surface. Un point compte surtout la première fois qu'il est vu de face."""
    import trimesh
    from trimesh.ray.ray_pyembree import RayMeshIntersector

    P, face = trimesh.sample.sample_surface(mesh, points, seed=0)
    N, rayons = mesh.face_normals[face], RayMeshIntersector(mesh)
    vus = {}
    for k, cam in cams.items():
        d = cam["C"] - P
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        cos = np.einsum("ij,ij->i", d, N)
        cos[(cos <= 0.15) | rayons.intersects_any(P + 0.05 * N + 0.05 * d, d)] = 0
        vus[k] = cos
    choix, premier, second = [], np.zeros(points), np.zeros(points)
    for _ in range(min(n, len(vus))):
        def gain(k, premier=premier, second=second):
            c = vus[k]
            return np.maximum(c - premier, 0).sum() + 0.5 * np.maximum(np.minimum(c, premier) - second, 0).sum()

        k = max((k for k in vus if k not in choix), key=gain)
        choix.append(k)
        c = vus[k]
        premier, second = np.maximum(premier, c), np.maximum(second, np.minimum(premier, c))
    return choix, float((premier > 0).mean())


def choisir_flashs(vue, cams, permis, centre, n, angle_max=80.0):
    """`n` flashs bien répartis autour de l'axe de la vue, du plus proche au plus écarté."""
    vers = {k: (cams[k]["flash"] - centre) / np.linalg.norm(cams[k]["flash"] - centre) for k in permis}
    axe = (vue["C"] - centre) / np.linalg.norm(vue["C"] - centre)
    ecart = {k: float(np.degrees(np.arccos(np.clip(v @ axe, -1, 1)))) for k, v in vers.items()}
    candidats = [k for k in permis if ecart[k] <= angle_max]
    choix = [min(candidats, key=ecart.get)]
    while len(choix) < n:
        reste = [k for k in candidats if k not in choix]
        choix.append(max(reste, key=lambda k: min(1 - vers[k] @ vers[c] for c in choix)))
    return sorted(choix, key=ecart.get)


def reduire(image, facteur=REDUCTION):
    h, w = (x // facteur * facteur for x in image.shape[:2])
    return image[:h, :w].reshape(h // facteur, facteur, w // facteur, facteur, -1).mean((1, 3), dtype=np.float32)


def decrire(mesh, cam, forme=(3000, 4000)):
    """Silhouette du maillage dans la photo réduite, cadre à garder (lignes, colonnes) et K de la photo recadrée."""
    from trimesh.ray.ray_pyembree import RayMeshIntersector

    K = cam["K"].copy()
    K[:2] /= REDUCTION
    K[:2, 2] -= 0.5 - 0.5 / REDUCTION  # le centre du premier pixel réduit est à (facteur - 1) / 2 pixels d'origine
    pc = (np.asarray(mesh.vertices) - cam["C"]) @ cam["R"]
    u, v = (pc[:, i] / pc[:, 2] * K[i, i] + K[i, 2] for i in (0, 1))
    h, w = forme[0] // REDUCTION, forme[1] // REDUCTION
    v0, v1 = max(int(v.min()) - MARGE, 0), min(int(v.max()) + MARGE + 1, h)
    u0, u1 = max(int(u.min()) - MARGE, 0), min(int(u.max()) + MARGE + 1, w)
    K[0, 2] -= u0
    K[1, 2] -= v0
    vv, uu = np.mgrid[:v1 - v0, :u1 - u0]
    d = np.stack([(uu.ravel() - K[0, 2]) / K[0, 0], (vv.ravel() - K[1, 2]) / K[1, 1], np.ones(vv.size)], 1) @ cam["R"].T
    touche = RayMeshIntersector(mesh).intersects_any(np.broadcast_to(cam["C"], d.shape), d)
    return touche.reshape(vv.shape), (slice(v0, v1), slice(u0, u1)), K


def ecrire_exr(chemin, image):
    import OpenEXR

    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_suffix(".tmp.exr")
    entete = {"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage}
    OpenEXR.File(entete, {"RGB": np.ascontiguousarray(image.astype(np.float16))}).write(str(provisoire))
    provisoire.replace(chemin)


def lire_photo(octets, dossier, nom):
    """Photo d'origine, linéaire. OpenEXR ne lit que des fichiers : on passe par un fichier effacé aussitôt."""
    import OpenEXR

    chemin = dossier / nom
    chemin.write_bytes(octets)
    try:
        canaux = OpenEXR.File(str(chemin)).channels()
        return canaux["RGB"].pixels if "RGB" in canaux else np.stack([canaux[c].pixels for c in "RGB"], -1)
    finally:
        chemin.unlink()


def preparer(objet, n_vues=15, n_flashs=28, plan=False, fils=4):
    base = commun.racine() / JEU / objet.lower()
    base.mkdir(parents=True, exist_ok=True)
    adresse = f"{SERVEUR}/{objet}"
    archive = f"{adresse}/hdr/hdr-appearance.zip"

    def lire(debut, taille):
        return _lire(archive, debut, taille)

    for nom in (f"{objet}.xml.zip", f"{objet}.obj.zip", f"{objet}.txt"):
        if not (base / "source" / nom).exists():
            (base / "source").mkdir(exist_ok=True)
            commun.remplacer(base / "source" / nom, lambda f, nom=nom: f.write(_lire(f"{adresse}/{nom}")))
    index = base / "source" / "photos.json"
    if not index.exists():
        with urllib.request.urlopen(urllib.request.Request(archive, method="HEAD", headers=ENTETES), timeout=60) as r:
            total = int(r.headers["Content-Length"])
        contenu = sommaire(lire(total - 70_000, 70_000), lire)
        index.write_text(json.dumps({f"{m[2]}_{m[1]}": contenu[nom] for nom in contenu if (m := NOM_PHOTO.search(nom))}))
    photos = {tuple(map(int, cle.split("_"))): v for cle, v in json.loads(index.read_text()).items()}

    def dans_zip(nom):
        with zipfile.ZipFile(base / "source" / nom) as z:
            return z.read(z.namelist()[0])

    cams, mesh = cameras(dans_zip(f"{objet}.xml.zip")), maillage(dans_zip(f"{objet}.obj.zip"))
    ecartes = A_ECARTER.get(objet, {"vues": set(), "flashs": set()})
    bonnes = {k: c for k, c in cams.items() if k not in ecartes["vues"] and any(v == k for v, _ in photos)}
    vues, couverture = choisir_vues(mesh, bonnes, n_vues)
    centre = mesh.bounds.mean(0)
    choix = {k: choisir_flashs(cams[k], cams, [f for f in cams if f not in ecartes["flashs"] and (k, f) in photos],
                               centre, n_flashs) for k in vues}
    octets = sum(photos[k, f][1] for k in vues for f in choix[k])
    print(f"{objet} : {len(vues)} vues, {n_flashs} flashs par vue, {octets / 1e9:.1f} Go à télécharger, "
          f"{couverture:.1%} de la surface vue", flush=True)
    if plan:
        return choix
    if not (base / "maillage.ply").exists():
        mesh.export(base / "maillage.ply")
    ancien = json.loads((base / "objet.json").read_text(encoding="utf-8"))["poses"] if (base / "objet.json").exists() else []
    recalees = {p["masque"]: p for p in ancien if "recalage" in p}  # une vue déjà recalée garde sa calibration et son masque
    poses, taches = [], []
    for k in vues:
        masque, cadre, K = decrire(mesh, cams[k])
        (base / "masques").mkdir(exist_ok=True)
        nom_masque = f"masques/vue_{k:03d}.png"
        if nom_masque not in recalees:
            Image.fromarray(masque.astype(np.uint8) * 255).save(base / nom_masque)
        noms = [f"images/vue_{k:03d}/flash_{f:03d}.exr" for f in choix[k]]
        poses.append({"K": K.tolist(), "R": cams[k]["R"].tolist(), "C": cams[k]["C"].tolist(), "images": noms,
                      "masque": nom_masque, "lumieres": [cams[f]["flash"].tolist() for f in choix[k]]})
        if nom_masque in recalees:
            poses[-1] |= {c: recalees[nom_masque][c] for c in ("K", "recalage")}
        taches += [(k, f, base / nom, cadre) for f, nom in zip(choix[k], noms, strict=True) if not (base / nom).exists()]
    debut, faits = time.time(), []

    def prendre(tache):
        k, f, chemin, cadre = tache
        image = lire_photo(extraire(lire, *photos[k, f]), base / "source", f"photo_{k}_{f}.exr")
        ecrire_exr(chemin, reduire(image)[cadre])
        faits.append(photos[k, f][1])
        if len(faits) % 20 == 0:
            print(f"  {len(faits)} photos sur {len(taches)}, {sum(faits) / 1e6 / (time.time() - debut):.0f} Mo/s", flush=True)

    with ThreadPoolExecutor(fils) as executeur:
        list(executeur.map(prendre, taches))
    # Écrit en dernier : sa présence dit que l'objet est complet.
    (base / "objet.json").write_text(json.dumps({
        "source": adresse, "licence": "recherche et enseignement, citer VAST 2011", "unite": "mm", "gamma": 1.0,
        "distance_reference": DISTANCE_REFERENCE, "maillage": "maillage.ply", "poses": poses}))
    return choix


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("objet", help="nom du dossier sur le site, par exemple Buddha")
    parser.add_argument("--vues", type=int, default=15)
    parser.add_argument("--flashs", type=int, default=28)
    parser.add_argument("--fils", type=int, default=4, help="photos téléchargées en même temps")
    parser.add_argument("--plan", action="store_true", help="dit ce qui serait téléchargé, sans rien prendre")
    args = parser.parse_args()
    preparer(args.objet, args.vues, args.flashs, args.plan, args.fils)


if __name__ == "__main__":
    main()

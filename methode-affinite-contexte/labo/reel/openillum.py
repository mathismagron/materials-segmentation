"""Photos OLAT d'OpenIllumination (CC BY 4.0, https://oppo-us-research.github.io/OpenIllumination/) vers le format `objet.json`, lu comme Bonn.

python -m labo.reel.openillum telecharger <objets> [--vues A1,A2] [--lampes 0,1,2 | 48]
python -m labo.reel.openillum gains obj_09_ball           # une fois : intensité de chaque lampe, sur un objet mat à toutes ses lampes
python -m labo.reel.openillum rnbneus2 <objet>            # normales par stéréophotométrie calibrée, entrée de RNb-NeuS2
python -m labo.reel.openillum convertir <objet> --maillage m.ply [--lampes 48]
python -m labo.reel.openillum exporter mesh.obj objet.ply   # au plus 300 000 faces
python -m labo.reel.openillum controler <objet> --maillage objet.ply [--sphere] [--planche p.png]

Tout est sous `MATERIALS_SEG_DATA/openillum/` : `brut/` (téléchargé), `rnb/`, et un dossier par objet converti, lu par `charger_scene("openillum", objet, "d8")`.

Ce que les fichiers du jeu ne disent pas, et qui est corrigé ici (mesures du 2026-12-28, détail dans les notes de recherche) :
- les `transforms_*.json` ont perdu le point principal de chaque caméra (jusqu'à 1 800 px). Retrouvé par appariement entre vues, 1 px d'erreur médiane.
  Les 22 caméras sont les mêmes pour tous les objets, la table vaut pour tous.
- `light_pos.npy` est dans le repère des appareils photo (DSLR), pas dans celui des caméras rapides des OLAT : rotation `Q`.
- les lampes n'ont pas la même intensité (écart type de 19 %) : `gains` la mesure, `brut/gains.npy` est ensuite appliqué partout.
Suppositions : lampes à 1 m du centre, 1 unité du jeu = 1 m (banc d'environ 2 m de diamètre), papier blanc d'albédo 0,8.

Les repères sont en millimètres. Caméras OpenCV, `R` de la caméra vers le monde, premier pixel centré en (0, 0).
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

BASE = "https://huggingface.co/datasets/OpenIllumination/OpenIllumination/resolve/main/"
VUES = "A1 A2 A3 A4 A5 A6 B2 B3 B4 B5 B6 C1 C2 C3 C4 C5 C6 D1 D3 D4 D5 D6".split()
N_LAMPES = 142
TAILLE = (4096, 3000)  # hauteur, largeur
MM = 1000.0  # par unité du jeu
# Point principal de chaque caméra, écart au centre de l'image en pixels (colonne, ligne)
POINTS_PRINCIPAUX = dict(zip(VUES, [
    (-287, 281), (-267, 1408), (-517, 907), (-467, 306), (-356, 658), (-214, 246), (-461, 715), (-148, 707), (-384, 566), (-117, 591), (-135, 940),
    (-153, 1103), (-4, 439), (172, 710), (109, 658), (277, 473), (380, 721), (386, 691), (592, 974), (500, 722), (335, 1790), (416, 344)]))
# Du repère de `light_pos.npy` à celui des caméras des OLAT, d'après les centres des 22 caméras dans les deux repères
Q = np.array([[-0.26849, 0.13369, 0.95396], [-0.09929, 0.98121, -0.16546], [-0.95815, -0.13914, -0.25017]])
# Valeur, sur 255 et au-dessus du noir, d'un blanc parfait à 1 m face à la lampe : 0,32 lu sur le papier blanc du support de `obj_09_ball`, divisé par 0,8
BLANC = 0.40


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"])


def brut(objet):
    return racine() / "openillum" / "brut" / objet


def lire_lampes(spec, positions):
    """`None` : toutes. Une liste `0,5,9` : celles-là. Un seul nombre n : n lampes bien réparties."""
    if spec is None:
        return list(range(len(positions)))
    if "," in spec:
        return [int(x) for x in spec.split(",") if x]
    n = int(spec)
    p = positions / np.linalg.norm(positions, axis=1, keepdims=True)
    choix = [0]
    while len(choix) < min(n, len(p)):
        choix.append(int(np.argmax(np.min(np.linalg.norm(p[:, None] - p[choix], axis=2), axis=1))))
    return sorted(choix)


def _prendre(url, chemin, essais=8):
    if chemin.exists() and chemin.stat().st_size:
        return 0
    chemin.parent.mkdir(parents=True, exist_ok=True)
    for k in range(essais):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                donnees = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or k == essais - 1:
                raise
            time.sleep(min(int(e.headers.get("Retry-After") or 0) or 2 ** k * 5, 300))
        except OSError:
            if k == essais - 1:
                raise
            time.sleep(2 ** k)
    provisoire = chemin.with_name(chemin.name + ".part")
    provisoire.write_bytes(donnees)
    provisoire.replace(chemin)  # un fichier présent est donc entier
    return len(donnees)


def telecharger(objet, vues=VUES, lampes=None, fils=8):
    """Reprenable. Environ 6 Mo de fichiers fixes, puis 250 Ko par vue et par lampe : 0,8 Go par objet complet."""
    d, u = brut(objet), f"{BASE}OLAT/{objet}/"
    _prendre(BASE + "light_pos.npy", d.parent / "light_pos.npy")
    choix = lire_lampes(lampes, np.load(d.parent / "light_pos.npy"))
    travaux = [(u + f"output/transforms_{s}.json", d / f"transforms_{s}.json") for s in ("train", "test")]
    travaux += [(u + f"output/obj_masks/{v}.png", d / "masques" / f"{v}.png") for v in vues]
    travaux += [(u + f"Lights/{j:03d}/raw_undistorted/{v}.jpg", d / v / f"{j:03d}.jpg") for v in vues for j in choix]
    with ThreadPoolExecutor(fils) as ex:
        octets = sum(ex.map(lambda t: _prendre(*t), travaux))
    print(f"{objet} : {len(travaux)} fichiers, {octets / 1e6:.0f} Mo nouveaux")


def cameras(dossier):
    """{vue: (K, R, C en mm)} dans les pixels de l'image entière."""
    trames = {}
    for s in ("train", "test"):
        trames |= json.loads((dossier / f"transforms_{s}.json").read_text(encoding="utf-8"))["frames"]
    sortie = {}
    for v, t in trames.items():
        M = np.array(t["transform_matrix"])
        f = TAILLE[1] / 2 / np.tan(t["camera_angle_x"] / 2)
        dx, dy = POINTS_PRINCIPAUX[v]
        K = np.array([[f, 0, TAILLE[1] / 2 + dx], [0, f, TAILLE[0] / 2 + dy], [0, 0, 1.0]])
        sortie[v] = (K, M[:3, :3], M[:3, 3] * MM)
    return sortie


def lampes_monde(positions):
    """[L, 3] en mm. Les positions du jeu sont des directions de longueur à peu près 1."""
    return (positions / np.linalg.norm(positions, axis=1, keepdims=True)) @ Q.T * MM


def presentes(dossier, vue):
    return sorted(int(p.stem) for p in (dossier / vue).glob("*.jpg"))


def lire_masque(dossier, vue):
    with Image.open(dossier / "masques" / f"{vue}.png") as im:
        return np.asarray(im) > 0


def cadre(masque, marge, q):
    """(y0, y1, x0, x1) autour du masque, de côtés multiples de q."""
    y, x = np.nonzero(masque)
    y0, x0 = max(int(y.min()) - marge, 0), max(int(x.min()) - marge, 0)
    h, w = min(int(y.max()) + 1 + marge, masque.shape[0]) - y0, min(int(x.max()) + 1 + marge, masque.shape[1]) - x0
    return y0, y0 + h // q * q, x0, x0 + w // q * q


def reduire(a, q):
    h, w = a.shape[0] // q, a.shape[1] // q
    return a[:h * q, :w * q].reshape(h, q, w, q, *a.shape[2:]).mean(axis=(1, 3))


def reduire_K(K, x0, y0, q):
    """K après découpe en (x0, y0) puis moyenne par blocs de q, le premier pixel restant centré en (0, 0)."""
    S = np.array([[1 / q, 0, -(x0 + (q - 1) / 2) / q], [0, 1 / q, -(y0 + (q - 1) / 2) / q], [0, 0, 1.0]])
    return S @ K


def lire_vue(dossier, vue, lampes, boite, q):
    """[L, h, w, 3] en valeurs de fichier : 1 est ce que renvoie un blanc parfait à 1 m face à la lampe."""
    y0, y1, x0, x1 = boite

    def une(j):
        with Image.open(dossier / vue / f"{j:03d}.jpg") as im:
            a = np.asarray(im.convert("RGB"), np.float32)
        # Le noir du capteur, pris dans le coin sombre de chaque image
        return reduire(a[y0:y1, x0:x1], q) - np.median(a[-400::4, :400:4].reshape(-1, 3), axis=0)

    with ThreadPoolExecutor(4) as ex:
        pile = np.stack(list(ex.map(une, lampes))).astype(np.float32)
    f = dossier.parent / "gains.npy"
    gains = np.load(f)[lampes] if f.exists() else np.ones(len(lampes))
    return pile / (255 * BLANC * gains[:, None, None, None].astype(np.float32))


def _exr(chemin, image):
    import OpenEXR

    entete = {"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage}
    OpenEXR.File(entete, {"RGB": np.ascontiguousarray(image, np.float16)}).write(str(chemin))


def convertir(objet, maillage, lampes="48", q=2, marge=24):
    """Écrit `openillum/<objet>/`. `maillage` : PLY en mm, dans le repère des caméras (la sortie de RNb-NeuS2 sur `preparer`)."""
    import trimesh

    d, sortie = brut(objet), racine() / "openillum" / objet
    positions = np.load(d.parent / "light_pos.npy")
    cams = cameras(d)
    vues = [v for v in VUES if v in cams and (d / v).is_dir()]
    choix = lire_lampes(lampes, positions)
    manque = [v for v in vues if not set(choix) <= set(presentes(d, v))]
    if manque:
        raise FileNotFoundError(f"lampes non téléchargées pour {manque}")
    (sortie / "masques").mkdir(parents=True, exist_ok=True)
    (sortie / "images").mkdir(exist_ok=True)
    trimesh.load(maillage, process=False, force="mesh").export(sortie / "maillage.ply")
    monde, poses = lampes_monde(positions)[choix], []
    for v in vues:
        K, R, C = cams[v]
        masque = lire_masque(d, v)
        boite = cadre(masque, marge, q)
        y0, y1, x0, x1 = boite
        Image.fromarray((reduire(masque[y0:y1, x0:x1].astype(np.float32), q) > 0.5).astype(np.uint8) * 255).save(sortie / "masques" / f"{v}.png")
        noms = [f"images/{v}_{j:03d}.exr" for j in choix]
        for nom, image in zip(noms, lire_vue(d, v, choix, boite, q)):
            _exr(sortie / nom, image)
        poses.append({"nom": v, "K": reduire_K(K, x0, y0, q).tolist(), "R": R.tolist(), "C": C.tolist(), "images": noms,
                      "masque": f"masques/{v}.png", "lumieres": monde.tolist()})
        print(objet, v, (y1 - y0) // q, "x", (x1 - x0) // q, flush=True)
    contenu = {"maillage": "maillage.ply", "gamma": 1.0, "distance_reference": MM, "poses": poses,
               "source": "OpenIllumination, CC BY 4.0, https://huggingface.co/datasets/OpenIllumination/OpenIllumination", "lampes": choix}
    (sortie / "objet.json").write_text(json.dumps(contenu), encoding="utf-8")
    return sortie


def stereophotometrie(I, L, tours=4):
    """Normales et albédo par moindres carrés pondérés : I [L, P, 3] corrigé de la distance, L [L, P, 3] directions unitaires.

    Les ombres (sous 15 % du 9e décile du pixel) et les reflets (au-dessus du 8e) sont écartés, puis les écarts pèsent en valeur absolue."""
    lum = I.mean(-1)
    bas, haut = np.quantile(lum, 0.9, axis=0) * 0.15, np.quantile(lum, 0.8, axis=0)
    garde = ((lum > np.maximum(bas, 0.004)) & (lum <= haut)).astype(np.float32)
    poids = garde
    for _ in range(tours):
        A = np.einsum("lp,lpi,lpj->pij", poids, L, L) + 1e-6 * np.eye(3)
        g = np.linalg.solve(A, np.einsum("lp,lpi,lp->pi", poids, L, lum)[..., None])[..., 0]
        ecart = np.abs(lum - np.einsum("lpi,pi->lp", L, g))
        poids = garde / np.maximum(ecart, 0.004)
    N = g / np.maximum(np.linalg.norm(g, axis=1, keepdims=True), 1e-9)
    cos = np.maximum(np.einsum("lpi,pi->lp", L, N), 0) * garde
    albedo = np.einsum("lp,lpc->pc", cos, I) / np.maximum((cos**2).sum(0), 1e-9)[:, None]
    return N.astype(np.float32), albedo.astype(np.float32)


def calibrer_gains(objet, q=6):
    """Intensité de chaque lampe, médiane 1 : rapport entre le mesuré et un Lambert ajusté par pixel, médian sur les vues.

    À faire sur un objet mat qui n'est pas à segmenter. Une lampe jamais assez vue garde 1."""
    d = brut(objet)
    (d.parent / "gains.npy").unlink(missing_ok=True)
    positions = np.load(d.parent / "light_pos.npy")
    cams, monde = cameras(d), lampes_monde(positions)
    vues = [v for v in VUES if v in cams and presentes(d, v)]
    masques = {v: lire_masque(d, v) for v in vues}
    centre, _ = centre_objet(cams, masques)
    table = np.full((len(vues), len(positions)), np.nan)
    for i, v in enumerate(vues):
        K, R, C = cams[v]
        y0, y1, x0, x1 = boite = cadre(masques[v], 24, q)
        m = reduire(masques[v][y0:y1, x0:x1].astype(np.float32), q) > 0.99
        lampes = presentes(d, v)
        I = lire_vue(d, v, lampes, boite, q)[:, m]
        y, x = np.nonzero(m)
        rayons = np.stack([x, y, np.ones(len(x))], 1) @ np.linalg.inv(reduire_K(K, x0, y0, q)).T @ R.T
        rayons /= np.linalg.norm(rayons, axis=1, keepdims=True)
        P = C + rayons * (np.dot(centre - C, R[:, 2]) / (rayons @ R[:, 2]))[:, None]
        vers = (monde[lampes][:, None] - P).astype(np.float32)
        r = np.linalg.norm(vers, axis=2, keepdims=True)
        J, L = I * (r / MM) ** 2, vers / r
        N, albedo = stereophotometrie(J, L)
        cos = np.einsum("lpi,pi->lp", L, N)
        prevu, lu = cos * albedo.mean(1), J.mean(-1)
        ok = (cos > 0.4) & (prevu > 0.03) & (lu > 0.01)
        g = np.array([np.median(lu[j][ok[j]] / prevu[j][ok[j]]) if ok[j].sum() > 100 else np.nan for j in range(len(lampes))])
        table[i, lampes] = g / np.nanmedian(g)
        print(objet, v, int(np.isfinite(g).sum()), "lampes", flush=True)
    vu = np.isfinite(table).sum(0) >= min(3, len(vues))
    gains = np.ones(len(positions))
    gains[vu] = np.nanmedian(table[:, vu], axis=0)
    np.save(d.parent / "gains.npy", gains)
    ecart = np.nanmedian(np.abs(table[:, vu] - gains[vu]))
    print(f"{vu.sum()} lampes mesurées, écart type {gains[vu].std():.3f}, écart médian entre vues {ecart:.3f}")
    return gains


def centre_objet(cams, masques):
    """Point le plus proche des rayons des centres des masques, et rayon d'une boule qui contient l'objet (mm)."""
    A, b, demi = np.zeros((3, 3)), np.zeros(3), []
    for v, m in masques.items():
        K, R, C = cams[v]
        y, x = np.nonzero(m)
        d = R @ np.linalg.solve(K, [(x.min() + x.max()) / 2, (y.min() + y.max()) / 2, 1.0])
        d /= np.linalg.norm(d)
        P = np.eye(3) - np.outer(d, d)
        A += P
        b += P @ C
        demi.append(np.hypot(np.ptp(x), np.ptp(y)) / 2 / K[0, 0])
    centre = np.linalg.solve(A, b)
    return centre, float(max(r * np.linalg.norm(cams[v][2] - centre) for r, v in zip(demi, masques)))


def _png16(chemin, rgb):
    """PNG 16 bits en couleur, que Pillow ne sait pas écrire."""
    import struct
    import zlib

    a = np.ascontiguousarray(np.clip(np.round(rgb * 65535), 0, 65535), ">u2")
    lignes = b"".join(b"\0" + ligne.tobytes() for ligne in a)

    def bloc(nom, donnees):
        return struct.pack(">I", len(donnees)) + nom + donnees + struct.pack(">I", zlib.crc32(nom + donnees))

    entete = struct.pack(">IIBBBBB", a.shape[1], a.shape[0], 16, 2, 0, 0, 0)
    Path(chemin).write_bytes(b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", entete) + bloc(b"IDAT", zlib.compress(lignes, 6)) + bloc(b"IEND", b""))


def boites_communes(masques, q, marge):
    """{vue: (y0, y1, x0, x1)} de même taille pour toutes les vues : RNb-NeuS2 n'en veut qu'une."""
    boites = {v: cadre(m, marge, q) for v, m in masques.items()}
    H = min(max(b[1] - b[0] for b in boites.values()), TAILLE[0] // q * q)
    W = min(max(b[3] - b[2] for b in boites.values()), TAILLE[1] // q * q)
    for v, (y0, _, x0, _) in boites.items():
        y0, x0 = min(y0, TAILLE[0] - H), min(x0, TAILLE[1] - W)
        boites[v] = (y0, y0 + H, x0, x0 + W)
    return boites


def preparer(objet, q=2, marge=24):
    """Entrée de RNb-NeuS2 (`openillum/rnb/<objet>/` : normal, albedo, mask, cameras.npz), en mm.

    Normales dans le repère de la caméra, convention OpenGL (x à droite, y en haut, z vers la caméra), comme les lit son code
    (`src/testbed_nerf.cu`, `tests/synthetic_scene.py`). Son premier pixel est centré en (0,5, 0,5)."""
    d, sortie = brut(objet), racine() / "openillum" / "rnb" / objet
    positions = np.load(d.parent / "light_pos.npy")
    cams = cameras(d)
    vues = [v for v in VUES if v in cams and (d / v).is_dir() and presentes(d, v)]
    masques = {v: lire_masque(d, v) for v in vues}
    centre, rayon = centre_objet(cams, masques)
    boites = boites_communes(masques, q, marge)
    for n in ("normal", "albedo", "mask"):
        (sortie / n).mkdir(parents=True, exist_ok=True)
    monde, table = lampes_monde(positions), {}
    for i, v in enumerate(vues):
        K, R, C = cams[v]
        y0, y1, x0, x1 = boites[v]
        k = reduire_K(K, x0, y0, q)
        m = reduire(masques[v][y0:y1, x0:x1].astype(np.float32), q) > 0.5
        lampes = presentes(d, v)
        I = lire_vue(d, v, lampes, boites[v], q)[:, m]
        y, x = np.nonzero(m)
        rayons = np.stack([x, y, np.ones(len(x))], 1) @ np.linalg.inv(k).T @ R.T
        rayons /= np.linalg.norm(rayons, axis=1, keepdims=True)
        # Sans surface, chaque pixel est posé sur le plan qui passe par le centre de l'objet : les directions des lampes y sont justes à quelques degrés
        P = C + rayons * (np.dot(centre - C, R[:, 2]) / (rayons @ R[:, 2]))[:, None]
        normales, albedo = np.zeros((len(x), 3), np.float32), np.zeros((len(x), 3), np.float32)
        for a in range(0, len(x), 20_000):
            t = slice(a, a + 20_000)
            vers = (monde[lampes][:, None] - P[None, t]).astype(np.float32)
            r = np.linalg.norm(vers, axis=2, keepdims=True)
            normales[t], albedo[t] = stereophotometrie(I[:, t] * (r / MM) ** 2, vers / r)
        dos = (normales * rayons).sum(1) > -0.05  # tournée à l'opposé de la caméra : mesure ratée
        normales[dos] = -rayons[dos]
        n_img, a_img = np.zeros((*m.shape, 3)), np.zeros((*m.shape, 3))
        n_img[m] = (normales @ R * [1, -1, -1] + 1) / 2
        a_img[m] = albedo
        _png16(sortie / "normal" / f"{i:03d}.png", n_img)
        _png16(sortie / "albedo" / f"{i:03d}.png", a_img)
        Image.fromarray(m.astype(np.uint8) * 255).save(sortie / "mask" / f"{i:03d}.png")
        K4, M = np.eye(4), np.eye(4)
        K4[:3, :3] = k + [[0, 0, 0.5], [0, 0, 0.5], [0, 0, 0]]
        M[:3, :3], M[:3, 3] = R.T, -R.T @ C
        S = np.diag([rayon, rayon, rayon, 1.0])
        S[:3, 3] = centre
        table[f"world_mat_{i}"], table[f"scale_mat_{i}"] = K4 @ M, S
        print(objet, v, len(lampes), "lampes", flush=True)
    np.savez(sortie / "cameras.npz", **table)
    (sortie / "vues.json").write_text(json.dumps(vues), encoding="utf-8")
    return sortie


def _croix(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def rasteriser(sommets, faces, P, taille):
    """Tampon de profondeur sans carte graphique. `P` (3×4) projette vers des pixels dont le premier est centré en (0,5 ; 0,5).

    Rend, sur `taille` = (h, w), l'indice de la face vue (-1 ailleurs) et les poids barycentriques [h, w, 3] corrigés de la perspective."""
    h, w = taille
    p = sommets @ P[:, :3].T + P[:, 3]
    z = p[:, 2]
    uv = p[:, :2] / z[:, None] - 0.5
    T, Z = uv[faces], z[faces]
    bas = np.maximum(np.ceil(T.min(1)), 0).astype(np.int64)
    haut = np.minimum(np.floor(T.max(1)), [w - 1, h - 1]).astype(np.int64)
    etendue = haut - bas + 1
    aire = _croix(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    utiles = np.flatnonzero((etendue > 0).all(1) & (Z > 0).all(1) & (np.abs(aire) > 1e-12))
    pixels, prof, numeros, poids = [], [], [], []
    # Les faces sont traitées par paquets de même côté (puissance de deux), ce qui évite une boucle par face
    cote = 2 ** np.ceil(np.log2(etendue[utiles].max(1))).astype(int) if len(utiles) else np.zeros(0, int)
    for c in np.unique(cote):
        groupe = utiles[cote == c]
        dy, dx = np.mgrid[:c, :c]
        for f in np.array_split(groupe, max(len(groupe) * c * c // 2_000_000, 1)):
            x, y = bas[f, 0, None] + dx.ravel(), bas[f, 1, None] + dy.ravel()
            a, b, d = (T[f, k][:, None] - np.stack([x, y], -1) for k in range(3))
            l = np.stack([_croix(b, d), _croix(d, a), _croix(a, b)], -1) / aire[f, None, None]
            i, j = np.nonzero((l > -1e-9).all(-1) & (x <= haut[f, 0, None]) & (y <= haut[f, 1, None]))
            l = l[i, j] / Z[f[i]]
            inverse = l.sum(1)
            pixels.append(y[i, j] * w + x[i, j])
            prof.append(1 / inverse)
            numeros.append(f[i])
            poids.append(l / inverse[:, None])
    vu, lam = np.full(h * w, -1, np.int64), np.zeros((h * w, 3))
    if pixels:
        pixels, prof, numeros, poids = map(np.concatenate, (pixels, prof, numeros, poids))
        ordre = np.lexsort((prof, pixels))
        premier = ordre[np.r_[True, np.diff(pixels[ordre]) != 0]]
        vu[pixels[premier]], lam[pixels[premier]] = numeros[premier], poids[premier]
    return vu.reshape(h, w), lam.reshape(h, w, 3)


def rotation(P):
    """R du monde vers la caméra OpenCV, d'après `P` = K [R | t]."""
    from scipy.linalg import rq

    K, R = rq(P[:3, :3])
    return np.sign(np.diag(K))[:, None] * R


def ajuster_sphere(points):
    """Centre, rayon et écart type des points à la sphère rapporté au rayon."""
    A = np.c_[2 * points, np.ones(len(points))]
    s = np.linalg.lstsq(A, (points**2).sum(1), rcond=None)[0]
    centre = s[:3]
    r = np.linalg.norm(points - centre, axis=1)
    return centre, float(r.mean()), float(r.std() / r.mean())


def controler(objet, maillage, sphere=False, planche=None):
    """Compare un maillage (mm) aux masques et aux normales photométriques de `rnb/<objet>/`."""
    import trimesh

    d = racine() / "openillum" / "rnb" / objet
    cams = np.load(d / "cameras.npz")
    vues = json.loads((d / "vues.json").read_text(encoding="utf-8"))
    m = trimesh.load(maillage, process=False, force="mesh")
    S, F, NS = np.asarray(m.vertices, float), np.asarray(m.faces), np.asarray(m.vertex_normals)
    ious, angles, vus, images = [], [], [], []
    for i, v in enumerate(vues):
        P = cams[f"world_mat_{i}"][:3]
        with Image.open(d / "mask" / f"{i:03d}.png") as im:
            masque = np.asarray(im) > 0
        with Image.open(d / "normal" / f"{i:03d}.png") as im:  # Pillow en rend 8 bits, soit 0,5° près
            photo = np.asarray(im.convert("RGB"), float) / 255 * 2 - 1
        face, lam = rasteriser(S, F, P, masque.shape)
        couvert = face >= 0
        ious.append(float((couvert & masque).sum() / max((couvert | masque).sum(), 1)))
        N = (NS[F[face[couvert]]] * lam[couvert][:, :, None]).sum(1)
        N = N @ rotation(P).T * [1, -1, -1]  # repère de la caméra, convention OpenGL des normales préparées
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        commun = masque[couvert]
        ref = photo[couvert][commun]
        ref /= np.maximum(np.linalg.norm(ref, axis=1, keepdims=True), 1e-12)
        angles.append(np.degrees(np.arccos(np.clip((N[commun] * ref).sum(1), -1, 1))))
        vus.append((S[F[face[couvert]]] * lam[couvert][:, :, None]).sum(1)[::20])
        rendu = np.zeros((*masque.shape, 3))
        rendu[couvert] = N
        images.append((masque, couvert, rendu, photo))
    r = {"objet": objet, "sommets": len(S), "faces": len(F), "iou_mediane": float(np.median(ious)), "iou_pire": float(min(ious)),
         "vue_pire": vues[int(np.argmin(ious))], "angle_median": float(np.median(np.concatenate(angles))),
         "angle_pire_vue": float(max(np.median(a) for a in angles)), "boite_mm": np.ptp(S, axis=0).round(1).tolist()}
    if sphere:
        centre, rayon, ecart = ajuster_sphere(np.concatenate(vus))  # seuls les points vus par une caméra
        r |= {"rayon_mm": rayon, "centre_mm": centre.round(2).tolist(), "ecart_sphere": ecart}
    if planche:
        dessiner(objet, images, vues, planche)
    return r


def dessiner(objet, images, vues, chemin, choix=4, hauteur=420):
    """Une ligne par vue : photo (moyenne des lampes), maillage ombré, ses normales, normales photométriques, écart des silhouettes."""
    d = brut(objet)
    masques = {v: lire_masque(d, v) for v in vues}
    boites = boites_communes(masques, 2, 24)
    lumiere = np.array([-0.4, 0.5, 0.77])
    lignes = []
    for i in np.linspace(0, len(vues) - 1, choix).astype(int):
        masque, couvert, N, photo = images[i]
        lampes = presentes(d, vues[i])
        I = lire_vue(d, vues[i], lampes[:: max(len(lampes) // 24, 1)], boites[vues[i]], 2).mean(0)
        I = np.clip(I / max(np.quantile(I[masque], 0.99), 1e-6), 0, 1) ** (1 / 2.2)
        ombre = np.where(couvert, 0.1 + 0.9 * np.maximum(N @ lumiere, 0), 1.0)
        normales = np.where(couvert[..., None], (N + 1) / 2, 1.0)
        reference = np.where(masque[..., None], (photo + 1) / 2, 1.0)
        diff = np.ones((*masque.shape, 3))
        diff[masque & couvert] = 0.6
        diff[masque & ~couvert] = [1, 0, 0]  # rouge : le maillage manque
        diff[couvert & ~masque] = [0, 0, 1]  # bleu : le maillage déborde
        ligne = np.concatenate([I, np.repeat(ombre[..., None], 3, 2), normales, reference, diff], 1)
        im = Image.fromarray(np.clip(ligne * 255, 0, 255).astype(np.uint8))
        lignes.append(im.resize((round(im.width * hauteur / im.height), hauteur), Image.LANCZOS))
    sortie = Image.new("RGB", (max(x.width for x in lignes), hauteur * len(lignes)), "white")
    for k, x in enumerate(lignes):
        sortie.paste(x, (0, k * hauteur))
    sortie.save(chemin)


def plus_grand_morceau(sommets, faces):
    """Le morceau connexe qui a le plus de faces, et le nombre de morceaux."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    aretes = np.concatenate([faces[:, :2], faces[:, 1:]])
    graphe = coo_matrix((np.ones(len(aretes), np.int8), (aretes[:, 0], aretes[:, 1])), shape=(len(sommets),) * 2)
    _, etiquette = connected_components(graphe, directed=False)
    nombres = np.bincount(etiquette[faces[:, 0]])
    faces = faces[etiquette[faces[:, 0]] == nombres.argmax()]
    garde, faces = np.unique(faces, return_inverse=True)
    return sommets[garde], faces.reshape(-1, 3), int((nombres > 0).sum())


def reduire_faces(sommets, faces, cible):
    """Réduction quadrique de MeshLab, topologie conservée : sans cela les normales des maillages des marching cubes perdent plusieurs degrés.

    Si cela ne suffit pas à passer sous la cible, une seconde passe libère la topologie."""
    import pymeshlab

    for garder in (True, False):
        ms = pymeshlab.MeshSet()
        ms.add_mesh(pymeshlab.Mesh(sommets, faces))
        ms.meshing_decimation_quadric_edge_collapse(targetfacenum=cible, preservetopology=garder, preservenormal=True)
        m = ms.current_mesh()
        sommets, faces = m.vertex_matrix(), m.face_matrix()
        if len(faces) <= cible:
            break
    return sommets, faces


def exporter(maillage, sortie, faces=300_000):
    """PLY d'au plus `faces` faces, sans les morceaux détachés du plus grand."""
    import trimesh

    m = trimesh.load(maillage, force="mesh")
    m.merge_vertices()
    S, F, morceaux = plus_grand_morceau(np.asarray(m.vertices), np.asarray(m.faces))
    avant = len(F)
    if avant > faces:
        S, F = reduire_faces(S, F, faces)
    m = trimesh.Trimesh(S, F, process=False)
    if len(F) > faces:
        raise RuntimeError(f"réduction arrêtée à {len(F)} faces")
    Path(sortie).parent.mkdir(parents=True, exist_ok=True)
    trimesh.Trimesh(m.vertices, m.faces).export(sortie)
    print(f"{sortie} : {len(m.vertices)} sommets, {len(m.faces)} faces (avant réduction {avant}), {morceaux} morceaux au départ", flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    t = s.add_parser("telecharger")
    t.add_argument("objets", nargs="+")
    t.add_argument("--vues", type=lambda x: x.split(","), default=VUES)
    t.add_argument("--lampes")
    for nom in ("rnbneus2", "convertir"):
        c = s.add_parser(nom)
        c.add_argument("objet")
        c.add_argument("--reduction", type=int, default=2)
        if nom == "convertir":
            c.add_argument("--maillage", type=Path, required=True)
            c.add_argument("--lampes", default="48")
    s.add_parser("gains").add_argument("objet")
    c = s.add_parser("exporter")
    c.add_argument("maillage", type=Path)
    c.add_argument("sortie", type=Path)
    c.add_argument("--faces", type=int, default=300_000)
    c = s.add_parser("controler")
    c.add_argument("objet")
    c.add_argument("--maillage", type=Path, required=True)
    c.add_argument("--sphere", action="store_true")
    c.add_argument("--planche", type=Path)
    a = p.parse_args(argv)
    if a.commande == "telecharger":
        for objet in a.objets:
            telecharger(objet, a.vues, a.lampes)
    elif a.commande == "exporter":
        exporter(a.maillage, a.sortie, a.faces)
    elif a.commande == "controler":
        print(json.dumps(controler(a.objet, a.maillage, a.sphere, a.planche), ensure_ascii=False))
    elif a.commande == "gains":
        calibrer_gains(a.objet)
    elif a.commande == "rnbneus2":
        print(preparer(a.objet, a.reduction))
    else:
        print(convertir(a.objet, a.maillage, a.lampes, a.reduction))


if __name__ == "__main__":
    principal()

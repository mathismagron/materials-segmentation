"""E111 : de vraies photos de tissus pour la tête à plusieurs lampes, à partir de RoboCloth.

    python -m labo.robocloth telecharger <dossier> [--ids train|0-99|1,5,9] [--photos 14] [--fils 8]
        Un `<id>.npz` par tissu : photos redressées sur le carré de l'échantillon (0,12 mm par pixel). Reprenable.
        Les tissus de la liste de contrôle des auteurs vont dans `<dossier>/controle/`.
    python -m labo.robocloth monter <dossier> <sortie> [--n 4000] [--lampes 6] [--graine 1] [--fils 12]
        Des montages au format de `labo.lampes.simulee` dans `<sortie>/lampes/`, puis `<sortie>/liste.json`. Seulement les tissus d'entraînement.

Source : https://huggingface.co/datasets/theialab/RoboCloth (Li et al., arXiv:2610.21090), CC BY 4.0. 500 tissus posés à plat, environ 580 photos chacun,
PNG 16 bits linéaires dans un `hdr.tar` de 3 à 8 Go. L'archive n'est pas compressée et le dépôt de code des auteurs (https://github.com/theialab/robocloth, Apache-2.0)
publie la place de chaque photo (`docs/data/tar_index/<id>.json`) : on ne prend que les octets utiles. Sans index, on lit les en-têtes de proche en proche.
La géométrie (main et œil, lampe, plateau tournant) et la matrice de couleur sont celles de leurs `configs/`.

Repère de l'échantillon : x vers la droite de l'image redressée, y vers le haut, z vers l'observateur. Les directions de lampe et de caméra sont données dans ce repère.
Comme dans `labo.lampes`, chaque photo est divisée par l'éclairement de sa lampe (distance, axe), pas par l'inclinaison, et l'image de base est divisée aussi par l'inclinaison.
"""

import argparse
import io
import json
import math
import multiprocessing
import re
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from labo.lampes import lister
from labo.tete_visuelle import semis

HF = "https://huggingface.co/datasets/theialab/RoboCloth/resolve/main/"
INDEX = "https://raw.githubusercontent.com/theialab/robocloth/main/docs/data/tar_index/{}.json"

# configs/renderer/rig_constants.yaml et configs/data/base.yaml des auteurs, en mètres
R_C2G = np.array([[-7.17667595e-04, 9.99776474e-01, 2.11302413e-02], [-4.42126179e-03, 2.11268680e-02, -9.99767027e-01], [-9.99989969e-01, -8.10922726e-04, 4.40511146e-03]])
T_C2G = np.array([3.26272696e-02, -1.61560433e-02, 2.80920856e-02])
T_L2G = np.array([0.0, -0.102, 0.02112])
B2_B1 = np.array([[9.99999959e-01, 2.33227594e-04, -1.69051819e-04, 7.22042468e-03], [-2.36740680e-04, 9.99777598e-01, -2.10878871e-02, 8.26339062e-03],
                  [1.64095944e-04, 2.10879262e-02, 9.99777611e-01, 3.93500345e-03]])
PLATEAU_C = np.array([0.16084722, -0.11011424, -0.021])
PLATEAU_A = np.array([-0.00876202, -0.01346449, 0.99987096])
CCM = np.array([[3.6724617, -0.94800931, 0.08428962], [-0.44629176, 2.96095854, -1.17898539], [-0.47909694, -0.39991418, 2.10705124]], np.float32)
FACTEURS = {1: 259494976.0, 2: 467090956.0, 3: 467090956.0 * 0.4}
AIRE_LED = math.pi * 0.007**2

MM = 0.12          # mm par pixel des images redressées
COTE_MM = 120.0    # plus grand carré gardé
MARGE = 0.84       # part de l'échantillon gardée, loin des bords et de ce qui le tient
PLANCHER = 0.04    # albédo sous lequel un canal ne porte plus de contraste
SEUIL_PROCHE = 0.38
GRIS = 128


# ------------------------------------------------------------------------------------------------ le réseau et le tar


class Source:
    """Les octets du dépôt. Un seul appel au serveur de Hugging Face par archive, puis des plages sur l'adresse signée."""

    def __init__(self):
        self.local, self.adresses = threading.local(), {}

    def _session(self):
        import requests

        if not hasattr(self.local, "s"):
            self.local.s = requests.Session()
        return self.local.s

    def _demander(self, url, entetes=None, essais=6):
        for i in range(essais):
            try:
                r = self._session().get(url, headers=entetes, timeout=120)
                if r.status_code in (200, 206):
                    return r
                if r.status_code in (403, 404):
                    r.raise_for_status()
                attente = 60 if r.status_code == 429 else 2**i
            except OSError as e:  # les erreurs de requests en sont
                if getattr(e, "response", None) is not None and e.response.status_code in (403, 404):
                    raise
                attente = 2**i
            time.sleep(attente)
        raise OSError(f"échec répété : {url.split('?')[0]}")

    def fichier(self, chemin):
        return self._demander(HF + chemin).content

    def index(self, mid):
        try:
            return self._demander(INDEX.format(mid)).json()
        except OSError:
            taille = None
            return parcourir(lambda a, n: self.plage(mid, a, n), taille)

    def plage(self, mid, debut, n):
        entetes = {"Range": f"bytes={debut}-{debut + n - 1}"}
        for _ in range(2):
            if mid not in self.adresses:
                r = self._session().head(HF + f"materials/{mid}/hdr.tar", allow_redirects=True, timeout=120)
                r.raise_for_status()
                self.adresses[mid] = r.url
            try:
                r = self._demander(self.adresses[mid], entetes)
                assert r.status_code == 206, "le serveur ignore les plages"
                return r.content
            except OSError:
                del self.adresses[mid]  # adresse signée périmée
        raise OSError(f"tissu {mid} : plage illisible")


def parcourir(lire, taille=None):
    """{nom: [début des données, taille]} d'un tar non compressé, en ne lisant que les en-têtes. `lire(début, n)` rend les octets.
    Format PAX ou ustar : un en-tête étendu (`x`) est sauté avec ses données, les noms courts restent dans l'en-tête qui suit."""
    o, index = 0, {}
    while taille is None or o < taille:
        h = lire(o, 512)
        if len(h) < 512 or h[257:262] != b"ustar":
            break
        nom = h[:100].rstrip(b"\0").decode()
        n = int(h[124:136].rstrip(b"\0 ") or b"0", 8)
        if h[156:157] in (b"0", b"\0"):
            index[nom] = [o + 512, n]
            index.setdefault(nom.rsplit("/", 1)[-1], [o + 512, n])
        o += 512 + (n + 511) // 512 * 512
    return index


# ------------------------------------------------------------------------------------------------ la géométrie


def rotation(axe, degres):
    a = axe / np.linalg.norm(axe)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    t = math.radians(degres)
    return np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K


def poses(scan, camera_tournee):
    """Par photo : centre et rotation de la caméra, position et axe de la LED, dans le repère du plateau à l'angle zéro (mètres)."""
    cams = {c["camera_id"]: c for c in camera_tournee}
    sortie = []
    for e in scan:
        c = cams.get(e["camera_id"])
        if c is None:
            continue
        R = np.array(c["rotation_matrix"], float)
        G = np.array(e["rotation_matrix_light"], float)
        L = G @ T_L2G + np.array(e["position_light"]) / 1000
        L = B2_B1[:, :3] @ L + B2_B1[:, 3]
        axe = B2_B1[:, :3] @ G @ np.array([0.0, -1.0, 0.0])
        T = rotation(PLATEAU_A, -e["turn_angle"])
        sortie.append({"nom": e["filename"], "lumiere": e["light_id"], "C": np.array(c["position"], float) / 1000, "R": R / np.linalg.norm(R, axis=0),
                       "L": T @ (L - PLATEAU_C) + PLATEAU_C, "axe": T @ axe})
    return sortie


def projeter(P, pose, intr):
    """Pixels [..., 2] de points [..., 3]. Caméra OpenGL, distorsion radiale : direction = (pixel normé) x (1 + k r²), qu'on inverse."""
    x, y, z = np.moveaxis((P - pose["C"]) @ pose["R"], -1, 0)
    z = np.maximum(-z, 1e-6)
    ux, uy = x / z, -y / z
    dx, dy = ux, uy
    for _ in range(4):
        f = 1 + intr["distortion"] * (dx * dx + dy * dy)
        dx, dy = ux / f, uy / f
    return np.stack([dx * intr["focal_length"] + intr["cx"], dy * intr["focal_length"] + intr["cy"]], -1)


def carre(centre, cote_m, n):
    """Les points [n, n, 3] du carré de l'échantillon, première ligne en haut (y le plus grand)."""
    t = ((np.arange(n) + 0.5) / n - 0.5) * cote_m
    x, y = np.meshgrid(t, -t)
    return np.stack([centre[0] + x, centre[1] + y, np.full_like(x, centre[2])], -1)


def unite(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def choisir_photos(liste, centre, cote_m, intr, n):
    """Une photo par position de lampe (la caméra la moins rasante qui voit tout le carré), puis les `n` lampes les plus éloignées les unes des autres."""
    coins = carre(centre, cote_m, 2) + (carre(centre, cote_m, 2) - centre)  # les quatre coins
    meilleures = {}
    for p in liste:
        l, v = unite(p["L"] - centre), unite(p["C"] - centre)
        if l[2] < 0.15 or v[2] < 0.55:
            continue
        x = projeter(coins, p, intr)
        if (x < 4).any() or (x > [intr["width"] - 5, intr["height"] - 5]).any():
            continue
        if p["lumiere"] not in meilleures or v[2] > meilleures[p["lumiere"]][0]:
            meilleures[p["lumiere"]] = (v[2], p, l)
    L = list(meilleures.values())
    assert L, "aucune photo utilisable"
    d, vue = np.array([x[2] for x in L]), np.array([x[0] for x in L])
    pris = [int(d[:, 2].argmax())]
    while len(pris) < min(n, len(L)):
        ecart = np.arccos(np.clip(d @ d[pris].T, -1, 1)).min(1) + 0.3 * (vue - 0.75).clip(-0.2, 0.2)
        ecart[pris] = -9
        pris.append(int(ecart.argmax()))
    return [L[i][1] for i in pris]


def eclairement(P, pose, table):
    """Λ(angle à l'axe) / distance² de la LED en chaque point [..., 3]."""
    d = P - pose["L"]
    r = np.linalg.norm(d, axis=-1)
    angle = np.degrees(np.arccos(np.clip(d @ unite(pose["axe"]) / r, -1, 1)))
    a = sorted(table, key=float)
    return np.interp(angle, [float(x) for x in a], [table[x] for x in a]) / r**2


def redresser(png, pose, centre, cote_m, intr, table, facteur):
    """La photo ramenée au carré [n, n, 3] RVB à `MM` par pixel, en radiance divisée par l'éclairement (soit albédo x cosinus / π pour une surface mate)."""
    im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    n = round(cote_m * 1000 / MM)
    P = carre(centre, cote_m, 2 * n)  # deux fois plus fin, puis moyenné : pas de crénelage
    fin = np.concatenate([projeter(P[a:a + 200], pose, intr).astype(np.float32) for a in range(0, 2 * n, 200)]) - 0.5  # par bandes, pour la mémoire
    x0, y0 = (max(0, int(fin[..., k].min()) - 2) for k in (0, 1))
    x1, y1 = (int(fin[..., k].max()) + 4 for k in (0, 1))
    bout = im[y0:y1, x0:x1, ::-1].astype(np.float32)
    r = cv2.remap(bout, (fin[..., 0] - x0).astype(np.float32), (fin[..., 1] - y0).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    r = cv2.resize(r, (n, n), interpolation=cv2.INTER_AREA)
    r = np.clip(r @ CCM, 0, None)
    e = cv2.resize(eclairement(carre(centre, cote_m, 64), pose, table).astype(np.float32), (n, n), interpolation=cv2.INTER_LINEAR)
    return r / (facteur * AIRE_LED * e[..., None])


# ------------------------------------------------------------------------------------------------ d'un tissu à son fichier


def flou(x, sigma):
    return cv2.GaussianBlur(x, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)


def aplanir(x, mm=15.0):
    """Retire la variation lente de clarté (vignettage, lobe d'un reflet, restes de distance) sans toucher à la moyenne."""
    lum = x.mean(-1)
    petit = cv2.resize(lum, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA)
    lent = cv2.resize(flou(petit, mm / (8 * MM)), lum.shape[::-1], interpolation=cv2.INTER_LINEAR)
    return x * np.clip(lent.mean() / np.maximum(lent, 1e-9), 0.6, 1.6)[..., None]


def trame(x):
    """Le détail fin de la clarté, rapporté à la clarté locale."""
    lum = x.mean(-1)
    return ((lum - flou(lum, 8)) / (flou(lum, 8) + 0.05 * lum.mean() + 1e-9)).astype(np.float32)


def recaler(x, ref):
    """Petite translation de `x` sur `ref` (corrélation de phase). Rend l'image, le décalage appliqué et la corrélation obtenue."""
    a, b = trame(x), ref
    (dx, dy), force = cv2.phaseCorrelate(a, b, cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F))
    corr = lambda u: float(np.corrcoef(u.ravel(), b.ravel())[0, 1])
    avant = corr(a)
    if math.hypot(dx, dy) < 3 / MM and force > 0.03:
        M = np.float32([[1, 0, dx], [0, 1, dy]])
        y = cv2.warpAffine(x, M, x.shape[1::-1], flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        apres = corr(trame(y))
        if apres > avant:
            return y, (dx, dy), apres
    return x, (0.0, 0.0), avant


def signature(base, rasante):
    """Ce qui distingue deux tissus sans leur couleur : contraste par bande de taille et direction de la trame, sur la base et sur la photo la plus rasante."""
    s = []
    for x in (base, rasante):
        lum = x.mean(-1).astype(np.float32)
        lum = lum / max(float(lum.mean()), 1e-9)
        avant = lum
        for mm in (0.15, 0.3, 0.6, 1.2, 2.4):
            f = flou(lum, mm / MM)
            s.append(math.log(0.02 + float((avant - f).std())))
            avant = f
        g = flou(lum, 2)
        gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
        a, b, c = float((gx * gx).mean()), float((gy * gy).mean()), float((gx * gy).mean())
        ecart = math.hypot(a - b, 2 * c) / max(a + b, 1e-12)  # 0 sans direction, proche de 1 pour des côtes
        s.append(2 * ecart)
    return np.array(s, np.float32)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)


LINEAIRE = np.where(np.arange(256) / 255 <= 0.04045, np.arange(256) / 255 / 12.92, ((np.arange(256) / 255 + 0.055) / 1.055) ** 2.4).astype(np.float32)


OCTETS = np.round(255 * srgb(np.arange(4096) / 4095)).astype(np.uint8)


def octets(x):
    """sRGB sur 8 bits d'une image linéaire, par table."""
    return OCTETS[(np.clip(x, 0, 1) * 4095 + 0.5).astype(np.uint16)]


def jpeg(x):
    t = io.BytesIO()
    Image.fromarray(octets(x)).save(t, "JPEG", quality=95)
    return np.frombuffer(t.getvalue(), np.uint8)


def preparer(rectes, lampes):
    """Des photos redressées à la base, l'exposition commune, l'albédo moyen et la signature. `lampes` [K, 3] : directions unitaires."""
    rectes = [aplanir(x) for x in rectes]
    cos = np.clip(lampes[:, 2], 0.3, 1).astype(np.float32)
    mediane = lambda: np.median(np.stack([x / c for x, c in zip(rectes, cos)]), 0).astype(np.float32) * np.float32(math.pi)
    ref = trame(mediane())
    decalages, correlations = [], []
    for j, x in enumerate(rectes):
        rectes[j], d, c = recaler(x, ref)
        decalages.append(d)
        correlations.append(c)
    base = mediane()
    expo = 0.55 / max(float(np.quantile(base.max(-1), 0.97)), 1e-6)  # de la marge au-dessus de la base : un reflet ne sature pas, un rouge vif non plus
    photos = [x * np.float32(math.pi * expo) for x in rectes]
    paquet = {"base": jpeg(base * expo), **{f"i{j + 1}": jpeg(x) for j, x in enumerate(photos)}}
    paquet |= {"lampes": lampes.astype(np.float32), "expo": np.float32(expo), "albedo": base.mean((0, 1)), "mm": np.float32(MM),
               "signature": signature(base, photos[int(lampes[:, 2].argmin())]), "decalages": np.array(decalages, np.float32), "correlations": np.array(correlations, np.float32)}
    return paquet


def lire_globales(source):
    g = lambda f: json.loads(source.fichier("globals/" + f))
    ids = lambda f: [int(x) for x in re.findall(r"\d+", source.fichier("globals/" + f).decode())]
    return {"train": ids("training_list_500.txt"), "controle": ids("test_list_500.txt"), "facteurs": g("camera_factor.json")["camera_factor_segments"],
            "tailles": g("sample_size.json")["sample_sizes"], "lampe": g("emitter_calibration.json")["data"]}


def segment(liste, mid):
    return next(s for s in liste if s["id_start"] <= mid <= s["id_end"])


def un_tissu(source, mid, globales, sortie, n_photos):
    lire = lambda f: json.loads(source.fichier(f"materials/{mid}/{f}"))
    index = source.index(mid)
    crop, boite = lire("hdr_crop_bboxes.json"), lire("bbox.json")
    taille = segment(globales["tailles"], mid)
    cote = min(MARGE * min(taille["width"], taille["length"]), COTE_MM / 1000)
    centre = np.array(boite["bbox_center"])
    liste = [p for p in poses(lire("scan_log.json"), lire("rotated_camera.json")) if p["nom"] in index]
    prises = choisir_photos(liste, centre, cote, crop["intrinsics"], n_photos)
    facteur = FACTEURS[segment(globales["facteurs"], mid)["factor"]]
    rectes = []
    for p in prises:
        rectes.append(redresser(source.plage(mid, *index[p["nom"]]), p, centre, cote, crop["intrinsics"], globales["lampe"], facteur))
    paquet = preparer(rectes, np.stack([unite(p["L"] - centre) for p in prises]))
    paquet |= {"cameras": np.stack([unite(p["C"] - centre) for p in prises]).astype(np.float32), "photos": np.array([p["nom"] for p in prises])}
    tmp = sortie / f"{mid}.tmp.npz"
    np.savez(tmp, **paquet)
    tmp.replace(sortie / f"{mid}.npz")
    return sum(index[p["nom"]][1] for p in prises)


def lire_ids(texte, globales):
    if texte in ("train", "controle"):
        return sorted(globales[texte])
    ids = []
    for bout in texte.split(","):
        a, _, b = bout.partition("-")
        ids += range(int(a), int(b or a) + 1)
    return ids


def telecharger(dossier, ids="train", photos=14, fils=8, source=None):
    cv2.setNumThreads(1)
    source = source or Source()
    globales = lire_globales(source)
    t0, octets, faits, rates = time.time(), 0, 0, []
    a_faire = []
    for mid in lire_ids(ids, globales):
        sortie = dossier / "controle" if mid in globales["controle"] else dossier
        sortie.mkdir(parents=True, exist_ok=True)
        if not (sortie / f"{mid}.npz").exists():
            a_faire.append((mid, sortie))

    def un(x):
        try:
            return x[0], un_tissu(source, x[0], globales, x[1], photos), None
        except Exception as e:  # un tissu de moins ne bloque pas les autres
            return x[0], 0, f"{type(e).__name__} {str(e)[:200]}"

    with ThreadPoolExecutor(fils) as ex:
        for mid, n, erreur in ex.map(un, a_faire):
            faits, octets = faits + 1, octets + n
            if erreur:
                rates.append(mid)
                print("ECHEC", mid, erreur, flush=True)
            if faits % 10 == 0 or faits == len(a_faire):
                print(f"{faits} sur {len(a_faire)}, {octets / 1e9:.2f} Go lus, {(time.time() - t0) / faits:.1f} s par tissu", flush=True)
    print(len(a_faire) - len(rates), "tissus prêts, échecs :", rates, flush=True)
    return rates


# ------------------------------------------------------------------------------------------------ les montages


def proches(signatures, seuil=SEUIL_PROCHE):
    """Matrice des distances entre signatures, en écarts-types de la base (jamais sous 0,15 pour un petit lot), et ceux sous le seuil."""
    S = np.array(signatures)
    S = (S - S.mean(0)) / np.maximum(S.std(0), 0.15)
    D = np.sqrt(((S[:, None] - S[None]) ** 2).mean(-1))
    return (D < seuil) & ~np.eye(len(S), dtype=bool), D


def choisir_tissus(rng, proche, k):
    pris = []
    for i in rng.permutation(len(proche)):
        if not any(proche[i, j] for j in pris):
            pris.append(int(i))
        if len(pris) == k:
            break
    return pris


def choisir_voisins(rng, proche, cotes, k, parmi=12):
    """Un tissu au hasard, puis ceux qu'une tête confond le plus avec lui (`labo.voisins`, E252). `cotes` : ce que la tête dit de chaque couple. Jamais deux tissus que les signatures disent trop proches : ils pourraient être les mêmes."""
    pris = [int(rng.integers(len(proche)))]
    while len(pris) < k:
        c = np.where(proche[pris].any(0), -np.inf, cotes[pris].max(0))
        c[pris] = -np.inf
        ordre = np.argsort(-c)[:parmi]
        ordre = ordre[np.isfinite(c[ordre])]
        if not len(ordre):
            break
        pris.append(int(rng.choice(ordre)))
    return pris


def choisir_etoffes(rng, etoffe, douteux, k, p_serie=0.6):
    """`k` étoffes d'un montage, chacune faite d'un ou de plusieurs coloris (E165) : [[tissu, ...], ...]. Une fois sur `p_serie`, la première a deux à trois coloris. Deux étoffes dont on doute ne vont jamais ensemble."""
    rares = 1 / np.bincount(etoffe)[etoffe]
    pris = []
    while len(pris) < k:
        libres = np.array([not any(etoffe[i] == etoffe[q[0]] or douteux[i, q[0]] for q in pris) for i in range(len(etoffe))]) * rares
        serie = not pris and rng.random() < p_serie
        poids = libres * (rares < 0.6) if serie else libres
        if not poids.sum():
            break
        i = int(rng.choice(len(etoffe), p=poids / poids.sum()))
        soeurs = np.flatnonzero((etoffe == etoffe[i]) & (np.arange(len(etoffe)) != i))
        combien = int(rng.integers(1, 3)) if serie or rng.random() < 0.25 else 0
        pris.append([i, *(int(x) for x in rng.permutation(soeurs)[:combien])])
    return pris


def bruit_lisse(rng, forme, taille):
    g = rng.standard_normal((forme[0] // taille + 3, forme[1] // taille + 3)).astype(np.float32)
    return cv2.resize(g, (g.shape[1] * taille, g.shape[0] * taille), interpolation=cv2.INTER_CUBIC)[: forme[0], : forme[1]]


def silhouette(rng, cote):
    """Un objet quelconque [cote, cote] : ellipses et polygones réunis, bord ondulé."""
    m = np.zeros((cote, cote), np.uint8)
    for i in range(int(rng.integers(2, 6))):
        c = cote / 2 + (0 if i == 0 else 1) * rng.uniform(-0.25, 0.25, 2) * cote
        r = rng.uniform(0.15 if i else 0.28, 0.42, 2) * cote
        if rng.random() < 0.6:
            cv2.ellipse(m, (int(c[0]), int(c[1])), (int(r[0]), int(r[1])), float(rng.uniform(0, 180)), 0, 360, 1, -1)
        else:
            a = np.sort(rng.uniform(0, 2 * math.pi, int(rng.integers(3, 8))))
            cv2.fillPoly(m, [np.stack([c[0] + r[0] * np.cos(a), c[1] + r[1] * np.sin(a)], 1).astype(np.int32)], 1)
    y, x = np.mgrid[:cote, :cote].astype(np.float32)
    a = rng.uniform(0, 0.02) * cote
    m = cv2.remap(m, x + a * bruit_lisse(rng, m.shape, cote // 8), y + a * bruit_lisse(rng, m.shape, cote // 8), cv2.INTER_NEAREST)
    m[[0, -1]], m[:, [0, -1]] = 0, 0
    n, e, s, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n < 2 or s[1:, 4].max() < 0.15 * cote**2:
        return silhouette(rng, cote)
    return e == 1 + s[1:, 4].argmax()


def forme_piece(rng, objet):
    """Une forme à poser sur l'objet : zone lisse, bande, tache, polygone, lacet, ou de petites pièces semées (E136)."""
    H, W = objet.shape
    y, x = np.nonzero(objet)
    i = rng.integers(len(y))
    c = np.array([x[i], y[i]], float)
    m = np.zeros((H, W), np.uint8)
    genre = rng.choice(["zone", "bande", "tache", "polygone", "lacet", "semis"], p=[0.24, 0.17, 0.12, 0.12, 0.17, 0.18])
    if genre == "semis":
        return semis(H, W, rng, (c[1], c[0])) & objet
    t = rng.uniform(0, 2 * math.pi)
    u = np.array([math.cos(t), math.sin(t)])
    gy, gx = np.mgrid[:H, :W].astype(np.float32)
    if genre in ("zone", "bande"):
        d = (gx - c[0]) * u[0] + (gy - c[1]) * u[1] + rng.uniform(0, 0.08) * W * bruit_lisse(rng, (H, W), W // 4)
        m = (d > 0) if genre == "zone" else (np.abs(d) < rng.uniform(0.04, 0.12) * W)
    elif genre == "tache":
        r = rng.uniform(0.1, 0.28) * W
        m = np.hypot(gx - c[0], gy - c[1]) + 0.4 * r * bruit_lisse(rng, (H, W), max(8, int(r / 2))) < r
    elif genre == "polygone":
        a = np.sort(rng.uniform(0, 2 * math.pi, int(rng.integers(3, 7))))
        r = rng.uniform(0.1, 0.3, 2) * W
        cv2.fillPoly(m, [np.stack([c[0] + r[0] * np.cos(a), c[1] + r[1] * np.sin(a)], 1).astype(np.int32)], 1)
    else:
        points = [c]
        for _ in range(int(rng.integers(8, 20))):
            t += rng.uniform(-0.6, 0.6)
            points.append(points[-1] + 0.07 * W * np.array([math.cos(t), math.sin(t)]))
        cv2.polylines(m, [np.array(points, np.int32)], False, 1, int(rng.integers(9, 24)), cv2.LINE_8)
    return m.astype(bool) & objet


def decouper(rng, objet, voulu):
    """Étiquettes [H, W] de 1 à n pièces (0 dehors). Chaque forme posée devient une pièce par-dessus les autres."""
    p = objet.astype(np.int32)
    mini = max(300, int(0.006 * objet.sum()))
    for essai in range(8 * voulu):
        if len(np.unique(p[objet])) >= voulu:
            break
        f = forme_piece(rng, objet)
        q = np.where(f, essai + 2, p)
        aires = np.bincount(q[objet])
        if f.sum() >= mini and ((aires == 0) | (aires >= mini)).all():
            p = q
    noms = np.unique(p[objet])
    table = np.zeros(p.max() + 1, np.int32)
    table[noms] = np.arange(1, len(noms) + 1)
    return table[p] * objet


def cibles(rng, k):
    """`k` directions de lampe communes à tout le montage, réparties en azimut."""
    az = rng.uniform(0, 2 * math.pi) + 2 * math.pi * (np.arange(k) + rng.uniform(-0.25, 0.25, k)) / k
    z = rng.permutation(0.25 + 0.65 * (np.arange(k) + rng.random(k)) / k)
    r = np.sqrt(1 - z**2)
    return np.stack([r * np.cos(az), r * np.sin(az), z], 1)


def choisir_lampe(lampes, cible, phi):
    """La photo dont la lampe, tournée de `phi` avec la pièce (sens trigonométrique à l'écran), est la plus proche de la cible."""
    c, s = math.cos(phi), math.sin(phi)
    voulue = np.array([c * cible[0] + s * cible[1], -s * cible[0] + c * cible[1], cible[2]])
    return int((lampes @ voulue).argmax())


def periodique(x, bord):
    """Fond les bords opposés l'un dans l'autre : la texture se répète sans miroir, qui retournerait le sens de la lumière."""
    for axe in (0, 1):
        x = np.moveaxis(x, axe, 0)
        t = ((np.arange(bord) + 0.5) / bord).astype(np.float32).reshape(-1, *[1] * (x.ndim - 1))
        y = x[:-bord].copy()
        y[:bord] = t * x[:bord] + (1 - t) * x[-bord:]
        x = np.moveaxis(y, 0, axe)
    return x


def lire_image(code, pas):
    """L'image linéaire à `pas` mm par pixel."""
    reduit = pas >= 2 * MM
    im = cv2.cvtColor(cv2.imdecode(code, cv2.IMREAD_REDUCED_COLOR_2 if reduit else cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    x = cv2.LUT(im, LINEAIRE)
    f = MM * (2 if reduit else 1) / pas
    return periodique(cv2.resize(x, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), max(4, round(6 / pas)))


def plaquer(texture, x, y, phi, decalage):
    """La texture tournée de `phi` à l'écran, lue aux pixels (x, y) de l'objet."""
    c, s = math.cos(phi), math.sin(phi)
    u = (c * x - s * y + decalage[0]) % texture.shape[1]
    v = (s * x + c * y + decalage[1]) % texture.shape[0]
    return cv2.remap(texture, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)


def normales(rng, masque):
    """Une pièce bombée : hauteur en quart de cercle depuis son bord, normale lissée dans le repère (droite, haut, avant)."""
    d = cv2.distanceTransform(np.pad(masque, 1).astype(np.uint8), cv2.DIST_L2, 3)[1:-1, 1:-1]
    R = float(rng.uniform(10, 60))
    h = R * np.sqrt(np.clip(1 - (1 - np.minimum(d, R) / R) ** 2, 0, 1)) * rng.uniform(0.15, 0.55)
    h = flou(h.astype(np.float32), 6)
    n = np.stack([-cv2.Sobel(h, cv2.CV_32F, 1, 0) / 8, cv2.Sobel(h, cv2.CV_32F, 0, 1) / 8, np.ones_like(h)], -1)
    return unite(n)


def ombrage(n, l):
    return np.clip(1 + 0.8 * ((n @ l.astype(np.float32)) / l[2] - 1), 0.35, 1.5)


BLANCS, ORIGINE = 0.6, 0.2


def couleurs(rng, albedos, blancs=BLANCS, origine=ORIGINE):
    """Couleur linéaire donnée à chaque tissu du montage [K, 3], et le genre tiré : blanc commun, d'origine, ou partagées.

    `blancs`, `origine` : part de chaque genre (E139). À 60 % de blancs, presque aucune couleur ne sépare deux tissus : la seule qui change est un décor, et la tête en apprend le contraire du réel."""
    k = len(albedos)
    u = rng.random()
    if u < blancs:
        blanc = rng.uniform(0.5, 0.75) * np.array([1.0, rng.uniform(0.95, 1.0), rng.uniform(0.86, 0.97)])
        return np.tile(blanc, (k, 1)), "blanc"
    if u < blancs + origine:
        a = np.clip(albedos, 0, None)
        return np.clip(a * min(3.0, 0.8 / max(float(a.mean(1).max()), 1e-3)), 0.015, 0.95), "origine"
    palette = rng.uniform(0.04, 0.75, (max(1, k // 2), 1)) * rng.uniform(0.35, 1.0, (max(1, k // 2), 3))
    return palette[rng.integers(len(palette), size=k)], "partagees"


def recolorer(x, expo, moyenne, couleur):
    """Contraste du tissu autour de sa moyenne (stockée), porté sur `couleur`. Gain par canal, avec un plancher d'albédo. Pour un tissu très saturé, les canaux sombres ne portent
    que du bruit et un reflet les ferait virer à la couleur opposée : le contraste devient alors commun aux trois canaux, lu surtout sur les canaux forts."""
    f = np.float32(PLANCHER * expo)
    m = moyenne.astype(np.float32)
    canaux = (x + f) / (m + f)
    part = float(np.clip((m.min() / expo - PLANCHER) / 0.2, 0, 1))
    if part < 1:
        w = m**2 / max(float((m**2).sum()), 1e-12)
        canaux = part * canaux + (1 - part) * ((x @ w + f) / (m @ w + f))[..., None]
    return canaux * couleur.astype(np.float32)


def montage(rng, tissus, proche, n_lampes, genres=(BLANCS, ORIGINE), etoffe=None, cotes=None, continu=False):
    """Un montage : {m, pas, lampes, i0..ik}. `tissus` : liste de fichiers `<id>.npz`. `etoffe` : numéro d'étoffe de chaque tissu, dont les coloris portent alors la même étiquette (`proche` : les couples douteux)."""
    pas = float(rng.uniform(0.2, 0.6))
    cote = int(rng.integers(500, 901))
    objet = silhouette(rng, cote)
    pieces = decouper(rng, objet, int(rng.integers(3, 15)))
    n_pieces = int(pieces.max())
    combien = int(rng.integers(2, min(7, max(2, n_pieces), len(proche)) + 1))
    if cotes is not None:
        choisis = choisir_voisins(rng, proche, cotes, min(combien, 4))
        dit = np.arange(len(choisis)) if etoffe is None else np.unique(etoffe[choisis], return_inverse=True)[1]
    elif etoffe is None:
        choisis = choisir_tissus(rng, proche, combien)
        dit = np.arange(len(choisis))
    else:
        groupes = choisir_etoffes(rng, etoffe, proche, max(2, combien - 1))
        choisis, dit = [i for q in groupes for i in q], np.array([j for j, q in enumerate(groupes) for _ in q])
        n_pieces = max(n_pieces, len(choisis))
        for _ in range(20):  # assez de morceaux pour que chaque coloris paraisse
            if int(pieces.max()) >= len(choisis):
                break
            pieces = decouper(rng, objet, len(choisis) + 3)
        n_pieces = int(pieces.max())
    k = len(choisis)
    matiere = np.concatenate([np.arange(k), rng.integers(k, size=max(0, n_pieces - k))])[:n_pieces]
    rng.shuffle(matiere)
    Z = [np.load(tissus[i]) for i in choisis]
    albedos = np.array([z["albedo"] for z in Z])
    teintes, _ = couleurs(rng, albedos, *genres)
    L = cibles(rng, n_lampes)
    im = np.zeros((n_lampes + 1, cote, cote, 3), np.float32)
    cache = {}

    def texture(t, nom):
        if (t, nom) not in cache:
            cache[t, nom] = lire_image(Z[t][nom], pas)
        return cache[t, nom]

    carte, lequel = np.zeros((cote, cote), np.uint8), np.zeros((cote, cote), np.uint8)
    # un seul relief pour tout l'objet, et une seule direction de trame par tissu : sur un vrai objet la lumière passe d'une matière à l'autre sans cassure (E252). Sinon chaque morceau a les siens, et leur bord se devine
    partout = normales(rng, pieces > 0) if continu else None
    sens = rng.uniform(0, 2 * math.pi, k)
    for p in range(n_pieces):
        t = int(matiere[p])
        z, masque = Z[t], pieces == p + 1
        ys, xs = np.nonzero(masque)
        boite = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
        dedans = masque[boite]
        y, x = np.mgrid[boite].astype(np.float32)
        phi, decalage = float(rng.uniform(0, 2 * math.pi)), rng.uniform(0, 2000, 2)
        if continu and rng.random() < 0.7:
            phi = float(sens[t])
        lampes, expo = z["lampes"], float(z["expo"])
        moyenne = z["albedo"] * expo
        base = recolorer(plaquer(texture(t, "base"), x, y, phi, decalage), expo, moyenne, teintes[t])
        im[0][boite][dedans] = base[dedans]
        n = partout[boite] if continu else normales(rng, dedans)
        for j, l in enumerate(L):
            i = choisir_lampe(lampes, l, phi)
            v = recolorer(plaquer(texture(t, f"i{i + 1}"), x, y, phi, decalage), expo, moyenne, teintes[t])
            v *= np.float32(np.clip(l[2] / lampes[i, 2], 0.6, 1.6))  # même inclinaison pour tous les tissus sous la lampe j
            im[j + 1][boite][dedans] = (v * ombrage(n, l)[..., None])[dedans]
        carte[boite][dedans], lequel[boite][dedans] = dit[t] + 1, t + 1
    ys, xs = np.nonzero(carte)
    s = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    paquet = {"m": carte[s], "pas": np.float32(pas), "lampes": L.astype(np.float32), "tissus": np.array([int(Path(tissus[i]).stem) for i in choisis]), "etoffes": dit, "coloris": lequel[s]}
    for j, x in enumerate(im):
        t = io.BytesIO()
        o = octets(x[s])
        o[carte[s] == 0] = GRIS
        Image.fromarray(o).save(t, "JPEG", quality=95, subsampling=0)
        paquet[f"i{j}"] = np.frombuffer(t.getvalue(), np.uint8)
    return paquet


_LOT = None


def _preparer_lot(tissus, proche, etoffe=None, cotes=None, continu=False):
    global _LOT
    cv2.setNumThreads(1)
    _LOT = tissus, proche, etoffe, cotes, continu


def _un_montage(tache):
    num, graine, n_lampes, sortie, genres = tache
    chemin = sortie / "lampes" / f"{num:05d}_0.npz"
    if not chemin.exists():
        paquet = montage(np.random.default_rng((graine, num)), *_LOT[:2], n_lampes, genres, _LOT[2], _LOT[3], _LOT[4])
        tmp = chemin.with_suffix(".tmp.npz")
        np.savez(tmp, **paquet)
        tmp.replace(chemin)


def monter(dossier, sortie, n=4000, lampes=6, graine=1, fils=12, genres=(BLANCS, ORIGINE), series=None, prefixe="rc", voisins=None, continu=False):
    assert n <= 30_000, "numéros de 60000 à 89999"
    tissus = sorted(dossier.glob("[0-9]*.npz"), key=lambda f: int(f.name.split(".")[0]) if f.name.count(".") == 1 else -1)
    tissus = [str(f) for f in tissus if f.name.count(".") == 1]
    assert len(tissus) >= 2, f"pas assez de tissus dans {dossier}"
    S = []
    for f in tissus:
        with np.load(f) as z:
            S.append(z["signature"])
    proche, D = proches(S)
    print(len(tissus), "tissus,", int(proche.sum()) // 2, "paires trop proches, distance médiane", round(float(np.median(D)), 2), flush=True)
    etoffe = None
    if series is not None:
        from labo.trame import etoffes

        noms = [f"{prefixe}{Path(f).stem}" for f in tissus]
        e, douteux = etoffes(noms, series)
        etoffe, proche = e.numpy(), douteux.numpy()
        print(len(set(etoffe.tolist())), "étoffes,", int((np.bincount(etoffe) > 1).sum()), "en plusieurs coloris", flush=True)
    cotes = None
    if voisins is not None:
        with np.load(voisins) as z:
            rang = {int(t): i for i, t in enumerate(z["tissus"])}
            i = np.array([rang[int(Path(f).stem)] for f in tissus])
            cotes = z["cotes"][np.ix_(i, i)]
    (sortie / "lampes").mkdir(parents=True, exist_ok=True)
    taches = [(60_000 + i, graine, lampes, sortie, genres) for i in range(n)]
    neuf = multiprocessing.get_context("spawn")  # un processus recopié après les fils d'OpenCV peut se bloquer
    with ProcessPoolExecutor(fils, mp_context=neuf, initializer=_preparer_lot, initargs=(tissus, proche, etoffe, cotes, continu)) as ex:
        for i, _ in enumerate(ex.map(_un_montage, taches, chunksize=4), 1):
            if i % 200 == 0:
                print(i, "sur", n, flush=True)
    lister([sortie], sortie / "liste.json")


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    t = s.add_parser("telecharger")
    t.add_argument("dossier", type=Path)
    t.add_argument("--ids", default="train")
    t.add_argument("--photos", type=int, default=14)
    t.add_argument("--fils", type=int, default=8)
    t.set_defaults(faire=lambda a: telecharger(a.dossier, a.ids, a.photos, a.fils))
    m = s.add_parser("monter")
    m.add_argument("dossier", type=Path)
    m.add_argument("sortie", type=Path)
    m.add_argument("--n", type=int, default=4000)
    m.add_argument("--lampes", type=int, default=6)
    m.add_argument("--graine", type=int, default=1)
    m.add_argument("--fils", type=int, default=12)
    m.add_argument("--blancs", type=float, default=BLANCS, help="part des montages dont tous les tissus ont le même blanc")
    m.add_argument("--origine", type=float, default=ORIGINE, help="part des montages aux vraies couleurs des tissus. Le reste : une petite palette partagée")
    m.add_argument("--series", type=lambda f: json.loads(Path(f).read_text(encoding="utf-8")), help="séries de coloris (`resultats/series_coloris.json`) : les coloris d'une étoffe portent la même étiquette (E165)")
    m.add_argument("--prefixe", default="rc", help="`rcc` pour les tissus de contrôle")
    m.add_argument("--continu", action="store_true", help="un seul relief et un seul ombrage pour tout l'objet, sans cassure aux bords des morceaux (E252)")
    m.add_argument("--voisins", type=Path, help="table de `labo.voisins` : chaque montage réunit des tissus que cette tête confond (E252)")
    m.set_defaults(faire=lambda a: monter(a.dossier, a.sortie, a.n, a.lampes, a.graine, a.fils, (a.blancs, a.origine), a.series, a.prefixe, a.voisins, a.continu))
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()

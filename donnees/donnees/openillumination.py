"""Objets d'OpenIllumination photographiés lampe par lampe (OLAT), au format `objet.json` (`geometrie.ObjetLibre`).

    python -m donnees.openillumination obj_13_mushroom                   photos, masques, maillage et `objet.json`
    python -m donnees.openillumination obj_16_friends_cup --photos       photos seulement, si le maillage n'est pas encore publié

Source : https://huggingface.co/datasets/OpenIllumination/OpenIllumination, CC BY 4.0. Liu et al., « OpenIllumination : A Multi-Illumination
Dataset for Inverse Rendering Evaluation on Real Objects », NeurIPS 2023. 22 vues, 142 lampes allumées une par une, JPEG 8 bits linéaires. On
prend 30 lampes bien réparties, environ 170 Mo par objet.

Les maillages viennent de notre dépôt (`openillumination-rnbneus2/maillages/`). Ce ne sont pas des scans : ils sont reconstruits à partir des
photos, et leur dessous, caché par le support, est inventé. Chaque face y est coupée en seize, sans changer la forme : une face d'origine fait
environ 1 mm, un pixel 0,2 mm. Les filles de la face `i` sont les faces `16 i` à `16 i + 15`.

La lecture du jeu (points principaux perdus, repère et intensité des lampes, choix des lampes, cadrage) reprend celle de
`methode-affinite-contexte/labo/reel/openillum.py`, commande `libre` : mêmes vues, mêmes cadres et mêmes pixels.
"""

import argparse
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files

import numpy as np
from PIL import Image
from scipy import ndimage

from . import commun

JEU = "openillumination"
BASE = "https://huggingface.co/datasets/OpenIllumination/OpenIllumination/resolve/main/"
MAILLAGES = "https://huggingface.co/datasets/Xelema/materials-segmentation/resolve/main/openillumination-rnbneus2/maillages/"
ENTETES = {"User-Agent": "matseg-donnees/0.1"}
VUES = "A1 A2 A3 A4 A5 A6 B2 B3 B4 B5 B6 C1 C2 C3 C4 C5 C6 D1 D3 D4 D5 D6".split()
TAILLE = (4096, 3000)  # hauteur, largeur d'une photo
MM = 1000.0  # par unité du jeu
MARGE = 24
COTE_MAX = 1200  # pixels : la réduction est la plus petite qui met le grand côté de l'objet dessous
FOIS = 2  # nombre de fois où chaque face est coupée en quatre
AUTOUR = 30  # pixels gardés autour du masque : au-delà, la photo est mise à zéro
COMPRESSION = 150.0  # pertes de l'EXR : 0,001 en médiane, dix fois moins qu'un pas des JPEG d'origine


def calibration():
    return json.loads(files("donnees").joinpath("calibration/openillumination.json").read_text(encoding="utf-8"))


def brut(objet):
    return commun.racine() / JEU / "brut" / objet


def _prendre(url, chemin, essais=7):
    if chemin.exists() and chemin.stat().st_size:
        return 0
    chemin.parent.mkdir(parents=True, exist_ok=True)
    for essai in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=ENTETES), timeout=120) as reponse:
                octets = reponse.read()
            break
        except urllib.error.HTTPError as erreur:
            if (erreur.code != 429 and erreur.code < 500) or essai == essais - 1:
                raise
            time.sleep(min(int(erreur.headers.get("Retry-After") or 0) or 5 * 2**essai, 300))
        except OSError:
            if essai == essais - 1:
                raise
            time.sleep(2**essai)
    commun.remplacer(chemin, lambda f: f.write(octets))
    return len(octets)


def lampes_monde(positions, cal):
    """Positions des lampes en mm, dans le repère des caméras et du maillage. Le jeu ne donne que des directions : elles sont mises à 1 m."""
    return positions / np.linalg.norm(positions, axis=1, keepdims=True) @ np.array(cal["lampes_vers_cameras"]).T * MM


def choisir_lampes(positions, cal, n=30):
    """`n` lampes bien réparties, sans la lampe 0, douteuse, ni celles à plus de 45° sous l'objet, que le support cache."""
    haut = np.degrees(np.arcsin(np.clip(-lampes_monde(positions, cal)[:, 1] / MM, -1, 1)))
    permises = [j for j in range(1, len(positions)) if haut[j] > -45]
    p = positions[permises] / np.linalg.norm(positions[permises], axis=1, keepdims=True)
    choix = [0]
    while len(choix) < min(n, len(p)):
        choix.append(int(np.argmax(np.min(np.linalg.norm(p[:, None] - p[choix], axis=2), axis=1))))
    return [permises[i] for i in sorted(choix)]


def telecharger(objet, n_lampes=30, fils=12):
    """Photos, masques et caméras. Reprend où il en était."""
    d, u = brut(objet), f"{BASE}OLAT/{objet}/"
    positions = d.parent / "light_pos.npy"
    _prendre(BASE + "light_pos.npy", positions)
    lampes = choisir_lampes(np.load(positions), calibration(), n_lampes)
    travaux = [(u + f"output/transforms_{s}.json", d / f"transforms_{s}.json") for s in ("train", "test")]
    travaux += [(u + f"output/obj_masks/{v}.png", d / "masques" / f"{v}.png") for v in VUES]
    travaux += [(u + f"Lights/{j:03d}/raw_undistorted/{v}.jpg", d / v / f"{j:03d}.jpg") for v in VUES for j in lampes]
    with ThreadPoolExecutor(fils) as executeur:
        return sum(executeur.map(lambda t: _prendre(*t), travaux))


def cameras(dossier, cal):
    """{vue: (K, R, C en mm)} dans les pixels de la photo entière, point principal rétabli."""
    trames = {}
    for s in ("train", "test"):
        trames |= json.loads((dossier / f"transforms_{s}.json").read_text(encoding="utf-8"))["frames"]
    sortie = {}
    for v, t in trames.items():
        M = np.array(t["transform_matrix"])
        f = TAILLE[1] / 2 / np.tan(t["camera_angle_x"] / 2)
        dx, dy = cal["points_principaux"][v]
        sortie[v] = np.array([[f, 0, TAILLE[1] / 2 + dx], [0, f, TAILLE[0] / 2 + dy], [0, 0, 1.0]]), M[:3, :3], M[:3, 3] * MM
    return sortie


def cadre(masque, q, marge=MARGE):
    """(y0, y1, x0, x1) autour du masque, de côtés multiples de `q`."""
    y, x = np.nonzero(masque)
    y0, x0 = max(int(y.min()) - marge, 0), max(int(x.min()) - marge, 0)
    h, w = min(int(y.max()) + 1 + marge, masque.shape[0]) - y0, min(int(x.max()) + 1 + marge, masque.shape[1]) - x0
    return y0, y0 + h // q * q, x0, x0 + w // q * q


def reduire(a, q):
    h, w = a.shape[0] // q, a.shape[1] // q
    return a[:h * q, :w * q].reshape(h, q, w, q, *a.shape[2:]).mean(axis=(1, 3))


def reduire_K(K, x0, y0, q):
    """K après découpe en (x0, y0) puis moyenne par blocs de `q`, le premier pixel restant centré en (0, 0)."""
    return np.array([[1 / q, 0, -(x0 + (q - 1) / 2) / q], [0, 1 / q, -(y0 + (q - 1) / 2) / q], [0, 0, 1.0]]) @ K


def lire_photo(chemin, boite, q, echelle):
    """Photo recadrée et réduite, noir du capteur ôté. 1 : ce que renvoie un blanc parfait à 1 m, face à la lampe."""
    y0, y1, x0, x1 = boite
    with Image.open(chemin) as im:
        a = np.asarray(im.convert("RGB"), np.float32)
    noir = np.median(a[-400::4, :400:4].reshape(-1, 3), axis=0)  # le coin sombre de la photo
    return (reduire(a[y0:y1, x0:x1], q) - noir) / echelle


def morceau(obj, k, led, boite, zone):
    """Partie de la photo d'origine, non réduite, vue par le cadre `boite` (colonne, ligne, colonne, ligne) de l'atelier. Valeurs du fichier."""
    pose, q = obj.contenu["poses"][k], obj.contenu["reduction"]
    y0, _, x0, _ = pose["cadre"]
    u0, v0, u1, v1 = boite
    coin, fin = (x0 + q * (zone[1].start + u0), y0 + q * (zone[0].start + v0)), (x0 + q * (zone[1].start + u1), y0 + q * (zone[0].start + v1))
    with Image.open(brut(obj.nom) / pose["nom"] / f"{obj.contenu['lampes'][led]:03d}.jpg") as im:
        return np.asarray(im.convert("RGB").crop((*coin, *fin)), np.float32)


def raffiner(sommets, faces, fois=FOIS):
    """Coupe chaque face en quatre, `fois` fois, sans changer la surface. Les filles de la face `i` se suivent, à partir de `4^fois i`."""
    sommets, faces = np.asarray(sommets, float), np.asarray(faces, np.int64)
    for _ in range(fois):
        cotes = np.sort(faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1)
        cles, milieu = np.unique(cotes[:, 0] * len(sommets) + cotes[:, 1], return_inverse=True)
        m = milieu.reshape(-1, 3) + len(sommets)
        nouveaux = (sommets[cles // len(sommets)] + sommets[cles % len(sommets)]) / 2
        a, b, c = faces.T
        ab, bc, ca = m.T
        faces = np.stack([np.stack(t, -1) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))], 1).reshape(-1, 3)
        sommets = np.concatenate([sommets, nouveaux])
    return sommets, faces


def vers_origine(etiquettes, fois=FOIS):
    """Étiquette de chaque face du maillage publié : la plus fréquente parmi ses filles."""
    filles = np.asarray(etiquettes).reshape(-1, 4**fois)
    noms = np.unique(filles)
    return noms[np.stack([(filles == n).sum(1) for n in noms]).argmax(0)]


def _exr(chemin, image):
    import OpenEXR

    entete = {"compression": OpenEXR.DWAA_COMPRESSION, "type": OpenEXR.scanlineimage, "dwaCompressionLevel": COMPRESSION}
    provisoire = chemin.with_suffix(".tmp.exr")
    OpenEXR.File(entete, {"RGB": np.ascontiguousarray(image, np.float16)}).write(str(provisoire))
    provisoire.replace(chemin)  # un fichier présent est donc entier


def _garder_recalage(chemin, poses):
    """Reprend le centre optique déjà recalé (`recalage.py`) si le cadrage n'a pas changé : le refaire coûterait des minutes. Rend ce qui vaut pour
    tout l'objet, le fichier des décalages locaux, à condition que tous les cadrages soient restés les mêmes."""
    if not chemin.exists():
        return {}
    ancien = json.loads(chemin.read_text(encoding="utf-8"))
    anciennes = {p["nom"]: p for p in ancien["poses"]}
    for p in poses:
        a = anciennes.get(p["nom"], {})
        if "recalage" in a and a["cadre"] == p["cadre"]:
            p["K"], p["recalage"] = a["K"], a["recalage"]
    memes = all(anciennes.get(p["nom"], {}).get("cadre") == p["cadre"] for p in poses)
    return {"deformation": ancien["deformation"]} if memes and ancien.get("deformation") else {}


def complet(objet):
    """Vrai si tout ce que décrit `objet.json` est présent."""
    base = commun.racine() / JEU / objet
    if not (base / "objet.json").exists():
        return False
    contenu = json.loads((base / "objet.json").read_text(encoding="utf-8"))
    noms = [contenu["maillage"], *([contenu["deformation"]] if contenu.get("deformation") else []), *(n for p in contenu["poses"] for n in (p["masque"], *p["images"]))]
    return all((base / n).exists() for n in noms)


def preparer(objet, n_lampes=30, maillage=True):
    octets = telecharger(objet, n_lampes)
    return *convertir(objet, n_lampes, maillage), octets


def convertir(objet, n_lampes=30, maillage=True):
    """Écrit `openillumination/<objet>/` : photos recadrées, masques, maillage et `objet.json`."""
    cal, d, sortie = calibration(), brut(objet), commun.racine() / JEU / objet
    positions = np.load(d.parent / "light_pos.npy")
    lampes, cams = choisir_lampes(positions, cal, n_lampes), cameras(d, cal)
    masques = {}
    for v in VUES:
        with Image.open(d / "masques" / f"{v}.png") as im:
            masques[v] = np.asarray(im) > 0
    cote = max(max(np.ptp(np.nonzero(m)[0]), np.ptp(np.nonzero(m)[1])) + 1 for m in masques.values())
    q = int(np.ceil(cote / COTE_MAX))
    for nom in ("images", "masques"):
        (sortie / nom).mkdir(parents=True, exist_ok=True)
    if maillage:
        import trimesh

        _prendre(f"{MAILLAGES}{objet}.ply", sortie / "maillage_origine.ply")
        origine = trimesh.load(sortie / "maillage_origine.ply", process=False, force="mesh")
        trimesh.Trimesh(*raffiner(origine.vertices, origine.faces), process=False).export(sortie / "maillage.ply")
    monde, poses = lampes_monde(positions, cal)[lampes], []
    for v in VUES:
        K, R, C = cams[v]
        boite = cadre(masques[v], q)
        y0, y1, x0, x1 = boite
        masque = reduire(masques[v][y0:y1, x0:x1].astype(np.float32), q) > 0.5
        Image.fromarray(masque.astype(np.uint8) * 255).save(sortie / "masques" / f"{v}.png")
        noms = [f"images/{v}_{j:03d}.exr" for j in lampes]
        autour = ndimage.binary_dilation(masque, iterations=AUTOUR)[..., None]

        def ecrire(t, v=v, boite=boite, autour=autour):
            nom, j = t
            if not (sortie / nom).exists():
                _exr(sortie / nom, lire_photo(d / v / f"{j:03d}.jpg", boite, q, 255 * cal["blanc"] * cal["gains"][j]) * autour)

        with ThreadPoolExecutor(6) as executeur:
            list(executeur.map(ecrire, zip(noms, lampes)))
        poses.append({"nom": v, "K": reduire_K(K, x0, y0, q).tolist(), "R": R.tolist(), "C": C.tolist(), "images": noms,
                      "masque": f"masques/{v}.png", "lumieres": monde.tolist(), "cadre": [int(x) for x in boite]})
    garde = _garder_recalage(sortie / "objet.json", poses)
    contenu = {"maillage": "maillage.ply", "gamma": 1.0, "distance_reference": MM, "poses": poses,
               "source": BASE.replace("/resolve/main/", f"/tree/main/OLAT/{objet}"), "licence": "CC BY 4.0", "lampes": lampes, "reduction": q,
               "centile_sans_reflets": 80, **garde}
    commun.remplacer(sortie / "objet.json", lambda f: f.write(json.dumps(contenu, ensure_ascii=False).encode("utf-8")))
    return sortie, q


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("objets", nargs="+")
    parser.add_argument("--lampes", type=int, default=30)
    parser.add_argument("--photos", action="store_true", help="sans le maillage, tant qu'il n'est pas publié")
    args = parser.parse_args()
    for objet in args.objets:
        sortie, q, octets = preparer(objet, args.lampes, not args.photos)
        print(f"{sortie} : {octets / 1e6:.0f} Mo téléchargés, photos réduites {q} fois")


if __name__ == "__main__":
    main()

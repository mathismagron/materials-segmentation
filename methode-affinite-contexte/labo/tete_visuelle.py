"""E102 : une petite tête, apprise sur de vraies photos étiquetées par matière (Apple DMS), sur un modèle visuel gelé.

La tête rend un vecteur z par jeton. La log-cote « même matière » de deux jetons vaut `biais - |zi - zj|²`, comme notre réseau.

python -m labo.tete_visuelle donnees <dossier> --images 8000 --validation 400 [--fils 32]
    Étiquettes DMS (CC BY-NC 4.0, 660 Mo) et photos Open Images (CC BY 2.0) à la taille des étiquettes. Reprenable.
python -m labo.tete_visuelle apprendre <dossier> <sortie.pt> --modele dinov3 --passes 3 --lot 8 --cote 768 --graine 1
    Entraînement en ligne, aucun descripteur sur disque. Journal dans <sortie>.json.
    --plus <dossier> [...] --part 0.5 [...] : part d'images prises dans chaque dossier de `labo.photos_simulees` (E104) ou de `labo.dumas` (E107).
python -m labo.tete_visuelle decrire <photos> <sortie> --tete <tete.pt> --image moyenne|base [--cote 1024]
    Comme `labo.visuel decrire` : un `<raster>.npz` avec `tete` [Nc, 32] et `biais`. Se note par `labo.visuel auc`.
"""

import argparse
import base64
import gzip
import io
import json
import math
import random
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy import ndimage
from torch import nn

from affinite_contexte.modele import _entropie, log_cotes
from labo.visuel import GRIS, MODELES, Crad, Dino, Neuf, aire, decrire_image, nom_objet, permettre

# Format et adresses : dépôt apple/ml-dms-dataset (prepare_images.py, check_images.py)
ETIQUETTES = "https://docs-assets.developer.apple.com/ml-research/datasets/dms/dms_v1_labels.zip"
PHOTOS = "https://open-images-dataset.s3.amazonaws.com/{Subset}/{ImageID}.jpg"  # copie à 1 024 px, à défaut Flickr (OriginalURL)
AGENT = {"User-Agent": "recherche-materiaux/1.0"}

# Numéros de `taxonomy.json` qui ne disent pas une matière : leurs pixels sont ignorés
IGNOREES = {
    0: "No label : rien n'est annoté", 22: "I cannot tell : inconnu", 28: "Not on list : matières mêlées sous un même numéro",
    54: "Bad polygon : annotation fausse", 55: "Multiple materials : plusieurs matières", 9: "Clutter : fouillis d'objets",
    1: "Animal skin : animal", 2: "Bone/teeth/horn : animal", 18: "Fur : animal", 21: "Hair : cheveux", 37: "Skin/lips : peau",
    16: "Foliage : feuillage", 17: "Food : nourriture", 15: "Fire : flamme, pas une surface", 38: "Sky : ciel",
    48: "Water : eau", 25: "Liquid, non-water : liquide", 23: "Ice : eau", 39: "Snow : eau",
    27: "Mirror : on y voit d'autres matières", 32: "Photograph/painting : image imprimée, support inconnu",
}
# Classes qui peuvent être une même matière : entre elles, une paire ne dit rien et ne compte pas, comme entre deux morceaux d'une même classe
VOISINES = {53: 52, 46: 7, 47: 30, 4: 30, 43: 44, 12: 44}  # bois d'arbre et bois, carrelage et céramique, papier peint, carton et papier, pierre brute, reconstituée et polie
PART_MORCEAU = 0.01  # une image est retenue si deux classes utiles y ont un morceau d'au moins cette part
PART_JETON = 0.9
TISSU = 13
JETONS, JETONS_VALIDATION = 1200, 400


def morceaux(etiquettes):
    """Carte des morceaux (composantes connexes d'une même classe utile, 0 ignoré) et classe de chaque morceau."""
    carte = np.zeros(etiquettes.shape, np.uint16)
    classes = [0]
    for c in np.unique(etiquettes):
        if int(c) in IGNOREES:
            continue
        compo, n = ndimage.label(etiquettes == c, structure=np.ones((3, 3)))
        carte[compo > 0] = compo[compo > 0] + len(classes) - 1
        classes += [int(c)] * n
    return carte, classes


def deux_classes(histogramme):
    """Tri grossier avant de lire la carte : deux classes utiles d'au moins la part d'un morceau."""
    seuil = PART_MORCEAU * sum(histogramme)
    return sum(v >= seuil for c, v in enumerate(histogramme) if c not in IGNOREES) >= 2


def assez_gros(carte, classes):
    aires = np.bincount(carte.ravel(), minlength=len(classes))[1:]
    return len({c for c, a in zip(classes[1:], aires) if a >= PART_MORCEAU * carte.size}) >= 2


# Les données


def lire_url(url, essais=4):
    """Les octets, ou None si l'adresse n'existe plus. Une panne passagère se retente puis remonte."""
    for i in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return None
            if e.code == 429 or i == essais - 1:  # 429 : Flickr demande d'arrêter, on n'insiste pas
                raise
        except OSError:
            if i == essais - 1:
                raise
        time.sleep(5 * 2**i)


def descripteur_rotation(rgb):
    """Celui de `check_images.py` (orientation du gradient sur 3 x 3 cases), sans opencv."""
    gris = Image.fromarray(rgb.astype(np.float32).mean(2), "F").resize((90, 90), Image.BOX)
    dx, dy = (ndimage.correlate1d(np.asarray(gris), [-1, 0, 1], axe, mode="mirror").reshape(3, 30, 3, 30).mean((1, 3)) for axe in (1, 0))
    return np.rad2deg(np.arctan2(dy, dx)) % 360


def ajuster(octets, x):
    """La photo à la taille et dans le sens des étiquettes, ou None si aucun quart de tour ne concorde."""
    try:
        im = np.asarray(Image.open(io.BytesIO(octets)).convert("RGB"))
    except OSError:
        return None
    W, H = x["width"], x["height"]
    meilleur, score = None, 0.0
    for k in (0, 1, 2, 3):
        a = np.ascontiguousarray(np.rot90(im, k))
        if abs((H / a.shape[0]) / (W / a.shape[1]) - 1) > 0.01:
            continue
        if a.shape[:2] != (H, W):
            a = np.asarray(Image.fromarray(a).resize((W, H), Image.BICUBIC))
        ecart = np.abs((descripteur_rotation(a) - np.asarray(x["rotation_descriptor"]) + 180) % 360 - 180)
        if ecart.max() <= 30 and (ecart <= 5).mean() > score:
            meilleur, score = a, (ecart <= 5).mean()
    return meilleur if score >= 0.5 else None


def ecrire(chemin, image, **options):
    partiel = chemin.with_name(f"partiel_{chemin.name}")
    image.save(partiel, **options)
    partiel.replace(chemin)


def preparer(x, dossier, lire_etiquettes):
    """Photo et morceaux d'une image. Rend son entrée de liste, une raison de refus définitif, ou None après une panne."""
    nom = x["id"]
    photo, carte_f = dossier / "photos" / f"{nom}.jpg", dossier / "morceaux" / f"{nom}.png"
    carte, classes = morceaux(np.asarray(Image.open(io.BytesIO(lire_etiquettes(x["label_path"])))))
    if not assez_gros(carte, classes):
        return "morceaux trop petits"
    if not (photo.exists() and carte_f.exists()):
        meta = x["openimages_metadata"]
        rgb = None
        for url in (PHOTOS.format(**meta), meta["OriginalURL"]):
            try:
                octets = lire_url(url)
            except OSError as e:
                print(nom, "panne", e, flush=True)
                return None
            rgb = None if octets is None else ajuster(octets, x)
            if rgb is not None:
                break
        if rgb is None:
            return "photo disparue ou différente"
        ecrire(carte_f, Image.fromarray(carte))
        ecrire(photo, Image.fromarray(rgb), quality=95)
    return {"id": nom, "classes": classes}


def telecharger_etiquettes(chemin):
    if chemin.exists():
        return
    partiel = chemin.with_suffix(".partiel")
    deja = partiel.stat().st_size if partiel.exists() else 0
    demande = urllib.request.Request(ETIQUETTES, headers=AGENT | ({"Range": f"bytes={deja}-"} if deja else {}))
    with urllib.request.urlopen(demande, timeout=60) as r, partiel.open("ab" if r.status == 206 else "wb") as f:
        while bloc := r.read(1 << 20):
            f.write(bloc)
    zipfile.ZipFile(partiel).close()  # un fichier tronqué n'a pas d'index
    partiel.replace(chemin)


def donnees(a):
    for d in ("photos", "morceaux"):
        (a.dossier / d).mkdir(parents=True, exist_ok=True)
    telecharger_etiquettes(a.dossier / "etiquettes.zip")
    z, verrou = zipfile.ZipFile(a.dossier / "etiquettes.zip"), threading.Lock()

    def lire(chemin):
        with verrou:
            return z.read(f"DMS_v1/{chemin}")

    infos = json.loads(gzip.decompress(lire("info.json.gz")))
    refus_f = a.dossier / "refus.json"
    refus = json.loads(refus_f.read_text()) if refus_f.exists() else {}
    liste = {}
    with ThreadPoolExecutor(a.fils) as fils:
        for decoupe, n in (("train", a.images), ("validation", a.validation)):
            # tri grossier sur l'histogramme, avant de lire la carte
            candidats = [x for x in sorted(infos, key=lambda x: x["id"]) if x["split"] == decoupe and deux_classes(x["label_histogram"])]
            random.Random(f"{a.graine}-{decoupe}").shuffle(candidats)
            gardes, i = [], 0
            while len(gardes) < n and i < len(candidats):
                paquet = candidats[i:i + min(n - len(gardes), 500)]
                i += len(paquet)
                essayer = [x for x in paquet if str(x["id"]) not in refus]
                for x, r in zip(essayer, fils.map(lambda x: preparer(x, a.dossier, lire), essayer)):
                    if isinstance(r, str):
                        refus[str(x["id"])] = r
                    elif r:
                        gardes.append(r)
                refus_f.write_text(json.dumps(refus))
                print(decoupe, len(gardes), "gardées sur", i, "essayées", flush=True)
            liste[decoupe] = gardes
    (a.dossier / "liste.json").write_text(json.dumps(liste))


# Les variantes


def voisins(carte, rng):
    """2 à 6 morceaux qui se touchent (à une douzaine de pixels près), ou None."""
    petite = carte[::4, ::4]
    aires = np.bincount(petite.ravel())
    gros = np.flatnonzero(aires >= 0.005 * petite.size)
    gros = gros[gros > 0]
    if len(gros) < 2:
        return None
    pris, voulu = [int(rng.choice(gros))], int(rng.integers(2, 7))
    while len(pris) < voulu:
        dedans = np.isin(petite, pris)
        bord = ndimage.binary_dilation(dedans, iterations=3) & ~dedans
        autour = np.intersect1d(petite[bord], gros)
        if not len(autour):
            break
        pris.append(int(rng.choice(autour)))
    return pris if len(pris) >= 2 else None


def semis(h, w, rng, centre=None):
    """De petites formes semées (E136) : pastilles, carrés ou tirets, au hasard ou en grille, dans une région ou partout. Masque [h, w]."""
    m, d = np.zeros((h, w), bool), max(h, w)
    r = rng.uniform(0.02, 0.05) * d
    pas, angle = r * rng.uniform(3, 7), rng.uniform(0, math.pi)
    allonge = rng.uniform(1.5, 4) if rng.random() < 0.3 else 1.0
    carre, grille = rng.random() < 0.3, rng.random() < 0.5
    cy, cx = centre if centre is not None else (rng.uniform(0, h), rng.uniform(0, w))
    portee = rng.uniform(0.25, 1.2) * d
    n = int(2 * d / pas) + 1
    i, j = (t.ravel() - n / 2 for t in np.mgrid[:n, :n].astype(float))
    if grille:
        u, v = i * pas, (j + 0.5 * (i % 2)) * pas
    else:
        u, v = (rng.uniform(-n / 2, n / 2, (2, n * n)) * pas)
    c, s = math.cos(angle), math.sin(angle)
    for a, b in zip(cy + c * u + s * v, cx - s * u + c * v):
        if math.hypot(a - cy, b - cx) > portee:
            continue
        e = r * allonge * 1.5 + 2
        y0, y1, x0, x1 = max(0, int(a - e)), min(h, int(a + e) + 1), max(0, int(b - e)), min(w, int(b + e) + 1)
        if y0 >= y1 or x0 >= x1:
            continue
        y, x = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        p, q = (c * (y - a) - s * (x - b)) / (r * allonge), (s * (y - a) + c * (x - b)) / r
        m[y0:y1, x0:x1] |= (np.maximum(np.abs(p), np.abs(q)) if carre else np.hypot(p, q)) < rng.uniform(0.8, 1.2)
    return m


def zones(h, w, rng):
    """2 à 6 zones de forme lisse : demi-plans, bandes et taches. Une fois sur sept, un semis de petites formes par-dessus."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    carte = np.zeros((h, w), np.uint8)
    for i in range(1, int(rng.integers(2, 7))):
        forme = rng.integers(3)
        cy, cx = rng.uniform(0, h), rng.uniform(0, w)
        angle = rng.uniform(0, 2 * math.pi)
        if forme < 2:
            d = (x - cx) * math.cos(angle) + (y - cy) * math.sin(angle)
            dedans = d > 0 if forme == 0 else np.abs(d) < rng.uniform(0.04, 0.2) * max(h, w)
        else:
            bruit = Image.fromarray(rng.standard_normal((6, 6)).astype(np.float32)).resize((w, h), Image.BICUBIC)
            dedans = np.hypot(x - cx, y - cy) < rng.uniform(0.1, 0.35) * max(h, w) * (1 + 0.35 * np.asarray(bruit))
        carte[dedans] = i
    if rng.random() < 0.15:
        carte[semis(h, w, rng)] = 7
    return carte


def recolorer(rgb, rng):
    """Chaque zone reçoit une exposition et un gain par canal, appliqués en linéaire."""
    carte = zones(*rgb.shape[:2], rng)
    n = int(carte.max()) + 1
    gains = np.clip(np.exp(rng.normal(0, 0.35, (n, 1)) + rng.normal(0, 0.35, (n, 3))), 0.3, 3)
    v = np.arange(256) / 255
    lineaire = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    x = np.clip(lineaire[None, :, None] * gains[:, None], 0, 1)  # table [zone, valeur, canal]
    table = np.round(255 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)).astype(np.uint8)
    return table[carte[..., None], rgb, np.arange(3)]


def varier(rgb, carte, cote, rng, detourage=0.5, couleur=0.5, miroir=0.5, echelle=(0.5, 2.0), objet=False):
    """Photo et morceaux transformés pareil, sur une toile [cote, cote]. Les numéros de morceaux ne changent jamais.

    `objet` : la photo est déjà un objet détouré, il garde trois fois sur quatre toutes ses matières et remplit la toile.
    """
    gris = round(GRIS * 255)
    detoure = False
    if objet:
        pris = voisins(carte, rng) if rng.random() < 0.25 else None
        pris = pris or [int(m) for m in np.unique(carte[carte > 0])]
    else:
        pris = voisins(carte, rng) if rng.random() < detourage else None
    if pris:
        dedans = np.isin(carte, pris)
        y, x = np.nonzero(dedans)
        cadre = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
        rgb = np.where(dedans[..., None], rgb, gris).astype(np.uint8)[cadre]
        carte = np.where(dedans, carte, 0)[cadre]
        s, detoure = cote * rng.uniform(0.5, 1) / max(carte.shape), True
    else:
        s = math.exp(rng.uniform(math.log(echelle[0]), math.log(echelle[1])))
    # recadrage dans la photo d'origine, puis mise à l'échelle
    h, w = (min(n, math.ceil(cote / s)) for n in carte.shape)
    y0, x0 = (int(rng.integers(n - k + 1)) for n, k in zip(carte.shape, (h, w)))
    h2, w2 = (max(1, min(cote, round(k * s))) for k in (h, w))
    rgb = np.asarray(Image.fromarray(rgb[y0:y0 + h, x0:x0 + w]).resize((w2, h2), Image.BILINEAR))
    carte = np.asarray(Image.fromarray(carte[y0:y0 + h, x0:x0 + w].astype(np.int32)).resize((w2, h2), Image.NEAREST))
    py, px = (int(rng.integers(cote - k + 1)) for k in (h2, w2))  # tiré avant les couleurs : la géométrie n'en dépend pas
    if rng.random() < miroir:
        rgb, carte = rgb[:, ::-1], carte[:, ::-1]
    if rng.random() < couleur:
        nouveau = recolorer(rgb, rng)
        rgb = np.where(carte[..., None] > 0, nouveau, rgb) if detoure else nouveau  # le fond détouré reste gris
    toile = np.full((cote, cote, 3), gris, np.uint8)
    numeros = np.zeros((cote, cote), np.int32)
    toile[py:py + h2, px:px + w2] = rgb
    numeros[py:py + h2, px:px + w2] = carte
    return toile, numeros


def jetons(numeros, pas):
    """Le morceau de chaque jeton s'il couvre au moins 90 % de son carré, sinon 0."""
    gh, gw = (n // pas for n in numeros.shape)
    blocs = np.sort(numeros[: gh * pas, : gw * pas].reshape(gh, pas, gw, pas).transpose(0, 2, 1, 3).reshape(gh * gw, -1), 1)
    median = blocs[:, blocs.shape[1] // 2]  # une valeur à plus de 50 % est forcément la médiane
    return np.where((blocs == median[:, None]).mean(1) >= PART_JETON, median, 0)


def echantillon(e, rng, n):
    """Au plus `n` jetons étiquetés, à parts aussi égales que possible entre les morceaux."""
    listes = sorted((np.flatnonzero(e == m) for m in np.unique(e[e > 0])), key=len)
    pris = []
    for i, liste in enumerate(listes):
        k = min(len(liste), (n - sum(map(len, pris))) // (len(listes) - i))
        pris.append(rng.choice(liste, k, replace=False))
    return np.concatenate(pris) if pris else np.zeros(0, np.int64)


class Photos(torch.utils.data.Dataset):
    """`ordre` : couples (entrée de la liste, graine). Rend la toile et les jetons tirés (position -1 au-delà)."""

    def __init__(self, dossier, ordre, cote, pas, n, **variantes):
        self.dossier, self.ordre, self.cote, self.pas, self.n, self.variantes = dossier, ordre, cote, pas, n, variantes

    def __len__(self):
        return len(self.ordre)

    def __getitem__(self, i):
        entree, graine = self.ordre[i]
        rng = np.random.default_rng(graine)
        dossier = Path(entree.get("dossier", self.dossier))
        rgb = np.asarray(Image.open(dossier / "photos" / f"{entree['id']}.jpg").convert("RGB"))
        carte = np.asarray(Image.open(dossier / "morceaux" / f"{entree['id']}.png"))
        toile, numeros = varier(rgb, carte, self.cote, rng, objet=entree.get("objet", "dossier" in entree), **self.variantes)
        e = jetons(numeros, self.pas)
        pris = echantillon(e, rng, self.n)
        ou, m, c = np.full(self.n, -1), np.zeros(self.n, np.int64), np.zeros(self.n, np.int64)
        ou[: len(pris)], m[: len(pris)] = pris, e[pris]
        c[: len(pris)] = np.asarray([VOISINES.get(k, k) for k in entree["classes"]])[e[pris]]
        return torch.from_numpy(toile.copy()).permute(2, 0, 1), torch.from_numpy(ou), torch.from_numpy(m), torch.from_numpy(c)


# La tête


class Tete(nn.Module):
    def __init__(self, dims, large=256, sortie=32):
        super().__init__()
        self.dims = list(dims)
        self.projections = nn.ModuleList(nn.Linear(d, large) for d in self.dims)
        self.mlp = nn.Sequential(nn.GELU(), nn.Linear(len(self.dims) * large, large), nn.GELU(), nn.Linear(large, sortie))
        self.biais = nn.Parameter(torch.tensor(2.0))  # même formule que le réseau : il faut un biais nettement positif

    def forward(self, couches):
        """Une liste de tableaux [..., D] par couche donne z [..., 32]."""
        return self.mlp(torch.cat([p(F.layer_norm(c.float(), c.shape[-1:])) for p, c in zip(self.projections, couches)], -1))


def paires_voulues(e, c, lieu=None, pres=0):
    """Les paires qui comptent : tout sauf soi-même et deux morceaux d'une même classe.

    `pres` (E107) : dans un morceau de tissu, seules les paires à moins de `pres` jetons disent « même matière ». Un morceau « tissu » de DMS réunit
    souvent une chemise et un pantalon qui se touchent. `lieu` [n, 2] : ligne et colonne de chaque jeton."""
    w = (c[:, None] != c[None]) | (e[:, None] == e[None])
    if pres:
        t = c == TISSU
        w &= ~(t[:, None] & t[None]) | ((lieu[:, None] - lieu[None]).abs().amax(-1) <= pres)
    return w.fill_diagonal_(False)


def pieces(e, lieu):
    """Numéro de pièce de chaque jeton : une composante connexe (à un jeton près) des jetons d'un même morceau."""
    e, lieu = e.cpu().numpy(), lieu.cpu().numpy()
    grille = np.zeros(lieu.max(0) + 2, np.int64)
    grille[lieu[:, 0], lieu[:, 1]] = e
    sortie, n = np.zeros(len(e), np.int64), 0
    for m in np.unique(e):
        plein = ndimage.binary_dilation(grille == m, np.ones((3, 3)))  # les jetons sont tirés au hasard : on comble les trous d'un jeton
        compo, k = ndimage.label(plein, np.ones((3, 3)))
        ici = e == m
        sortie[ici] = compo[lieu[ici, 0], lieu[ici, 1]] + n
        n += k
    return sortie


def perte_image(z, e, c, biais, lieu=None, pres=0, entre_pieces=0.0, plages=None):
    """`plages` (E120) : numéro de plage de couleur de chaque jeton. Deux plages d'une même matière comptent alors comme deux pièces. `entre_pieces` (E110) : part des paires « même matière » donnée à celles de deux pièces qui ne se touchent pas, quand l'image en a."""
    w = paires_voulues(e, c, lieu, pres).float()
    if entre_pieces:
        q = torch.as_tensor(pieces(e, lieu), device=e.device)
        if plages is not None:
            q = q * 256 + plages
        meme, autre_piece = (e[:, None] == e[None]) & (w > 0), q[:, None] != q[None]
        dedans, entre = (meme & ~autre_piece).sum(), (meme & autre_piece).sum()
        if dedans and entre:
            w = torch.where(meme & autre_piece, w * (entre_pieces / (1 - entre_pieces) * dedans / entre).clamp(1, 20), w)
    return _entropie(log_cotes(z, z, biais), e, w)


@torch.no_grad()
def lire_jetons(modele, toiles, ou, dev):
    """Les jetons tirés de chaque image : une liste par image de tableaux [n, D] par couche."""
    x = toiles.to(dev).float() / 255
    with torch.autocast("cuda", torch.bfloat16, enabled=dev.startswith("cuda")):
        cartes = modele.lot(x)
    plats = [c.flatten(2).transpose(1, 2) for c in cartes]
    return [[p[i][o[o >= 0].to(dev)].float() for p in plats] for i, o in enumerate(ou)]


@torch.no_grad()
def valider(tete, lot, dev):
    """Perte, exactitude équilibrée au seuil zéro et aire sous la courbe, moyennées par image."""
    pertes, exactes, aires = [], [], []
    for couches, e, c in lot:
        e, c = e.to(dev), c.to(dev)
        z = tete([t.to(dev) for t in couches])
        s = log_cotes(z, z, tete.biais)
        w = paires_voulues(e, c)
        if not w.any():
            continue
        meme = (e[:, None] == e[None]) & w
        autre = ~(e[:, None] == e[None]) & w
        pertes.append(float(_entropie(s, e, w.float())))
        if meme.any() and autre.any():
            exactes.append(0.5 * float((s[meme] > 0).float().mean() + (s[autre] <= 0).float().mean()))
            aires.append(aire((-s[meme]).float().cpu().numpy(), (-s[autre]).float().cpu().numpy()))
    return {nom: float(np.mean(v)) if v else None for nom, v in (("perte", pertes), ("exactitude", exactes), ("aire", aires))}


def entrainer(dossier, sortie, modele, nom_modele, passes=3, lot=8, cote=768, graine=1, dev="cuda", ouvriers=14, taux=1e-3, tous_les=100, plus=(), part=(), pres=0, n_validation=400, entre_pieces=0.0):
    torch.manual_seed(graine)
    liste = json.loads((dossier / "liste.json").read_text())
    cote = cote // modele.pas * modele.pas
    rng = np.random.default_rng(graine)
    ordre = [(liste["train"][i], (graine, p, int(i))) for p in range(passes) for i in rng.permutation(len(liste["train"]))]
    # à durée égale : une part des photos est remplacée par des images d'autres jeux, une sur dix n'ayant qu'une matière
    assert len(plus) == len(part) and sum(part) <= 1
    tirage, bas = rng.random(len(ordre)), 0.0
    for k, (dossier_plus, q) in enumerate(zip(plus, part)):
        autres = json.loads((dossier_plus / "liste.json").read_text())
        groupes = [[x for x in autres if (x["matieres"] >= 2) == g] for g in (True, False)]
        for i in np.flatnonzero((tirage >= bas) & (tirage < bas + q)):
            g = groupes[0] if not groupes[1] or rng.random() < 0.9 else groupes[1]
            ordre[i] = (g[int(rng.integers(len(g)))], (graine, 7 + k, int(i)))
        bas += q
    charger = lambda jeu, n: torch.utils.data.DataLoader(jeu, batch_size=n, num_workers=ouvriers)

    # validation : les jetons sont lus une fois et gardés en mémoire, sur les photos telles quelles puis variées
    validation = {}
    for nom, variantes in (("brute", dict(detourage=0, couleur=0, miroir=0, echelle=(1, 1))), ("variee", {})):
        jeu = Photos(dossier, [(x, (graine, 10**6, i)) for i, x in enumerate(liste["validation"][:n_validation])], cote, modele.pas,
                     JETONS_VALIDATION, **variantes)
        validation[nom] = []
        for toiles, ou, e, c in charger(jeu, lot):
            for i, couches in enumerate(lire_jetons(modele, toiles, ou, dev)):
                n = len(couches[0])
                validation[nom].append(([t.half().cpu() for t in couches], e[i, :n], c[i, :n]))

    donnees_ = charger(Photos(dossier, ordre, cote, modele.pas, JETONS), lot)
    tete = opt = None
    total = len(donnees_)
    chauffe = max(1, min(200, total // 10))
    journal, cumul, t0 = [], [], time.time()
    sortie.parent.mkdir(parents=True, exist_ok=True)
    for etape, (toiles, ou, e, c) in enumerate(donnees_, 1):
        lus = lire_jetons(modele, toiles, ou, dev)
        if tete is None:
            tete = Tete([t.shape[1] for t in lus[0]]).to(dev)
            poids = [p for n, p in tete.named_parameters() if n != "biais"]
            opt = torch.optim.AdamW([{"params": poids, "weight_decay": 0.05, "facteur": 1},
                                     {"params": [tete.biais], "weight_decay": 0.0, "facteur": 10}], lr=taux)  # le biais a du chemin
        for g in opt.param_groups:
            g["lr"] = taux * g["facteur"] * min(etape / chauffe, 0.5 * (1 + math.cos(math.pi * max(0, etape - chauffe) / max(1, total - chauffe))))
        pertes = []
        for i, couches in enumerate(lus):
            n = len(couches[0])
            ei, ci = e[i, :n].to(dev), c[i, :n].to(dev)
            lieu = torch.stack([ou[i, :n] // (cote // modele.pas), ou[i, :n] % (cote // modele.pas)], 1).to(dev)  # les `n` premiers sont les jetons tirés
            if paires_voulues(ei, ci, lieu, pres).any():
                pertes.append(perte_image(tete(couches), ei, ci, tete.biais, lieu, pres, entre_pieces))
        if pertes:
            perte = torch.stack(pertes).mean()
            opt.zero_grad()
            perte.backward()
            torch.nn.utils.clip_grad_norm_(tete.parameters(), 1.0)
            opt.step()
            cumul.append(perte.detach())
        if etape % tous_les == 0 or etape == total:
            ligne = {"etape": etape, "sur": total, "secondes": round(time.time() - t0, 1),
                     "perte": float(torch.stack(cumul).mean()) if cumul else None, "biais": tete.biais.item(),
                     **{f"validation_{n}": valider(tete, v, dev) for n, v in validation.items()}}
            cumul = []
            journal.append(ligne)
            print(json.dumps(ligne), flush=True)
            sortie.with_suffix(".json").write_text(json.dumps(journal, indent=1))
            torch.save({"tete": tete.state_dict(), "dims": tete.dims, "modele": nom_modele, "cote": cote, "graine": graine, "plus": [str(x) for x in plus], "part": list(part), "pres": pres, "entre_pieces": entre_pieces,
                        "etape": etape}, sortie)
    return journal


def charger_modele(nom, dev):
    return {"crad": Crad, "neuf": Neuf}.get(nom, Dino)(nom, dev)


def apprendre(a):
    entrainer(a.dossier, a.sortie, charger_modele(a.modele, a.dev), a.modele, a.passes, a.lot, a.cote, a.graine, a.dev, a.ouvriers, plus=a.plus, part=a.part, pres=a.pres, tous_les=a.tous_les, n_validation=a.n_validation, entre_pieces=a.entre_pieces)


class Enveloppe:
    """Le modèle gelé suivi de la tête, à la façon attendue par `decrire_image`."""

    noms = ["tete"]

    def __init__(self, modele, tete):
        self.modele, self.tete, self.pas = modele, tete, modele.pas

    def __call__(self, x):
        cartes = self.modele(x)
        with torch.autocast("cuda", enabled=False):
            return [self.tete([c.permute(1, 2, 0) for c in cartes]).permute(2, 0, 1)]


def decrire(a):
    fichiers = sorted(a.photos.glob("*__*.npz"))
    assert fichiers, f"aucune photo dans {a.photos}"
    for f in fichiers:
        permettre(nom_objet(f.stem)[0], a.preuve_finale)
    poids = torch.load(a.tete, map_location="cpu", weights_only=True)
    tete = Tete(poids["dims"])
    tete.load_state_dict(poids["tete"])
    modele = Enveloppe(charger_modele(poids["modele"], a.dev), tete.eval().to(a.dev))
    a.sortie.mkdir(parents=True, exist_ok=True)
    for f in fichiers:
        with np.load(f) as z:
            masque, forme, cellules = z["masque"], z["forme"], z["cellules"].astype(np.int64)
        rgb = np.asarray(Image.open(f.with_name(f"{f.stem}_{a.image}.png")).convert("RGB"))
        v, = decrire_image(modele, rgb, masque, forme, cellules, a.cote, a.dev)
        np.savez(a.sortie / f.name, tete=v, biais=np.float32(tete.biais.item()))
        print(f.stem, v.shape, flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    a = s.add_parser("donnees")
    a.add_argument("dossier", type=Path)
    a.add_argument("--images", type=int, default=8000)
    a.add_argument("--validation", type=int, default=400)
    a.add_argument("--fils", type=int, default=32)
    a.add_argument("--graine", type=int, default=1)
    a.set_defaults(faire=donnees)
    b = s.add_parser("apprendre")
    b.add_argument("dossier", type=Path)
    b.add_argument("sortie", type=Path)
    b.add_argument("--modele", choices=list(MODELES), default="dinov3")
    b.add_argument("--passes", type=int, default=3)
    b.add_argument("--lot", type=int, default=8)
    b.add_argument("--cote", type=int, default=768)
    b.add_argument("--graine", type=int, default=1)
    b.add_argument("--ouvriers", type=int, default=14)
    b.add_argument("--plus", type=Path, nargs="*", default=[])
    b.add_argument("--part", type=float, nargs="*", default=[])
    b.add_argument("--tous_les", type=int, default=100, help="pas entre deux validations")
    b.add_argument("--n_validation", type=int, default=400)
    b.add_argument("--entre_pieces", type=float, default=0.0)
    b.add_argument("--pres", type=int, default=0, help="E107 : distance, en jetons, au-delà de laquelle deux points d'un même morceau de tissu ne disent plus rien")
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=apprendre)
    c = s.add_parser("decrire")
    c.add_argument("photos", type=Path)
    c.add_argument("sortie", type=Path)
    c.add_argument("--tete", type=Path, required=True)
    c.add_argument("--image", choices=["moyenne", "base"], required=True)
    c.add_argument("--cote", type=int, default=1024)
    c.add_argument("--dev", default="cuda")
    c.add_argument("--preuve_finale", action="store_true")
    c.set_defaults(faire=decrire)
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()

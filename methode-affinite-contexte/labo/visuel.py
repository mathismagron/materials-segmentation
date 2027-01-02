"""E098 : des descripteurs visuels gelés, appris sur de vraies photos, séparent-ils les matières de nos objets réels ?

python -m labo.visuel photo <rasters de labo.refs> <photos> --lot jeu:tier:poses:objet[,objet] [--preuve_finale]
    Sur la machine (données et `embreex`). Par pose, `<raster>_moyenne.png`, `<raster>_base.png` et `<raster>.npz` qui dit le cadre.
python -m labo.visuel decrire <photos> <descripteurs> --modele crad|dinov3|dinov2|dinov2s --image moyenne|base [--cote 1024] [--dev cuda]
    `<raster>.npz` : un tableau float16 [Nc, D] par couche, dans l'ordre de `x[:, masque]` du raster.
python -m labo.visuel auc <descripteurs> <rasters> <racine de la vérité> --sortie <json> [--z <dossier>]
    Aire sous la courbe « même matière contre autre matière » des distances. La racine de la vérité contient `<jeu>/<objet>/verite`.
    Il faut le paquet `donnees` dans `PYTHONPATH`. La vérité ne va pas sur la machine.

Objets permis : ceux de développement (`PERMIS`). straw_hat est refusé sans `--preuve_finale`. sneakers a deux zones, voir `labo.reel.zones`.
"""

import argparse
import json
import os
import re
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy import ndimage
from scipy.stats import rankdata
from torch import nn

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.descripteurs import eclairement
from affinite_contexte.extraction import SATURATION, _eclaires
from affinite_contexte.garde import GARDE_VERITE

DEV2 = ("d01_masque", "d02_theiere", "d03_perceuse", "d04_sac", "d05_bouilloire", "d06_lanterne", "d07_montre", "d08_tambour", "d09_radio", "d10_manette", "d11_bougeoir", "d12_jarre")
PERMIS = ("moka_pot", "minotaur", "buddha", "sneakers", "plate", "Shoe", "Moulage", *DEV2)  # développement seulement, jamais l'entraînement. `sneakers` et `plate` depuis E111
# Scènes réalistes du banc (E156), vérité exacte : lues pour noter une chaîne déjà figée, jamais pour apprendre ni pour régler. Elles ont guidé t09 à t13 (E001 à E060), pas les têtes visuelles, les pièces ni la trame.
# Rien à voir avec les lots fermés (30001 à 30999, `verdict-affinite`, `verdict2-affinite`), que `garde.py` refuse toujours.
BANC = ("s10_sneaker", "s12_montre", "s13_moulin_cafe", "s14_polaroid")
# Scènes paramétriques du banc : formes et matières au hasard, sans objet à reconnaître. Lues pour juger seulement : un avis qui récite le type d'objet ne peut pas y gagner (E255)
SANS_SENS = ("s01_sphere_coupee", "s02b_tache_10", "s02c_bande", "s03_croisement", "s04_facettes", "s06a_reflets", "s06b_rugosite_variable", "s07_bol")
DEV3 = ("e01_basket_basse", "e02_bottine", "e03_running", "e04_montante_toile", "e05_metre_ruban", "e06_besace", "e07_balance", "e08_appareil_photo", "e09_jeep", "e10_lampe")  # dix scènes neuves, faites sans voir nos cartes, pour choisir la chaîne finale (`dev3/`)
FINALE = "straw_hat"
# OpenIllumination (`labo.reel.openillum libre`, jeu `openillum_libre`) : aucune vérité, lus seulement pour voir
OPENILLUM = tuple(f"obj_{x}" for x in ("01_egg", "03_pumpkin", "04_dolphin", "05_hedgehog", "07_pumpkin2", "09_ball", "10_pumpkin3",
                                       "11_pine", "12_pine2", "13_mushroom", "14_basketball", "15_pumpkin4", "17_pumpkin5", "19_cylinder"))
if os.environ.get("PREUVES_OUVERTES") == "chaine figee":  # les deux preuves de la cinquième phase, lues une seule fois une fois la chaîne figée. Refusées partout ailleurs
    OPENILLUM += ("obj_16_friends_cup", "obj_18_fabric_hat")
# juge230 (E230, `labo/juge230.py`) : c01 à c12 pour le développement, c13 à c24 scellées. La fin du nom dit l'appareil : a, b, ou une lettre par réglage changé
JUGE230 = re.compile(r"c(\d\d)(a|b|_x[ab]{4})")


def juge230(objet):
    """Vrai si l'objet est une chaussure de juge230 que l'on peut lire. Une scellée est refusée sans PREUVES_OUVERTES="juge230"."""
    m = JUGE230.fullmatch(objet)
    if m and 13 <= int(m[1]) <= 24 and os.environ.get("PREUVES_OUVERTES") != "juge230":
        raise SystemExit(f"{objet} est une chaussure scellée de juge230 : refusée sans PREUVES_OUVERTES=\"juge230\"")
    return bool(m) and 1 <= int(m[1]) <= 24


BANC258 = re.compile(r"b9[5-8]\d{3}")  # E268, `labo/jumeaux/banc.py` : chaussures simulées aux vraies matières mesurées, graines de contrôle 95000 à 98999


A_VOIR = ("rock", "lego")  # deux objets de MARTINE sans annotation, lus une fois par la chaîne finale, à l'œil (E221)
GRIS = 0.5
COS_BIEN = 0.3     # une lampe est bien orientée pour un pixel au-dessus de ce cosinus
ECLAIRE_MIN = 0.1  # lampes écartées de la moyenne : éclairement moyen sous cette part du plus fort
QUANTILE = 0.4
CELLULES_PAR_MATIERE = 20
MODELES = {
    "crad": ("nvidia/C-RADIOv4-H", "0057b339059c0b9e1b4ba996f975410ebbfdfcc8"),
    "dinov3": ("facebook/dinov3-vitl16-pretrain-lvd1689m", None),  # accès donné au groupe le 2026-12-27, jeton dans HF_TOKEN
    "dinov3x": ("facebook/dinov3-vitl16-pretrain-lvd1689m", None),  # le même, avec deux couches basses en plus, où une trame fine se lit mieux (E114)
    "dinov3h": ("facebook/dinov3-vith16plus-pretrain-lvd1689m", None),
    "dinov2": ("facebook/dinov2-with-registers-large", None),
    "dinov2s": ("facebook/dinov2-with-registers-small", None),
    "neuf": (None, None),  # témoin sans rien de pré-entraîné (E125)
}


def permettre(objet, preuve_finale=False):
    if objet == FINALE and not preuve_finale:
        raise SystemExit(f"{FINALE} est gardé pour la preuve finale : refusé sans --preuve_finale")
    if objet not in (*PERMIS, *OPENILLUM, *BANC, *SANS_SENS, *DEV3, *A_VOIR, FINALE) and not juge230(objet) and not BANC258.fullmatch(objet):
        raise SystemExit(f"objet non permis : {objet} (permis : {', '.join(PERMIS)})")


def nom_objet(raster):
    """`minotaur_d8_p09_v8__0` donne (minotaur, d8, 9)."""
    objet, tier, pose, _ = raster.split("__")[0].rsplit("_", 3)
    return objet, tier, int(pose[1:])


# Les deux images


def quantile_valide(v, ok, q):
    """Quantile `q` le long de l'axe 1 de `v` [N, L, 3], sur les seules lampes `ok` [N, L]. Au moins une par ligne."""
    v = np.sort(np.where(ok[..., None], v, np.inf), axis=1)
    rang = q * (ok.sum(1) - 1)
    bas = np.floor(rang).astype(int)
    haut = np.ceil(rang).astype(int)
    a, b = (np.take_along_axis(v, i[:, None, None], 1)[:, 0] for i in (bas, haut))
    return a + (rang - bas)[:, None] * (b - a)


def srgb(lineaire, masque):
    """sRGB 8 bits avec une seule exposition (quantile 0,97 de la luminance ramené à 0,9), fond gris."""
    expo = 0.9 / max(float(np.quantile(lineaire[masque].mean(-1), 0.97)), 1e-12)
    x = np.clip(lineaire * expo, 0, 1)
    x = np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)
    x = np.where(masque[..., None], x, GRIS)
    return np.round(x * 255).astype(np.uint8), expo


def images_de(scene, ref, place, bloc=50_000):
    """Les images linéaires `moyenne` et `base` sur le cadre des cellules [h q, w q, 3], et le masque des pixels."""
    h, w, q = (int(v) for v in place["forme"])
    y0, x0 = (int(v) for v in place["origine"])
    hauteur, largeur = scene.taille(ref)
    y1, x1 = min(y0 + h * q, hauteur), min(x0 + w * q, largeur)
    masque = np.zeros((h * q, w * q), bool)
    masque[: y1 - y0, : x1 - x0] = scene.masque(ref)[y0:y1, x0:x1]
    py, px = np.nonzero(masque)
    d = scene.directions(ref, px + x0, py + y0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    face, t = scene.rayons.premier(np.broadcast_to(scene.C[ref], d.shape), d)
    touche = face >= 0
    P = scene.C[ref] + d[touche] * t[touche, None]
    N = scene.rayons.normales(face[touche])
    N[(N * d[touche]).sum(1) > 0] *= -1

    pile, brut = scene.pile(ref, (y0, y1, x0, x1))
    pile = np.clip(pile[:, py, px], 0, None) / echelle_rvb().astype(np.float32)  # [L, Np, 3]
    non_sature = brut[:, py, px].T < SATURATION
    del brut
    ok = _eclaires(scene, ref, P, N) & non_sature[touche]
    sources, axes = scene.leds_monde(ref)
    Lp, La = torch.as_tensor(np.array(sources), dtype=torch.float64), torch.as_tensor(np.array(axes), dtype=torch.float64)
    mu, I0 = (torch.as_tensor(np.asarray(scene.leds[c]), dtype=torch.float64) for c in ("mu", "I0"))
    presentes = ~np.asarray(scene.exclues[ref])
    somme_e = np.zeros(len(presentes))
    base = np.zeros((len(P), 3), np.float32)
    Y = pile[:, touche].transpose(1, 0, 2)
    for i in range(0, len(P), bloc):
        s = slice(i, i + bloc)
        l, e = eclairement(torch.as_tensor(P[s]), Lp, La, mu, I0)
        cos = (l * torch.as_tensor(N[s])[:, None]).sum(-1).numpy()
        e = e.numpy()
        somme_e += (e * np.clip(cos, 0, None)).sum(0)
        # les lampes bien orientées, à défaut (moins de 3) toutes les éclairantes, à défaut toutes les présentes
        o = ok[s] & (cos >= COS_BIEN)
        o = np.where((o.sum(1) >= 3)[:, None], o, ok[s])
        for secours in (presentes & (cos > 0.02), np.broadcast_to(presentes, o.shape)):
            o = np.where(o.any(1)[:, None], o, secours)
        v = (Y[s] / (e * np.clip(cos, 0.02, None))[..., None]).astype(np.float32)
        base[s] = np.pi * quantile_valide(v, o, QUANTILE)

    moyen_e = somme_e / max(len(P), 1) * presentes
    gardees = np.flatnonzero(moyen_e > ECLAIRE_MIN * moyen_e.max())
    moyenne = sum(pile[j] / moyen_e[j] for j in gardees) / len(gardees)

    sorties = {}
    im = np.zeros((*masque.shape, 3), np.float32)
    im[py, px] = moyenne
    sorties["moyenne"] = im
    connu = np.zeros(masque.shape, bool)
    connu[py[touche], px[touche]] = True
    im = np.zeros((*masque.shape, 3), np.float32)
    im[py[touche], px[touche]] = base
    proche = ndimage.distance_transform_edt(~connu, return_distances=False, return_indices=True)
    sorties["base"] = im[tuple(proche)] * masque[..., None]  # pixels de l'objet hors du maillage : le plus proche
    return sorties, masque


def cellules_du_raster(d):
    """Numéro `i w + j` de chaque cellule dans la grille (h, w) du raster, vérifié contre son masque."""
    place = d["place"]
    w = int(place["forme"][1])
    cellules = np.asarray(place["cellules"], np.int64)
    ij = torch.nonzero(d["masque"]).numpy()
    assert np.array_equal(ij[:, 0] * w + ij[:, 1], cellules), "les cellules ne suivent pas l'ordre du masque"
    return cellules


def photo(a):
    from affinite_contexte.lecture import charger_scene

    jeu, tier, poses, objets = a.lot.split(":")
    objets = objets.split(",")
    for o in objets:
        permettre(o, a.preuve_finale)
    a.sortie.mkdir(parents=True, exist_ok=True)
    with GARDE_VERITE:
        for objet in objets:
            scene = charger_scene(jeu, objet, tier)
            for pose in (int(p) for p in poses.split(",")):
                nom = f"{objet}_{'d8' if a.fois > 1 else tier}_p{pose:02d}_v8__0"
                d = torch.load(a.rasters / f"{nom}.pt", weights_only=False)
                cellules_du_raster(d)
                h, w, q = (int(v) for v in d["place"]["forme"])  # à `fois` fois la résolution, chaque cellule couvre `fois` fois plus de pixels
                d["place"] |= {"forme": np.array([h, w, q * a.fois]), "origine": np.asarray(d["place"]["origine"]) * a.fois}
                images, masque = images_de(scene, int(d["ref"]), d["place"])
                expos = {}
                for cle, im in images.items():
                    octets, expos[f"expo_{cle}"] = srgb(im, masque)
                    Image.fromarray(octets).save(a.sortie / f"{nom}_{cle}.png")
                np.savez_compressed(a.sortie / f"{nom}.npz", masque=masque, ref=int(d["ref"]),
                                    **{c: np.asarray(d["place"][c]) for c in ("forme", "origine", "cellules")}, **expos)
                print(nom, masque.shape, flush=True)
    assert GARDE_VERITE.verite_open_count == 0


# Les descripteurs


class Dino:
    def __init__(self, nom, dev):
        from transformers import AutoModel

        depot, revision = MODELES[nom]
        self.m = AutoModel.from_pretrained(depot, revision=revision).eval().to(dev)
        self.pas = self.m.config.patch_size
        self.norme = getattr(self.m, "layernorm", None) or self.m.norm
        n = self.m.config.num_hidden_layers
        self.couches = (*((n // 6, n // 3) if nom == "dinov3x" else ()), n // 2, 3 * n // 4, n)
        self.noms = [f"couche_{i}" for i in self.couches]
        self.moyenne = torch.tensor((0.485, 0.456, 0.406), device=dev).view(1, 3, 1, 1)
        self.ecart = torch.tensor((0.229, 0.224, 0.225), device=dev).view(1, 3, 1, 1)

    def lot(self, x):
        """Les couches [B, D, gh, gw] d'un lot d'images."""
        gh, gw = x.shape[-2] // self.pas, x.shape[-1] // self.pas
        h = self.m(pixel_values=(x - self.moyenne) / self.ecart, output_hidden_states=True).hidden_states
        # les jetons de l'image sont les derniers, après le jeton de classe et les registres
        return [self.norme(h[i])[:, -gh * gw:].transpose(1, 2).reshape(len(x), -1, gh, gw) for i in self.couches]

    def __call__(self, x):
        return [c[0] for c in self.lot(x)]


class Crad:
    """C-RADIOv4-H. Entrée dans [0, 1], le modèle normalise lui-même. Blocs du milieu lus bruts, dernier bloc par la sortie dense."""

    def __init__(self, nom, dev):
        from transformers import AutoModel

        depot, revision = MODELES[nom]
        self.m = AutoModel.from_pretrained(depot, revision=revision, trust_remote_code=True).eval().to(dev)
        self.pas = self.m.patch_size
        blocs = self.m.model.blocks
        n = len(blocs)
        self.noms = [f"couche_{i}" for i in (n // 2, 3 * n // 4, n)]
        self.lus = []
        for i in (n // 2, 3 * n // 4):
            blocs[i - 1].register_forward_hook(lambda module, entree, sortie: self.lus.append(sortie))

    def __call__(self, x):
        return [c[0] for c in self.lot(x)]

    def lot(self, x):
        gh, gw = x.shape[-2] // self.pas, x.shape[-1] // self.pas
        self.lus.clear()
        _, dense = self.m(x)
        assert len(self.lus) == 2 and dense.shape[1] == gh * gw, "sortie de C-RADIO inattendue"
        return [t[:, -gh * gw:].float().transpose(1, 2).reshape(len(x), -1, gh, gw) for t in (*self.lus, dense)]


class Bloc(nn.Module):
    """Un bloc de ConvNeXt : convolution 7 x 7 par canal, puis mélange des canaux."""

    def __init__(self, d):
        super().__init__()
        self.lieu, self.norme = nn.Conv2d(d, d, 7, padding=3, groups=d), nn.GroupNorm(1, d)
        self.canaux = nn.Sequential(nn.Conv2d(d, 4 * d, 1), nn.GELU(), nn.Conv2d(4 * d, d, 1))
        self.gain = nn.Parameter(torch.full((d, 1, 1), 0.1))

    def forward(self, x):
        return x + self.gain * self.canaux(self.norme(self.lieu(x)))


class Neuf:
    """E125 : un encodeur à convolutions tiré au hasard, à apprendre en entier. Mêmes sorties qu'un modèle pré-entraîné : trois couches au pas de 16 pixels, dont deux fines ramenées à ce pas."""

    noms = ["fine", "moyenne", "large"]

    def __init__(self, nom, dev, largeurs=(96, 192, 384), blocs=(3, 3, 12)):
        descendre = lambda a, b, k: nn.Sequential(nn.Conv2d(a, b, k, k), nn.GroupNorm(1, b))
        self.m = nn.ModuleList(nn.Sequential(descendre(a, b, 4 if a == 3 else 2), *(Bloc(b) for _ in range(n))) for a, b, n in zip((3, *largeurs), largeurs, blocs)).to(dev)
        self.pas = 16
        self.moyenne, self.ecart = torch.tensor((0.485, 0.456, 0.406), device=dev).view(1, 3, 1, 1), torch.tensor((0.229, 0.224, 0.225), device=dev).view(1, 3, 1, 1)

    def lot(self, x):
        x, sorties = (x - self.moyenne) / self.ecart, []
        for i, etage in enumerate(self.m):
            x = etage(x)
            sorties.append(F.avg_pool2d(x, 4 >> i) if i < 2 else x)
        return sorties

    def __call__(self, x):
        return [c[0] for c in self.lot(x)]


@torch.no_grad()
def decrire_image(modele, rgb, masque, forme, cellules, cote, dev="cpu"):
    """Descripteurs [Nc, D] de chaque couche au centre des cellules, moyennés sur 4 décalages d'un demi-jeton.

    `rgb` [h q, w q, 3] uint8 sur le cadre des cellules, `masque` de même taille. L'objet est agrandi à environ `cote` pixels.
    """
    _, w, q = (int(v) for v in forme)
    y, x = np.nonzero(masque)
    s = cote / max(y.max() - y.min() + 1, x.max() - x.min() + 1)
    H, W = rgb.shape[:2]
    h2, w2 = round(H * s), round(W * s)
    grand = np.asarray(Image.fromarray(rgb).resize((w2, h2), Image.BICUBIC), np.float32) / 255
    grand = torch.from_numpy(grand.copy()).permute(2, 0, 1).to(dev)
    cy = torch.as_tensor((cellules // w + 0.5) * q * h2 / H, dtype=torch.float32, device=dev)
    cx = torch.as_tensor((cellules % w + 0.5) * q * w2 / W, dtype=torch.float32, device=dev)
    p = modele.pas
    total = None
    for dy in (0, p // 2):
        for dx in (0, p // 2):
            th, tw = (-(-(n + p // 2) // p) * p for n in (h2, w2))
            toile = torch.full((1, 3, th, tw), GRIS, device=dev)
            toile[0, :, dy:dy + h2, dx:dx + w2] = grand
            with torch.autocast("cuda", torch.bfloat16, enabled=dev.startswith("cuda")):
                cartes = modele(toile)
            lues = []
            for c in cartes:
                gh, gw = c.shape[-2:]
                grille = torch.stack([2 * (cx + dx) / (gw * p) - 1, 2 * (cy + dy) / (gh * p) - 1], 1)[None, None]
                lues.append(F.grid_sample(c[None].float(), grille, mode="bilinear", padding_mode="border", align_corners=False)[0, :, 0].T)
            total = lues if total is None else [a + b for a, b in zip(total, lues)]
    return [(t / 4).half().cpu().numpy() for t in total]


def decrire(a):
    fichiers = sorted(a.photos.glob("*__*.npz"))
    assert fichiers, f"aucune photo dans {a.photos}"
    for f in fichiers:
        permettre(nom_objet(f.stem)[0], a.preuve_finale)
    modele = (Crad if a.modele == "crad" else Dino)(a.modele, a.dev)
    a.sortie.mkdir(parents=True, exist_ok=True)
    for f in fichiers:
        with np.load(f) as z:
            masque, forme, cellules = z["masque"], z["forme"], z["cellules"].astype(np.int64)
        rgb = np.asarray(Image.open(f.with_name(f"{f.stem}_{a.image}.png")).convert("RGB"))
        couches = decrire_image(modele, rgb, masque, forme, cellules, a.cote, a.dev)
        np.savez(a.sortie / f.name, **dict(zip(modele.noms, couches)))
        print(f.stem, len(cellules), [c.shape[1] for c in couches], flush=True)


# L'aire sous la courbe


def verite_cellules(materiau, forme, origine, cellules):
    """Matière de chaque cellule, 0 si elle est mêlée, incertaine (255) ou sans vérité."""
    h, w, q = (int(v) for v in forme)
    y0, x0 = (int(v) for v in origine)
    toile = np.zeros((h * q, w * q), np.int16)
    morceau = materiau[y0:y0 + h * q, x0:x0 + w * q]
    toile[: morceau.shape[0], : morceau.shape[1]] = morceau
    blocs = toile.reshape(h, q, w, q).transpose(0, 2, 1, 3).reshape(h * w, q * q)[cellules]
    bas, haut = np.where(blocs > 0, blocs, 1000).min(1), blocs.max(1)
    return np.where((bas == haut) & (haut < 255), haut, 0)


def tirer_paires(e, rng, n=20_000):
    """Par couple de matières (a, b) : `n` paires dans a, `n` dans b, `n` entre a et b, en indices de cellules [n, 2]."""
    cellules = {int(m): np.flatnonzero(e == m) for m in np.unique(e) if m > 0 and (e == m).sum() >= CELLULES_PAR_MATIERE}

    def dedans(i):
        x = rng.integers(len(i), size=n)
        return np.stack([i[x], i[(x + rng.integers(1, len(i), size=n)) % len(i)]], 1)  # jamais une cellule avec elle-même

    memes = {m: dedans(i) for m, i in cellules.items()}
    autres = {(a, b): np.stack([rng.choice(cellules[a], n), rng.choice(cellules[b], n)], 1)
              for a in cellules for b in cellules if a < b}
    return memes, autres


def aire(meme, autre):
    """Probabilité qu'une paire de matières différentes soit plus loin qu'une paire de même matière (égalités à moitié)."""
    r = rankdata(np.concatenate([meme, autre]).astype(np.float64))  # en float32, les rangs perdraient leur précision
    return float((r[len(meme):].sum() - len(autre) * (len(autre) + 1) / 2) / (len(meme) * len(autre)))


def cosinus(v, centre):
    v = v.astype(np.float32) - centre
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-8)
    return lambda p: 1 - np.einsum("nd,nd->n", v[p[:, 0]], v[p[:, 1]])


def euclidienne(v):
    v = v.astype(np.float32)
    return lambda p: np.linalg.norm(v[p[:, 0]] - v[p[:, 1]], axis=1)


def aires_pose(distances, memes, autres):
    """{score: {"total": aire, "a|b": aire}} sur les mêmes paires pour tous les scores."""
    sortie = {}
    for nom, d in distances.items():
        dm = {m: d(p) for m, p in memes.items()}
        da = {c: d(p) for c, p in autres.items()}
        r = {f"{a}|{b}": aire(np.concatenate([dm[a], dm[b]]), x) for (a, b), x in da.items()}
        if da:  # total équilibré : autant de paires par matière dans les « même », autant par couple dans les « autre »
            r["total"] = aire(np.concatenate(list(dm.values())), np.concatenate(list(da.values())))
        sortie[nom] = r
    return sortie


def scores_objet(noms, rasters, descripteurs, z=None):
    """Les distances de chaque pose d'un objet : descripteurs centrés sur l'objet, témoins et réseau. Une pose à la fois en mémoire."""

    def lire(nom):
        d = torch.load(rasters / f"{nom}.pt", weights_only=False)
        x = d["x"].float().numpy().T
        with np.load(descripteurs / f"{nom}.npz") as f:
            couches = {c: f[c] for c in f.files if c != "biais"}  # float16, convertis un par un. `biais` n'est pas une couche
        assert all(len(v) == len(x) for v in couches.values()), f"{nom} : descripteurs et raster ne s'accordent pas"
        return d, x, couches

    n, sommes, s1, s2 = 0, {}, 0.0, 0.0
    for nom in noms:  # premier passage : moyennes sur tout l'objet
        _, x, couches = lire(nom)
        n += len(x)
        for c, v in couches.items():
            sommes[c] = sommes.get(c, 0.0) + v.sum(0, dtype=np.float64)
        autres = x[:, :-3].astype(np.float64)
        s1, s2 = s1 + autres.sum(0), s2 + (autres**2).sum(0)
    moyenne = s1 / n
    ecart = np.sqrt(np.clip(s2 / n - moyenne**2, 0, None))
    for nom in noms:
        d, x, couches = lire(nom)
        distances = {c: euclidienne(v) if c == "tete" else cosinus(v, (sommes[c] / n).astype(np.float32))  # la tête apprend une distance
                     for c, v in couches.items()}
        distances["couleur"] = euclidienne(x[:, -3:])
        distances["canaux"] = euclidienne((x[:, :-3] - moyenne) / np.where(ecart > 1e-6, ecart, np.inf))
        if z and (z / f"{nom}.npz").exists():
            with np.load(z / f"{nom}.npz") as f:
                v = f["z"]
            assert len(v) == len(x), f"{nom} : z et raster ne s'accordent pas"
            distances["z"] = euclidienne(v)
        yield nom, d, distances


def auc(a):
    os.environ["MATERIALS_SEG_DATA"] = str(a.verite)
    from donnees import notation

    jeux = json.loads((Path(__file__).parent / "reel" / "poses.json").read_text(encoding="utf-8"))["objets"]
    noms = sorted(f.stem for f in a.descripteurs.glob("*__*.npz"))
    assert noms, f"aucun descripteur dans {a.descripteurs}"
    par = {}
    for n in noms:
        par.setdefault(nom_objet(n)[0], []).append(n)
    for o in par:
        permettre(o, a.preuve_finale)
    moyenne = lambda lignes: {s: {c: float(np.mean([x[s][c] for x in lignes if s in x and c in x[s]]))
                                  for c in sorted({c for x in lignes if s in x for c in x[s]})}
                              for s in dict.fromkeys(s for x in lignes for s in x)}
    sortie = {"descripteurs": str(a.descripteurs), "paires": a.paires, "objets": {}}
    for objet, liste in par.items():
        poses, matieres, comptes = {}, [], {}
        for nom, d, distances in scores_objet(liste, a.rasters, a.descripteurs, a.z):
            _, tier, pose = nom_objet(nom)
            legende, materiau, _ = notation.verite(jeux.get(objet, {"jeu": "bonn2012"})["jeu"], objet, tier, pose)
            matieres = [m["nom"] for m in legende["materiaux"]]
            e = verite_cellules(materiau, d["place"]["forme"], d["place"]["origine"], cellules_du_raster(d))
            memes, differentes = tirer_paires(e, np.random.default_rng(pose), a.paires)
            if not differentes:
                continue
            poses[pose] = aires_pose(distances, memes, differentes)
            comptes[pose] = {int(m): int((e == m).sum()) for m in memes}
        if not poses:
            print(objet, "aucune pose avec deux matières")
            continue

        def lisible(t):
            return {s: {(k if k == "total" else " | ".join(matieres[int(i) - 1] for i in k.split("|"))): v for k, v in r.items()}
                    for s, r in t.items()}

        total = lisible(moyenne(list(poses.values())))
        presence = {c: sum(c in next(iter(lisible(p).values())) for p in poses.values()) for c in next(iter(total.values()))}
        sortie["objets"][objet] = {"moyenne": total, "poses_par_couple": presence,
                                   "poses": {p: lisible(v) for p, v in poses.items()}, "cellules": comptes}
        print(f"\n{objet} ({len(poses)} poses)")
        print(f"{'couple':45s}" + "".join(f"{s:>11s}" for s in total))
        for c in presence:
            print(f"{c:45s}" + "".join(f"{total[s].get(c, float('nan')):11.3f}" for s in total) + f"  ({presence[c]})")
    a.sortie.parent.mkdir(parents=True, exist_ok=True)
    a.sortie.write_text(json.dumps(sortie, indent=1), encoding="utf-8")


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    a = s.add_parser("photo")
    a.add_argument("rasters", type=Path)
    a.add_argument("sortie", type=Path)
    a.add_argument("--lot", required=True)
    a.add_argument("--fois", type=int, default=1, help="photos `fois` fois plus fines que les rasters, prises sous MATERIALS_SEG_DATA (E103)")
    a.set_defaults(faire=photo)
    b = s.add_parser("decrire")
    b.add_argument("photos", type=Path)
    b.add_argument("sortie", type=Path)
    b.add_argument("--modele", choices=list(MODELES), required=True)
    b.add_argument("--image", choices=["moyenne", "base"], required=True)
    b.add_argument("--cote", type=int, default=1024)
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=decrire)
    c = s.add_parser("auc")
    c.add_argument("descripteurs", type=Path)
    c.add_argument("rasters", type=Path)
    c.add_argument("verite", type=Path)
    c.add_argument("--sortie", type=Path, required=True)
    c.add_argument("--z", type=Path)
    c.add_argument("--paires", type=int, default=20_000)
    c.set_defaults(faire=auc)
    for x in (a, b, c):
        x.add_argument("--preuve_finale", action="store_true")
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()

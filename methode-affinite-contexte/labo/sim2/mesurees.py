"""Vraies matières mesurées (BTF UBO2014, Bonn) posées sur les scènes simulées.

    python -m labo.sim2.mesurees telecharger [--dossier ~/s/btf] [--classes fabric leather] [--numeros 1 2]

Le traceur rend une matière mesurée comme un mat parfait d'albédo `rho0`, sans relief, avec ses ombres portées et ses rebonds. Chaque pixel est ensuite multiplié,
LED par LED, par `pi * BRDF(uv, vue, lumière) / rho0` (`facteur`, appelé par `mesurer.py`).

Format `!FMF12FCE` (lu d'après `btf.hh` du paquet `btf-extractor`, la taille des fichiers tombe juste) : en-tête de taille annoncée (avec la densité en pixels par mm),
151 directions, texture 400 x 400, carte de hauteur, puis `U` [151 * 151 * 3, k] et `V` [H * W, k] en half. La valeur `exp(U . V) - 1e-5` de la ligne
`(vue * 151 + lumière) * 3 + canal` est BRDF x cos(lumière), en RVB.

Mesuré sur `fabric01`, `leather01` et `stone01` :
- réciproque à 13 % une fois divisée par le cosinus de la lumière, à 41 % sans ;
- repère tangent : x suit les colonnes du fichier, y remonte les lignes (intégrabilité des pentes, puis ombres portées sous lumière rasante).

Taille : 400 pixels sur la densité de l'en-tête, soit environ 36 mm de côté. Base : Weinmann, Gall et Klein, ECCV 2014, https://cg.cs.uni-bonn.de/btf/UBO2014/
"""

import argparse
import colorsys
import json
import math
import os
import random
import struct
import zlib
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch

from labo.reel.btf2012 import Directions
from labo.sim2 import matieres as M

URL = "https://cg.cs.uni-bonn.de/btf/UBO2014/{c}/{c}{n:02d}_resampled_W400xH400_L151xV151.btf"
FAMILLE = {"fabric": "tissu", "felt": "tissu", "carpet": "tissu", "leather": "cuir", "stone": "pierre", "wood": "bois", "wallpaper": "papier"}
SEULES = ("cuir", "pierre", "bois")  # une seule matière mesurée de la classe par scène
FORCEES = ("tissus", "tissus_simules", "souples")
# Loi « souples » (E113) : de vrais tissus mesurés à côté de mousses, caoutchoucs, plastiques et cuirs, le plus souvent de la même couleur claire. Sur des formes quelconques, jamais des chaussures
SOUPLES = {"mousse": 1.3, "plastique_satine": 1.1, "plastique_brillant": 0.7, "plastique_mat": 0.9, "caoutchouc": 1.2, "cuir_lisse": 0.5, "cuir_graine": 0.5, "daim": 0.9, "laque": 0.3, "tissu_duveteux": 0.3}
EPS = 1e-5
ECHANTILLONS, ECHANTILLONS_AXF = 4, 9  # points tirés par pixel. Un tissu AxF a cinq points de texture par pixel : il en faut plus pour que la trame ne devienne pas du grain
PAQUET = 200_000                      # points évalués à la fois
CACHE = int(os.environ.get("BTF_CACHE", 24))  # matières gardées sur la carte, environ 46 Mo chacune


def dossier():
    return Path(os.environ.get("SIM2", Path.home() / "s")) / "btf"


# ------------------------------------------------------------------------------------------------ lecture

class Matiere:
    """Facteurs d'une BTF. `U` : [D, D * 3, k] (vue, puis lumière et canal), `V` : [H * W, k]."""

    def __init__(self, U, V, directions, largeur, hauteur, cote_mm, dev="cpu"):
        t = lambda a: torch.as_tensor(a, device=dev).half()
        self.U, self.V = t(U), t(V)
        self.directions = np.asarray(directions, float)
        self.largeur, self.hauteur, self.cote_mm, self.dev = largeur, hauteur, float(cote_mm), dev
        self.dome = _dome(self.directions.astype(np.float32).tobytes(), str(dev))


def lire(chemin, dev="cpu"):
    with open(chemin, "rb") as f:
        def entiers(n=1):
            return struct.unpack(f"<{n}I", f.read(4 * n))

        if f.read(10) != b"!FMF12FCER":
            raise ValueError(f"pas un BTF FMF à rotations : {chemin}")
        debut = f.tell()
        taille, version = entiers(2)
        f.seek(240, 1)  # montage, capteur, lampe
        ppmm = struct.unpack("<f", f.read(4))[0]
        assert version == 4, version
        f.seek(debut + taille)
        angles = []
        for _ in range(entiers()[0]):
            angles.append(struct.unpack("<2f", f.read(8)))
            f.seek(8 * entiers()[0], 1)
        D = len(angles)
        largeur, hauteur, rotations = entiers(3)
        f.seek(36 * rotations, 1)
        entete = f.read(1)[0]
        assert entete == 2 and entiers()[0] == 1, "en-tête inattendu (compression de dynamique attendue)"
        a, b = entiers(2)
        f.seek(2 * a * b, 1)  # carte de hauteur
        k0 = entiers()[0]
        octets = f.read(1)[0]
        k = max(1, min(k0, entiers()[0]))
        lignes, colonnes = entiers(2)
        assert octets == 2 and lignes == 3 * D * D and colonnes == largeur * hauteur
        f.seek(k * octets, 1)
        U = np.fromfile(f, "<f2", lignes * k).reshape(D, 3 * D, k)
        V = np.fromfile(f, "<f2", colonnes * k).reshape(colonnes, k)
    theta, phi = np.array(angles, float).T
    directions = np.stack([np.sin(theta) * np.cos(phi), np.sin(theta) * np.sin(phi), np.cos(theta)], 1)
    return Matiere(U, V, directions, largeur, hauteur, largeur / ppmm, dev)


_cache = OrderedDict()


def charger(nom, dev):
    cle = (nom, str(dev))
    if cle in _cache:
        _cache.move_to_end(cle)
    else:
        while len(_cache) >= CACHE:
            _cache.popitem(last=False)
        if nom.startswith("axf"):
            from labo.sim2 import tissus_axf

            _cache[cle] = tissus_axf.lire(dossier() / f"{nom}.npz", dev)
        else:
            _cache[cle] = lire(dossier() / f"{nom}.btf", dev)
    return _cache[cle]


# ------------------------------------------------------------------------------------------------ évaluation

class Dome:
    """Interpolation barycentrique des directions, sur la carte : une grille donne le triangle, le calcul des poids est exact."""

    G = 1024

    def __init__(self, directions, dev):
        d = Directions(directions)
        self.rayon = float(d.rayon_max)
        c = ((np.arange(self.G) + 0.5) / self.G * 2 - 1)
        xy = np.stack(np.meshgrid(c, c, indexing="xy"), -1).reshape(-1, 2)
        r = np.linalg.norm(xy, axis=1)
        xy *= np.minimum(1.0, self.rayon / r)[:, None]
        s = d.triangles.find_simplex(xy)
        assert (s >= 0).all()
        t = lambda a, type_: torch.as_tensor(np.ascontiguousarray(a), dtype=type_, device=dev)
        self.grille = t(s, torch.long)
        self.T = t(d.triangles.transform, torch.float32)
        self.sommets = t(d.triangles.simplices, torch.long)
        self.cos = t(directions[:, 2], torch.float32)

    def __call__(self, v):
        """Indices [..., 3] et poids [..., 3]. Au-delà de la dernière couronne (75 degrés), la direction est ramenée au bord."""
        xy = v[..., :2]
        r = xy.norm(dim=-1, keepdim=True).clamp_min(1e-9)
        dehors = (r[..., 0] > self.rayon) | (v[..., 2] <= 0)
        xy = torch.where(dehors[..., None], xy * (self.rayon / r), xy)
        c = ((xy + 1) * (self.G / 2)).long().clamp(0, self.G - 1)
        s = self.grille[c[..., 1] * self.G + c[..., 0]]
        T = self.T[s]
        b = (T[..., :2, :] @ (xy - T[..., 2, :])[..., None])[..., 0]
        p = torch.cat([b, 1 - b.sum(-1, keepdim=True)], -1).clamp_min(0)
        return self.sommets[s], p / p.sum(-1, keepdim=True)


@lru_cache(4)
def _dome(octets, dev):
    return Dome(np.frombuffer(octets, np.float32).reshape(-1, 3).astype(float), dev)


def valeurs(mat, texels, vues):
    """[N, D, 3] : BRDF x cos aux D lumières mesurées, interpolée entre les 3 directions de vue voisines. Groupé par vue pour faire de grands produits."""
    D, n = len(mat.directions), len(texels)
    iv, pv = mat.dome(vues)
    iv, pv = iv.reshape(-1), pv.reshape(-1)
    ordre = torch.argsort(iv)
    ordre = ordre[pv[ordre] > 1e-4]
    C = mat.V[texels].float()
    total = C.new_zeros(n, 3 * D)
    debut = 0
    for v, m in enumerate(torch.bincount(iv[ordre], minlength=D).tolist()):
        if m:
            o = ordre[debut:debut + m]
            p = o // 3
            x = torch.exp(C[p] @ mat.U[v].float().T).sub_(EPS).clamp_min_(0)
            total.index_add_(0, p, x.mul_(pv[o, None]))
            debut += m
    return total.view(n, D, 3)


def rapport(mat, texels, vues, lumieres, gain=1.0, rho0=1.0):
    """Facteur [N, L, 3] : `pi * BRDF * gain / rho0`. `texels` [N], `vues` [N, 3] et `lumieres` [N, L, 3] unitaires dans le repère de la BTF."""
    f = valeurs(mat, texels, vues) / mat.dome.cos[:, None]
    il, pl = mat.dome(lumieres)
    x = f[torch.arange(len(texels), device=f.device)[:, None, None], il]  # [N, L, 3 voisines, 3 canaux]
    echelle = math.pi * torch.as_tensor(gain, dtype=torch.float32, device=f.device) / torch.as_tensor(rho0, dtype=torch.float32, device=f.device)
    return (x * pl[..., None]).sum(2) * echelle


def texels(mat, st):
    """Texel de chaque point `st` [N, 2] en mm (s vers la droite, t vers le haut). La texture se répète en miroir : rend aussi le signe de chaque axe."""
    W, H = mat.largeur, mat.hauteur
    n = torch.floor(st / torch.as_tensor(mat.cote_mm, dtype=st.dtype, device=st.device) * st.new_tensor([W, H])).long()
    taille = n.new_tensor([W, H])
    n = torch.remainder(n, 2 * taille)
    miroir = n >= taille
    n = torch.where(miroir, 2 * taille - 1 - n, n)
    return (H - 1 - n[:, 1]) * W + n[:, 0], 1.0 - 2.0 * miroir


def presentes(desc):
    return any("mesuree" in m for m in desc["mats"])


def preparer(sc):
    """Les matières mesurées sont des mats parfaits pour le traceur."""
    if getattr(sc, "_mats", False):
        return
    from labo.sim2 import traceur as T

    t = sc.table.torch().clone().view(-1, T.N_MAT)
    for i, m in enumerate(sc.desc["mats"]):
        if "mesuree" in m:
            t[i, T.SUR["lambert"]] = 1
    sc.table, sc._mats = T.tampon(t), True


def _unitaire(a):
    return a / a.norm(dim=-1, keepdim=True).clamp_min(1e-20)


@torch.no_grad()
def facteur(sc, R, C, focale, centre, lampes, pixels, vue, q=1, flou=0.0, graine=0):
    """Facteur [N, L, 3] par lequel multiplier la radiance des pixels tracés.

    `lampes` : [V, L, 3] dans le monde. `pixels` [N, 2] : centre de la zone lue, de côté `q` pixels. Chaque point tiré compte à parts égales : 1 hors des matières mesurées.
    """
    dev = sc.maillage.v.device
    N, L = len(pixels), lampes.shape[1]
    pixels, vue = pixels.to(dev).float(), vue.to(dev).long()
    g = torch.Generator(dev).manual_seed(graine + 91)
    ech = ECHANTILLONS_AXF if any(str(m.get("mesuree")).startswith("axf") for m in sc.desc["mats"]) else ECHANTILLONS
    cotes = math.isqrt(ech)
    coin = torch.tensor([[x, y] for y in range(cotes) for x in range(cotes)], dtype=torch.float32, device=dev)
    normales = sc.N.torch().view(-1, 3)
    somme = torch.zeros(N, L, 3, device=dev)
    compte = torch.zeros(N, device=dev)
    pas = max(1, PAQUET // ech)
    for a in range(0, N, pas):
        px, v = pixels[a:a + pas], vue[a:a + pas]
        n = len(px)
        u = (coin + torch.rand(n, ech, 2, generator=g, device=dev)) / cotes
        p = px[:, None] + q * u - (q / 2)
        if flou:
            p = p + flou * torch.randn(p.shape, generator=g, device=dev)
        d = torch.cat([(p - p.new_tensor(centre)) / focale, torch.ones_like(p[..., :1])], -1)
        d = _unitaire(torch.einsum("nij,nsj->nsi", R[v], d)).reshape(-1, 3)
        o = C[v].repeat_interleave(ech, 0)
        face, t = sc.maillage.premier(o, d)
        i = a + torch.arange(n, device=dev).repeat_interleave(ech)
        k = torch.where((face >= 0) & (face < sc.n_objet), sc.matiere[face.clamp(0, sc.n_objet - 1)], -1)
        compte.index_add_(0, i, (face >= 0).float())
        autres = face >= 0
        for m, fiche in enumerate(sc.desc["mats"]):
            if "mesuree" not in fiche:
                continue
            j = torch.nonzero(k == m)[:, 0]
            if not len(j):
                continue
            autres[j] = False
            f, dj = face[j], d[j]
            P = o[j] + dj * t[j, None]
            som = sc.maillage.f[f]
            A, B, Cc = sc.maillage.v[som].unbind(1)
            e1, e2, w = B - A, Cc - A, P - A
            # coordonnées barycentriques du point touché
            d11, d12, d22 = (e1 * e1).sum(1), (e1 * e2).sum(1), (e2 * e2).sum(1)
            w1, w2 = (w * e1).sum(1), (w * e2).sum(1)
            det = (d11 * d22 - d12 * d12).clamp_min(1e-20)
            b1 = ((d22 * w1 - d12 * w2) / det).clamp(0, 1)
            b2 = ((d11 * w2 - d12 * w1) / det).clamp(0, 1)
            b = torch.stack([1 - b1 - b2, b1, b2], 1)[..., None]
            uv = sc.coins_t[f, :, 8:10]
            st = (uv * b).sum(1)
            # repère : celui du traceur (normale lissée, tournée vers la caméra), x le long de u
            nn = _unitaire(torch.linalg.cross(e1, e2))
            ns = (normales[som] * b).sum(1)
            ns = torch.where(ns.norm(dim=1, keepdim=True) > 1e-6, _unitaire(ns), nn)
            ns = torch.where((nn * dj).sum(1, keepdim=True) > 0, -ns, ns)
            d1, d2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
            signe = torch.sign(d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1])[:, None]
            tu = (e1 * d2[:, 1:] - e2 * d1[:, 1:]) * signe
            tv = (e2 * d1[:, :1] - e1 * d2[:, :1]) * signe
            x = tu - ns * (tu * ns).sum(1, keepdim=True)
            repli = torch.linalg.cross(ns, torch.where(ns[:, :1].abs() < 0.9, ns.new_tensor([1.0, 0, 0]), ns.new_tensor([0, 1.0, 0])))
            x = _unitaire(torch.where(x.norm(dim=1, keepdim=True) > 1e-9, x, repli))
            y = torch.linalg.cross(ns, x)
            h = torch.where((y * tv).sum(1) < 0, -1.0, 1.0)  # UV en miroir : t change de sens
            st = torch.stack([st[:, 0], h * st[:, 1]], 1)
            base = torch.stack([x, y, ns], 1)
            mat = charger(fiche["mesuree"], dev)
            tx, miroir = texels(mat, st)
            retour = torch.cat([miroir, torch.ones_like(miroir[:, :1])], 1)
            vl = torch.einsum("nij,nj->ni", base, -dj) * retour
            ll = torch.einsum("nij,nlj->nli", base, _unitaire(lampes[v[i[j] - a]] - P[:, None])) * retour[:, None]
            f_ = mat.rapport(tx, vl, ll, fiche["gain"], fiche["rho0"]) if hasattr(mat, "rapport") else rapport(mat, tx, vl, ll, fiche["gain"], fiche["rho0"])
            somme.index_add_(0, i[j], f_)
        somme.index_add_(0, i[autres], torch.ones(int(autres.sum()), L, 3, device=dev))
    return torch.where(compte[:, None, None] > 0, somme / compte.clamp_min(1)[:, None, None], 1.0)


# ------------------------------------------------------------------------------------------------ l'usine

@lru_cache(8)
def fiches(racine):
    f = Path(racine) / "fiches.json"
    if not f.exists():
        raise FileNotFoundError(f"{f} manque : python -m labo.sim2.mesurees telecharger")
    return json.loads(f.read_text(encoding="utf-8"))


def disponibles(table, controle):
    """Noms par famille. Numéros impairs pour l'entraînement, pairs pour les scènes de contrôle. Les tissus AxF suivent la liste de leurs auteurs."""
    d = {}
    for nom, x in sorted(table.items()):
        if x.get("controle", int(nom[-2:]) % 2 == 0) == bool(controle):
            d.setdefault(x["famille"], []).append(nom)
    return d


def moitie(table, laquelle):
    """« A » ou « B » : une moitié fixe des tissus AxF d'apprentissage, le reste de la base inchangé. Vide : tout. Deux réseaux qui s'enchaînent apprennent ainsi sur des tissus différents.

    « epais » (E142) : un tissu AxF sur 25 seulement. Les feutres et les tapis d'UBO2014, épais et poilus, font alors à peu près la moitié des tissus, au lieu d'un sur douze."""
    if not laquelle:
        return table
    if laquelle == "epais":
        return {k: x for k, x in table.items() if x.get("controle") or not k.startswith("axf") or zlib.crc32(k.encode()) % 25 == 0}
    assert laquelle in ("A", "B"), laquelle
    return {k: x for k, x in table.items() if x.get("controle") or not k.startswith("axf") or zlib.crc32(k.encode()) % 2 == "AB".index(laquelle)}


def sans_jumeaux(alea, noms, n, table):
    """`n` matières tirées au sort, jamais deux qui se ressemblent à la couleur près (`tissus_axf.voisins`)."""
    pris = []
    for x in alea.sample(noms, len(noms)):
        if len(pris) == n:
            break
        if not any(x in table[y].get("proches", ()) or y in table[x].get("proches", ()) for y in pris):
            pris.append(x)
    return pris


def neuve(nom, table):
    """Une matière mesurée, avec les clés que lisent l'usine et le traceur."""
    return {"sorte": "mesuree", "nom": nom, "mesuree": nom, "sur": table[nom]["famille"], "metal": 0.0, "f0": [0.04] * 3, "r": 0.5, "ratio2": 1.0, "w2": 0.0, "sigma": 0.0, "sheen": 0.0,
            "sheen_r": 0.4, "vernis": 0.0, "vernis_r": 0.06, "aniso": 0.0, "fond": 0.0, "sss_mm": 0.0, "A": None, "finitions": 0}


def souples(graine, mat, piece, dispo, table, pas, riche=False):
    """2 à 9 matières souples, de 30 à 70 % de tissus mesurés, posées sur les pièces : les plus grandes portent d'abord toutes les matières, puis une même matière revient sur plusieurs pièces."""
    alea = random.Random(f"souples {graine}")
    pieces, faces = np.unique(piece, return_counts=True)
    K = alea.choices(range(2, 10), [1, 2, 3, 4, 4, 3, 2, 1] if riche and len(pieces) >= 6 else [3, 4, 4, 3, 2, 1.5, 1, 0.5])[0]
    if len(pieces) < 3:
        K = min(K, max(2, len(np.unique(mat))))
    noms = sans_jumeaux(alea, dispo["tissu"], max(1, round(K * alea.uniform(0.3, 0.7))), table)
    autres, regle = [], lambda a, b: M.distinctes(a, b, pas, couleur_nette=False)
    for _ in range(80 * K):
        if len(autres) >= K - len(noms):
            break
        x = M.substance(alea, alea.choices(list(SOUPLES), list(SOUPLES.values()))[0], pas)
        if all(regle(x, y) for y in autres):
            autres.append(x)
    mats = [neuve(n, table) for n in noms] + autres
    alea.shuffle(mats)
    if len(pieces) < 3:  # une forme d'un seul tenant garde son découpage en zones
        return mats, mat % len(mats)
    de = np.zeros(int(pieces.max()) + 1, int)
    for r, p in enumerate(pieces[np.argsort(-faces)]):
        de[p] = r if r < len(mats) and alea.random() < 0.85 else alea.randrange(len(mats))
    return mats, de[piece]


def substituer(graine, plus, mats, mat, table, controle, pas, piece=None, riche=False):
    """(matières, matière de chaque face). `plus` : « mesurees », « vrais » (presque tous les tissus et les cuirs sont mesurés, au lieu d'un sur deux), « tissus », « tissus_simules » ou « souples »."""
    alea = random.Random(f"mesurees {graine}")
    mats, mat, dispo = list(mats), mat.copy(), disponibles(table, controle)
    if plus == "souples":
        mats, mat = souples(graine, mat, piece, dispo, table, pas, riche)
    elif plus in FORCEES:  # les tissus simulés sont tirés dans les deux cas : les deux lots ont le même découpage
        simules = []
        for _ in range(60 * len(mats)):
            if len(simules) == min(len(mats), len(dispo.get("tissu", ()))):
                break
            x = M.substance(alea, alea.choices(["tissu", "tissu_duveteux", "satin"], [5, 2, 1])[0], pas)
            if all(M.distinctes(x, y, pas) for y in simules):
                simules.append(x)
        assert simules, "aucun tissu mesuré pour ce lot"
        noms = sans_jumeaux(alea, dispo["tissu"], len(simules), table)
        mats, mat = [neuve(n, table) for n in noms] if plus == "tissus" else simules, mat % len(simules)
    else:
        part = 0.9 if plus == "vrais" else 0.5
        for famille in ("tissu", "cuir", "pierre", "bois", "papier"):
            ks = [k for k, x in enumerate(mats) if x and x["sur"] == famille and not x["metal"] and not x.get("verre")]
            if famille == "tissu":  # seuls les tissus simulés et mesurés cohabitent : un tirage par substance
                ks = [k for k in ks if alea.random() < part]
            elif alea.random() < 1 - part:  # ailleurs, un tirage pour toute la famille
                continue
            if not ks or famille not in dispo:
                continue
            noms = sans_jumeaux(alea, dispo[famille], 1 if famille in SEULES else min(len(ks), len(dispo[famille])), table)
            for i, k in enumerate(ks):
                if i < len(noms):
                    mats[k] = neuve(noms[i], table)
                else:
                    mat[mat == k] = ks[i % len(noms)]
    presentes_, mat = np.unique(mat, return_inverse=True)
    return [mats[k] for k in presentes_], mat


def couleur_commune(graine):
    """La couleur claire d'un lot forcé : albédo moyen de 0,5 à 0,8, presque gris."""
    alea = random.Random(f"couleur mesurees {graine}")
    c = np.array(colorsys.hsv_to_rgb(alea.random(), alea.uniform(0.0, 0.07), 1.0)) + 0.02
    return np.minimum(0.92, alea.uniform(0.5, 0.8) * c / c.mean())


def couleurs_souples(graine, K):
    """Couleur de chaque matière [K, 3], et couleurs de rechange [K, 3] pour une pièce sur quatre d'une matière simulée. Six scènes sur dix : le même blanc cassé partout, à peine différent d'une matière à l'autre."""
    alea = random.Random(f"couleurs souples {graine}")
    vive = lambda: np.array(colorsys.hsv_to_rgb(alea.random(), alea.uniform(0.05, 0.9), alea.uniform(0.08, 0.85)))
    if alea.random() < 0.6:
        c = couleur_commune(graine)
        une = np.stack([np.clip(c * math.exp(alea.gauss(0, 0.07)) * np.exp([alea.gauss(0, 0.02) for _ in range(3)]), 0.02, 0.92) for _ in range(K)])
    else:  # deux à quatre couleurs pour toutes les matières : deux matières différentes partagent souvent la leur
        palette = [couleur_commune(graine), *(vive() for _ in range(alea.randint(1, 3)))]
        une = np.stack([np.clip(alea.choice(palette), 0.02, 0.92) for _ in range(K)])
    autre = np.stack([np.clip(vive(), 0.02, 0.92) if alea.random() < 0.35 else une[k] for k in range(K)])
    return une, autre


def finir(graine, m, mats, geo, descriptions, palette, table, commune=None):
    """Après les réflectances aux coins : recoloration, mat parfait, et orientation et taille des motifs par pièce, portées par les UV (mm vrais de la matière)."""
    alea, h = random.Random(f"recoloration {graine}"), np.random.default_rng([991, graine])
    n = int(m.piece.max()) + 1
    angle, zoom, decalage = h.uniform(0, 2 * math.pi, n), h.uniform(0.75, 1.35, n), h.uniform(0, 1000, (n, 2))
    uv = m.uv.reshape(len(m.f), 3, 2).copy()
    for k, x in enumerate(mats):
        if x is None or "mesuree" not in x:
            continue
        faces = m.mat == k
        moyenne = np.array(table[x["mesuree"]]["albedo"])
        sienne = np.array(table[x["mesuree"]].get("couleur", moyenne))  # la couleur d'un tissu AxF est à part : sa texture n'est qu'un contraste autour de 1
        garde = alea.random() < 0.5
        voulue = commune[0][k] if isinstance(commune, tuple) else commune if commune is not None else sienne if garde or not faces.any() else np.asarray(palette[np.bincount(m.teinte[faces]).argmax()])
        gain = voulue / np.maximum(moyenne, 1e-3)
        rho0 = np.clip(voulue, 0.05, 0.8)
        descriptions[k] |= {"mesuree": x["mesuree"], "gain": gain.tolist(), "rho0": rho0.tolist()}
        ici = np.repeat(faces, 3)
        geo["rho"][ici], geo["f0"][ici], geo["r1"][ici], geo["r2"][ici], geo["m"][ici] = rho0, 0, 1, 1, 0
        if "halo" in geo:
            geo["halo"][ici] = 0
        p = m.piece[faces]
        c, s = np.cos(angle[p])[:, None], np.sin(angle[p])[:, None]
        U = uv[faces]
        uv[faces] = np.stack([c * U[..., 0] - s * U[..., 1], s * U[..., 0] + c * U[..., 1]], -1) / zoom[p][:, None, None] + decalage[p][:, None]
    m.uv = uv.reshape(-1, 2)
    if isinstance(commune, tuple):  # loi « souples » : une couleur par matière, et parfois une autre sur quelques pièces d'une matière simulée
        une, autre = commune
        rechange = random.Random(f"rechange {graine}")
        piece_autre = np.array([rechange.random() < 0.25 for _ in range(n)])
        for k, x in enumerate(mats):
            if "mesuree" not in x:
                faces = m.mat == k
                geo["rho"][np.repeat(faces, 3)] = np.repeat(np.where(piece_autre[m.piece[faces]][:, None], autre[k], une[k]), 3, 0)
    elif commune is not None:  # la même couleur partout, sans décoloration ni creux
        geo["rho"][:] = commune


# ------------------------------------------------------------------------------------------------ téléchargement

def resumer(mat, nom):
    """Fiche d'une matière : albédo moyen, taille, et deux indices de relief et de brillance."""
    d = torch.as_tensor(mat.directions, dtype=torch.float32)
    t = torch.randperm(len(mat.V), generator=torch.Generator().manual_seed(0))[:1000]
    moyen = lambda v: valeurs(mat, t, d[v].expand(len(t), 3))
    face = [v for v in range(len(d)) if d[v, 2] > 0.85]
    total = sum(moyen(v).mean(0).sum(0) for v in face)
    albedo = math.pi * total / (len(face) * d[:, 2].sum())
    rasantes = d[:, 2] < 0.45
    relief = torch.log(moyen(0)[:, rasantes].mean(-1) + 1e-4).std(0).mean()
    oblique = int((d - d.new_tensor([0.5, 0, 0.866])).norm(dim=1).argmin())
    f = moyen(oblique).mean((0, 2)) / d[:, 2]
    classe = nom[:-2]
    return {"classe": classe, "famille": FAMILLE[classe], "albedo": [round(float(x), 4) for x in albedo], "cote_mm": round(mat.cote_mm, 2),
            "relief": round(float(relief), 3), "brillance": round(float(torch.log(f.max() / f.median())), 3)}


def _un_fichier(url, chemin):
    """Reprend un fichier commencé. Le nom final n'existe que complet."""
    if chemin.exists():
        return
    partiel = chemin.with_suffix(".part")
    for essai in range(4):
        try:
            deja = partiel.stat().st_size if partiel.exists() else 0
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": f"bytes={deja}-"}), timeout=60) as r:
                if r.status != 206:
                    deja = 0
                attendu = deja + int(r.headers["Content-Length"])
                with open(partiel, "ab" if deja else "wb") as f:
                    while bloc := r.read(1 << 20):
                        f.write(bloc)
            if partiel.stat().st_size == attendu:
                os.replace(partiel, chemin)
                return
        except urllib.error.HTTPError as e:
            if e.code == 416:  # la partie gardée est déjà au bout, ou n'est plus valable
                partiel.unlink(missing_ok=True)
            elif essai == 3:
                raise
        except OSError:
            if essai == 3:
                raise
    raise OSError(f"incomplet après 4 essais : {url}")


def telecharger(cible, classes, numeros, a_la_fois=6):
    cible.mkdir(parents=True, exist_ok=True)
    noms = [(c, n) for c in classes for n in numeros]

    def un(x):
        _un_fichier(URL.format(c=x[0], n=x[1]), cible / f"{x[0]}{x[1]:02d}.btf")
        print(f"{x[0]}{x[1]:02d}", flush=True)

    with ThreadPoolExecutor(a_la_fois) as fils:
        list(fils.map(un, noms))
    table = {}
    for f in sorted(cible.glob("*.btf")):
        table[f.stem] = resumer(lire(f), f.stem)
        print("fiche", f.stem, table[f.stem], flush=True)
    (cible / "fiches.json").write_text(json.dumps(table, indent=0), encoding="utf-8")
    fiches.cache_clear()


def main(arguments=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("action", choices=("telecharger",))
    a.add_argument("--dossier", type=Path, default=dossier())
    a.add_argument("--classes", nargs="+", choices=list(FAMILLE), default=list(FAMILLE))
    a.add_argument("--numeros", nargs="+", type=int, default=list(range(1, 13)))
    o = a.parse_args(arguments)
    telecharger(o.dossier.expanduser(), o.classes, o.numeros)


if __name__ == "__main__":
    main()

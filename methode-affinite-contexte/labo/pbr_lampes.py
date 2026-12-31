"""Rugosité et métal lus par un estimateur public qui regarde seize photos d'une même vue à la fois, chacune sous une autre lampe.

    python -m labo.pbr_lampes lire <rasters de labo.refs> <lectures> --lot jeu:tier:poses:objet[,objet] [--images] [--dev cuda]      # par cellule de chaque vue : rugosité, métal, albédo, normale
    python -m labo.pbr_lampes pieces <pièces de labo.pieces3d> <lectures> <verites.json> <sortie> --objets a,b [--ailleurs sneakers=<pièces>]  # cote entre pièces, réglée sur les autres objets : `labo.reunir --plus <sortie>:1`
    python -m labo.pbr_lampes groupes <pièces> <lectures> <sortie> --objets a                                                   # rugosité par pièce seulement, pour le veto entre groupes : `labo.reunir --lisse <sortie>`
    python -m labo.pbr_lampes porte <sortie> <verites.json> [--couple d09_radio:4:5]                                             # le test qui décide de continuer

Nos têtes lisent quatre lampes éloignées et ne voient presque jamais le reflet d'une surface lisse : satiné et brillant y sont la même matière. LINO-UniPS (Li et al., arXiv 2506.18882, https://github.com/houyuanchen111/LINO_UniPS,
code et poids sous licence MIT) compare les photos d'un même pixel sous toutes ses lampes, sans connaître leur place : rien ne dépend d'un dôme (P8).

1. Seize lampes par vue, choisies par le maillage seul. Huit éloignées les unes des autres (`labo.lampes.choisir`), puis huit qui montrent le plus de surface encore jamais vue à moins de 4 degrés de son miroir.
2. Ce que le modèle attend : des photos linéaires (jamais de gamma), à trois couleurs, sans fond, dans un carré dont le côté est un multiple de 512. Chaque photo est divisée par un nombre à elle, tiré entre sa moyenne et son maximum à
   l'apprentissage : l'exposition d'une lampe ne compte donc pas, et une valeur peut dépasser 1. On garde les reflets entiers. Leur maximum écraserait la photo : il est borné à dix fois la moyenne, et l'on prend le milieu. Rien n'est tiré au sort.
3. Le modèle décide par paquets de 2 048 pixels pris au hasard dans l'objet (graine fixe). Un carré de 1 024 se lit en quatre images entrelacées, comme chez les auteurs.
4. Une pièce est décrite là où une des lampes lues est à moins de 4 degrés du miroir, vue par vue, chaque vue pesant la surface qu'elle y montre. Une pièce jamais vue au miroir, ou sur trop peu de cellules, se tait.
   C'est nécessaire, mesuré sur la radio : là où aucune lampe n'est au miroir, le modèle étend la rugosité du voisin. La façade brillante (0,08 dans la scène) est lue 0,09 au miroir, mais 0,35 dans une vue où seul le cadre satiné brille.
5. La cote ne lit que la rugosité, en logarithme (la largeur d'un reflet se compare par rapport, pas par différence), et le métal. L'albédo est écrit mais ne compte pas : la couleur trompe déjà les autres avis (E193). Un écart plus grand ne peut que baisser la cote. Bornes : -4 et +1, deux rugosités égales ne prouvent pas grand-chose.

Gardes : aucune vérité pendant `lire`. `pieces` règle cinq nombres sur les pièces des autres objets, jamais sur l'objet lu, ni sur `sneakers`, `minotaur` et `d12_jarre` (les mêmes que dans la somme des avis). Le code des auteurs reste hors du dépôt (`LINO`, par défaut ~/essais31/lino) : seuls ses blocs de
réseau sont chargés, sans leur boucle d'essai, et les poids se lisent sans exécuter de code (`weights_only`), empreinte vérifiée.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time
import types
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

LINO = Path(os.environ.get("LINO", Path.home() / "essais31/lino"))  # code/ : le dépôt des auteurs (4ddb411), poids/lino_pbr.pth, lib/ : paquets ajoutés s'il en faut
EMPREINTE = "b02dd1726093011d47ad2b2390245af7ea0e6c282cc3bf9a20e06a5964c1757a"
TUILE, FIN, PAQUET, PREFIXE = 512, 256, 2048, 7  # côté lu d'un coup, côté de l'encodeur, pixels qui se parlent, jetons qui ne sont pas des images
PIC = 10.0                       # un reflet compte au plus pour tant de fois la moyenne dans l'exposition
MIROIR = 4.0                     # degrés entre la normale et le demi-vecteur
CELLULES, VUES_SURES = 30, 2     # cellules au miroir pour qu'une pièce parle, et vues en dessous desquelles son erreur double
PLANCHER = (0.15, 0.05)          # erreur jamais plus petite, logarithme de la rugosité puis métal
BORNES = (-4.0, 1.0)
RAPPORT, SURS, MINCE, PIECES = 1.6, 3.0, 0.10, 2  # veto entre groupes : rapport de rugosité, dispersions à dépasser, dispersion jamais plus petite (logarithme), pièces lues de chaque côté


# ------------------------------------------------------------------------------------------------ le modèle des auteurs, sans ce qui l'entoure


def blocs(dossier):
    """Les modules de réseau des auteurs. Leur `__init__` appelle un cadre d'apprentissage absent d'ici : on pose des paquets vides à sa place, et l'on ne lit que les fichiers de couches."""
    import importlib

    if (dossier / "lib").exists():
        sys.path.append(str(dossier / "lib"))  # à la fin : rien de l'environnement n'est remplacé
    for nom in ("src", "src.models"):
        m = types.ModuleType(nom)
        m.__path__ = [str(dossier / "code" / nom.replace(".", "/"))]
        sys.modules[nom] = m
    if "pywt" not in sys.modules:  # une seule ondelette sert, celle de Haar
        r = math.sqrt(0.5)
        haar = types.SimpleNamespace(dec_lo=[r, r], dec_hi=[-r, r], rec_lo=[r, r], rec_hi=[r, -r])
        sys.modules["pywt"] = types.SimpleNamespace(Wavelet=lambda nom: {"db1": haar}[nom])
    sys.modules.setdefault("kornia", types.ModuleType("kornia"))  # importé par les auteurs pour une fonction qui ne sert pas ici
    return importlib.import_module("src.models.module.utils"), importlib.import_module("src.models.utils.transformer")


class Tete(nn.Module):
    def __init__(self, d, sortie, sure=False):
        super().__init__()
        self.regression = nn.Sequential(nn.Linear(d, d // 2), nn.ReLU())
        self.out_layer = nn.Linear(d // 2, sortie)
        if sure:
            self.confi_layer = nn.Linear(d // 2, 1)

    def forward(self, x):
        return self.out_layer(self.regression(x))


class Reseau(nn.Module):
    """Le même réseau que `Net_pbr_module` (mêmes noms de poids), où les photos passent une par une là où elles ne se parlent pas : la mémoire suit le nombre de pixels de l'objet, pas la taille du carré."""

    def __init__(self, dossier=LINO):
        super().__init__()
        self.u, t = blocs(dossier)
        self.image_encoder = self.u.ScaleInvariantSpatialLightImageEncoder(4, use_efficient_attention=False)
        self.glc_upsample = self.u.GLC_Upsample(256, num_enc_sab=1, dim_hidden=256, dim_feedforward=1024, use_efficient_attention=True)
        self.glc_aggregation = self.u.GLC_Aggregation(256, num_agg_transformer=2, dim_aggout=384, dim_feedforward=1024, use_efficient_attention=False)
        self.img_embedding = nn.Sequential(nn.Linear(3, 32), nn.LeakyReLU(), nn.Linear(32, 256))
        r = nn.Module()
        r.comm = t.CommunicationBlock(384, num_enc_sab=1, dim_hidden=384, ln=True, dim_feedforward=1024, use_efficient_attention=True)
        r.prediction_normal, r.prediction_base, r.prediction_rough, r.prediction_metal = Tete(384, 3, True), Tete(384, 3), Tete(384, 1), Tete(384, 1)
        self.regressor = r

    @staticmethod
    def charger(dossier=LINO, dev="cuda"):
        f = dossier / "poids/lino_pbr.pth"
        assert hashlib.sha256(f.read_bytes()).hexdigest() == EMPREINTE, f"{f} : ce ne sont pas les poids attendus"
        n = Reseau(dossier)
        w = torch.load(f, map_location="cpu", weights_only=True)
        n.load_state_dict({k: v for k, v in w.items() if "_tokens_proj." not in k}, strict=True)  # quatre poids de deux couches que le code publié n'a plus. Les 617 autres doivent tous trouver leur place
        return n.eval().requires_grad_(False).to(dev)

    def decrire(self, x, ids):
        """Description de chaque pixel de l'objet sous chaque lampe [pixels, lampes, 256]. `x` [lampes, 3, 512, 512], `ids` : pixels de l'objet."""
        e, demi = self.image_encoder, torch.bfloat16
        n, zero, lot = len(x), np.array([len(x)]), 1 if x.device.type == "cpu" else 4  # images fondues ensemble : une seule au processeur, où la mémoire est comptée
        petit = F.interpolate(x, size=(FIN, FIN), mode="bilinear", align_corners=True).to(demi)
        onde = self.u.wavelet_transform(x.to(demi), e.wt_filter.to(x.device)).transpose(1, 2).flatten(0, 1)  # [4 lampes, 3, 256, 256]
        a, b = (e.backbone(y[None], zero)[0][:, :, PREFIXE:] for y in (petit, onde))
        g = torch.arange(-5, 6, device=x.device, dtype=torch.float32)
        g = torch.exp(-(g**2) / 2) / torch.exp(-(g**2) / 2).sum()
        sortie = torch.empty(len(ids), n, e.feat_dim, dtype=demi, device=x.device)
        for i in range(n):
            f = F.interpolate(e.fusion(a[i : i + 1], zero, lot).float(), size=(TUILE, TUILE), mode="bilinear", align_corners=True)
            f = f + self.u.inverse_wavelet_transform(e.fusion(b[4 * i : 4 * i + 4], zero, lot).transpose(0, 1)[None], e.iwt_filter.to(x.device)).float()
            with torch.autocast(x.device.type, enabled=False):  # leur flou gaussien, en deux passes
                f = f.transpose(0, 1)
                f = F.conv2d(F.conv2d(f, g[None, None, :, None], padding=(5, 0)), g[None, None, None], padding=(0, 5))
            sortie[:, i] = f.flatten(1)[:, ids].T.to(demi)
        return sortie

    def decider(self, o, g):
        """Neuf valeurs par pixel : normale, albédo, rugosité, métal, sûreté. `o` [paquets, 2 048, lampes, 3] couleurs, `g` [..., 256] descriptions."""
        p, k = o.shape[:2]
        o = self.img_embedding(o.flatten(0, 1))
        x = self.glc_aggregation(o + self.glc_upsample(o + g.flatten(0, 1)))
        r = self.regressor
        x = torch.cat([r.comm(y[None]) for y in x.reshape(p, k, -1)])  # un paquet à la fois : leur attention mêle les paquets d'un même lot, et rend alors du bruit
        sure = r.prediction_normal.confi_layer(r.prediction_normal.regression(x)).sigmoid()
        return torch.cat([F.normalize(r.prediction_normal(x).float(), dim=-1), *((t(x).float().clamp(-1, 1) + 1) / 2 for t in (r.prediction_base, r.prediction_rough, r.prediction_metal)), sure.float()], -1).flatten(0, 1)

    @torch.no_grad()
    def tuile(self, x, masque, paquets=4, graine=0):
        """[9, 512, 512] pour les photos `x` [lampes, 3, 512, 512] déjà exposées."""
        dev = x.device
        x, ids = x * masque, masque.flatten().nonzero()[:, 0]
        toile = torch.zeros(9, TUILE * TUILE, device=dev)
        if not len(ids):
            return toile.view(9, TUILE, TUILE)
        with torch.autocast(dev.type, dtype=torch.bfloat16):
            g, o = self.decrire(x, ids), x.flatten(2)[:, :, ids].permute(2, 0, 1)
            ordre = torch.randperm(len(ids), generator=torch.Generator().manual_seed(graine)).to(dev)
            k = min(PAQUET, len(ids))
            ordre = torch.cat([ordre, ordre[: -len(ordre) % k]])  # le dernier paquet se complète avec des pixels déjà lus
            for lot in ordre.view(-1, k).split(paquets):
                toile[:, ids[lot.flatten()]] = self.decider(o[lot], g[lot]).T
        return toile.view(9, TUILE, TUILE)


def exposer(x, masque):
    """Chaque photo [lampes, 3, h, w] divisée par le milieu entre sa moyenne et son maximum dans l'objet, ce maximum borné à `PIC` moyennes. Rien n'est coupé."""
    c = x.mean(1)[:, masque.bool()]
    m = c.mean(1)
    return x / ((m + torch.minimum(c.amax(1), PIC * m)) / 2 + 1e-6)[:, None, None, None]


def cadrer(masque, marge=8):
    """(y0, x0, côté) du carré qui contient l'objet. Il peut dépasser de la photo : ce qui dépasse est noir."""
    y, x = np.nonzero(masque)
    c = max(np.ptp(y), np.ptp(x)) + 1 + 2 * marge
    return int(y.min() + y.max() + 1 - c) // 2, int(x.min() + x.max() + 1 - c) // 2, int(c)


def cartes(net, photos, masque, cote_max=1024, exposer=exposer):
    """Cartes [9, h, w] d'une vue. `photos` [lampes, h, w, 3] linéaires (tenseur), `masque` [h, w] booléen."""
    dev, (h, w) = photos.device, masque.shape
    y0, x0, c = cadrer(masque)
    s = max(TUILE, min(cote_max, c // TUILE * TUILE))
    gy, gx = (torch.arange(c, device=dev) + v for v in (y0, x0))
    dedans = ((gy >= 0) & (gy < h))[:, None] & ((gx >= 0) & (gx < w))[None]
    m = torch.as_tensor(masque, device=dev)[gy.clamp(0, h - 1)][:, gx.clamp(0, w - 1)] & dedans
    carre = photos[:, gy.clamp(0, h - 1)][:, :, gx.clamp(0, w - 1)].permute(0, 3, 1, 2).float() * m
    part = F.interpolate(m[None, None].float(), size=(s, s), mode="bilinear", antialias=True)[0]
    x = F.interpolate(carre, size=(s, s), mode="bilinear", antialias=True) / part.clamp_min(1e-3)  # le noir du dehors ne déborde pas dans l'objet. Pas de bicubique : il fait des creux autour d'un reflet
    M = (part > 0.5).float()
    x, k = exposer(x * M, M[0]), s // TUILE
    toile = torch.zeros(9, s, s, device=dev)
    for i in range(k):
        for j in range(k):
            toile[:, i::k, j::k] = net.tuile(x[:, :, i::k, j::k], M[:, i::k, j::k])
    r, poids = (F.interpolate(v[None], size=(c, c), mode="bilinear", antialias=True) for v in (toile * M, M))
    r = torch.where(poids > 0.05, r / poids.clamp_min(0.05), float("nan"))  # un fil trop mince pour le carré n'a pas été lu : il ne vaut pas 0, donc « parfaitement lisse »
    sortie = torch.full((9, h, w), float("nan"), device=dev)
    sortie[:, gy[:, None].expand(c, c)[m], gx[None].expand(c, c)[m]] = r[0][:, m]
    return sortie


# ------------------------------------------------------------------------------------------------ les lampes, les photos, les cellules


def angles(P, N, C, S, eclaire):
    """Degrés entre la normale et le demi-vecteur [points, lampes], 180 dans l'ombre. `P`, `N` [n, 3], `C` la caméra, `S` [L, 3] les lampes."""
    dire = lambda v: v / np.linalg.norm(v, axis=-1, keepdims=True)
    H = dire(dire(C - P)[:, None] + dire(S[None] - P[:, None]))
    return np.where(eclaire, np.degrees(np.arccos(np.clip((H * N[:, None]).sum(-1), -1, 1))), 180.0)


def lampes_a_lire(directions, A, aire, k=16):
    """`k` lampes : une moitié éloignées les unes des autres, puis celles qui montrent le plus de surface encore jamais vue au miroir. `A` : `angles`, `aire` de chaque point. Rend aussi la part de surface vue au miroir à chaque étape."""
    from labo.lampes import choisir

    part = ((A < 180) * aire[:, None]).sum(0) / aire.sum()
    pris = choisir(directions, part, k // 2)
    reste = aire * (A[:, pris].min(1) >= MIROIR)
    avant = 1 - reste.sum() / aire.sum()
    while len(pris) < k:
        gain = ((A < MIROIR) * reste[:, None]).sum(0)
        gain[pris] = -1
        gain[part <= 0] = -1
        if gain.max() <= 0:  # plus rien à découvrir : des lampes éloignées des autres
            pris += [j for j in choisir(directions, part, len(part)) if j not in pris][: k - len(pris)]
            break
        pris.append(int(gain.argmax()))
        reste = reste * (A[:, pris[-1]] >= MIROIR)
    return pris, (float(avant), float(1 - reste.sum() / aire.sum()))


def photos_de(lot, pris):
    """Photos [lampes, H q, W q, 3] linéaires, chacune divisée par l'éclairement calculé de sa lampe, comme `labo.lampes.images`, et masque. Un pixel hors du maillage prend le plus proche qui y est."""
    from scipy import ndimage

    from labo.lampes import BLOC, eclairement

    h, w = lot.H * lot.q, lot.W * lot.q
    touche, r = lot.Ng.abs().sum(1) > 0, torch.empty(len(lot.px), len(pris), 3, device=lot.P.device)
    for a in range(0, len(lot.px), BLOC):
        s = slice(a, a + BLOC)
        r[s] = math.pi * lot.Y[s][:, pris] / eclairement(lot.P[s], lot.Lp[0], lot.La[0], lot.mu, lot.I0)[1][:, pris, None]
    toile = torch.zeros(len(pris), h * w, 3, device=r.device)
    toile[:, lot.px] = r.clamp_min(0).transpose(0, 1)
    masque, connu = torch.zeros(2, h * w, dtype=torch.bool, device=r.device)
    masque[lot.px], connu[lot.px[touche]] = True, True
    toile, masque, connu = toile.view(-1, h, w, 3), masque.view(h, w).cpu().numpy(), connu.view(h, w).cpu().numpy()
    trou = masque & ~connu
    if trou.any() and connu.any():
        i = ndimage.distance_transform_edt(~connu, return_distances=False, return_indices=True)[:, trou]
        y, x = (torch.as_tensor(v, device=r.device) for v in np.nonzero(trou))
        toile[:, y, x] = toile[:, torch.as_tensor(i[0], device=r.device), torch.as_tensor(i[1], device=r.device)]
    return toile, masque


def par_cellule(C, lot):
    """Moyenne des cartes [9, h, w] sur les pixels lus de chaque cellule [cellules, 9]. NaN pour une cellule sans pixel lu."""
    v = C.flatten(1)[:, lot.px].T
    lu = torch.isfinite(v).all(1)
    s = torch.zeros(len(lot.grille), 9, device=v.device).index_add_(0, lot.cellule[lu], v[lu])
    return (s / torch.bincount(lot.cellule[lu], minlength=len(s))[:, None]).cpu().numpy()


def planche(C, photo, masque, chemin):
    """Côte à côte : la photo la plus éclairée, l'albédo, la rugosité, le métal, la normale. Pour l'oeil."""
    from PIL import Image

    from labo.lampes import _srgb

    p = _srgb(photo / photo[torch.as_tensor(masque, device=photo.device)].quantile(0.97))
    f = [p, C[3:6].permute(1, 2, 0), *(C[i][..., None].expand(-1, -1, 3) for i in (6, 7)), (C[:3].permute(1, 2, 0) + 1) / 2]
    im = torch.cat([x.nan_to_num(0) * torch.as_tensor(masque, device=x.device)[..., None] for x in f], 1)
    Image.fromarray((255 * im.clamp(0, 1)).byte().cpu().numpy()).save(chemin)


def lire(a):
    from affinite_contexte.descripteurs import depuis_cache
    from affinite_contexte.extraction import _eclaires, extraire
    from affinite_contexte.garde import GARDE_VERITE
    from affinite_contexte.lecture import charger_scene
    from labo.visuel import cellules_du_raster, permettre

    jeu, tier, poses, objets = a.lot.split(":")
    a.sortie.mkdir(parents=True, exist_ok=True)
    net = Reseau.charger(a.lino, a.dev)
    with GARDE_VERITE:
        for objet in objets.split(","):
            permettre(objet, a.preuve_finale)
            scene = charger_scene(jeu, objet, tier)
            toutes = list(scene.poses)

            def preparer(nom):
                """Au processeur : la vue, les angles au miroir et le choix des lampes."""
                d = torch.load(a.rasters / f"{nom}.pt", weights_only=False)
                cellules_du_raster(d)
                scene.poses, k = toutes, int(d["ref"])
                c = extraire(scene, k, 1)
                assert all(np.array_equal(c[x], d["place"][x]) for x in ("forme", "origine", "cellules")), f"{nom} : cadre différent"
                P, N = (c[x][c["rep"]].astype(np.float64) for x in ("points", "normales"))
                sur = c["touche"][c["rep"]] & (d["N"].float().abs().sum(1).numpy() > 0)  # `labo.envers` a mis à zéro l'envers des parois de `sneakers` : ces cellules portent la pièce d'une voisine
                A = np.full((len(P), int(c["n_led"])), 180.0)
                A[sur] = angles(P[sur], N[sur], c["cameras"][0], c["led_pos"][0], _eclaires(scene, k, P[sur], N[sur]))
                v = c["cameras"][0] - P
                aire = sur / np.clip((v * N).sum(1) / np.linalg.norm(v, axis=1), 0.2, 1)
                return nom, k, c, A, aire, *lampes_a_lire(c["led_pos"][0] - P[sur].mean(0), A, aire, a.lampes)

            noms = [n for n in (f"{objet}_{tier}_p{int(p):02d}_v8__0" for p in poses.split(",")) if a.refaire or not (a.sortie / f"{n}.npz").exists()]
            with ThreadPoolExecutor(1) as ex:  # une vue d'avance : la carte n'attend pas le lancer de rayons
                suite = ex.submit(preparer, noms[0]) if noms else None
                for i in range(len(noms)):
                    nom, k, c, A, aire, pris, part = suite.result()
                    suite = ex.submit(preparer, noms[i + 1]) if i + 1 < len(noms) else None  # une seule : les vues prêtes ne s'entassent pas en mémoire
                    t = time.time()
                    lot = depuis_cache(c, None, a.dev)
                    photos, masque = photos_de(lot, pris)
                    C = cartes(net, photos, masque, a.cote_max)
                    x = par_cellule(C, lot)
                    aire = aire * np.isfinite(x).all(1)
                    n = lot.Ng[lot.rep] @ lot.axes * torch.tensor([1.0, -1.0, -1.0], device=lot.P.device)  # repère du modèle : y vers le haut, z vers la caméra
                    n, sur = n.cpu().numpy(), aire > 0
                    ecart = np.degrees(np.arccos(np.clip((n * x[:, :3]).sum(1) / np.linalg.norm(x[:, :3], axis=1).clip(1e-6), -1, 1)))[sur]
                    np.savez_compressed(a.sortie / f"{nom}.tmp.npz", rugosite=x[:, 6].astype(np.float32), metal=x[:, 7].astype(np.float32), albedo=x[:, 3:6].astype(np.float32), normale=x[:, :3].astype(np.float32), sure=x[:, 8].astype(np.float32),
                                        miroir=A[:, pris].min(1).astype(np.float32), aire=aire.astype(np.float32), lampes=np.array(pris), ref=k, forme=c["forme"], origine=c["origine"], cellules=c["cellules"])
                    (a.sortie / f"{nom}.tmp.npz").replace(a.sortie / f"{nom}.npz")  # coupée en route, une vue se relit, elle ne reste pas à moitié écrite
                    if a.images:
                        j = int(photos.mean((1, 2, 3)).argmax())
                        planche(C, photos[j], masque, a.sortie / f"{nom}.png")
                    print(f"{nom} {masque.shape} lampes {pris}, au miroir {part[0]:.0%} puis {part[1]:.0%} de la surface, normales à {np.median(ecart):.1f}° du maillage (médiane), {time.time() - t:.0f} s", flush=True)
    assert GARDE_VERITE.verite_open_count == 0


# ------------------------------------------------------------------------------------------------ entre pièces


def decrire(X):
    """{pièce: [log rugosité, erreur, métal, erreur, cellules, vues, part au miroir]}. `X` : par vue (pièce de chaque cellule, valeurs [cellules, 2], angle au miroir, aire). L'erreur vient de la dispersion entre vues, jamais sous `PLANCHER`."""
    R, S, tout = {}, {}, {}
    for piece, v, miroir, aire in X:
        for k in np.unique(piece[piece >= 0]):
            i = (piece == k) & (aire > 0)
            tout[k] = tout.get(k, 0) + aire[i].sum()
            i &= miroir < MIROIR
            if i.any():
                S.setdefault(int(k), []).append((np.average(v[i], axis=0, weights=aire[i]), aire[i].sum(), i.sum()))
    for k, L in S.items():
        m, w, n = np.array([x[0] for x in L]), np.array([x[1] for x in L]), sum(x[2] for x in L)
        if n < CELLULES:
            continue
        moyenne = np.average(m, axis=0, weights=w)
        vues = w.sum() ** 2 / (w**2).sum()  # vues qui comptent vraiment
        e = np.sqrt(np.average((m - moyenne) ** 2, axis=0, weights=w) / vues + np.square(PLANCHER) * (4 if len(L) < VUES_SURES else 1))
        R[k] = [float(moyenne[0]), float(e[0]), float(moyenne[1]), float(e[1]), int(n), len(L), float(w.sum() / tout[k])]
    return R


def lire_pieces(objet, pieces, lectures):
    """(description des pièces, combien de pièces, empreinte du découpage, vues lues sur vues découpées)."""
    from labo.trame import empreinte

    d, X = pieces / objet / "3d", []
    with np.load(d / f"{objet}_surface.npz") as z:
        l = z["matiere"].astype(np.int64)
    for f in sorted(lectures.glob(f"{objet}_*__0.npz")):
        with np.load(f) as z, np.load(d / f"{f.stem.removesuffix('__0')}.npz") as p:
            o = np.argsort(p["cellules"])
            assert np.array_equal(p["cellules"][o], z["cellules"]) and np.array_equal(p["forme"], z["forme"]), f"{f.stem} : pièces et lecture n'ont pas les mêmes cellules"
            X.append((p["e"].astype(np.int64)[o], np.stack([np.log(z["rugosite"].clip(0.02)), z["metal"]], 1).astype(np.float64), z["miroir"], z["aire"].astype(np.float64)))
    assert X, f"{objet} : aucune lecture"
    return decrire(X), int(l.max()) + 1, empreinte(l), f"{len(X)} vues sur {len(list(d.glob(f'{objet}_*_v8.npz')))}"


def traits(a, b):
    """Cinq nombres par couple de pièces, `a` et `b` [n, 4] (log rugosité, erreur, métal, erreur). Plus l'écart est grand, plus ils baissent."""
    a, b = np.atleast_2d(a), np.atleast_2d(b)
    d, e = np.abs(a[:, [0, 2]] - b[:, [0, 2]]), np.hypot(a[:, [1, 3]], b[:, [1, 3]])
    return np.concatenate([np.ones((len(d), 1)), -np.log1p(d / e), -d * (1, 5)], 1)


def couples(P):
    """(traits, même matière, poids) des couples de pièces d'un objet, `P` [(matière, description)]. Chaque couple de matières pèse pareil, et « même » autant que « autre »."""
    L = [(x, y, a == b, tuple(sorted((a, b)))) for (a, x), (b, y) in combinations(P, 2)]
    memes = {c for *_, m, c in L if m}
    if not memes or len(memes) == len({c for *_, c in L}):
        return None
    n = {}
    for *_, c in L:
        n[c] = n.get(c, 0) + 1
    return traits([x[:4] for x, *_ in L], [y[:4] for _, y, *_ in L]), np.array([m for *_, m, _ in L]), np.array([1 / n[c] / (len(memes) if m else len(n) - len(memes)) for *_, m, c in L])


def regler(V, sauf=()):
    """Cinq poids par régression logistique sur les objets autres que `sauf`. Un écart ne peut que baisser la cote : quatre poids sont positifs. `V` : {objet: [(matière, description)]}."""
    from scipy.optimize import minimize

    C = [c for o, p in V.items() if o not in sauf and (c := couples(p)) is not None]
    assert C, "aucun autre objet à deux matières pour régler la cote"
    X, y, w = np.concatenate([c[0] for c in C]), np.concatenate([c[1] for c in C]) * 2.0 - 1, np.concatenate([c[2] for c in C])
    w = w / w.sum()
    f = lambda b: float((w * np.logaddexp(0, -y * (X @ b))).sum() + 1e-3 * (b[1:] ** 2).sum())
    return minimize(f, np.r_[1.0, np.full(4, 0.1)], method="L-BFGS-B", bounds=[(None, None)] + [(0, None)] * 4).x


def matrice(G, K, b):
    """(cote [K, K], 1 où elle parle)."""
    c, sure, n = np.zeros((K, K)), np.zeros((K, K)), sorted(G)
    if len(n) > 1:
        i, j = np.triu_indices(len(n), 1)
        x, n = np.array([G[k][:4] for k in n]), np.array(n)
        v = np.clip(traits(x[i], x[j]) @ b, *BORNES)
        c[n[i], n[j]] = c[n[j], n[i]] = v
        sure[n[i], n[j]] = sure[n[j], n[i]] = 1
    return c, sure


def pieces(a):
    from labo.reel.empiler import HORS_REGLE

    W, ou = json.loads(a.verites.read_text(encoding="utf-8")), dict(x.split("=", 1) for x in a.ailleurs)
    G = {o: lire_pieces(o, Path(ou.get(o, a.pieces)), a.lectures) for o in a.objets}
    V = {o: [(W[o][str(k)], x) for k, x in g.items() if str(k) in W.get(o, {})] for o, (g, *_) in G.items() if o not in ("minotaur", "sneakers", *HORS_REGLE)}
    a.sortie.mkdir(parents=True, exist_ok=True)
    for o, (g, K, nom, vues) in G.items():
        b = regler(V, (o,))
        c, sure = matrice(g, K, b)
        np.savez(a.sortie / f"{o}.npz", cote=c, sure=sure, pieces=nom, bornes=np.array(BORNES), z=np.array([[k, *x] for k, x in g.items()], float).reshape(-1, 8), poids=b)
        a_ecart = lambda r, m: float(np.clip(traits([0, 0.2, 0, 0.06], [math.log(r), 0.2, m, 0.06]) @ b, *BORNES)[0])
        print(f"{o:16s} {len(g):3d} pièces lues sur {K}, {vues}, cote à écart nul {a_ecart(1, 0):+.2f}, à rugosité 1,5 fois {a_ecart(1.5, 0):+.2f}, 4 fois {a_ecart(4, 0):+.2f}, à 0,5 de métal {a_ecart(1, 0.5):+.2f}", flush=True)


def groupes(a):
    """La rugosité de chaque pièce d'un objet, sans aucune cote ni vérité : ce que lit le veto entre groupes (`labo.reunir --lisse`)."""
    a.sortie.mkdir(parents=True, exist_ok=True)
    for o in a.objets:
        g, K, nom, vues = lire_pieces(o, a.pieces, a.lectures)
        np.savez(a.sortie / f"{o}.npz", z=np.array([[k, *x] for k, x in g.items()], float).reshape(-1, 8), pieces=nom)
        print(f"{o:16s} {len(g):3d} pièces lues sur {K}, {vues}", flush=True)


def resume(X):
    """(logarithme de la rugosité, dispersion) d'un groupe de pièces, ou rien s'il en a trop peu de lues. `X` [pièces, 1], NaN pour une pièce muette."""
    x = X[np.isfinite(X[:, 0]), 0]
    if len(x) < PIECES:
        return None
    m = np.median(x)
    return m, max(MINCE, 1.48 * np.median(np.abs(x - m)))


def deux_matieres(a, b):
    """Deux groupes dont l'un est franchement plus lisse que l'autre : leur rapport dépasse `RAPPORT` et `SURS` dispersions. Une pièce seule se trompe souvent (19 % des couples d'un même aluminium), un groupe entier bien moins."""
    return a is not None and b is not None and abs(a[0] - b[0]) > max(math.log(RAPPORT), SURS * math.hypot(a[1], b[1]))


def dispersion(L):
    """Écart-type des pièces autour de leur matière, réuni sur toutes les matières qui en ont deux au moins, chacune pesant ses degrés de liberté. `L` : [valeurs des pièces d'une matière]."""
    s = [(((v - v.mean()) ** 2).sum(), len(v) - 1) for v in L if len(v) > 1]
    return math.sqrt(sum(x for x, _ in s) / sum(n for _, n in s)) if s else float("inf")


def porte(a):
    """Deux conditions, écrites d'avance : le couple demandé à trois dispersions au moins, et 5 % au plus des couples d'une même matière sous -1. La dispersion est la plus grande des deux : celle du couple, ou celle de toutes les
    matières lues. Il faut deux pièces lues de chaque côté du couple : une mesure muette, ou lue sur une seule pièce, ne passe pas."""
    W, (objet, x, y) = json.loads(a.verites.read_text(encoding="utf-8")), a.couple.split(":")
    x, y, total, sous, tout, deux = int(x), int(y), 0, 0, [], [np.zeros(0)] * 2
    for f in sorted(a.sortie.glob("*.npz")):
        o = f.stem
        if a.objets and o not in a.objets:
            continue
        with np.load(f) as z:
            Z, c, sure = z["z"], z["cote"], z["sure"] > 0
        m = np.array([W.get(o, {}).get(str(int(k)), 0) for k in Z[:, 0]])
        Z, m = Z[m > 0], m[m > 0]
        i, j = np.triu_indices(len(m), 1)
        k = Z[:, 0].astype(int)
        v, meme = c[k[i], k[j]], (m[i] == m[j]) & sure[k[i], k[j]]
        total, sous = total + meme.sum(), sous + (v[meme] < -1).sum()
        print(f"{o:14s} {len(m):3d} pièces pures lues sur {len(W.get(o, {}))}, même matière sous -1 : {(v[meme] < -1).mean() if meme.any() else 0:4.0%} de {meme.sum()}, deux matières sous -1 : {(v[~meme] < -1).mean() if (~meme).any() else 0:4.0%} de {(~meme).sum()}")
        for q in np.unique(m):
            print(f"    matière {q:2d} : {(m == q).sum():3d} pièces, rugosité {math.exp(Z[m == q, 1].mean()):.2f} (à {math.exp(Z[m == q, 1].std()):.2f} fois près), métal {Z[m == q, 3].mean():.2f} ± {Z[m == q, 3].std():.2f}")
        tout += [Z[m == q, 1] for q in np.unique(m)]
        if o == objet:
            deux = [Z[m == q, 1] for q in (x, y)]
            entre = ((m[i] == x) & (m[j] == y)) | ((m[i] == y) & (m[j] == x))
            print(f"    entre {x} et {y} : cote moyenne {v[entre].mean() if entre.any() else 0:+.2f} sur {entre.sum()} couples")
    part, s = sous / max(total, 1), max((d for d in (dispersion(deux), dispersion(tout)) if np.isfinite(d)), default=float("inf"))
    ecart, assez = abs(deux[0].mean() - deux[1].mean()) / max(s, 1e-9) if min(map(len, deux)) else 0.0, min(map(len, deux)) >= 2
    print(f"PORTE {'TENUE' if ecart >= 3 and assez and part <= 0.05 and total else 'MANQUÉE'} : couple à {ecart:.1f} dispersions de {s:.2f} (3 au moins), lu sur {len(deux[0])} et {len(deux[1])} pièces (2 au moins), {part:.1%} des {total} couples d'une même matière sous -1 (5 % au plus)")


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("lire")
    q.add_argument("rasters", type=Path)
    q.add_argument("sortie", type=Path)
    q.add_argument("--lot", required=True)
    q.add_argument("--lampes", type=int, default=16)
    q.add_argument("--cote_max", type=int, default=1024, help="côté du carré lu, multiple de 512. 1024 : quatre images entrelacées")
    q.add_argument("--images", action="store_true", help="une planche par vue : photo, albédo, rugosité, métal, normale")
    q.add_argument("--refaire", action="store_true")
    q.add_argument("--lino", type=Path, default=LINO)
    q.add_argument("--dev", default="cuda")
    q.add_argument("--preuve_finale", action="store_true")
    q.set_defaults(faire=lire)
    q = s.add_parser("pieces")
    q.add_argument("pieces", type=Path)
    q.add_argument("lectures", type=Path)
    q.add_argument("verites", type=Path, help="{objet: {pièce: matière}}, pour régler sur les autres objets")
    q.add_argument("sortie", type=Path)
    q.add_argument("--objets", type=lambda x: x.split(","), required=True)
    q.add_argument("--ailleurs", nargs="*", default=[], help="objet=<dossier de pièces> pour ceux qui ne sont pas dans le premier")
    q.set_defaults(faire=pieces)
    q = s.add_parser("groupes")
    q.add_argument("pieces", type=Path)
    q.add_argument("lectures", type=Path)
    q.add_argument("sortie", type=Path)
    q.add_argument("--objets", type=lambda x: x.split(","), required=True)
    q.set_defaults(faire=groupes)
    q = s.add_parser("porte")
    q.add_argument("sortie", type=Path)
    q.add_argument("verites", type=Path)
    q.add_argument("--couple", default="d09_radio:4:5", help="objet:matière:matière, ici le plastique brillant et le satiné")
    q.add_argument("--objets", type=lambda x: x.split(","))
    q.set_defaults(faire=porte)
    a = p.parse_args(argv)
    assert "straw_hat" not in (getattr(a, "objets", None) or []), "straw_hat ne se lit pas ici"
    a.faire(a)


if __name__ == "__main__":
    principal()

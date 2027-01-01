"""E146 : une tête visuelle fine. Une description tous les deux pixels, au lieu d'un carré de seize.

    python -m labo.tete_fine apprendre <sortie.pt> --simulees <liste.json de labo.lampes> [--photos <DMS> --dumas <DuMaS>] [--pas 9000]
    python -m labo.tete_fine decrire <photos de labo.lampes reel> <avis> --tete <tete.pt> [--lampes base+4] [--cote 1024-1536]

Les têtes d'avant lisent DINOv3 par carrés de 16 pixels : floues sur 3 à 5 mm, elles ne voient pas une trame et mêlent deux pièces voisines (plafond de 0,755 sur `sneakers` même avec la bonne matière par région, E145).
Ici deux branches lisent les mêmes photos lampe par lampe : DINOv3 gelé dit de quoi il s'agit, un petit réseau à convolutions, appris en entier, voit la trame et les bords au pixel. Elles se réunissent en remontant vers la pleine finesse.
Le nombre et l'ordre des lampes ne comptent pas : moyenne et maximum à chaque étage. Même formule que partout : log-cote = biais - |zi - zj|².

Deux pertes : des paires tirées dans toute la vue (`global`), et des paires proches, une sur deux près d'un bord (`local`), qui apprennent où une matière s'arrête.
Sortie au format de `labo.surface.second_avis`. Images décodées et transformées sur la carte graphique : les cœurs restent aux scènes.
"""

import argparse
import json
import math
import os
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch import nn
from torch.utils.checkpoint import checkpoint

from labo.greffe import greffer, regreffer
from labo.tete_lampes import TeteLampes, choisir_images, descripteurs, ordre_de
from labo.tete_visuelle import TISSU, VOISINES, charger_modele
from labo.visuel import GRIS, Bloc, nom_objet, permettre

PAS = 2  # pixels par description
PAQUET = int(os.environ.get("PAQUET", 6))  # images lues à la fois par DINOv3 : 1 quand la carte est partagée


FENETRE_MM, POINT_MM, FIN_MM = 6.0, 0.25, 0.30  # où se lit une trame, la finesse où la métrique de trame a appris, et la plus grossière qui la montre encore (les motifs vont de 1,1 à 2 mm)


def boite(x, k):
    """Moyenne glissante de `k` pixels, bords compris."""
    return F.avg_pool2d(x, k, 1, k // 2, count_include_pad=False)


class NormeLocale(nn.Module):
    """Une norme de groupe calculée sur la fenêtre autour de chaque pixel, et non sur toute l'image : le réseau de trame a appris sur des fenêtres isolées."""

    def __init__(self, groupes, canaux):
        super().__init__()
        self.groupes, self.weight, self.bias, self.k = groupes, nn.Parameter(torch.ones(canaux)), nn.Parameter(torch.zeros(canaux)), 25

    def forward(self, x):
        n, c, h, w = x.shape
        g = x.view(n * self.groupes, c // self.groupes, h, w)
        m = boite(g.mean(1, keepdim=True), self.k)
        v = (boite((g**2).mean(1, keepdim=True), self.k) - m**2).clamp_min(1e-5)
        return ((g - m) / v.sqrt()).view(n, c, h, w) * self.weight[:, None, None] + self.bias[:, None, None]


class Relief(nn.Module):
    """La métrique de trame (`labo.trame`) glissée sur toute l'image : mêmes couches, qui partent de ses poids, puis moyenne et maximum sur 6 mm. Rend ses cartes au pas de 2 et de 4 pixels."""

    def __init__(self, c=48):
        super().__init__()
        b = lambda i, o, pas=1: nn.Sequential(nn.Conv2d(i, o, 3, pas, 1), NormeLocale(4, o), nn.GELU())
        self.c = nn.Sequential(b(4, c), b(c, c), b(c, 2 * c, 2), b(2 * c, 2 * c), b(2 * c, 3 * c, 2), b(3 * c, 3 * c))
        self.t = nn.Sequential(nn.Conv2d(6 * c, 128, 1), nn.GELU())
        self.finesse = nn.Parameter(torch.zeros(128))
        self.larges = (2 * c, 3 * c + 128)

    def partir_de(self, trame):
        """Les couches de la métrique de trame. Sa première couche linéaire devient une convolution d'un pixel."""
        self.c.load_state_dict({k[2:]: v for k, v in trame.items() if k.startswith("c.")})
        self.t[0].weight.data.copy_(trame["t.0.weight"][:, :, None, None]), self.t[0].bias.data.copy_(trame["t.0.bias"])

    def forward(self, r, mm):
        """`r` [6, h, w], les canaux de `affinite_contexte.descripteurs`. Seules servent les pentes lues dans les photos (0 et 1), et la confiance comme masque. `mm` : taille d'un pixel."""
        k = lambda pas: max(3, round(FENETRE_MM / mm / pas) // 2 * 2 + 1)
        r = r.float()[None]
        sur = (r[:, 5:6] > 0.5).float()
        part = boite(sur, k(1)).clamp_min(0.05)
        t = r[:, :2] * r.new_tensor([1, -1])[:, None, None] * sur  # la seconde pente monte vers le haut de l'image, les lignes descendent : chaque pente suit maintenant son axe
        t = ((t - boite(t, k(1)) / part) * sur).clamp(-1.5, 1.5)
        force = (boite((t**2).mean(1, keepdim=True), k(1)) / part + 1e-5).sqrt()
        x, sorties = torch.cat([t / 0.2, t / force], 1).clamp(-6, 6), []
        for i, couche in enumerate(self.c):
            couche[1].k = k(2 ** ((i >= 2) + (i >= 4)))
            x = checkpoint(couche, x, use_reentrant=False) if torch.is_grad_enabled() else couche(x)  # au pas d'un pixel, ces cartes rempliraient la mémoire
            sorties.append(x)
        w = k(4)
        haut = F.max_pool2d(x, w, 1, w // 2)
        h = self.t(torch.cat([boite(x, w), haut], 1)) + self.finesse[:, None, None] * math.log2(mm / POINT_MM)
        ici = F.interpolate((r[:, 5:6] > 0).float(), scale_factor=0.25)
        return sorties[3], torch.cat([x, h], 1) * ici


class Fine(nn.Module):
    """Une tête à plusieurs lampes déjà apprise (`socle`, `labo.tete_lampes`) donne la description de chaque carré de 16 pixels. La branche fine y ajoute une correction tous les deux pixels, nulle au départ :
    la tête fine commence donc au niveau de la meilleure tête d'avant. Partie de rien, elle n'y arrivait pas (E146, premier essai)."""

    def __init__(self, dims, d=256, sortie=32, larges=(32, 96, 192), relief=False):
        """`relief` (E152) : une troisième branche lit le relief au pixel, tiré des trente photos par stéréophotométrie. La trame d'un tissu blanc y est nette, alors que la photo la noie."""
        super().__init__()
        self.dims, self.relief = list(dims), relief
        a, b, c = larges
        self.socle = TeteLampes(dims, large=d, sortie=sortie)
        self.role_fin = nn.Parameter(torch.zeros(2, a, 1, 1))
        self.e2 = nn.Sequential(nn.Conv2d(4, a, 5, 2, 2), nn.GroupNorm(1, a), nn.GELU(), nn.Conv2d(a, a, 3, 1, 1))
        self.e4 = nn.Sequential(nn.GroupNorm(1, a), nn.Conv2d(a, b, 2, 2), Bloc(b), Bloc(b))
        self.e8 = nn.Sequential(nn.GroupNorm(1, b), nn.Conv2d(b, c, 2, 2), Bloc(c), Bloc(c))
        self.trame = Relief() if relief else None
        r2, r4 = self.trame.larges if relief else (0, 0)
        self.m16 = nn.Sequential(nn.Conv2d(2 * d + sortie, d, 1), Bloc(d))
        self.m8 = nn.Sequential(nn.Conv2d(d + 2 * c + r4, c, 1), Bloc(c), Bloc(c))
        self.m4 = nn.Sequential(nn.Conv2d(c + 2 * b + r4, 128, 1), Bloc(128), Bloc(128))
        self.m2 = nn.Sequential(nn.Conv2d(128 + 2 * a + r2, 64, 1), Bloc(64), nn.GroupNorm(1, 64), nn.Conv2d(64, sortie, 1))
        nn.init.zeros_(self.m2[-1].weight), nn.init.zeros_(self.m2[-1].bias)

    @property
    def biais(self):
        return self.socle.biais

    def reprendre(self, etat):
        """Les poids d'une tête fine sans relief : ce qui lit le relief part de zéro, la tête rend d'abord la même chose."""
        mien = self.state_dict()
        for k, v in etat.items():
            if mien[k].shape != v.shape:  # les nouvelles entrées arrivent après les anciennes
                plein = torch.zeros_like(mien[k])
                plein[:, : v.shape[1]] = v
                v = plein
            mien[k] = v
        self.load_state_dict(mien)

    def forward(self, couches, toiles, base, relief=None, mm=POINT_MM):
        """`couches` : [K, D, g, g] par couche de DINOv3. `toiles` [K, 3, C, C] uint8, `base` [K], `relief` [6, C, C] ou rien, `mm` : taille d'un pixel. Rend z [32, C / 2, C / 2]."""
        x = toiles.float() / 255
        l = torch.log(x.pow(2.2).mean(1, keepdim=True) + 0.01)
        f2 = self.e2(torch.cat([2 * x - 1, l - l.mean(0, keepdim=True)], 1)) + self.role_fin[base.long()]
        f4 = self.e4(f2)
        f8 = self.e8(f4)
        reunir = lambda f: torch.cat([f.mean(0), f.amax(0)], 0)[None]
        gh, gw = couches[0].shape[-2:]
        gros = lambda v: v.T.reshape(1, -1, gh, gw)
        with torch.autocast(x.device.type, enabled=False):  # en pleine précision, comme le socle a appris
            h = self.socle.lire([c.flatten(2).transpose(1, 2) for c in couches], base)
            z16 = gros(self.socle.toutes(h))
        monter = lambda f: F.interpolate(f, scale_factor=2, mode="bilinear", align_corners=False)
        y = self.m16(torch.cat([gros(h), z16], 1))
        g2, g4, g8 = [], [], []
        if self.relief:
            f_, t_ = self.trame(x.new_zeros(6, *x.shape[-2:]) if relief is None else relief, mm)
            g2.append(f_ * (relief is not None)), g4.append(t_), g8.append(F.avg_pool2d(t_, 2))
        y = self.m8(torch.cat([monter(y), reunir(f8), *g8], 1))
        y = self.m4(torch.cat([monter(y), reunir(f4), *g4], 1))
        return (F.interpolate(z16.float(), scale_factor=16 // PAS, mode="bilinear", align_corners=False) + self.m2(torch.cat([monter(y), reunir(f2), *g2], 1)).float())[0]


# ------------------------------------------------------------------------------------------------ les exemples


class Octets(torch.utils.data.Dataset):
    """Les fichiers d'un exemple, sans décoder les photos : octets JPEG, matière par pixel, pièce d'un seul tenant, classe de chaque matière.

    `paires` : part des scènes simulées lues sous deux poses à la fois. Leurs descriptions se comparent entre elles : à la lecture, celles de huit vues se moyennent (E129).
    `canal` : part des scènes simulées relues dans une seule couche de couleur (`en_un_canal`, E202), à la place de la seconde pose. `seul` : la lecture en une couche remplace l'autre au lieu de s'y ajouter, pour juger."""

    def __init__(self, ordre, images, paires=0.0, relief=False, canal=0.0, seul=False):
        self.ordre, self.images, self.paires, self.relief, self.canal, self.seul = ordre, images, paires, relief, canal, seul

    def __len__(self):
        return len(self.ordre)

    def __getitem__(self, i):
        source, x, graine = self.ordre[i]
        rng = np.random.default_rng(graine)
        vues = [self.lire(source, x, rng)]
        if source == "simulee" and self.canal and rng.random() < self.canal:
            une = (*self.lire(source, x, rng), 2 if self.seul else int(rng.integers(1, 4)))
            return [une] if self.seul else [*vues, une]
        if source == "simulee" and x.get("soeurs") and rng.random() < self.paires:
            vues.append(self.lire(source, {**x, "fichier": x["soeurs"][int(rng.integers(len(x["soeurs"])))]}, rng))
        return vues

    def lire(self, source, x, rng):
        """Un exemple d'une pose. L'image de base suit toujours une scène simulée, en dernier, même quand la tête ne la lit pas : elle sert à poser un décor sans toucher aux reflets."""
        from scipy import ndimage

        if source == "simulee":
            with np.load(x["fichier"]) as z:
                vraies = z["relation"].astype(np.int64) if "relation" in z.files else z["classes"].tolist() if "classes" in z.files else None  # `relation` : un professeur, couple par couple (`labo.eleve`)  # vraies scènes (`labo.multilum`) : deux morceaux d'une même classe ne disent rien
                dispo = sorted((k for k in z.files if k[0] == "i" and k[1:].isdigit()), key=lambda k: int(k[1:]))
                k = int(rng.integers(1, self.images + 1))
                pris = list(rng.choice(dispo[1:], min(k, len(dispo) - 1), replace=False))
                if len(pris) == self.images or rng.random() < 0.6:
                    pris = [dispo[0], *pris][: self.images]
                octets, m = [torch.from_numpy(z[p].copy()) for p in (*pris, dispo[0])], z["m"].astype(np.int32)
            classes, base = vraies if vraies is not None else [0, *(1000 + j for j in range(1, int(m.max()) + 1))], [p == dispo[0] for p in pris]
        elif source == "realmat":
            from labo.realmat import lire_masques, morceaux

            d = Path(x["dossier"])
            octets, base = [torch.from_numpy(np.fromfile(d / "photos" / f"{x['id']}.jpg", np.uint8))], [False]
            M = lire_masques(d / "masques" / f"{x['id']}.npz")[0]
            m, classes = morceaux(M), [0, *(5000 + j for j in range(1, len(M) + 2))]  # la dernière classe : tout le reste de la photo
        else:
            d = Path(x["dossier"])
            octets, base = [torch.from_numpy(np.fromfile(d / "photos" / f"{x['id']}.jpg", np.uint8))], [False]
            m, classes = np.asarray(Image.open(d / "morceaux" / f"{x['id']}.png")).astype(np.int32), [VOISINES.get(c, c) for c in x["classes"]]
        p, n = np.zeros(m.shape, np.int32), 0
        for j in np.unique(m[m > 0]):
            c, k = ndimage.label(m == j)
            p[c > 0], n = c[c > 0] + n, n + k
        r = relief_de(Path(x["fichier"])) if self.relief and source == "simulee" else None
        assert r is None or r.shape[1:] == m.shape, x["fichier"]
        mm = float(np.load(x["fichier"])["pas"]) if r is not None else 0.0
        return source, octets, torch.tensor(base), torch.from_numpy(m), torch.from_numpy(p), torch.as_tensor(np.asarray(classes)), list(x.get("metaux", ())), int(rng.integers(2**31)), r, mm


def relief_plein(d):
    """Le relief d'un raster dans la grille de ses pixels [6, H, W], demi-précision."""
    mp = d["masque_px"] > 0
    r = torch.zeros(6, *mp.shape, dtype=torch.float16)
    r[:, mp] = d["relief"].half()
    return r


def relief_de(lampes):
    """Le relief d'une lecture simulée, au cadre de ses photos (`labo.lampes.simulee`), ou rien si le lot n'a pas gardé ses mesures."""
    from labo.sim2.stockage import lire_lecture

    f = lampes.parents[1] / "rasters" / f"{lampes.stem}.pt"
    if not f.exists():
        return None
    d = lire_lecture(f)
    y, x = (np.flatnonzero((d["masque_px"] > 0).any(k).numpy()) for k in (1, 0))
    return relief_plein(d)[:, y[0]:y[-1] + 1, x[0]:x[-1] + 1]


LINEAIRE = torch.as_tensor([v / 255 / 12.92 if v <= 0.04045 * 255 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in range(256)], dtype=torch.float32)
srgb = lambda x: torch.where(x <= 0.0031308, 12.92 * x, 1.055 * x.clamp_min(1e-9) ** (1 / 2.4) - 0.055)


def lab(lin):
    """Couleur Lab (blanc D65) d'images linéaires [n, 3, h, w]."""
    M = lin.new_tensor([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    x = torch.einsum("ab,nbhw->nahw", M, lin) / lin.new_tensor([0.95047, 1.0, 1.08883]).view(3, 1, 1)
    f = torch.where(x > 0.008856, x.clamp_min(1e-9) ** (1 / 3), 7.787 * x + 16 / 116)
    return torch.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], 1)


def zones(h, w, rng, g, dev):
    """Zones de couleur sans lien avec les matières : la plus forte de quelques cartes de bruit lisse, à une finesse au hasard. Taches, bandes et petits motifs."""
    n, f = int(rng.integers(2, 7)), int(rng.choice([2, 3, 5, 8, 16, 40]))
    x = torch.randn(1, n, f + 1, f + 1, device=dev, generator=g)
    return F.interpolate(x, (h, w), mode="bicubic", align_corners=True)[0].argmax(0)


def poser_decor(lin, base, rng, g, dev, garde=None):
    """Un décor franc : une à trois couleurs neuves, posées sur des zones sans lien avec les matières. L'ombrage et la trame suivent la nouvelle couleur, les reflets gardent leur force et leur blanc (E120, `tete_lampes.teinter`).

    Seul le bord du décor est franc : les pièces ne changent pas de couleur une par une, donc une teinte propre à une matière reste un indice."""
    h, w = lin.shape[-2:]
    z, n = zones(h, w, rng, g, dev), int(rng.integers(1, 4))
    lum = lambda x: (x * x.new_tensor([0.25, 0.6, 0.15]).view(3, 1, 1)).sum(-3, keepdim=True)
    cibles = torch.exp(-1.2 + 0.9 * torch.randn(8, 1, device=dev, generator=g)).clamp(0.03, 0.9) * torch.exp(0.5 * torch.randn(8, 3, device=dev, generator=g)).clamp(0.2, 3)
    ici = z < n if garde is None else (z < n) & garde
    b = lum(base)[0]
    gain = cibles[z].permute(2, 0, 1) / b[ici].mean().clamp_min(0.02) if ici.any() else 1.0
    reflet = (lum(lin) - 1.03 * b).clamp_min(0)
    return torch.where(ici, torch.minimum(lum(lin), 1.03 * b) * gain + reflet, lin)


def en_un_canal(lin, facon, piece, rng, g):
    """E202 : la même photo réduite à une couche de couleur, répétée trois fois. Un tissu orange est clair dans le rouge et sombre dans le bleu : ce sont deux vraies teintures des mêmes fils, avec le relief et le reflet que chacune laisse voir.

    `facon` 1 : une couche pour toute l'image. 2 : une couche au hasard pour chaque pièce, donc du clair contre du sombre dans une même photo. 3 : la plus sombre en chaque pixel, comme à la lecture (`labo.sombre`). `lin` [K, 3, h, w], `piece` [h, w]."""
    if facon == 1:
        x = lin[:, int(rng.integers(3))][:, None]
    elif facon == 2:
        c = torch.randint(3, (int(piece.max()) + 1,), device=lin.device, generator=g)[piece]
        x = lin.gather(1, c.expand(len(lin), 1, *c.shape))
    else:
        x = lin.amin(1, keepdim=True)
    return x.expand(-1, 3, -1, -1).contiguous()


@torch.no_grad()
def transformer(ex, cote, dev, couleur, decor=0.0):
    """Un exemple sur la carte : toiles [K, 3, C, C] uint8, matière et pièce [C / 2, C / 2]. Une fois sur deux l'objet entier, sinon une fenêtre à peu près à sa finesse d'origine."""
    from torchvision.io import ImageReadMode, decode_jpeg

    source, octets, base, m, p, classes, metaux, graine, relief, mm, *canal = ex
    rng, g = np.random.default_rng(graine), torch.Generator(dev).manual_seed(graine)
    x = torch.stack(decode_jpeg(octets, mode=ImageReadMode.RGB, device=dev)) if dev.startswith("cuda") else torch.stack([decode_jpeg(o, mode=ImageReadMode.RGB) for o in octets])
    m, p = m.to(dev), p.to(dev)
    H, W = m.shape
    objet = source not in ("dms", "realmat")
    s = cote * rng.uniform(0.6, 1) / max(H, W) if objet and rng.random() < 0.5 else math.exp(rng.uniform(math.log(0.7), math.log(1.7)))
    s = min(max(s, min(1.0, mm / FIN_MM)), 3.0)  # une trame ne se voit plus au-delà de 0,3 mm par pixel
    h, w = (min(n, math.ceil(cote / s)) for n in (H, W))
    for _ in range(8):  # une fenêtre qui montre assez d'étiquettes
        y0, x0 = int(rng.integers(H - h + 1)), int(rng.integers(W - w + 1))
        if (m[y0:y0 + h:8, x0:x0 + w:8] > 0).float().mean() > 0.25:
            break
    h2, w2 = (max(PAS, min(cote, round(k * s))) // PAS * PAS for k in (h, w))
    x = F.interpolate(x[:, :, y0:y0 + h, x0:x0 + w].float(), (h2, w2), mode="bilinear", align_corners=False, antialias=True)
    petit = lambda c: F.interpolate(c[None, None, y0:y0 + h, x0:x0 + w].float(), (h2 // PAS, w2 // PAS), mode="nearest-exact")[0, 0].long()
    m, p = petit(m), petit(p)
    if relief is not None:
        relief = F.interpolate(relief[None, :, y0:y0 + h, x0:x0 + w].to(dev).float(), (h2, w2), mode="bilinear", align_corners=False, antialias=True)[0]
    if rng.random() < 0.5:
        x, m, p = x.flip(-1), m.flip(-1), p.flip(-1)
        if relief is not None:  # dans un miroir, la pente horizontale change de signe
            relief = relief.flip(-1) * relief.new_tensor([-1, 1, -1, 1, 1, 1])[:, None, None]
    if relief is not None:
        relief[:2] = relief[:2] * float(np.exp(rng.normal(0, 0.3))) + float(np.exp(rng.normal(-3.4, 0.8))) * torch.randn(relief[:2].shape, device=dev, generator=g) * (relief[5:6] > 0)
    fond = ((x - round(255 * GRIS)).abs().amax((0, 1)) < 4) & (F.interpolate(m[None, None].float(), (h2, w2), mode="nearest-exact")[0, 0] == 0) if objet else None
    lin = LINEAIRE.to(dev)[x.round().clamp(0, 255).long()]
    reference = lin[-1] if source == "simulee" else None
    lin = lin[:-1] if source == "simulee" else lin
    if reference is not None and rng.random() < decor:
        grand = F.interpolate(m[None, None].float(), (h2, w2), mode="nearest-exact")[0, 0]
        lin = poser_decor(lin, reference, rng, g, dev, ~torch.isin(grand, torch.tensor([0, *metaux], device=dev, dtype=grand.dtype)))
    elif rng.random() < couleur:
        z = zones(h2, w2, rng, g, dev)
        gains = torch.exp(0.35 * torch.randn(8, 1, device=dev, generator=g) + 0.3 * torch.randn(8, 3, device=dev, generator=g)).clamp(0.3, 3)[z].permute(2, 0, 1)
        if metaux:  # la teinte d'un métal fait partie de la matière, sa clarté non
            grand = F.interpolate(m[None, None].float(), (h2, w2), mode="nearest-exact")[0, 0]
            gains = torch.where(torch.isin(grand, torch.tensor(metaux, device=dev, dtype=grand.dtype)), gains.mean(0, keepdim=True), gains)
        lin = lin * gains
    if metaux and rng.random() < 0.35:  # gravures et marques sombres sur un métal : un décor, pas une autre matière
        grand = F.interpolate(m[None, None].float(), (h2, w2), mode="nearest-exact")[0, 0]
        f = int(rng.integers(12, 60))
        marque = F.interpolate(torch.randn(1, 1, f, f, device=dev, generator=g), (h2, w2), mode="bicubic", align_corners=True)[0, 0] > float(rng.uniform(0.9, 1.8))
        lieu = F.interpolate(torch.randn(1, 1, 4, 4, device=dev, generator=g), (h2, w2), mode="bicubic", align_corners=True)[0, 0] > 0.3
        lin = torch.where(marque & lieu & torch.isin(grand, torch.tensor(metaux, device=dev, dtype=grand.dtype)), lin * float(rng.uniform(0.05, 0.6)), lin)
    if source == "realmat":  # la couleur de la photo, avant tout changement : elle dit quelles paires comptent (`perte_realmat`)
        p = lab(F.interpolate(lin, (h2 // PAS, w2 // PAS), mode="area"))[0]
    lin = lin * torch.exp(0.2 * torch.randn(len(lin), 1, 1, 1, device=dev, generator=g) + 0.04 * torch.randn(1, 3, 1, 1, device=dev, generator=g))
    if rng.random() < 0.3:
        f = float(rng.uniform(0.3, 1.0))
        n = torch.exp(-0.5 * (torch.arange(-2, 3, device=dev) / f) ** 2)
        n = (n / n.sum()).view(1, 1, 1, 5).expand(3, 1, 1, 5)
        lin = F.conv2d(F.conv2d(F.pad(lin, (2, 2, 2, 2), mode="replicate"), n, groups=3), n.transpose(2, 3), groups=3)
    if rng.random() < 0.4:
        lin = lin + float(rng.uniform(0.002, 0.02)) * lin.clamp_min(0.02).sqrt() * torch.randn(lin.shape, device=dev, generator=g)
    if canal:  # la couleur d'un métal fait partie de sa matière : dans une seule couche, on ne sait plus lequel c'est
        lin = en_un_canal(lin, canal[0], F.interpolate(p[None, None].float(), (h2, w2), mode="nearest-exact")[0, 0].long(), rng, g)
        m = torch.where(torch.isin(m, torch.tensor([-1, *metaux], device=dev)), 0, m)
    x = (255 * srgb(lin.clamp(0, 1))).round().to(torch.uint8)
    if objet:  # le fond reste gris, comme à la lecture
        x = torch.where(fond, torch.tensor(round(255 * GRIS), dtype=torch.uint8, device=dev), x)
    py, px = (int(rng.integers((cote - k) // PAS + 1)) * PAS for k in (h2, w2))
    toile = torch.full((len(x), 3, cote, cote), round(255 * GRIS), dtype=torch.uint8, device=dev)
    toile[:, :, py:py + h2, px:px + w2] = x
    e = torch.zeros(cote // PAS, cote // PAS, dtype=torch.long, device=dev)
    q = torch.zeros(*p.shape[:-2], cote // PAS, cote // PAS, dtype=p.dtype, device=dev)
    ici = (slice(py // PAS, (py + h2) // PAS), slice(px // PAS, (px + w2) // PAS))
    e[ici], q[(..., *ici)] = m, p
    if relief is not None:
        plein = torch.zeros(6, cote, cote, device=dev)
        plein[:, py:py + h2, px:px + w2] = relief
        relief = plein
    return toile, base.to(dev), e, q, classes.to(dev), (relief, mm / s) if relief is not None else (None, POINT_MM)


# ------------------------------------------------------------------------------------------------ les pertes


def entropie(S, meme, w):
    """Entropie croisée où « même » et « autre » pèsent autant."""
    l, total, n = F.softplus(torch.where(meme, -S, S)), 0.0, 0
    for g in (meme, ~meme):
        v = w * g
        if v.sum() > 0:
            total, n = total + (l * v).sum() / v.sum(), n + 1
    return total / max(n, 1)


def tirer(e, n, g, q=None):
    """`n` places étiquetées, à parts aussi égales que possible entre les matières. `q` : la pièce de chaque place. La moitié du tirage se répartit alors entre les pièces : 88 % du F-score perdu vient de pièces de moins de 4 % de l'aire (E152)."""
    plat = e.flatten()
    ou = (plat > 0).nonzero()[:, 0]
    if len(ou) == 0:
        return ou
    c = torch.bincount(plat[ou]).float()
    w = 1 / c[plat[ou]].clamp_min(30)
    if q is not None:
        num = q.flatten()[ou].unique(return_inverse=True)[1]
        taille = torch.bincount(num).float()
        w = w / (c > 0).sum() + 1 / taille[num].clamp_min(30) / len(taille)
    cles = torch.rand(len(ou), device=e.device, generator=g).clamp_min(1e-12).log() / w  # tirage sans remise, pesé
    return ou[cles.topk(min(n, len(ou))).indices]


def relations(a, b, classes):
    """(même matière, le couple dit quelque chose) pour deux étiquettes. `classes` : une par étiquette, et deux étiquettes d'une même classe ne disent rien. Ou une table [K, K] : 1 même, 0 autre, -1 on ne sait pas (`labo.eleve`)."""
    if classes.dim() == 2:
        r = classes[a, b]
        return r == 1, r >= 0
    meme = a == b
    return meme, meme | (classes[a] != classes[b])


def pertes(vues, classes, biais, simulee, g, n=1200, ancres=1500, voisins=16, entre=0.4, par_piece=False, doutes=None):
    """(perte entre points de toute la vue, perte entre points proches). `vues` : [(z [D, h, w], matière [h, w], pièce [h, w])], une ou deux poses d'une même scène. `doutes` : [h, w] par vue, retiré de la cote des deux côtés (`labo.surete`), la perte locale n'est alors pas calculée."""
    I = [tirer(e, n // len(vues), g, q if par_piece and simulee else None) for _, e, q in vues]
    if sum(map(len, I)) < 50:
        return None
    Zi = torch.cat([z.flatten(1)[:, i].T.float() for (z, _, _), i in zip(vues, I)])
    a = torch.cat([e.flatten()[i] for (_, e, _), i in zip(vues, I)])
    p = torch.cat([q.flatten()[i] + 100_000 * k for k, ((_, _, q), i) in enumerate(zip(vues, I))])
    n2 = Zi.square().sum(1)
    S = biais - (n2[:, None] + n2[None] - 2 * Zi @ Zi.T).clamp_min(0)  # `cdist` rend un gradient infini à distance nulle
    if doutes is not None:
        t = torch.cat([d.flatten()[i].float() for d, i in zip(doutes, I)])
        S = S - t[:, None] - t[None]
    meme, dit = relations(a[:, None], a[None], classes)
    poids = dit.float().fill_diagonal_(0)
    if simulee:  # parts des paires « même matière » : dans une pièce, entre deux pièces séparées, entre deux poses
        v = p // 100_000
        pose, piece = v[:, None] != v[None], p[:, None] != p[None]
        sortes = [(meme & ~pose & ~piece, 1 - entre), (meme & ~pose & piece, entre), (meme & pose, entre)]
        total = meme.sum().clamp_min(1)
        for ou, part in sortes:
            n_ = ou.sum()
            if n_ > 0:
                poids = torch.where(ou, poids * (part * total / n_).clamp(max=20), poids)
    else:  # un morceau « tissu » d'une photo réunit parfois deux habits qui se touchent
        c = classes[a]
        w = vues[0][1].shape[1]
        lieu = torch.stack([I[0] // w, I[0] % w], 1)
        loin = (lieu[:, None] - lieu[None]).abs().amax(-1) > 90
        poids = poids * ~((c[:, None] == TISSU) & (c[None] == TISSU) & loin)
    grande = entropie(S, meme, poids) * (1.0 if len(torch.unique(a)) > 1 else 0.3)  # une seule matière en vue : elle doit rester une, mais elle ne dit rien des autres
    if doutes is not None:
        return grande, None
    L = [x for (z, e, _), i in zip(vues, I) if len(i) for x in [proches(z, e, i, classes, biais, g, ancres // len(vues), voisins)] if x is not None]
    return grande, torch.stack(L).mean() if L else None


def perte_realmat(z, e, couleur, reste, biais, g, n=1200, proche=12.0):
    """Une vraie photo aux matières entourées à la main (E186). « Même » : deux points d'un masque. « Autre » : un point d'un masque et un point qui n'en est pas, de couleur voisine (écart Lab sous `proche`).

    Deux couleurs différentes ne disent rien : pour les auteurs, deux coloris sont deux matières, pour nous une seule. Deux points hors de tout masque (étiquette `reste`) non plus : on ne sait pas ce qu'ils sont."""
    i = tirer(e, n, g)
    if len(i) < 50:
        return None
    Z, a, c = z.flatten(1)[:, i].T.float(), e.flatten()[i], couleur.flatten(1)[:, i].T
    n2 = Z.square().sum(1)
    S = biais - (n2[:, None] + n2[None] - 2 * Z @ Z.T).clamp_min(0)
    meme = a[:, None] == a[None]
    poids = ((meme & (a != reste)[:, None]) | (~meme & (torch.cdist(c, c) < proche))).float().fill_diagonal_(0)
    return entropie(S, meme, poids) if (poids * ~meme).sum() >= 200 else None


def proches(z, e, i, classes, biais, g, ancres, voisins):
    """Des paires de points voisins, la moitié à 4 descriptions au plus d'un bord. `i` : des places déjà tirées, pour l'autre moitié."""
    D, h, w = z.shape
    Z, plat = z.flatten(1).T.float(), e.flatten()
    E = F.pad(e[None, None].float(), (4, 4, 4, 4))
    haut, bas = F.max_pool2d(E, 9, 1)[0, 0], -F.max_pool2d(-torch.where(E > 0, E, 1e9), 9, 1)[0, 0]
    bord = ((haut != bas) & (e > 0)).flatten().nonzero()[:, 0]
    if len(bord) < 20:
        return None
    au_bord = bord[torch.randint(len(bord), (ancres // 2,), device=e.device, generator=g)]
    partout = i[torch.randint(len(i), (ancres // 2,), device=e.device, generator=g)]
    k = torch.cat([au_bord, partout])
    r = torch.exp(torch.rand(len(k), voisins, device=e.device, generator=g) * math.log(24 / 1.5)) * 1.5
    t = 2 * math.pi * torch.rand(len(k), voisins, device=e.device, generator=g)
    y, x = (k // w)[:, None] + (r * t.sin()).round().long(), (k % w)[:, None] + (r * t.cos()).round().long()
    ok = (y >= 0) & (y < h) & (x >= 0) & (x < w)
    j = y.clamp(0, h - 1) * w + x.clamp(0, w - 1)
    meme, dit = relations(plat[k][:, None], plat[j], classes)
    ok &= (plat[j] > 0) & dit & (j != k[:, None])
    s = biais - ((Z[k][:, None] - Z[j]) ** 2).sum(-1)
    return entropie(s, meme, ok.float())


# ------------------------------------------------------------------------------------------------ apprendre et lire


def garder(tete, a, cote, corps=None):
    greffe = {"greffe": {"blocs": a.greffe, "rang": a.rang, "poids": {k: v.detach().half().cpu() for k, v in corps.items()}}} if corps else {}
    torch.save({**greffe, "tete": tete.state_dict(), "dims": tete.dims, "modele": a.modele, "cote": cote, "genre": "fine", "relief": tete.relief, "options": {k: str(v) for k, v in vars(a).items() if k != "faire"}}, a.sortie)


def apprendre(a):
    torch.manual_seed(a.graine)
    rng = np.random.default_rng(a.graine)
    modele = charger_modele(a.modele, a.dev)
    corps = greffer(modele, a.greffe, a.rang) if a.greffe else {}
    if a.greffe and a.depart and (g_ := torch.load(a.depart, map_location="cpu", weights_only=True).get("greffe")):
        with torch.no_grad():
            [p.copy_(g_["poids"][k].to(p)) for k, p in corps.items()]
    corps_moyen = {k: p.detach().clone() for k, p in corps.items()}
    cote = a.cote // 16 * 16
    ordre, *tailles = ordre_de(a, rng)
    if a.realmat:  # à la place d'une part des autres exemples, au hasard. Jamais les photos de contrôle
        garde = set(json.loads((a.realmat / "garde.json").read_text(encoding="utf-8")))
        R = [{**x, "dossier": str(a.realmat)} for x in json.loads((a.realmat / "liste.json").read_text(encoding="utf-8")) if x["id"] not in garde and (x["souple"] or not a.souples)]
        ordre = [("realmat", R[int(rng.integers(len(R)))], (a.graine, 4, i)) if rng.random() < a.part_realmat else o for i, o in enumerate(ordre)]
        print("photos RealMat :", len(R), flush=True)
    if a.parts:  # une part fixe par lot de scènes, quel que soit son nombre de lectures
        lots = {}
        for x in {x["fichier"]: x for f in a.simulees for x in json.loads(f.read_text(encoding="utf-8")) if x["pixels"] >= 15_000}.values():
            if not (a.sans_reserve and x["fichier"] in a.sans_reserve):
                lots.setdefault(x["fichier"].split("/")[-3], []).append(x)
        noms, poids = zip(*((n, float(p)) for n, p in (y.split(":") for y in a.parts.split(","))))
        assert set(noms) <= set(lots), (noms, list(lots))
        tire = rng.choice(len(noms), len(ordre), p=np.array(poids) / sum(poids))
        une = {n: ([x for x in lots[n] if x["matieres"] > 1], [x for x in lots[n] if x["matieres"] <= 1]) for n in noms}
        for i, (s, x, gr) in enumerate(ordre):
            if s == "simulee":
                riches, seules = une[noms[tire[i]]]
                l = seules if seules and (not riches or rng.random() < 0.1) else riches
                ordre[i] = (s, l[int(rng.integers(len(l)))], gr)
        print("parts", dict(zip(noms, poids)), {n: len(lots[n]) for n in noms}, flush=True)
    print("lectures simulées, photos DMS, DuMaS :", *tailles, flush=True)
    poses = {}
    for x in {x["fichier"]: x for s, x, _ in ordre if s == "simulee"}.values():
        poses.setdefault(x["fichier"].rsplit("_", 1)[0], []).append(x)
    for l in poses.values():
        for x in l:
            x["soeurs"] = [y["fichier"] for y in l if y is not x]
    reprise = a.sortie.with_suffix(".reprise.pt")
    repris = torch.load(reprise, map_location="cpu", weights_only=False) if reprise.exists() else None
    debut_ = repris["etape"] if repris else 0
    charger = torch.utils.data.DataLoader(Octets(ordre[debut_ * a.lot:], a.images, a.paires, a.relief, a.canal), batch_size=a.lot, num_workers=a.ouvriers, collate_fn=list, prefetch_factor=4 if a.ouvriers else None)
    g = torch.Generator(a.dev).manual_seed(a.graine)
    tete = opt = moyenne = None
    chauffe, cumul, journal, t0 = max(1, min(300, a.pas // 10)), {}, [], time.time()
    a.sortie.parent.mkdir(parents=True, exist_ok=True)
    for etape, lot in enumerate(charger, debut_ + 1):
        lot = [(vues[0][0], [transformer(ex, cote, a.dev, a.couleur.get(ex[0], 0.0), a.decor) for ex in vues]) for vues in lot]
        cartes = descripteurs(modele, torch.cat([v[0] for _, vues in lot for v in vues]), a.dev, grad=bool(corps))
        if tete is None:
            tete = Fine([c.shape[1] for c in cartes], relief=a.relief).to(a.dev)
            if a.depart:
                tete.reprendre({k: v.to(a.dev) for k, v in torch.load(a.depart, map_location="cpu", weights_only=True)["tete"].items()})
            if a.trame:
                tete.trame.partir_de(torch.load(a.trame, map_location="cpu", weights_only=False)["m"])
            if a.socle:
                e_ = torch.load(a.socle, map_location="cpu", weights_only=True)
                assert e_["modele"] == a.modele and not e_.get("contexte"), a.socle
                tete.socle.load_state_dict(e_["tete"])
            sien = lambda n: n.startswith("socle.") and n != "socle.biais"
            opt = torch.optim.AdamW([{"params": [p for n, p in tete.named_parameters() if not n.startswith("socle.")], "weight_decay": 0.05, "facteur": 1},
                                     {"params": [p for n, p in tete.named_parameters() if sien(n)], "weight_decay": 0.05, "facteur": a.taux_socle}, {"params": [tete.biais], "weight_decay": 0.0, "facteur": 1},
                                     *([{"params": list(corps.values()), "weight_decay": 0.01, "facteur": a.taux_corps / a.taux}] if corps else [])], lr=a.taux)
            moyenne = {k: v.detach().clone() for k, v in tete.state_dict().items()}
            if repris:
                tete.load_state_dict(repris["tete"]), opt.load_state_dict(repris["opt"])
                moyenne = {k: v.to(a.dev) for k, v in repris["moyenne"].items()}
                with torch.no_grad():
                    [p.copy_(repris["corps"][k]) for k, p in corps.items()]
                corps_moyen = {k: v.to(a.dev) for k, v in repris.get("corps_moyen", {}).items()}
                print("reprise au pas", debut_, flush=True)
        for gr in opt.param_groups:
            gr["lr"] = a.taux * gr["facteur"] * min(etape / chauffe, 0.5 * (1 + math.cos(math.pi * max(0, etape - chauffe) / max(1, a.pas - chauffe))))
        L, debut = [], 0
        for source, vues in lot:
            lues = []
            classes = max((v[4] for v in vues), key=len)  # une pose peut montrer des matières que l'autre cache
            for toiles, base, e, q, _, relief in vues:
                k = len(toiles)
                with torch.autocast("cuda", torch.bfloat16, enabled=a.dev.startswith("cuda")):
                    lues.append((tete([c[debut:debut + k] for c in cartes], toiles, base, *relief), e, q))
                debut += k
            r = (perte_realmat(*lues[0], len(classes) - 1, tete.biais, g), None) if source == "realmat" else pertes(lues, classes, tete.biais, source == "simulee", g, par_piece=a.par_piece)
            for nom, v, w in zip(("global", "local"), r or (), (1.0, a.local * (source != "dms"))):  # les bords dessinés de DMS sont trop larges
                if v is not None and not torch.isfinite(v):
                    print("perte non finie", etape, source, nom, flush=True)
                elif v is not None:
                    L.append(w * v)
                    cumul.setdefault(f"{source}_{nom}", []).append(v.detach())
        if L:
            opt.zero_grad()
            (torch.stack(L).sum() / len(lot)).backward()
            norme = torch.nn.utils.clip_grad_norm_([*tete.parameters(), *corps.values()], 1.0)
            if not torch.isfinite(norme):
                print("gradient non fini", etape, [n for n, p in tete.named_parameters() if p.grad is not None and not torch.isfinite(p.grad).all()][:6], [x[0] for x in lot], flush=True)
                continue
            opt.step()
            with torch.no_grad():
                for k, v in tete.state_dict().items():
                    moyenne[k].lerp_(v, 1 - min(0.999, etape / (etape + 10)))
                for k, v in corps.items():
                    corps_moyen[k].lerp_(v, 1 - min(0.999, etape / (etape + 10)))
        if etape % a.tous_les == 0 or etape == a.pas:
            ligne = {"etape": etape, "sur": a.pas, "secondes": round(time.time() - t0, 1), "biais": round(tete.biais.item(), 3), **{k: round(float(torch.stack(v).mean()), 4) for k, v in sorted(cumul.items())}, "go": round(torch.cuda.max_memory_allocated() / 2**30, 1) if a.dev.startswith("cuda") else 0}
            cumul = {}
            journal.append(ligne)
            print(json.dumps(ligne), flush=True)
            a.sortie.with_suffix(".json").write_text(json.dumps(journal, indent=1), encoding="utf-8")
            vifs = {k: v.clone() for k, v in tete.state_dict().items()}
            tete.load_state_dict(moyenne)
            garder(tete, a, cote, corps_moyen)
            tete.load_state_dict(vifs)
            if etape % 500 == 0:
                torch.save({"etape": etape, "tete": vifs, "opt": opt.state_dict(), "moyenne": moyenne, "corps": {k: v.detach() for k, v in corps.items()}, "corps_moyen": corps_moyen}, reprise.with_suffix(".tmp")), reprise.with_suffix(".tmp").replace(reprise)


@torch.no_grad()
def lire_image(modele, tete, vues, base, masque, cote, dev="cuda", essais=4, relief=None, mm=0.0):
    """z [32, h, w] d'une vue sur la grille de ses pixels ramenés à `cote` de long, moyenne de `essais` décalages et miroirs, et l'échelle."""
    y, x = np.nonzero(masque)
    long = max(np.ptp(y), np.ptp(x)) + 1
    bas, _, haut = str(cote).partition("-")
    s = min(max(long, int(bas)), int(haut or bas)) / long
    H, W = masque.shape
    h2, w2 = round(H * s), round(W * s)
    X = torch.from_numpy(np.stack(vues)).to(dev).permute(0, 3, 1, 2).float()
    X = F.interpolate(X, (h2, w2), mode="bicubic", align_corners=False, antialias=True).round().clamp(0, 255).to(torch.uint8)
    th, tw = (-(-(n + 16) // 16) * 16 for n in (h2, w2))
    total = 0.0
    R = None if relief is None else F.interpolate(relief[None, :, :H, :W].to(dev).float(), (h2, w2), mode="bilinear", align_corners=False, antialias=True)[0]
    for k in range(essais):
        dy, dx, miroir = (8 * (k % 2), 8 * (k // 2 % 2), k % 4 in (1, 2))
        toile = torch.full((len(X), 3, th, tw), round(255 * GRIS), dtype=torch.uint8, device=dev)
        toile[:, :, dy:dy + h2, dx:dx + w2] = X
        toile = toile.flip(-1) if miroir else toile
        cartes, r = descripteurs(modele, toile, dev, PAQUET), None
        if R is not None:
            r = torch.zeros(6, th, tw, device=dev)
            r[:, dy:dy + h2, dx:dx + w2] = R
            r = r.flip(-1) * r.new_tensor([-1, 1, -1, 1, 1, 1])[:, None, None] if miroir else r
        with torch.autocast("cuda", torch.bfloat16, enabled=dev.startswith("cuda")):
            z = tete(cartes, toile, base.to(dev), r, mm / s if r is not None else POINT_MM).float()
        z = z.flip(-1) if miroir else z
        z = F.interpolate(z[None], (th, tw), mode="bilinear", align_corners=False)[0][:, dy:dy + h2, dx:dx + w2]
        total = total + z / essais
    return total, h2 / H, w2 / W


def charger_etat(chemin, dev):
    etat = torch.load(chemin, map_location="cpu", weights_only=True)
    assert etat.get("genre") == "fine", chemin
    tete = Fine(etat["dims"], relief=etat.get("relief", False))
    tete.load_state_dict(etat["tete"])
    modele = charger_modele(etat["modele"], dev)
    return tete.eval().to(dev), regreffer(modele, etat["greffe"]) if "greffe" in etat else modele


def lire_cellules(modele, tete, vues, base, masque, forme, cellules, cote, dev="cuda", essais=4, dense=None, relief=None, mm=0.0):
    """La description lue au centre de chaque cellule [Nc, 32]. `forme` : (hauteur, largeur, pixels par cellule), `cellules` : leur rang. `dense` : une liste qui reçoit aussi la carte entière, à un pixel sur deux."""
    Z, sy, sx = lire_image(modele, tete, vues, base, masque, cote, dev, essais, relief, mm)
    if dense is not None:
        dense.append(F.interpolate(Z[None], (masque.shape[0] // PAS, masque.shape[1] // PAS), mode="bilinear", align_corners=False, antialias=True)[0])
    _, w, q = (int(v) for v in forme)
    cy, cx = ((torch.as_tensor(c, dtype=torch.float32, device=dev) + 0.5) * q * s for c, s in ((cellules // w, sy), (cellules % w, sx)))
    grille = torch.stack([2 * cx / Z.shape[2] - 1, 2 * cy / Z.shape[1] - 1], 1)[None, None]
    return F.grid_sample(Z[None], grille, mode="bilinear", padding_mode="border", align_corners=False)[0, :, 0].T


def pas_mm(P, cellules, forme):
    """Taille d'une cellule en mm : la distance médiane entre deux cellules côte à côte (`labo.reel.frontieres`)."""
    from labo.reel.frontieres import pas_mm as mesurer

    return mesurer(P, cellules, forme)


def decrire(a):
    tete, modele = charger_etat(a.tete, a.dev)
    a.sortie.mkdir(parents=True, exist_ok=True)
    (a.sortie / "yeux.txt").write_text(f"{a.tete} {a.lampes} {a.cote}\n")
    fichiers = sorted(a.photos.glob("*__*.npz"))
    [permettre(nom_objet(f.stem)[0], a.preuve_finale) for f in fichiers]
    for f in fichiers:
        if (a.sortie / f.name).exists() or a.objets and nom_objet(f.stem)[0] not in a.objets.split(","):
            continue
        with np.load(f) as z:
            masque, forme, cellules = z["masque"], z["forme"], z["cellules"].astype(np.int64)
        choix = a.lampes.split(",")
        D, r, mm = [] if a.denses else None, None, 0.0
        g = a.rasters / f.name.replace(".npz", ".pt")
        if tete.relief and not g.exists():
            print("sans relief :", f.name, flush=True)
        elif tete.relief:
            d = torch.load(g, weights_only=False)
            assert np.array_equal(np.asarray(d["place"]["cellules"]), cellules), f"{f.name} : le relief et la photo n'ont pas le même cadre"
            r, mm = relief_plein(d), pas_mm(d["P"].float().numpy(), cellules, forme) / int(forme[2])
        z = sum(lire_cellules(modele, tete, *choisir_images(f, l), masque, forme, cellules, a.cote, a.dev, a.essais, D, r, mm) for l in choix) / len(choix)
        if a.denses:
            a.denses.mkdir(parents=True, exist_ok=True)
            np.savez(a.denses / f.name, z=(sum(D) / len(D)).half().cpu().numpy())
        np.savez(a.sortie / f.name, tete=z.half().cpu().numpy(), biais=np.float32(tete.biais.item()))
    print("décrit", len(fichiers), "vues dans", a.sortie, flush=True)


@torch.no_grad()
def juger(a):
    """Têtes fines comparées sur des lectures de contrôle, matières jamais apprises : perte entre points de toute la vue, entre points proches, et aire. Mêmes images, mêmes fenêtres et mêmes tirages pour toutes les têtes, sans recoloration ni décor.

    `recalee` : la perte après avoir déplacé le seul zéro au mieux. Elle dit si une tête classe mieux, ou si elle a seulement un meilleur seuil."""
    from labo.visuel import aire

    listes = {f.parent.name if f.stem == "liste" else f.stem.split(".")[0]: [x for x in json.loads(f.read_text(encoding="utf-8")) if x["matieres"] > 1 and x["pixels"] >= 15_000][: a.n] for f in a.listes}
    T = {}
    for t in a.tetes:
        nom, _, chemin = t.partition("=")
        tete, modele = charger_etat(chemin, a.dev)
        for l, L in listes.items():
            R, S_, M_ = [], [], []
            for i, vues in enumerate(torch.utils.data.DataLoader(Octets([("simulee", x, (7, i)) for i, x in enumerate(L)], 5, 0.0, tete.relief, float(a.canal), True), batch_size=None, collate_fn=list, num_workers=a.ouvriers)):
                toiles, base, e, q, classes, relief = transformer(vues[0], a.cote // 16 * 16, a.dev, 0.0)
                if len(torch.unique(e[e > 0])) < 2:
                    continue
                with torch.autocast("cuda", torch.bfloat16, enabled=a.dev.startswith("cuda")):
                    z = tete(descripteurs(modele, toiles, a.dev), toiles, base, *relief)
                g = torch.Generator(a.dev).manual_seed(i)
                grande, petite = pertes([(z, e, q)], classes, tete.biais, True, g)
                k = tirer(e, 600, g)
                Z, y = z.flatten(1).T.float()[k], e.flatten()[k]
                s, meme = tete.biais - torch.cdist(Z, Z) ** 2, y[:, None] == y[None]
                haut = torch.triu(torch.ones_like(meme), 1)
                autre = classes[y][:, None] != classes[y][None]
                if not (autre & haut).any():
                    continue
                m, d = s[meme & haut].cpu().numpy(), s[autre & haut].cpu().numpy()
                R.append((float(grande), float(petite) if petite is not None else np.nan, aire(-m, -d), m.mean(), d.mean()))
                S_.append((m, d))
            ce = lambda x: float(np.mean([0.5 * (np.logaddexp(0, -(m - x)).mean() + np.logaddexp(0, d - x).mean()) for m, d in S_]))
            v = [*np.nanmean(np.array(R, float), 0), min(map(ce, np.arange(-3, 4, 0.25)))]
            T[f"{nom}|{l}"] = dict(zip(("perte", "proche", "aire", "meme", "autre", "recalee"), map(float, v)))
            print(f"{nom:8s} {l:12s} {len(R):4d} vues  perte {v[0]:.3f}, recalée {v[5]:.3f}  proche {v[1]:.3f}  aire {v[2]:.4f}  | même matière {v[3]:+.2f}, autre {v[4]:+.2f}", flush=True)
    if a.json:
        a.json.write_text(json.dumps(T, indent=1), encoding="utf-8")


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    b = s.add_parser("apprendre")
    b.add_argument("sortie", type=Path)
    b.add_argument("--simulees", type=Path, nargs="*", default=[])
    b.add_argument("--photos", type=Path)
    b.add_argument("--dumas", type=Path)
    b.add_argument("--realmat", type=Path, help="dossier de `labo.realmat telecharger` (E186)")
    b.add_argument("--part_realmat", type=float, default=0.15, help="part de tous les exemples")
    b.add_argument("--souples", action="store_true", help="RealMat : seulement les photos avec un tissu, un cuir, un plastique, un caoutchouc ou une mousse")
    b.add_argument("--part", type=float, default=0.6)
    b.add_argument("--part_dumas", type=float, default=0.2)
    b.add_argument("--pas", type=int, default=9000)
    b.add_argument("--images", type=int, default=5)
    b.add_argument("--lot", type=int, default=4)
    b.add_argument("--cote", type=int, default=768)
    b.add_argument("--taux", type=float, default=5e-4)
    b.add_argument("--local", type=float, default=1.0, help="poids des paires proches")
    b.add_argument("--couleur", type=lambda x: dict(zip(("simulee", "dumas", "dms"), map(float, x.split(",")))), default={"simulee": 0.5, "dumas": 0.5, "dms": 0.5}, help="part des exemples où des zones changent de couleur")
    b.add_argument("--parts", help="part de chaque lot dans les scènes simulées : `vR1:4,rc1:1`")
    b.add_argument("--sans_reserve", type=lambda f: set(json.loads(Path(f).read_text())), help="liste de fichiers à ne pas lire")
    b.add_argument("--decor", type=float, default=0.0, help="part des scènes simulées qui reçoivent un décor franc, reflets gardés")
    b.add_argument("--paires", type=float, default=0.5, help="part des scènes simulées lues sous deux poses à la fois")
    b.add_argument("--canal", type=float, default=0.0, help="part des scènes simulées relues dans une seule couche de couleur, comme une seconde teinture de la même matière (E202)")
    b.add_argument("--modele", default="dinov3")
    b.add_argument("--depart", type=Path)
    b.add_argument("--par_piece", action="store_true", help="la moitié des points se tire par pièce et non par matière : les petites pièces comptent autant que les grandes")
    b.add_argument("--relief", action="store_true", help="lit aussi le relief au pixel (E152)")
    b.add_argument("--trame", type=Path, help="métrique de trame d'où part la branche du relief")
    b.add_argument("--socle", type=Path, help="tête de `labo.tete_lampes` d'où partir")
    b.add_argument("--taux_socle", type=float, default=0.1, help="taux du socle, en part du taux de la branche fine")
    b.add_argument("--greffe", type=int, default=0, help="nombre de blocs du modèle visuel qui reçoivent une greffe de rang bas (`labo.greffe`, E124). 0 : gelé")
    b.add_argument("--rang", type=int, default=16)
    b.add_argument("--taux_corps", type=float, default=1e-4)
    b.add_argument("--graine", type=int, default=1)
    b.add_argument("--ouvriers", type=int, default=4)
    b.add_argument("--tous_les", type=int, default=100)
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=apprendre)
    d = s.add_parser("decrire")
    d.add_argument("photos", type=Path)
    d.add_argument("sortie", type=Path)
    d.add_argument("--tete", type=Path, required=True)
    d.add_argument("--lampes", default="base+4")
    d.add_argument("--cote", default="1024-1536", help="longueur de l'objet en pixels : agrandi jusqu'à la première, réduit au-delà de la seconde")
    d.add_argument("--essais", type=int, default=4)
    d.add_argument("--rasters", type=Path, default=Path.home() / "s/e102/refs", help="mesures des mêmes vues, où une tête à relief lit le sien")
    d.add_argument("--objets")
    d.add_argument("--denses", type=Path, help="garde aussi la description d'un pixel sur deux (`labo.reel.pixels`)")
    d.add_argument("--preuve_finale", action="store_true")
    d.add_argument("--dev", default="cuda")
    d.set_defaults(faire=decrire)
    j = s.add_parser("juger")
    j.add_argument("listes", type=Path, nargs="+", help="`liste.json` de lots de contrôle")
    j.add_argument("--tetes", nargs="+", required=True, help="nom=<tete.pt>")
    j.add_argument("--n", type=int, default=150)
    j.add_argument("--canal", action="store_true", help="chaque pièce est lue dans une couche de couleur tirée au hasard : du clair contre du sombre, sans aucune couleur")
    j.add_argument("--cote", type=int, default=768)
    j.add_argument("--ouvriers", type=int, default=4)
    j.add_argument("--json", type=Path)
    j.add_argument("--dev", default="cuda")
    j.set_defaults(faire=juger)
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()

"""E111 : l'avis de DuMaS, un modèle publié de sélection de matière. Une image et un pixel donnent, partout, un score « même matière que ce pixel ».

    python -m labo.dumas_selection <photos de labo.lampes reel> <sortie> [--image base|l0|l1..] [--niveau texture|subtexture] [--n 1200] [--cote 518|1036]
        [--objets a,b] [--dev cuda] [--poids model-epoch=09.ckpt] [--lot 16] [--preuve_finale]

Guerrero-Viu et al., « Fine-Grained Spatially Varying Material Selection in Images », SIGGRAPH Asia 2025, https://github.com/juliagviu/finegrained_mat_selection
Poids (726 Mo, licence Adobe Research, recherche seulement) : https://nas-graphics.unizar.es/s/qJXb34gZcxG3WTs/download
Par défaut ils sont lus dans `$MATERIALS_SEG_DATA/derived/dumas_selection/`. Ils contiennent aussi DINOv2 ViT-B/14 : rien d'autre à télécharger.

L'architecture est réécrite ici avec les noms de paramètres d'origine, sans lightning, timm ni transformers. L'image passe une fois (DINOv2 par tuiles de 518, à deux échelles),
puis chaque requête ne refait que l'attention croisée et la tête. La carte n'est lue qu'aux `n` cellules : la dernière interpolation et les couches par pixel ne sont calculées que là.
À `--cote 518` le calcul est celui de leur code. `--cote 1036` le prolonge (quatre fois plus de tuiles), une taille que le modèle n'a pas apprise.

Une vue donne `<sortie>/<cas>__0.npz` : `ancres` [n], des rangs dans le tableau `cellules` de la vue (ceux de `labo.surface.second_avis`), et `score` [n, n] float16,
le logit avant sigmoïde, moyenné avec sa transposée. Une vue déjà écrite est sautée.
"""

import argparse
import os
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch import nn

from labo.visuel import GRIS, nom_objet, permettre

NIVEAUX = ("texture", "subtexture")  # les deux canaux de sortie
PAS = (2, 2, 7, 14)  # pas de chacune des quatre couches, en pixels de l'image d'entrée
MOYENNE, ECART = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)


# ------------------------------------------------------------------------------------------------ DINOv2 (noms du dépôt officiel)


class Attention(nn.Module):
    def __init__(self, d, tetes):
        super().__init__()
        self.tetes = tetes
        self.qkv, self.proj = nn.Linear(d, 3 * d), nn.Linear(d, d)

    def forward(self, x):
        B, N, d = x.shape
        q, k, v = self.qkv(x).reshape(B, N, 3, self.tetes, d // self.tetes).permute(2, 0, 3, 1, 4)
        return self.proj(F.scaled_dot_product_attention(q, k, v).transpose(1, 2).reshape(B, N, d))


class Echelle(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.gamma = nn.Parameter(torch.ones(d))


class Bloc(nn.Module):
    def __init__(self, d, tetes):
        super().__init__()
        self.norm1, self.attn, self.ls1 = nn.LayerNorm(d, eps=1e-6), Attention(d, tetes), Echelle(d)
        self.norm2, self.ls2 = nn.LayerNorm(d, eps=1e-6), Echelle(d)
        self.mlp = nn.Sequential()
        self.mlp.add_module("fc1", nn.Linear(d, 4 * d))
        self.mlp.add_module("act", nn.GELU())
        self.mlp.add_module("fc2", nn.Linear(4 * d, d))

    def forward(self, x):
        x = x + self.ls1.gamma * self.attn(self.norm1(x))
        return x + self.ls2.gamma * self.mlp(self.norm2(x))


class ViT(nn.Module):
    def __init__(self, d=768, profondeur=12, tetes=12, grille=37):
        super().__init__()
        self.cls_token = nn.Parameter(torch.zeros(1, 1, d))
        self.pos_embed = nn.Parameter(torch.zeros(1, 1 + grille**2, d))
        self.mask_token = nn.Parameter(torch.zeros(1, d))
        self.patch_embed = nn.Module()
        self.patch_embed.proj = nn.Conv2d(3, d, 14, 14)
        self.blocks = nn.ModuleList(Bloc(d, tetes) for _ in range(profondeur))
        self.norm = nn.LayerNorm(d, eps=1e-6)  # dans le fichier de poids, pas utilisée

    def forward(self, x, couches):
        """Jetons [B, 1 + gh gw, d] à la sortie des blocs `couches`. `x` a la taille de la grille des positions."""
        x = self.patch_embed.proj(x).flatten(2).transpose(1, 2)
        x = torch.cat([self.cls_token.expand(len(x), -1, -1), x], 1) + self.pos_embed
        lus = []
        for i, bloc in enumerate(self.blocks):
            x = bloc(x)
            if i in couches:
                lus.append(x)
        return lus


# ------------------------------------------------------------------------------------------------ la tête


class Lecture(nn.Module):
    """Réunit chaque jeton avec le jeton global."""

    def __init__(self, d):
        super().__init__()
        self.project = nn.Sequential(nn.Linear(2 * d, d))

    def forward(self, x):
        return self.project(torch.cat([x[:, 1:], x[:, :1].expand_as(x[:, 1:])], -1))


class Reference(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.reference_feature_extractor = nn.Sequential(nn.Linear(c + 2, 2 * c), nn.ReLU(), nn.Linear(2 * c, c))

    def forward(self, carte, lieux, pas):
        """`carte` [c, h, w], `lieux` [B, 2] en pixels (ligne, colonne) de l'image d'entrée."""
        i = lieux // pas
        dedans = (lieux - (i * pas + (pas - 1) / 2)) / ((pas - 1) / 2 + 1e-4)  # place du pixel dans son carreau
        return self.reference_feature_extractor(torch.cat([carte[:, i[:, 0], i[:, 1]].T, dedans], 1))


class Croisee(nn.Module):
    """Attention croisée à sigmoïde entre la requête et chaque jeton."""

    def __init__(self, c, tetes):
        super().__init__()
        self.tetes = tetes
        self.LayerNorm = nn.LayerNorm(c)
        self.get_reference_embedding = Reference(c)
        self.query, self.key, self.value, self.out = (nn.Linear(c, c) for _ in range(4))
        self.out_norm = nn.LayerNorm(c)

    def image(self, x):
        """Ce qui ne dépend pas de la requête, de [c, h, w]."""
        c, h, w = x.shape
        x = self.LayerNorm(x.flatten(1).T)
        k, v = (f(x).reshape(h * w, self.tetes, c // self.tetes).transpose(0, 1) for f in (self.key, self.value))
        return x.T.reshape(c, h, w), k, v

    def forward(self, vu, lieux, pas):
        carte, k, v = vu
        c, h, w = carte.shape
        q = self.query(self.get_reference_embedding(carte, lieux, pas)).reshape(len(lieux), self.tetes, c // self.tetes)
        a = torch.sigmoid(torch.einsum("bhd,hnd->bhn", q, k) * (c // self.tetes) ** -0.5)
        x = (a[..., None] * v).transpose(1, 2).reshape(len(lieux), h * w, c)
        return self.out_norm(self.out(x)).transpose(1, 2).reshape(len(lieux), c, h, w)


class Residu(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.conv1, self.conv2 = nn.Conv2d(c, c, 3, 1, 1), nn.Conv2d(c, c, 3, 1, 1, bias=False)

    def forward(self, x):
        return x + self.conv2(F.relu(self.conv1(F.relu(x))))


class Fusion(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.out_conv = nn.Conv2d(c, c, 1)
        self.resConfUnit1, self.resConfUnit2 = Residu(c), Residu(c)
        self.layer_norm_1 = nn.LayerNorm(c)  # dans le fichier de poids, pas utilisée

    def avant(self, x, dessous=None):
        return self.resConfUnit2(x if dessous is None else x + self.resConfUnit1(dessous))

    def forward(self, x, dessous=None, taille=None):
        x = self.avant(x, dessous)
        if taille:
            x = F.interpolate(x, size=(taille, taille), mode="bilinear", align_corners=True)
        return self.out_conv(x)


class DuMaS(nn.Module):
    def __init__(self, d=768, profondeur=12, tetes=12, couches=(2, 5, 8, 11), c=256, tetes_c=16, tuile=518):
        super().__init__()
        self.tuile, self.couches = tuile, couches
        self.backbone_model = nn.Module()
        self.backbone_model.encoder = nn.Module()
        self.backbone_model.encoder.model = ViT(d, profondeur, tetes, tuile // 14)
        for i in range(1, 5):  # les rangs 1 et 3 de chaque suite n'ont pas de poids
            setattr(self, f"spatial_transform_{i}", nn.Sequential(Lecture(2 * d), nn.Identity(), nn.Conv2d(2 * d, c, 1)))
            setattr(self, f"cross_attention_{i}", Croisee(c, tetes_c))
            setattr(self, f"fusion_{i}", Fusion(c))
        self.out_conv = nn.Sequential(nn.Linear(c, c), nn.ReLU(), nn.Linear(c, c // 2), nn.ReLU(), nn.Linear(c // 2, c // 2), nn.ReLU(), nn.Linear(c // 2, 2))

    @torch.no_grad()
    def image(self, x):
        """Tout ce qui ne dépend que de l'image [1, 3, C, C] normalisée, C multiple de la tuile."""
        C, t = x.shape[-1], self.tuile
        assert x.shape[-2] == C and C % t == 0, f"image carrée de côté multiple de {t}"
        lues = [[] for _ in self.couches]
        for echelle in (1, 2):
            y = F.interpolate(x, size=(echelle * C,) * 2, mode="bicubic")
            n = echelle * C // t
            tuiles = y.unfold(2, t, t).unfold(3, t, t).permute(2, 3, 0, 1, 4, 5).reshape(n * n, 3, t, t)
            paquets = [self.backbone_model.encoder.model(p, self.couches) for p in tuiles.split(4)]
            for i, jetons in enumerate(map(torch.cat, zip(*paquets))):
                g, d = t // 14, jetons.shape[-1]
                carte = jetons[:, 1:].reshape(n, n, g, g, d).permute(4, 0, 2, 1, 3).reshape(1, d, n * g, n * g)
                lues[i].append((jetons[:, :1].mean(0, keepdim=True), carte))
        vu = []
        for i, (deux, pas) in enumerate(zip(lues, PAS)):
            cote = C // (7 if i < 2 else 14)
            cartes = torch.cat([F.interpolate(c.float(), size=(cote, cote), mode="area") for _, c in deux], 1)
            entree = torch.cat([torch.cat([g for g, _ in deux], -1).float(), cartes.flatten(2).transpose(1, 2)], 1)
            st = getattr(self, f"spatial_transform_{i + 1}")
            y = st[0](entree).transpose(1, 2).reshape(1, -1, cote, cote)
            y = F.interpolate(st[2](y).float(), size=(C // pas, C // pas), mode="bilinear", align_corners=True)
            vu.append(getattr(self, f"cross_attention_{i + 1}").image(y[0]))
        return C, vu

    @torch.no_grad()
    def forward(self, vu, lieux, points):
        """Logits [B, P, 2] aux pixels `points` [P, 2] pour les requêtes aux pixels `lieux` [B, 2], tous (ligne, colonne) entiers de l'image."""
        C, v = vu
        a1, a2, a3, a4 = (getattr(self, f"cross_attention_{i + 1}")(v[i], lieux, PAS[i]) for i in range(4))
        y = self.fusion_4(a4, taille=C // 7)
        y = self.fusion_3(a3, y, taille=C // 2)
        y = self.fusion_2(a2, y)
        y = self.fusion_1.avant(a1, y).float()
        g = (2 * points.flip(1).float() / (C - 1) - 1).expand(len(lieux), 1, -1, -1)
        y = F.grid_sample(y, g, mode="bilinear", align_corners=True)  # [B, c, 1, P], l'interpolation vers C x C aux seuls points
        return self.out_conv(self.fusion_1.out_conv(y)[:, :, 0].transpose(1, 2))


def charger(poids, dev="cpu"):
    etat = torch.load(poids, map_location="cpu", weights_only=True, mmap=True)["state_dict"]
    with torch.device("meta"):
        m = DuMaS()
    m.load_state_dict({k.removeprefix("net."): v for k, v in etat.items()}, assign=True)
    return m.eval().requires_grad_(False).to(dev)


# ------------------------------------------------------------------------------------------------ une vue


def preparer(rgb, masque, cote, marge=0.03):
    """L'objet recadré dans un carré gris de côté `cote`. Rend l'image normalisée [1, 3, C, C], le coin (ligne, colonne) du carré et son échelle."""
    y, x = np.nonzero(masque)
    l = round((1 + 2 * marge) * max(np.ptp(y) + 1, np.ptp(x) + 1))
    coin = np.array([(y.min() + y.max() + 1 - l) // 2, (x.min() + x.max() + 1 - l) // 2])
    carre = Image.new("RGB", (l, l), (round(255 * GRIS),) * 3)
    carre.paste(Image.fromarray(rgb), (int(-coin[1]), int(-coin[0])))
    t = torch.from_numpy(np.array(carre.resize((cote, cote), Image.BOX if l > cote else Image.BICUBIC))).permute(2, 0, 1).float() / 255
    return ((t - torch.tensor(MOYENNE)[:, None, None]) / torch.tensor(ECART)[:, None, None])[None], coin, cote / l


def etaler(points, n):
    """`n` rangs de `points` [N, 2] éloignés les uns des autres, en partant du plus central. Triés, toujours les mêmes."""
    if n >= len(points):
        return np.arange(len(points))
    p = points.astype(np.float64)
    pris = [int(((p - p.mean(0)) ** 2).sum(1).argmin())]
    d = ((p - p[pris[0]]) ** 2).sum(1)
    while len(pris) < n:
        pris.append(int(d.argmax()))
        d = np.minimum(d, ((p - p[pris[-1]]) ** 2).sum(1))
    return np.sort(pris)


def lire_vue(modele, rgb, masque, forme, cellules, n=1200, cote=518, niveau="texture", lot=16, dev="cpu"):
    """`ancres` [n], `score` [n, n] et les secondes passées sur l'image puis sur les requêtes."""
    _, w, q = (int(v) for v in forme)
    centres = (np.stack([cellules // w, cellules % w], 1) + 0.5) * q  # (ligne, colonne) dans la photo
    ancres = etaler(centres, n)
    image, coin, s = preparer(rgb, masque, cote)
    lieux = torch.from_numpy(np.clip(np.floor((centres[ancres] - coin) * s), 0, cote - 1).astype(np.int64)).to(dev)
    autocast = lambda: torch.autocast("cuda", torch.bfloat16, enabled=dev.startswith("cuda"))
    t0 = time.time()
    with autocast():
        vu = modele.image(image.to(dev))
    if dev.startswith("cuda"):
        torch.cuda.synchronize()
    t1 = time.time()
    with autocast():
        M = torch.cat([modele(vu, lieux[a:a + lot], lieux)[..., NIVEAUX.index(niveau)].float().cpu() for a in range(0, len(lieux), lot)])
    score = ((M + M.T) / 2).numpy().astype(np.float16)
    return ancres, score, (t1 - t0, time.time() - t1)


def a_faire(a):
    fichiers = sorted(a.photos.glob("*__*.npz"))
    assert fichiers, f"aucune photo dans {a.photos}"
    if a.objets:
        fichiers = [f for f in fichiers if nom_objet(f.stem)[0] in a.objets.split(",")]
    [permettre(nom_objet(f.stem)[0], a.preuve_finale) for f in fichiers]
    return [f for f in fichiers if not (a.sortie / f.name).exists()]


def traiter(modele, fichiers, a):
    a.sortie.mkdir(parents=True, exist_ok=True)
    for f in fichiers:
        with np.load(f) as z:
            masque, forme, cellules = z["masque"], z["forme"], z["cellules"].astype(np.int64)
        rgb = np.asarray(Image.open(f.with_name(f"{f.stem}_{a.image}.png")).convert("RGB"))
        ancres, score, (ti, tr) = lire_vue(modele, rgb, masque, forme, cellules, a.n, a.cote, a.niveau, a.lot, a.dev)
        tmp = a.sortie / f"{f.stem}.tmp"
        with open(tmp, "wb") as sortie:
            np.savez(sortie, ancres=ancres, score=score)
        tmp.replace(a.sortie / f.name)
        print(f"{f.stem} : {len(ancres)} requêtes, image {ti:.1f} s, requêtes {tr:.1f} s ({tr / len(ancres):.3f} s chacune)", flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("photos", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--image", default="base")
    p.add_argument("--niveau", choices=NIVEAUX, default="texture")
    p.add_argument("--n", type=int, default=1200)
    p.add_argument("--cote", type=int, choices=(518, 1036), default=518)
    p.add_argument("--objets")
    p.add_argument("--dev", default="cuda")
    p.add_argument("--lot", type=int, help="requêtes par passe (16 sur GPU à 518, 4 à 1036, 1 sur processeur)")
    p.add_argument("--poids", type=Path)
    p.add_argument("--preuve_finale", action="store_true")
    a = p.parse_args(argv)
    a.lot = a.lot or ((16 if a.cote == 518 else 4) if a.dev.startswith("cuda") else 1)
    fichiers = a_faire(a)
    if fichiers:
        poids = a.poids or Path(os.environ["MATERIALS_SEG_DATA"]) / "derived/dumas_selection/model-epoch=09.ckpt"
        traiter(charger(poids, a.dev), fichiers, a)
    print(len(fichiers), "vues écrites dans", a.sortie, flush=True)


if __name__ == "__main__":
    principal()

"""Un comparateur qui regarde deux groupes à la fois, au lieu de décrire chaque morceau seul puis de mesurer une distance.

    python -m labo.confrontation extraire <jetons> --tete <P9.pt> --liste <liste.json> --reserve <reserve10.json> --controle <liste.json>...    # carte : scènes simulées et montages, une fois pour toutes
    python -m labo.confrontation reels <jetons réels> --tete <P9.pt> --mesures <mesures de labo.reunir> --objets a,b                             # carte : les mêmes jetons, pièce par pièce, sans vérité
    python -m labo.confrontation apprendre <jetons> <modèles> --bras c1,t1,c2                                                                     # carte : c = complet, t = témoin, puis la graine
    python -m labo.confrontation lire <jetons réels> <mesures> <sortie> --modeles c1.pt c2.pt --trame <labo.trame decrire> --objets a,b          # un avis pour `labo.reunir --plus`
    python -m labo.confrontation juger <verites_pieces.json> --avis complet=<sortie> temoin=<sortie>                                              # la porte, avant toute carte

Nos têtes écrasent un morceau en 32 nombres sans savoir à quoi il sera comparé. Ici le modèle reçoit deux paquets d'emplacements et un troisième, le contexte, pris dans le reste de l'objet : quelle variation y est ordinaire ?
Chaque emplacement donne trois jetons : les couches cachées de la tête fine (`labo.tete_fine`), une fenêtre de relief de 3 mm lue à pas fixe en mm, et le reflet par tranche d'angle (`labo.posterieur.REFLET`). L'inclinaison s'y ajoute.
Chaque paquet se regarde, regarde l'autre, puis le contexte, avec les mêmes poids des deux côtés : la cote ne dépend pas de l'ordre.
L'albédo n'entre pas comme jeton. Les couches cachées viennent de photos en couleur : elles peuvent donc encore le porter. D'où le témoin, le même modèle qui ne reçoit que la couleur et la clarté.

Exemples, par jumeaux : deux parties séparées d'une matière (deux clartés, deux morceaux, deux lieux, deux vues), et la première face à une partie d'une autre matière de couleur proche, coupée de la même façon. Même contexte pour les deux,
et autant des deux réponses à chaque écart de couleur : ni la coupe, ni le contexte, ni la couleur ne trahit la réponse. Les couples où la tête fine hésite (cote sous 3) passent d'abord.
Lecture : les pièces que la somme réunit déjà franchement forment des groupes, et seuls les couples de groupes proches du seuil reçoivent une cote. Les autres gardent la leur.
Gardes : fichiers de la réserve écartés avec toutes leurs poses, scènes de contrôle jamais apprises, objets fermés refusés, taille et durée de l'extraction bornées. Aucun objet annoté n'est appris, et la vérité n'est lue que par `juger`.
"""

import argparse
import json
import math
import re
import shutil
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from labo.posterieur import REFLET

LOTS = "rcS:3,vR3:2,vS1:1.5,vN1:1.5,vD1:2,mB1:2.5"
FENETRE, PAS_FENETRE, INCLINAISON = 11, 0.3, 110  # points et pas en mm de la fenêtre de relief, premier canal d'inclinaison du raster (puis courbure)
LARGES = {"fin": 64, "moyen": 128, "large": 512, "relief": 2 * FENETRE**2, "reflet": len(REFLET), "geo": 5}  # geo : inclinaison, courbure, finesse, relief connu, reflet connu
DEBUTS = dict(zip(LARGES, np.cumsum([0, *LARGES.values()])))
OU = {k: slice(int(DEBUTS[k]), int(DEBUTS[k]) + n) for k, n in LARGES.items()}
LARGEUR = sum(LARGES.values())
PLACES, CONTEXTE, MINI = 24, 16, 6         # emplacements lus par groupe et dans le contexte, et le moins qu'un groupe puisse en avoir
RESERVES = 32                               # emplacements gardés par groupe : chaque passage en tire `PLACES`
HESITE = 3.0                                # cote de la tête fine sous laquelle un couple passe d'abord
SEUIL, DOUTE, SURS, CONTACT = 0.6, 2.0, 3.0, 0.25  # seuil commun de la chaîne (niveau -0,6), demi-largeur du doute, cote au-dessus de laquelle deux pièces ne font déjà qu'un groupe, contact de la chaîne
BORNES = (-3.0, 3.0)
CACHES = (0.3, 0.15, 0.15)                  # part des exemples où chaque sorte de jeton se tait. La tête fine a appris sur ces mêmes scènes : ses couches y sont trop sûres d'elles
POIDS = (0, 0.25, 0.5, 0.75, 1, 1.5, 2)     # poids essayés par `juger`, choisis sans l'objet noté
FERMES = re.compile(r"^(e(0\d|10)_|obj_16|obj_18|straw_hat)")


def ouvert(objet):
    assert not FERMES.match(objet), f"{objet} ne se lit pas ici"
    return objet


# ------------------------------------------------------------------------------------------------ les jetons


class Ecoute:
    """Les couches cachées de la tête fine au dernier passage : ce qui précède sa dernière couche (un pixel sur deux), la sortie de `m4` (un sur quatre) et les lampes réunies du socle (un sur seize)."""

    def __init__(self, tete):
        self.cartes, noter = {}, lambda nom, x: self.cartes.__setitem__(nom, x.detach()[0].float())
        tete.m2[2].register_forward_hook(lambda m, e, s: noter("fin", s))
        tete.m4.register_forward_hook(lambda m, e, s: noter("moyen", s))
        tete.m16.register_forward_pre_hook(lambda m, e: noter("large", e[0][:, : LARGES["large"]]))

    def aux(self, y, x):
        """[n, 704] aux pixels (y, x) de l'image lue."""
        lire = lambda c, pas: c[:, (y / pas).long().clamp(0, c.shape[1] - 1), (x / pas).long().clamp(0, c.shape[2] - 1)].T
        return torch.cat([lire(self.cartes[k], pas) for k, pas in (("fin", 2), ("moyen", 4), ("large", 16))], 1)


def fenetres_de_relief(R, mm, y, x):
    """[n, 242] : les deux pentes autour des pixels (y, x), à pas fixe en mm, zéro là où la photo ne les donne pas. `R` [6, H, W], comme `labo.tete_fine.relief_plein`."""
    sur = (R[5:6] > 0.5).float()
    c = torch.cat([R[:2] * R.new_tensor([1, -1])[:, None, None] * sur, sur])[None]
    d = (torch.arange(FENETRE, device=R.device) - FENETRE // 2) * PAS_FENETRE / mm
    gy, gx = (y[:, None, None] + d[:, None]).expand(-1, -1, FENETRE), (x[:, None, None] + d[None]).expand(-1, FENETRE, -1)
    grille = torch.stack([2 * gx / R.shape[2] - 1, 2 * gy / R.shape[1] - 1], -1).reshape(1, len(y), FENETRE**2, 2)
    v = F.grid_sample(c.float(), grille.float(), mode="bilinear", padding_mode="zeros", align_corners=False)[0]  # [3, n, 121]
    return (v[:2] / v[2:].clamp_min(0.25)).permute(1, 0, 2).reshape(len(y), -1).clamp(-2, 2)


def couleur_ici(image, y, x):
    """Logarithme de la couleur linéaire de l'image sans reflet, moyenne de cinq pixels sur cinq. `image` [3, H, W] uint8."""
    from labo.tete_fine import LINEAIRE

    c = F.avg_pool2d(LINEAIRE.to(image.device)[image.long()][None], 5, 1, 2, count_include_pad=False)[0]
    return torch.log(c[:, y.long().clamp(0, c.shape[1] - 1), x.long().clamp(0, c.shape[2] - 1)].T + 0.01)


def assembler(caches, R, mm, y, x, canaux):
    """Une ligne de `LARGEUR` nombres par emplacement. `canaux` [n, reflet + 2] tirés du raster, ou rien. `R` ou rien : un montage de vrais tissus n'a ni relief ni raster."""
    n, dev = len(caches), caches.device
    relief = fenetres_de_relief(R, mm, y, x) if R is not None else torch.zeros(n, LARGES["relief"], device=dev)
    reflet = canaux[:, :-2] if canaux is not None else torch.zeros(n, LARGES["reflet"], device=dev)
    geo = torch.zeros(n, 5, device=dev)
    geo[:, 2], geo[:, 3], geo[:, 4] = math.log(mm / 0.25), R is not None, canaux is not None
    if canaux is not None:
        geo[:, :2] = canaux[:, -2:]
    return torch.nan_to_num(torch.cat([caches, relief, reflet.float(), geo], 1)).clamp(-100, 100)


# ------------------------------------------------------------------------------------------------ extraire les scènes


cle_de = lambda f: (f.split("/")[-3], Path(f).stem.rsplit("_", 1)[0])  # (lot, scène)


def choisir_vues(liste, reserve, parts, n, graine=0):
    """Au plus `n` lectures à plusieurs matières, deux poses par scène, selon la part de chaque lot, dans un ordre au hasard. Une scène dont une seule pose est en réserve sort entière."""
    parts = {k: float(v) for k, v in (p.split(":") for p in parts.split(","))}
    fermees, scenes, h = {cle_de(f) for f in reserve}, {}, np.random.default_rng(graine)
    for x in liste:
        lot, numero = cle_de(x["fichier"])
        if lot in parts and (lot, numero) not in fermees and x["matieres"] > 1 and x["pixels"] >= 15_000:
            assert not 30001 <= int(numero) <= 30999 and int(numero) < 90000, x["fichier"]
            scenes.setdefault((lot, numero), []).append(x)
    sortie = []
    for lot, p in parts.items():
        cles, pris = [k for k in scenes if k[0] == lot], 0
        for i in h.permutation(len(cles)):
            if pris >= n * p / sum(parts.values()):
                break
            vues = scenes[cles[i]]
            vues = [vues[j] for j in h.permutation(len(vues))[:2]]
            sortie.append(vues)
            pris += len(vues)
    return [x for i in h.permutation(len(sortie)) for x in sortie[i]]


class Vues(torch.utils.data.Dataset):
    """Une lecture simulée prête pour `labo.tete_fine.transformer` : l'image de base et quatre lampes. À la place des morceaux, le numéro de chaque pixel : après cadrage et miroir, on sait d'où vient chaque emplacement."""

    def __init__(self, liste, graine=0):
        self.liste, self.graine = liste, graine

    def __len__(self):
        return len(self.liste)

    def __getitem__(self, i):
        from scipy import ndimage

        from labo.sim2.stockage import lire_lecture
        from labo.tete_fine import relief_plein

        x, rng = self.liste[i], np.random.default_rng((self.graine, i))
        with np.load(x["fichier"]) as z:
            lampes = sorted((k for k in z.files if k[0] == "i" and k[1:].isdigit()), key=lambda k: int(k[1:]))[1:]
            pris = ["i0", *rng.choice(lampes, min(4, len(lampes)), replace=False)]
            octets, m, mm = [torch.from_numpy(z[p].copy()) for p in (*pris, "i0")], z["m"].astype(np.int32), float(z["pas"])
        pieces, n = np.zeros(m.shape, np.int32), 0
        for j in np.unique(m[m > 0]):
            c, k = ndimage.label(m == j)
            pieces[c > 0], n = c[c > 0] + n, n + k
        f, relief, plus = Path(x["fichier"]), None, None
        if (g := f.parents[1] / "rasters" / f"{f.stem}.pt").exists():
            d = lire_lecture(g)
            y, u = (np.flatnonzero((d["masque_px"] > 0).any(k).numpy()) for k in (1, 0))
            relief = relief_plein(d)[:, y[0]:y[-1] + 1, u[0]:u[-1] + 1]
            assert relief.shape[1:] == m.shape, x["fichier"]
            numero = torch.full(d["masque"].shape, -1, dtype=torch.int32)
            numero[d["masque"]] = torch.arange(int(d["masque"].sum()), dtype=torch.int32)
            q = int(d["q"])
            numero = numero.repeat_interleave(q, 0).repeat_interleave(q, 1)[y[0]:y[-1] + 1, u[0]:u[-1] + 1]
            plus = numero.reshape(-1), d["x"][[*REFLET, INCLINAISON, INCLINAISON + 1]], d["P"]
        pixels = torch.arange(1, m.size + 1, dtype=torch.int32).view(m.shape)
        ex = "simulee", octets, torch.tensor([p == "i0" for p in pris]), torch.from_numpy(m), pixels, torch.arange(int(m.max()) + 1), list(x.get("metaux", ())), int(rng.integers(2**31)), relief, mm if relief is not None else 0.0
        return i, ex, torch.from_numpy(pieces).reshape(-1), plus


@torch.no_grad()
def d_une_scene(modele, tete, ecoute, ex, pieces, plus, n, cote, dev, couleur, decor):
    """Les emplacements d'une lecture : jetons, z de la tête, couleur, matière, morceau et lieu. Rien si elle montre trop peu."""
    from labo.tete_fine import PAQUET, PAS, tirer, transformer
    from labo.tete_lampes import descripteurs

    toile, base, e, pixel, _, (R, mm) = transformer(ex, cote, dev, couleur, decor)
    E = e[None, None].float()
    e = torch.where((F.max_pool2d(E, 3, 1, 1) == -F.max_pool2d(-E, 3, 1, 1))[0, 0], e, 0)  # loin des bords
    pieces, W = pieces.to(dev), ex[3].shape[1]
    q = pieces[(pixel - 1).clamp_min(0)] * (pixel > 0)
    i = tirer(e, n, torch.Generator(dev).manual_seed(ex[7]), q)
    if len(i) < 40 or len(e.flatten()[i].unique()) < 2:
        return None
    with torch.autocast("cuda", torch.bfloat16, enabled=dev.startswith("cuda")):
        z = tete(descripteurs(modele, toile, dev, PAQUET), toile, base, R, mm).float()
    y, x = (PAS * (v + 0.5) for v in (i // e.shape[1], i % e.shape[1]))
    ou, canaux = pixel.flatten()[i] - 1, None
    lieu = torch.stack([ou // W, ou % W, torch.zeros_like(ou)], 1).float() * float(ex[9] or 1)
    if plus is not None:
        c = plus[0].to(dev)[ou].long()
        canaux, lieu = plus[1].to(dev).float()[:, c.clamp_min(0)].T * (c >= 0)[:, None], plus[2].to(dev).float()[c.clamp_min(0)]
    X = assembler(ecoute.aux(y, x), R, mm, y, x, canaux)
    return {"X": X.half(), "z": z.flatten(1)[:, i].T.half(), "couleur": couleur_ici(toile[int(base.nonzero()[0, 0])], y, x).half(), "matiere": e.flatten()[i].short(), "morceau": q.flatten()[i].int(), "lieu": lieu.float()}


def poids_du_dossier(d):
    return sum(f.stat().st_size for f in d.glob("*.npz")) / 1e9


def extraire(a):
    from labo.tete_fine import charger_etat

    a.jetons.mkdir(parents=True, exist_ok=True)
    lire = lambda f: json.loads(Path(f).read_text(encoding="utf-8"))
    taches = [("c", [x for f in a.controle for x in lire(f) if x["matieres"] > 1 and x["pixels"] >= 15_000][: a.n_controle], 0.0, 0.0),
              ("a", choisir_vues(lire(a.liste), lire(a.reserve), a.parts, a.n, a.graine), a.couleur, a.decor)]
    tete, modele = charger_etat(a.tete, a.dev)
    ecoute, t0, noms = Ecoute(tete), time.time(), {}
    biais = float(tete.biais)
    for sorte, liste, couleur, decor in taches:
        for x in liste:
            noms.setdefault(cle_de(x["fichier"]), len(noms))
        blocs = [k for k in range(0, len(liste), a.bloc) if not (a.jetons / f"{sorte}_{k:06d}.npz").exists()]
        rangs = [i for k in blocs for i in range(k, min(k + a.bloc, len(liste)))]
        charger = torch.utils.data.DataLoader(torch.utils.data.Subset(Vues(liste, a.graine), rangs), batch_size=None, num_workers=a.ouvriers, prefetch_factor=4 if a.ouvriers else None)
        L, vides = [], 0
        for fait, (i, ex, pieces, plus) in enumerate(charger, 1):
            r = d_une_scene(modele, tete, ecoute, ex, pieces, plus, a.places, a.cote // 16 * 16, a.dev, couleur, decor)
            if r is not None:
                k = len(r["X"])
                L.append({**{c: v.cpu().numpy() for c, v in r.items()}, "scene": np.full(k, noms[cle_de(liste[i]["fichier"])], np.int32), "vue": np.full(k, i, np.int32)})
            vides += r is None
            if (i + 1) % a.bloc == 0 or fait == len(rangs):
                f = a.jetons / f"{sorte}_{i // a.bloc * a.bloc:06d}.npz"
                if L:
                    np.savez(f.with_suffix(".tmp.npz"), **{c: np.concatenate([x[c] for x in L]) for c in L[0]}, biais=np.float32(biais))
                    f.with_suffix(".tmp.npz").replace(f)
                L, go, minutes = [], poids_du_dossier(a.jetons), (time.time() - t0) / 60
                print(f"{sorte} {fait}/{len(rangs)} lectures, {vides} vides, {go:.2f} Go, {minutes:.1f} min, {fait / max(time.time() - t0, 1e-9):.1f} par seconde depuis le départ", flush=True)
                if go > a.go * (1 - a.bloc / 4000) or minutes > a.minutes or shutil.disk_usage(a.jetons).free < a.libre * 1e9:
                    print("arrêt : la taille, la durée ou la place libre permise est atteinte", flush=True)
                    return


# ------------------------------------------------------------------------------------------------ extraire un objet réel


def places_d_une_vue(piece, cellules, forme, par, h):
    """Rangs de cellules : au plus `par` dans chaque pièce, loin de ses bords quand c'est possible."""
    H, W, _ = (int(v) for v in forme)
    g = np.full((H + 2, W + 2), -1)
    y, x = cellules // W + 1, cellules % W + 1
    g[y, x] = piece
    dedans = np.all([g[y + dy, x + dx] == piece for dy in (-1, 0, 1) for dx in (-1, 0, 1)], 0)
    cle = h.random(len(piece)) + ~dedans  # l'intérieur d'abord, au hasard
    o = np.lexsort((cle, piece))
    debut = np.r_[0, np.flatnonzero(np.diff(piece[o])) + 1]
    rang = np.arange(len(o)) - np.repeat(debut, np.diff(np.r_[debut, len(o)]))
    return np.sort(o[rang < par])


@torch.no_grad()
def d_une_vue(modele, tete, ecoute, photo, raster, piece, place, par, cote, dev, h):
    from labo.tete_fine import lire_image, pas_mm, relief_plein
    from labo.tete_lampes import choisir_images

    d = torch.load(raster, weights_only=False)
    with np.load(photo) as z:
        masque, forme, cellules = z["masque"], z["forme"], z["cellules"].astype(np.int64)
    for c in (d["place"]["cellules"], place["cellules"]):
        assert np.array_equal(np.asarray(c), cellules), f"{photo.stem} : photo, raster et pièces n'ont pas le même cadre"
    vues, base = choisir_images(photo, "base+4")
    q, R, mm = int(forme[2]), relief_plein(d), 0.0
    mm = pas_mm(d["P"].float().numpy(), cellules, forme) / q
    Z, sy, sx = lire_image(modele, tete, vues, base, masque, cote, dev, 1, R, mm)
    i = places_d_une_vue(np.asarray(piece), cellules, forme, par, h)
    y, x = (torch.as_tensor((v + 0.5) * q, dtype=torch.float32, device=dev) for v in (cellules[i] // int(forme[1]), cellules[i] % int(forme[1])))
    canaux = d["x"][[*REFLET, INCLINAISON, INCLINAISON + 1]].float()[:, i].T.to(dev)
    X = assembler(ecoute.aux(y * sy, x * sx), R[:, : masque.shape[0], : masque.shape[1]].to(dev).float(), mm, y, x, canaux)
    X[:, OU["geo"].start + 2] = math.log(mm / sy / 0.25)  # la finesse de l'image lue, comme pour les scènes
    im = torch.from_numpy(np.asarray(vues[0]).copy()).permute(2, 0, 1).to(dev)
    z = Z[:, (y * sy).long().clamp(0, Z.shape[1] - 1), (x * sx).long().clamp(0, Z.shape[2] - 1)].T
    return {"X": X.half().cpu().numpy(), "z": z.half().cpu().numpy(), "couleur": couleur_ici(im, y, x).half().cpu().numpy(), "piece": np.asarray(piece)[i].astype(np.int32), "lieu": d["P"].float()[i].numpy()}


def reels(a):
    from labo.tete_fine import charger_etat
    from labo.trame import empreinte

    a.jetons.mkdir(parents=True, exist_ok=True)
    tete, modele = charger_etat(a.tete, a.dev)
    ecoute = Ecoute(tete)
    for o in map(ouvert, a.objets):
        if (a.jetons / f"{o}.npz").exists():
            continue
        t0, M, L = time.time(), torch.load(a.mesures / f"{o}.pt", weights_only=False), []
        cas = sorted(M["vues"])
        for k, c in enumerate(cas[: a.vues or None]):
            r = d_une_vue(modele, tete, ecoute, a.photos / f"{c}__0.npz", a.rasters / f"{c}__0.pt", *M["vues"][c], a.par, a.cote, a.dev, np.random.default_rng((0, k)))
            L.append(r | {"vue": np.full(len(r["X"]), k, np.int32)})
        f = a.jetons / f"{o}.tmp.npz"  # un fichier coupé ne passe jamais pour un objet fini
        np.savez(f, **{c: np.concatenate([x[c] for x in L]) for c in L[0]}, biais=np.float32(float(tete.biais)), pieces=empreinte(M["l"]))
        f.replace(a.jetons / f"{o}.npz")
        print(f"{o:16s} {len(L):2d} vues, {sum(len(x['X']) for x in L):6d} emplacements, {time.time() - t0:.0f} s", flush=True)


# ------------------------------------------------------------------------------------------------ les couples à apprendre


FACONS, PARTS_FACONS = ("clarte", "morceau", "lieu", "vue"), (0.4, 0.3, 0.2, 0.1)


def couper(i, T, facon, sens, h):
    """Deux parties séparées des emplacements `i` et ce qui reste, ou rien. `T` : les colonnes de la table. `sens` : l'axe et l'ordre des vues du tirage, les mêmes pour les deux matières d'une paire."""
    axe, vues = sens
    if facon == "morceau":
        cle = T["vue"][i].astype(np.int64) * 100_000 + T["morceau"][i]
        u = h.permutation(np.unique(cle))
        reste, u = (u[:1], u[1:]) if len(u) > 2 else (u[:0], u)
        a, b, c = i[np.isin(cle, u[: len(u) // 2])], i[np.isin(cle, u[len(u) // 2:])], i[np.isin(cle, reste)]
    elif facon == "vue":
        dans = np.isin(T["vue"][i], vues[: len(vues) // 2])
        a, b, c = i[dans], i[~dans], i[:0]
    else:
        v = np.exp(T["couleur"][i].astype(np.float32)).mean(1) if facon == "clarte" else T["lieu"][i] @ axe
        o, k = i[np.argsort(v, kind="stable")], int(0.4 * len(i))
        a, b, c = o[:k], o[len(o) - k:], o[k:len(o) - k]
    return (a, b, c) if min(len(a), len(b)) >= MINI else None


def couples_d_une_scene(i, T, biais, h, combien=12):
    """[(emplacements d'un groupe, de l'autre, du contexte, même matière, cote de la tête fine, écart de couleur)]. `i` : les emplacements de la scène.

    Chaque tirage prend deux matières X et Y, les coupe de la même façon et rend deux couples jumeaux : (X1, X2), une même matière, et (X1, Y2), deux matières. Même premier groupe, même coupe, et exactement le même contexte :
    toute la scène sauf X1, X2, Y1 et Y2. Sinon le contexte dirait la réponse : ce qui reste de X et de Y n'y était présent que pour deux matières (aire de 0,95 à lui seul)."""
    par = {m: i[T["matiere"][i] == m] for m in np.unique(T["matiere"][i])}
    par = {m: x for m, x in par.items() if len(x) >= 2 * MINI}
    if len(par) < 2:
        return []
    noms = list(par)
    moyenne = {m: T["couleur"][x].astype(np.float32).mean(0) for m, x in par.items()}
    paires = [(a, b) for k, a in enumerate(noms) for b in noms[k + 1:]]
    p = np.array([math.exp(-np.linalg.norm(moyenne[a] - moyenne[b]) / 0.5) + 1e-3 for a, b in paires])
    remplir, moyen = lambda x, n: h.choice(x, n, len(x) < n), lambda c, x: T[c][x].astype(np.float32).mean(0)
    L, vues = [], np.unique(T["vue"][i])
    for _ in range(6 * combien):
        if len(L) >= 2 * combien:
            break
        facon, paire = FACONS[h.choice(4, p=PARTS_FACONS)], h.permutation(paires[h.choice(len(paires), p=p / p.sum())])
        sens = h.normal(size=3), h.permutation(vues)
        X, Y = (couper(par[m], T, facon, sens, h) for m in paire)
        if X is None or Y is None:
            continue
        k = h.integers(2)  # le côté du premier groupe
        reste = np.setdiff1d(i, np.concatenate([*X[:2], *Y[:2]]))
        reste = remplir(reste if len(reste) >= MINI else i, RESERVES)
        for meme, a, b in ((True, X[k], X[1 - k]), (False, X[k], Y[1 - k])):
            L.append((remplir(a, RESERVES), remplir(b, RESERVES), reste, meme, biais - float(((moyen("z", a) - moyen("z", b)) ** 2).sum()), float(np.linalg.norm(moyen("couleur", a) - moyen("couleur", b)))))
    return L


def banque(T, biais, graine=0, combien=12):
    """Tous les couples, en tableaux : emplacements [n, 3, RESERVES], même matière, cote de la tête fine, écart de couleur."""
    h = np.random.default_rng(graine)
    o = np.argsort(T["scene"], kind="stable")
    L = [c for i in np.split(o, np.flatnonzero(np.diff(T["scene"][o])) + 1) for c in couples_d_une_scene(i, T, biais, h, combien)]
    return {"ou": np.array([c[:3] for c in L], np.int64), "meme": np.array([c[3] for c in L], bool), "cote": np.array([c[4] for c in L], np.float32), "ecart": np.array([c[5] for c in L], np.float32)}


def priorite(B):
    """Chance de tirer chaque couple. D'abord là où la tête fine hésite. À écart de couleur égal, les deux réponses pèsent autant : la couleur ne dit alors rien, ni dans un sens ni dans l'autre.

    Favoriser une même matière de couleurs éloignées et deux matières de couleurs proches apprenait l'inverse du vrai : « couleurs éloignées, donc même matière »."""
    w, meme, tranches = np.where(np.abs(B["cote"]) < HESITE, 1.0, 0.1), B["meme"], min(12, 1 + len(B["meme"]) // 40)
    t = np.searchsorted(np.quantile(B["ecart"], np.linspace(0, 1, tranches + 1)[1:-1]), B["ecart"])
    M = np.stack([np.bincount(t, w * (meme == m), tranches) for m in (False, True)])
    w = w * (M.min(0) / np.maximum(M, 1e-9))[meme.astype(int), t]
    return w / w.sum()


# ------------------------------------------------------------------------------------------------ le modèle


class Attention(nn.Module):
    def __init__(self, d, tetes):
        super().__init__()
        self.tetes, self.q, self.kv, self.sortie = tetes, nn.Linear(d, d), nn.Linear(d, 2 * d), nn.Linear(d, d)

    def forward(self, x, y):
        c = lambda t: t.view(*t.shape[:2], self.tetes, -1).transpose(1, 2)
        k, v = self.kv(y).chunk(2, -1)
        return self.sortie(F.scaled_dot_product_attention(c(self.q(x)), c(k), c(v)).transpose(1, 2).flatten(2))


class Regard(nn.Module):
    """Un groupe se regarde, regarde l'autre, puis le contexte. Mêmes poids pour les deux groupes."""

    def __init__(self, d, tetes, perte):
        super().__init__()
        self.normes, self.vers = nn.ModuleList(nn.LayerNorm(d) for _ in range(4)), nn.ModuleList(Attention(d, tetes) for _ in range(3))
        self.mlp, self.perte = nn.Sequential(nn.Linear(d, 2 * d), nn.GELU(), nn.Dropout(perte), nn.Linear(2 * d, d)), nn.Dropout(perte)

    def un(self, a, b, c):
        for norme, vers, y in zip(self.normes, self.vers, (None, b, c)):
            x = norme(a)
            a = a + self.perte(vers(x, x if y is None else norme(y)))
        return a + self.perte(self.mlp(self.normes[3](a)))

    def forward(self, a, b, c):
        return self.un(a, b, c), self.un(b, a, c)


class Fenetre(nn.Module):
    """La fenêtre de relief d'un emplacement : la trame sans la pente d'ensemble, et sa force à part."""

    def __init__(self, d):
        super().__init__()
        self.c = nn.Sequential(nn.Conv2d(4, 24, 3, padding=1), nn.GELU(), nn.Conv2d(24, 48, 3, 2, 1), nn.GELU(), nn.Conv2d(48, 48, 3, padding=1), nn.GELU())
        self.sortie = nn.Linear(97, d)

    def forward(self, x):
        t = x.reshape(-1, 2, FENETRE, FENETRE)
        t = t - t.mean((2, 3), keepdim=True)
        force = (t.square().mean((1, 2, 3), keepdim=True) + 1e-4).sqrt()
        h = self.c(torch.cat([t / 0.2, t / force], 1).clamp(-6, 6))
        return self.sortie(torch.cat([h.mean((2, 3)), h.amax((2, 3)), force.log().flatten(1)], 1)).view(*x.shape[:-1], -1)


class Confronter(nn.Module):
    """`temoin` : un seul jeton par emplacement, sa couleur et sa clarté. Sinon trois : couches cachées, relief, reflet."""

    def __init__(self, temoin=False, d=128, etages=2, tetes=4, perte=0.1):
        super().__init__()
        self.temoin, n = temoin, 3 if temoin else LARGEUR
        self.register_buffer("moyenne", torch.zeros(n)), self.register_buffer("ecart", torch.ones(n))
        mlp = lambda n: nn.Sequential(nn.Linear(n, d), nn.GELU(), nn.Dropout(perte), nn.Linear(d, d))
        if temoin:
            self.couleur = mlp(3)
        else:
            self.photo, self.reflet, self.relief, self.geo = mlp(OU["large"].stop), mlp(LARGES["reflet"]), Fenetre(d), nn.Linear(LARGES["geo"], d)
        self.sorte, self.absent = nn.Parameter(0.02 * torch.randn(3, d)), nn.Parameter(0.02 * torch.randn(3, d))
        self.regards, self.norme = nn.ModuleList(Regard(d, tetes, perte) for _ in range(etages)), nn.LayerNorm(d)
        self.fin = nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Dropout(perte), nn.Linear(d, 1))
        self.register_buffer("echelle", torch.ones(()))  # réglée sur les scènes de contrôle

    def regler_entree(self, X):
        self.moyenne.copy_(X.mean(0)), self.ecart.copy_(X.std(0).clamp_min(1e-3))

    def jetons(self, X, tait):
        """[lot, emplacements, n] vers [lot, emplacements x sortes, d]. `tait` [lot, 3] : sortes cachées à l'apprentissage."""
        x = ((X - self.moyenne) / self.ecart).clamp(-6, 6)
        if self.temoin:
            return self.couleur(x)
        geo, connu = self.geo(x[..., OU["geo"]]), X[..., OU["geo"]][..., 3:] > 0.5
        t = torch.stack([self.photo(x[..., : OU["large"].stop]), self.relief(X[..., OU["relief"]]), self.reflet(x[..., OU["reflet"]])], 2) + geo[:, :, None]
        la = torch.cat([torch.ones_like(connu[..., :1]), connu], -1) & ~tait[:, None]
        return (torch.where(la[..., None], t, self.absent) + self.sorte).flatten(1, 2)

    def forward(self, A, B, C, tait=None):
        """Cote « même matière » de chaque couple [lot]. `A`, `B`, `C` : [lot, emplacements, LARGEUR], ou la couleur pour le témoin."""
        tait = torch.zeros(len(A), 3, dtype=torch.bool, device=A.device) if tait is None else tait
        a, b, c = (self.jetons(x, tait) for x in (A, B, C))
        for r in self.regards:
            a, b = r(a, b, c)
        a, b = (self.norme(x).mean(1) for x in (a, b))
        return self.fin(torch.cat([(a - b).abs(), a + b], 1))[:, 0].float() * self.echelle


def coter(modele, X, ou, tirages=4, lot=256, graine=0):
    """Cote moyenne de `tirages` lectures de chaque couple. `ou` [n, 3, RESERVES]."""
    g, S = torch.Generator(X.device).manual_seed(graine), torch.zeros(len(ou), device=X.device)
    modele.eval()
    with torch.no_grad(), torch.autocast("cuda", torch.bfloat16, enabled=X.device.type == "cuda"):
        for _ in range(tirages):
            k = [torch.randperm(RESERVES, generator=g, device=X.device)[:n] for n in (PLACES, PLACES, CONTEXTE)]
            for s in range(0, len(ou), lot):
                S[s:s + lot] += modele(*(X[ou[s:s + lot, j][:, k[j]]].float() for j in range(3))) / tirages
    return S


# ------------------------------------------------------------------------------------------------ apprendre


def charger(dossier, sorte, dev):
    """La table des emplacements d'une sorte de lectures (`a` apprises, `c` contrôle). Les jetons vont droit sur la carte, à leur place : jamais deux copies."""
    fs = sorted(f for f in dossier.glob(f"{sorte}_*.npz") if ".tmp" not in f.name)
    assert fs, f"aucun jeton « {sorte} » dans {dossier}"
    T = []
    for f in fs:
        with np.load(f) as z:
            T.append({c: z[c] for c in z.files if c not in ("X", "biais")})
            biais = float(z["biais"])
    X, d = torch.empty(sum(len(t["scene"]) for t in T), LARGEUR, dtype=torch.float16, device=dev), 0
    for f, t in zip(fs, T):
        with np.load(f) as z:
            X[d:d + len(t["scene"])] = torch.from_numpy(z["X"])
        d += len(t["scene"])
    return X, {c: np.concatenate([t[c] for t in T]) for c in T[0]}, biais


def aire_pesee(s, meme, w=None):
    """Chance, pesée, qu'un couple d'une même matière ait une plus haute cote qu'un couple de deux."""
    w = np.ones(len(s)) if w is None else w
    a, b, wa, wb = s[meme], s[~meme], w[meme], w[~meme]
    if not len(a) or not len(b):
        return np.nan
    o = np.argsort(b)
    c = np.r_[0, np.cumsum(wb[o])]
    return float((wa * (c[np.searchsorted(b[o], a)] + c[np.searchsorted(b[o], a, "right")])).sum() / 2 / (wa.sum() * wb.sum()))


def bilan(s, B):
    """`aire_hesite` : là où la tête fine hésite. `aire_a_couleur_egale` : avec les poids de l'apprentissage. `aire_relief` : les seules scènes qui ont relief et reflet, là où la tête hésite."""
    q = np.abs(B["cote"]) < HESITE
    l, r = np.where(B["meme"], -s, s), q & B["relief"]
    R = {"aire": aire_pesee(s, B["meme"]), "aire_hesite": aire_pesee(s[q], B["meme"][q]), "aire_a_couleur_egale": aire_pesee(s, B["meme"], priorite(B)), "aire_relief": aire_pesee(s[r], B["meme"][r]), "perte": np.logaddexp(0, l).mean()}
    return {k: round(float(v), 4) for k, v in R.items()}


def apprendre(a):
    a.modeles.mkdir(parents=True, exist_ok=True)
    X, T, biais = charger(a.jetons, "a", a.dev)
    Xc, Tc, _ = charger(a.jetons, "c", a.dev)
    t0 = time.time()
    B, Bc = banque(T, biais, a.graine_couples), banque(Tc, biais, 1)
    Bc["relief"] = (Xc[torch.from_numpy(Bc["ou"][:, 0, 0]).to(a.dev), OU["geo"].start + 3] > 0.5).cpu().numpy()
    print(f"{len(X)} emplacements, {len(B['meme'])} couples de {len(np.unique(T['scene']))} scènes, {np.mean(np.abs(B['cote']) < HESITE):.0%} où la tête fine hésite. Contrôle : {len(Bc['meme'])} couples. {time.time() - t0:.0f} s", flush=True)
    fichier = a.modeles / "controle.json"
    R = (json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}) | {"tete fine": bilan(Bc["cote"], Bc), "ecart de couleur": bilan(-Bc["ecart"], Bc)}
    print("contrôle, tête fine", R["tete fine"], "écart de couleur seul", R["ecart de couleur"], flush=True)
    C, Cc = (torch.from_numpy(t["couleur"]).to(a.dev) for t in (T, Tc))
    ou, ouc, w = torch.from_numpy(B["ou"]).to(a.dev), torch.from_numpy(Bc["ou"]).to(a.dev), torch.from_numpy(priorite(B)).to(a.dev)
    y, tait = torch.from_numpy(B["meme"]).to(a.dev).float(), torch.tensor(CACHES, device=a.dev)
    for bras in a.bras:
        temoin, graine, t0 = bras[0] == "t", int(bras[1:]), time.time()
        assert bras[0] in "ct", bras
        if bras in R and (a.modeles / f"{bras}.pt").exists():
            print(f"{bras} déjà fini", R[bras], flush=True)
            continue
        torch.manual_seed(graine)
        g, V, Vc = torch.Generator(a.dev).manual_seed(graine), *((C, Cc) if temoin else (X, Xc))
        m = Confronter(temoin).to(a.dev)
        m.regler_entree(V[torch.randint(len(V), (min(50_000, 4 * len(V)),), generator=g, device=a.dev)].float())
        opt, cumul = torch.optim.AdamW(m.parameters(), lr=a.taux, weight_decay=0.05), []
        for pas in range(1, a.pas + 1):
            for q in opt.param_groups:
                q["lr"] = a.taux * min(pas / 200, 0.5 * (1 + math.cos(math.pi * pas / a.pas)) + 0.01)
            m.train()
            k = torch.multinomial(w, a.lot, True, generator=g)
            tires = [torch.rand(a.lot, RESERVES, generator=g, device=a.dev).topk(n, 1).indices for n in (PLACES, PLACES, CONTEXTE)]
            lu = [V[ou[k, j].gather(1, t)].float() for j, t in enumerate(tires)]
            with torch.autocast("cuda", torch.bfloat16, enabled=a.dev.startswith("cuda")):
                s = m(*lu, torch.rand(a.lot, 3, generator=g, device=a.dev) < tait)
            perte = F.binary_cross_entropy_with_logits(s, y[k])
            opt.zero_grad(), perte.backward()
            torch.nn.utils.clip_grad_norm_(m.parameters(), 1.0)
            opt.step()
            cumul.append(perte.detach())
            tard = time.time() - t0 > 60 * a.minutes
            if pas % a.tous_les == 0 or pas == a.pas or tard:
                r = bilan(coter(m, Vc, ouc, 2).cpu().numpy(), Bc)
                print(f"{bras} {pas}/{a.pas} perte {float(torch.stack(cumul).mean()):.3f} contrôle {r} {time.time() - t0:.0f} s", flush=True)
                cumul = []
            if tard:
                print(f"{bras} : durée permise atteinte", flush=True)
                break
        s = coter(m, Vc, ouc).cpu().numpy()
        m.echelle.fill_(float(min(np.arange(0.1, 1.55, 0.05), key=lambda e: bilan(e * s, Bc)["perte"])))
        R[bras] = bilan(s * float(m.echelle), Bc) | {"echelle": round(float(m.echelle), 2), "secondes": round(time.time() - t0)}
        torch.save({"modele": m.state_dict(), "temoin": temoin, "graine": graine}, a.modeles / f"{bras}.pt")
        fichier.write_text(json.dumps(R, indent=1), encoding="utf-8")
        print(f"{bras} fini", R[bras], flush=True)


# ------------------------------------------------------------------------------------------------ lire un objet


def ouvrir(fichier, dev):
    e = torch.load(fichier, map_location="cpu", weights_only=True)
    m = Confronter(e["temoin"])
    m.load_state_dict(e["modele"])
    return m.eval().to(dev)


def tirer_groupe(i, vue, n, h):
    """`n` emplacements d'un groupe, répartis entre les vues."""
    p = 1 / np.bincount(vue[i])[vue[i]]
    return h.choice(i, n, len(i) < n, p=p / p.sum())


def lire_objet(M, J, modeles, seuil=SEUIL, surs=SURS, dev="cpu", tirages=4):
    """Ce que `labo.reunir --plus` attend, entre pièces, et le détail entre groupes. `M` : mesures de `labo.reunir`, `J` : jetons de l'objet. La cote ne parle qu'à moins de `DOUTE` du seuil, puis s'éteint sur une unité."""
    from labo.reunir import par_la_cote

    n = np.asarray(M["n"], float)
    g = par_la_cote(M["T"], n, -surs, M["bord"], CONTACT) if surs else np.arange(len(n))
    noms = np.unique(g[n > 0])
    u = ((g[:, None] == noms) & (n > 0)[:, None]).astype(float)
    N = u.T @ n
    S = u.T @ M["T"] @ u / (N[:, None] * N)
    chez = np.full(len(n), -1)
    chez[n > 0] = np.searchsorted(noms, g[n > 0])
    c, h = chez[J["piece"]], np.random.default_rng(0)
    G = [np.flatnonzero(c == k) for k in range(len(noms))]
    tous, Z = np.arange(len(c)), np.array([J["z"][i].astype(np.float32).mean(0) if len(i) else np.full(32, np.nan) for i in G])
    p9 = float(J["biais"]) - ((Z[:, None] - Z[None]) ** 2).sum(-1)
    poids = np.clip(DOUTE + 1 - np.abs(S - seuil), 0, 1)
    P = [(i, j) for i in range(len(noms)) for j in range(i + 1, len(noms)) if poids[i, j] > 0 and min(len(G[i]), len(G[j])) >= MINI]
    cote, sure = np.zeros_like(S), np.zeros_like(S)
    if P:
        ou = []
        for i, j in P:
            reste = tous[(c != i) & (c != j) & (c >= 0)]
            ou.append([tirer_groupe(G[i], J["vue"], RESERVES, h), tirer_groupe(G[j], J["vue"], RESERVES, h), h.choice(reste if len(reste) >= MINI else tous, RESERVES)])
        ou, s = torch.from_numpy(np.array(ou)).to(dev), 0
        for m in modeles:
            s = s + coter(m, torch.from_numpy(J["couleur"] if m.temoin else J["X"]).to(dev), ou, tirages).cpu().numpy() / len(modeles)
        i, j = np.array(P).T
        cote[i, j] = cote[j, i] = np.clip(s, *BORNES)
        sure[i, j] = sure[j, i] = poids[i, j]
    etaler = lambda X: X[chez][:, chez] * ((chez >= 0)[:, None] & (chez >= 0)) * (chez[:, None] != chez)
    return {"cote": etaler(cote), "sure": etaler(sure), "bornes": np.array(BORNES), "groupe": chez, "points": n, "somme_g": S, "cote_g": cote, "sure_g": sure, "p9_g": p9}


def lire(a):
    from labo.reunir import avec_trame
    from labo.trame import empreinte

    a.sortie.mkdir(parents=True, exist_ok=True)
    modeles = [ouvrir(f, a.dev) for f in a.modeles]
    for o in map(ouvert, a.objets):
        M = torch.load(a.mesures / f"{o}.pt", weights_only=False)
        with np.load(a.jetons / f"{o}.npz") as z:
            J = {k: z[k] for k in z.files}
        assert str(J["pieces"]) == empreinte(M["l"]), f"{o} : les jetons viennent d'autres pièces"
        t0, r = time.time(), lire_objet(avec_trame(M, a.trame, 1) if a.trame else M, J, modeles, a.seuil, a.surs, a.dev)
        np.savez(a.sortie / f"{o}.npz", **r, pieces=empreinte(M["l"]), seuil=a.seuil)
        q = np.triu(r["sure_g"], 1) > 0
        print(f"{o:16s} {len(r['p9_g']):3d} groupes, {int(q.sum()):4d} couples lus, cote médiane {np.median(r['cote_g'][q]) if q.any() else 0:+.2f}, {time.time() - t0:.0f} s", flush=True)


# ------------------------------------------------------------------------------------------------ juger, avant toute carte


def couples_juges(r, verite):
    """Couples de groupes douteux dont on connaît les matières : somme moins seuil, cote, cote de la tête fine, même matière, et un poids qui donne autant à chaque couple de matières. `verite` : {pièce: matière}."""
    K, v = len(r["somme_g"]), np.array([verite.get(str(k), 0) for k in range(len(r["groupe"]))])
    T = np.zeros((K, max(1, v.max() + 1)))
    ok = (r["groupe"] >= 0) & (v > 0)
    np.add.at(T, (r["groupe"][ok], v[ok]), r["points"][ok])
    e = np.where(T.max(1) >= 0.8 * np.maximum(T.sum(1), 1e-9), T.argmax(1), 0) * (T.sum(1) > 0)
    i, j = np.nonzero(np.triu((e[:, None] > 0) & (e > 0) & (np.abs(r["somme_g"] - r["seuil"]) < DOUTE) & (r["sure_g"] > 0), 1))
    a, b = np.minimum(e[i], e[j]), np.maximum(e[i], e[j])
    _, k, n = np.unique(a * 1000 + b, return_inverse=True, return_counts=True)
    return {"somme": r["somme_g"][i, j] - r["seuil"], "cote": r["cote_g"][i, j], "p9": r["p9_g"][i, j], "meme": a == b, "poids": 1 / n[k] if len(i) else np.zeros(0)}


def par_objet(D, f):
    """Aire de chaque objet qui oppose au moins trois couples de chaque sorte. `f` : la note d'un couple."""
    return {o: aire_pesee(f(d), d["meme"], d["poids"]) for o, d in D.items() if min(d["meme"].sum(), (~d["meme"]).sum()) >= 3}


def avec_l_avis(D, cle="cote"):
    """Aire de la somme plus un avis borné, au poids choisi sur les autres objets, et ces poids."""
    A = {w: par_objet(D, lambda d: d["somme"] + w * d[cle].clip(*BORNES)) for w in POIDS}
    choix = {o: max(POIDS, key=lambda w: (round(np.mean([x for p, x in A[w].items() if p != o]), 4), -w)) for o in A[0]}
    return {o: A[w][o] for o, w in choix.items()}, choix


def juger(a):
    """La cote gagne-t-elle quelque chose sur la somme, et sur la somme où la tête fine pèserait simplement plus lourd ? Parmi les couples où la somme hésite, tout avis qu'elle contient déjà paraît utile : ce second témoin dit combien."""
    W, R, h = json.loads(a.verites.read_text(encoding="utf-8")), {}, np.random.default_rng(0)
    for nom, dossier in a.avis:
        D = {}
        for f in sorted(Path(dossier).glob("*.npz")):
            if ouvert(f.stem) in W:
                with np.load(f) as z:
                    D[f.stem] = couples_juges({k: z[k] for k in z.files}, W[f.stem])
        base, seul, p9 = (par_objet(D, lambda d, c=c: d[c]) for c in ("somme", "cote", "p9"))
        assert len(base) > 2, "il faut au moins trois objets où les deux réponses se rencontrent"
        (plus, choix), (lourd, _) = avec_l_avis(D), avec_l_avis(D, "p9")
        w, tir = float(np.median(list(choix.values()))), h.integers(len(base), size=(5000, len(base)))
        ecarts = {n: np.array([plus[o] - x[o] for o in base]) for n, x in (("somme", base), ("somme et P9", lourd))}
        juste = lambda d, w: (d["somme"] + w * d["cote"] > 0) == d["meme"]
        repare, abime = (sum(float((d["poids"] * (juste(d, 0) == avant) * (juste(d, w) != avant)).sum()) for d in D.values()) for avant in (False, True))
        print(f"\n{nom}\n{'':16s}{'même':>6s}{'autre':>6s}{'somme':>8s}{'P9':>8s}{'avis':>8s}{'somme + P9':>12s}{'somme + avis':>14s}{'poids':>7s}")
        for o in base:
            print(f"{o:16s}{D[o]['meme'].sum():6d}{(~D[o]['meme']).sum():6d}{base[o]:8.3f}{p9[o]:8.3f}{seul[o]:8.3f}{lourd[o]:12.3f}{plus[o]:14.3f}{choix[o]:7g}")
        moyennes = {n: float(np.mean(list(x.values()))) for n, x in (("somme", base), ("p9", p9), ("avis", seul), ("somme_p9", lourd), ("somme_avis", plus))}
        R[nom] = moyennes | {"gains": {n: [float(e.mean()), *map(float, np.quantile(e[tir].mean(1), (0.025, 0.975)))] for n, e in ecarts.items()}, "poids": w, "reparees": repare, "abimees": abime, "objets": len(base), "par_objet": plus}
        print(f"{'moyenne':28s}{moyennes['somme']:8.3f}{moyennes['p9']:8.3f}{moyennes['avis']:8.3f}{moyennes['somme_p9']:12.3f}{moyennes['somme_avis']:14.3f}")
        for n, (g, bas, haut) in R[nom]["gains"].items():
            print(f"gain sur {n} : {g:+.3f} [{bas:+.3f}, {haut:+.3f}]")
        print(f"poids médian {w:g}, couples de matières réparés {repare:.2f}, abîmés {abime:.2f}", flush=True)
    if a.json:
        a.json.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")
    return R


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s, S = p.add_subparsers(dest="commande", required=True), Path.home() / "s"
    liste = lambda x: x.split(",")
    q = s.add_parser("extraire")
    q.add_argument("jetons", type=Path)
    q.add_argument("--liste", type=Path, default=S / "fine/P9.liste.json")
    q.add_argument("--reserve", type=Path, default=S / "fine/reserve10.json")
    q.add_argument("--controle", type=Path, nargs="+", default=[S / "scenes/crcS/liste.json", S / "fine/cs.liste.json"], help="lectures jamais apprises, ni ici ni par la tête")
    q.add_argument("--parts", default=LOTS)
    q.add_argument("--n", type=int, default=8000, help="lectures apprises")
    q.add_argument("--n_controle", type=int, default=400)
    q.add_argument("--places", type=int, default=256, help="emplacements par lecture")
    q.add_argument("--cote", type=int, default=768)
    q.add_argument("--couleur", type=float, default=0.3, help="part des scènes où des zones changent de couleur")
    q.add_argument("--decor", type=float, default=0.3, help="part des scènes qui reçoivent un décor franc, reflets gardés")
    q.add_argument("--go", type=float, default=5.5, help="taille permise")
    q.add_argument("--libre", type=float, default=4, help="Go à laisser sur le disque")
    q.add_argument("--minutes", type=float, default=38)
    q.add_argument("--bloc", type=int, default=200)
    q.add_argument("--graine", type=int, default=0)
    q.add_argument("--ouvriers", type=int, default=8)
    q.set_defaults(faire=extraire)
    r = s.add_parser("reels")
    r.add_argument("jetons", type=Path)
    r.add_argument("--photos", type=Path, default=S / "photos2")
    r.add_argument("--rasters", type=Path, default=S / "e102/refs")
    r.add_argument("--par", type=int, default=8, help="emplacements par pièce et par vue")
    r.add_argument("--vues", type=int, default=0, help="0 : toutes")
    r.add_argument("--cote", default="1024-1536")
    r.set_defaults(faire=reels)
    b = s.add_parser("apprendre")
    b.add_argument("jetons", type=Path)
    b.add_argument("modeles", type=Path)
    b.add_argument("--bras", type=liste, default=["c1", "t1", "c2"])
    b.add_argument("--pas", type=int, default=6000)
    b.add_argument("--lot", type=int, default=256)
    b.add_argument("--taux", type=float, default=5e-4)
    b.add_argument("--minutes", type=float, default=18, help="par bras")
    b.add_argument("--tous_les", type=int, default=500)
    b.add_argument("--graine_couples", type=int, default=0)
    b.set_defaults(faire=apprendre)
    l = s.add_parser("lire")
    l.add_argument("jetons", type=Path)
    l.add_argument("mesures", type=Path)
    l.add_argument("sortie", type=Path)
    l.add_argument("--modeles", type=Path, nargs="+", required=True)
    l.add_argument("--trame", type=Path, help="la trame de la chaîne (poids 1) : le doute se mesure sur la somme entière")
    l.add_argument("--seuil", type=float, default=SEUIL)
    l.add_argument("--surs", type=float, default=SURS, help="0 : entre pièces, sans former de groupes")
    l.set_defaults(faire=lire)
    j = s.add_parser("juger")
    j.add_argument("verites", type=Path)
    j.add_argument("--avis", type=lambda x: x.split("=", 1), nargs="+", required=True)
    j.add_argument("--json", type=Path)
    j.set_defaults(faire=juger)
    for x in (q, r):
        x.add_argument("--tete", type=Path, default=S / "fine/P9.pt")
    r.add_argument("--mesures", type=Path, required=True)
    for x in (r, l):
        x.add_argument("--objets", type=liste, required=True)
    for x in (q, r, b, l):
        x.add_argument("--dev", default="cuda")
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()

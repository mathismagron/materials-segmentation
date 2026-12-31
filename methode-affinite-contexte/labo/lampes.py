"""E112 : des photos sous une seule lampe, pour l'avis visuel. Le même code pour les vraies photos et pour les scènes simulées.

    python -m labo.lampes reel <rasters de labo.refs> <sortie> --lot jeu:tier:poses:objet[,objet] [--lampes 6] [--dev cuda]
        Par pose : `<raster>_base.png`, `<raster>_l0.png` à `_l5.png`, et `<raster>.npz` qui dit le cadre, comme `labo.visuel photo`.
    python -m labo.sim2.produire ... --lampes 6
        Par lecture : `<lot>/lampes/<n>_<ref>.npz` avec les mêmes images et la matière de chaque pixel.

L'image de base (quantile bas de la couleur sous toutes les lampes) efface la trame d'un tissu, les plis d'une mousse et tout ce qui brille. Sous une lampe, l'ombre des reliefs fins et les reflets
sont là. Chaque photo est divisée par l'éclairement calculé de sa lampe (distance, axe), pas par l'inclinaison : l'ombrage reste, comme sur une photo ordinaire. Toutes les images d'une vue
partagent la même exposition. Les lampes gardées sont éloignées les unes des autres, vues de l'objet : rien ne dépend de leur nombre ni de leur place (P8).
"""

import argparse
import json
import math
import os
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy import ndimage

from affinite_contexte.descripteurs import eclairement
from labo.visuel import COS_BIEN, GRIS, QUANTILE, cellules_du_raster, permettre

BLOC = 60_000
MIROIR, SOMBRE = 4.0, 1 / 7  # degrés entre la normale et le demi-vecteur où une lampe se voit dans la surface, et l'exposition d'une photo faite pour garder ce reflet entier (E209)
VUE_MIN = 0.55  # une lampe qui éclaire moins que cette part de la surface la mieux éclairée ne sert pas. À 0,15, la moitié de l'objet restait souvent dans le noir, où tout se ressemble


def choisir(directions, part, k, premiere=None):
    """`k` lampes éloignées les unes des autres. `directions` [L, 3] vues de l'objet, `part` [L] de surface éclairée. La première est la plus éclairante, sauf choix contraire."""
    d = directions / np.linalg.norm(directions, axis=1, keepdims=True)
    bonnes = np.flatnonzero(part > VUE_MIN * part.max())
    pris = [int(bonnes[part[bonnes].argmax()]) if premiere is None else int(bonnes[premiere % len(bonnes)])]
    while len(pris) < min(k, len(bonnes)):
        proche = (d[bonnes] @ d[pris].T).max(1)
        proche[np.isin(bonnes, pris)] = 2
        pris.append(int(bonnes[proche.argmin()]))
    return pris


def au_miroir(P, N, C, S, eclaire):
    """[pixels, lampes] : la lampe est à moins de `MIROIR` degrés de se refléter vers la caméra. `P`, `N` [n, 3], `C` [3], `S` [L, 3], `eclaire` [n, L]."""
    dire = lambda v: v / v.norm(dim=-1, keepdim=True).clamp_min(1e-9)
    H = dire(dire(C - P)[:, None] + dire(S[None] - P[:, None]))
    return ((H * N[:, None]).sum(-1) > math.cos(math.radians(MIROIR))) & eclaire


def decouvrir(vu, pris, k):
    """Les `k` lampes qui montrent le plus de surface encore jamais vue au miroir, hors de `pris`, la plus riche d'abord. `vu` [pixels, lampes] booléen."""
    reste, L = ~vu[:, pris].any(1) if len(pris) else torch.ones(len(vu), dtype=torch.bool, device=vu.device), []
    for _ in range(k):
        n = (vu & reste[:, None]).sum(0)
        n[[*pris, *L]] = -1
        j = int(n.argmax())
        if n[j] < 0:
            break
        L.append(j)
        reste &= ~vu[:, j]
    return L


def _srgb(x):
    x = x.clamp(0, 1)
    return torch.where(x <= 0.0031308, 12.92 * x, 1.055 * x.clamp_min(1e-9) ** (1 / 2.4) - 0.055)


def exposition(clartes):
    """Le gain qui met à 0,9 le quantile 0,97 de la base diffuse."""
    return 0.9 / float(clartes.quantile(0.97).clamp_min(1e-9))


@torch.no_grad()
def images(lot, k=6, premiere=None, brutes=False, vive=False, miroir=False):
    """Images [k + 1, H q, W q, 3] uint8 (la base d'abord), masque des pixels et lampes gardées, d'un `Lot` à une vue ou plus.

    `brutes` : rend à la place ce qu'il faut pour développer plus tard, à une exposition commune à tout l'objet (`developper`).
    `miroir` (E209) : deux lampes éloignées, puis la lampe qui montre le plus de surface au miroir, puis la suivante sept fois moins exposée, puis la première à cette exposition, puis une troisième lampe éloignée. Choisies par le maillage seul.
    Les têtes n'avaient presque jamais vu un reflet : 1 % du plastique brillant d'une radio avec quatre lampes éloignées, 63 % avec les trente.
    `vive` (E195) : l'exposition se règle sur la plus forte des trois couleurs et non sur leur moyenne. Un cuir rouge avait 94 % de pixels brûlés dans le rouge : il perdait son grain et son reflet."""
    touche = lot.Ng.abs().sum(1) > 0
    n, L = len(lot.px), len(lot.mu)
    base, rad = torch.zeros(n, 3, device=lot.P.device), torch.zeros(n, L, 3, device=lot.P.device)
    for a in range(0, n, BLOC):
        s = slice(a, a + BLOC)
        l, e = eclairement(lot.P[s], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
        cos = (l * lot.Ng[s][:, None]).sum(-1)
        r = math.pi * lot.Y[s] / e[..., None]
        rad[s] = r
        ok = lot.ok[s] & (cos >= COS_BIEN)
        ok = torch.where(ok.sum(1, keepdim=True) >= 3, ok, lot.ok[s])
        v = torch.where(ok[..., None], r / cos.clamp_min(0.02)[..., None], torch.inf).sort(1).values
        rang = (QUANTILE * (ok.sum(1) - 1).clamp_min(0)).round().long()
        b = v.gather(1, rang[:, None, None].expand(-1, 1, 3))[:, 0]
        base[s] = torch.where(torch.isfinite(b), b, 0.0)
    part = (lot.ok & touche[:, None]).float().mean(0).cpu().numpy()
    centre = lot.P[touche].mean(0)
    pris = choisir((lot.Lp[0] - centre).cpu().numpy().astype(np.float64), part, k, premiere)
    gain = [1.0] * len(pris)
    if miroir:
        vu = torch.zeros(n, L, dtype=torch.bool, device=lot.P.device)
        for a in range(0, n, BLOC):
            s = slice(a, a + BLOC)
            vu[s] = au_miroir(lot.P[s], lot.Ng[s], lot.C[0], lot.Lp[0], (rad[s].sum(-1) > 0) & touche[s][:, None])
        loin, pres = pris[:2], decouvrir(vu, pris[:2], 2)
        pris, gain = [*loin, *pres, *pres[:1], *pris[2:3]], [*[1.0] * len(loin), 1.0, *[SOMBRE] * len(pres), *[1.0] * len(pris[2:3])][: len(loin) + len(pres) + len(pres[:1]) + len(pris[2:3])]
    x = torch.cat([base[:, None], rad[:, pris] * rad.new_tensor(gain)[:, None]], 1).clamp_min(0)  # [n, k + 1, 3]
    brut = {"x": x, "clarte": base[touche].amax(-1) if vive else base[touche].mean(-1), "px": lot.px, "forme": (lot.H * lot.q, lot.W * lot.q), "sur": touche & (base.sum(1) > 0)}
    if brutes:
        t = brut["clarte"]
        return {**{c: v.cpu() if torch.is_tensor(v) else v for c, v in brut.items()}, "x": x.half().cpu(), "clarte": t[torch.randperm(len(t), device=t.device)[:200_000]].cpu()}, pris
    return *developper(brut, exposition(brut["clarte"]) if touche.sum() < 16_000_000 else 1.0), pris


def developper(brut, expo):
    """(images [k + 1, H, W, 3] uint8, masque [H, W]) d'une vue, multipliée par `expo`."""
    x, px, (H, W) = brut["x"].float(), brut["px"], brut["forme"]
    octets = (255 * _srgb(x * expo)).round().to(torch.uint8)
    toile = torch.full((x.shape[1], H * W, 3), round(255 * GRIS), dtype=torch.uint8, device=x.device)
    toile[:, px] = octets.transpose(0, 1)
    masque = torch.zeros(H * W, dtype=torch.bool, device=x.device)
    masque[px] = True
    connu = torch.zeros_like(masque)
    connu[px[brut["sur"]]] = True
    toile, masque, connu = toile.view(-1, H, W, 3).cpu().numpy(), masque.view(H, W).cpu().numpy(), connu.view(H, W).cpu().numpy()
    if (masque & ~connu).any() and connu.any():  # pixels de l'objet hors du maillage ou jamais éclairés : le plus proche qui l'est
        i = ndimage.distance_transform_edt(~connu, return_distances=False, return_indices=True)
        trou = masque & ~connu
        toile[:, trou] = toile[:, i[0][trou], i[1][trou]]
    return toile, masque


def matieres_des_pixels(lot, e):
    """Matière de chaque pixel [H q, W q] (0 dehors ou sans vérité) : la sienne si la scène la donne, sinon celle de sa cellule."""
    if hasattr(lot, "e_px"):
        plein = torch.zeros(lot.H * lot.q * lot.W * lot.q, dtype=torch.uint8, device=e.device)
        plein[lot.px] = (lot.e_px + 1).to(torch.uint8)
        return plein.view(lot.H * lot.q, lot.W * lot.q).cpu().numpy()
    g = torch.zeros(lot.H * lot.W, dtype=torch.int64, device=e.device)
    g[lot.grille] = e.long() + 1  # -1 sans vérité, 0 la première matière
    g = g.view(lot.H, lot.W).repeat_interleave(lot.q, 0).repeat_interleave(lot.q, 1)
    plein = torch.zeros_like(g).view(-1)
    plein[lot.px] = g.view(-1)[lot.px]
    return plein.view(g.shape).to(torch.uint8).cpu().numpy()


def reel(a):
    from affinite_contexte.descripteurs import depuis_cache
    from affinite_contexte.extraction import extraire
    from affinite_contexte.garde import GARDE_VERITE
    from affinite_contexte.lecture import charger_scene

    jeu, tier, poses, objets = a.lot.split(":")
    a.sortie.mkdir(parents=True, exist_ok=True)
    with GARDE_VERITE:
        for objet in objets.split(","):
            permettre(objet, a.preuve_finale)
            scene = charger_scene(jeu, objet, tier)
            toutes, gardees = list(scene.poses), []

            def lire(c):  # avec `JETONS`, les photos ne montrent que les lampes proches de la caméra, comme les canaux (E232)
                from labo.jetons import proches

                angle, lot = float(os.environ.get("JETONS", 0)), depuis_cache(c, None, a.dev)
                return proches(lot, angle) if angle else lot

            def ecrire(nom, d, toile, masque, pris, expo=None):
                for n, im in zip(["base", *(f"l{j}" for j in range(len(pris)))], toile):
                    Image.fromarray(im).save(a.sortie / f"{nom}_{n}.png")
                np.savez_compressed(a.sortie / f"{nom}.npz", masque=masque, ref=int(d["ref"]), lampes=np.array(pris), **({} if expo is None else {"expo": np.float32(expo)}), **{x: np.asarray(d["place"][x]) for x in ("forme", "origine", "cellules")})
                print(nom, masque.shape, "lampes", pris, *([] if expo is None else [f"exposition {expo:.3g}"]), flush=True)

            for pose in (int(p) for p in poses.split(",")):
                nom = f"{objet}_{tier}_p{pose:02d}_v8__0"
                if (a.sortie / f"{nom}.npz").exists():
                    continue
                d = torch.load(a.rasters / f"{nom}.pt", weights_only=False)
                cellules_du_raster(d)
                scene.poses = toutes
                c = extraire(scene, int(d["ref"]), 1)
                assert all(np.array_equal(c[x], d["place"][x]) for x in ("forme", "origine", "cellules")), f"{nom} : cadre différent"
                d = {"ref": d["ref"], "place": d["place"]}
                if a.commune:
                    gardees.append((nom, d, *images(lire(c), a.lampes, brutes=True, vive=a.vive, miroir=a.miroir)))
                else:
                    ecrire(nom, d, *images(lire(c), a.lampes, vive=a.vive, miroir=a.miroir))
            if gardees:  # E161 : une seule exposition par objet. Un même point garde sa clarté d'une vue à l'autre
                expo = exposition(torch.cat([b["clarte"][:20_000] for _, _, b, _ in gardees]))
                for nom, d, b, pris in gardees:
                    ecrire(nom, d, *developper(b, expo), pris, expo)
    assert GARDE_VERITE.verite_open_count == 0


def simulee(lot, e, chemin, k, graine, miroir=False):
    """Une lecture simulée, au format du jeu d'entraînement de `labo.tete_lampes` : images JPEG dans un seul fichier, matière par pixel."""
    import io

    toile, masque, pris = images(lot, k, premiere=graine, miroir=miroir)
    m = matieres_des_pixels(lot, e)
    y, x = np.nonzero(masque)
    s = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
    paquet = {}
    for j, im in enumerate(toile):
        t = io.BytesIO()
        Image.fromarray(im[s]).save(t, "JPEG", quality=95, subsampling=0)
        paquet[f"i{j}"] = np.frombuffer(t.getvalue(), np.uint8)
    np.savez_compressed(chemin.with_suffix(".tmp.npz"), m=m[s], pas=np.float32(lot.pas), lampes=np.array(pris), **paquet)
    chemin.with_suffix(".tmp.npz").replace(chemin)


def lister(lots, sortie):
    """`liste.json` d'un ou plusieurs lots : chaque lecture, son nombre de matières d'au moins 1 % et 100 pixels."""
    L = []
    for lot in lots:
        r = lot / "recettes.jsonl"  # les métaux d'une scène : leur teinte fait partie de la matière, on ne les recolorie jamais
        metal = {x["n"]: [i for i, m in enumerate(x["mats"], 1) if m.get("sorte") == "metal"] for x in map(json.loads, r.read_text(encoding="utf-8").splitlines()) if "mats" in x} if r.exists() else {}
        for f in sorted((lot / "lampes").glob("*.npz")):
            if f.name.endswith(".tmp.npz"):
                continue
            with np.load(f) as z:
                n = np.bincount(z["m"].ravel())[1:]
            L.append({"id": f.stem, "fichier": str(f), "matieres": int((n >= max(100, 0.01 * n.sum())).sum()), "pixels": int(n.sum()), "metaux": metal.get(int(f.stem.split("_")[0]), [])})
    sortie.write_text(json.dumps(L), encoding="utf-8")
    print(len(L), "lectures,", sum(x["matieres"] > 1 for x in L), "à plusieurs matières")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    r = s.add_parser("reel")
    r.add_argument("rasters", type=Path)
    r.add_argument("sortie", type=Path)
    r.add_argument("--lot", required=True)
    r.add_argument("--lampes", type=int, default=6)
    r.add_argument("--dev", default="cuda")
    r.add_argument("--preuve_finale", action="store_true")
    r.add_argument("--vive", action="store_true", help="exposition réglée sur la plus forte des trois couleurs : une couleur vive n'est plus brûlée (E195)")
    r.add_argument("--miroir", action="store_true", help="deux lampes éloignées et deux au miroir, dont une photo sombre (E209)")
    r.add_argument("--commune", action="store_true", help="une seule exposition pour toutes les poses de l'objet, au lieu d'une par vue (E161)")
    r.set_defaults(faire=reel)
    l = s.add_parser("lister")
    l.add_argument("sortie", type=Path)
    l.add_argument("lots", type=Path, nargs="+")
    l.set_defaults(faire=lambda a: lister(a.lots, a.sortie))
    a = p.parse_args()
    a.faire(a)

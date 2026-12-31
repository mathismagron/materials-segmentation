"""De vraies photos à l'entraînement d'un réseau à cadres, sans aucune annotation (E235).

Nos scènes simulées n'ont ni vraie fourrure, ni vraie corde, ni maillage reconstruit sous de vraies lampes tout autour. Deux faits sont sûrs sans étiquette (`labo.montages_reels`) : un objet trié à l'oeil
n'a qu'une matière, sur toutes ses faces et sous toutes ses lampes, et deux objets de familles éloignées en ont deux.

    python -m labo.reels_lampes preparer <mesures de labo.refs, JETONS=60> <photos de labo.lampes reel> <lot> [--avis P9=<avis>]
        Écrit `<lot>/rasters/<numéro>_<pose>.pt`, avec 0 sur la zone sûre et -1 ailleurs, et `<lot>/yeux/<...>.npz`.

`Reels` les tire pendant l'apprentissage : un objet sous plusieurs poses, ou un morceau d'un second objet collé dans la vue du premier, cellule par cellule, avec ses mesures, son relief et ses lampes.
"""

import argparse
import json
import random
import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

PREMIER = 88000  # numéros à part, sous ceux du contrôle


def zone_des_cellules(d, base, objet, up, centre):
    """[Nc] booléen : cellules sûres d'une vue, d'après la photo sans reflet et les règles écrites de l'objet."""
    from affinite_contexte.modele import I_NORMALE
    from labo.montages_reels import OBJETS, zone_sure
    from labo.tete_fine import LINEAIRE

    m, q = d["masque"].numpy() > 0, d["q"]
    nz = np.zeros(m.shape, np.float32)
    nz[m] = d["x"][I_NORMALE + 2].float().abs().numpy()
    H, W = d["masque_px"].shape  # la grille du raster est complétée à un multiple de quatre cellules, pas la photo
    base = np.pad(base, ((0, H - base.shape[0]), (0, W - base.shape[1]), (0, 0)), constant_values=128)
    grand = lambda x: np.repeat(np.repeat(x, q, 0), q, 1)
    z = zone_sure(objet, LINEAIRE.numpy()[base], grand(nz), np.full(base.shape[:2], 99), (d["masque_px"].numpy() > 0))
    h, w = m.shape
    part = z[:h * q, :w * q].reshape(h, q, w, q).mean((1, 3))[m]
    ok = part > 0.6
    if t := OBJETS[objet].tige:
        v = d["P"].float().numpy() - centre
        haut = v @ up
        rayon = np.linalg.norm(v - haut[:, None] * up, axis=1)
        ok &= ~((haut > t[0]) & (haut < t[1] + 20) & (rayon < t[2]))
    return ok


def preparer(a):
    from PIL import Image

    from affinite_contexte.lecture import racine
    from labo.montages_reels import permis, verticale
    from labo.reel.openillum import centre_objet

    (a.lot / "rasters").mkdir(parents=True, exist_ok=True)
    (a.lot / "yeux").mkdir(exist_ok=True)
    (a.lot / "yeux/yeux.txt").write_text(str(a.avis))
    noms = permis(sorted({f.name.split("_d8_")[0] for f in a.mesures.glob("*_d8_p*_v8__0.pt")}))
    for k, objet in enumerate(noms):
        dossier = racine() / "openillum_libre" / objet
        poses = json.loads((dossier / "objet.json").read_text())["poses"]
        cams = {p["nom"]: tuple(np.array(p[c], float) for c in "KRC") for p in poses}
        masques = {p["nom"]: np.asarray(Image.open(dossier / p["masque"])) > 0 for p in poses}
        up, centre = verticale(cams), centre_objet(cams, masques)[0]
        parts = []
        for f in sorted(a.mesures.glob(f"{objet}_d8_p*_v8__0.pt")):
            d = torch.load(f, weights_only=False)
            base = np.asarray(Image.open(a.photos / f"{f.stem}_base.png").convert("RGB"))
            ok = zone_des_cellules(d, base, objet, up, centre)
            parts.append(ok.mean())
            if ok.sum() < 400:
                continue
            nom = f"{PREMIER + k}_{int(f.stem.split('_p')[-1].split('_')[0])}"
            d = {c: v for c, v in d.items() if c != "place"} | {"e": torch.from_numpy(np.where(ok, 0, -1).astype(np.int8)), "famille": "reel", "source": objet, "K": 1}
            torch.save(d, a.lot / "rasters" / f"{nom}.pt")
            if a.avis:
                shutil.copyfile(a.avis / f"{f.stem}.npz", a.lot / "yeux" / f"{nom}.npz")
        print(objet, len(parts), "vues, part sûre", round(float(np.mean(parts)), 2), flush=True)


def coller(a, b, alea, g):
    """Des morceaux du cadre `b` posés dans le cadre `a`, cellule par cellule, bord ondulé. Étiquette 1 pour `b`. Même taille de cellule en pixels exigée."""
    from labo.multi import recentrer, remplir

    H, W = (max(x.r.masque.shape[i] for x in (a, b)) for i in (0, 1))
    a, b = remplir(a, H, W), remplir(b, H, W)
    bruit = F.interpolate(torch.randn(1, 1, 2 + alea.randint(1, 4), 2 + alea.randint(1, 4), generator=g, device=a.e.device), (H, W), mode="bicubic")[0, 0]
    ou = (b.e >= 0) & (a.r.masque > 0) & (bruit > alea.uniform(-0.3, 0.5))
    if min(int(ou.sum()), int(((a.e >= 0) & ~ou).sum())) < 300:
        return None
    q = a.r.q
    px = ou.repeat_interleave(q, 0).repeat_interleave(q, 1)
    r = replace(a.r, x=torch.where(ou, b.r.x, a.r.x), relief=torch.where(px, b.r.relief, a.r.relief), masque_px=torch.where(px, b.r.masque_px, a.r.masque_px))
    m = r.masque > 0
    x = r.x.clone()
    x[:, m] = recentrer(x[:, m].T).T
    mele = lambda u, v: None if u is None or v is None else torch.where(ou, v, u)
    return replace(a, r=replace(r, x=x), geo=mele(a.geo, b.geo), e=torch.where(ou, 1, a.e), plus=mele(a.plus, b.plus), face=mele(a.face, b.face), jet=mele(a.jet, b.jet))


class Reels:
    """Source d'exemples de `labo.apprendre`, à côté des scènes simulées."""

    compte = None

    def __init__(self, lot, alea, faces, graine=0):
        self.lot, self.alea, self.faces = Path(lot), alea, faces
        self.vues = {}
        for f in sorted((self.lot / "rasters").glob("*_*.pt")):
            self.vues.setdefault(f.stem.split("_")[0], []).append(f)
        assert self.vues, f"{lot} : aucune vraie photo"
        self.source = {}
        self.g = None

    def lire(self, fs, dev):
        from labo import yeux
        from labo.apprendre import cadres_de, entier

        ds = yeux.charger(fs, self.lot / "yeux", self.alea.getrandbits(32)) if self.faces else [torch.load(f, weights_only=False) for f in fs]
        self.source[fs[0].stem.split("_")[0]] = ds[0]["source"]
        return [entier(c, self.alea) for c in cadres_de(ds, dev)]

    def tirer(self, dev):
        from labo.montages_reels import douteux

        self.g = self.g or torch.Generator(dev).manual_seed(self.alea.getrandbits(31))
        n, m = self.alea.sample(list(self.vues), 2)
        if self.alea.random() < 0.4:  # un objet, sous plusieurs poses : une seule matière partout
            return self.lire(self.alea.sample(self.vues[n], min(3, len(self.vues[n]))), dev)
        poses = sorted({f.stem.split("_")[1] for f in self.vues[n]} & {f.stem.split("_")[1] for f in self.vues[m]})
        if not poses:
            return self.lire(self.alea.sample(self.vues[n], 1), dev)
        s = []
        for p in self.alea.sample(poses, min(2, len(poses))):  # la même caméra et les mêmes lampes des deux côtés
            a, b = (self.lire([self.lot / "rasters" / f"{x}_{p}.pt"], dev)[0] for x in (n, m))
            if douteux(self.source[n], self.source[m]):
                s.append(a)
            elif a.r.q == b.r.q and (c := coller(a, b, self.alea, self.g)) is not None:
                s.append(c)
            else:
                s += [a, replace(b, e=torch.where(b.e == 0, 1, b.e))]
        return s


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    c = s.add_parser("preparer")
    c.add_argument("mesures", type=Path)
    c.add_argument("photos", type=Path)
    c.add_argument("lot", type=Path)
    c.add_argument("--avis", type=Path)
    preparer(p.parse_args())

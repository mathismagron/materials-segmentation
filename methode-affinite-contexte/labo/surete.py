"""E219 : ce que la tête longue n'a pas vu. Une petite branche rend un doute par pixel, sans rien changer à la tête.

    python -m labo.surete apprendre <sortie.pt> --tete P9.pt --simulees liste.json --photos <dms> --dumas <dumas> --parts "x7:10,rcS:3" [--pas 1500]     # la tête et DINOv3 restent figés
    python -m labo.surete decrire <photos de labo.lampes> <sortie> --doute <sortie.pt> --tete P9.pt [--objets a,b]                                        # un doute par cellule
    python -m labo.surete pieces <pièces de labo.pieces3d> <doutes> <sortie> --objets a,b [--ailleurs sneakers=<pièces>]                                   # un doute par pièce

Nos têtes disent « même matière » avec assurance entre deux pièces lisses de la même couleur, même quand aucune de leurs photos ne montre de reflet (la façade de `d09_radio`). Une personne dirait « je ne sais pas ».
La cote devient `biais - distance² - doute(i) - doute(j)`, avec un doute positif, appris par la même perte que la tête. Là où rien ne distingue une matière de sa voisine, le doute monte et le « oui » retombe vers zéro. Une distance reste une
distance : ce que la tête sait séparer, elle le sépare toujours. La branche lit les couches cachées de la tête (seize, huit et quatre pixels), donc la trame, le relief, les reflets et leur absence.
"""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from labo import tete_fine as T


class Doute(nn.Module):
    """Un nombre positif par place de la grille de la tête (un pixel sur deux), presque nul au départ."""

    def __init__(self, entrees=576, d=64):
        super().__init__()
        self.lire = nn.Sequential(nn.GroupNorm(1, entrees), nn.Conv2d(entrees, d, 1), nn.GELU(), nn.Conv2d(d, d, 3, 1, 1), nn.GELU(), nn.Conv2d(d, 1, 1))
        nn.init.zeros_(self.lire[-1].weight), nn.init.constant_(self.lire[-1].bias, -2.0)

    def forward(self, couches):
        taille = couches[-1].shape[-2:]
        x = torch.cat([F.interpolate(c.float().nan_to_num().clamp(-50, 50), taille, mode="bilinear", align_corners=False) for c in couches], 1)
        return F.interpolate(F.softplus(self.lire(x)), scale_factor=4 // T.PAS, mode="bilinear", align_corners=False)[0, 0]


class AvecDoute(nn.Module):
    """La tête figée, et la branche posée sur ses couches cachées. `forward` rend le doute seul, une couche, là où la tête rendrait sa description : `labo.tete_fine.lire_cellules` le lit donc tel quel."""

    def __init__(self, tete, doute):
        super().__init__()
        self.tete, self.doute, self.vues = tete.requires_grad_(False), doute, {}
        for k in ("m16", "m8", "m4"):
            getattr(tete, k).register_forward_hook(lambda _, __, s, k=k: self.vues.__setitem__(k, s.detach()))

    relief = property(lambda self: self.tete.relief)
    biais = property(lambda self: self.tete.biais)

    def deux(self, *entrees):
        """(description, doute) d'une vue."""
        with torch.no_grad():
            z = self.tete(*entrees)
        with torch.autocast(z.device.type, enabled=False):
            return z, self.doute([self.vues[k] for k in ("m16", "m8", "m4")])

    def forward(self, *entrees):
        return self.deux(*entrees)[1][None]


def charger(chemin, tete, dev):
    t, modele = T.charger_etat(tete, dev)
    d = Doute()
    if chemin:
        d.load_state_dict(torch.load(chemin, map_location="cpu", weights_only=True)["doute"])
    return AvecDoute(t, d.to(dev)), modele


def apprendre(a):
    torch.manual_seed(a.graine)
    rng, g = np.random.default_rng(a.graine), torch.Generator(a.dev).manual_seed(a.graine)
    m, modele = charger(None, a.tete, a.dev)
    lots, reserve = {}, set(json.loads(a.sans_reserve.read_text(encoding="utf-8"))) if a.sans_reserve else set()
    for x in json.loads(a.simulees.read_text(encoding="utf-8")):
        if x["pixels"] >= 15_000 and x["matieres"] > 1 and x["fichier"] not in reserve:
            lots.setdefault(x["fichier"].split("/")[-3], []).append(x | {"soeurs": []})
    noms, poids = zip(*((n, float(p)) for n, p in (y.split(":") for y in a.parts.split(","))))
    assert set(noms) <= set(lots), (noms, list(lots))
    tire = rng.choice(len(noms), a.pas * a.lot, p=np.array(poids) / sum(poids))
    ordre = [("simulee", lots[noms[k]][int(rng.integers(len(lots[noms[k]])))], (a.graine, 9, i)) for i, k in enumerate(tire)]
    charger_ = torch.utils.data.DataLoader(T.Octets(ordre, a.images, 0.0, m.relief), batch_size=a.lot, num_workers=a.ouvriers, collate_fn=list, prefetch_factor=4 if a.ouvriers else None)
    opt = torch.optim.AdamW(m.doute.parameters(), lr=a.taux, weight_decay=0.01)
    moyenne, cumul, t0 = {k: v.detach().clone() for k, v in m.doute.state_dict().items()}, {}, time.time()
    for etape, lot in enumerate(charger_, 1):
        for gr in opt.param_groups:
            gr["lr"] = a.taux * min(etape / 100, 0.5 * (1 + math.cos(math.pi * etape / a.pas)))
        L = []
        for k, (vue,) in enumerate(lot):
            toiles, base, e, q, classes, relief = T.transformer(vue, a.cote // 16 * 16, a.dev, a.couleur)
            with torch.no_grad(), torch.autocast("cuda", torch.bfloat16, enabled=a.dev.startswith("cuda")):
                couches = T.descripteurs(modele, toiles, a.dev)
            with torch.autocast("cuda", torch.bfloat16, enabled=a.dev.startswith("cuda")):
                z, h = m.deux(couches, toiles, base, *relief)
            etat = g.get_state()
            r = T.pertes([(z, e, q)], classes, m.biais, True, g, doutes=[h])
            if r is None or not torch.isfinite(r[0]):
                print("sans perte" if r is None else "perte non finie", etape, ordre[(etape - 1) * a.lot + k][1]["id"], float(h.max()), flush=True)
                g.set_state(etat)
                continue
            L.append(r[0])
            g.set_state(etat)
            nom = ordre[(etape - 1) * a.lot + k][1]["fichier"].split("/")[-3]
            with torch.no_grad():
                sans = T.pertes([(z, e, q)], classes, m.biais, True, g, doutes=[torch.zeros_like(h)])[0]
            for c, v in (("avec", r[0]), ("sans", sans), ("doute", h[e > 0].mean())):
                cumul.setdefault(f"{'x7' if nom == 'x7' else 'autres'}_{c}", []).append(float(v))
        if L:
            opt.zero_grad()
            torch.stack(L).mean().backward()
            if not torch.isfinite(torch.nn.utils.clip_grad_norm_(m.doute.parameters(), 1.0)):
                print("gradient non fini", etape, flush=True)
                continue
            opt.step()
            with torch.no_grad():
                for k, v in m.doute.state_dict().items():
                    moyenne[k].lerp_(v, 1 - min(0.995, etape / (etape + 10)))
        if etape % 100 == 0 or etape == a.pas:
            print(json.dumps({"etape": etape, "secondes": round(time.time() - t0), **{k: round(float(np.mean(v)), 4) for k, v in sorted(cumul.items())}}), flush=True)
            cumul = {}
            a.sortie.parent.mkdir(parents=True, exist_ok=True)
            torch.save({"doute": {k: v.cpu() for k, v in moyenne.items()}, "tete": str(a.tete), "etape": etape}, a.sortie)


@torch.no_grad()
def decrire(a):
    m, modele = charger(a.doute, a.tete, a.dev)
    m.eval(), a.sortie.mkdir(parents=True, exist_ok=True)
    for f in sorted(a.photos.glob("*__*.npz")):
        objet = T.nom_objet(f.stem)[0]
        if (a.sortie / f.name).exists() or a.objets and objet not in a.objets:
            continue
        T.permettre(objet, False)
        with np.load(f) as z:
            masque, forme, cellules = z["masque"], z["forme"], z["cellules"].astype(np.int64)
        d = torch.load(a.rasters / f.name.replace(".npz", ".pt"), weights_only=False)
        assert np.array_equal(np.asarray(d["place"]["cellules"]), cellules), f.name
        r, mm = T.relief_plein(d), T.pas_mm(d["P"].float().numpy(), cellules, forme) / int(forme[2])
        h = T.lire_cellules(modele, m, *T.choisir_images(f, a.lampes), masque, forme, cellules, a.cote, a.dev, 4, None, r, mm)
        np.savez(a.sortie / f.name, doute=h[:, 0].cpu().numpy().astype(np.float32))
    print("lu", a.sortie, flush=True)


def par_piece(pieces, lus, objet):
    """Doute moyen de chaque pièce, sur toutes les vues, et l'empreinte de ces pièces."""
    from labo.trame import empreinte

    with np.load(pieces / objet / "3d" / f"{objet}_surface.npz") as z:
        l = z["matiere"].astype(np.int64)
    s, n = np.zeros(l.max() + 1), np.zeros(l.max() + 1)
    for f in sorted((pieces / objet / "3d").glob(f"{objet}_*_v8.npz")):
        if not (g := lus / f"{f.stem}__0.npz").exists():
            continue
        with np.load(f) as z, np.load(g) as y:
            e, h = z["e"].astype(int)[np.argsort(z["cellules"])], y["doute"]
        np.add.at(s, e, h), np.add.at(n, e, 1)
    return s / np.maximum(n, 1), n, empreinte(l)


def pieces(a):
    a.sortie.mkdir(parents=True, exist_ok=True)
    ailleurs = dict(x.split("=", 1) for x in a.ailleurs)
    for o in a.objets:
        h, n, p = par_piece(Path(ailleurs.get(o, a.pieces)), a.lectures, o)
        np.savez(a.sortie / f"{o}.npz", doute=h, cellules=n, pieces=p)
        print(f"{o:16s} doute médian {np.median(h[n > 0]):.2f}, de {np.quantile(h[n > 0], 0.05):.2f} à {np.quantile(h[n > 0], 0.95):.2f}", flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    b = s.add_parser("apprendre")
    b.add_argument("sortie", type=Path)
    b.add_argument("--tete", type=Path, required=True)
    b.add_argument("--simulees", type=Path, required=True)
    b.add_argument("--parts", required=True)
    b.add_argument("--sans_reserve", type=Path)
    b.add_argument("--graine", type=int, default=1)
    b.add_argument("--pas", type=int, default=1500)
    b.add_argument("--lot", type=int, default=4)
    b.add_argument("--images", type=int, default=5)
    b.add_argument("--cote", type=int, default=768)
    b.add_argument("--taux", type=float, default=1e-3)
    b.add_argument("--couleur", type=float, default=0.15)
    b.add_argument("--ouvriers", type=int, default=6)
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=apprendre)
    b = s.add_parser("decrire")
    b.add_argument("photos", type=Path)
    b.add_argument("sortie", type=Path)
    b.add_argument("--tete", type=Path, required=True)
    b.add_argument("--doute", type=Path, required=True)
    b.add_argument("--rasters", type=Path, default=Path.home() / "s/e102/refs")
    b.add_argument("--objets", type=lambda x: x.split(","))
    b.add_argument("--lampes", default="base+4")
    b.add_argument("--cote", default="1024-1536")
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=decrire)
    b = s.add_parser("pieces")
    b.add_argument("pieces", type=Path)
    b.add_argument("lectures", type=Path)
    b.add_argument("sortie", type=Path)
    b.add_argument("--objets", type=lambda x: x.split(","), required=True)
    b.add_argument("--ailleurs", nargs="*", default=[])
    b.set_defaults(faire=pieces)
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()

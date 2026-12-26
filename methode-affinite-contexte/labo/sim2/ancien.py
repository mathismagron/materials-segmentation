"""L'ancien simulateur (`affinite_contexte/simulateur.py`), au commit de départ d'E076, sur une scène jumelle rendue par Blender : mêmes pixels, mêmes cellules, mêmes caméras,
mêmes LED, mêmes matières, prise de vue parfaite. Seules les mesures `Y` et `Ya` diffèrent."""

import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import torch

from affinite_contexte.descripteurs import normer
from affinite_contexte.maillages import FormeMaille
from affinite_contexte.simulateur import Relief, finir_decor, habiller


class FormeJumelle(FormeMaille):
    """Le maillage exact d'une scène, à sa place. La « pièce » d'un point est le numéro de sa face."""

    def __init__(self, v, f, n, taille):
        from affinite_contexte.lecture import Rayons

        self.taille, self.sommets, self.faces_, self.n_sommets = taille, v.astype(np.float32), f.astype(np.int32), n.astype(np.float32)
        self.rayons, self.pieces, self.rayon = Rayons(self.sommets, self.faces_, fils=4), [("maille",)], 1.55 * taille

    def tracer(self, o, d, tmax, *_):
        o, d, tmax = (x.cpu() for x in (o, d, tmax))
        cache = self.rayons.occulte(o.numpy(), d.numpy(), tmax.numpy())
        return torch.where(torch.as_tensor(cache), 0.0, torch.inf)

    def piece(self, p, contact):
        return contact


def rejouer(dossier, cache, lot, dev="cpu", secondaires=24):
    """`cache`, `lot` : l'extraction du rendu de Blender. Rend le même lot avec les mesures de l'ancien simulateur."""
    d = json.loads((dossier / "scene.json").read_text())
    with np.load(dossier / "geo.npz") as z:
        geo = {k: z[k] for k in ("v", "f", "n", "e", "rho", "f0", "r1", "r2")}
    d["centre"] = (d["cote"] / 2 - 0.5,) * 2
    return rejouer_de(d, geo, torch.load(dossier / "ancien.pt", weights_only=False), cache, lot, dev, secondaires)


def rejouer_de(d, geo, garde, cache, lot, dev="cpu", secondaires=24):
    """Le même calcul, la scène étant déjà en mémoire. Réflectance donnée par coin de face [3F] ou par face [F]."""
    lot = lot.vers("cpu")
    forme = FormeJumelle(geo["v"], geo["f"], geo["n"], d["taille"])
    face = torch.as_tensor(cache["face_px"], dtype=torch.long)
    touche = face >= 0
    face = face.clamp_min(0)
    N = forme.normales(lot.P, face)
    N = torch.where((N * lot.Ng).sum(-1, keepdim=True) < 0, -N, N)
    N[~touche] = torch.tensor([0.0, 0, 1.0])
    f0c, (oy, ox) = d["focale"], cache["origine"]
    cx, cy = d["centre"]

    def projeter(p):
        c = (p - lot.C[0]) @ lot.axes
        return tuple(((f0c * c[:, k] / c[:, 2].clamp_min(1) + a + 0.5 - o) / lot.q).floor().long() for k, o, a in ((0, ox, cx), (1, oy, cy)))

    s = d["support"]
    decor = finir_decor(forme, replace(lot, Ng=N), face, lot.Ng, torch.Generator().manual_seed(1), 0, s["z"] if s else -1e9, secondaires, projeter,
                        5 * lot.q * lot.pas, s["rayon"] if s else 0.0)
    attr = {k: torch.as_tensor(geo[k].astype(np.float32)).reshape(len(geo["f"]), -1, 3 if k in ("rho", "f0") else 1) for k in ("rho", "f0", "r1", "r2")}
    e, V_, F_ = torch.as_tensor(geo["e"].astype(np.int64)), torch.as_tensor(geo["v"]), torch.as_tensor(geo["f"].astype(np.int64))
    mats = garde["mats"]
    colonnes = {k: torch.tensor([m[k] for m in mats], dtype=torch.float32) for k in ("w2", "sigma", "sheen", "vernis", "aniso", "enveloppe", "fond")}

    def matiere(X, i):
        i, X = i.cpu(), X.cpu()
        a, b, c = V_[F_[i]].unbind(1)
        aire = lambda u, v: torch.linalg.cross(u - X, v - X).norm(dim=-1)
        w = torch.stack([aire(b, c), aire(c, a), aire(a, b)], 1)
        w = w / w.sum(1, keepdim=True).clamp_min(1e-12)
        lire = lambda k: (attr[k][i] * w[..., None]).sum(1) if attr[k].shape[1] == 3 else attr[k][i][:, 0]
        mat = {k: v[e[i]].to(dev) for k, v in colonnes.items()}
        mat["alpha"], mat["alpha2"] = (lire(k)[:, 0].to(dev) ** 2 for k in ("r1", "r2"))
        return e[i].to(dev), mat, lire("rho").to(dev), lire("f0").to(dev)

    reliefs = []
    for r in garde["reliefs"]:
        if r is not None:
            q = Relief.__new__(Relief)
            q.genre, q.p, q.fibres, q.a, q.k, q.phi, q.R = r.genre, r.p, r.fibres, r.a, r.k.to(dev), r.phi.to(dev), r.R.to(dev)
            r = q
        reliefs.append(r)
    h = SimpleNamespace(mats=mats, propre=True, matiere=matiere, peindre=lambda X, i, zones, depart: e[i.cpu()].to(dev), peints=None, reliefs=reliefs, defauts=[], trait=None,
                        metal=torch.tensor([m["metal"] for m in mats], device=dev), direction=garde["direction"].to(dev), alea2=__import__("random").Random(0))
    for c in ("piece", "lum", "vis", "cases", "hit_g", "P_g", "N_g", "piece_g", "lum_g", "cel_g", "sol_g", "Ng_donnee"):
        setattr(decor, c, getattr(decor, c).to(dev))
    decor.lot = decor.lot.vers(dev)
    # Le support est ajouté à la hauteur et au rayon vrais. Son albédo est celui du rendu
    neuf, _, _ = habiller(decor, 1, h=h, albedo_sol=s["albedo"] if s else 0.0)
    lot = lot.vers(dev)
    k = lambda x: x.clamp_min(0)
    return replace(lot, Y=k(neuf.Y) * touche.to(dev)[:, None, None], Ya=k(neuf.Ya) * lot.oka[..., None])

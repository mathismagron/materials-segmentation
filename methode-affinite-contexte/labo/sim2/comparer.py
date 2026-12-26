"""Compare deux moteurs sur les scènes jumelles, avec les mesures que lit le réseau.

python -m labo.sim2.comparer extraire <jumelles> <sortie> [--part i/n] [--versions blender,bis,ancien]
python -m labo.sim2.comparer echelle <sortie>                       écrit l'échelle de chaque canal et la distance entre deux matières, sur les scènes de réglage seules
python -m labo.sim2.comparer mesurer <sortie> <version>... [--lot reglage|controle] [--contre blender]

Tout est lu aux mêmes pixels et aux mêmes cellules : seules les mesures par LED changent d'un moteur à l'autre. `blender` : 4 096 échantillons. `bis` : 1 024 échantillons et une autre
graine, soit la chaîne d'E047. L'écart de `bis` est donc le bruit de la chaîne actuelle, et le plancher de toute comparaison.

Écart d'une scène : distance quadratique moyenne entre les canaux des mêmes cellules, chaque canal étant ramené à son écart-type, divisée par la distance entre deux matières à séparer
(médiane, sur les paires de matières d'une même scène, de la distance entre leurs canaux moyens). `biais` : le même écart une fois les canaux moyennés par blocs de 8 x 8 cellules
d'une même matière, ce qui retire le bruit et garde l'erreur du moteur.
"""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.descripteurs import depuis_cache, descripteurs
from affinite_contexte.extraction import extraire
from affinite_contexte.modele import rasteriser
from labo.sim2.jumelles import CONTROLE, FAMILLES, REGLAGE
from labo.trace.extraire import charger, compacter

REFS = (0, 3)


def garder(sortie, version, cas, lot, c, e):
    """Descripteurs et raster d'une lecture, au format de `labo.gpu --vues_de`."""
    x, relief, _ = descripteurs(lot)
    d = sortie / version
    d.mkdir(parents=True, exist_ok=True)
    torch.save({"x": x.half().cpu(), "relief": relief.half().cpu(), "cellule": lot.cellule.int().cpu(), "grille": lot.grille.int().cpu(), "W": lot.W, "e": e}, d / f"{cas}.canaux")
    r = rasteriser(lot)
    carte = torch.full(r.masque.shape, -1, dtype=torch.long)
    g = lot.grille.cpu()
    carte[g // lot.W, g % lot.W] = torch.arange(len(g))
    o = carte[r.masque.cpu() > 0]
    torch.save({**compacter(r), "P": lot.P[lot.rep].cpu()[o].half(), "N": lot.Ng[lot.rep].cpu()[o].half(), "ref": 0, "vues": 8, "e": e[o].to(torch.int8),
                "place": {"forme": c["forme"], "origine": c["origine"], "cellules": c["cellules"]}}, d / f"{cas}__0.pt")


def tracer_lot(dossier, c, lot, ref, version):
    """Le nouveau moteur aux pixels et cellules de l'extraction de Blender. `version` : « neuf », « neuf<échantillons> », ou « prod » : les réglages exacts de la production, sans l'écrêtage de Blender."""
    from labo.sim2 import traceur as T

    d = json.loads((dossier / "scene.json").read_text())
    with np.load(dossier / "geo.npz") as z:
        sc = T.Scene(d, {k: z[k] for k in z.files})
    prod = version == "prod"
    spp = 64 if prod else int(version[4:] or 64)
    suivre = T.tracer_net if prod else T.tracer  # la production triple les échantillons sur le métal et les translucides
    vues, (y0, x0), n = [int(k) for k in c["vues"]], c["origine"], d["cote"]
    R, C = np.array(d["R"])[vues], np.array(d["C"])[vues]
    surgpu = lambda x: torch.as_tensor(x, dtype=torch.float32, device="cuda")
    camera = dict(R=surgpu(R) if prod else R, C=surgpu(C) if prod else C, focale=d["focale"], centre=(n / 2 - 0.5,) * 2, led_p=lot.Lp, led_a=lot.La, mu=lot.mu, I0=lot.I0, ecretage=None if prod else 30.0)
    pix = np.stack([c["px"][:, 1] + x0, c["px"][:, 0] + y0], 1).astype(np.float32)
    Y, _ = suivre(sc, pixels=surgpu(pix) if prod else pix, vue=torch.zeros(len(pix), dtype=torch.long), spp=spp, **camera)
    vu = lot.Ya.abs().sum((2, 3)) > 0
    i, v = torch.nonzero(vu, as_tuple=True)
    x = torch.einsum("nj,njk->nk", lot.P[lot.rep[i]] - lot.C[v + 1], torch.as_tensor(R, dtype=torch.float32, device="cuda")[v + 1])
    uv = d["focale"] * x[:, :2] / x[:, 2:] + n / 2 - 0.5
    Ya = torch.zeros_like(lot.Ya)
    Ya[i, v] = suivre(sc, pixels=uv, vue=v + 1, spp=48 if prod else spp, graine=1, bilineaire=True, bloc=lot.q, **camera)[0]
    return replace(lot, Y=Y, Ya=Ya)


def cas_de(n, ref):
    return f"j{n:02d}_d8_p{ref:02d}_v8"


@torch.no_grad()
def extraire_scene(dossier, sortie, versions, dev="cuda"):
    from labo.sim2.ancien import rejouer

    n = int(dossier.name)
    s = charger(dossier, dev, ideal=True)
    bis = charger(dossier, dev, ideal=True, prefixe="bis") if "bis" in versions else None
    if bis:
        bis.masques, bis.exclues = s.masques, s.exclues
    for ref in REFS:
        cas = cas_de(n, ref)
        if all((sortie / v / f"{cas}__0.pt").exists() for v in versions):
            continue
        c = extraire(s, ref, 8)
        lot = depuis_cache(c, None, dev)
        face = torch.as_tensor(c["face"], dtype=torch.long)
        e = torch.where(face < 0, -1, torch.as_tensor(s.etiquettes.astype(np.int64))[face.clamp_min(0)])
        (sortie / "lots").mkdir(parents=True, exist_ok=True)
        torch.save(c, sortie / "lots" / f"{cas}.cache", pickle_protocol=4)
        for v in versions:
            if v == "blender":
                l = lot
            elif v == "bis":
                c2 = extraire(bis, ref, 8)
                l2 = depuis_cache(c2, None, dev)
                l = replace(lot, Y=l2.Y, Ya=l2.Ya)
            elif v == "ancien":
                l = rejouer(dossier, c, lot, dev)
            else:
                l = tracer_lot(dossier, c, lot, ref, v)
            if v not in ("blender", "bis"):
                torch.save({"Y": l.Y.half().cpu(), "Ya": l.Ya.half().cpu()}, sortie / "lots" / f"{cas}.{v}")
            garder(sortie, v, cas, l, c, e)
        print(cas, len(lot.grille), "cellules", flush=True)


def lire(sortie, version, cas):
    d = torch.load(sortie / version / f"{cas}.canaux", weights_only=False)
    n = len(d["grille"])
    nb = torch.bincount(d["cellule"].long(), minlength=n).clamp_min(1)
    rel = torch.zeros(n, d["relief"].shape[1]).index_add_(0, d["cellule"].long(), d["relief"].float()) / nb[:, None]
    return torch.cat([d["x"].float(), rel], 1), d["e"].long(), d["grille"].long(), d["W"]


def echelle(sortie):
    """Écart-type robuste de chaque canal, et distance entre deux matières, sur Blender et les seules scènes de réglage."""
    X, paires = [], []
    lus = [lire(sortie, "blender", cas_de(n, r)) for n in REGLAGE for r in REFS]
    for x, e, *_ in lus:
        X.append(x[:: max(1, len(x) // 3000)])
    X = torch.cat(X)
    s = (X.quantile(0.84, 0) - X.quantile(0.16, 0)) / 2
    s = torch.maximum(s, 0.25 * X.std(0)).clamp_min(1e-3)
    for x, e, *_ in lus:
        m = [x[e == k].mean(0) / s for k in e.unique() if k >= 0 and (e == k).sum() >= 150]
        paires += [float((a - b).norm() / len(s) ** 0.5) for i, a in enumerate(m) for b in m[:i]]
    d = {"echelle": s.tolist(), "separation": float(np.median(paires)), "paires": len(paires)}
    (sortie / "echelle.json").write_text(json.dumps(d))
    print("canaux", len(s), "paires de matières", len(paires), "distance médiane", round(d["separation"], 4), "quartiles", np.quantile(paires, [0.1, 0.25, 0.75]).round(3))


def ecarts(sortie, version, contre, cas, ech):
    s, sep = torch.tensor(ech["echelle"]), ech["separation"]
    (a, e, g, W), (b, *_) = lire(sortie, contre, cas), lire(sortie, version, cas)
    m = e >= 0
    d = ((b - a) / s)[m].clamp(-10, 10)
    bloc = ((g // W // 8) * 10_000 + g % W // 8)[m] * 64 + e[m]
    _, i = bloc.unique(return_inverse=True)
    nb = torch.bincount(i).float()
    moy = torch.zeros(len(nb), d.shape[1]).index_add_(0, i, d) / nb[:, None]
    garde = nb >= 12
    biais = float((moy[garde] ** 2 * nb[garde, None]).sum() / (nb[garde].sum() * d.shape[1])) ** 0.5
    return float((d**2).mean()) ** 0.5 / sep, biais / sep, (moy[garde] ** 2 * nb[garde, None]).sum(0) / nb[garde].sum()


def mesurer(sortie, versions, lot, contre="blender", taire=False):
    ech = json.loads((sortie / "echelle.json").read_text())
    noms = REGLAGE if lot == "reglage" else CONTROLE if lot == "controle" else range(len(FAMILLES))
    T = {}
    for v in versions:
        R = {n: np.mean([ecarts(sortie, v, contre, cas_de(n, r), ech)[:2] for r in REFS], 0) for n in noms}
        T[v] = R
        if not taire:
            print(f"{v:10s} écart {np.mean([r[0] for r in R.values()]):.3f}  biais {np.mean([r[1] for r in R.values()]):.3f} | "
                  + " ".join(f"{f[:6]} {np.mean([R[n][0] for n in noms if FAMILLES[n] == f]):.2f}/{np.mean([R[n][1] for n in noms if FAMILLES[n] == f]):.2f}"
                             for f in dict.fromkeys(FAMILLES)))
    return T


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["extraire", "echelle", "mesurer"])
    p.add_argument("chemins", nargs="+")
    p.add_argument("--versions", default="blender,bis,ancien")
    p.add_argument("--part", default="0/1")
    p.add_argument("--lot", default="reglage")
    p.add_argument("--contre", default="blender")
    p.add_argument("--detail", action="store_true")
    a = p.parse_args()
    if a.action == "extraire":
        torch.set_num_threads(2)
        i, k = map(int, a.part.split("/"))
        for d in sorted(Path(a.chemins[0]).glob("0*"))[i::k]:
            extraire_scene(d, Path(a.chemins[1]), a.versions.split(","))
    elif a.action == "echelle":
        echelle(Path(a.chemins[0]))
    else:
        T = mesurer(Path(a.chemins[0]), a.chemins[1:], a.lot, a.contre)
        if a.detail:
            for n in next(iter(T.values())):
                print(n, FAMILLES[n], " ".join(f"{v} {T[v][n][0]:.3f}/{T[v][n][1]:.3f}" for v in T))

"""E262 : nos matières face aux vraies, sans objet ni forme. Une plaque de chaque matière de nos lois, vue et éclairée comme les 84 matières photographiées d'UBO2014, puis les mêmes nombres des deux côtés.

    python -m labo.jumeaux.plaques vraies <dossier .btf> <sortie.json>
    python -m labo.jumeaux.plaques nos <sortie.json> [--n 40] [--mesuree]            n plaques par sorte
    python -m labo.jumeaux.plaques comparer <vraies.json> <nos.json> [<nos2.json>]

Signature d'une matière, à 0,27 mm par pixel, vues de face, à 30 et à 45 degrés :
- `e0` à `e6` : ce qui dépasse la couleur de base, par tranche d'angle au miroir (0 à 5 degrés, 10, 15, 20, 30, 40, 60). Une brillance, sans la couleur
- `plat` : lumière rasante (55 à 65 degrés) rapportée à la lumière de face. 1 : mat parfait
- `relief` : contraste de l'ombrage entre deux lampes opposées, `motif` : contraste qui reste quand on moyenne les lampes, donc de la couleur
- `grain` : contraste du reflet près du miroir
"""

import argparse
import json
import math
import random
from pathlib import Path

import numpy as np
import torch

DEV = "cuda" if torch.cuda.is_available() else "cpu"
BORNES = (0, 5, 10, 15, 20, 30, 40, 60)
VUES = (0, 30, 45)
PIXEL, COTE = 0.27, 64
CLES = [f"e{i}" for i in range(len(BORNES) - 1)] + ["plat", "relief", "motif", "grain"]


def signature(I, V, L):
    """`I` [v, l, 3, n] : pi BRDF moyennée par pixel, `V` [v, 3], `L` [l, 3] directions unitaires, z la normale."""
    M = I.mean(-1)  # [v, l, 3]
    rho = torch.quantile(M, 0.3, dim=1, keepdim=True)
    exces = (M - rho).mean(-1)
    H = torch.nn.functional.normalize(V[:, None] + L[None], dim=-1)
    th = torch.rad2deg(torch.acos(H[..., 2].clamp(-1, 1)))
    s = {"rho": rho[0, 0].tolist()}
    for i in range(len(BORNES) - 1):
        m = (th >= BORNES[i]) & (th < BORNES[i + 1])
        s[f"e{i}"] = float(exces[m].mean()) if m.any() else None
    tl = torch.rad2deg(torch.acos(L[:, 2].clamp(-1, 1)))
    loin = th[0] > 12
    s["plat"] = float((M[0, (tl > 53) & loin].mean(0) / M[0, (tl < 40) & loin].mean(0)).mean())
    R = I[0].mean(1)  # [l, n] : vue de face, moyenne des couleurs
    R = R / R.mean(-1, keepdim=True)
    ph = torch.atan2(L[:, 1], L[:, 0])
    c = []
    for i in torch.nonzero((tl > 38) & (tl < 62))[:, 0].tolist():
        e = (torch.remainder(ph - ph[i], 2 * math.pi) - math.pi).abs() + 0.02 * (tl - tl[i]).abs()
        j = int(e.argmin())
        if float(e[j]) < 0.25 and j > i:
            c.append(((R[i] - R[j]) / 2).std())
    s["relief"] = float(torch.stack(c).median()) if c else None
    s["motif"] = float(R[loin].mean(0).std())
    k = int(th[1].argmin())  # à 30 degrés, la lampe la plus proche du miroir
    z = I[1, k].mean(0)
    s["grain"] = float((z / z.mean()).std())
    return s


def vraies(a):
    from labo.sim2.mesurees import lire, valeurs

    T = {}
    for f in sorted(a.btf.glob("*.btf")):
        m = lire(f, DEV)
        d = torch.as_tensor(m.directions, dtype=torch.float32, device=DEV)
        th = torch.rad2deg(torch.acos(d[:, 2].clamp(-1, 1)))
        iv = [int((th - x).abs().argmin()) for x in VUES]
        L = torch.nonzero(th < 66)[:, 0]
        q = max(1, round(PIXEL / (m.cote_mm / m.largeur)))
        n = min(COTE, (m.largeur - 40) // q)
        y, x = torch.meshgrid(torch.arange(20, 20 + n * q, device=DEV), torch.arange(20, 20 + n * q, device=DEV), indexing="ij")
        t = (y * m.largeur + x).reshape(-1)
        I = []
        for v in iv:
            r = torch.cat([valeurs(m, z, d[v].expand(len(z), 3))[:, L] for z in t.split(4000)]) * math.pi / d[L, 2][None, :, None]
            I.append(torch.nn.functional.avg_pool2d(r.permute(1, 2, 0).reshape(-1, 1, n * q, n * q), q).view(len(L), 3, n * n))
        T[f.stem] = {"classe": f.stem[:-2], **signature(torch.stack(I), d[iv], d[L])}
        print(f.stem, {k: None if v is None else np.round(v, 3).tolist() for k, v in T[f.stem].items() if k != "classe"}, flush=True)
    a.sortie.write_text(json.dumps(T))


def scene_plaque(m, rho, ampA=1.0, rebond=0.0):
    """Une plaque de 60 mm, de matière `m` (fiche de `matieres.substance`), sans support."""
    from labo.sim2 import traceur as T
    from labo.sim2.banque import Fiches

    g = np.linspace(-30, 30, 3)
    v = np.array([[x, y, 0] for y in g for x in g], np.float32)
    f = np.array([[r * 3 + c + i for i in t] for r in range(2) for c in range(2) for t in ((0, 1, 4), (0, 4, 3))], np.int64)
    k = 3 * len(f)
    plein = lambda x, *d: np.broadcast_to(np.asarray(x, np.float32), (k, *d)).copy()
    geo = {"v": v, "f": f, "n": np.tile(np.array([[0, 0, 1.0]], np.float32), (len(v), 1)), "e": np.zeros(len(f), np.uint8), "rho": plein(rho, 3), "f0": plein(m["f0"], 3), "r1": plein(m["r"]), "r2": plein(min(1.0, m["r"] * m["ratio2"])),
           "m": plein(0), "uv": v[f].reshape(-1, 3)[:, :2].copy()}
    d = {c: float(m[c]) for c in ("metal", "w2", "sigma", "sheen", "sheen_r", "vernis", "vernis_r", "fond")} | {"aniso": 0.0, "creux": 0.0, "sss_mm": m["sss_mm"], "ampA": ampA, "rebond": rebond}
    if m["A"]:
        d |= {"tuileA": tuple(m["A"]), "coteA": Fiches.lire(tuple(m["A"]), "cote")}
    return T.Scene({"mats": [d], "support": None, "cible": [0, 0, 0]}, geo)


def direction(t, p):
    return np.array([math.sin(t) * math.cos(p), math.sin(t) * math.sin(p), math.cos(t)])


LAMPES = np.stack([direction(math.radians(t), 2 * math.pi * k / n + 0.13 * n) for t, n in ((0, 1), (12, 6), (24, 12), (36, 16), (48, 22), (58, 26), (65, 26)) for k in range(n)])


def photographier(sc, spp=48):
    """[v, l, 3, n] : pi BRDF, par des lampes et des caméras lointaines."""
    from labo.sim2 import traceur as T

    loin, I = 20_000.0, []
    Vd = np.stack([direction(math.radians(t), 0.4) for t in VUES])
    for d in Vd:
        z = -d
        x = np.cross([0, 1.0, 0], z)
        x /= np.linalg.norm(x)
        R = np.stack([x, np.cross(z, x), z], 1)
        k = (np.arange(COTE) - COTE / 2 + 0.5) * PIXEL
        P = np.stack([np.tile(k, COTE), np.repeat(k, COTE), np.zeros(COTE * COTE)], 1)
        c = (P - loin * d) @ R
        foc = loin / PIXEL
        pix = torch.as_tensor(c[:, :2] / c[:, 2:] * foc, dtype=torch.float32, device=DEV)
        n = len(LAMPES)
        r = T.tracer(sc, R[None], (loin * d)[None], foc, (0.0, 0.0), (loin * LAMPES)[None], -LAMPES[None], np.zeros(n), np.full(n, loin**2), pix, torch.zeros(len(pix), dtype=torch.long, device=DEV), spp=spp, graine=3)[0]
        I.append((math.pi * r / torch.as_tensor(LAMPES[:, 2], dtype=torch.float32, device=DEV)[None, :, None]).permute(1, 2, 0))
    return torch.stack(I), torch.as_tensor(Vd, dtype=torch.float32, device=DEV), torch.as_tensor(LAMPES, dtype=torch.float32, device=DEV)


# sorte de nos lois -> classe d'UBO2014 à laquelle elle se compare
PAREILLES = {"tissu": "fabric", "satin": "fabric", "tissu_duveteux": "felt", "cuir_lisse": "leather", "cuir_graine": "leather", "daim": "leather", "bois_brut": "wood", "bois_cire": "wood", "pierre_brute": "stone", "pierre_polie": "stone",
             "papier": "wallpaper"}


def nos(a):
    from labo.sim2 import matieres as M
    from labo.sim2.mesuree_loi import caler

    T, V = {}, json.loads(a.couleurs.read_text()) if a.couleurs else {}
    for sorte, classe in PAREILLES.items():
        alea = random.Random(f"plaques {sorte}")
        rhos = [x["rho"] for x in V.values() if x["classe"] == classe] or [[0.5, 0.5, 0.5]]  # les couleurs des vraies, pour ne comparer que la matière
        for i in range(a.n):
            m, rho = M.substance(alea, sorte, PIXEL), np.clip(alea.choice(rhos), 0.01, 0.95)
            x = caler({"mats": [{"metal": 0.0, "substance": m["sur"], "sorte": sorte, "nom": sorte, "r_ref": m["r"], **({"tuileA": m["A"]} if m["A"] else {})}]}, i)["mats"][0] if a.mesuree else {}
            if y := x.get("reflet_mesure"):
                m = {**m, **y, "f0": [y["f0"]] * 3}
            T[f"{sorte}{i:03d}"] = {"classe": classe, "sorte": sorte, **signature(*photographier(scene_plaque(m, rho, x.get("ampA", 1.0), x.get("rebond", 0.0))))}
        print(sorte, flush=True)
    a.sortie.write_text(json.dumps(T))


def comparer(a):
    R = json.loads(a.vraies.read_text())
    Q = lambda x: " ".join(f"{z:6.2f}" for z in np.quantile(x, [0.1, 0.5, 0.9]))
    for c in sorted({x["classe"] for x in R.values()}):
        print(f"== {c}")
        for k in CLES:
            l = f"   {k:7s} vraies {Q([x[k] for x in R.values() if x['classe'] == c and x[k] is not None])}"
            for f in a.nos:
                N = [x[k] for x in json.loads(f.read_text()).values() if x["classe"] == c and x[k] is not None]
                l += f" | {f.stem} {Q(N)}" if N else ""
            print(l)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("vraies")
    q.add_argument("btf", type=Path), q.add_argument("sortie", type=Path), q.set_defaults(faire=vraies)
    q = s.add_parser("nos")
    q.add_argument("sortie", type=Path), q.add_argument("--n", type=int, default=40), q.add_argument("--mesuree", action="store_true"), q.add_argument("--couleurs", type=Path), q.set_defaults(faire=nos)
    q = s.add_parser("comparer")
    q.add_argument("vraies", type=Path), q.add_argument("nos", type=Path, nargs="+"), q.set_defaults(faire=comparer)
    a = p.parse_args()
    a.faire(a)

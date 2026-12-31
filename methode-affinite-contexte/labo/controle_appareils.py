"""Ce qu'un réseau à cadres dit des mêmes scènes neuves sous leurs deux appareils (E231, E232).

    python -m labo.controle_appareils <lot de labo.sim2.produire --appareils 2> --poids a.pt [b.pt ...] [--faces <yeux>] [--n 60] [--json f.json]

Pour chaque lecture : l'erreur d'aire (0,5 : hasard, 0 : parfait) entre couples de cellules, chaque couple de matières comptant autant, la cote moyenne dans une matière et entre deux, et la part des couples du mauvais côté de zéro.
`_<pose>` sous 100 : l'appareil d'origine. À partir de 100 : le second. Les scènes doivent être neuves pour le réseau (graines 90000 et plus).
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from labo import yeux
from labo.sim2.stockage import lire_lecture


def juger(z, biais, e, g, n=1500):
    """(aire, cote dedans, cote entre, part fausse) d'une lecture, ou rien s'il n'y a qu'une matière. `z` [N, D], `e` [N]."""
    ok = torch.nonzero(e >= 0)[:, 0]
    k, c = torch.unique(e[ok], return_counts=True)
    k = k[c >= 40]
    if len(k) < 1:
        return None
    i = torch.cat([(j := torch.nonzero(e == m)[:, 0])[torch.randint(len(j), (max(60, n // len(k)),), generator=g, device=e.device)] for m in k])
    s = biais - torch.cdist(z[i], z[i]).pow(2)
    m, haut = e[i], torch.triu(torch.ones(len(i), len(i), dtype=torch.bool, device=e.device), 1) & (i[:, None] != i[None])  # jamais une cellule avec elle-même
    meme = (m[:, None] == m[None])
    dedans, entre = s[haut & meme], s[haut & ~meme]
    if not len(entre):
        return dict(aire=None, dedans=float(dedans.clamp(-8, 8).mean()), entre=None, faux=float((dedans < 0).float().mean()))
    a, b = (x[torch.randint(len(x), (20_000,), generator=g, device=x.device)] for x in (dedans, entre))
    return dict(aire=float(((a > b).float() + 0.5 * (a == b)).mean()), dedans=float(a.clamp(-8, 8).mean()), entre=float(b.clamp(-8, 8).mean()), faux=float(((a < 0).float().mean() + (b > 0).float().mean()) / 2))


@torch.no_grad()
def principal(a):
    from labo.apprendre import cadres_de
    from labo.exporter_z import vecteurs
    from labo.multi import depuis

    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    fichiers = sorted((a.lot / "rasters").glob("9*_*.pt"))
    cle = lambda f: (f.stem.split("_")[0], int(f.stem.split("_")[1]) % 100)
    deux = [cle(f) for f in fichiers]
    fichiers = [f for f in fichiers if deux.count(cle(f)) == 2]  # une lecture sans sa jumelle ne compare rien
    scenes = sorted({f.stem.split("_")[0] for f in fichiers})[: a.n]
    fichiers = [f for f in fichiers if f.stem.split("_")[0] in scenes]
    R = {}
    for p in [*a.poids, *(["avis"] if a.avis else [])]:
        res = depuis(p, dev).eval() if p != "avis" else None
        L = []
        for f in fichiers:
            if res is None:  # la description d'une tête, seule
                d = lire_lecture(f)
                with np.load(a.avis / f"{f.stem}.npz") as t:
                    z, biais = torch.from_numpy(t["tete"].astype(np.float32)).to(dev), float(t["biais"])
                v = juger(z, biais, d["e"].to(dev).long(), torch.Generator(dev).manual_seed(0))
                if v:
                    L.append(v | {"cas": f.stem, "second": int(f.stem.split("_")[1]) >= 100, "chaussure": str(d.get("famille", "")).startswith("chaussure"), "appareil": d.get("appareil", "")})
                continue
            lit = a.faces if res.config.get("face") else None
            d = yeux.charger([f], lit)[0] if lit else lire_lecture(f)
            c = cadres_de([d], dev, 20)
            if not getattr(res, "plus", None):
                c[0].plus = None
            if "jet" in a.sans:
                c[0].jet = None
            if "face" in a.sans and c[0].face is not None:
                c[0].face = torch.zeros_like(c[0].face)  # comme une lecture sans avis, vue une fois sur quatre à l'apprentissage
            z, biais = vecteurs(res, c, a.essais)
            v = juger(z, biais, c[0].e[c[0].r.masque > 0], torch.Generator(dev).manual_seed(0))
            if v:
                L.append(v | {"cas": f.stem, "second": int(f.stem.split("_")[1]) >= 100, "chaussure": str(d.get("famille", "")).startswith("chaussure"), "appareil": d.get("appareil", "")})
        R[p] = L
        print(p)
        lots = [("chaussures", lambda x: x["chaussure"]), ("autres", lambda x: not x["chaussure"])]
        for nom, dedans in lots:
            for second in (False, True):
                x = [v for v in L if dedans(v) and v["second"] == second and v["aire"] is not None]
                if x:
                    m = {k: np.mean([v[k] for v in x]) for k in ("aire", "dedans", "entre", "faux")}
                    print(f"  {nom:11s} {'second appareil' if second else 'premier        '} {len(x):4d}  aire {m['aire']:.3f}  dedans {m['dedans']:+.2f}  entre {m['entre']:+.2f}  faux {m['faux']:.3f}  pire aire {min(v['aire'] for v in x):.2f}")
        for genre in sorted({v["appareil"] for v in L if v["second"]}):
            x = [v["aire"] for v in L if v["appareil"] == genre and v["aire"] is not None]
            print(f"    {genre:11s} {len(x):4d}  aire {np.mean(x):.3f}" if x else genre)
    if a.json:
        a.json.write_text(json.dumps(R))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("lot", type=Path)
    p.add_argument("--poids", nargs="*", default=[])
    p.add_argument("--avis", type=Path, help="juge aussi ces avis visuels seuls")
    p.add_argument("--faces", type=Path)
    p.add_argument("--sans", type=lambda x: x.split(","), default=[], help="jet, face : lit sans cette porte, pour savoir ce qu'elle apporte")
    p.add_argument("--n", type=int, default=60)
    p.add_argument("--essais", type=int, default=2)
    p.add_argument("--json", type=Path)
    principal(p.parse_args())

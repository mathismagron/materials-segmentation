"""Figures du bilan : python -m labo.sim2.figures jumelles|reel|cartes|separer <sortie> [--scenes 0,12] [--cmp ~/s/cmp] [--reel ~/s/reel]"""

import argparse
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

from labo.sim2.comparer import cas_de
from labo.sim2.jumelles import FAMILLES
from labo.sim2.planche import TEINTES
from labo.sim2.voir import tons

FOND, ENCRE = (250, 249, 246), (30, 32, 36)


def police(t):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, t)
        except OSError:
            pass
    return ImageFont.load_default(t)


def poser(px, valeurs, H, W):
    t = np.zeros((H, W, 3), np.float32)
    t[px[:, 0], px[:, 1]] = valeurs
    return t


def tableau(lignes, titres, chemin, cote=250, marge=8, gauche=120):
    """`lignes` : [(étiquette, [images])]. Fond clair, titres au-dessus."""
    n = len(titres)
    L = Image.new("RGB", (gauche + n * (cote + marge), 40 + sum(cote + marge for _ in lignes)), FOND)
    d, f, g = ImageDraw.Draw(L), police(16), police(14)
    for j, t in enumerate(titres):
        d.text((gauche + j * (cote + marge) + 4, 12), t, fill=ENCRE, font=f)
    for i, (nom, ims) in enumerate(lignes):
        y = 40 + i * (cote + marge)
        for k, l in enumerate(nom.split("\n")):
            d.text((6, y + 8 + 19 * k), l, fill=ENCRE, font=g)
        for j, im in enumerate(ims):
            if im is None:
                continue
            v = Image.fromarray(im)
            v.thumbnail((cote, cote), Image.LANCZOS)
            c = Image.new("RGB", (cote, cote), (0, 0, 0))
            c.paste(v, ((cote - v.width) // 2, (cote - v.height) // 2))
            L.paste(c, (gauche + j * (cote + marge), y))
    L.save(chemin, quality=90)


def jumelles(a):
    lignes = []
    for n in a.scenes:
        cas = cas_de(n, a.ref)
        c = torch.load(a.cmp / "lots" / f"{cas}.cache", weights_only=False)
        h, w, q = (int(x) for x in c["forme"])
        from affinite_contexte.calibration import echelle_rvb

        Y = {"b": c["mesures"].astype(np.float32) / (np.asarray(echelle_rvb(), np.float32) * 64)}
        for v, nom in (("a", "ancien"), ("n", a.version)):
            Y[v] = torch.load(a.cmp / "lots" / f"{cas}.{nom}", weights_only=False)["Y"].float().numpy()
        L = Y["b"].shape[1]
        ims = []
        niveau = [np.median(Y["b"][:, j].mean(-1)) for j in range(L)]
        une = int(np.argsort(niveau)[int(0.6 * L)])
        for pris in (None, une):
            blanc = None
            for v in ("a", "n", "b"):
                y = Y[v].mean(1) if pris is None else Y[v][:, pris]
                blanc = blanc or max(1e-6, float(np.quantile((Y["b"].mean(1) if pris is None else Y["b"][:, pris]).max(-1), 0.985)))
                ims.append(tons(poser(c["px"], y, h * q, w * q), blanc))
        lignes.append((f"{FAMILLES[n]}\nscène {n}", ims))
    tableau(lignes, ["avant, toutes les LED", "après", "Blender", "avant, une LED", "après", "Blender"], a.sortie)


def reel(a):
    from affinite_contexte.calibration import echelle_rvb  # noqa: F401

    lignes = []
    for x in a.cas:
        o, p, j = x.split(":")
        d = torch.load(a.reel / f"{o}_p{int(p):02d}.vrai", weights_only=False)
        c = d["cache"]
        h, w, q = (int(x) for x in c["forme"])
        Y = {"v": d["Y"].float().numpy()} | {v: torch.load(a.reel / f"{o}_p{int(p):02d}.{v}", weights_only=False)["Y"].float().numpy() for v in ("ancien", "neuf")}
        ims = []
        sains = [k for k in range(Y["v"].shape[1]) if k not in (24, 25)]
        for pris in (None, int(j)):
            blanc = None
            for v in ("ancien", "neuf", "v"):
                y = Y[v][:, sains].mean(1) if pris is None else Y[v][:, pris]
                blanc = blanc or max(1e-6, float(np.quantile((Y["v"][:, sains].mean(1) if pris is None else Y["v"][:, pris]).max(-1), 0.98)))
                ims.append(tons(poser(c["px"], y, h * q, w * q), blanc))
        lignes.append((f"{o}\npose {p}\nLED {j}", ims))
    tableau(lignes, ["avant, toutes les LED", "après", "vraie photo", "avant, une LED", "après", "vraie photo"], a.sortie)


def separer(a):
    """Une image par moteur et par scène, au même cadrage, pour comparer en glissant."""
    from affinite_contexte.calibration import echelle_rvb

    d = Path(a.sortie)
    d.mkdir(parents=True, exist_ok=True)

    def ecrire(nom, px, Y, ref, H, W, leds):
        for tag, pris in (("tout", None), ("une", leds)):
            z = {v: (y.mean(1) if pris is None else y[:, pris]) for v, y in Y.items()}
            blanc = max(1e-6, float(np.quantile(z[ref].max(-1), 0.985)))
            for v, y in z.items():
                im = Image.fromarray(tons(poser(px, y, H, W), blanc))
                k = 640 / max(im.size)
                im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS).save(d / f"{nom}_{tag}_{v}.jpg", quality=88)

    for n in a.scenes:
        cas = cas_de(n, a.ref)
        c = torch.load(a.cmp / "lots" / f"{cas}.cache", weights_only=False)
        h, w, q = (int(x) for x in c["forme"])
        Y = {"reference": c["mesures"].astype(np.float32) / (np.asarray(echelle_rvb(), np.float32) * 64)}
        for v, nom in (("avant", "ancien"), ("apres", a.version)):
            Y[v] = torch.load(a.cmp / "lots" / f"{cas}.{nom}", weights_only=False)["Y"].float().numpy()
        niveau = [np.median(Y["reference"][:, j].mean(-1)) for j in range(Y["reference"].shape[1])]
        ecrire(f"scene{n:02d}", c["px"], Y, "reference", h * q, w * q, int(np.argsort(niveau)[int(0.6 * len(niveau))]))
    for x in a.cas:
        o, p, j = x.split(":")
        z = torch.load(a.reel / f"{o}_p{int(p):02d}.vrai", weights_only=False)
        c = z["cache"]
        h, w, q = (int(x) for x in c["forme"])
        Y = {"reference": z["Y"].float().numpy()} | {t: torch.load(a.reel / f"{o}_p{int(p):02d}.{v}", weights_only=False)["Y"].float().numpy() for t, v in (("avant", "ancien"), ("apres", "neuf"))}
        sains = [k for k in range(Y["reference"].shape[1]) if k not in (24, 25)]
        leds = sains.index(int(j))
        ecrire(f"{o}{p}", c["px"], {v: y[:, sains] for v, y in Y.items()}, "reference", h * q, w * q, leds)


def cartes(a):
    """Cartes du réseau sur les trois versions d'une même scène, et la vérité."""
    from scipy.optimize import linear_sum_assignment

    from labo.sim2.cartes import carte

    lignes = []
    for n in a.scenes:
        cas = cas_de(n, a.ref)
        r = torch.load(a.cmp / "blender" / f"{cas}__0.pt", weights_only=False)
        m, e = r["masque"].numpy(), r["e"].numpy()

        def peindre(x, sur=None):
            if sur is not None:  # mêmes couleurs que la vérité quand les zones se recouvrent
                k = max(x.max(), sur.max()) + 1
                M = np.zeros((k, k))
                np.add.at(M, (x[sur >= 0], sur[sur >= 0]), 1)
                i, j = linear_sum_assignment(-M)
                x = np.array([dict(zip(i, j))[v] for v in range(k)])[x]
            t = np.full((*m.shape, 3), 0 if a.nuit else 235, np.uint8)
            t[m] = np.where(x[:, None] >= 0, TEINTES[x % len(TEINTES)], 200)
            return t

        lignes.append((f"{FAMILLES[n]}\nscène {n}", [peindre(carte(a.cmp, a.reseau, v, cas), e) for v in ("ancien", a.version, "blender")] + [peindre(e)]))
    tableau(lignes, ["carte sur l'ancien", "carte sur le nouveau", "carte sur Blender", "vérité"], a.sortie)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("quoi", choices=["jumelles", "reel", "cartes", "separer"])
    p.add_argument("sortie")
    p.add_argument("--scenes", type=lambda x: [int(y) for y in x.split(",")], default=[12, 5, 34, 20, 23, 30])
    p.add_argument("--ref", type=int, default=0)
    p.add_argument("--nuit", action="store_true", help="fond noir, pour la page")
    p.add_argument("--cas", nargs="+", default=["moka_pot:10:2", "moka_pot:50:20", "rock:12:15", "specular:3:12"])
    p.add_argument("--cmp", type=Path, default=Path.home() / "s/cmp")
    p.add_argument("--reel", type=Path, default=Path.home() / "s/reel")
    p.add_argument("--version", default="neuf128")
    p.add_argument("--reseau", default="t13")
    a = p.parse_args()
    if a.nuit:
        FOND, ENCRE = (0, 0, 0), (243, 241, 234)
    {"jumelles": jumelles, "reel": reel, "cartes": cartes, "separer": separer}[a.quoi](a)

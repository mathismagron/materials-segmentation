"""E260 : dans un vrai tissu, le relief s'efface-t-il quand la couleur s'éclaircit ? Lu sur les matières mesurées de Bonn (UBO2014), où les rebonds entre fils sont dans la mesure.

    python -m labo.jumeaux.rebonds <dossier des .btf> <sortie.json> [--classes fabric felt carpet leather wood stone wallpaper]

Une même matière se compare à elle-même dans le rouge, le vert et le bleu : mêmes fils, mêmes lampes, seule la clarté change. Le relief se lit sur la différence entre deux lampes opposées, qui annule les motifs de couleur.
Loi essayée : contraste = K (1 - f rho), où `rho` est l'albédo du canal et `f` la part du ciel que bouchent les fils voisins. `f` = 0 : aucun rebond, ce que font nos rendus.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch

from labo.sim2.mesurees import lire, valeurs


FINESSES = (1, 2, 3, 5)  # côté du pixel, en points de la mesure (0,09 à 0,1 mm chacun)


def mesurer(f, dev, n=12_000):
    m = lire(f, dev)
    d = torch.as_tensor(m.directions, dtype=torch.float32)
    th, ph = torch.rad2deg(torch.acos(d[:, 2].clamp(-1, 1))), torch.atan2(d[:, 1], d[:, 0])
    L = torch.nonzero((th > 38) & (th < 62))[:, 0]
    h, l = m.hauteur, m.largeur
    y, x = torch.meshgrid(torch.arange(40, h - 40, device=dev), torch.arange(40, l - 40, device=dev), indexing="ij")
    t = (y * l + x).reshape(-1)
    t = t[torch.randperm(len(t), generator=torch.Generator(dev).manual_seed(0), device=dev)[:n]]
    V = torch.as_tensor([[0.0, 0, 1.0]], device=dev).expand(len(t), 3)
    R = torch.cat([valeurs(m, t[a:a + 1500], V[a:a + 1500]) for a in range(0, len(t), 1500)])  # [n, D, 3]
    # Les mêmes paires de lampes sur une fenêtre pleine, pour moyenner comme le ferait un pixel plus gros
    cote = 180
    yy, xx = torch.meshgrid(torch.arange(100, 100 + cote, device=dev), torch.arange(100, 100 + cote, device=dev), indexing="ij")
    tt = (yy * l + xx).reshape(-1)
    plein = lambda i: torch.cat([valeurs(m, tt[a:a + 4000], V[:1].expand(len(tt[a:a + 4000]), 3))[:, i] for a in range(0, len(tt), 4000)])
    rho = math.pi * (R[:, L] / d[L, 2].to(dev)[None, :, None]).mean((0, 1)).cpu().numpy()
    C, paires = [], []
    for i in L.tolist():
        e = ((ph[L] - ph[i] - math.pi + math.pi) % (2 * math.pi) - math.pi).abs() + 0.02 * (th[L] - th[i]).abs()
        j = int(L[e.argmin()]) if float(e.min()) < 0.2 else None
        if j is None or j <= i:
            # la lampe opposée : azimut + 180 degrés
            e = (torch.remainder(ph[L] - ph[i], 2 * math.pi) - math.pi).abs() + 0.02 * (th[L] - th[i]).abs()
            j = int(L[e.argmin()])
            if float(e.min()) > 0.25 or j <= i:
                continue
        a, b = R[:, i] / R[:, i].mean(0), R[:, j] / R[:, j].mean(0)
        C.append((((a - b) / 2).std(0)).cpu().numpy())
        paires.append((i, j))
    paires = paires[:: max(1, len(paires) // 6)][:6]
    x = plein(sorted({k for p in paires for k in p}))
    rang, G = {k: q for q, k in enumerate(sorted({k for p in paires for k in p}))}, {s: [] for s in FINESSES}
    for i, j in paires:
        d = (x[:, rang[i]] / x[:, rang[i]].mean(0) - x[:, rang[j]] / x[:, rang[j]].mean(0)).T.view(1, 3, cote, cote) / 2
        for s in FINESSES:
            G[s].append(torch.nn.functional.avg_pool2d(d, s).flatten(2).std(2)[0].cpu().numpy())
    return rho, np.median(np.stack(C), 0), len(C), {s: np.median(np.stack(v), 0).tolist() for s, v in G.items()}, m.cote_mm / m.largeur


def ajuster(M, F=np.linspace(0, 1.2, 61)):
    """Le `f` commun qui explique le mieux les écarts entre canaux d'une même matière, et l'erreur sans rebond."""
    e = []
    for f in F:
        r = []
        for rho, c in M:
            x = np.log(c) - np.log(np.clip(1 - f * np.clip(rho, 0, 0.98), 0.02, None))
            r.append(x - x.mean())
        e.append(float(np.mean(np.stack(r) ** 2) ** 0.5))
    return float(F[int(np.argmin(e))]), min(e), e[0]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("btf", type=Path), p.add_argument("sortie", type=Path)
    p.add_argument("--classes", nargs="+", default=["fabric", "felt", "carpet", "leather", "wood", "stone", "wallpaper"])
    p.add_argument("--dev", default="cuda" if torch.cuda.is_available() else "cpu")
    a = p.parse_args()
    T = {}
    for c in a.classes:
        M = []
        for f in sorted(a.btf.glob(f"{c}*.btf")):
            rho, C, n, G, mm = mesurer(f, a.dev)
            T[f.stem] = {"rho": rho.tolist(), "contraste": C.tolist(), "paires": n, "finesses": G, "mm": mm}
            M.append((rho, C))
            s = np.polyfit(rho, np.log(C), 1)[0] if np.ptp(rho) > 0.1 else float("nan")
            print(f"{f.stem:14s} albédo {rho.round(2)} contraste {C.round(3)} pente {s:+.2f}", flush=True)
        if M:
            k = [x for x in M if np.ptp(x[0]) > 0.1]
            print(f"== {c} : {len(k)} matières assez colorées sur {len(M)}", f"f = %.2f, erreur %.3f au lieu de %.3f sans rebond" % ajuster(k) if len(k) > 1 else "", flush=True)
    a.sortie.write_text(json.dumps(T))

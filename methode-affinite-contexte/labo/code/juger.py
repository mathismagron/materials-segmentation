"""Partage au plus court : python -m labo.code.juger sim <code.pt> <affinités.pt> --banque <dossier> [--n 60]"""

import argparse
import random
from pathlib import Path

import numpy as np
import torch

from labo.code.modele import Modele, prendre
from labo.points.reseau import points_de


def charger(f, dev):
    lu = torch.load(f, map_location=dev, weights_only=False)
    m = Modele(**lu["config"]).to(dev).eval()
    m.load_state_dict(lu["ema"])
    return m


def regions(x, n, g):
    """`n` petites régions compactes : k-moyennes sur la position, la normale et un peu la couleur. Aucune matière n'y est décidée."""
    f = torch.cat([4 * x["P"], 1.0 * x["stat"][:, -10:-7], 0.5 * x["stat"][:, -13:-10]], 1)
    c = f[torch.randperm(len(f), generator=g, device=f.device)[:n]]
    for _ in range(12):
        r = torch.cdist(f, c).argmin(1)
        c = torch.zeros_like(c).index_add_(0, r, f) / torch.bincount(r, minlength=n).clamp_min(1)[:, None]
    return torch.unique(r, return_inverse=True)[1]


@torch.no_grad()
def partager(m, x, g, n_regions=140, k_max=16, par_region=12, par_code=24, preuve=0.12, poids_relief=1.0):
    """Étiquette de chaque point. `preuve` : part de mesures libres parmi celles d'un point, réglée en simulation."""
    dev = x["P"].device
    r = regions(x, n_regions, g)
    R = int(r.max()) + 1
    taille = torch.bincount(r).float()
    ordre = [torch.nonzero(r == i)[:, 0] for i in range(R)]
    prendre_n = lambda i, n: i[torch.randint(len(i), (n,), generator=g, device=dev)]
    cibles = prendre(x, torch.stack([prendre_n(i, par_region) for i in ordre]))

    def cout(codes):
        """[R, G] : coût moyen d'un point de chaque région sous chaque code, multiplié par le nombre de preuves de la région."""
        s = []
        for c in codes:
            a, b = m.cout(cibles, c[None].expand(R, -1, -1))
            s.append((preuve * a + poids_relief * preuve * b).mean(1) * taille.clamp(max=60))
        return torch.stack(s, 1)

    def code(membres):
        i = torch.cat([prendre_n(ordre[k], 4) for k in membres.tolist()])
        return m.coder(prendre(x, torch.stack([prendre_n(i, par_code) for _ in range(4)]))).mean(0)

    vide = cout([m.sans_exemple(1)[0]])[:, 0]

    def bilan(e):
        """Alterne codes et attribution, puis rend le partage et sa longueur : chaque groupe paie sa première région sans aide."""
        for _ in range(5):
            G = [torch.nonzero(e == k)[:, 0] for k in torch.unique(e)]
            C = cout([code(k) for k in G])
            f = C.argmin(1)
            if (torch.unique(f, return_inverse=True)[1] == e).all():
                break
            e = torch.unique(f, return_inverse=True)[1]
        C = C[:, torch.unique(f)] if C.shape[1] != int(e.max()) + 1 else C
        pris = C.gather(1, e[:, None])[:, 0]
        entree = sum(float((vide - pris)[e == k].clamp_min(0).median()) for k in range(int(e.max()) + 1))
        return e, float(pris.sum()) + entree, pris

    e, total, pris = bilan(torch.zeros(R, dtype=torch.long, device=dev))
    echecs = 0
    while echecs < 4 and int(e.max()) + 1 < k_max:
        pire = ((pris - pris.median()) / taille.clamp(max=60)).argsort(descending=True)[echecs * 2]
        f = e.clone()
        seul = cout([code(pire[None])])[:, 0]
        f[seul < pris] = int(e.max()) + 1
        f[pire] = int(e.max()) + 1
        f, t, q = bilan(torch.unique(f, return_inverse=True)[1])
        if t < total and int(f.max()) > int(e.max()):
            e, total, pris, echecs = f, t, q, 0
        else:
            echecs += 1
    change = True
    while change and int(e.max()) > 0:  # essaie de supprimer chaque groupe
        change = False
        for k in range(int(e.max()) + 1):
            autres = [torch.nonzero(e == j)[:, 0] for j in range(int(e.max()) + 1) if j != k]
            C = cout([code(j) for j in autres])
            f, t, q = bilan(torch.unique(C.argmin(1), return_inverse=True)[1])
            if t < total and int(f.max()) < int(e.max()):
                e, total, pris, change = f, t, q, True
                break
    return e[r]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode")
    p.add_argument("poids")
    p.add_argument("autre")
    p.add_argument("--banque", type=Path)
    p.add_argument("--n", type=int, default=60)
    p.add_argument("--preuve", type=lambda x: [float(y) for y in x.split(",")], default=[0.03, 0.06, 0.12, 0.25])
    a = p.parse_args()
    from donnees.evaluation import ari
    from affinite_contexte.maillages import Banque
    from affinite_contexte.simulateur import creer_decor, habiller

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    m, fond, R = charger(a.poids, dev), Banque(a.banque, dev, "R176", controle=True), []
    for k in range(a.n):  # les mêmes scènes que `labo.points.juger`
        n = 7 * 10**6 + k
        decor = creer_decor(n, dev, 176) if k % 3 == 0 else fond.tirer(random.Random(n))
        lot, _, e = habiller(decor, n, 8, photo=True, p_recolore=0.0)
        e = torch.where(torch.bincount(e)[e] < 20, -1, e)
        g = torch.Generator(dev).manual_seed(0)
        x, i, v = points_de(lot, min(3000, len(e)), 48, g, e)
        v = v.cpu().numpy()
        ok, K = v >= 0, len(np.unique(v[v >= 0]))
        ligne = [K]
        for q in a.preuve:
            y = partager(m, x, g, preuve=q).cpu().numpy()
            ligne += [float(ari(y[ok], v[ok])) if K > 1 else float(len(np.unique(y[ok])) == 1), len(np.unique(y[ok]))]
        R.append(ligne)
        print(k, [round(z, 2) for z in ligne], flush=True)
    R = np.array(R)
    for nom, s in (("tout", R[:, 0] > 0), ("plusieurs", R[:, 0] > 1), ("homogènes", R[:, 0] == 1)):
        print(nom, int(s.sum()), {q: (R[s, 1 + 2 * j].mean().round(3), (R[s, 2 + 2 * j] == R[s, 0]).mean().round(2)) for j, q in enumerate(a.preuve)})

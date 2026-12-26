"""Deux approches concurrentes du traceur, essayées en petit sur les scènes de réglage (E078).

python -m labo.sim2.approches correction <sortie de comparer>      un petit réseau corrige, cellule par cellule, les canaux de l'ancien simulateur vers ceux de Blender
python -m labo.sim2.approches couleurs <jumelles>                  deux tracés (diffus noir et diffus clair) donnent-ils toutes les autres couleurs par combinaison ?
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from labo.sim2.comparer import REFS, cas_de, lire
from labo.sim2.jumelles import FAMILLES, REGLAGE


def correction(sortie, plis=5):
    ech = json.loads((sortie / "echelle.json").read_text())
    s, sep = torch.tensor(ech["echelle"]), ech["separation"]
    D = {n: [(lire(sortie, "ancien", cas_de(n, r)), lire(sortie, "blender", cas_de(n, r))) for r in REFS] for n in REGLAGE}
    avant, apres = {}, {}
    for pli in range(plis):
        test = [n for i, n in enumerate(REGLAGE) if i % plis == pli]
        X = torch.cat([a[0][::4] / s for n in REGLAGE if n not in test for a, _ in D[n]]).clamp(-20, 20).cuda()
        Y = torch.cat([(b[0] - a[0])[::4] / s for n in REGLAGE if n not in test for a, b in D[n]]).clamp(-10, 10).cuda()
        m, e = X.mean(0), X.std(0).clamp_min(0.1)
        torch.manual_seed(pli)
        f = torch.nn.Sequential(torch.nn.Linear(X.shape[1], 384), torch.nn.GELU(), torch.nn.Dropout(0.1), torch.nn.Linear(384, 384), torch.nn.GELU(), torch.nn.Linear(384, X.shape[1])).cuda()
        o = torch.optim.AdamW(f.parameters(), 1e-3, weight_decay=0.05)
        for k in range(3000):
            i = torch.randint(len(X), (4096,), device="cuda")
            p = (f((X[i] - m) / e) - Y[i]).pow(2).mean()
            o.zero_grad(), p.backward(), o.step()
        f.eval()
        for n in test:
            for (a, et, g, W), (b, *_) in D[n]:
                x = (a / s).clamp(-20, 20).cuda()
                with torch.no_grad():
                    c = (f((x - m) / e)).cpu()
                ok = et >= 0
                bloc = ((g // W // 8) * 10_000 + g % W // 8)[ok] * 64 + et[ok]
                _, i = bloc.unique(return_inverse=True)
                nb = torch.bincount(i).float()
                for d, T in (((b - a) / s, avant), ((b - a) / s - c, apres)):
                    d = d[ok].clamp(-10, 10)
                    moy = torch.zeros(len(nb), d.shape[1]).index_add_(0, i, d) / nb[:, None]
                    q = nb >= 12
                    T.setdefault(n, []).append((float((d**2).mean()) ** 0.5 / sep, float((moy[q] ** 2 * nb[q, None]).sum() / (nb[q].sum() * d.shape[1])) ** 0.5 / sep))
    for nom, T in (("ancien", avant), ("ancien corrigé", apres)):
        R = {n: np.mean(v, 0) for n, v in T.items()}
        print(f"{nom:16s} écart {np.mean([r[0] for r in R.values()]):.3f} biais {np.mean([r[1] for r in R.values()]):.3f} | "
              + " ".join(f"{f} {np.mean([R[n][1] for n in R if FAMILLES[n] == f]):.2f}" for f in dict.fromkeys(FAMILLES)))
    print("scènes empirées :", [n for n in avant if np.mean(apres[n], 0)[1] > np.mean(avant[n], 0)[1]])


def couleurs(jumelles):
    from labo.sim2 import traceur as T

    for n in (2, 4, 17, 24, 30, 34):
        d = jumelles / f"{n:05d}"
        desc = json.loads((d / "scene.json").read_text())
        geo = dict(np.load(d / "geo.npz"))
        R, C = np.array(desc["R"]), np.array(desc["C"])
        P, A = np.einsum("vij,lj->vli", R, np.array(desc["led_pos"])) + C[:, None], np.einsum("vij,lj->vli", R, np.array(desc["led_axe"]))
        k = desc["cote"]
        y, x = np.mgrid[0:k:3, 0:k:3]
        pix = np.stack([x.ravel(), y.ravel()], 1).astype(np.float32)

        def tracer(facteur):
            g = dict(geo)
            rho = geo["rho"].astype(np.float32)
            g["rho"] = np.clip(rho * facteur, 0, 0.95).astype(np.float16)
            sc = T.Scene(desc, g)
            return T.tracer(sc, R, C, desc["focale"], (k / 2 - 0.5,) * 2, P, A, desc["mu"], desc["I0"], pix, torch.zeros(len(pix), dtype=torch.long), spp=256)

        (noir, vu), (clair, _), (vrai, _) = tracer(0.0), tracer(1.0), tracer(0.45)
        m = vu > 0.5
        devine = noir + 0.45 * (clair - noir)
        print(n, FAMILLES[n], "erreur relative du diffus déduit", round(float((devine - vrai)[m].abs().sum() / vrai[m].sum()), 4), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("quoi", choices=["correction", "couleurs"])
    p.add_argument("dossier", type=Path)
    a = p.parse_args()
    (correction if a.quoi == "correction" else couleurs)(a.dossier)

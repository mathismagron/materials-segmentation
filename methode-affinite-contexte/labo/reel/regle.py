"""E116 : réunir plusieurs avis autrement que par une somme. Un avis sûr de « différent » doit-il pouvoir l'emporter sur deux avis tièdes de « même » ?

    python -m labo.reel.regle <paires.pt de labo.reel.empiler> --membres t13 M1 tetes [--regles somme et produit monotone] [--sortie regles.json] [--regler_sneakers]

Vu sur `sneakers` (E111) : t13 met les lacets et la maille à part, la somme des avis les rend à la tige. Une somme traite « je ne vois pas de différence » comme une preuve d'identité.

- `somme`    : S = somme(poids x cote) - zéro. La règle d'E105.
- `et`       : la somme, plus un minimum doux des avis recalés : le plus sévère compte davantage, d'un poids appris.
- `produit`  : même matière si tous les avis le disent, comme des juges indépendants : S = logit(produit des sigmoïdes recalées).
- `monotone` : un petit réseau à poids positifs. Il peut apprendre n'importe quelle règle où un avis plus favorable ne fait jamais baisser S.

Jugement : la perte des paires d'`empiler`, chaque objet laissé de côté à son tour. `minotaur` n'entre jamais dans l'apprentissage, `sneakers` seulement sur demande et par sa zone de réglage.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from labo.reel.empiler import clairs, tableau

RETRAIT = 1e-3
CACHEES = 6


def parametres(regle, k, graine=0):
    g = torch.Generator().manual_seed(graine)
    r = lambda *n: torch.full(n, (1 / k) ** 0.5, dtype=torch.double)
    if regle == "somme":
        return [r(k), torch.zeros(1, dtype=torch.double)]
    if regle == "et":
        return [r(k), torch.zeros(1, dtype=torch.double), r(k), torch.zeros(k, dtype=torch.double), torch.full((1,), 0.5, dtype=torch.double)]
    if regle == "produit":
        return [torch.ones(k, dtype=torch.double), torch.full((k,), -1.0, dtype=torch.double)]
    if regle == "monotone":
        return [0.5 * torch.rand(CACHEES, k, generator=g, dtype=torch.double) + 0.1, 2 * torch.rand(CACHEES, generator=g, dtype=torch.double) - 1, torch.full((CACHEES,), 0.8, dtype=torch.double), torch.zeros(1, dtype=torch.double), r(k)]
    raise ValueError(regle)


def appliquer(regle, p, X):
    """Log-cote réunie de `X` [..., avis]. Les poids sont des carrés : jamais négatifs."""
    p = [t.to(X) for t in p]
    if regle == "somme":
        return X @ p[0] ** 2 - p[1]
    if regle == "et":
        recales = X * p[2] ** 2 - p[3]
        return X @ p[0] ** 2 - p[1] - p[4] ** 2 * torch.logsumexp(-recales, -1)
    if regle == "produit":
        l = F.logsigmoid(X * p[0] ** 2 - p[1]).sum(-1).clamp(max=-1e-7)
        return l - torch.log(-torch.expm1(l))
    h = torch.tanh(0.5 * (X @ (p[0] ** 2).T - p[1]))
    return 3 * h @ p[2] ** 2 - p[3] + X @ p[4] ** 2


def perte(regle, p, o):
    X, y, w = o
    return (w * F.binary_cross_entropy_with_logits(appliquer(regle, p, X), y, reduction="none")).sum()


def ajuster(regle, objets, k, tours=120):
    X, y, w = (torch.cat([o[i] for o in objets]).double() for i in range(3))
    o, meilleur = (X, y, w / len(objets)), None
    for g in range(3 if regle == "monotone" else 1):
        p = [t.clone().requires_grad_() for t in parametres(regle, k, g)]
        opt = torch.optim.LBFGS(p, max_iter=tours, line_search_fn="strong_wolfe")

        def tour():
            opt.zero_grad()
            v = perte(regle, p, o) + RETRAIT * sum((t**4).sum() if i in (0, 2, 4) else 0.01 * (t**2).sum() for i, t in enumerate(p))
            v.backward()
            return v

        opt.step(tour)
        v = float(perte(regle, p, o).detach())
        if np.isfinite(v) and (meilleur is None or v < meilleur[0]):
            meilleur = v, [t.detach() for t in p]
    return meilleur[1]


def principal():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("paires", type=Path)
    a.add_argument("--membres", nargs="+", required=True, help="un ou plusieurs groupes : t13,M1,tetes")
    a.add_argument("--regles", nargs="+", default=["somme", "et", "produit", "monotone"])
    a.add_argument("--sortie", type=Path)
    a.add_argument("--regler_sneakers", action="store_true")
    a = a.parse_args()
    garde = torch.load(a.paires, weights_only=False)
    noms, T = garde["cle"]["noms"], garde["T"]
    appris = [o for o in T if o != "minotaur" and (o != "sneakers" or a.regler_sneakers)]
    R = {}
    for groupe in a.membres:
        m = groupe.split(",")
        col = [noms.index(x) for x in m]
        B = {o: (lambda t: (t[0][:, col].double(), t[1].double(), t[2].double()))(tableau(T[o])) for o in T}
        for regle in a.regles:
            tout = ajuster(regle, [B[o] for o in appris], len(col))
            dehors = {o: float(perte(regle, ajuster(regle, [B[x] for x in appris if x != o], len(col)), B[o])) for o in appris}
            c = clairs({k: appliquer(regle, tout, x[col].T.double()).float()[None] for k, x in T["sneakers"].items()}, [0], torch.ones(1), 0.0)
            un = {o: float((appliquer(regle, tout, x.T[:, col].double()) < 0).double().mean()) for o in T for (p, q), x in T[o].items() if len(T[o]) == 1}
            nom = f"{'+'.join(m)}|{regle}"
            R[nom] = {"regle": regle, "membres": m, "parametres": [t.tolist() for t in tout], "perte_hors": float(np.mean(list(dehors.values()))), "par_objet": dehors, "minotaur": float(perte(regle, tout, B["minotaur"])),
                      "sneakers": float(perte(regle, tout, B["sneakers"])), "clairs": c, "une_matiere_separee": un}
            v = R[nom]
            print(f"{nom:34s} hors objet {v['perte_hors']:.4f}  minotaur {v['minotaur']:.3f}  sneakers {v['sneakers']:.3f}  couples clairs {c['cote']:+.2f} (même matière {c['meme']:+.2f}, aire {c['aire']:.3f})  "
                  + "objets d'une matière, paires séparées : " + " ".join(f"{o[:9]} {x:.2f}" for o, x in un.items()), flush=True)
    if a.sortie:
        a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

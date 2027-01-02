"""Quelle mesure trompe le réseau physique sur la photo, et pas sur sa copie ? (E277)

    python -m labo.jumeaux.greffe <sortie.json> <poids du réseau> <version> <objets> [--vues 3] [--racine ~/s]

Photo et copie ont les mêmes cellules. On remplace dans la photo un seul groupe de mesures par celui de la copie (« répare »), puis l'inverse (« abîme »), et on relit le réseau. Ensuite la même chose avec toutes les mesures,
mais d'une seule matière. Lit la vérité : diagnostic. L'avis de P9 que lit le réseau reste celui de la photo partout.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from labo.jumeaux.confronter import dossier
from labo.jumeaux.paires import juger

s = lambda a, b: list(range(a, b))
GROUPES = {"ombres et cavités": ("x", s(0, 2)), "profils centrés": ("x", s(2, 28)), "texture": ("x", s(28, 34)), "allure par angle": ("x", s(34, 47)), "profil du reflet, toutes vues": ("x", s(47, 73)),
           "profil du reflet, cette vue": ("x", s(73, 99)), "teinte du reflet": ("x", s(99, 103)), "base entre les vues, résidu": ("x", s(103, 112)), "couleur de base": ("x", s(119, 122)), "relief au pixel": ("relief", None),
           "mesures en plus": ("plus", None), "jetons de lampes": ("jet", None)}
REFLET = ("profils centrés", "allure par angle", "profil du reflet, toutes vues", "profil du reflet, cette vue", "teinte du reflet", "base entre les vues, résidu", "mesures en plus")


def greffer(a, b, groupes, ou=None):
    """Copie de `a` où ces groupes viennent de `b`. `ou` : ces cellules seulement."""
    d = {**a, **{k: a[k].clone() for k in ("x", "relief", "plus", "jet")}}
    for g in groupes:
        cle, canaux = GROUPES[g]
        canaux = canaux or s(0, len(d[cle]))
        if ou is None or d[cle].shape[1] != len(ou):
            d[cle][canaux] = b[cle][canaux]
        else:
            i = torch.as_tensor(np.flatnonzero(ou))
            for c in canaux:
                d[cle][c, i] = b[cle][c, i]
    return d


@torch.no_grad()
def principal():
    from labo import yeux
    from labo.apprendre import cadres_de
    from labo.exporter_z import vecteurs
    from labo.multi import depuis
    from labo.reel.cotes import verite_de

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path), p.add_argument("poids"), p.add_argument("version"), p.add_argument("objets")
    p.add_argument("--vues", type=int, default=3), p.add_argument("--cellules", type=int, default=200, help="par matière"), p.add_argument("--racine", type=Path, default=Path.home() / "s")
    a = p.parse_args()
    net, T = depuis(a.poids, torch.device("cuda")).eval(), {}
    for o in a.objets.split(","):
        A, B, R = dossier(a.racine, "photo", o), dossier(a.racine, a.version, o), {}
        F = sorted((A / "refs").glob(f"{o}_*__0.pt"))
        for f in F[:: max(1, len(F) // a.vues)][: a.vues]:
            d, c = yeux.charger([f], A / "avis/P9v")[0], torch.load(B / "refs" / f.name, weights_only=False)
            assert torch.equal(d["masque"], c["masque"]) and d["x"].shape == c["x"].shape, f.name
            e, noms = verite_de(f.stem.rsplit("__", 1)[0], d)
            h = np.random.default_rng(int(d["ref"]))
            M = [int(m) for m in np.unique(e[e > 0]) if (e == m).sum() >= 200]
            t = {m: h.choice(np.flatnonzero(e == m), min(a.cellules, int((e == m).sum())), False) for m in M}

            def lire(x):
                cs = cadres_de([{**x, "e": torch.full((len(x["P"]),), -1)}], "cuda")
                z, b = vecteurs(net, cs, 2)
                i = np.concatenate([t[m] for m in M])
                y = np.repeat(M, [len(t[m]) for m in M])
                q = (b - torch.cdist(z[i].float(), z[i].float()) ** 2).cpu().numpy()
                u, v = np.triu_indices(len(i), 1)
                poids = 1 / np.array([len(t[m]) for m in M])[np.searchsorted(M, y)]
                aire, perte = juger(q[u, v], y[u] == y[v], poids[u] * poids[v])
                return {"aire": aire, "perte": perte, **{f"{noms[m]} | {noms[k]}": float(q[np.ix_(y == m, y == k)].mean()) for m in M for k in M if m <= k}}

            tout = list(GROUPES)
            cas = {"photo": d, "copie": greffer(d, c, tout)}
            for nom, gs in [*((g, [g]) for g in tout), ("tout le reflet", REFLET), ("relief et texture", ("relief au pixel", "texture")), ("tout sauf les jetons", [g for g in tout if g != "jetons de lampes"])]:
                cas[f"photo + {nom}"], cas[f"copie - {nom}"] = greffer(d, c, gs), greffer(greffer(d, c, tout), d, gs)
            for m in M:
                cas[f"photo + tout, sur {noms[m]}"] = greffer(d, c, tout, e == m)
            for nom, x in cas.items():
                R.setdefault(nom, []).append(lire(x))
        T[o] = {n: {k: float(np.mean([r[k] for r in L if k in r])) for k in L[0]} for n, L in R.items()}
        P, C = T[o]["photo"], T[o]["copie"]
        k = sorted((x for x in P if "|" in x and x.split(" | ")[0] != x.split(" | ")[1]), key=lambda x: C.get(x, 0) - P[x])[:3]  # les couples que la copie sépare le mieux
        print(f"== {o}   aire, perte, puis cotes de : {', '.join(k)}")
        for n, r in T[o].items():
            part = (P["perte"] - r["perte"]) / (P["perte"] - C["perte"] + 1e-9)
            print(f"{n:45s} {r['aire']:.3f} {r['perte']:.3f}  part de l'écart comblée {part:+.2f} | " + " ".join(f"{r.get(x, float('nan')):+.1f}" for x in k), flush=True)
        a.sortie.write_text(json.dumps(T, ensure_ascii=False, indent=1))


principal()

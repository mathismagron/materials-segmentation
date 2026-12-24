"""E039 : log-cotes entre régions lues dans l'objet entier, dans des contextes tirés au hasard, puis paire par paire.

python -m labo.paires <dossier de sortie> <cas>... Écrit un fichier par cas, saute ceux déjà faits.
"""

import sys
import time

from labo.commun import *
from labo.relire import *
from affinite_contexte.partition import SURDECOUPE, _arbre, affinites, optimiser, rattacher


def moyennes(z, b, e, k, tirage, n_max=400):
    """Log-cote moyenne entre régions [k, k] à partir de `z` [essais, cellules, D] : `n_max` cellules au plus par région."""
    i = np.concatenate([tirage.permutation(np.flatnonzero(e == r))[:n_max] for r in range(k)])
    g = e[i]
    S = cotes(z[:, i], b)
    u = torch.zeros(len(i), k)
    u[torch.arange(len(i)), torch.as_tensor(g)] = 1
    n = u.sum(0).clamp_min(1)
    return ((u.T @ S @ u) / n[:, None] / n[None]).numpy()


def un(nom, res, passages=16, par_paire=4, part_min=0.004):
    r = raster(nom)
    m = r.masque > 0
    h = np.random.default_rng(0)
    z, b = lire(res, r)
    zs = [(x, torch.tensor(y)) for x, y in zip(z, b)]
    ia, S = affinites(zs)
    regions = optimiser(S, appuis_min(len(ia), len(z[0])), SURDECOUPE, _arbre(S.numpy()))
    (e,), _ = rattacher(zs, ia, [(regions, SURDECOUPE)])
    k = int(regions.max() + 1)
    entier = moyennes(z, b, e, k, h)
    somme, vus = np.zeros((k, k)), np.zeros((k, k))
    for t in range(passages if k > 2 else 0):
        garde = h.random(k) < 0.5
        while garde.sum() < 2:
            garde = h.random(k) < 0.5
        dedans = garde[e]
        z1, b1 = lire(res, restreindre(r, dedans), 1, debut=t)
        g = np.flatnonzero(garde)
        M_ = moyennes(z1, b1, np.searchsorted(g, e[dedans]), len(g), h)
        somme[np.ix_(g, g)] += M_
        vus[np.ix_(g, g)] += 1
    paires = np.full((k, k), np.nan)
    taille = np.bincount(e, minlength=k)
    for i in range(k):
        for j in range(i + 1, k):
            if min(taille[i], taille[j]) < part_min * len(e) and k > 14:
                continue
            dedans = (e == i) | (e == j)
            z1, b1 = lire(res, restreindre(r, dedans), par_paire)
            M_ = moyennes(z1, b1, (e[dedans] == j).astype(int), 2, h)
            paires[i, j] = paires[j, i] = M_[0, 1]
    return {"regions": regions, "e": e, "appuis": ia.numpy(), "taille": taille, "entier": entier, "paires": paires,
            "alea": np.where(vus > 0, somme / np.maximum(vus, 1), entier if k <= 2 else np.nan)}


if __name__ == "__main__":
    sortie = RUNS / sys.argv[1]
    sortie.mkdir(parents=True, exist_ok=True)
    res = reseau()
    for nom in sys.argv[2:]:
        f = sortie / f"{nom}.npz"
        if f.exists():
            continue
        t = time.time()
        d = un(nom, res)
        np.savez_compressed(f, **d)
        print(nom, "regions", len(d["taille"]), f"{time.time() - t:.0f} s", flush=True)

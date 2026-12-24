"""Une version complète, à toutes les cellules : lecture à plusieurs tailles, partition en deux temps, rattachement par la même somme.

python -m labo.version <dossier de sortie> <jeu> <mélange> <décalage> <cas>... Écrit une carte par cas (étiquette de chaque cellule) et les
lectures aux appuis. Aucune vérité n'est lue ici.
"""

import sys
import time

from labo.pyramide import *
from affinite_contexte.partition import SURDECOUPE, _arbre, nettoyer

MELANGES = {"seul": {"entier": 1}, "gros": {"entier": 1, "gros": 1}, "tuiles": {"entier": 1, "tuiles": 1},
            "trois": {"entier": 1, "gros": 1, "tuiles": 1}}


@torch.no_grad()
def rattacher(ls, la, n, regions, poids, decalage=SURDECOUPE, bloc=6000):
    """Région de chaque cellule : celle qui augmente le plus la somme des log-cotes mélangées, décalage compris."""
    na, k = len(regions), int(regions.max() + 1)
    u = torch.zeros(na, k)
    u[torch.arange(na), torch.as_tensor(regions)] = 1
    sortie = []
    for t in np.array_split(np.arange(n), max(1, -(-n // bloc))):
        num, den = torch.zeros(len(t), na), torch.zeros(len(t), na)
        for niv, w in poids.items():
            a, c = torch.zeros(len(t), na), torch.zeros(len(t), na)
            for (nv, cel, z, b), (_, v, za, _) in zip(ls, la):
                if nv != niv or not len(v):
                    continue
                if cel is None:
                    lignes, z1 = np.arange(len(t)), z[:, t]
                else:
                    p = np.searchsorted(cel, t).clip(max=len(cel) - 1)
                    lignes = np.flatnonzero(cel[p] == t)
                    z1 = z[:, p[lignes]]
                if not len(lignes):
                    continue
                s = sum((float(x) - torch.cdist(p1, p2).pow(2)).clamp(-BORNE, BORNE) for p1, p2, x in zip(z1, za, b)) / len(b)
                if len(v) == na and len(lignes) == len(t):
                    a += s
                    c += 1
                else:
                    i, j = torch.as_tensor(lignes)[:, None], torch.as_tensor(v)
                    a[i, j] += s
                    c[i, j] += 1
            num += w * a / c.clamp_min(1)
            den += w * (c > 0)
        S = num / den.clamp_min(1e-9)
        sortie.append(((S + decalage) @ u).argmax(1).numpy())
    return np.concatenate(sortie)


def segmenter(res, r, jeu, poids, decalage):
    """Étiquette de chaque cellule, puis de quoi rejouer la décision."""
    n = int((r.masque > 0).sum())
    ls = lectures(res, r, jeu, [k for k, w in poids.items() if w])
    ia = appuis(n)
    la = aux_appuis(ls, ia)
    S = melanger(par_niveau(la, len(ia)), poids)
    regions, (groupe,) = en_deux_temps(S, appuis_min(len(ia), n), [decalage], _arbre(S.numpy()))
    e = groupe[rattacher(ls, la, n, regions, poids)]
    return nettoyer(e, r.masque), (la, ia, n)


if __name__ == "__main__":
    dossier, jeu, melange, dec, *noms = sys.argv[1:]
    d = RUNS / dossier
    d.mkdir(parents=True, exist_ok=True)
    nom_poids, _, melange = melange.rpartition(":")
    res = reseau(nom_poids or "t13")
    for nom in noms or TOUS + [c for c in CALAGE if c not in TOUS]:
        f = d / f"{nom}.npz"
        if f.exists():
            continue
        t = time.time()
        e, (la, ia, n) = segmenter(res, raster(nom), int(jeu), MELANGES[melange], float(dec))
        garder(d / "lectures" / f"{nom}.pt", la, ia, n)
        np.savez_compressed(f, e=e.astype(np.uint8))
        print(nom, "K", e.max() + 1, f"{time.time() - t:.0f} s", flush=True)

"""E255, E256 : juger l'avis d'un modèle de vision et langage sur nos pièces, avant toute lecture de bout en bout.

    python -m labo.vlm_juger <réponses> --planches <dossiers...> --mesures <motif avec {objet}> --trame <motif avec {objet}> --objets a,b,...

Les planches de l'objet `o` s'appellent `<o>__t<k>` (`labo.vlm planches ... <dossier>/<o>__t<k> --tirage k`), et leurs réponses `<o>__t<k>.json` ou `.npz`.
Par objet : l'aire sous la courbe entre couples de pièces montrées (0,5 : hasard, 1 : tous les couples d'une même matière mieux notés que les autres), et l'ARI du modèle seul, petites pièces comprises.
`sneakers` est jugée ici sur toute sa surface, alors que les notes du bilan ne portent que sur sa zone de réglage.
La vérité n'est lue qu'ici. Aucun réglage n'en sort.
"""

import argparse
from pathlib import Path

import numpy as np
import torch

from labo import reunir as R
from labo import vlm


def aire(cote, meme):
    """Chance qu'un couple de même matière ait une cote plus haute qu'un autre couple."""
    from scipy.stats import rankdata

    n1, n0 = int(meme.sum()), int((~meme).sum())
    return (rankdata(cote)[meme].sum() - n1 * (n1 + 1) / 2) / (n1 * n0) if n1 * n0 else float("nan")


def comptes(M):
    """[matières, pièces] : cellules de chaque matière vraie dans chaque pièce."""
    from labo.reel.frontieres import verite_pixels
    from labo.visuel import verite_cellules

    C = np.zeros((256, len(M["n"])))
    for cas, (p, place) in M["vues"].items():
        e = np.asarray(verite_cellules(verite_pixels(cas).astype(np.uint8), place["forme"], place["origine"], np.sort(place["cellules"]))).astype(int)
        ok = (e > 0) & (e < 255) & (p >= 0)
        np.add.at(C, (e[ok], p[ok]), 1)
    return C[C.sum(1) > 0]


def juger(M, C, planches, reponses, trame):
    from labo.reel import zones

    g, montres = vlm.prudents(M, trame)
    U = vlm.avis(planches, reponses, int(g.max()) + 1)[np.ix_(montres, montres)]
    vrai = np.array([C[:, g == k].sum(1).argmax() for k in montres])
    i, j = np.triu_indices(len(montres), 1)
    n = M["n"].astype(float)
    lot = vlm.reunir_par_avis(U, np.array([n[g == k].sum() for k in montres]))
    h = np.full(len(n), -1)
    for k, x in zip(montres, lot):
        h[g == k] = x
    w = np.maximum(n[:, None] * n, 1e-9)
    T = R.avec_trame(R.avec_doute(M, 0.5), trame, 1)["T"]
    h = np.where(h >= 0, h, np.stack([T[:, h == k].sum(1) / np.maximum(w[:, h == k].sum(1), 1e-9) for k in range(lot.max() + 1)], 1).argmax(1))
    t = np.stack([C[:, h == k].sum(1) for k in np.unique(h)], 1)
    t = t[:, t.sum(0) > 0]
    return aire(U[i, j], vrai[i] == vrai[j]), float(t.max() / t.sum()) if len(t) == 1 else zones.ari_table(t), lot.max() + 1, len(set(vrai))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reponses", type=Path)
    p.add_argument("--planches", type=Path, nargs="+", required=True)
    p.add_argument("--mesures", required=True)
    p.add_argument("--trame", required=True)
    p.add_argument("--objets", type=lambda x: x.split(","), required=True)
    a = p.parse_args()
    L = []
    for o in a.objets:
        M = torch.load(a.mesures.format(objet=o), weights_only=False)
        x = juger(M, comptes(M), [D for D in a.planches if D.name.rsplit("__t", 1)[0] == o], a.reponses, Path(a.trame.format(objet=o)))
        L.append(x[:2])
        print(f"{o:24s} aire {x[0]:.3f}  ARI du modèle seul {x[1]:.3f}  {x[2]} matières pour {x[3]}", flush=True)
    print(f"{'moyenne':24s} aire {np.nanmean([x[0] for x in L]):.3f}  ARI du modèle seul {np.mean([x[1] for x in L]):.3f}")

"""E102, règle 4 : poids et zéro de l'avis visuel réglés sur la perte logistique des paires de vrais objets et de `dev2`, un objet laissé de côté à chaque fois. `minotaur` n'entre jamais dans le réglage.

    python -m labo.reel.caler <sortie.json> --reseau P1 --avis tete1=<dossier> [...]

S = P1 + poids x tête - zéro. La perte pèse autant chaque objet, et dans un objet autant « même » et « autre », puis autant chaque couple de matières. Témoin : la même chose sans la tête (P1 - zéro).
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from labo.reel.avis import ANNOTES, DEV2, MESURES, S


def paires(tache):
    """Moyennes par couple de matières : liste de (même ?, P1, têtes...) pour un objet."""
    from labo.reel.cotes import verite_de
    from labo.surface import second_avis, vue

    torch.set_num_threads(2)
    objet, reseau, avis, n = tache
    lecture = S / "eval" / (f"mesures/{reseau}/vue" if objet in MESURES else f"dev2g/{reseau}" if objet in DEV2 else f"c1_{reseau}/vue")
    refs, T, h = S / "e102/refs", {}, np.random.default_rng(0)
    for f in sorted((lecture / "lectures").glob(f"{objet}_*_v8.pt")):
        v = vue(lecture, refs, f.stem)
        e, noms = verite_de(f.stem, torch.load(refs / f"{f.stem}__0.pt", weights_only=False))
        e = e[v["ia"]]
        A = [v["S"], *(second_avis(d, f.stem, torch.as_tensor(v["ia"])).to(v["S"]) for d in avis)]
        ms = [m for m in np.unique(e[e > 0]) if (e == m).sum() >= 8]
        for m in ms:
            for k in ms:
                if m <= k:
                    i, j = h.choice(np.flatnonzero(e == m), n), h.choice(np.flatnonzero(e == k), n)
                    T.setdefault((int(m), int(k)), []).append(torch.stack([a[i, j] for a in A]))
    return objet, {(noms[m], noms[k]): torch.cat(x, 1) for (m, k), x in T.items()}


def perte(T, w, c, t):
    """Perte équilibrée d'un objet pour la tête `t` (0 : aucune)."""
    r = {True: [], False: []}
    for (a, b), x in T.items():
        s = x[0] + (w * x[t] if t else 0) - c
        r[a == b].append(torch.nn.functional.softplus(-s if a == b else s).mean())
    return sum(torch.stack(v).mean() for v in r.values() if v) / sum(bool(v) for v in r.values())


def regler(Ts, t):
    """(poids, zéro) de perte minimale sur une grille fine."""
    g = [(w, c) for w in (np.arange(0.25, 2.51, 0.125) if t else [0.0]) for c in np.arange(-2, 5.01, 0.125)]
    p = [float(sum(perte(T, w, c, t) for T in Ts) / len(Ts)) for w, c in g]
    return *g[int(np.argmin(p))], min(p)


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--reseau", default="P1")
    p.add_argument("--avis", nargs="+", required=True)
    p.add_argument("--n", type=int, default=400)
    a = p.parse_args()
    avis = dict(x.split("=", 1) for x in a.avis)
    objets = [*ANNOTES, *MESURES, *DEV2]
    with ProcessPoolExecutor(5) as ex:
        T = dict(ex.map(paires, [(o, a.reseau, list(avis.values()), a.n) for o in objets]))
    # la dernière « tête » est la moyenne de toutes
    for x in T.values():
        for k in x:
            x[k] = torch.cat([x[k], x[k][1:].mean(0, keepdim=True)])
    noms, R = ["témoin sans tête", *avis, "moyenne"], {}
    reglage = [o for o in objets if o != "minotaur"]
    for t, nom in enumerate(noms):
        w, c, q = regler([T[o] for o in reglage], t)
        autres = [regler([T[o] for o in reglage if o != dehors], t) for dehors in reglage]
        hors = float(np.mean([float(perte(T[o], w2, c2, t)) for o, (w2, c2, _) in zip(reglage, autres)]))
        R[nom] = {"poids": w, "zero": c, "perte": q, "perte_hors": hors, "zeros": [x[1] for x in autres], "poids_hors": [x[0] for x in autres]}
        print(f"{nom:18s} poids {w:.3f} zéro {c:.3f} perte {q:.4f}, objet laissé de côté {hors:.4f}, zéro de {min(R[nom]['zeros']):.2f} à {max(R[nom]['zeros']):.2f}, poids de {min(R[nom]['poids_hors']):.2f} à {max(R[nom]['poids_hors']):.2f}")
        m = {k: float((x[0] + (w * x[t] if t else 0) - c).mean()) for k, x in T["minotaur"].items()}
        print("    minotaur (lu, jamais réglé) " + "  ".join(f"{k[0][:6]}|{k[1][:6]} {v:+.1f}" for k, v in m.items()))
    a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

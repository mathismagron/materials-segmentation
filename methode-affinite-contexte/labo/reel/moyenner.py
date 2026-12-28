"""E129 : moyenner la description d'un point sur ses vues avant de comparer, au lieu de moyenner les comparaisons.

    python -m labo.reel.moyenner <sortie.json> --tetes L1=<avis> [...] [--reseau t13] [--fils 4]

Une tête sans contexte décrit chaque pixel par 32 nombres comparables d'une vue à l'autre. Avec m vues, le bruit de la moyenne baisse, et deux points jamais vus ensemble se comparent directement au lieu d'être
devinés par des intermédiaires (`affinite_contexte.fusion.completer`). Lit, par objet, la perte et l'aire des paires de points de surface, chaque sorte de paire pesant pareil, avec une échelle et un zéro réglés sur les autres objets.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from labo.reel.avis import ANNOTES, DEV2, MESURES, S
from labo.reel.empiler import apprendre, cote_reseau, lecture_de, perte, tableau


def vecteurs(dossiers, cas, ia):
    """Les descriptions d'une tête aux appuis, et son biais. Plusieurs graines (`a+b`) : bout à bout, divisées par racine de leur nombre, ce qui donne la moyenne de leurs cotes."""
    from labo.bords import avis_cellules

    r = avis_cellules(dossiers, cas)
    return torch.cat([z[torch.as_tensor(ia)] * p**0.5 for p, z, _ in r], 1), sum(p * b for p, _, b in r)


def cote_moyenne(z, biais):
    return (biais - torch.cdist(z, z) ** 2).clamp(-6, 6)


def preparer(tache):
    from labo.reel.cotes import verite_de
    from labo.reel.pile import refs_de
    from labo.reel.zones import cote
    from labo.surface import nappe, second_avis, vue

    objet, reseau, tetes, n = tache
    torch.set_num_threads(3)
    lecture = lecture_de(objet, reseau)
    V, E, biais, noms = [], [], {}, None
    for c in sorted(f.stem for f in (lecture / "lectures").glob(f"{objet}_*_v8.pt")):
        v = vue(lecture, refs_de(objet), c)
        v["S"] = cote_reseau(objet, reseau, c)[0].float()
        for t, d in tetes.items():
            v[f"S|{t}"] = sum(second_avis(x, c, torch.as_tensor(v["ia"])).float() for x in d.split("+")) / len(d.split("+"))
            v[f"Z|{t}"], biais[t] = vecteurs(d, c, v["ia"])
        e, noms = verite_de(c, torch.load(S / "e102/refs" / f"{c}__0.pt", weights_only=False))
        V.append(v), E.append(np.where(e > 0, e, -1)[v["ia"]])
    P, _, _, pool, s = nappe(V, ["S", *(f"S|{t}" for t in tetes)], valeurs=[f"Z|{t}" for t in tetes])
    e = np.array([E[k][i] for k, i in pool])
    if objet == "sneakers":
        e = np.where(cote(P) == -1, e, -1)
    A = [s["S"], *(s[f"S|{t}"] for t in tetes), *(cote_moyenne(s[f"Z|{t}"], biais[t]) for t in tetes)]
    h, T = np.random.default_rng(0), {}
    ms = [m for m in np.unique(e[e > 0]) if (e == m).sum() >= 8]
    for a, m in enumerate(ms):
        for k in ms[a:]:
            i, j = h.choice(np.flatnonzero(e == m), n), h.choice(np.flatnonzero(e == k), n)
            T[noms[m], noms[k]] = torch.stack([x[i, j] for x in A])[:, torch.as_tensor(i != j)]
    return objet, T


def principal():
    from labo.visuel import aire

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--tetes", nargs="+", required=True)
    p.add_argument("--reseau", default="t13")
    p.add_argument("--n", type=int, default=3000)
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args()
    tetes = dict(x.split("=", 1) for x in a.tetes)
    objets = [*ANNOTES, *MESURES, *DEV2, "sneakers"]
    with ProcessPoolExecutor(a.fils) as ex:
        T = dict(ex.map(preparer, [(o, a.reseau, tetes, a.n) for o in objets]))
    torch.save(T, a.sortie.with_suffix(".pt"))
    noms = [a.reseau, *tetes, *(f"{t}~" for t in tetes)]
    B, R = {o: tableau(T[o]) for o in objets}, {}
    appris = [o for o in objets if o not in ("minotaur", "sneakers")]
    essais = [[n] for n in noms] + [[a.reseau, n] for n in noms[1:]] + [[a.reseau, t, f"{t}~"] for t in tetes]
    for m in essais:
        col = [noms.index(x) for x in m]
        par = {o: perte(B[o], col, *apprendre([B[x] for x in appris if x != o], col)) for o in objets}
        r, c = apprendre([B[o] for o in appris], col)
        airs = {o: aire(-(x := (B[o][0][:, col].double() @ r).numpy())[(y := B[o][1].numpy() > 0)], -x[~y]) for o in objets}
        R["+".join(m)] = {"perte": par, "aire": airs, "poids": r.tolist(), "zero": c}
        moy = lambda d: np.mean([d[o] for o in appris])
        print(f"{'+'.join(m):16s} hors objet {moy(par):.4f}  aire {moy(airs):.4f} | minotaur {par['minotaur']:.3f} {airs['minotaur']:.3f} | sneakers {par['sneakers']:.3f} {airs['sneakers']:.3f} | poids " + " ".join(f"{x:.2f}" for x in r.tolist()) + f" zéro {c:+.2f}", flush=True)
    a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

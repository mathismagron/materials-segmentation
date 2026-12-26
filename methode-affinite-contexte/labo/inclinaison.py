"""Porte d'E085 : les cartes d'un même objet se contredisent-elles davantage là où la surface change le plus d'inclinaison d'une photo à l'autre ?

python -m labo.inclinaison <lecture> <rasters> [--decalage 0] [--objets a,b]
`lecture` : dossier de `labo.gpu`, une carte par pose. `rasters` : dossier de `labo.refs`, dont le rang 0 est la vue notée. Aucune étiquette n'est lue.

Pour deux poses d'un objet, les cellules qui montrent le même point sont rapprochées, puis les matières de l'une sont renommées au mieux d'après l'autre.
Un point est en désaccord si les deux matières diffèrent encore. On compte ces points par tiers d'écart d'inclinaison, puis, à inclinaison comparable, par tiers
d'écart des canaux de `texture()` et des canaux du reflet : si seul le reflet comptait, le relief de face ne servirait à rien."""

import argparse
from pathlib import Path

import numpy as np
import torch
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

from affinite_contexte.descripteurs import N_TEXTURE, TRANCHES
from labo.face import I_COS

I_TEXTURE = 2 + 2 * len(TRANCHES)
I_REFLET = I_TEXTURE + N_TEXTURE + len(TRANCHES)  # profil du reflet selon l'angle au miroir


def renommer(a, b):
    """Matières de `b` sous les numéros de `a` qu'elles recouvrent le mieux. Une matière sans pareille garde un numéro à part."""
    M = np.zeros((a.max() + 1, b.max() + 1))
    np.add.at(M, (a, b), 1)
    i, j = linear_sum_assignment(-M)
    noms = np.full(b.max() + 1, -1)
    noms[j] = i
    return noms[b]


def couples(vues):
    """Points vus par deux poses : [désaccord, écart d'inclinaison, écart de texture, écart du reflet]."""
    arbres, s = [cKDTree(v["P"]) for v in vues], []
    pas = [np.median(t.query(v["P"][:: max(1, len(v["P"]) // 2000)], k=2)[0][:, 1]) for t, v in zip(arbres, vues)]
    for a in range(len(vues)):
        for b in range(a + 1, len(vues)):
            A, B = vues[a], vues[b]
            d, i = arbres[b].query(A["P"][::5])
            ok = (d < 2 * pas[b]) & ((A["N"][::5] * B["N"][i]).sum(1) > 0.8)
            if ok.sum() < 200:
                continue
            x = {c: (A[c][::5][ok], B[c][i[ok]]) for c in ("e", "cos", "texture", "reflet")}
            e = lambda c: np.abs(x[c][0] - x[c][1]).mean(1)
            s.append(np.stack([x["e"][0] != renommer(*x["e"]), np.abs(x["cos"][0] - x["cos"][1]), e("texture"), e("reflet")], 1))
    return np.concatenate(s) if s else np.zeros((0, 4))


def tiers(faux, x):
    """Part de désaccord dans chaque tiers de `x`."""
    rang = np.argsort(np.argsort(x, kind="stable"), kind="stable") * 3 // max(len(x), 1)
    return np.array([faux[rang == k].mean() for k in range(3)])


def mesurer(s):
    """Rend trois lignes de trois parts : par inclinaison, puis par texture et par reflet en moyenne sur neuf classes d'inclinaison égales."""
    faux = s[:, 0]
    classe = np.argsort(np.argsort(s[:, 1], kind="stable"), kind="stable") * 9 // len(s)
    dans = lambda c: np.mean([tiers(faux[classe == k], s[classe == k, c]) for k in range(9)], 0)
    return np.stack([tiers(faux, s[:, 1]), dans(2), dans(3)])


def lire(lecture, rasters, cas, decalage):
    d = torch.load(Path(rasters) / f"{cas}__0.pt", weights_only=False)
    with np.load(Path(lecture) / f"{cas}.npz") as z:
        e = z["tous"][list(z["decalages"]).index(decalage)].astype(int)
    x = d["x"].float().numpy()
    ecart = lambda i, n: ((x[i:i + n] - x[i:i + n].mean(1, keepdims=True)) / (x[i:i + n].std(1, keepdims=True) + 1e-3)).T
    return {"P": d["P"].float().numpy(), "N": d["N"].float().numpy(), "e": e, "cos": x[I_COS], "texture": ecart(I_TEXTURE, N_TEXTURE), "reflet": ecart(I_REFLET, len(TRANCHES))}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("lecture", type=Path)
    p.add_argument("rasters", type=Path)
    p.add_argument("--decalage", type=float, default=0.0)
    p.add_argument("--objets", type=lambda x: x.split(","))
    a = p.parse_args()
    par, passe = {}, []
    for f in sorted(a.lecture.glob("*_p*_v8.npz")):
        par.setdefault(f.stem.rsplit("_", 2)[0], []).append(f.stem)
    print(f"{'part de points en désaccord, du tiers le plus proche au plus éloigné':70}{'inclinaison':>22}{'texture':>22}{'reflet':>22}")
    for o, cas in par.items():
        if len(cas) < 3 or a.objets and not any(o.startswith(x) for x in a.objets):
            continue
        V = [lire(a.lecture, a.rasters, c, a.decalage) for c in cas]
        s = couples(V)
        if len(s) < 1000:
            continue
        m = mesurer(s)
        K = np.mean([len(np.unique(v["e"])) for v in V])
        rapport = float(m[0, 2] / max(m[0, 0], 1e-3))
        print(f"{f'{o}, {len(cas)} poses, {len(s)} points, K moyen {K:.1f}':70}" + "".join(f"{' '.join(f'{v:.2f}' for v in l):>22}" for l in m), f"  rapport {rapport:.2f}", flush=True)
        if any(o.startswith(x) for x in ("sneakers", "moka_pot")):
            passe.append(rapport >= 1.5 and m[1, 2] > m[1, 0])
    print("PORTE :", "ouverte" if any(passe) else "fermée" if passe else "sans avis, ni sneakers ni moka_pot lus", "(fiche E085)")

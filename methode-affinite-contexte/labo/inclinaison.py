"""Porte d'E101 : les cartes d'un même objet se contredisent-elles davantage là où la surface change le plus d'inclinaison d'une photo à l'autre ?

python -m labo.inclinaison <lecture> <rasters> [--decalage 0] [--objets a,b]
python -m labo.inclinaison --tissus <rasters> <faces>
`lecture` : dossier de `labo.gpu`, une carte par pose (`rasters` : dossier de `labo.refs`, dont le rang 0 est la vue notée) ou par vue d'une scène tracée
de contrôle (`rasters` : le dossier donné à `--traces`). La première forme ne lit aucune étiquette, et la seconde non plus.

Pour deux poses d'un objet, les cellules qui montrent le même point sont rapprochées, puis les matières de l'une sont renommées au mieux d'après l'autre.
Un point est en désaccord si les deux matières diffèrent encore. On compte ces points par tiers d'écart d'inclinaison, puis, à inclinaison comparable, par tiers
d'écart des canaux de `texture()` et des canaux du reflet : si seul le reflet comptait, le relief de face ne servirait à rien.

`--tissus` compare sans réseau les canaux de relief actuels (`texture()`) à ceux de `labo.face`, sur les scènes de contrôle qui portent au moins deux
tissus. Il lit les étiquettes simulées et `recettes.jsonl`. Séparation : la chance que deux points de deux tissus, pris dans deux vues, s'écartent plus que
deux points d'un même tissu (0,5 : rien). Inclinaison : l'écart d'un même point d'une vue à l'autre, rapporté à l'écart entre deux tissus. Ce second chiffre
favorise `face` par construction quand deux vues consultent la même troisième : il ne vaut qu'avec le premier."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree
from scipy.stats import rankdata

from affinite_contexte.descripteurs import N_TEXTURE, TRANCHES
from labo import face
from labo.face import I_COS, N_BANDES
from labo.sim2.stockage import lire_lecture

I_TEXTURE = 2 + 2 * len(TRANCHES)
I_REFLET = I_TEXTURE + N_TEXTURE + len(TRANCHES)  # profil du reflet selon l'angle au miroir
MARGE = 0.02  # la porte des canaux demande à `face` ce gain de séparation sur `texture()` : à fixer dans la fiche E101 avant tout calcul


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
            i, j = points_communs(A, B, arbres[b], pas[b])
            if len(i) < 200:
                continue
            x = {c: (A[c][i], B[c][j]) for c in ("e", "cos", "texture", "reflet")}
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


def points_communs(A, B, arbre, pas):
    """Un point sur cinq de `A` et son voisin dans `B`, quand les deux vues montrent le même endroit de la surface."""
    d, i = arbre.query(A["P"][::5])
    ok = (d < 2 * pas) & ((A["N"][::5] * B["N"][i]).sum(1) > 0.8)
    return np.flatnonzero(ok) * 5, i[ok]


def lire(lecture, rasters, cas, decalage):
    f = Path(rasters) / f"{cas}__0.pt"
    d = lire_lecture(f if f.exists() else Path(rasters) / f"{cas}.pt")
    with np.load(Path(lecture) / f"{cas}.npz") as z:
        e = z["tous"][list(z["decalages"]).index(decalage)].astype(int)
    x = d["x"].float().numpy()
    ecart = lambda i, n: ((x[i:i + n] - x[i:i + n].mean(1, keepdims=True)) / (x[i:i + n].std(1, keepdims=True) + 1e-3)).T
    return {"P": d["P"].float().numpy(), "N": d["N"].float().numpy(), "e": e, "cos": x[I_COS], "texture": ecart(I_TEXTURE, N_TEXTURE), "reflet": ecart(I_REFLET, len(TRANCHES))}


def vues_de_controle(rasters, faces):
    """Par scène de contrôle à deux vues au moins : ses vues lues à huit photos, avec les canaux actuels et ceux de `face`."""
    for n, fs in face.scenes(rasters).items():
        if int(n) < 90000:
            continue
        V = [{"P": d["P"].float().numpy(), "N": d["N"].float().numpy(), "e": d["e"].numpy().astype(int), "cos": d["x"][I_COS].float().numpy(),
              "texture": d["x"][I_TEXTURE:I_TEXTURE + N_TEXTURE].float().numpy().T, "face": d["face"][:N_BANDES].numpy().T} for d in face.charger(fs, faces) if d["vues"] == 8]
        if len(V) > 1:
            yield int(n), V


def aire(plus, moins):
    """Chance qu'une valeur de `plus` dépasse une valeur de `moins`."""
    r = rankdata(np.r_[plus, moins])[: len(plus)]
    return float((r.sum() - len(plus) * (len(plus) + 1) / 2) / (len(plus) * len(moins)))


def tissus(scenes, fabriques, n=2000, graine=0):
    """`scenes` : [(numéro, vues)]. `fabriques` : {numéro: étiquettes qui sont des tissus}. Rend, par jeu de canaux, la séparation moyenne de deux tissus
    et l'écart d'un même point par tiers d'écart d'inclinaison, rapporté à l'écart entre deux tissus."""
    h = np.random.default_rng(graine)
    scenes = [(k, V) for k, V in scenes if len(fabriques.get(k, ())) > 1]
    if not scenes:
        return 0, {}
    sortie = {}
    for c in ("texture", "face"):
        echelle = np.concatenate([v[c] for _, V in scenes for v in V]).std(0) + 1e-3
        ecart = lambda x, y: (np.abs(x - y) / echelle).mean(1)
        aires, points, inclinaisons, entre = [], [], [], []
        for k, V in scenes:
            arbres = [cKDTree(v["P"]) for v in V]
            for i, A in enumerate(V):
                for j, B in enumerate(V):
                    if i == j:
                        continue
                    a, b = points_communs(A, B, arbres[j], np.median(arbres[j].query(B["P"][::7], k=2)[0][:, 1]))
                    points.append(ecart(A[c][a], B[c][b])), inclinaisons.append(np.abs(A["cos"][a] - B["cos"][b]))
                    for u in fabriques[k]:
                        for v in fabriques[k]:
                            ici, meme, autre = (np.flatnonzero(x["e"] == m) for x, m in ((A, u), (B, u), (B, v)))
                            if u == v or min(len(ici), len(meme), len(autre)) < 50:
                                continue
                            x = A[c][h.choice(ici, n)]
                            d = ecart(x, B[c][h.choice(autre, n)])
                            aires.append(aire(d, ecart(x, B[c][h.choice(meme, n)]))), entre.append(np.median(d))
        if not aires:
            return 0, {}
        points, inclinaisons = np.concatenate(points), np.concatenate(inclinaisons)
        rang = np.argsort(np.argsort(inclinaisons, kind="stable"), kind="stable") * 3 // len(points)
        sortie[c] = float(np.mean(aires)), [float(np.median(points[rang == t]) / np.median(entre)) for t in range(3)]
    return len(aires), sortie


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tissus", action="store_true", help="compare les canaux de relief sur les tissus des scènes de contrôle : <rasters> <faces>")
    p.add_argument("lecture", type=Path)
    p.add_argument("rasters", type=Path)
    p.add_argument("--decalage", type=float, default=0.0)
    p.add_argument("--objets", type=lambda x: x.split(","))
    a = p.parse_args()
    if a.tissus:
        rasters, faces = a.lecture, a.rasters
        f = next(x for x in (rasters / "recettes.jsonl", rasters.parent / "recettes.jsonl") if x.exists())
        T = {r["n"]: [k for k, m in enumerate(r.get("mats", ())) if m["substance"] == "tissu"] for r in map(json.loads, open(f, encoding="utf-8"))}
        nb, m = tissus(list(vues_de_controle(rasters, faces)), T)
        for c, (s, t) in m.items():
            print(f"{c:8} séparation de deux tissus {s:.3f} | même point d'une vue à l'autre, rapporté à l'écart entre tissus, du tiers le plus proche au plus éloigné en inclinaison "
                  + " ".join(f"{v:.2f}" for v in t))
        ouverte = nb >= 20 and m["face"][0] >= m["texture"][0] + MARGE and m["face"][1][2] < m["texture"][1][2]
        print("PORTE DES CANAUX :", "ouverte" if ouverte else "fermée" if nb >= 20 else "sans avis, moins de 20 comparaisons de tissus", f"({nb} comparaisons, fiche E101)")
        raise SystemExit
    par, passe, controle = {}, [], {}
    for f in sorted(a.lecture.glob("*_p*_v8.npz")):
        par.setdefault(f.stem.rsplit("_", 2)[0], []).append(f.stem)
    for f in sorted(a.lecture.glob("9*_*.npz")):
        controle.setdefault(f.stem.split("_")[0], []).append(f.stem)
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
    s = [couples([lire(a.lecture, a.rasters, c, a.decalage) for c in cas]) for cas in controle.values() if len(cas) > 1]
    s = np.concatenate(s) if s else np.zeros((0, 4))
    if len(s) >= 1000:  # les scènes de contrôle ont peu de vues chacune : leurs points se réunissent
        m = mesurer(s)
        rapport = float(m[0, 2] / max(m[0, 0], 1e-3))
        print(f"{f'contrôle, {len(controle)} scènes, {len(s)} points':70}" + "".join(f"{' '.join(f'{v:.2f}' for v in l):>22}" for l in m), f"  rapport {rapport:.2f}")
        passe.append(rapport >= 1.5 and m[1, 2] > m[1, 0])
    print("PORTE DES CARTES :", "ouverte" if any(passe) else "fermée" if passe else "sans avis, trop peu de points", "(fiche E101)")

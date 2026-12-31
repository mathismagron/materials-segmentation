"""E197 : toutes les fautes d'une chaîne, pixel par pixel, et leur cause. La feuille de route vers zéro faute.

    python -m labo.reel.budget_fautes <cartes> --pieces <pièces> [--mesures <mesures de labo.reunir> --trame <dossier>] --niveau -0.6 [--objets a,b] [--json r.json] [--fils 4]

`<cartes>/<objet>/3d`, `<pièces>/<objet>/3d`. Chaque groupe trouvé reçoit la matière qu'il recouvre le mieux (appariement un pour un). Un pixel rangé ailleurs est une faute, et une seule cause la porte :
- `bord` : la matière donnée est vraiment à moins de 1 mm. Le contour est décalé, rien n'est confondu
- `pièce` : la pièce qui porte ce pixel est faite surtout d'une autre matière. Aucune décision ne peut plus le sauver
- `avis` : la pièce est juste, et la cote moyenne va dans le mauvais sens : deux matières au-dessus du seuil, ou une même matière en dessous
- `décision` : la pièce est juste, la cote aussi, mais la réunion s'est trompée quand même
Les couples dont la vérité est douteuse (coque et film, doublure et semelle de `sneakers`, les trois finitions de la jarre) sont comptés à part, `douteux`.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage
from scipy.optimize import linear_sum_assignment

from labo.reel import zones

BORD_MM = 1.0
DOUTEUX = {"sneakers": ({"plastique_de_la_coque", "film_plastique"}, {"maille_de_doublure", "tissu_de_semelle"}),
           "d12_jarre": ({"terre_brute", "terre_mate"}, {"terre_mate", "terre_polie"}, {"terre_brute", "terre_polie"})}  # trois finitions d'une même terre : la règle du 2026-12-26 n'y voit qu'une matière (E130)
CAUSES = ("bord", "pièce", "avis", "décision", "douteux")


def apparier(C):
    """Matière de chaque groupe (0 : groupe en trop). `C` [matière, groupe], ligne 0 vide."""
    i, j = linear_sum_assignment(-C)
    v = np.zeros(C.shape[1], int)
    ok = C[i, j] > 0
    v[j[ok]] = i[ok]
    return v


def lire(objet, cartes, pieces):
    """Par vue : matière vraie, groupe, pièce de chaque pixel, et taille du pixel en mm."""
    from labo.reel.frontieres import pas_mm, raster_de, verite_pixels

    for f in sorted((cartes / objet / "3d").glob(f"{objet}_*_v8.npz")):
        d = raster_de(f.stem)
        with np.load(f) as z, np.load(pieces / objet / "3d" / f.name) as y:
            (h, w, q), (y0, x0) = (int(v) for v in z["forme"]), (int(v) for v in z["origine"])
            G = []
            for c, e in ((z["cellules"], z["e"]), (y["cellules"], y["e"])):
                g = np.zeros(h * w, np.int64)
                g[c.astype(np.int64)] = e.astype(np.int64) + 1
                G.append(g)
            if objet == "sneakers":
                c = np.sort(z["cellules"].astype(np.int64))
                G[0][c] = np.where(zones.cote(d["P"].float().numpy()) == -1, G[0][c], 0)
        g, p = (x.reshape(h, w).repeat(q, 0).repeat(q, 1) for x in G)
        m = np.zeros_like(g)
        v = verite_pixels(f.stem)[y0:y0 + h * q, x0:x0 + w * q]
        m[: v.shape[0], : v.shape[1]] = v
        m[(m == 255) | (g == 0)] = 0
        yield f.stem, m, g, p, pas_mm(d["P"].float().numpy(), np.sort(d["place"]["cellules"]), d["place"]["forme"]) / q


def cotes(objet, a):
    """(somme des cotes entre pièces, points par pièce), trame comprise, ou rien."""
    if not a.mesures:
        return None
    from labo.reunir import avec_trame

    f = next(Path(x) / f"{objet}.pt" for x in a.mesures if (Path(x) / f"{objet}.pt").exists())
    M = torch.load(f, weights_only=False)
    if a.trame:
        M = avec_trame(M, next(x for x in a.trame if (Path(x) / f"{objet}.npz").exists()), 1)
    return M["T"], M["n"]


def un(tache):
    objet, a = tache
    from labo.reel.couples_tetes import noms_de

    torch.set_num_threads(1)
    noms = noms_de(objet)
    pieces = next(Path(x) for x in a.pieces if (Path(x) / objet / "3d").exists())
    V = list(lire(objet, a.cartes, pieces))
    nm, ng, np_ = (max(int(x[k].max()) for x in V) + 1 for k in (1, 2, 3))
    C, D = np.zeros((nm, ng)), np.zeros((np_, nm))
    for _, m, g, p, _ in V:
        ok = m > 0
        np.add.at(C, (m[ok], g[ok]), 1), np.add.at(D, (p[ok], m[ok]), 1)
    de, majeure, total = apparier(C), D.argmax(1), C.sum()
    F = {}  # (matière, matière donnée ou 0, groupe) -> [bord, pièce, reste]
    P = {}  # les pièces fautives de chaque faute
    for _, m, g, p, mm in V:
        faux = (m > 0) & (de[g] != m)
        proche = np.zeros_like(faux)
        for k in np.unique(de[g][faux]):
            if k and (m == k).any():
                proche |= faux & (de[g] == k) & (ndimage.distance_transform_edt(m != k) * mm <= BORD_MM)
        impure = faux & ~proche & (majeure[p] != m)
        reste = faux & ~proche & ~impure
        for i, x in enumerate((proche, impure, reste)):
            c = np.stack([m[x], de[g[x]], g[x], p[x]], 1)
            u, n = np.unique(c, axis=0, return_counts=True)
            for (mv, md, gr, pi), k in zip(u.tolist(), n.tolist()):
                F.setdefault((mv, md, gr), [0, 0, 0])[i] += k
                if i == 2:
                    P.setdefault((mv, md, gr), {}).setdefault(pi, 0)
                    P[mv, md, gr][pi] += k
    T = cotes(objet, a)
    principal = C.argmax(1)
    pure = D.max(1) >= 0.8 * np.maximum(D.sum(1), 1)
    de_groupe = {}
    for _, _, g, p, _ in V:
        for q in np.unique(p[p > 0]):
            de_groupe.setdefault(int(q), np.zeros(ng))
            np.add.at(de_groupe[int(q)], g[p == q], 1)
    groupe = {q: int(x[1:].argmax()) + 1 for q, x in de_groupe.items() if x[1:].sum()}

    def cote(A, B):
        if T is None:
            return np.nan
        A, B = [x - 1 for x in A], [x - 1 for x in B if x not in A]
        n = float(T[1][A].sum() * T[1][B].sum()) if A and B else 0
        return float(T[0][np.ix_(A, B)].sum() / n) if n else np.nan

    R, ari = [], zones.ari_table(C[1:][:, C.sum(0) > 0][C[1:].sum(1) > 0])
    for (mv, md, gr), (b, pi, re) in F.items():
        coupee = md == 0 or md != mv and principal[mv] != gr
        fautives = [q for q in P.get((mv, md, gr), {}) if pure[q] and groupe.get(q) == gr]  # rangées là tout entières : une grosse pièce juste dont trois pixels débordent n'explique rien
        autres = [q for q, x in groupe.items() if x == gr and md and majeure[q] == md and pure[q]]
        siennes = [q for q, x in groupe.items() if x == principal[mv] and majeure[q] == mv and pure[q]] if principal[mv] != gr else []
        avec, chez = cote(fautives, autres), cote(fautives, siennes)
        seuil = -a.niveau
        mauvais = (np.isfinite(avec) and avec > seuil) or (np.isfinite(chez) and chez < seuil)
        noms_ = {noms.get(mv, str(mv)), noms.get(md, "")}
        douteux = noms_ in DOUTEUX.get(objet, ())
        X = C.copy()
        k = b + pi + re
        juste = int(np.flatnonzero(de == mv)[0]) if (de == mv).any() else 0
        X[mv, gr] -= k
        X[mv, juste] += k
        parts = dict.fromkeys(CAUSES, 0.0)
        if douteux:
            parts["douteux"] = k / total
        else:
            parts |= {"bord": b / total, "pièce": pi / total}
            parts["avis" if mauvais or not np.isfinite(avec) and not np.isfinite(chez) else "décision"] = re / total
        R.append({"objet": objet, "matiere": noms.get(mv, str(mv)), "donnee": noms.get(md, "rien, groupe en trop") if md else "rien, groupe en trop", "sorte": "coupée" if coupee and md == 0 else "réunie", "aire": k / total, "gain_ari": zones.ari_table(X[1:][:, X.sum(0) > 0][X[1:].sum(1) > 0]) - ari,
                  "cote_avec": avec, "cote_chez_soi": chez, **parts})
    pur = sum(D[q].max() for q in range(np_)) / max(D.sum(), 1)
    return objet, {"ari": ari, "faux": 1 - sum(C[de[g], g] for g in range(ng) if de[g]) / total, "plafond_aire": pur, "fautes": sorted(R, key=lambda r: -r["aire"])}


def dire(T, combien):
    print(f"{'objet':18s}{'faux':>7s}" + "".join(f"{c:>10s}" for c in CAUSES) + "   part de la surface jugée, en %      pièces pures à")
    S = dict.fromkeys(CAUSES, 0.0)
    for o, r in T.items():
        x = {c: sum(f[c] for f in r["fautes"]) for c in CAUSES}
        for c in CAUSES:
            S[c] += x[c] / len(T)
        print(f"{o:18s}{100 * r['faux']:7.2f}" + "".join(f"{100 * x[c]:10.2f}" for c in CAUSES) + f"{'':38s}{100 * r['plafond_aire']:.1f}")
    print(f"{'moyenne':18s}{100 * sum(S.values()):7.2f}" + "".join(f"{100 * S[c]:10.2f}" for c in CAUSES))
    L = sorted((f for r in T.values() for f in r["fautes"]), key=lambda f: -f["aire"])
    print(f"\n{'objet':16s} {'matière':24s} {'donnée comme':24s} {'aire %':>7s} {'ARI':>7s}  {'bord':>6s} {'pièce':>6s} {'avis':>6s} {'déc.':>6s}   cote avec l'autre, chez soi")
    for f in L[:combien]:
        print(f"{f['objet']:16s} {f['matiere'][:24]:24s} {f['donnee'][:24]:24s} {100 * f['aire']:7.2f} {f['gain_ari']:+7.3f}  " + " ".join(f"{100 * f[c]:6.2f}" for c in CAUSES[:4]) + f"   {f['cote_avec']:+5.1f} {f['cote_chez_soi']:+5.1f}" + ("  douteux" if f["douteux"] else ""), flush=True)


def principal(argv=None):
    from labo.reel.bilan_cartes import TOUS

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cartes", type=Path)
    p.add_argument("--pieces", nargs="+", required=True)
    p.add_argument("--mesures", nargs="*")
    p.add_argument("--trame", nargs="*")
    p.add_argument("--niveau", type=float, required=True)
    p.add_argument("--objets", type=lambda t: t.split(","), default=TOUS)
    p.add_argument("--combien", type=int, default=60)
    p.add_argument("--json", type=Path)
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args([f" {x}" if x[:1] == "-" and x[1:2].isdigit() else x for x in argv] if argv else argv)
    assert not {"straw_hat", "obj_16_friends_cup", "obj_18_fabric_hat"} & set(a.objets) and not any(o[:1] == "e" and o[1:3].isdigit() for o in a.objets), "preuve ou juge gardé"
    with ProcessPoolExecutor(a.fils) as ex:
        T = dict(ex.map(un, [(o, a) for o in a.objets]))
    dire(T, a.combien)
    if a.json:
        a.json.write_text(json.dumps(T, indent=1, ensure_ascii=False, default=float), encoding="utf-8")


if __name__ == "__main__":
    principal()

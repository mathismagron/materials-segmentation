"""E105 : combien vaut chaque avis, réseaux et têtes visuelles, quand on les additionne ? Somme pondérée des log-cotes, apprise sur de vrais objets et `dev2`, un objet laissé de côté à chaque fois.

    python -m labo.reel.empiler <sortie.json> --reseaux P1 N t13 --tetes s1=<dossier de tete_visuelle decrire>[+<dossier>] [...] [--essais "P1" "P1+s1" "P1+N+t13+s1"]

S = somme(poids x log-cote) - zéro, poids positifs. `minotaur` n'entre jamais dans l'apprentissage des poids : il se lit à la fin.
La perte est celle de `labo.reel.caler` : chaque objet pèse autant, et dans un objet autant « même » et « autre », puis autant chaque couple de matières.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations_with_replacement
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from labo.reel.avis import ANNOTES, DEV2, MESURES, S

RETRAIT = 1e-3  # poids tirés vers zéro : deux avis presque identiques se partagent la confiance


def lecture_de(objet, reseau):
    return S / "eval" / (f"mesures/{reseau}/vue" if objet in MESURES else f"dev2g/{reseau}" if objet in DEV2 else f"c1_{reseau}/vue")


def cote_reseau(objet, reseau, cas, dossier=None):
    """Log-cotes entières d'un réseau entre ses appuis, et ces appuis (les mêmes pour tous : ils ne dépendent que du nombre de cellules)."""
    from labo.pyramide import melanger, par_niveau, reprendre

    la, ia, _ = reprendre((dossier or lecture_de(objet, reseau)) / "lectures" / f"{cas}.pt")
    s = melanger(par_niveau(la, len(ia)), {"entier": 1})
    return (s + s.T) / 2, np.asarray(ia)


def cote_tete(dossiers, cas, ia):
    """Log-cotes d'une tête, ou moyenne à poids égaux de plusieurs graines (`dossier+dossier`)."""
    from labo.surface import second_avis

    ds = dossiers.split("+")
    return sum(second_avis(d, cas, torch.as_tensor(ia)).float() for d in ds) / len(ds)


def paires(tache):
    """Par couple de matières : les log-cotes de chaque avis [avis, paires] d'un objet."""
    from labo.reel.cotes import verite_de
    from labo.reel.zones import cote

    torch.set_num_threads(2)
    objet, reseaux, tetes, n = tache
    refs, T, h = S / "e102/refs", {}, np.random.default_rng(0)
    for f in sorted((lecture_de(objet, reseaux[0]) / "lectures").glob(f"{objet}_*_v8.pt")):
        A, ia = [], None
        for r in reseaux:
            s, i = cote_reseau(objet, r, f.stem)
            assert ia is None or np.array_equal(i, ia), f"{r} : appuis différents sur {f.stem}"
            ia = i
            A.append(s.float())
        A += [cote_tete(d, f.stem, ia) for d in tetes]
        e, noms = verite_de(f.stem, torch.load(refs / f"{f.stem}__0.pt", weights_only=False))
        e = e[ia]
        if objet == "sneakers":  # la zone de contrôle ne se lit jamais ici
            e = np.where(cote(torch.load(refs / f"{f.stem}__0.pt", weights_only=False)["P"].float().numpy()[ia]) == -1, e, -1)
        ms = [m for m in np.unique(e[e > 0]) if (e == m).sum() >= 8]
        for m, k in combinations_with_replacement(ms, 2):
            i, j = h.choice(np.flatnonzero(e == m), n), h.choice(np.flatnonzero(e == k), n)
            T.setdefault((int(m), int(k)), []).append(torch.stack([a[i, j] for a in A]))
    return objet, {(noms[m], noms[k]): torch.cat(x, 1) for (m, k), x in T.items()}


def tableau(T):
    """Un objet en (X [paires, avis], même ?, poids de somme 1)."""
    X, y, w = [], [], []
    for sorte in (True, False):
        couples = [x for (a, b), x in T.items() if (a == b) == sorte]
        for x in couples:
            X.append(x.T)
            y.append(torch.full((x.shape[1],), float(sorte)))
            w.append(torch.full((x.shape[1],), 1 / len(couples) / x.shape[1]))
    w = torch.cat(w)
    return torch.cat(X), torch.cat(y), w / w.sum()


def apprendre(objets, colonnes, pas=60):
    """Poids positifs et zéro de perte minimale (convexe, L-BFGS sur la racine des poids). Un objet d'une seule matière compte pour moitié : il n'a que des paires « même matière », et tirerait le zéro (E130)."""
    X, y = (torch.cat([o[i] for o in objets]) for i in range(2))
    w = torch.cat([o[2] * (0.5 if o[1].min() == o[1].max() else 1.0) for o in objets])
    X, w = X[:, colonnes].double(), w.double() / w.double().sum()
    r = torch.full((len(colonnes),), (1 / len(colonnes)) ** 0.5, dtype=torch.double, requires_grad=True)
    c = torch.zeros((), dtype=torch.double, requires_grad=True)
    opt = torch.optim.LBFGS([r, c], max_iter=pas, line_search_fn="strong_wolfe")

    def tour():
        opt.zero_grad()
        p = (w * F.binary_cross_entropy_with_logits(X @ r**2 - c, y.double(), reduction="none")).sum() + RETRAIT * (r**4).sum()
        p.backward()
        return p

    opt.step(tour)
    return (r**2).detach(), float(c)


def perte(o, colonnes, r, c):
    X, y, w = o
    return float((w * F.binary_cross_entropy_with_logits(X[:, colonnes].double() @ r - c, y.double(), reduction="none")).sum())


HORS_REGLE = ("d12_jarre",)  # sa vérité sépare trois finitions d'une même terre, contre la règle du 2026-12-26 : lue à part, jamais pour régler (E130)
CLAIRS = ("tissu_de_la_tige", "tissu_du_talon", "lacet", "maille_ajouree", "daim_synthetique"), ("plastique_de_la_coque", "mousse", "film_plastique")


def clairs(T, colonnes, r, c):
    """Les couples qui décident de `sneakers` (zone de réglage) : tissus clairs entre eux, plastiques et mousse entre eux. Log-cote moyenne, celle des mêmes matières, et aire par couple."""
    from labo.visuel import aire

    S = {k: (r.float() @ x[colonnes] - c).numpy() for k, x in T.items()}
    memes = {a: v for (a, b), v in S.items() if a == b}
    autres = {k: v for k, v in S.items() if k[0] != k[1] and any(set(k) <= set(g) for g in CLAIRS)}
    return {"cote": float(np.mean([v.mean() for v in autres.values()])), "meme": float(np.mean([memes[m].mean() for g in CLAIRS for m in g if m in memes])),
            "aire": float(np.mean([aire(-np.concatenate([memes[a], memes[b]]), -v) for (a, b), v in autres.items()])), "couples": {f"{a}|{b}": round(float(v.mean()), 2) for (a, b), v in autres.items()}}


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--reseaux", nargs="+", required=True)
    p.add_argument("--tetes", nargs="*", default=[])
    p.add_argument("--essais", nargs="+", required=True)
    p.add_argument("--n", type=int, default=150)
    p.add_argument("--fils", type=int, default=5)
    p.add_argument("--regler_sneakers", action="store_true", help="la zone de réglage de `sneakers` compte aussi dans l'apprentissage des poids, comme un objet de plus (E111)")
    a = p.parse_args()
    tetes = dict(x.split("=", 1) for x in a.tetes)
    noms = [*a.reseaux, *tetes]
    objets = [*ANNOTES, *MESURES, *DEV2, "sneakers"]
    # les paires tirées ne dépendent que des avis : elles se gardent à côté de la sortie
    cle = {"noms": noms, "dossiers": list(tetes.values()), "n": a.n, "objets": objets}
    cache = a.sortie.with_suffix(".pt")
    garde = torch.load(cache, weights_only=False) if cache.exists() else {}
    if garde.get("cle") == cle:
        T = garde["T"]
    else:
        with ProcessPoolExecutor(a.fils) as ex:
            T = dict(ex.map(paires, [(o, a.reseaux, list(tetes.values()), a.n) for o in objets]))
        torch.save({"cle": cle, "T": T}, cache)
    B = {o: tableau(T[o]) for o in objets}
    appris, R = [o for o in objets if o not in ("minotaur", *HORS_REGLE) and (o != "sneakers" or a.regler_sneakers)], {}
    for essai in a.essais:
        col = [noms.index(x) for x in essai.split("+")]
        r, c = apprendre([B[o] for o in appris], col)
        par = {}
        for dehors in appris:
            par[dehors] = perte(B[dehors], col, *apprendre([B[o] for o in appris if o != dehors], col))
        par |= {o: perte(B[o], col, r, c) for o in HORS_REGLE}
        cotes = {o: {f"{k[0]}|{k[1]}": float((r.float() @ x[col] - c).mean()) for k, x in T[o].items()} for o in ("minotaur", "Shoe", "sneakers")}
        R[essai] = {"poids": dict(zip(essai.split("+"), r.tolist())), "zero": c, "perte_hors": float(np.mean([v for o, v in par.items() if o not in HORS_REGLE])), "par_objet": par, "minotaur": perte(B["minotaur"], col, r, c), "sneakers": perte(B["sneakers"], col, r, c), "clairs": clairs(T["sneakers"], col, r, c), "cotes": cotes}
        v = R[essai]
        print(f"{essai:32s} hors objet {v['perte_hors']:.4f}  minotaur {v['minotaur']:.3f}  sneakers {v['sneakers']:.3f}, couples clairs {v['clairs']['cote']:+.2f} (même matière {v['clairs']['meme']:+.2f}, aire {v['clairs']['aire']:.3f})  zéro {c:+.2f}  " + " ".join(f"{n} {x:.2f}" for n, x in v["poids"].items()))
        print("     " + "  ".join(f"{k.split('|')[0][:6]}|{k.split('|')[1][:6]} {x:+.1f}" for k, x in cotes["minotaur"].items()), flush=True)
    a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

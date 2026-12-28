"""E118 : apprendre la décision par région (`labo.regions`) sur les objets annotés, chaque objet laissé de côté à son tour, puis faire les cartes.

    python -m labo.reel.regler_regions preparer <dossier> --reseaux t13 M1 --tetes tetes=<avis>+<avis> [...] [--tau 0] [--objets a,b]
        Par objet : la log-cote de chaque avis entre 3 000 points de la surface, toutes vues réunies, et la matière de ces points. Aucun réglage n'y entre.
    python -m labo.reel.regler_regions apprendre <dossier> <sortie.json> --reglages <empiler.json> --essai "t13+M1+tetes" [--regles somme monotone] [--regler_sneakers]
        Régions fines d'après la somme d'E105, puis la règle entre régions. Témoins : la partition d'avant à son meilleur décalage commun, et la même règle sans l'écart propre.
    python -m labo.reel.regler_regions cartes <dossier> <regles.json> <sortie> --regle <nom> [--decalages 0] [--objets ...]
        Cartes 3D par vue au format de `labo.surface`, notées comme dans `labo.reel.pile`.

`sneakers` : seuls les points de la zone de réglage ont une matière ici. `minotaur` n'entre jamais dans l'apprentissage.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from labo import regions as G
from labo.reel.avis import ANNOTES, DEV2, MESURES, S, noter
from labo.reel.empiler import cote_reseau, cote_tete, lecture_de
from labo.reel.regle import ajuster, perte
from labo.reel.zones import ari_table, cote, table

TOUS = (*ANNOTES, *MESURES, "sneakers", "plate", *DEV2)
PURE_REGION = 0.8


def en_parallele(f, taches, fils):
    if fils < 1:  # les tests : un fils né après un premier calcul de torch se bloque
        return list(map(f, taches))
    with ProcessPoolExecutor(fils) as ex:
        return list(ex.map(f, taches))


def vues(objet, reseaux, tetes):
    """Les vues d'un objet (`labo.surface.vue`) avec la log-cote de chaque avis, sous la clé `S_<nom>`."""
    from labo.reel.pile import refs_de
    from labo.surface import vue

    lecture = lecture_de(objet, reseaux[0])
    cas = sorted(f.stem for f in (lecture / "lectures").glob(f"{objet}_*_v8.pt"))
    V = []
    for c in cas:
        v = vue(lecture, refs_de(objet), c)
        for r in reseaux:
            x, ia = cote_reseau(objet, r, c)
            assert np.array_equal(ia, v["ia"]), (r, c)
            v[f"S_{r}"] = x.float()
        for t, d in tetes.items():
            v[f"S_{t}"] = cote_tete(d, c, v["ia"]).float()
        V.append(v)
    return cas, V


def preparer_un(tache):
    from labo.reel.cotes import verite_de
    from labo.surface import nappe

    objet, reseaux, tetes, tau, sortie = tache
    torch.set_num_threads(3)
    f = sortie / f"{objet}.pt"
    if f.exists():
        return objet
    cas, V = vues(objet, reseaux, tetes)
    noms_avis = [*reseaux, *tetes]
    P, N, pas, pool, s = nappe(V, [f"S_{n}" for n in noms_avis], tau=tau)
    E, noms = [], None
    for c, v in zip(cas, V):
        e, noms = verite_de(c, torch.load(S / "e102/refs" / f"{c}__0.pt", weights_only=False))
        E.append(np.where(e > 0, e, -1)[v["ia"]])
    e = np.array([E[k][i] for k, i in pool])
    if objet == "sneakers":
        e = np.where(cote(P) == -1, e, -1)
    torch.save({"P": P, "N": N, "pas": pas, "pool": pool, "cellules": int(np.mean([v["n"] for v in V])), "avis": noms_avis, "S": torch.stack([s[f"S_{n}"] for n in noms_avis]).half(), "e": e, "noms": noms}, f)
    return objet


def regions_de(d, membres, r, marge=0.8):
    """Régions fines d'après la somme pesée des avis, puis cote moyenne de chaque avis entre régions. `marge` négative ou nulle : l'ancienne surdécoupe."""
    col = [d["avis"].index(m) for m in membres]
    Sk = d["S"][col].float()
    somme = sum(r["poids"][m] * Sk[i] for i, m in enumerate(membres)) - r["zero"]
    reg = G.surdecouper(somme, d["P"], d["cellules"], marge, brute=marge <= 0)
    R = [G.resumer(x, reg) for x in Sk]
    return reg, np.stack([x[0] for x in R]), R[0][1], G.resumer(somme, reg)[0]


def couples(d, reg, R, n):
    """(X [couples, 2 K], même matière, poids de somme 1) entre régions dont la matière est sûre."""
    m = np.zeros(len(n), int)
    for k in range(len(n)):
        e = d["e"][reg == k]
        e = e[e > 0]
        if len(e) >= max(3, 0.3 * n[k]):
            v, c = np.unique(e, return_counts=True)
            m[k] = v[c.argmax()] if c.max() >= PURE_REGION * len(e) else 0
    X = G.indices(R)
    i, j = np.triu_indices(len(n), 1)
    ok = (m[i] > 0) & (m[j] > 0)
    i, j = i[ok], j[ok]
    y, w = (m[i] == m[j]).astype(float), n[i] * n[j]
    for v in (0, 1):
        if (y == v).any():
            w[y == v] /= w[y == v].sum()
    return torch.as_tensor(X[i, j]), torch.as_tensor(y), torch.as_tensor(w / max(w.sum(), 1e-9)), m


def ari(d, etiquettes):
    g = d["e"] > 0
    C = table(d["e"][g], etiquettes[g])[0]
    return ari_table(C), int((C.sum(0) > 0.01 * C.sum()).sum())


def lire_objet(tache):
    f, membres, r, marge = tache
    torch.set_num_threads(2)
    d = torch.load(f, weights_only=False)
    reg, R, n, base = regions_de(d, membres, r, marge)
    X, y, w, m = couples(d, reg, R, n)
    return f.stem, {"d": {k: d[k] for k in ("e", "P", "noms")}, "reg": reg, "R": R, "n": n, "base": base, "paires": (X.double(), y.double(), w.double()), "plafond": ari(d, reg)[0],
                    "pures": float(np.sum(n[m > 0]) / n.sum())}


def apprendre(a):
    r = json.loads(a.reglages.read_text(encoding="utf-8"))[a.essai]
    membres = a.essai.split("+")
    O = dict(en_parallele(lire_objet, [(f, membres, r, a.marge) for f in sorted(a.dossier.glob("*.pt"))], a.fils))
    K, decalages = len(membres), [-1.5, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.5]
    ecole = [o for o in O if o not in ("minotaur", "plate") and (o != "sneakers" or a.regler_sneakers) and len(O[o]["paires"][1])]
    avant = {"regle": "somme", "parametres": [[1.0, 0.0], [0.0]]}  # la partition d'avant : la cote réunie seule
    noter_objet = lambda o, regle, R, ds: [ari(O[o]["d"], g[O[o]["reg"]]) for g in G.reunir(regle, R, O[o]["n"], ds)]
    lignes = {"avant": {o: noter_objet(o, avant, O[o]["base"][None], decalages) for o in O}}
    regles = {}
    for nom in a.regles:
        for sorte, col in (("cote", list(range(K))), ("cote et écart", list(range(2 * K))), ("écart", list(range(K, 2 * K)))):
            cle = f"{nom}, {sorte}"
            P = {o: (O[o]["paires"][0][:, col], *O[o]["paires"][1:]) for o in O}
            faire = lambda objets: {"regle": nom, "colonnes": col, "membres": membres, "parametres": [t.tolist() for t in ajuster(nom, [P[x] for x in objets], len(col))]}
            tout, dehors, T = faire(ecole), {}, {}
            for o in O:
                x = faire([y for y in ecole if y != o]) if o in ecole else tout
                if len(P[o][1]):
                    dehors[o] = float(perte(nom, [torch.tensor(t, dtype=torch.double) for t in x["parametres"]], P[o]))
                T[o] = noter_objet(o, x, O[o]["R"], decalages)
            regles[cle] = {**tout, "reglages": r, "marge": a.marge, "essai": a.essai, "perte_hors": float(np.mean([dehors[o] for o in ecole])), "par_objet": dehors}
            lignes[cle] = T
    ordre = [o for o in TOUS if o in O]
    print("régions fines, plafond d'ARI : " + "  ".join(f"{o[:9]} {O[o]['plafond']:.2f} ({len(O[o]['n'])})" for o in ordre))
    print(f"{'règle entre régions':28s} {'perte':>6s} {'déc.':>5s} {'moyenne':>8s}" + "".join(f"{o[:9]:>13s}" for o in ordre))
    for cle, T in lignes.items():
        m = [np.mean([T[o][i][0] for o in ecole]) for i in range(len(decalages))]
        i = int(np.argmax(m))
        for k in sorted({i, decalages.index(0.0)}):
            print(f"{cle:28s} {regles.get(cle, {}).get('perte_hors', float('nan')):6.3f} {decalages[k]:5.2f} {m[k]:8.3f}" + "".join(f"{T[o][k][0]:8.3f} ({T[o][k][1]:2d})" for o in ordre), flush=True)
        if cle in regles:
            regles[cle]["decalage"] = decalages[i]
    a.sortie.write_text(json.dumps(regles, indent=1, ensure_ascii=False), encoding="utf-8")


def carte_un(tache):
    from labo.reel import zones
    from labo.reel.pile import ZONES
    from labo.surface import ecrire

    f, regle, sortie, decalages = tache
    torch.set_num_threads(2)
    objet, d = f.stem, torch.load(f, weights_only=False)
    reg, R, n, _ = regions_de(d, regle["membres"], regle["reglages"], regle["marge"])
    premier = regle["membres"][0]
    cas, V = vues(objet, [premier], {})
    T = []
    for x, g in zip(decalages, G.reunir(regle, R, n, decalages)):
        s = sortie / f"d{x:g}" / objet
        (s / "3d").mkdir(parents=True, exist_ok=True)
        ecrire(V, cas, objet, s / "3d", x, partage=(d["P"], d["N"], g[reg], d["pas"]))
        if objet in ZONES:
            z = zones.noter(objet, s / "3d", ZONES[objet])["principale"]
            T.append((x, objet, z["ari"] if objet != "plate" else 1 - z["detachee"], z["groupes"]))
        else:
            T.append((x, objet, *noter(objet, s)))
        (s / "note.txt").write_text(f"{T[-1][2]} {T[-1][3]}")
    return T


def cartes(a):
    regle = json.loads(a.regles.read_text(encoding="utf-8"))[a.regle]
    fs = [f for f in sorted(a.dossier.glob("*.pt")) if not a.objets or f.stem in a.objets.split(",")]
    ds = [float(x) for x in a.decalages.split(",")] if a.decalages else [regle["decalage"]]
    T = {(x, o): (s, k) for L in en_parallele(carte_un, [(f, regle, a.sortie, ds) for f in fs], a.fils) for x, o, s, k in L}
    for x in ds:
        print(f"{a.regle} décalage {x:+.2f}  " + "  ".join(f"{o[:9]} {T[x, o][0]:.3f} ({T[x, o][1]:.0f})" for o in TOUS if (x, o) in T), flush=True)


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    b = s.add_parser("preparer")
    b.add_argument("dossier", type=Path)
    b.add_argument("--reseaux", nargs="+", required=True)
    b.add_argument("--tetes", nargs="*", default=[])
    b.add_argument("--tau", type=float, default=0.0)
    b.add_argument("--objets")
    c = s.add_parser("apprendre")
    c.add_argument("dossier", type=Path)
    c.add_argument("sortie", type=Path)
    c.add_argument("--reglages", type=Path, required=True)
    c.add_argument("--essai", required=True)
    c.add_argument("--regles", nargs="+", default=["somme", "monotone"])
    c.add_argument("--marge", type=float, default=0.8, help="surdécoupe : écart relatif en dessous duquel deux points restent ensemble. 0 : l'ancienne")
    c.add_argument("--regler_sneakers", action="store_true")
    d = s.add_parser("cartes")
    d.add_argument("dossier", type=Path)
    d.add_argument("regles", type=Path)
    d.add_argument("sortie", type=Path)
    d.add_argument("--regle", required=True)
    d.add_argument("--decalages")
    d.add_argument("--objets")
    for x in (b, c, d):
        x.add_argument("--fils", type=int, default=5)
    a = p.parse_args()
    if a.commande == "preparer":
        a.dossier.mkdir(parents=True, exist_ok=True)
        tetes = dict(x.split("=", 1) for x in a.tetes)
        objets = a.objets.split(",") if a.objets else TOUS
        with ProcessPoolExecutor(a.fils) as ex:
            for o in ex.map(preparer_un, [(o, a.reseaux, tetes, a.tau, a.dossier) for o in objets]):
                print(o, flush=True)
    else:
        {"apprendre": apprendre, "cartes": cartes}[a.commande](a)


if __name__ == "__main__":
    principal()

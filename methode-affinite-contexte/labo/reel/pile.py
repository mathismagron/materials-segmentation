"""E105 : les cartes 3D d'une pile d'avis réglée par `labo.reel.empiler`, notées.

    python -m labo.reel.pile <empiler.json> <sortie> --essais "P1+s1" ["P1+N+s1+s2" ...] --tetes s1=<dossier> s2=<dossier> [--objets moka_pot,dev2]

Le premier réseau de l'essai donne les régions. `s1~` : la tête `s1`, descriptions moyennées sur les vues avant de comparer (`labo.reel.moyenner`, qui en donne les poids). S = somme(poids x log-cote) - zéro, ou la règle écrite par `labo.reel.regle`, partition au décalage 0, ou à chaque `--decalages` (dossier `<essai>@<décalage>`). `sneakers` se note sur sa seule zone de réglage, et `plate` par la part de surface restée d'un seul tenant (`labo.reel.zones`). `straw_hat` demande `--preuve_finale`, une seule fois, à la fin.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from labo.reel.avis import DEV2, MESURES, OBJETS, S, noter
from labo.reel.empiler import cote_reseau, cote_tete, lecture_de
from labo.reel.regle import appliquer


SANS_NOTE = ("sneakers", "plate", "straw_hat")
ZONES = {"sneakers": "reglage", "plate": "tout"}  # `sneakers` : l'ARI de la zone de réglage seule. `plate` : la part de surface restée d'un seul tenant


def refs_de(objet):
    return S / "eval" / ("mesures/refs" if objet in MESURES else "dev2_refs" if objet in DEV2 else "reel_refs" if objet in SANS_NOTE else "reel_refs_dev")


def un_objet(tache):
    """Tous les essais et tous les niveaux d'un objet : ses vues ne se lisent et ne se réunissent qu'une fois."""
    from affinite_contexte.partition import appuis_min
    from labo.bords import avis_cellules
    from labo.consensus import NIVEAUX, absorber, reporter
    from labo.consensus import reunir as consensus
    from labo.pyramide import deux_matrices
    from labo.reel.moyenner import cote_moyenne, vecteurs
    from labo.surface import BORNE, PURE, ecrire, nappe, vue

    torch.set_num_threads(3)
    objet, essais, tetes, sortie, pure, lectures, refs, note, decalages, tau, fins, points, graine, tirages, miettes = tache
    dossier_de = lambda e, x: sortie / (f"{e}@{x:g}" if x else e).replace("|", "_") / objet
    lue = lambda d: tuple(float(x) for x in (d / "note.txt").read_text().split())
    a_faire = {e: [x for x in decalages if not (dossier_de(e, x) / "note.txt").exists()] for e in essais}
    lecture = lambda n: lectures / n if lectures else lecture_de(objet, n)
    membres = {e: r.get("membres") or e.split("+") for e, r in essais.items()}
    essais_ = {e: r for e, r in essais.items() if a_faire[e]}
    V, cas, biais, autres = [], [], {}, {}
    if essais_:
        premier = next(iter(membres.values()))[0]
        assert all(m[0] not in tetes for m in membres.values()), "le premier membre doit être un réseau"
        cas = sorted(f.stem for f in (lecture(premier) / "lectures").glob(f"{objet}_*_v8.pt"))
    for c in cas:
        v, avis = vue(lecture(premier), refs or refs_de(objet), c), {}
        for n in dict.fromkeys(n for e in essais_ for n in membres[e]):
            if n[-1] == "~":  # E129 : la description se moyenne d'abord sur les vues, la cote se lit ensuite sur la surface
                v[f"Z|{n}"], biais[n] = vecteurs(tetes[n[:-1]], c, v["ia"])
                avis[n] = cote_tete(tetes[n[:-1]], c, v["ia"]) if fins else None
            elif n in tetes:
                avis[n] = cote_tete(tetes[n], c, v["ia"])
            else:
                x, ia = cote_reseau(objet, n, c, lecture(n))
                assert np.array_equal(ia, v["ia"]), (n, c)
                avis[n] = x.float()
        for e, r in essais_.items():
            if "regle" in r:  # une règle de `labo.reel.regle` (E116) au lieu de la somme
                p, X = [torch.tensor(t) for t in r["parametres"]], [avis[n] for n in membres[e]]
                s = torch.cat([appliquer(r["regle"], p, torch.stack([x[i:i + 500] for x in X], -1).float()) for i in range(0, len(X[0]), 500)])
            else:
                s = sum(r["poids"][n] * avis[n] for n in membres[e] if n[-1] != "~") - r["zero"]
                if fins:  # les bords se décident dans une vue : la cote de cette vue seule
                    v[f"F|{e}"] = (s + sum(r["poids"][n] * avis[n] for n in membres[e] if n[-1] == "~")).clamp(-BORNE, BORNE)
            v[f"S|{e}"] = s.clamp(-BORNE, BORNE)
        V.append({k: x for k, x in v.items() if k != "S"})
    if essais_:
        def tirer(graine):
            """Points de la surface et cote de chaque essai entre eux."""
            P, N, pas, pool, s = nappe(V, [f"S|{e}" for e in essais_], points=points, graine=graine, tau=tau, valeurs=[f"Z|{n}" for n in biais])
            for e, r in essais_.items():
                for n in (n for n in membres[e] if n[-1] == "~"):
                    s[f"S|{e}"] = s[f"S|{e}"] + r["poids"][n] * cote_moyenne(s[f"Z|{n}"], biais[n])
                s[f"S|{e}"] = s[f"S|{e}"].clamp(-BORNE, BORNE)
            return P, N, pas, pool, s

        P, N, pas, pool, s = tirer(graine)
        mini = appuis_min(len(pool), int(np.mean([v["n"] for v in V])))
    L = []
    for e in essais:
        if a_faire[e]:
            bords = [(v.get(f"F|{e}", v[f"S|{e}"]), [(essais[e]["poids"][n] * p, z, b) for n in membres[e] if n.rstrip("~") in tetes for p, z, b in avis_cellules(tetes[n.rstrip("~")], c)]) for c, v in zip(cas, V)] if fins else None
            if tirages > 1:  # E138 : plusieurs tirages et trois niveaux voisins votent
                autour = sorted({x + d for x in a_faire[e] for d in NIVEAUX})
                votes = {x: [] for x in autour}
                for t in range(tirages):
                    if t and t not in autres:
                        autres[t] = tirer(graine + t)
                    Pt, Nt, pt, _, st = autres[t] if t else (P, N, pas, pool, s)
                    r, gs = deux_matrices(st[f"S|{e}"], st[f"S|{e}"], mini, autour)
                    for x, g in zip(autour, gs):
                        votes[x].append(reporter(Pt, Nt, pt, g[r], P, N))
                r, gs = np.arange(len(P)), [consensus([g for d in NIVEAUX for g in votes[x + d]], mini) for x in a_faire[e]]
                if miettes:
                    gs = [absorber(g, s[f"S|{e}"], x, miettes) for g, x in zip(gs, a_faire[e])]
            else:
                r, gs = deux_matrices(s[f"S|{e}"], s[f"S|{e}"], mini, a_faire[e])
        for x, g in zip(a_faire[e], gs if a_faire[e] else ()):
            d = dossier_de(e, x)
            (d / "3d").mkdir(parents=True, exist_ok=True)
            ecrire(V, cas, objet, d / "3d", x, PURE if pure is None else pure, partage=(P, N, g[r], pas), bords=bords)
            if objet in ZONES and not note:
                from labo.reel import zones

                n = zones.noter(objet, d / "3d", ZONES[objet])["principale"]
                (d / "note.txt").write_text(f"{n['ari'] if objet != 'plate' else 1 - n['detachee']} {n['groupes']}")
            elif note:  # sinon elle se note à part, avec ses variantes, par `labo.reel.noter`
                (d / "note.txt").write_text("{} {}".format(*noter(objet, d)))
        L += [(e, x, objet, *(lue(dossier_de(e, x)) if (dossier_de(e, x) / "note.txt").exists() else (float("nan"), float("nan")))) for x in decalages]
    return L


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reglages", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--essais", nargs="+", required=True)
    p.add_argument("--tetes", nargs="*", default=[])
    p.add_argument("--objets", default=",".join(OBJETS))
    p.add_argument("--pure", type=float)
    p.add_argument("--decalages", default="0", help="une carte par niveau de décision : la fusion continue tant que la cote moyenne plus le décalage est positive")
    p.add_argument("--fils", type=int, default=5)
    p.add_argument("--lectures", type=Path, help="`<dossier>/<réseau>` au lieu des lectures de développement")
    p.add_argument("--refs", type=Path)
    p.add_argument("--sans_note", action="store_true")
    p.add_argument("--preuve_finale", action="store_true")
    p.add_argument("--tau", type=float, default=0.0, help="0 : moyenne des vues. Au-delà, la vue la plus sévère pèse davantage (`labo.surface.partager`)")
    p.add_argument("--bords", action="store_true", help="bords repris d'après les avis, cellule par cellule (E128)")
    p.add_argument("--graine", type=int, default=0, help="tirage des points de surface")
    p.add_argument("--tirages", type=int, default=1, help="nombre de tirages qui votent, avec les niveaux voisins à 0,25 près (E138)")
    p.add_argument("--miettes", type=float, default=0.0, help="après le vote, un groupe plus petit que cette part rejoint le plus proche si la cote le veut (E143)")
    p.add_argument("--points", type=int, default=3000, help="points de toute la surface où se décide la partition")
    a = p.parse_args()
    objets = [o for x in a.objets.split(",") for o in (DEV2 if x == "dev2" else (x,))]
    from labo.visuel import BANC, DEV3, OPENILLUM, juge230

    assert set(objets) <= {*OBJETS, *DEV2, "sneakers", "plate"} or a.sans_note and set(o for o in objets if not juge230(o)) <= {*OPENILLUM, *BANC, *DEV3} or a.preuve_finale and objets == ["straw_hat"], "straw_hat : une seule fois, avec --preuve_finale"
    R, tetes = json.loads(a.reglages.read_text(encoding="utf-8")), dict(x.split("=", 1) for x in a.tetes)
    decalages = [float(x) for x in a.decalages.split(",")]
    taches = [(o, {e: R[e] for e in a.essais}, tetes, a.sortie, a.pure, a.lectures, a.refs, not a.sans_note and o not in SANS_NOTE, decalages, a.tau, a.bords, a.points, a.graine, a.tirages, a.miettes) for o in objets]
    with ProcessPoolExecutor(min(a.fils, len(taches))) as ex:
        T = {(e, x, o): (s, k) for L in ex.map(un_objet, taches) for e, x, o, s, k in L}
    (a.sortie / f"notes_{a.decalages}.json").write_text(json.dumps([[*c, *v] for c, v in T.items()], indent=1), encoding="utf-8")
    print(f"{'essai':28s}" + "".join(f"{o[:11]:>13s}" for o in objets) + "   sans minotaur, sneakers ni plate")
    for e in a.essais:
        for x in decalages:
            m = np.mean([T[e, x, o][0] for o in objets if o not in ("minotaur", *SANS_NOTE)] or [float("nan")])
            print(f"{e + f'@{x:g}':28s}" + "".join(f"{T[e, x, o][0]:8.3f} ({T[e, x, o][1]:>2.0f})" for o in objets) + f"   {m:.3f}", flush=True)


if __name__ == "__main__":
    principal()

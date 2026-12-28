"""E105 : les cartes 3D d'une pile d'avis réglée par `labo.reel.empiler`, notées.

    python -m labo.reel.pile <empiler.json> <sortie> --essais "P1+s1" ["P1+N+s1+s2" ...] --tetes s1=<dossier> s2=<dossier> [--objets moka_pot,dev2]

Le premier réseau de l'essai donne les régions. S = somme(poids x log-cote) - zéro, ou la règle écrite par `labo.reel.regle`, partition au décalage 0, ou à chaque `--decalages` (dossier `<essai>@<décalage>`). `sneakers` se note sur sa seule zone de réglage, et `plate` par la part de surface restée d'un seul tenant (`labo.reel.zones`). `straw_hat` demande `--preuve_finale`, une seule fois, à la fin.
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
    from labo.surface import BORNE, PURE, ecrire, vue

    torch.set_num_threads(3)
    objet, essai, r, tetes, sortie, pure, lectures, refs, note, decalages, tau = tache
    dossiers = {x: sortie / (f"{essai}@{x:g}" if x else essai).replace("|", "_") / objet for x in decalages}
    lue = lambda d: tuple(float(x) for x in (d / "note.txt").read_text().split())
    if all((d / "note.txt").exists() for d in dossiers.values()):
        return [(essai, x, objet, *lue(d)) for x, d in dossiers.items()]
    noms = r.get("membres") or essai.split("+")
    assert noms[0] not in tetes, "le premier membre doit être un réseau"
    dossier = lambda n: lectures / n if lectures else lecture_de(objet, n)
    lecture = dossier(noms[0])
    cas = sorted(f.stem for f in (lecture / "lectures").glob(f"{objet}_*_v8.pt"))
    V = []
    for c in cas:
        v = vue(lecture, refs or refs_de(objet), c)
        avis = []
        for n in noms:
            if n in tetes:
                avis.append(cote_tete(tetes[n], c, v["ia"]))
            else:
                x, ia = cote_reseau(objet, n, c, dossier(n))
                assert np.array_equal(ia, v["ia"]), (n, c)
                avis.append(x.float())
        if "regle" in r:  # une règle de `labo.reel.regle` (E116) au lieu de la somme
            p = [torch.tensor(t) for t in r["parametres"]]
            s = torch.cat([appliquer(r["regle"], p, torch.stack([x[i:i + 500] for x in avis], -1).float()) for i in range(0, len(avis[0]), 500)])
        else:
            s = sum(r["poids"][n] * x for n, x in zip(noms, avis)) - r["zero"]
        V.append({**v, "S": s.clamp(-BORNE, BORNE)})
    L = []
    for x, d in dossiers.items():
        if not (d / "note.txt").exists():
            (d / "3d").mkdir(parents=True, exist_ok=True)
            ecrire(V, cas, objet, d / "3d", x, PURE if pure is None else pure, tau)
            if objet in ZONES and not note:
                from labo.reel import zones

                n = zones.noter(objet, d / "3d", ZONES[objet])["principale"]
                (d / "note.txt").write_text(f"{n['ari'] if objet != 'plate' else 1 - n['detachee']} {n['groupes']}")
            elif not note:  # notée à part, avec ses variantes, par `labo.reel.noter`
                L.append((essai, x, objet, float("nan"), float("nan")))
                continue
            else:
                (d / "note.txt").write_text("{} {}".format(*noter(objet, d)))
        L.append((essai, x, objet, *lue(d)))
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
    a = p.parse_args()
    objets = [o for x in a.objets.split(",") for o in (DEV2 if x == "dev2" else (x,))]
    assert set(objets) <= {*OBJETS, *DEV2, "sneakers", "plate"} or a.preuve_finale and objets == ["straw_hat"], "straw_hat : une seule fois, avec --preuve_finale"
    R, tetes = json.loads(a.reglages.read_text(encoding="utf-8")), dict(x.split("=", 1) for x in a.tetes)
    decalages = [float(x) for x in a.decalages.split(",")]
    taches = [(o, e, R[e], tetes, a.sortie, a.pure, a.lectures, a.refs, not a.sans_note and o not in SANS_NOTE, decalages, a.tau) for e in a.essais for o in objets]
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

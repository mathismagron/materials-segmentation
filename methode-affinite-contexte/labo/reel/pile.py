"""E105 : les cartes 3D d'une pile d'avis réglée par `labo.reel.empiler`, notées.

    python -m labo.reel.pile <empiler.json> <sortie> --essais "P1+s1" ["P1+N+s1+s2" ...] --tetes s1=<dossier> s2=<dossier> [--objets moka_pot,dev2]
    python -m labo.reel.pile <empiler.json> <sortie> --essais "P1+s1" --tetes s1=<dossier> --objets sneakers --preuve_finale

Le premier réseau de l'essai donne les régions. S = somme(poids x log-cote) - zéro, partition au décalage 0. `sneakers` demande `--preuve_finale` : une seule fois, à la fin.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from labo.reel.avis import DEV2, MESURES, OBJETS, S, noter
from labo.reel.empiler import cote_reseau, cote_tete, lecture_de


def refs_de(objet):
    return S / "eval" / ("mesures/refs" if objet in MESURES else "dev2_refs" if objet in DEV2 else "reel_refs" if objet == "sneakers" else "reel_refs_dev")


def un_objet(tache):
    from labo.surface import BORNE, PURE, ecrire, vue

    torch.set_num_threads(3)
    objet, essai, r, tetes, d, pure, lectures, refs, note = tache
    if (d / "note.txt").exists():
        return essai, objet, *(float(x) for x in (d / "note.txt").read_text().split())
    noms = essai.split("+")
    assert noms[0] not in tetes, "le premier membre doit être un réseau"
    dossier = lambda n: lectures / n if lectures else lecture_de(objet, n)
    lecture = dossier(noms[0])
    cas = sorted(f.stem for f in (lecture / "lectures").glob(f"{objet}_*_v8.pt"))
    V = []
    for c in cas:
        v = vue(lecture, refs or refs_de(objet), c)
        s = -r["zero"]
        for n in noms:
            if n in tetes:
                s = s + r["poids"][n] * cote_tete(tetes[n], c, v["ia"])
            else:
                x, ia = cote_reseau(objet, n, c, dossier(n))
                assert np.array_equal(ia, v["ia"]), (n, c)
                s = s + r["poids"][n] * x.float()
        V.append({**v, "S": s.clamp(-BORNE, BORNE)})
    (d / "3d").mkdir(parents=True, exist_ok=True)
    ecrire(V, cas, objet, d / "3d", 0.0, PURE if pure is None else pure)
    if not note:  # notée à part, avec ses variantes, par `labo.reel.noter`
        return essai, objet, float("nan"), float("nan")
    (d / "note.txt").write_text("{} {}".format(*noter(objet, d)))
    return essai, objet, *(float(x) for x in (d / "note.txt").read_text().split())


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reglages", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--essais", nargs="+", required=True)
    p.add_argument("--tetes", nargs="*", default=[])
    p.add_argument("--objets", default=",".join(OBJETS))
    p.add_argument("--pure", type=float)
    p.add_argument("--fils", type=int, default=5)
    p.add_argument("--lectures", type=Path, help="`<dossier>/<réseau>` au lieu des lectures de développement")
    p.add_argument("--refs", type=Path)
    p.add_argument("--sans_note", action="store_true")
    p.add_argument("--preuve_finale", action="store_true")
    a = p.parse_args()
    objets = [o for x in a.objets.split(",") for o in (DEV2 if x == "dev2" else (x,))]
    assert set(objets) <= {*OBJETS, *DEV2} or a.preuve_finale and objets == ["sneakers"], "sneakers : une seule fois, avec --preuve_finale"
    R, tetes = json.loads(a.reglages.read_text(encoding="utf-8")), dict(x.split("=", 1) for x in a.tetes)
    taches = [(o, e, R[e], tetes, a.sortie / e / o, a.pure, a.lectures, a.refs, not a.sans_note and o != "sneakers") for e in a.essais for o in objets]
    with ProcessPoolExecutor(min(a.fils, len(taches))) as ex:
        T = {(e, o): (s, k) for e, o, s, k in ex.map(un_objet, taches)}
    (a.sortie / "notes.json").write_text(json.dumps([[*c, *v] for c, v in T.items()], indent=1), encoding="utf-8")
    print(f"{'essai':28s}" + "".join(f"{o[:11]:>13s}" for o in objets))
    for e in a.essais:
        print(f"{e:28s}" + "".join(f"{T[e, o][0]:8.3f} ({T[e, o][1]:>2.0f})" for o in objets), flush=True)


if __name__ == "__main__":
    principal()

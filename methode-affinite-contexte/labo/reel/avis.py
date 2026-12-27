"""E102 : carte 3D d'un réseau plus un second avis, pour plusieurs réglages, notée sur les objets de développement et les deux objets mesurés.

    python -m labo.reel.avis <sortie> --reseau P1 --avis tete1=<dossier de tete_visuelle decrire> [...] --poids 0,0.5,1 [--zeros 0,1.5] [--decalage 0.5]

Lit `~/s/eval/c1_<réseau>/vue` et `~/s/eval/mesures/<réseau>/vue`. `sneakers` n'est jamais lu ici.
"""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ANNOTES, MESURES = ("moka_pot", "minotaur", "buddha"), ("Shoe", "Moulage")
OBJETS = (*ANNOTES, *MESURES)
S = Path.home() / "s"


def noter(objet, d):
    """ARI de la carte 3D de `d/3d` et nombre de matières trouvées."""
    if objet in MESURES:
        B = Path.home() / "donnees/bonn2012"
        r = subprocess.run([sys.executable, "-m", "labo.reel.noter_mesure", B / objet, B / "verite" / objet, d / "3d", "--json", d / "note.json"], capture_output=True, text=True)
        assert not r.returncode, r.stderr[-2000:]
        n = json.loads((d / "note.json").read_text(encoding="utf-8"))
        return n["ari"], n["k_predit"]
    from labo.reel.noter import ICI, noter_objet

    t = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"][objet]
    n = noter_objet(objet, t["jeu"], t["tier"], t["poses"], d, None)["3d"]
    return n["principale"]["ari"], n["surface"]["principale"]["k_predit"]


def un_objet(tache):
    """Toutes les cartes d'un objet : la lecture n'est chargée qu'une fois."""
    import torch

    from labo.surface import BORNE, ecrire, second_avis, vue

    torch.set_num_threads(3)
    objet, reseau, avis, reglages, sortie, decalage, pure = tache
    lecture = S / "eval" / (f"mesures/{reseau}" if objet in MESURES else f"c1_{reseau}") / "vue"
    refs = S / "eval" / ("mesures/refs" if objet in MESURES else "reel_refs_dev")
    cas = sorted(f.stem for f in (lecture / "lectures").glob(f"{objet}_*_v8.pt"))
    V = [vue(lecture, refs, c) for c in cas]
    L = []
    for nom, dossiers in avis:  # `a+b` : la moyenne de plusieurs avis
        A = {c: None for c in {z for _, z in reglages}}
        for zero in A:
            A[zero] = [sum(second_avis(x, c, torch.as_tensor(v["ia"]), zero) for x in dossiers) / len(dossiers) for c, v in zip(cas, V)]
        for poids, zero in reglages:
            d = sortie / f"{nom}_{poids:g}_{zero:g}" / objet
            if not (d / "note.txt").exists():
                (d / "3d").mkdir(parents=True, exist_ok=True)
                W = [{**v, "S": (v["S"] + poids * x.to(v["S"])).clamp(-BORNE, BORNE) if poids else v["S"]} for v, x in zip(V, A[zero])]
                ecrire(W, cas, objet, d / "3d", decalage, pure)
                (d / "note.txt").write_text("{} {}".format(*noter(objet, d)))
            ari, k = (d / "note.txt").read_text().split()
            L.append((nom, poids, zero, objet, float(ari), int(k)))
    return L


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--reseau", default="P1")
    p.add_argument("--avis", nargs="+", required=True, help="nom=dossier, ou nom=dossier+dossier pour leur moyenne")
    p.add_argument("--poids", default="0,0.5,1")
    p.add_argument("--zeros", default="0", help="cote de la tête qui ne penche d'aucun côté")
    p.add_argument("--decalage", type=float, default=0.5)
    p.add_argument("--pure", type=float, default=0.9, help="0 : ancien vote par région entière")
    p.add_argument("--objets", default=",".join(OBJETS))
    a = p.parse_args()
    reglages = [(w, c) for w in map(float, a.poids.split(",")) for c in map(float, a.zeros.split(","))]
    avis = [(n, d.split("+")) for n, d in (x.split("=", 1) for x in a.avis)]
    objets = a.objets.split(",")
    assert set(objets) <= set(OBJETS)
    with ProcessPoolExecutor(len(objets)) as ex:
        L = [x for l in ex.map(un_objet, [(o, a.reseau, avis, reglages, a.sortie, a.decalage, a.pure) for o in objets]) for x in l]
    (a.sortie / "notes.json").write_text(json.dumps(L, indent=1), encoding="utf-8")
    T = {(n, w, c, o): (s, k) for n, w, c, o, s, k in L}
    print(f"{'avis':12s} poids  zéro " + " ".join(f"{o:>12s}" for o in objets) + "   sans minotaur")
    for n, _ in avis:
        for w, c in reglages:
            v = [T[n, w, c, o] for o in objets]
            autres = np.mean([s for (s, _), o in zip(v, objets) if o != "minotaur"])
            print(f"{n:12s} {w:5g} {c:5g} " + " ".join(f"{s:7.3f} ({k:>2})" for s, k in v) + f"   {autres:.3f}")


if __name__ == "__main__":
    principal()

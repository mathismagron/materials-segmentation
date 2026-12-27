"""E102 : carte 3D d'un réseau plus un second avis, pour plusieurs poids, notée sur les objets de développement et les deux objets mesurés.

    python -m labo.reel.avis <sortie> --reseau P1 --avis tete1=<dossier de tete_visuelle decrire> [...] --poids 0,0.5,1,2 [--decalage 0.5]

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


def une(tache):
    """Une carte et sa note : ARI de la carte, matières trouvées."""
    from labo.reel.noter import ICI, noter_objet

    nom, avis, poids, objet, reseau, sortie, decalage = tache
    mesure = objet in MESURES
    vue = S / "eval" / (f"mesures/{reseau}" if mesure else f"c1_{reseau}") / "vue"
    refs = S / "eval" / ("mesures/refs" if mesure else "reel_refs_dev")
    d = sortie / f"{nom}_{poids:g}" / objet
    if not (d / f"{objet}_d8_surface.npz").exists() or not poids:
        plus = [] if not poids else ["--avis", f"{avis}:{poids}"]
        r = subprocess.run([sys.executable, "-m", "labo.surface", vue, refs, d / "3d", "--decalage", str(decalage), "--objets", objet, *plus], capture_output=True, text=True)
        assert not r.returncode, r.stderr[-2000:]
    if mesure:
        B = Path.home() / "donnees/bonn2012"
        r = subprocess.run([sys.executable, "-m", "labo.reel.noter_mesure", B / objet, B / "verite" / objet, d / "3d", "--json", d / "note.json"], capture_output=True, text=True)
        assert not r.returncode, r.stderr[-2000:]
        note = json.loads((d / "note.json").read_text(encoding="utf-8"))
        return nom, poids, objet, note["ari"], note["k_predit"]
    t = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"][objet]
    n = noter_objet(objet, t["jeu"], t["tier"], t["poses"], d, None)["3d"]
    return nom, poids, objet, n["principale"]["ari"], n["surface"]["principale"]["k_predit"]


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--reseau", default="P1")
    p.add_argument("--avis", nargs="+", required=True)
    p.add_argument("--poids", default="0,0.25,0.5,1,2,4")
    p.add_argument("--decalage", type=float, default=0.5)
    p.add_argument("--fils", type=int, default=7)
    a = p.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    poids = [float(x) for x in a.poids.split(",")]
    taches = [(n, d, w, o, a.reseau, a.sortie, a.decalage) for n, d in (x.split("=", 1) for x in a.avis) for w in poids for o in OBJETS]
    with ProcessPoolExecutor(a.fils) as ex:
        L = list(ex.map(une, taches))
    (a.sortie / "notes.json").write_text(json.dumps(L, indent=1), encoding="utf-8")
    T = {(n, w, o): (s, k) for n, w, o, s, k in L}
    print(f"{'avis':16s} poids " + " ".join(f"{o:>12s}" for o in OBJETS) + "   sans minotaur")
    for n in dict.fromkeys(x[0] for x in L):
        for w in poids:
            v = [T[n, w, o] for o in OBJETS]
            autres = np.mean([s for (s, _), o in zip(v, OBJETS) if o != "minotaur"])
            print(f"{n:16s} {w:5g} " + " ".join(f"{s:7.3f} ({k:>2})" for s, k in v) + f"   {autres:.3f}")


if __name__ == "__main__":
    principal()

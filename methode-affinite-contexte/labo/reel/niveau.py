"""E126 : choisir le niveau de coupe de chaque objet sans lire de vérité, par la stabilité de sa découpe.

    python -m labo.reel.niveau <cartes de labo.reel.pile> --essais "t13+L1" ["..."] [--sortie <json>]

Lit les découpes de surface déjà écrites à chaque niveau (`<essai>@<niveau>/<objet>/3d/<objet>_surface.npz`, mêmes points à tous les niveaux) et garde la plus stable quand le niveau bouge. Les notes ne servent
qu'après, pour juger la règle : `choisir` ne les voit pas.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from labo.reel.noter_mesure import ari

VOISINS, MARGE = 2, 0.01


def stabilite(decoupes, voisins=VOISINS):
    """`decoupes` : étiquettes des mêmes points, par niveau croissant. Pour chacune, l'ARI moyen avec ses voisines."""
    n = len(decoupes)
    A = np.array([[ari(a, b) for b in decoupes] for a in decoupes])
    return np.array([np.mean([A[i, j] for j in range(max(0, i - voisins), min(n, i + voisins + 1)) if j != i]) for i in range(n)])


def choisir(niveaux, decoupes, voisins=VOISINS, marge=MARGE):
    """Le niveau le plus stable. À `marge` près, le plus proche de zéro."""
    s = stabilite(decoupes, voisins)
    bons = np.flatnonzero(s >= s.max() - marge)
    return int(min(bons, key=lambda i: (abs(niveaux[i]), niveaux[i]))), s


def lire(cartes, essai):
    """{objet: (niveaux, découpes, notes, groupes)} pour un essai."""
    T = {}
    for d in [cartes / essai, *cartes.glob(f"{essai}@*")]:
        x = float(d.name[len(essai) + 1:] or 0)
        for f in d.glob("*/3d/*_surface.npz"):
            note = f.parent.parent / "note.txt"
            if note.exists():
                T.setdefault(f.parent.parent.name, []).append((x, np.load(f)["matiere"], *(float(v) for v in note.read_text().split())))
    return {o: tuple(zip(*sorted(L, key=lambda t: t[0]))) for o, L in T.items()}


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cartes", type=Path)
    p.add_argument("--essais", nargs="+", required=True)
    p.add_argument("--sortie", type=Path)
    a = p.parse_args()
    R = {}
    for e in a.essais:
        T = lire(a.cartes, e)
        assert T and len({t[0] for t in T.values()}) == 1, "tous les objets doivent avoir les mêmes niveaux"
        niveaux = next(iter(T.values()))[0]
        comptes = [o for o in T if o not in ("minotaur", "plate")]  # les seize objets de réglage et la zone de réglage de sneakers
        commun = max(range(len(niveaux)), key=lambda i: np.mean([T[o][2][i] for o in comptes]))
        R[e] = {}
        print(f"\n{e}   meilleur niveau commun {niveaux[commun]:g}")
        for o, (_, g, notes, k) in sorted(T.items()):
            i, s = choisir(niveaux, g)
            R[e][o] = {"niveau": niveaux[i], "note": notes[i], "groupes": k[i], "commun": notes[commun], "mieux": max(notes), "stabilite": [round(float(x), 3) for x in s], "notes": list(notes)}
            print(f"{o:15s} choisi {niveaux[i]:+5.2f} : {notes[i]:.3f} ({k[i]:.0f})   commun {notes[commun]:.3f}   mieux {max(notes):.3f} à {niveaux[int(np.argmax(notes))]:+.2f}   stabilité {s[i]:.3f}")
        print("moyenne " + "   ".join(f"{c} {np.mean([R[e][o][c] for o in comptes]):.3f}" for c in ("note", "commun", "mieux")))
    if a.sortie:
        a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

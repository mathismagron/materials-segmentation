"""E176 : le niveau d'une liste d'avis, seul réglage qui se relit quand un avis s'ajoute.

    python -m labo.reel.niveau_liste <essai> <dossier de cartes>... --trame <dossier>... [--objets a,b] [--contact 0.25] [--fils 4]

Ajouter un avis change la somme, donc la preuve qu'il faut demander pour réunir deux groupes. Contact et trame ne bougent pas. Chaque objet est noté à chaque niveau (ARI des points, ou part restée entière pour un objet d'une seule matière), avant la reprise des bords.
Le niveau commun est le meilleur de la moyenne des objets de réglage, courbe adoucie par ses voisines : un niveau qui ne tient qu'à un cran ne compte pas. À côté, la note de chaque objet au niveau choisi sans lui.
Les mesures (`<cartes>/mesures/<essai>/<objet>.pt`, écrites par `labo.reunir faire`) doivent exister. Un objet se prend dans le premier dossier qui l'a, sa trame dans le premier dossier qui a lu ces pièces-là.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

NIVEAUX = np.round(np.arange(0.4, -1.41, -0.1), 1)
SAUF = ("sneakers", "minotaur", "d12_jarre")  # lus, jamais pour choisir (E130)


def choisir(A, sauf=SAUF):
    """`A` : {objet: note à chaque niveau}. Le rang du niveau commun, puis {objet: rang du niveau choisi sans lui}."""
    lisse = lambda m: np.convolve(np.pad(m, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
    prendre = lambda objets: int(np.argmax(lisse(np.mean([A[o] for o in objets], 0))))
    regle = [o for o in A if o not in sauf]
    return prendre(regle), {o: prendre([x for x in regle if x != o]) for o in A}


def noter(tache):
    from labo import reunir, trame

    objet, essai, cartes, trames, contact, pics, serre = tache
    torch.set_num_threads(1)
    f = next((x for c in cartes if (x := reunir.mesures_de(c, essai, objet)).exists()), None)
    if f is None:
        return objet, None
    M = torch.load(f, weights_only=False, map_location="cpu")
    t = next((t for t in trames if (t / f"{objet}.npz").exists() and trame.cote_des_pieces(t / f"{objet}.npz")[2] == trame.empreinte(M["l"])), None)
    assert t is not None, f"{objet} : aucune trame lue sur ces pièces"
    M, memo, l, e = reunir.avec_serre(reunir.avec_pic(reunir.avec_trame(M, t, 1), pics), serre), {}, np.asarray(M["l"]), np.asarray(M["e"])
    note = reunir.entiere if len(np.unique(e[e > 0])) < 2 else reunir.ari
    return objet, np.array([float(note(M, reunir.reunir(M, x, memo=memo, contact=contact)[l])) for x in NIVEAUX])


def principal(argv=None):
    from labo.reel.couples import TOUS

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("essai")
    p.add_argument("cartes", type=Path, nargs="+")
    p.add_argument("--trame", type=Path, nargs="+", required=True)
    p.add_argument("--objets", type=lambda x: x.split(","), default=list(TOUS))
    p.add_argument("--contact", type=float, default=0.25)
    p.add_argument("--pic", type=Path, help="couleur du reflet de chaque pièce (`labo.pic`), quand la chaîne lit son veto (E201)")
    p.add_argument("--serre", type=float, default=0, help="comme dans `labo.reunir` (E198)")
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args(argv)
    with ProcessPoolExecutor(a.fils) as ex:
        A = {o: n for o, n in ex.map(noter, [(o, a.essai, a.cartes, a.trame, a.contact, a.pic, a.serre) for o in a.objets]) if n is not None}
    k, sans = choisir(A)
    ligne = lambda nom, v, forme="{:.3f}": print(f"{nom:16s}" + " ".join(forme.format(x) for x in v))
    ligne(a.essai[:15], NIVEAUX, "{:+.1f} ")
    ligne("réglage", np.mean([n for o, n in A.items() if o not in SAUF], 0)), ligne("tous", np.mean(list(A.values()), 0))
    for o, n in A.items():
        ligne(o, n)
    print(f"niveau commun {NIVEAUX[k]:+.1f}, moyenne de tous {np.mean([n[k] for n in A.values()]):.4f}. Niveau choisi sans l'objet : {np.mean([n[sans[o]] for o, n in A.items()]):.4f}, de {min(NIVEAUX[v] for v in sans.values()):+.1f} à {max(NIVEAUX[v] for v in sans.values()):+.1f}")
    return float(NIVEAUX[k])


if __name__ == "__main__":
    principal()

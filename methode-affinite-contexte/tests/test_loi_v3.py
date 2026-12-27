"""Loi v3 : deux matières aux reflets proches coexistent dès qu'un indice visible les distingue."""

import os
import random
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("cv2")  # groupe de dépendances `simulateur`

from labo.sim2 import habillage as H
from labo.sim2 import matieres as M

PAS = 0.3
BANQUE = (Path(os.environ.get("SIM2", Path.home() / "s")) / "banque" / "fiches.json").exists()


def matiere(**k):
    m = M.substance(random.Random(0), "plastique_mat", PAS)
    return m | {"r": 0.6, "A": None, "w2": 0.0, "sheen": 0.0, "vernis": 0.0, "f0": [0.04] * 3} | k


def test_un_indice_visible_suffit():
    a, b = matiere(r=0.3), matiere(r=0.36, sur="pierre")
    ecart = max(abs(x - y) for x, y in zip(M.profil(a, PAS), M.profil(b, PAS)))
    assert 0.6 < ecart < 1.3 and not M.separables(a, b, PAS)
    assert not M.distinctes(a, b, PAS) and M.distinctes(a, b, PAS, couleur_nette=True)
    assert not M.distinctes(a, b | {"sur": "plastique"}, PAS, couleur_nette=True)  # un plastique en deux couleurs : une seule matière (P1)
    assert not M.distinctes(a, b | {"r": 0.302}, PAS, couleur_nette=True)  # même reflet
    acier, alu = (M.substance(random.Random(1), "metal", PAS) | {"nom": n, "f0": list(M.METAUX[n])} for n in ("acier", "aluminium"))
    assert not M.distinctes(acier, alu, PAS, couleur_nette=True)
    pierre = matiere(sur="pierre", r=0.2)
    assert not M.distinctes(pierre, pierre | {"r": 0.3}, PAS, couleur_nette=True)


@pytest.mark.skipif(not BANQUE, reason="banque de tuiles absente")
def test_deux_trames_visibles():
    toile, tricot = (matiere(sur="tissu", A=("relief", n, 0), r=0.8) for n in ("toile", "cote_2x2"))
    assert min(M.pente_vue(x["A"], PAS)[0] for x in (toile, tricot)) > 0.07
    assert M.distinctes(toile, tricot, PAS)
    assert not M.distinctes(toile, toile | {"r": 0.7}, PAS, couleur_nette=True)  # même trame


@pytest.mark.skipif(not BANQUE, reason="banque de tuiles absente")
def test_placer_ne_separe_pas_un_plastique_par_sa_couleur():
    """Sur quatre pièces de plastique, la nouvelle règle ne sépare pas plus que l'ancienne : la couleur ne compte qu'entre deux familles."""
    from labo.sim2.usine import couleur

    n, compte = 4, {}
    for proches in (False, True):
        k = 0
        for g in range(150):
            infos = [{"nom": f"plastic {i}", "couleur": None} for i in range(n)]
            mats, affecte, palette, teinte, _ = H.habiller(random.Random(g), infos, np.arange(n, 0, -1.0), "jouet", PAS, None, couleur, proches)
            k += len(mats)
            for i in range(len(mats)):
                for j in range(i):
                    if proches and not M.distinctes(mats[i], mats[j], PAS):
                        assert not any(H.meme_couleur(palette, teinte, a, b) for a in np.nonzero(affecte == i)[0] for b in np.nonzero(affecte == j)[0])
                    elif not proches:
                        assert M.separables(mats[i], mats[j], PAS)
        compte[proches] = k
    assert compte[False] <= compte[True] <= 1.1 * compte[False]

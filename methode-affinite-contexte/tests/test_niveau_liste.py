"""E176 : le niveau d'une liste d'avis."""

import numpy as np

from labo.reel.niveau_liste import NIVEAUX, choisir


def test_un_niveau_qui_ne_tient_qu_a_un_cran_ne_compte_pas():
    A = np.full(len(NIVEAUX), 0.5)
    A[2] = 0.9  # un pic isolé
    A[8:12] = 0.8  # un palier
    k, sans = choisir({"a": A, "b": A, "sneakers": A[::-1]})
    assert 8 <= k < 12 and sans["a"] == sans["sneakers"] == k


def test_chaque_objet_est_laisse_de_cote():
    A, B = np.zeros((2, len(NIVEAUX)))
    A[:4], B[-4:] = 1, 1
    _, sans = choisir({"a": A, "b": B})
    assert sans["a"] >= len(NIVEAUX) - 4 and sans["b"] < 4

import numpy as np
from scipy.spatial import cKDTree

from donnees import evaluation, labels


def test_metriques_insensibles_a_la_permutation():
    a = np.array([1, 1, 2, 2, 3, 3])
    b = np.array([7, 7, 5, 5, 9, 9])
    resultat = evaluation.comparer(a, b)
    assert resultat["miou"] == 1.0 and resultat["ari"] == 1.0
    assert resultat["appariement"] == {1: 7, 2: 5, 3: 9}


def test_metriques_sous_segmentation():
    verite = np.array([1, 1, 1, 2, 2, 2])
    tout_ensemble = np.ones(6, int)
    resultat = evaluation.comparer(tout_ensemble, verite)
    assert resultat["miou"] == 0.25
    assert resultat["ari"] == 0.0


def test_purete():
    carte = np.zeros((6, 6), np.uint8)
    carte[:, 3:] = 1
    p = labels.purete(carte)
    assert p[:, 0].all() and p[:, 5].all()
    assert not p[:, 2].any() and not p[:, 3].any()


def test_vote_des_voisins():
    points = np.array([[0, 0, 0], [0, 0, 1], [0, 0, 2], [10, 0, 0], [10, 0, 1]], float)
    etiquettes = np.array([1, 1, 2, 3, 3], np.uint8)
    choix, distance = labels.vote_voisins(cKDTree(points), etiquettes, np.array([[0, 0, 0.5], [10, 0, 0.5]]), voisins=3)
    assert choix.tolist() == [1, 3]
    assert np.allclose(distance, 0.5)

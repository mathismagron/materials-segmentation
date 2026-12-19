import numpy as np

from matseg import fusion_ideale_s30 as F


def test_borne_exemple_du_plan():
    # Une région de 80 points de corps et 20 de soupape, rien d'autre : la soupape disparaît.
    y = np.r_[np.zeros(80, int), np.ones(20, int)]
    z = np.zeros(100, int)
    assert F.borne(y, z)[1] == .8
    p = np.column_stack((np.arange(100.), np.zeros(100), np.zeros(100)))
    aretes = np.column_stack((np.arange(99), np.arange(1, 100)))
    n = F.noter_partition(p, aretes, y, z)
    assert n["rappel"] == [1., 0.] and n["iou"][1] == 0. and n["mixtes"] == 1.
    assert n["limites_carte"]["0.5"] == 0.


def test_regions_distantes_reunies_librement():
    y = np.array([0, 0, 1, 1, 0, 0])
    z = np.array([0, 0, 1, 1, 2, 2])
    assert F.borne(y, z)[1] == 1.
    assert F.noter_partition(np.c_[np.arange(6.), np.zeros((6, 2))],
                             np.c_[np.arange(5), np.arange(1, 6)], y, z)["fragments"] == [2, 1]


def test_composantes_non_connexes_separees():
    z = np.array([0, 0, 1, 0])
    aretes = np.array([[0, 1], [1, 2], [2, 3]])
    r = F.connexes(z, aretes)
    assert len(np.unique(r)) == 3 and r[0] == r[1] != r[3]


def test_grille_decalee():
    p = np.c_[np.array([-.1, .1, 1.5]), np.zeros(3), np.zeros(3)]
    assert len(np.unique(F.grille(p, 1.))) == 2

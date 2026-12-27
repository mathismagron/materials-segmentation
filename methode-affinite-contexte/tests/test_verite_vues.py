"""La vérité par face se projette dans la vue : chaque pixel prend la matière de la face qu'il voit, 255 si elle est incertaine."""

from types import SimpleNamespace

import numpy as np

from labo.reel.btf2012 import lanceur
from labo.reel.verite_vues import carte


def test_projection():
    sommets = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], float) * 10
    faces = np.array([[0, 1, 2], [0, 2, 3]])  # sous puis au-dessus de la diagonale x = y
    K = np.array([[100.0, 0, 20], [0, 100, 20], [0, 0, 1]])
    masque = np.ones((41, 41), bool)
    masque[0] = False
    scene = SimpleNamespace(masque=lambda k: masque, K=[K], R=[np.eye(3)], C=[np.array([0.0, 0, -50])], rayons=lanceur(sommets, faces))
    s = carte(scene, 0, np.array([3, -1]))  # repère de l'image : x à droite, y vers le bas
    assert (s[0] == 0).all() and s[10, 30] == 3 and s[30, 10] == 255

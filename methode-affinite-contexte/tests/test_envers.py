"""L'envers d'une paroi (E161). Sans données."""

import numpy as np

from labo.envers import conflit


def test_interieur_vu_par_l_ouverture():
    """Une paroi vue de face par une pose, et de dos par une autre qui regarde par l'ouverture : ces cellules sont en conflit. La même paroi orientée à l'envers, que toutes les poses voient de dos, ne l'est pas."""
    P = np.c_[np.arange(50.0), np.zeros((50, 2))].astype(np.float32)
    N = np.tile(np.float32([0, 0, 1]), (50, 1))
    face, dos = np.zeros(50, bool), np.ones(50, bool)
    m = conflit([P, P[:20]], [N, -N[:20]], [face, dos[:20]], 1.5)
    assert not m[0].any() and m[1].all()
    m = conflit([P, P], [N, N], [dos, dos], 1.5)
    assert not m[0].any() and not m[1].any()

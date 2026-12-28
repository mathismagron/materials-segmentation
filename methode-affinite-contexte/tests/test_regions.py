"""La décision par région : l'écart ne dépend pas du désordre interne, et la réunion s'arrête au bon endroit."""

import numpy as np
import torch

from labo import regions as G


def nuage(centres, desordres, n=150, graine=0):
    h = np.random.default_rng(graine)
    z = np.concatenate([np.array(c) + s * h.normal(size=(n, len(c))) for c, s in zip(centres, desordres)])
    r = np.repeat(np.arange(len(centres)), n)
    Z = torch.as_tensor(z, dtype=torch.float32)
    return 2 - torch.cdist(Z, Z) ** 2, r


def test_l_ecart_est_la_distance_des_moyennes():
    S, r = nuage([(0, 0, 0), (1, 0, 0), (0, 0, 0)], [0.1, 0.1, 0.8])
    R, n = G.resumer(S, r)
    X = G.indices(R[None])
    assert (n == 150).all() and abs(X[0, 1, 1] + 1.0) < 0.1  # à distance 1
    assert R[0, 1] > R[0, 2] and X[0, 2, 1] > X[0, 1, 1]  # la cote se trompe d'ordre à cause du désordre, l'écart non


def test_reunir_avec_l_ecart():
    # deux lisses différentes, et un tissu texturé en deux pièces
    S, r = nuage([(0, 0, 0), (0.9, 0, 0), (3, 3, 0), (3, 3, 0.05)], [0.05, 0.05, 0.9, 0.9])
    R, n = G.resumer(S, r)
    cote = {"regle": "somme", "parametres": [[1.0, 0.0], [0.0]]}      # la décision d'avant : la cote seule
    ecart = {"regle": "somme", "parametres": [[0.0, 1.0], [-0.4]]}    # l'écart seul
    a, b = (G.reunir(x, R[None], n, [0.0])[0] for x in (cote, ecart))
    assert a[0] == a[1] and a[2] != a[3]
    assert b[0] != b[1] and b[2] == b[3] and b[2] not in b[:2]


def test_reunir_tout_a_grand_decalage():
    S, r = nuage([(0, 0, 0), (0.9, 0, 0), (3, 3, 0)], [0.1] * 3)
    R, n = G.resumer(S, r)
    ecart = {"regle": "somme", "parametres": [[0.0, 1.0], [-0.4]]}
    assert len(set(G.reunir(ecart, R[None], n, [100.0])[0])) == 1 and len(set(G.reunir(ecart, R[None], n, [-100.0])[0])) == 3

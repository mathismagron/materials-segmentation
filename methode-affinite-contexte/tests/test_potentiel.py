"""Le classifieur jetable : il trouve une vraie matière, et le témoin démasque une entrée qui ne lit que l'endroit."""

import numpy as np

from labo.reel import potentiel as p


def objet():
    h = np.random.default_rng(0)
    P = np.c_[h.uniform(0, 200, 12_000), h.uniform(0, 100, 12_000), np.zeros(12_000)]
    e = 1 + (np.floor(P[:, 0] / 25).astype(int) % 2) + 2 * (P[:, 1] > 50)  # quatre matières en bandes qui reviennent
    return h, P, e, ["", "a", "b", "c", "d"]


def test_une_entree_qui_lit_la_matiere():
    h, P, e, noms = objet()
    X = np.eye(5)[e] @ h.normal(size=(5, 12)) * 3 + h.normal(size=(len(e), 12))
    r = p.mesurer(X.astype(np.float32), P, e, noms, 1)
    assert r["ari"] > 0.8 and r["aire"] > 0.95 and abs(r["temoin"] - 0.5) < 0.1


def test_une_entree_qui_lit_l_endroit():
    h, P, e, noms = objet()
    X = np.c_[P[:, :2] / 50, h.normal(size=(len(e), 4))]
    r = p.mesurer(X.astype(np.float32), P, e, noms, 1)
    assert r["temoin"] > 0.9 and r["ari"] < 0.5


def test_l_ecart_entre_appris_et_lus():
    _, P, _, _ = objet()
    m, t = p.decouper(P)
    for a, l in p.ecoles(P, m, t):
        assert not (a & l).any() and p.cKDTree(P[l]).query(P[a])[0].min() >= p.ECART_MM

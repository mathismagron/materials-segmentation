"""Garde-fous de la preuve par pics d'E018. Scène jouet, sans données."""

import numpy as np

from matseg import pics
from matseg.mesures import normer


def scene(n_points=40, n_vues=40, graine=0):
    rng = np.random.default_rng(graine)
    i = np.repeat(np.arange(n_points), n_vues)
    v = normer(np.array([0.0, 0.0, 1.0]) + 0.5 * rng.standard_normal((len(i), 3)))
    l = normer(v[:, None] + 0.35 * rng.standard_normal((len(i), 30, 3))).astype(np.float32)
    d = {"i": i, "v": v, "l": l, "n0": np.tile([0.0, 0.0, 1.0], (n_points, 1)), "drapeaux": np.zeros(l.shape[:2], np.uint8)}
    theta = np.degrees(np.arccos(np.clip(normer(l + v[:, None])[..., 2], -1, 1)))
    gris = 0.5 * np.clip(l[..., 2], 0, None) / np.pi * (1 + 0.1 * rng.standard_normal(theta.shape))
    gris = gris + 1.0 * ((theta < 2) & (i[:, None] >= n_points // 2))
    return d, np.repeat(gris[..., None], 3, -1).astype(np.float32)


def test_les_pics_ne_viennent_que_du_reflet_net():
    d, m = scene()
    s = pics.mesurer(d, m)
    morceau = (np.arange(40) >= 20).astype(int)
    c = pics.compter(s, morceau, 2)
    assert c["reflet"][1].min() > 1000
    assert c["reflet"][0][0] == 0 and c["reflet"][0][1] > 0.02 * c["reflet"][1][1]
    assert c["temoin"][0].sum() == 0


def test_la_regle_coupe_au_facteur_trois():
    centres = np.array([[0.0, 0, 0], [1, 0, 0], [10, 0, 0], [11, 0, 0]])
    mesures = np.array([5000, 5000, 5000, 100])
    assert pics.decider(np.array([0, 4, 100, 0]), mesures, 0.0, centres).tolist() == [0, 0, 1, 1]
    assert pics.decider(np.array([100, 150, 250, 0]), mesures, 0.0, centres).tolist() == [0, 0, 0, 0]
    assert pics.decider(np.array([0, 4, 100, 0]), mesures, 0.01, centres).max() == 0
    assert pics.decider(np.array([0, 4, 100, 0]), np.full(4, 100), 0.0, centres).max() == 0


def test_le_decoupage_ne_lit_que_la_position():
    tous = np.random.default_rng(0).standard_normal((5000, 3))
    morceau, centres = pics.decouper(tous)
    assert len(centres) == 2 and set(morceau) == {0, 1}

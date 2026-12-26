import random

import numpy as np
import pytest

from labo.sim2 import etats as E
from labo.sim2 import matieres as M


@pytest.fixture(scope="module")
def tuiles():
    return {k: E.fabriquer(k, 3, n=512) for k in E.NOMS}


def test_tuiles(tuiles):
    for k, t in tuiles.items():
        t.verifier()
        assert abs(t.w.mean()) < 1e-3 and 0.05 < t.w.std() < 1.0 and np.abs(t.w).max() < 5, (k, float(t.w.std()))
        assert t.s is None or t.s.max() <= 0
        assert np.array_equal(t.w, E.fabriquer(k, 3, n=512).w) and not np.array_equal(t.w, E.fabriquer(k, 4, n=512).w)


def test_banque(tuiles):
    from labo.sim2.banque import paquet

    for t in tuiles.values():
        x = paquet(t)
        assert x.shape == (512, 512, 8) and np.array_equal(x[..., 7], t.w)


def test_poli_garde_la_substance():
    """Un métal poli reste le même métal : même nom, même teinte de reflet, et jamais séparable de lui-même."""
    alea = random.Random(0)
    for _ in range(200):
        m = M.substance(alea, "metal", 0.3)
        q = E.poli(alea, m, 1.0)
        assert q["nom"] == m["nom"] and max(q["f0"]) <= 0.98 and 0 < q["w2"] < 1 and q["r"] * q["ratio2"] < 1
        a, b = E.poli(alea, m, 1.0), E.poli(alea, m, 1.0)
        assert not M.separables(a | {"A": None}, b | {"A": None}, 0.3)


def test_etat_pour_chaque_poli():
    alea = random.Random(1)
    assert all(E.etat(alea, s)[0] == "etat" for s in E.POLIS.split()) and E.etat(alea, "tissu") is None

import numpy as np
import pytest

from labo.sim2.reliefs import NOMS, fabriquer, raccord

SUBSTANCES = {"metal", "plastique", "caoutchouc", "cuir", "tissu", "bois", "papier", "ceramique", "pierre", "mousse"}


@pytest.fixture(scope="module")
def tuiles():
    return {nom: fabriquer(nom, 3, n=256) for nom in NOMS}


def test_registre():
    genres = [g for g, _, _ in NOMS.values()]
    assert genres.count("relief") >= 40 and genres.count("etat") >= 20 and set(genres) == {"relief", "etat"}
    assert all(sur and set(sur) <= SUBSTANCES and d for _, sur, d in NOMS.values())
    assert len({d for _, _, d in NOMS.values()}) == len(NOMS)


def test_format_et_bornes(tuiles):
    for nom, t in tuiles.items():
        t.verifier()
        assert (t.genre, t.sur) == NOMS[nom][:2] and 20 <= t.cote <= 160 and 0 <= t.creux <= 0.5 and 0 < t.periode < t.cote, nom
        for x in (t.h, t.r, t.c):
            assert x is None or np.abs(x.mean((0, 1))).max() < 1e-3, nom
        assert t.h is None or np.abs(t.h).max() < 6, (nom, float(np.abs(t.h).max()))
        assert t.r is None or np.abs(t.r).max() < 2.5, (nom, float(np.abs(t.r).max()))
        assert t.c is None or np.abs(t.c).max() < 4, (nom, float(np.abs(t.c).max()))
        assert t.s is None or (t.s.max() <= 0 and t.s.min() > -4), nom


def test_periodique(tuiles):
    """Le saut au raccord ne dépasse jamais le plus grand saut entre deux lignes voisines de l'intérieur."""
    trop = {nom: round(r, 2) for nom, t in tuiles.items() if (r := raccord(t)) > 1.05}
    assert not trop


def test_deterministe_et_varie(tuiles):
    for nom in list(NOMS)[::9]:
        a, b, autre = tuiles[nom], fabriquer(nom, 3, n=256), fabriquer(nom, 4, n=256)
        for x, y in zip((a.h, a.r, a.c, a.s), (b.h, b.r, b.c, b.s)):
            assert (x is None and y is None) or np.array_equal(x, y), nom
        assert a.cote == b.cote and not np.array_equal(a.h, autre.h), nom

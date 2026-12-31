"""Les chemins rapides de l'extraction rendent ce que rendent les chemins d'origine."""

import numpy as np

from affinite_contexte import extraction as X


class Fausse:
    def __init__(self):
        self.h = np.random.default_rng(0)
        self.photos = self.h.random((3, 5, 60, 70, 3)).astype(np.float32)
        self.lues = 0

    def masque(self, k):
        m = np.zeros((60, 70), bool)
        m[15 + k:40, 20:50] = True
        return m

    def pile(self, k, c):
        self.lues += 1
        p = self.photos[k][:, c[0]:c[1], c[2]:c[3]].copy()
        return p, p.max(-1)


def test_pile_gardee(monkeypatch):
    s, t = Fausse(), Fausse()
    monkeypatch.setenv("CACHE_PILES", "1")
    for k in (0, 1, 0, 2, 0):
        for marge in (2, X.MARGE, 30):  # la dernière dépasse ce qui est gardé
            c = X._cadre(s.masque(k), marge)
            a, b = X._pile(s, k, c), t.pile(k, c)
            assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])
            a[0][:] = 0  # ce qui est rendu peut être changé sans toucher la garde
    assert s.lues == 3 + 5


def test_moyenne_locale(monkeypatch):
    p = Fausse().photos[0]
    for q in (2, 3, 4, 5):
        monkeypatch.delenv("CACHE_PILES", raising=False)
        a = X._moyenne_locale(p, q)
        monkeypatch.setenv("CACHE_PILES", "1")
        assert np.abs(a - X._moyenne_locale(p, q)).max() < 1e-5

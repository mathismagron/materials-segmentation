"""La carte posée sur le maillage : vote des vues, faces jamais vues, fichier lisible."""

import numpy as np

from labo.reel import surface_pleine as S


class Plan:
    """Un carré vu de face par deux caméras. Le quart haut droit est caché à la seconde."""

    C = {0: np.array([0, 0, 50.0]), 1: np.array([0, 0, 60.0])}

    class rayons:
        @staticmethod
        def occulte(p, d, t):
            return (p[:, 2] > 5)

    def masque(self, k):
        m = np.ones((40, 40), bool)
        if k:
            m[:20, 20:] = False
        return m

    def projeter(self, k, P):
        return P[:, 0] + 20, 20 - P[:, 1], np.full(len(P), 1.0)


def test_vote_et_trous(tmp_path):
    y, x = np.mgrid[-15:15, -15:15].astype(float)
    P = np.c_[x.ravel(), y.ravel(), np.zeros(x.size)]
    N = np.tile([0, 0, 1.0], (len(P), 1))
    c = np.ones((40, 40), np.int16)
    c[:, 20:] = 2
    P[0, 0] = 500.0  # jamais vu
    v = S.lire_vues(Plan(), {0: c, 1: c}, P, N)
    e, vue, accord = S.decider(v, P)
    assert not vue[0] and e[0] in (1, 2) and vue[1:].all() and accord[1:].min() == 1
    assert (e[1:] == np.where(np.rint(P[1:, 0] + 20) >= 20, 2, 1)).all()
    S.ecrire_nuage(tmp_path / "a.ply", P, S.TEINTES[e - 1])
    b = (tmp_path / "a.ply").read_bytes()
    assert b.startswith(b"ply") and len(b) == b.index(b"end_header\n") + 11 + 15 * len(P)

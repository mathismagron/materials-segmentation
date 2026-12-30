"""E179 : les mesures au pixel et leur examen, sur des fenêtres fabriquées."""

import types

import numpy as np
import pytest

from labo import examen
from labo import mesures_fines as M
from labo.fenetres import COTE


def _lampes(n=30):
    a = np.arange(n) * 2 * np.pi * 7 / n
    t = np.radians(np.repeat([18, 30, 42], n // 3))
    return np.c_[np.sin(t) * np.cos(a), np.sin(t) * np.sin(a), np.cos(t)]


def _fenetre(h, l, brillant=0.0, albedo=0.5):
    """Photos d'un relief `h` (en pixels) : mat, avec un reflet étroit en plus sur demande."""
    gy, gx = np.gradient(h)
    N = np.stack([-gx, -gy, np.ones_like(h)], -1)
    N /= np.linalg.norm(N, axis=-1, keepdims=True)
    demi = l + [0, 0, 1]
    demi /= np.linalg.norm(demi, axis=1, keepdims=True)
    I = albedo * np.einsum("yxi,li->lyx", N, l).clip(0) + brillant * np.einsum("yxi,li->lyx", N, demi).clip(0) ** 200
    return np.repeat(I[:, None], 3, 1).astype(np.float32)


def _bruit(h, etendue):
    from scipy import ndimage

    x = ndimage.gaussian_filter(h.normal(size=(COTE, COTE)), etendue, mode="wrap")
    return x / x.std()


def _mesurer(f, I, l, h=None):
    ok = np.ones((len(l), COTE, COTE), bool)
    I = I if h is None else I + h.normal(0, 0.002, I.shape).astype(np.float32)
    return f(I, ok, np.ones((COTE, COTE), bool), l.astype(np.float32), np.array([0, 0, 1.0], np.float32), np.eye(2))


def test_un_mat_ne_laisse_rien_et_un_reflet_laisse_des_motifs():
    h, l = np.random.default_rng(0), _lampes()
    relief = 0.15 * _bruit(h, 1.5)
    mat, brille = (_mesurer(M._residu, _fenetre(relief, l, b), l, h) for b in (0.0, 0.5))
    assert brille[1] > mat[1] + 3, "l'énergie qui se répond d'un pixel à l'autre"
    sombre = _mesurer(M._residu, _fenetre(relief, l, 0.0, 0.05), l, h)
    assert abs(sombre[1] - mat[1]) < brille[1] - mat[1], "le bruit d'un noir ne passe pas pour un reflet"


def test_des_fils_paralleles_ont_un_sens_et_un_grain_non():
    h, l = np.random.default_rng(1), _lampes()
    fils, grain = 0.2 * _bruit(h, (0.7, 6)), 0.2 * _bruit(h, 0.9)
    f, g = (_mesurer(M._sens, _fenetre(x, l), l, h) for x in (fils, grain))
    assert f[1] > 2 * g[1]


class _Banc(types.SimpleNamespace):
    def __len__(self):
        return len(self.m)


def _banc(ecart, graine=0):
    """Deux matières de quatre morceaux chacune. `x` : une mesure qui diffère de `ecart` entre elles, et change un peu d'un morceau à l'autre."""
    h = np.random.default_rng(graine)
    m, P = np.repeat([1, 2], 200), np.r_[np.c_[np.repeat(np.arange(8), 25) * 10.0, h.normal(size=(200, 2))], np.c_[np.repeat(np.arange(8), 25) * 10.0 + 200, h.normal(size=(200, 2))]]
    x = h.normal(size=(400, 3)) + ecart * (m[:, None] == 2) + 0.3 * np.repeat(h.normal(size=(16, 3)), 25, 0)
    return _Banc(m=m, P=P, N=np.zeros((400, 3)), noms=["", "a", "b"], x=x)


@pytest.mark.parametrize("ecart, bas, haut", [(0.0, 0.3, 0.7), (2.5, 0.95, 1.01)])
def test_l_examen_voit_une_vraie_difference_et_pas_une_place(ecart, bas, haut):
    bancs = {f"o{k}": _banc(ecart, k) for k in range(2)}
    S = examen.examiner(bancs, lambda b: b.x)
    for s in S.values():
        assert bas <= s["info"]["a", "b"] <= haut
        assert s["moitie"]["a"] < 0.75

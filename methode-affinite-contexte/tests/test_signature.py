"""E180 : la signature d'un tissu ne dépend ni de sa clarté, ni de l'inclinaison, mais bien de son dessin."""

import numpy as np

from labo import signature as S

C, L = 24, 30


def _photos(dessin, albedo=0.5, penche=0.0, bruit=0.002, graine=0, mm=0.25):
    """Un tissu fabriqué, `dessin(x, y)` : hauteur en mm. Photos [L, C, C] d'un mat éclairé par trente lampes en anneaux, et la prise de vue."""
    h = np.random.default_rng(graine)
    a = np.arange(L) * 2 * np.pi * 7 / L
    t = np.radians(np.repeat([18, 30, 42], L // 3))
    l = np.c_[np.sin(t) * np.cos(a), np.sin(t) * np.sin(a), np.cos(t)]
    J = np.diag([mm / np.cos(penche), mm])
    y, x = np.mgrid[:C, :C] - (C - 1) / 2
    u, v = J[0, 0] * x + h.uniform(0, 5), J[1, 1] * y + h.uniform(0, 5)
    d = 1e-3
    gx, gy = (dessin(u + d, v) - dessin(u - d, v)) / (2 * d), (dessin(u, v + d) - dessin(u, v - d)) / (2 * d)
    N = np.stack([-gx, -gy, np.ones_like(gx)], -1)
    N /= np.linalg.norm(N, axis=-1, keepdims=True)
    I = albedo * np.einsum("yxi,li->lyx", N, l).clip(0) + bruit * h.normal(size=(L, C, C))
    un = np.ones((C, C), bool)
    return I.astype(np.float32), np.ones((L, C, C), bool), un, l, np.array([np.sin(penche), 0, np.cos(penche)]), J


cote = lambda x, y: 0.04 * np.sin(2 * np.pi * x / 1.1)
toile = lambda x, y: 0.03 * (np.sin(2 * np.pi * x / 1.1) + np.sin(2 * np.pi * y / 1.1))


def _moyenne(dessin, **k):
    return np.mean([S.signature(*_photos(dessin, graine=g, **k))[:-2] for g in range(6)], 0)


def test_le_dessin_compte_plus_que_la_clarte_et_l_inclinaison():
    a, sombre, penche, autre = _moyenne(cote), _moyenne(cote, albedo=0.06, bruit=0.0005), _moyenne(cote, penche=0.8), _moyenne(toile)
    d = lambda x, y: np.abs(x - y)[:15].mean()  # les directions
    assert max(d(a, sombre), d(a, penche)) < 0.5 * d(a, autre)
    assert a[0:5].max() > 0.8, "des côtes n'ont qu'une direction"


def test_un_gros_pixel_ou_trop_peu_de_photo_se_tait():
    assert np.isfinite(S.signature(*_photos(cote, mm=1.1))[:-2]).all()
    x = S.signature(*_photos(cote, mm=1.1))
    assert not S.lisible(x[None])[0]
    I, ok, pur, l, v, J = _photos(cote)
    pur[:, 6:] = False
    assert np.isnan(S.signature(I, ok, pur, l, v, J)).all()


def test_la_metrique_se_garde(tmp_path):
    np.savez(tmp_path / "m.npz", W=np.eye(22, 3), biais=1.0, centre=np.zeros(22), echelle=np.ones(22))
    np.savez(tmp_path / "o.npz", x=np.r_[np.zeros((1, 22)), 2 * np.eye(22)[:1], np.zeros((1, 22))], lues=np.array([20, 20, 2]), vues=np.array([20, 20, 20]), pieces="abc")
    c, s, nom = S.cote_des_pieces(tmp_path / "o.npz", S.Metrique.lire(tmp_path / "m.npz"))
    assert np.isclose(c[0, 0], 1) and np.isclose(c[0, 1], -3) and s[0, 1] == 1 and s[0, 2] == 0 and nom == "abc"

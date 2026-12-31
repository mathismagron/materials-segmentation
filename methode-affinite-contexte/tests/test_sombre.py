import numpy as np

from labo.sombre import assombrir, permises, sans_les_vues


def test_le_canal_sombre_garde_le_fond():
    im = np.zeros((2, 2, 3), np.uint8)
    im[:] = (200, 40, 60)
    r = assombrir(im, np.array([[True, False], [True, True]]))
    assert (r[0, 0] == 40).all() and (r[0, 1] == (200, 40, 60)).all()


def test_ce_que_la_teinture_peut_expliquer():
    L = np.log(np.array([[0.217, 0.028, 0.033],    # cuir rouge
                         [0.035, 0.032, 0.031],    # cuir noir
                         [0.70, 0.70, 0.68],       # blanc
                         [0.25, 0.030, 0.030]]))   # un autre rouge
    sans = np.zeros(4)
    ok = permises(L, sans)
    assert ok[0, 1] and ok[1, 0] and ok[1, 3]
    assert not ok[2].any()                          # un blanc n'a pas de canal sombre
    assert not ok[0, 3]                             # même clarté : la chaîne ordinaire suffit
    assert not permises(L, np.array([2.5, 0, 0, 0]))[0].any()  # un métal ne se teint pas
    assert not permises(np.where(np.arange(4)[:, None] == 0, np.nan, L), sans)[0].any()


def test_le_gain_de_chaque_vue_s_en_va():
    vrai, gain = np.array([0.0, -2.0, 1.0, 0.5]), np.array([0.3, -0.7, 0.0])
    X = vrai + gain[:, None]
    X[0, 3] = X[2, 0] = np.nan
    r = sans_les_vues(X)
    assert np.allclose(r - r[1], vrai - vrai[1], atol=1e-6)

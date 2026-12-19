import numpy as np

from matseg.impression_s30 import auc, configurations, dispositifs, ondelettes, rendu, seuil_equilibre


def test_auc_et_seuil():
    assert auc(np.array([2., 3.]), np.array([0., 1.])) == 1.
    assert auc(np.array([1.]), np.array([1.])) == .5
    s, e = seuil_equilibre(np.array([2., 3.]), np.array([0., 1.]))
    assert 1 < s < 2 and e == 1.


def test_ondelettes_reconstruisent_une_constante():
    w = ondelettes(np.ones((16, 16, 2)))
    assert np.allclose(w, 0)


def test_impression_seule_ne_change_pas_les_normales():
    c = dict(scene="lisse_imprimee", periode=2., theta=0., alpha=3.5, contraste=.8, dephasage=0.,
             dome="serre", pas=.5, courbure=0., graine=1)
    d = dispositifs("serre")
    m, nm, rho = rendu(c, d, bruit=None)
    # Surface plane : chaque image vaut l'albédo fois un ombrage constant.
    rapport = m/m.mean((0, 1), keepdims=True)
    assert np.allclose(rapport, rapport[..., :1], atol=1e-9)
    assert np.allclose(nm[..., 2], 1)


def test_lots_separes():
    dev = {c["graine"] for c in configurations("developpement")}
    res = {c["graine"] for c in configurations("reserve")}
    assert not dev & res

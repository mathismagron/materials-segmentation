import numpy as np
from matseg.pics_locaux import groupes, profils, propager


def test_nombre_libre_et_validation():
    x = np.repeat(np.array([[0, 0, 0, 0], [1, 1, 0, 0], [2, 2, 1, 0]]), 30, axis=0)
    assert len(groupes(np.stack([x, x]))) == 3
    assert len(groupes(np.stack([x, np.zeros_like(x)]))) == 1
    assert len(groupes(np.zeros((2, 90, 4)))) == 1


def test_ajout_diffus_invisible():
    angles = np.radians([2, 4, 8, 20, 34, 36, 38, 40, 42, 44])
    n = np.array([[0., 0., 1.]])
    l = np.stack((np.sin(angles), np.zeros_like(angles), np.cos(angles)), axis=1)[None]
    d = dict(point=np.array([0]), n=n, p=n, l=l, v=n, lv=l[:, :, 2], drapeaux=np.zeros((1, len(angles))))
    ref = np.exp(-100*angles**2)[None, :, None]
    d["m"] = ref + .1*l[:, :, 2:]
    _, a = profils(d, np.array([True]))
    d["m"] += .25*l[:, :, 2:]
    _, b = profils(d, np.array([True]))
    assert np.allclose(a, b) and a.max() > 0


def test_propagation():
    p = np.zeros((100, 3))
    p[:, 0] = np.arange(100)
    n = np.tile([0., 0., 1.], (100, 1))
    c = np.zeros((100, 2))
    c[0, 1] = c[-1, 0] = 1
    labels, ancrages = propager(p, n, c, c.sum(1))
    assert ancrages.sum() == 2
    assert np.array_equal(labels, p[:, 0] >= 50)

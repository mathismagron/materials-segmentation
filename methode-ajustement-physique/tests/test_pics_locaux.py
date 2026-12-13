import numpy as np
from matseg.pics_locaux import groupes, profils, propager
from matseg.banc_exr import ombres_plateau, perturber
from matseg.pics_verifies import couts
from matseg.noter_exr import scores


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


def test_plateau_fini():
    p = np.array([[0., 0., 2.]])
    sources = np.array([[0., 0., -1], [4., 0., -1], [0., 0., 1], [1., 0., 2]])
    l = sources[None] - p[:, None]
    l /= np.linalg.norm(l, axis=2, keepdims=True)
    disque = dict(axe=[0, 0, 1], centre=[0, 0, 0], rayon=1)
    assert ombres_plateau(p, l, sources, disque).tolist() == [[True, False, False, False]]


def test_appariement_penalise_scission_et_fusion():
    y = np.array([0, 0, 1, 1])
    vus = np.ones(4, bool)
    assert scores(y, 1-y, vus)[0]["miou"] == 1
    assert scores(y, y*0, vus)[0]["miou"] == .25
    assert scores(y, np.array([0, 0, 1, 2]), vus)[0]["miou"] == .5


def test_verification_invariante_au_diffus_par_pose():
    n = np.array([[0., 0., 1.]])
    angles = np.radians(np.arange(6, 60, 3))
    l = np.stack([np.sin(angles), np.zeros_like(angles), np.cos(angles)], axis=1)
    l = np.tile(l, (2, 1, 1))
    d = dict(n=n, p=n, point=np.array([0, 0]), v=np.tile(n, (2, 1)), l=l, lv=l[:, :, 2],
             drapeaux=np.zeros(l.shape[:2]), vus=np.array([True]))
    d["m"] = .01 * np.exp(-5*angles)[None, :, None] + .1*l[:, :, 2:]
    a = couts(d)[0]
    d["m"] += np.array([.15, .41])[:, None, None] * l[:, :, 2:]
    assert np.allclose(a, couts(d)[0])
    perturber(d)
    assert np.allclose(np.sum(d["n0"] * n, 1), np.cos(np.radians(2.)))

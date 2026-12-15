import numpy as np
import pytest
import torch

from matseg.contrastes import analyser, champs, coupure, diffuser, transition
from matseg.vues_s28 import extraire, moities, tirage, variation


def test_reserve_sans_recouvrement():
    r = tirage(50000, "reserve")
    assert len(np.unique(r)) == 6000 and np.all(np.diff(r) > 0)
    for serie in ("developpement", "densite"):
        assert not np.intersect1d(tirage(50000, serie), r).size


def test_poses_partagees_une_seule_fois():
    poses = np.array([4, 4, 1, 0, 3, 5])
    a, b = moities(poses, 63)
    assert not np.intersect1d(a, b).size
    np.testing.assert_array_equal(np.union1d(a, b), np.unique(poses))
    np.testing.assert_array_equal(a, moities(poses[::-1], 63)[0])


def test_dispersion_ignore_un_gain_constant_et_les_mesures_non_valides():
    nl = torch.full((2, 1, 8), .75)
    m = torch.arange(24, dtype=torch.float32).reshape(1, 1, 8, 3).repeat(2, 1, 1, 1)
    m[1] *= .07
    ok = torch.ones_like(nl, dtype=torch.bool)
    ok[:, 0, -1] = False
    m[1, 0, -1] = 100.
    x = variation(m, nl, nl, nl, ok)
    torch.testing.assert_close(x[0], x[1])
    assert x[0, 0, 1] == 1
    assert not variation(m, nl, nl, nl, ~ok)[..., 1].any()


def test_extraction_sans_pose_sur_un_point():
    n = np.tile([0., 0., 1.], (3, 1))
    t = dict(points=np.eye(3), normales=n, debut=np.array([0, 2, 2, 3]), obs_pose=np.array([5, 6, 6]),
             drapeaux=np.zeros((3, 8), np.uint8), l=np.tile([0., 0., 1.], (3, 8, 1)),
             rvb_E=np.ones((3, 8, 3)), nh=np.ones((3, 8)), angle_lh=np.zeros((3, 8)))
    r = extraire(t, np.arange(3), lambda x: x[:, 0], 63)
    np.testing.assert_array_equal(r["comptes"][0, :, 0], [16, 0, 8])
    assert not r["comptes"][:, 1].any()
    assert r["signatures"].shape == (3, 3, 10)


def test_coupure_constante_et_separation_parfaite():
    assert coupure(np.ones(40))[1] == 0
    x = np.repeat([-3., 1.], [10, 30])
    t, gain = coupure(x)
    assert t == -1 and gain == pytest.approx(1)
    z, stats = analyser(np.tile(x[:, None], (3, 1, 1)), np.ones((3, len(x))))
    assert np.all(z == (x > 0)) or np.all(z == (x < 0))
    assert stats["accord"] == 1.


def test_signature_invalide_sans_vote():
    p = np.column_stack([np.arange(100), np.zeros((100, 2))])
    n = np.tile([0., 0., 1.], (len(p), 1))
    g = transition(p, n)
    r = dict(comptes=np.ones((3, 100, 12)), variation=np.zeros((3, 100, 2)),
             signatures=np.ones((3, 100, 4)))
    r["comptes"][:, :5] = 0
    r["signatures"][:, :5] = 200
    for mode in ("brut", "corrige"):
        x, w = diffuser(g, champs(r, mode), 2)
        assert not x.any() and w.max() > 0

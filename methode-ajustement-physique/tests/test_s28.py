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


def test_tirages_confirmation_entierement_disjoints():
    from matseg.confirmation import tirages
    ids = tirages(50000)
    assert ids.shape == (3, 6000) and len(np.unique(ids)) == 18000
    for serie in ("developpement", "densite", "reserve"):
        assert not np.intersect1d(ids, tirage(50000, serie)).size
    with pytest.raises(ValueError):
        tirages(30000)


def test_confirmation_fusion_ou_abstention():
    from matseg.confirmation import confirmer
    z = np.repeat([3, 5, 2], 4)
    pics = np.repeat([4, 8, 4], 4)
    np.testing.assert_array_equal(confirmer(z, "large", pics), pics == 8)
    np.testing.assert_array_equal(confirmer(z, "e061", pics), z)
    np.testing.assert_array_equal(confirmer(z, "local", pics*0), z)
    pics[4:6] = 4
    np.testing.assert_array_equal(confirmer(z, "large", pics), z)
    pics[6] = 4
    np.testing.assert_array_equal(confirmer(z, "large", pics), z)


def test_centres_reproductibles_et_mode_absent():
    from matseg.selection_s28 import separation
    y = np.repeat([0, 1], 10)
    r = dict(signatures=np.tile(np.eye(2)[y], (3, 1, 1)), comptes=np.ones((3, 20, 12)))
    assert separation(r, y) == 0.
    r["signatures"][1] = [1., 0.]
    assert separation(r, y) == 1.
    r["comptes"][1, :6] = 0
    assert separation(r, y) is None


def test_s28_inference_et_ablations_donnent_la_meme_partition():
    from matseg.selection_s28 import alternatives, segmenter
    p = np.column_stack([np.arange(300), np.zeros((300, 2))])
    n = np.tile([0., 0., 1.], (300, 1))
    signatures = np.tile(np.eye(2)[np.repeat([0, 1], 150)], (3, 1, 1))
    comptes = np.ones((3, 300, 12))
    comptes[0] = 2
    r = dict(points=p, normales=n, signatures=signatures, comptes=comptes)
    z, info = segmenter(**r)
    assert info["choix"] == "e061" and len(np.unique(z)) == 2
    np.testing.assert_array_equal(z, alternatives(r, toutes=True)[0]["e065"])
    comptes[1] = 0
    with pytest.raises(ValueError):
        segmenter(**r)
    comptes[:] = 0
    assert not segmenter(**r)[0].any()


def test_penalite_sursegmentation_et_points_sans_avis():
    from matseg.evaluer_s28 import score
    b = score(np.array([0, 0, 1, 1, -1]), np.array([3, 3, 4, 5, 6]))
    assert (b["k"], b["k_notes"], b["cible"]) == (4, 3, 2)
    assert b["miou"] == .75 and b["miou_sym"] == .5


def test_indices_non_tries_rejetes():
    from matseg.diffus import charger
    for ids in ([1, 0], [1, 1], [1, 2], [-1, 1]):
        with pytest.raises(ValueError):
            charger({"debut": [0, 1, 2]}, 2, indices=ids)


def test_permutation_conserve_les_appuis_communs():
    from matseg.temoins_s28 import permutation
    from matseg.partition_ouverte import appuis
    rng = np.random.default_rng(42)
    a, b = rng.binomial(1, .1, (2, 800, 12))
    nb = np.stack([a+b, a, b])
    ids = permutation(nb, 6701)
    np.testing.assert_array_equal(np.sort(ids), np.arange(len(ids)))
    assert (ids != np.arange(len(ids))).sum() > 700
    for x in nb:
        np.testing.assert_array_equal(appuis(x)[1], appuis(x[ids])[1])

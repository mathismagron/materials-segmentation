"""Décision unique par objet, sur des étiquettes fabriquées."""

import numpy as np

from hybride_unifie.decision_3d import affiner_bords, coordonnees, decider, etiquettes_par_pose, points_de_surface


def _ari_parfait(a, b):
    return len(np.unique(a)) == len(np.unique(b)) == len(np.unique(np.stack([a, b], 1), axis=0))


def _vues(vrai, n_poses=6, fraction=0.7, graine=0):
    """Étiquettes permutées par pose, chaque pose ne voyant qu'une partie de l'objet."""
    rng = np.random.default_rng(graine)
    n = len(vrai)
    e = np.full((n, n_poses), -1)
    for p in range(n_poses):
        vu = (np.arange(n) - rng.integers(n)) % n < fraction * n
        e[vu, p] = rng.permutation(vrai.max() + 1)[vrai[vu]]
    return e


def test_retrouve_le_partage_malgre_des_numeros_differents():
    vrai = np.repeat([0, 1, 2, 1], 100)
    assert _ari_parfait(decider(_vues(vrai)), vrai)


def test_corrige_une_pose_aveugle_et_une_pose_qui_coupe():
    vrai = np.repeat([0, 1], 200)
    e = _vues(vrai, fraction=1.0)
    e[:, 0] = 0
    e[:, 1] = np.where(np.arange(400) < 100, 2, vrai)
    assert _ari_parfait(decider(e), vrai)


def test_objet_homogene_reste_entier_si_peu_de_poses_le_coupent():
    e = _vues(np.zeros(300, dtype=int), fraction=1.0)
    e[:80, 2] = 1
    e[200:, 4] = 1
    assert len(np.unique(decider(e))) == 1


def test_une_coupe_vue_par_la_majorite_n_est_pas_effacee():
    vrai = np.repeat([0, 1], [380, 20])
    e = _vues(vrai, fraction=1.0)
    e[:, :2] = 0
    assert _ari_parfait(decider(e), vrai)


def test_bande_litigieuse_ne_devient_pas_un_materiau():
    e = np.repeat(np.repeat([0, 1], 200)[:, None], 5, axis=1)
    e[180:200, :3] = [1, 1, 0]
    assert len(np.unique(decider(e))) == 2


def test_ilot_que_nulle_pose_ne_distingue_rejoint_un_voisin():
    e = np.repeat(np.repeat([0, 1, 2, 3], 100)[:, None], 6, axis=1)
    e[190:210] = [0, 0, 1, 1, 3, 3]
    assert len(np.unique(decider(e))) == 4


def test_les_deux_faces_d_une_paroi_mince_restent_distinctes():
    g = np.stack(np.meshgrid(np.arange(10.0), np.arange(10.0)), -1).reshape(-1, 2)
    haut = np.c_[g, np.full(100, 0.2)]
    bas = np.c_[g, np.zeros(100)]
    n = np.repeat([[0, 0, 1.0], [0, 0, -1.0]], 100, axis=0)
    _, s = points_de_surface(coordonnees(np.r_[haut, bas], n, 1.0))
    assert not set(s[:100]) & set(s[100:])


def test_affinage_suit_la_majorite_et_ignore_la_pose_aveugle():
    xs = np.arange(0, 20, 0.25)
    x = coordonnees(np.c_[xs, np.zeros((len(xs), 2))], np.tile([0, 0, 1.0], (len(xs), 1)), 1.0)
    centres, surfel = points_de_surface(np.concatenate([x] * 4))
    vrai = (xs > 10.6).astype(int)
    label = [vrai, vrai, 1 - vrai, np.zeros(len(xs), dtype=int)]
    pose = np.repeat(np.arange(4), len(xs))
    lab = decider(etiquettes_par_pose(surfel, pose, np.concatenate(label), len(centres), 4))
    fins = affiner_bords([x] * 4, label, [lab[surfel[pose == i]] for i in range(4)], centres, lab)
    for f in fins:
        assert _ari_parfait(f, vrai)

import numpy as np

from labo.reel.note_attendue import secouer, separations


def test_secouer_rend_la_meme_somme_sans_secousse_et_bouge_un_seul_avis():
    h, n = np.random.default_rng(0), np.array([3.0, 5.0, 2.0])
    nn, Q = n[:, None] * n, h.normal(size=(2, 3, 3)) * 10
    tetes, poids, zero = h.normal(size=(3, 3)) * 10, [0.2, 0.5], 0.3
    M = {"n": n, "reseaux": Q, "T": 0.2 * Q[0] + 0.5 * Q[1] + tetes - zero * nn}
    assert np.allclose(secouer(M, poids, zero, np.zeros(3)), M["T"])
    assert np.allclose(secouer(M, poids, zero, np.array([0.1, 0, 0])) - M["T"], 0.02 * Q[0])
    assert np.allclose(secouer(M, poids, zero, np.array([0, 0, 0.1])) - M["T"], 0.1 * tetes)


def test_les_matieres_entieres_et_pures():
    M = {"e": np.r_[np.ones(10), 2 * np.ones(10)].astype(int), "l": np.arange(20), "noeud": np.arange(20)}
    assert separations(M, np.r_[np.zeros(10), np.ones(10)].astype(int)) == (2, 2)
    assert separations(M, np.zeros(20, int)) == (0, 2)


def test_le_pic_se_lit_sur_les_bonnes_pieces(tmp_path):
    import pytest

    from labo.reel.note_attendue import lecture_du_pic

    for nom, pieces in (("a", "x"), ("b", "y")):
        (tmp_path / nom).mkdir()
        np.savez(tmp_path / nom / "o.npz", pieces=pieces)
    dossiers = [tmp_path / "vide", tmp_path / "a", tmp_path / "b"]
    assert lecture_du_pic(dossiers, "o", "y") == tmp_path / "b"
    with pytest.raises(ValueError):
        lecture_du_pic(dossiers, "o", "z")

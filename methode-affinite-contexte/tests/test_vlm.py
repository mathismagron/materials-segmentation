"""Le grand modèle qui réunit les pièces (labo.vlm) : ses réponses se lisent sans perte, et rien d'autre que son avis ne décide."""
import json

import numpy as np
import pytest

from labo import vlm


def rep(*matieres, doutes=()):
    return {"materials": [{"pieces": p, "what": "", "confidence": c} for p, c in matieres], "doubts": [{"a": a, "b": b, "same_probability": x} for a, b, x in doutes]}


def test_une_reponse_incomplete_est_refusee():
    for r in (rep(([1, 2], 1)), rep(([1, 2], 1), ([2, 3], 1)), rep(([1, 2, 3, 4], 1))):
        with pytest.raises(ValueError):
            vlm.paires(r, 3)


def test_les_doutes_remplacent_la_confiance_des_groupes():
    P = vlm.paires(rep(([1, 2], 0.8), ([3], 0.4), doutes=[(1, 3, 0.6), (1, 9, 0.9)]), 3)
    assert P[0, 1] == pytest.approx(0.86) and P[1, 2] == pytest.approx(0.32) and P[0, 2] == P[2, 0] == 0.6


def test_les_numeros_au_hasard_reviennent_aux_memes_groupes(tmp_path):
    """Deux tirages aux numéros différents, la même réponse : le même avis."""
    vrai, L = {4: 0, 7: 0, 2: 1}, []
    for t, ordre in enumerate(([4, 7, 2], [2, 4, 7])):
        D = tmp_path / f"t{t}"
        D.mkdir()
        (tmp_path / f"t{t}.cle.json").write_text(json.dumps({"numero": {str(i + 1): k for i, k in enumerate(ordre)}, "groupe": []}))
        (tmp_path / "r").mkdir(exist_ok=True)
        (tmp_path / "r" / f"t{t}.json").write_text(json.dumps(rep(*(([i + 1 for i, k in enumerate(ordre) if vrai[k] == m], 0.9) for m in (0, 1)))))
        L.append(D)
    U, V = vlm.avis(L, tmp_path / "r", 8), vlm.avis(L[:1], tmp_path / "r", 8)
    assert np.allclose(U, V, equal_nan=True) and U[4, 7] > 0 > U[4, 2] and np.isnan(U[0, 1])
    k = [4, 7, 2]
    h = vlm.reunir_par_avis(U[np.ix_(k, k)], np.ones(3))
    assert h[0] == h[1] != h[2]


def test_la_reponse_en_lettres_se_relit():
    from labo import vlm_apprendre as A

    assert A.ligne([7, 2, 7, 5]) == "1:A 2:B 3:A 4:C"
    assert A.lire_ligne("1:A 2:B 3:A 4:C", 4) == ["A", "B", "A", "C"] and A.lire_ligne("1:A 3:A", 3) is None


def test_une_piece_n_a_qu_une_matiere_et_la_couleur_ne_la_dit_plus():
    from labo import vlm_apprendre as A

    m = np.zeros((90, 120), np.int32)
    m[5:85, 5:60], m[5:85, 60:115] = 1, 2
    im = np.full((90, 120, 3), 120, np.uint8)
    im[:40] = (200, 40, 40)
    for g in range(6):
        h = np.random.default_rng(g)
        p, mat = A.pieces_de(m, im, h)
        assert all(set(m[p == i]) == {j} for i, j in enumerate(mat)) and set(mat) == {1, 2}
        y = A.recolorier([im, im], p, mat, {2}, h)
        for i, j in enumerate(mat):
            if j == 2:  # un métal garde sa couleur
                assert np.abs(y[0][p == i].astype(int) - im[p == i]).max() <= 1


def test_des_cotes_deja_calculees_se_lisent_comme_les_reponses(tmp_path):
    D = tmp_path / "t3"
    D.mkdir()
    (tmp_path / "t3.cle.json").write_text(json.dumps({"numero": {"1": 2, "2": 0}, "groupe": []}))
    c = np.array([[0, 5.0], [1.0, 0]])
    np.savez(tmp_path / "t3.npz", memes=c, differents=-c)
    assert vlm.avis([D], tmp_path, 3)[2, 0] == 3.0 and np.isnan(vlm.avis([D], tmp_path, 3)[1, 0])


def test_l_aire_d_un_tri_parfait_vaut_un():
    from labo.vlm_juger import aire

    m = np.array([True, True, False, False])
    assert aire(np.array([3, 2, 1, 0.0]), m) == 1 and aire(np.array([0, 1, 2, 3.0]), m) == 0 and aire(np.zeros(4), m) == 0.5

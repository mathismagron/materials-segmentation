"""Réunir par le reflet : la couleur ne compte pas, deux groupes mats ne se réunissent jamais, et pas de chaîne."""

import numpy as np

from labo import reflets as R

LOBE = np.array([2.5, 2.4, 2.1, 1.8, 1.4, 1.0, 0.6, 0.3])
SANS = np.zeros(4)


def test_constantes_au_bon_endroit():
    from affinite_contexte.descripteurs import N_CANAUX

    assert (R.PROFIL, R.COUVERTURE, R.TEINTE) == (47, 60, 99) and R.TEINTE + 4 <= R.INCLINAISON < N_CANAUX


def test_meme_reflet_reuni_autre_lobe_ou_teinte_non():
    M = {0: np.r_[LOBE, SANS], 1: np.r_[LOBE + 0.1, SANS], 2: np.r_[LOBE * 0.6, SANS], 3: np.r_[LOBE, SANS + 0.6]}
    v = R.reunions(M)
    assert v[0] == v[1] and len({v[0], v[2], v[3]}) == 3


def test_deux_groupes_mats_ne_se_reunissent_pas():
    v = R.reunions({0: np.r_[LOBE * 0.3, SANS], 1: np.r_[LOBE * 0.3, SANS]})
    assert v[0] != v[1]


def test_pas_de_chaine():
    M = {k: np.r_[LOBE + 0.2 * k, SANS] for k in range(4)}
    v = R.reunions(M)
    assert 2 <= len(set(v.values())) <= 3 and all(R.pareils(M[a], M[b])[0] for a in M for b in M if v[a] == v[b])


def test_lecture_et_application():
    h = np.random.default_rng(0)
    x = np.zeros((125, 1000), np.float32)
    e = np.repeat([0, 1], 500)
    x[R.PROFIL:R.PROFIL + 8] = LOBE[:, None] + h.normal(0, 0.3, (8, 1000))
    x[R.COUVERTURE:R.COUVERTURE + 8] = np.log1p(1.0)
    M = R.resumer([R.lire_vue(x, e)] * 3)
    assert R.appliquer(R.reunions(M), e, 2).max() == 0
    assert np.array_equal(R.appliquer({0: 0, 1: 1, 2: 0}, np.array([0, 1, 2]), 3), [0, 1, 0])

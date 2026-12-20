import math

import numpy as np

from donnees import evaluation


def test_comparer_et_miou_symetrique():
    vrai = np.array([[1, 1, 2, 2], [1, 1, 2, 2]])
    pred = np.array([[7, 7, 3, 3], [7, 7, 3, 3]])
    res = evaluation.comparer(pred, vrai)
    assert res["miou"] == 1.0
    assert res["ari"] == 1.0
    assert evaluation.miou_symetrique(pred, vrai) == 1.0

    # Sur-segmentation : 4 groupes predits pour 2 vrais groupes
    sur = np.array([[1, 2, 3, 4], [1, 2, 3, 4]])
    assert evaluation.miou_hongrois(sur, vrai)[0] == 0.5
    assert evaluation.miou_symetrique(sur, vrai) == 0.25


def test_f1_frontieres_exact_et_tolerance():
    vrai = np.ones((10, 10), dtype=np.int32)
    vrai[:, 5:] = 2
    pred_exact = np.where(vrai == 1, 9, 4)
    r0 = evaluation.f1_frontieres(pred_exact, vrai, tolerance=0)
    assert r0["f1"] == 1.0 and r0["n_vrai"] == 10 and r0["n_pred"] == 10

    # Decale d'un pixel : 0 sans tolerance, 1 avec tolerance = 1
    pred_decale = np.ones((10, 10), dtype=np.int32)
    pred_decale[:, 6:] = 2
    assert evaluation.f1_frontieres(pred_decale, vrai, tolerance=0)["f1"] == 0.0
    assert evaluation.f1_frontieres(pred_decale, vrai, tolerance=1)["f1"] == 1.0


def test_f1_frontieres_objet_homogene_non_applicable():
    vrai = np.ones((8, 8), dtype=np.int32)
    pred_const = np.ones((8, 8), dtype=np.int32)
    r_const = evaluation.f1_frontieres(pred_const, vrai)
    assert math.isnan(r_const["f1"])
    assert math.isnan(r_const["precision"])
    assert math.isnan(r_const["rappel"])
    assert r_const["n_vrai"] == 0 and r_const["n_pred"] == 0
    assert r_const["densite_fausses"] == 0.0

    pred_faux = np.ones((8, 8), dtype=np.int32)
    pred_faux[:, 4:] = 2
    r_faux = evaluation.f1_frontieres(pred_faux, vrai)
    assert math.isnan(r_faux["f1"])
    assert r_faux["n_pred"] == 8
    assert r_faux["densite_fausses"] > 0.0


def test_f1_frontieres_sortie_constante_sur_multimateriaux():
    vrai = np.ones((8, 8), dtype=np.int32)
    vrai[:, 4:] = 2
    pred_const = np.ones((8, 8), dtype=np.int32)
    r = evaluation.f1_frontieres(pred_const, vrai)
    assert r["f1"] == 0.0 and r["n_vrai"] == 8 and r["n_pred"] == 0


def test_f1_frontieres_masque_annote_hors_fond_et_255():
    vrai = np.zeros((10, 10), dtype=np.int32)
    vrai[1:9, 1:5] = 1
    vrai[1:9, 5:9] = 2
    vrai[1, 5] = 255
    garder = (vrai > 0) & (vrai < 255)
    pred = np.where(vrai == 2, 10, 20)
    r = evaluation.f1_frontieres(pred, vrai, garder=garder, tolerance=1)
    assert r["n_vrai"] == 7
    assert r["f1"] == 1.0

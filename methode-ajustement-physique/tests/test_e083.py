import numpy as np
import pytest

from matseg import e083_signatures_denses as e083


def test_conservation_iou_etoile_bande():
    # Grille 10x10 avec une bande etroite de classe 2 (colonnes 4 et 5, T = 20)
    gt = np.ones((10, 10), dtype=np.int32)
    gt[:, 4:6] = 2
    garder = np.ones((10, 10), dtype=bool)

    # Decoupage aligne sur la bande -> IoU*_2 == 1.0
    reg_aligne = np.zeros((10, 10), dtype=np.int32)
    reg_aligne[:, 4:6] = 1
    reg_aligne[:, 6:] = 2
    c_ok = e083.conservation_decoupage(reg_aligne, gt, garder)
    assert c_ok["a_max"] == 1.0
    assert c_ok["iou_etoile_par_classe"]["2"] == 1.0

    # Decoupage grossier qui noie la bande dans une seule region -> A_max = 0.80, IoU*_2 = 0.20
    reg_un = np.zeros((10, 10), dtype=np.int32)
    c_ko = e083.conservation_decoupage(reg_un, gt, garder)
    assert c_ko["a_max"] == pytest.approx(0.80)
    assert c_ko["iou_etoile_par_classe"]["2"] == pytest.approx(0.20)


def test_kmeans_manquants_et_selection_k_rock():
    rng = np.random.default_rng(42)
    # 1 seul cluster bruite avec valeurs manquantes (modele rock)
    X_rock = rng.normal(0.0, 0.1, size=(120, 3))
    X_rock[rng.random((120, 3)) < 0.35] = np.nan
    X_rock[0] = [0.0, 0.0, 0.0]
    w_rock = np.ones(120)
    ds_r, labs_r = e083.courbe_distorsion(X_rock, w_rock, k_max=6)
    lam = 1.10 * max(max(0.0, ds_r[0] - ds_r[k - 1]) / (k - 1) for k in range(2, 7))
    k_rock, _, _ = e083.choisir_k(ds_r, labs_r, lam)
    assert k_rock == 1

    # 2 clusters bien separes avec items entierement manquants differes
    X_2 = np.vstack([rng.normal(0.0, 0.1, size=(60, 3)), rng.normal(2.5, 0.1, size=(60, 3))])
    X_2[0:5] = np.nan
    X_2[60:65, 0] = np.nan
    ds_2, labs_2 = e083.courbe_distorsion(X_2, np.ones(120), k_max=6)
    k_2, lab_2, _ = e083.choisir_k(ds_2, labs_2, lam)
    assert k_2 == 2
    assert (lab_2[0:5] == -1).all()
    assert (lab_2[5:] >= 0).all()


def test_propagation_et_couverture_100_q16():
    labels = np.array([0, -1, -1, 1], dtype=np.int32)
    aretes = np.array([[0, 1], [1, 2], [2, 3]], dtype=np.int32)
    coords = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [3, 0, 0]], dtype=np.float64)
    prop = e083.propager_graphe(labels, aretes, coords)
    assert prop.tolist() == [0, 0, 1, 1]

    masque = np.zeros((6, 6), dtype=bool)
    masque[1:5, 1:5] = True
    hit_y = np.array([1, 4])
    hit_x = np.array([1, 4])
    carte = e083.projeter_carte_masque(np.array([0, 1]), hit_y, hit_x, masque)
    assert (carte[masque] >= 0).all()
    assert (carte[~masque] == -1).all()


def test_f1_frontieres_homogene_et_multimateriaux():
    vrai_hom = np.ones((8, 8), dtype=np.int32)
    garder = np.ones((8, 8), dtype=bool)
    r_hom = e083.f1_frontieres(np.ones((8, 8), dtype=np.int32), vrai_hom, garder=garder, tolerance=1)
    assert r_hom["f1"] is None and r_hom["n_vrai"] == 0 and r_hom["densite_fausses"] == 0.0

    vrai_2 = np.ones((8, 8), dtype=np.int32)
    vrai_2[:, 4:] = 2
    r_const = e083.f1_frontieres(np.ones((8, 8), dtype=np.int32), vrai_2, garder=garder, tolerance=1)
    assert r_const["f1"] == 0.0 and r_const["n_vrai"] == 8
    r_ok = e083.f1_frontieres(np.where(vrai_2 == 1, 5, 9), vrai_2, garder=garder, tolerance=1)
    assert r_ok["f1"] == 1.0


def test_garde_anti_fuite_verite(tmp_path):
    verite = tmp_path / "verite" / "pose_00"
    verite.mkdir(parents=True)
    f = verite / "materiau.png"
    f.write_bytes(b"test")
    with e083._GARDE:
        with pytest.raises(RuntimeError, match="Fuite verite/"):
            open(f, "rb")

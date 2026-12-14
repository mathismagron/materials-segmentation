"""Contrôles d'E044 sans fichiers MARTINE."""

from itertools import product

import numpy as np
from scipy.sparse import csr_matrix, diags

from matseg import ajustement as aj
from matseg import bilan_contours as bilan
from matseg import contours, controle_couleur as cc, densite_contours
from matseg import pics_adaptatifs as pa


def ligne(n):
    return diags([1., 1.], [-1, 1], shape=(n, n), format="csr")


def test_seuil_de_decision_des_deux_groupes():
    taux = np.array([.003, .095])
    limite = densite_contours.seuil(taux)
    assert np.isclose(pa.kl(limite, taux[0]), pa.kl(limite, taux[1]))
    theta = limite * np.array([.99, 1.01])
    assert list(pa.affecter(theta, np.ones(2), taux, np.zeros((2, 3)))) == [0, 1]


def test_poids_energie_et_coupe_par_enumeration():
    # Deux blocs, une arête bon marché. Avec des poids unitaires on coupe ailleurs.
    w = np.array([1., .08, .9, .8])
    g = diags([w, w], [-1, 1], format="csr")
    u = np.array([[10., 0], [1., 0], [.2, 0], [0., 1.], [0., 10.]])
    for lam in (0.5, 1., 2.):
        def cout(z):
            return sum(u[i, k] for i, k in enumerate(z)) + lam * w[z[1:] != z[:-1]].sum()

        z = aj.couper(u, g, lam)
        assert np.isclose(aj.energie(u, g, lam, z), cout(z))
        assert np.isclose(cout(z), min(cout(np.array(c)) for c in product(range(2), repeat=5)))
        assert list(z) == [1, 1, 0, 0, 0]


def test_marge_et_exposition_avant_propagation():
    z = np.array([0, 0, 0, 2])
    u = np.array([[0, 4, 8], [0, 1, 9], [0, 99, 99], [7, 5, 1]], float)
    l = contours.preuve(z, u, np.array([True, True, False, True]))
    assert list(l.marge) == [4., 1., 0., 4.]
    assert list(l.sur) == [True, False, False, True]
    assert list(l.base) == [0, 0, 0, 1]
    assert l.couts.shape == (4, 2) and not l.couts[2].any()


def test_arete_vive_dans_une_zone_sans_reflet():
    n = np.array([[0., 0., 1.]] * 2 + [[.6, 0., .8]] * 4)
    g = ligne(6)
    u = np.zeros((6, 2))
    u[0, 1] = u[-1, 0] = 50
    l = contours.preuve(np.array([0, 0, 0, 0, 1, 1]), u, np.array([1, 0, 0, 0, 0, 1], bool))
    w = contours.ponderer(g, n, l.marge)
    assert w[1, 2] == w[2, 1] == 0 and w[3, 4] == 1
    assert contours.ponderer(g, n, np.ones(6) * 10)[1, 2] > .999
    for lam in (.5, 1., 2.):
        z, statut = contours.couper(l, g, w, lam)
        assert statut == "coupe" and list(z) == [0, 0, 1, 1, 1, 1]
        assert np.array_equal(contours.couper(l, g, g, lam)[0], l.base)


def test_groupe_faible_et_composante_sans_appui():
    g = ligne(4)
    u = np.array([[0., 10.], [0., 1.], [0., .1], [.2, 0.]])
    z = np.array([0, 0, 0, 1])
    l = contours.preuve(z, u, np.ones(4, bool))
    assert contours.couper(l, g, g)[1] == "groupe_sans_point_sur"
    u[3, 0] = 10
    l = contours.preuve(z, u, np.array([True, False, False, True]))
    vide = csr_matrix((4, 4))
    assert np.array_equal(contours.couper(l, vide, vide)[0], z)


def test_refuse_une_ile_sans_point_sur(monkeypatch):
    g = ligne(5)
    z = np.array([0, 0, 0, 0, 1])
    u = np.zeros((5, 2))
    u[0, 1] = u[-1, 0] = 4
    l = contours.preuve(z, u, np.ones(5, bool))
    monkeypatch.setattr(aj, "couper", lambda *args, **kwargs: np.array([0, 0, 1, 0, 1]))
    sortie, statut = contours.couper(l, g, g)
    assert statut == "region_sans_point_sur" and np.array_equal(sortie, z)


def test_coloration_alignee_ne_change_que_les_cellules_coupees():
    p = np.random.default_rng(42).normal(size=(600, 3))
    y = cc.matiere(p, "deux_matieres")
    cellule, _ = cc.cellules(p, "A")
    a = cc.coloration(p, "A")[0]
    c = cc.coloration(p, cc.ALIGNEE, y)[0]
    assert (a != c).any()
    for j in np.unique(cellule):
        ici = cellule == j
        assert len(np.unique(c[ici])) == len(np.unique(y[ici]))
        if len(np.unique(y[ici])) == 1:
            assert np.array_equal(a[ici], c[ici])


def test_scene_aretes_suit_les_normales():
    p = np.random.default_rng(0).normal(size=(100, 3))
    n = np.array([[0., 0., 1.], [.6, 0., .8]] * 50)
    y = cc.matiere(p, cc.ARETES, n)
    assert aj.ari(y, np.arange(100) % 2) == 1.


def test_controle_et_relecture_sans_donnees(tmp_path, monkeypatch):
    rng = np.random.default_rng(0)
    p = rng.normal(size=(60, 3))
    n = np.tile([0., 0., 1.], (len(p), 1))
    i = np.repeat(np.arange(len(p)), 4)
    l = np.tile([[0., 0., 1.], [.8, 0., .6], [0., .8, .6]] * 6, (len(i), 1, 1))
    d = dict(n0=n, i=i, v=n[i], l=l, lv=l[:, :, 2], drapeaux=np.zeros(l.shape[:2], np.uint8))
    vus = np.ones(len(p), bool)
    monkeypatch.setattr(cc, "donnees", lambda objet: (d, p, n, vus))
    bilan.controle("test", tmp_path)
    dossier = tmp_path / "test" / "deux_matieres"
    assert not bilan.bilan_scene(dossier)["e044_aretes"]["reussi"]
    with np.load(dossier / cc.ALIGNEE / "cartes.npz") as f:
        assert np.array_equal(f["e044_aretes"], f[bilan.BASE])
        assert f["expose"].all() and not f["sur"].any()


def test_base_identique_a_e042_quand_deux_taux(monkeypatch):
    p = np.random.default_rng(6).normal(size=(80, 3))
    n = np.tile([0., 0., 1.], (len(p), 1))
    vus = np.ones(len(p), bool)
    R = np.where(np.arange(len(p)) % 4, 30., 0.)
    K = R * np.where(p[:, 0] > 0, .3, 0.)
    s = {"point": np.arange(len(p))[:, None], "reflet": R[:, None] > 0}
    monkeypatch.setattr(pa.pics, "mesurer", lambda *args, **kwargs: s)
    monkeypatch.setattr(pa, "taux_depuis_pics", lambda *args: (R, K, np.array([.001, .3])))
    z, _ = pa.segmenter({}, None, p, vus, n)
    l = contours.mesurer({}, None, p, vus, n)
    assert np.array_equal(z, l.base) and len(np.unique(z)) == 2
    for _, essai, _ in contours.variantes(l, p, n):
        assert np.array_equal(essai[l.sur], z[l.sur]) and set(essai) == set(z)

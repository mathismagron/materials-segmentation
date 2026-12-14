import numpy as np

from matseg import pics, pics_angles
from tests.test_pics import scene


def test_exposition_compense_des_couvertures_differentes():
    # Même matière. Près du miroir une mesure sur deux donne un pic, loin une sur dix.
    # Le premier point voit surtout le miroir, le deuxième surtout les grands angles.
    s = {"point": np.repeat([0, 1], 40),
         "reflet": np.ones(80, bool),
         "theta": np.repeat([0.5, 7., 0.5, 7.], [30, 10, 10, 30]),
         "pic": np.zeros(80, bool)}
    s["pic"][0:15] = s["pic"][30] = True
    s["pic"][40:45] = s["pic"][50:53] = True
    exposition, taux = pics_angles.exposition(s, 3)
    assert np.allclose(taux[[0, -1]], [0.5, 0.1])
    assert exposition[2] == 0 and np.isclose(exposition.sum(), 80)
    assert np.allclose([16, 8] / exposition[:2], 0.3)
    s["pic"][:] = False
    assert not pics_angles.exposition(s, 3)[0].any()


def test_les_ablations_couvrent_les_trois_autres_combinaisons():
    options = list(pics_angles.ABLATIONS.values())
    assert {(o["doublement"], o["corriger"]) for o in options} == {(True, False), (True, True), (False, False)}


def test_absence_de_mesures_ne_cree_pas_un_materiau():
    d, m = scene()
    d["drapeaux"][:] = 1
    z, info = pics_angles.segmenter(d, m, np.zeros((42, 3)), np.arange(42) < 40)
    assert info["fenetres_avec_avis"] == 0
    assert z.shape == (42,) and not z.any()


def test_pic_absolu_accepte_un_exces_inferieur_au_diffus():
    d, m = scene()
    # Le diffus est connu et la même mesure proche du miroir reçoit un excès fixe.
    m[:] = np.maximum(d["l"][..., 2:3], 0) * 0.28
    proche = pics.mesurer(d, m)["reflet"]
    m[proche] += 0.15
    assert proche.any() and pics.mesurer(d, m, doublement=False)["pic"][proche].all()
    assert not pics.mesurer(d, m)["pic"][proche].all()


def test_cout_accepte_un_taux_superieur_a_un_et_propage_aux_voisins():
    tous = np.array([[0., 0, 0], [1., 0, 0], [0.9, 0, 0]])
    f = {"R": np.array([100, 100, 0]), "K": np.array([1, 150, 0]), "avis": np.array([True, True, False])}
    z = pics_angles.etiqueter(tous, f, np.array([0.01, 1.5]))
    assert z.tolist() == [0, 1, 1]

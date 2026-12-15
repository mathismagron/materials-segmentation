import numpy as np
import pytest

from matseg.courbes_s29 import FORMES, geometrie, rendre, visible
from matseg.stabilite_s29 import tirages, restreindre
from matseg.echelle import ECHELLE_RVB
from matseg.noter_s29 import accord, condition, METHODES
from matseg.ajout_s29 import ajouter
from matseg.temoins_s29 import couleur
from matseg.noter_ouverte import noter
from matseg.courbes_s29 import rendre_alpha
from matseg.inclusions_s29 import assembler, scenes
from matseg.representant_s29 import medoid
from matseg.vues_s28 import extraire
from matseg.trame_s29 import dispositifs, fscore, predire, rendu
from matseg.trame_affine import energie, reserve
import torch


def test_tirages():
    noyau, lots = tirages()
    for i in range(3):
        petit, grand = lots[6000, i], lots[20000, i]
        assert len(np.unique(petit)) == 6000 and len(np.unique(grand)) == 20000
        assert np.isin(petit, grand).all()
        j = (i+1) % 3
        np.testing.assert_array_equal(np.intersect1d(petit, lots[6000, j]), noyau)
        assert len(np.intersect1d(grand, lots[20000, j])) == 8000


def test_rayons():
    d = np.array([[0, 0, 1], [70, 0, 15], [20, 0, 10], [0, 1, -1]])
    assert visible(np.zeros(3), d, FORMES["cuvette"]).tolist() == [True, False, True, False]


@pytest.mark.parametrize("forme", FORMES)
def test_interventions(forme):
    g = geometrie(FORMES[forme], "ideal", 60)
    a, b, a2 = (rendre(g, 2, "ideal", v) for v in ("A", "B", "A2"))
    np.testing.assert_array_equal(a["rvb_E"], a2["rvb_E"])
    np.testing.assert_array_equal(a["drapeaux"], b["drapeaux"])
    assert np.any(a["rvb_E"] != b["rvb_E"])
    c = rendre(g, 2, "plafond", "A")
    sat = (a["rvb_E"]*ECHELLE_RVB).max(-1) >= .65
    np.testing.assert_array_equal(sat, (c["drapeaux"] & 4) != 0)
    h = geometrie(FORMES[forme], "normale", 60)
    np.testing.assert_array_equal(a["rvb_E"], rendre(h, 2, "normale", "A")["rvb_E"])
    dot = (a["normales"]*h[0]["normales"]).sum(1)
    np.testing.assert_allclose(np.degrees(np.arccos(dot)), 1.5)
    d = restreindre(c, np.arange(0, 60, 2), [4, 5])
    assert np.isin(d["obs_pose"], [4, 5]).all()
    np.testing.assert_array_equal(d["obs_point"], np.repeat(np.arange(30), np.diff(d["debut"])))


def test_stabilite_ne_vaut_pas_justesse():
    vrai = np.array([0, 0, 1, 1])
    z = {v: vrai for v in ("A", "B", "gris", "A2")}
    assert condition(vrai, z)["reussi"]
    assert not condition(vrai, {v: vrai*0 for v in z})["reussi"]
    z["A2"] = 1-vrai
    assert condition(vrai, z)["reussi"]
    z["A2"] = np.roll(vrai, 1)
    assert not condition(vrai, z)["reussi"]


def test_intersections():
    def cas(ids, labels):
        return dict(ids=np.array(ids), **{m: np.array(labels) for m in METHODES})
    a = cas([0, 1, 3, 5, 6], [1, 0, 1, 1, 1])
    b = cas([1, 2, 3, 5, 6], [1, 1, 0, 0, 1])
    resultat = accord(a, b, np.array([1, 3, 5]))
    assert resultat["n"] == 4
    assert resultat["mesures"]["e066"]["noyau"] == 1
    assert resultat["mesures"]["e066"]["commun"] < 1


def test_ajout_masque_et_diffus():
    g = geometrie(FORMES["selle"], "ideal", 40)
    t = rendre(g, 2, "ideal", "gris")
    t["E"] = np.ones_like(t["nh"])*2
    a = ajouter(t, "exact", "gris")
    b = ajouter(t, "ecrete", "gris")
    assert np.all(t["drapeaux"] == a["drapeaux"])
    assert np.count_nonzero(b["drapeaux"] != t["drapeaux"]) > 0
    assert b["rvb_E"].max() <= .45001
    c, vu = couleur(t, np.arange(40))
    c2, _ = couleur(a, np.arange(40))
    np.testing.assert_allclose((c2-c)[vu], .16, atol=1e-5)


@pytest.mark.parametrize("objet", ["plate", "straw_hat"])
def test_reserve_sans_donnees_reelles(tmp_path, monkeypatch, objet):
    from matseg import sources
    d = tmp_path / (objet+"_d8_50000")
    d.mkdir()
    y = np.array([0, 0, int(objet == "straw_hat"), -1])
    np.savez(d/"partition.npz", points=np.zeros((4, 3)), labels=y.clip(0), expose=np.ones(4, bool))
    for version in (0, 1):
        def simuler(nom, tier, points):
            assert (nom, tier) == (objet, "d8")
            return y, {"version": version}
        monkeypatch.setattr(sources, "labels_martine", simuler)
        if version == 0:
            with pytest.raises(ValueError, match="relue"):
                noter(tmp_path)
        else:
            b = noter(tmp_path)[objet]
            assert b["miou"] == 1 and b["notes"] == 3 and b["version"] == 1
    if objet == "straw_hat":
        y[2] = 0
        with pytest.raises(ValueError, match="ruban"):
            noter(tmp_path)


def test_medoid():
    a = np.array([0, 0, 1, 1])
    assert medoid([np.roll(a, 1), a, 1-a])[0] == 1
    assert medoid([a, a, a])[0] == 0


def test_partage_impose():
    from matseg.secteurs_s29 import PARTAGES, secteurs
    g = geometrie(FORMES["selle"], "large", 50, 7501, secteurs())
    t = rendre(g, 2, "large", "A")
    def calculer(poses):
        return extraire(t, np.arange(50), torch.nn.Flatten(), 0, partage=poses)
    a, b = [calculer(poses) for poses in PARTAGES.values()]
    np.testing.assert_array_equal(a["signatures"][0], b["signatures"][0])
    with pytest.raises(ValueError, match="disjoint"):
        calculer((np.arange(12), np.arange(11, 24)))


def test_plancher_modes():
    from matseg.partition_ouverte import modes
    z = np.eye(2)[[0]*995+[1]*5]
    assert len(modes(z)) == 1
    assert len(modes(z, fraction=0)) == 2


def test_pieces_sans_reappariement():
    from matseg.planche_s29 import pieces
    p = np.array([[0, 0, 0]]*5 + [[0, 110, 0]] + [[-60, 0, 0]]*2)
    y = np.array([0]*5 + [1]*3)
    z = np.array([4]*6 + [3]*2)
    assert pieces(p, y, z) == dict(bouton=1, bouton_retrouves=0, poignee=2, poignee_retrouves=2)


def test_effectifs_laiton():
    from matseg.planche_s29 import appuis_laiton
    y = np.full(5000, 2)
    nb = np.zeros((3, 5000, 5), int)
    nb[:2, :, 0] = 1
    assert appuis_laiton(y, nb) == dict(laiton=5000, laiton_appuis=5000, laiton_a=5000,
                                        laiton_b=0, laiton_modes=4000, minimum_mode=60)


def test_assemblage_par_point():
    c = FORMES["cuvette"]
    g = geometrie(c, "large", 50, 7301)
    net = torch.nn.Flatten()
    def calculer(a):
        t = rendre_alpha(g, a, "large", "A", 7302)
        return t, extraire(t, np.arange(50), net, 7304)
    y = next(y for cle, y, _, _ in scenes(g[0]["points"], c) if cle == "mat_9")
    assert y.sum() == 9
    t, r = assembler(y, calculer(np.full(50, .08)), calculer(np.full(50, .34)))
    u, s = calculer(np.where(y, .34, .08))
    for k in ("rvb_E", "drapeaux"):
        np.testing.assert_array_equal(t[k], u[k])
    for k in ("signatures", "comptes", "variation"):
        np.testing.assert_array_equal(r[k], s[k])


def test_frontieres_et_motif_plan():
    d = dispositifs("ouvert")
    for j in (0, 1):
        assert np.linalg.matrix_rank(d[j::2]) == 3
    m = rendu(.5, 0, 2, "plan", d, "B", 7401, bruit=False)
    assert not predire(m, d, .5)["local"].any()
    a = np.zeros((10, 10), int)
    a[:, 4:] = 1
    assert fscore(a, 1-a, .5) == 1
    assert fscore(a, np.zeros_like(a), .5) == 0
    assert fscore(a, np.fliplr(a), .5) == 0


def test_energie_affine():
    i, j = np.indices((19, 23), dtype=float)
    a = np.stack((.1*i-.3*j, .4*j), -1)
    b = a + .2
    brut, corrige = energie(a, b, 3)
    assert brut.min() > 0
    np.testing.assert_allclose(corrige, 0, atol=1e-12)
    assert len(set(x[0] for x in reserve())) == 264

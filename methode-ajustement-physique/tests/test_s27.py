import numpy as np
import pytest

from matseg.diagnostic_s27 import comparer, croiser
from matseg.partition_ouverte import partition
from matseg.modes_couverts import predire, verifier


def test_croisement_sans_recalcul():
    n = 60
    p = np.arange(n)[:, None] * [[1., 0., 0.]]
    normales = np.tile([0., 0., 1.], (n, 1))
    nb = np.ones((n, 12))
    nb[::7] = 0
    z = np.eye(3)[np.arange(n)//20]
    acquisitions = [z, z.copy(), np.tile(z[0], (n, 1))]
    labels, _, centres = croiser(p, normales, nb, acquisitions)
    assert list(map(len, centres)) == [3, 3, 1]
    assert not labels[:, 2].any()
    assert np.array_equal(labels[0], labels[1])
    for i, v in enumerate(acquisitions):
        assert np.array_equal(labels[i, i], partition(p, normales, v, nb)[0])


def test_permutation_et_groupes_perdus():
    a = np.array([0, 0, 1, 1, 2, 2])
    assert comparer(a, 2-a) == {"ari": 1., "ecarts": 0}
    assert comparer(a, a.clip(max=1))["ecarts"] == 2


@pytest.mark.parametrize("surface", ["courbure", "distance", "opposition"])
def test_deux_parois_proches(surface):
    from matseg.prolongement import prolonger
    p = np.array([[x, y, 0.] for y in (0., .1) for x in range(10)])
    n = np.repeat([[0., 1., 0.], [0., -1., 0.]], 10, axis=0)
    z = np.zeros(20, int)
    z[-1] = 1
    vus = np.zeros(20, bool)
    vus[[0, -1]] = True
    r = prolonger(p, vus, z, normales=n, voisins=6, surface=surface)
    np.testing.assert_array_equal(r, np.repeat([0, 1], 10))


def test_mode_peu_couvert_proche_et_mode_distinct():
    c = np.array([[1., 0., 0.], [.6, .8, 0.], [0., 0., 1.]])
    g = np.repeat(np.arange(3), 10)
    garder, taux = verifier(c, g, g == 0)
    assert garder.tolist() == [True, False, True]
    np.testing.assert_array_equal(taux, [1., 0., 0.])
    assert verifier(c, g, np.zeros(len(g), bool))[0].all()
    assert verifier(c, g, np.ones(len(g), bool))[0].all()


def test_retrait_et_interpolation_sans_nombre_fourni():
    p = np.arange(240.)[:, None] * [[1., 0., 0.]]
    n = np.tile([0., 0., 1.], (len(p), 1))
    z = np.repeat([[1., 0., 0.], [.6, .8, 0.], [0., 0., 1.]], 80, axis=0)
    nb = np.ones((len(p), 12))
    nb[80:160, 0] = 0
    nb[::11] = 0
    assert len(np.unique(partition(p, n, z, nb)[0])) == 3
    for strategie in ("retrait", "interpolation", "confiance"):
        e = predire(p, n, z, nb, strategie=strategie)
        assert e.shape == (len(p),) and set(e) == {0, 1}
        assert not predire(p, n, z, nb*0, strategie=strategie).any()


def test_e061_export_et_notation_sneakers(tmp_path, monkeypatch):
    from matseg import sources
    from matseg.noter_ouverte import noter
    from matseg.partition_ouverte import exporter
    p = np.arange(60.)[:, None] * [[1., 0., 0.]]
    n = np.tile([0., 0., 1.], (len(p), 1))
    y = (p[:, 0] > 29).astype(int)
    dossier = tmp_path/"sneakers_d4_50000"
    exporter(dossier, np.arange(len(p)), p, n, np.eye(2)[y], np.ones((len(p), 12)), e061=True)
    with np.load(dossier/"partition.npz") as r:
        assert str(r["origine"]) == "e061"
        assert np.array_equal(r["labels"], predire(p, n, np.eye(2)[y], np.ones((len(p), 12)),
                                                  strategie="confiance", relatif=True, graphe="opposition"))
    monkeypatch.setattr(sources, "labels_martine", lambda *args: (y*3, {"version": 1}))
    score = noter(tmp_path)["sneakers"]
    assert score["indices_matieres"] == [0, 3] and score["miou"] == 1.


def test_controle_nombre():
    from matseg.controle_nombre import forme, reference, dispositif
    p, n, _ = forme()
    np.testing.assert_allclose(np.linalg.norm(n.numpy(), axis=1), 1., atol=1e-6)
    for k in range(1, 6):
        assert len(np.unique(reference(p, k).numpy())) == k
    for nom, nb in (("spirale", 18), ("anneau", 12), ("calotte_spirale", 18), ("sphere_anneau", 12)):
        camera, led = dispositif(nom)
        assert camera.shape == (36, 3) and led.shape == (36, nb, 3)
    for a, b in (("spirale", "sphere_anneau"), ("anneau", "calotte_spirale")):
        np.testing.assert_array_equal(dispositif(a)[0].numpy(), dispositif(b)[0].numpy())


def test_choix_reproductible_a_seuil_fixe():
    from matseg.modes_couverts import E061
    from matseg.evaluer_modes import STABILITE
    assert dict(seuil=.5, **STABILITE["confiance_opposition"]) == E061
    c = np.array([[1., 0., 0.], [.6, .8, 0.], [0., 0., 1.]])
    g = np.repeat(np.arange(3), 10)
    # Un groupe avec quatre fois moins de couverture, exactement, reste admissible.
    premier = np.zeros(30, bool)
    premier[:8] = True
    premier[10:12] = True
    assert verifier(c, g, premier, relatif=True)[0].all()
    premier[11] = False
    assert verifier(c, g, premier, relatif=True)[0].tolist() == [True, False, True]


def test_appuis_par_matiere_sans_avis_et_indices_discontinus():
    from matseg.bilan_appuis import compter
    y = np.array([3, -1, 0, 0, 3, 5])
    z = np.array([0, 0, 1, 1, 0, 1])
    b = compter(y, np.arange(6) < 5, z, z*0)
    assert b["indices"] == [0, 3, 5] and b["tailles"] == [2, 2, 1]
    assert b["appuis"] == [2, 2, 0]
    assert b["base"]["ari_appuis"] == 1 and b["e061"]["ari_appuis"] == 0


def test_classement_appuis_apparie_et_ex_aequo():
    from matseg.classement_appuis import mesure
    p = np.column_stack([np.arange(100), np.zeros((100, 2))])
    n = np.tile([0., 0., 1.], (100, 1))
    y = np.arange(100) % 2
    # Chaque distance paire à un positif est à une unité d'une distance impaire.
    p = np.vstack([p, [120, 0, 0]])
    n = np.vstack([n, n[-1]])
    b = mesure(p, n, np.eye(2)[np.append(y, 0)], np.ones((101, 12)), np.append(y, -1))
    assert b["ancres"] == b["appuis"] == 100
    assert b["brutes"] == 1. and b["normales"] == .5

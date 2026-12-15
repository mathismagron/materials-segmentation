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

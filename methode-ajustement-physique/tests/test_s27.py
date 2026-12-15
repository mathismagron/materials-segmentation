import numpy as np

from matseg.diagnostic_s27 import comparer, croiser
from matseg.partition_ouverte import partition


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

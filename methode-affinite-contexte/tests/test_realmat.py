import numpy as np

from labo.realmat import paires


def scene():
    """Quatre bandes : deux teintes qui se croisent avec deux matières."""
    h = np.random.default_rng(0)
    m = np.zeros((200, 300), bool)
    m[:, 100:200] = True
    lab = np.zeros((200, 300, 3)) + 50.0
    lab[:100] = 80.0
    return m, lab + h.normal(0, 1, lab.shape)


def test_les_paires_ont_la_meme_couleur_et_evitent_le_trait():
    m, lab = scene()
    (a, b), (c, d) = paires(m, lab, np.random.default_rng(0))
    C, dans = lab.reshape(-1, 3), m.ravel()
    assert dans[a].all() and dans[b].all() and dans[c].all() and not dans[d].any()
    assert max(np.linalg.norm(C[a] - C[b], axis=1).max(), np.linalg.norm(C[c] - C[d], axis=1).max()) <= 8
    assert min(abs(x % 300 - k).min() for x in (a, b, c, d) for k in (99.5, 199.5)) > 3


def test_ni_la_distance_ni_la_couleur_ne_donnent_la_reponse():
    m, lab = scene()
    (a, b), (c, d) = paires(m, lab, np.random.default_rng(0))
    loin = lambda i, j: np.hypot(i // 300 - j // 300, i % 300 - j % 300)
    ecart = lambda i, j: np.linalg.norm(lab.reshape(-1, 3)[i] - lab.reshape(-1, 3)[j], axis=1)
    assert abs(np.log(loin(a, b).mean() / loin(c, d).mean())) < 0.25 and abs(ecart(a, b).mean() - ecart(c, d).mean()) < 0.5


def test_rien_a_comparer():
    m, lab = scene()
    lab[m] += 40
    assert paires(m, lab, np.random.default_rng(0)) is None

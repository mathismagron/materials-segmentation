import numpy as np

from matseg import controle_couleur as cc
from matseg import pics_adaptatifs as pa


def grille(n=40):
    x, y = np.meshgrid(np.arange(n, dtype=float), np.arange(n, dtype=float))
    return np.c_[x.ravel(), y.ravel(), np.zeros(n * n)]


def test_divergence_de_poisson():
    assert pa.kl(0.2, 0.2) == 0
    assert pa.kl(0.0, 0.3) == np.float64(0.3)
    assert pa.kl(0.3, 0.01) > pa.kl(0.3, 0.1) > 0


def test_propagation_sur_un_taux_constant():
    # Une seule matière : l'estimation adaptative doit rester proche du taux commun partout.
    p = grille()
    rng = np.random.default_rng(0)
    R = rng.poisson(30, len(p)).astype(float)
    K = rng.poisson(0.05 * R).astype(float)
    theta, N, pas = pa.propager(R, K, p, k_max=400)
    assert pas > 10
    assert np.abs(theta / 0.05 - 1).max() < 0.25
    assert (pa.affecter(theta, R, np.array([0.001, 0.05]), p) == 1).all()


def test_separation_d_une_marche():
    # Deux taux de part et d'autre de x = 20, un quart des points sans mesure.
    p = grille()
    rng = np.random.default_rng(1)
    y = (p[:, 0] >= 20).astype(int)
    R = rng.poisson(20, len(p)).astype(float) * (rng.random(len(p)) > 0.25)
    K = rng.poisson(np.where(y == 1, 0.15, 0.0005) * R).astype(float)
    theta, N, _ = pa.propager(R, K, p, k_max=400)
    z = pa.affecter(theta, R, np.array([0.001, 0.15]), p)
    # Les erreurs restent dans la colonne voisine de la frontière, côté sans pic : un espacement de décalage.
    assert (z == y).mean() > 0.97
    assert set(p[z != y, 0].astype(int)) <= {19}


def test_normales_opposees_ne_se_melangent_pas():
    # Deux faces d'une paroi mince, à 0,1 l'une de l'autre, de taux différents.
    p = grille(20)
    q = np.r_[p, p + [0, 0, 0.1]]
    n = np.r_[np.tile([0, 0, -1.0], (len(p), 1)), np.tile([0, 0, 1.0], (len(p), 1))]
    y = np.r_[np.zeros(len(p), int), np.ones(len(p), int)]
    R = np.full(len(q), 20.0)
    K = np.where(y == 1, 3.0, 0.0)
    theta, _, _ = pa.propager(R, K, q, n, k_max=100)
    assert np.allclose(theta[y == 1], 0.15) and np.allclose(theta[y == 0], 0)


def test_filtre_des_normales_independant_des_lots(monkeypatch):
    p = grille(11)
    n = np.random.default_rng(42).standard_normal(p.shape)
    d, j = pa.voisins(p, None, 25)
    d[(n[j] * n[:, None]).sum(2) <= 0] = np.inf
    monkeypatch.setattr(pa, "LOT", 7)
    df, jf = pa.voisins(p, n, 25)
    assert np.array_equal(d, df) and np.array_equal(j, jf)


def test_frontiere_courbe_du_controle():
    p = grille()
    y = cc.matiere(p, cc.COURBE)
    assert abs(y.mean() - cc.PART_COURBE) < 0.01
    assert np.array_equal(y, cc.matiere(p, cc.COURBE))


def test_erreurs_par_partie_apres_appariement():
    y = np.array([0, 0, 1, 1, 1])
    z = np.array([5, 5, 2, 5, 2])
    assert cc.erreurs(y, z, np.array([True, True, True, False, False])) == 0
    assert cc.erreurs(y, z, np.array([False, False, False, True, True])) == 1


def test_completer_garde_les_exposes():
    p = np.arange(6, dtype=float)[:, None] * [1.0, 0, 0]
    x = np.array([True, False, False, False, False, True])
    z = pa.completer(np.array([3, 9, 9, 3, 3, 7]), x, p)
    assert list(z) == [0, 0, 0, 1, 1, 1]

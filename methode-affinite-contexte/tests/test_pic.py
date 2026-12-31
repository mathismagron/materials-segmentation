import numpy as np

from labo.pic import carreaux, deux_matieres, pics, resume, teintes_des_pieces
from labo.reunir import par_la_cote

NICKEL, CUIVRE, LAITON, ACIER = np.array([0.09, -0.14]), np.array([0.41, -0.17]), np.array([0.27, -0.74]), np.array([0.05, -0.05])


def groupe(t, h, bruit=0.01, n=4):
    return resume(t + bruit * h.normal(size=(n, 2)))


def test_deux_metaux_se_separent_et_un_rebond_non():
    h = np.random.default_rng(0)
    G = [groupe(t, h) for t in (NICKEL, CUIVRE, LAITON, ACIER)]
    assert deux_matieres(G[0], G[1]) and deux_matieres(G[1], G[2]) and deux_matieres(G[0], G[2]) and deux_matieres(G[3], G[1])
    assert not deux_matieres(G[0], G[3])                      # deux gris : la couleur n'en dit rien
    assert not deux_matieres(groupe(1.9 * CUIVRE, h), G[1])   # le même cuivre, vu dans lui-même
    assert not deux_matieres(None, G[1])                      # sans pic, il se tait


def test_un_pic_garde_la_couleur_du_metal_et_oublie_les_satures():
    h = np.random.default_rng(1)
    I = 0.02 * np.ones((30, 24, 24, 3)) * (0.5, 1.0, 2.0)     # un diffus bleu
    metal = np.exp([0.41, 0.0, -0.17])
    I[3, 2:22, 2:22] = 1.5 * metal
    I[7, 2:22, 2:22] = 5.0                                    # une lampe saturée, blanche
    s = np.zeros((30, 24, 24), bool)
    s[7] = True
    E, vu = pics(I, s)
    L = carreaux(E, vu, np.zeros((24, 24), int), 0) + carreaux(E, vu, np.zeros((24, 24), int), 1)
    T = teintes_des_pieces(L, 2)
    assert np.allclose(T[0], (0.41, -0.17), atol=0.02) and np.isnan(T[1]).all()
    assert h is not None


def test_le_veto_tient_pendant_toute_la_reunion():
    n, e = np.ones(8), np.repeat([0, 1], 4)
    T = np.where(e[:, None] == e, 4.0, 1.5)                   # nickel et cuivre, que la somme réunit
    t = np.where(e[:, None] == 0, NICKEL, CUIVRE)
    assert len(np.unique(par_la_cote(T, n, -0.6))) == 1
    g = par_la_cote(T, n, -0.6, teintes=t)
    assert len(np.unique(g)) == 2 and all(len(np.unique(g[e == k])) == 1 for k in (0, 1))
    assert len(np.unique(par_la_cote(T, n, -0.6, teintes=np.full((8, 2), np.nan)))) == 1

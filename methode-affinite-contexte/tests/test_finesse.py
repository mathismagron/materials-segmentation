import numpy as np

from labo.finesse import nettete, silence


def test_une_bande_etroite_est_floue():
    g = np.zeros((120, 200), int)          # un objet de 200 cellules d'un pixel : un carré en couvre 3,1
    g[:, 100:102] = 1                      # une bande de deux cellules
    g[40:80, 20:60] = 2
    vues = [(g.ravel(), {"forme": (120, 200, 1), "cellules": np.arange(g.size)})] * 2
    n = nettete(vues, 4)
    assert n[1] < 0.75 < 0.9 < n[2] < n[0] < 1 and np.isnan(n[3])
    fin = np.where(np.arange(200) % 8 < 1, 1, 0) * np.ones((120, 1), int)
    assert nettete([(fin.ravel(), vues[0][1])], 2)[1] < 0.5


def test_la_moins_nette_decide():
    s = silence(np.array([0.95, 0.65, 0.3, np.nan]))
    assert np.allclose(s[0], [0, 0.5, 1, 0]) and np.allclose(s[1], [0.5, 0.5, 1, 0.5]) and np.allclose(s, s.T)

from itertools import product

import numpy as np
import pytest

from matseg.plafond_contours import diagnostic
from matseg.transfert_pics import noter


def test_plafond_par_enumeration():
    y = np.array([0, 0, 1, 1, 0, 1, 0, -1])
    z = np.array([1, 1, 0, 0, 1, 1, 0, 1])
    sur = np.array([1, 0, 1, 0, 1, 1, 0, 1], bool)
    expose = np.array([1, 1, 1, 0, 1, 1, 0, 1], bool)
    possibilites = []
    for libre in product(range(2), repeat=(~sur).sum()):
        essai = z.copy()
        essai[~sur] = libre
        possibilites.append(noter(y, essai, expose)["miou"])
    r = diagnostic(y, z, sur, expose)
    assert r == diagnostic(y, 1 - z, sur, expose)
    assert r["plafond"] == max(possibilites) and r["miou"] < r["plafond"] < 1.
    assert sum(r["points"].values()) == 7
    assert r["erreurs"] == {"surs": 1, "exposes_douteux": 0, "jamais_exposes": 1}


def test_pas_de_plafond_binaire_pour_un_groupe():
    with pytest.raises(ValueError, match="deux groupes"):
        diagnostic(np.arange(2), np.zeros(2, int), np.ones(2, bool), np.ones(2, bool))

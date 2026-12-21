import math
from types import SimpleNamespace

import numpy as np
import pytest

from hybride_unifie.relief import relief_median, seuil_relief


def _objet(pente, n=50):
    m = np.full((n, 8), 0.5)
    m[:, 0] = pente
    m[:5, 0] = np.nan
    return SimpleNamespace(micro_relief=m)


def test_seuil_entre_spheres_et_rock():
    seuil = seuil_relief([_objet(0.005), _objet(0.01)], _objet(0.04))
    assert seuil == pytest.approx(0.02)
    assert relief_median(_objet(0.17)) > seuil > relief_median(_objet(0.006))


def test_sans_marge_ou_sans_mesure():
    assert seuil_relief([_objet(0.01)], _objet(0.015)) == math.inf
    assert relief_median(_objet(np.nan)) == 0.0
    with pytest.raises(ValueError):
        relief_median(SimpleNamespace(micro_relief=None))

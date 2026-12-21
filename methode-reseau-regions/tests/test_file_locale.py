"""Contrôle des frontières encore admissibles après une fusion locale."""

import numpy as np
import pytest

from reseau_regions.solveur import _rag1_agglomeration
from reseau_regions.types import ConfigSolveur


def groupes(aretes, scores, cfg):
    n = np.max(aretes) + 1
    m = len(scores)
    labels, _ = _rag1_agglomeration(
        n, np.array(aretes), np.ones(m), np.array(scores), np.zeros(m), np.zeros(m),
        np.ones((n, 2)), np.ones(n), None, cfg,
    )
    return labels.tolist()


@pytest.mark.parametrize("poids", [0.0, 0.1])
def test_voisin_du_groupe_conserve(poids):
    # 0 absorbe 1. L'arête 0-2 garde son score de 0,10, inférieur au seuil de 0,25.
    aretes = [(0, 1), (0, 2)]
    scores = [0.05, 0.10]
    assert groupes(aretes, scores, ConfigSolveur(tau_loc=0.25)) == [0, 0, 1]  # référence E005
    cfg = ConfigSolveur(tau_loc=0.25, poids_emb_loc=poids, file_locale_complete=True)
    assert groupes(aretes, scores, cfg) == [0, 0, 0]


@pytest.mark.parametrize("poids", [0.0, 0.1])
def test_frontiere_commune_recalculee(poids):
    # La nouvelle frontière vaut (0,10 + 0,90) / 2. Ne pas réutiliser l'ancien 0,10.
    cfg = ConfigSolveur(tau_loc=0.25, poids_emb_loc=poids, file_locale_complete=True)
    assert groupes([(0, 1), (0, 2), (1, 2)], [0.05, 0.10, 0.90], cfg) == [0, 0, 1]

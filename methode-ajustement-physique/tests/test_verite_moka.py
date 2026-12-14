import numpy as np
import pytest

from matseg import etape_c, sources

NOMS = [{"nom": n} for n in ("aluminium", "plastique_noir", "laiton")]


def faux_labels(materiaux):
    def labels(objet, tier, points):
        return np.array([0, 1, 2, -1, 2])[: len(points)], {"version": 1, "materiaux": materiaux}
    return labels


def test_references(monkeypatch):
    monkeypatch.setattr(sources, "labels_martine", faux_labels(NOMS))
    p = np.zeros((5, 3))
    assert etape_c.verite_moka(p, "labels_3").tolist() == [0, 1, 2, -1, 2]
    assert etape_c.verite_moka(p, "labels_2").tolist() == [0, 1, -1, -1, -1]
    assert etape_c.verite_moka(p).tolist() == [0, 1, -1, -1, -1]
    assert np.array_equal(etape_c.verite_moka(p, "geometrique"), etape_c.annoter_moka(p))


def test_matieres_inattendues(monkeypatch):
    monkeypatch.setattr(sources, "labels_martine", faux_labels(NOMS[:2]))
    with pytest.raises(ValueError):
        etape_c.verite_moka(np.zeros((5, 3)), "labels_2")

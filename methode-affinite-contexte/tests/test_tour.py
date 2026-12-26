"""Option « tour complet » de l'usine : des caméras tout autour, des références qui font le tour, un tirage reproductible."""

import random
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("torch")

from labo.sim2.produire import vues_du_tour
from labo.sim2.usine import POSES_TOUR, cameras_tour, poses_reparties


def _azimuts(C):
    return np.sort(np.degrees(np.arctan2(C[:, 1], C[:, 0])) % 360)


def _trou(a):
    return float(np.diff(np.r_[a, a[0] + 360]).max())


@pytest.mark.parametrize("n", POSES_TOUR)
def test_les_cameras_font_le_tour(n):
    for graine in range(20):
        C = cameras_tour(random.Random(graine), 600.0, n).numpy()
        assert len(C) == n and _trou(_azimuts(C)) < 1.7 * 360 / n
        e = np.degrees(np.arcsin(C[:, 2] / np.linalg.norm(C, axis=1)))
        assert e.min() > 5 and e.max() < 81 and e.std() > 8
        assert (np.abs(np.linalg.norm(C, axis=1) / 600 - 1) < 0.041).all()


def test_les_references_font_le_tour():
    for graine in range(20):
        C = cameras_tour(random.Random(graine), 600.0, 32).numpy()
        r = poses_reparties(C, 8)
        assert r[0] == 0 and len(set(r)) == 8
        assert _trou(_azimuts(C[r])) < 135
    assert sorted(poses_reparties(C, 100)) == list(range(32))


def test_tirage_reproductible():
    a, b = (cameras_tour(random.Random("tour 3"), 600.0, 24).numpy() for _ in range(2))
    assert np.array_equal(a, b) and poses_reparties(a, 9) == poses_reparties(b, 9)


def test_chaque_reference_lit_ses_voisines():
    C = cameras_tour(random.Random(1), 600.0, 48).numpy()
    desc = {"C": C.tolist()}
    d = C / np.linalg.norm(C, axis=1, keepdims=True)
    for ref in poses_reparties(C, 8):
        vues = vues_du_tour(random.Random(ref), desc, ref)
        assert vues[0] == ref and len(vues) == len(set(vues)) and 4 <= len(vues) <= 12
        assert np.degrees(np.arccos(np.clip(d[vues] @ d[ref], -1, 1))).max() < 63


def test_meme_objet_avec_ou_sans_tour():
    """Famille sans modèle 3D, mais avec la banque de matières, présente sur la seule machine."""
    pytest.importorskip("skimage")
    if not (Path.home() / "s/banque/fiches.json").exists():
        pytest.skip("pas de banque de matières")
    from labo.sim2.usine import fabriquer, recette

    (a, ga), (b, gb) = (fabriquer(5, None, "pierre_galet", tour=t) for t in (False, True))
    assert all(np.array_equal(ga[k], gb[k]) for k in ("v", "f", "e")) and a["mats"] == b["mats"] and a["I0"] == b["I0"]
    assert len(b["C"]) in POSES_TOUR and len(b["R"]) == len(b["C"]) and b["tour"] and "tour" not in a
    assert recette(b)["tour"] and "tour" not in recette(a)
    assert fabriquer(5, None, "pierre_galet", tour=True)[0]["C"] == b["C"]

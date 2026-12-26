"""Noteur des objets réels sur des cartes et une vérité fabriquées."""

import json

import numpy as np
import pytest
from PIL import Image

from labo.reel.noter import carte_pleine, noter_cartes, noter_surface, voter_points


def _npz(f, groupes, decalages=(0.0, 1.0)):
    """Grille 4 x 4 de cellules de 2 pixels, posée en (2, 2) : deux moitiés, et un seul groupe au second décalage."""
    cel = np.arange(16)
    e = np.asarray(groupes, np.uint8)
    np.savez(f, e=e, tous=np.stack([e, np.zeros(16, np.uint8)]), decalages=np.array(decalages), forme=np.array([4, 4, 2]), origine=np.array([2, 2]), cellules=cel)


def test_carte_pleine(tmp_path):
    _npz(tmp_path / "c.npz", [0, 0, 1, 1] * 4)
    c, couvert = carte_pleine(tmp_path / "c.npz", (12, 12), 0.0)
    assert couvert.sum() == 64 and c[2, 2] == 1 and c[2, 9] == 2 and c[0, 0] == 1 and c[11, 11] == 2
    assert set(np.unique(carte_pleine(tmp_path / "c.npz", (12, 12), 1.0)[0])) == {1}
    with pytest.raises(ValueError):
        carte_pleine(tmp_path / "c.npz", (12, 12), 0.5)


def test_voter_points():
    a, b = np.full((4, 4), 1), np.full((4, 4), 2)
    lignes = np.array([[0, 1, -1], [0, 1, -1], [0, -1, -1]])
    e = voter_points([a, b, b], lignes, np.where(lignes >= 0, 0, -1))
    assert e.tolist() == [2, 1, 0]


def _verite(racine, objet):
    base = racine / "essai" / objet / "verite"
    (base / "d8" / "pose_00").mkdir(parents=True)
    (base / "materiaux.json").write_text(json.dumps({"materiaux": [{"nom": "a"}, {"nom": "b"}]}), encoding="utf-8")
    m = np.zeros((12, 12), np.uint8)
    m[2:10, 2:6], m[2:10, 6:10], m[2, 2] = 1, 2, 255
    for nom, carte in (("materiau", m), ("zone", np.zeros_like(m))):
        Image.fromarray(carte).save(base / "d8" / "pose_00" / f"{nom}.png")
    np.save(base / "materiau_faces.npy", np.array([1, 1, 2, 2, 255], np.uint8))
    np.save(base / "zone_faces.npy", np.zeros(5, np.uint8))
    return m


def test_notes(tmp_path, monkeypatch):
    pytest.importorskip("donnees.notation")
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    _verite(tmp_path, "cube")
    _npz(tmp_path / "c.npz", [0, 0, 1, 1] * 4)
    c, couvert = carte_pleine(tmp_path / "c.npz", (12, 12), 0.0)
    r = noter_cartes("essai", "cube", "d8", {0: c}, {0: couvert}, False)
    assert r["principale"]["ari"] == 1 and r["principale"]["k_predit"] == 2 == r["principale"]["k_vrai"]
    assert r["part_comblee"] == 0 and r["part_notee"] == pytest.approx(63 / 64)
    s = noter_surface("essai", "cube", np.array([1, 1, 2, 2, 7]), np.arange(5))
    assert s["principale"] == {"ari": 1.0, "k_predit": 2, "k_vrai": 2}

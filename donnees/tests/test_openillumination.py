"""Lecture d'OpenIllumination sur un petit objet fabriqué, sans réseau."""

import json

import numpy as np
import pytest
from PIL import Image

from donnees import geometrie, openillumination as oi, paquets

HAUT, LARGE = 400, 300


@pytest.fixture
def jeu(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    monkeypatch.setattr(oi, "TAILLE", (HAUT, LARGE))
    monkeypatch.setattr(oi, "VUES", ["A1", "A2"])
    monkeypatch.setattr(oi, "COTE_MAX", 60)
    d = tmp_path / oi.JEU / "brut" / "boule"
    (d / "masques").mkdir(parents=True)
    h = np.random.default_rng(0)
    np.save(d.parent / "light_pos.npy", h.normal(size=(142, 3)))
    trame = {"camera_angle_x": 0.3, "transform_matrix": np.block([[np.eye(3), np.array([[0], [0], [-1.0]])], [np.zeros((1, 3)), 1]]).tolist()}
    (d / "transforms_train.json").write_text(json.dumps({"frames": {"A1": trame}}))
    (d / "transforms_test.json").write_text(json.dumps({"frames": {"A2": trame}}))
    v, u = np.mgrid[:HAUT, :LARGE]
    masque = np.hypot(v - 180, u - 150) < 50
    for vue in oi.VUES:
        Image.fromarray(masque.astype(np.uint8) * 255).save(d / "masques" / f"{vue}.png")
        (d / vue).mkdir()
        for j in oi.choisir_lampes(np.load(d.parent / "light_pos.npy"), oi.calibration(), 5):
            image = np.full((HAUT, LARGE, 3), 10, np.uint8)
            image[masque] = 110
            Image.fromarray(image).save(d / vue / f"{j:03d}.jpg", quality=95)
    return tmp_path


def test_lampes_reparties_sans_celles_que_le_support_cache():
    cal = oi.calibration()
    assert len(cal["gains"]) == 142 and len(cal["points_principaux"]) == len(oi.VUES)
    p = np.random.default_rng(1).normal(size=(142, 3))
    choix = oi.choisir_lampes(p, cal, 30)
    assert len(set(choix)) == 30 and 0 not in choix
    assert (oi.lampes_monde(p, cal)[choix, 1] < oi.MM * np.sin(np.radians(45)) + 1e-6).all()


def test_couper_les_faces_garde_la_surface_et_les_filles_a_la_suite():
    S = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0.5]], float)
    F = np.array([[0, 1, 2], [1, 3, 2]])
    s, f = oi.raffiner(S, F, 2)

    def aire(s, f):
        return np.linalg.norm(np.cross(s[f[:, 1]] - s[f[:, 0]], s[f[:, 2]] - s[f[:, 0]]), axis=1) / 2

    assert len(f) == 32 and np.allclose(aire(s, f)[:16].sum(), aire(S, F)[0]) and np.allclose(aire(s, f)[16:].sum(), aire(S, F)[1])
    assert len(np.unique(s.round(9), axis=0)) == len(s)  # les deux faces partagent leurs nouveaux sommets
    n = np.cross(s[f[:, 1]] - s[f[:, 0]], s[f[:, 2]] - s[f[:, 0]])
    assert (n[:16, 2] > 0).all()
    assert oi.vers_origine(np.r_[np.full(16, 3), np.full(9, 7), np.full(7, 1)]).tolist() == [3, 7]


def test_convertir_cadre_reduit_et_se_relit(jeu):
    sortie, q = oi.convertir("boule", 5, maillage=False)
    assert q == 2
    obj = geometrie.charger(oi.JEU, "boule")
    assert obj.n_poses == 2 and obj.n_led == 5 and obj.centile_sans_reflets == 80
    cal, contenu = oi.calibration(), obj.contenu
    image, masque = obj.image(0, 2), obj.masque(0)
    attendu = 100 / (255 * cal["blanc"] * cal["gains"][contenu["lampes"][2]])
    assert abs(np.median(image[masque]) - attendu) < 0.05 * attendu
    # Un point du monde tombe au même endroit dans la photo entière et dans la photo réduite.
    K, R, C = oi.cameras(oi.brut("boule"), cal)["A1"]
    p = np.array([[12.0, -30.0, 40.0]])
    pc = (p - C) @ R
    u, v = (K[:2] @ (pc[0] / pc[0, 2]))[:2]
    y0, _, x0, _ = contenu["poses"][0]["cadre"]
    ligne, colonne, _ = obj.projeter(0, p)
    assert np.allclose([colonne[0], ligne[0]], [(u - x0 - 0.5) / 2, (v - y0 - 0.5) / 2])
    assert oi.morceau(obj, 0, 2, (10, 10, 30, 20), (slice(0, 1), slice(0, 1))).shape == (20, 40, 3)


def test_convertir_garde_le_recalage(jeu):
    sortie, _ = oi.convertir("boule", 5, maillage=False)
    contenu = json.loads((sortie / "objet.json").read_text(encoding="utf-8"))
    contenu["poses"][1]["K"][0][2] += 2.5
    contenu["poses"][1]["recalage"] = [2.5, 0.0]
    contenu["deformation"] = paquets.DEFORMATION
    (sortie / "objet.json").write_text(json.dumps(contenu))
    oi.convertir("boule", 5, maillage=False)
    relu = json.loads((sortie / "objet.json").read_text(encoding="utf-8"))
    assert relu["poses"][1]["K"] == contenu["poses"][1]["K"] and "recalage" not in relu["poses"][0]
    assert relu["deformation"] == paquets.DEFORMATION
    assert not oi.complet("boule")  # le maillage manque


def test_la_verite_d_un_objet_de_preuve_ne_se_publie_pas(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    base = tmp_path / oi.JEU / "obj_16_friends_cup"
    (base / "verite").mkdir(parents=True)
    (base / "verite" / "materiaux.json").write_text("{}")
    (base / "objet.json").write_text("{}")
    with pytest.raises(PermissionError):
        paquets.empaqueter(oi.JEU, base.name, "verite", tmp_path / "x.tar")
    assert paquets.empaqueter(oi.JEU, base.name, "calibration", tmp_path / "y.tar").exists()
    assert paquets.chemin_hub(oi.JEU, "obj_13_mushroom", "verite") == "openillumination/obj_13_mushroom/verite.tar"

import json
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from donnees import preannotation as pa
from donnees import preannotation_objets, surfaces


def test_cafetiere():
    repere = np.array([[-0.932640, -0.173573, 0.316315], [0.360792, -0.440155, 0.822249],
                       [-0.003492, 0.880986, 0.473130]])
    points = np.array([[0, 0, 40], [-15, 0, 76], [60, 2, 35], [26, 1, -52], [26, -10, -52]])
    assert surfaces.cafetiere(points @ repere).tolist() == [1, 2, 2, 3, 1]


def test_polygones_et_fond():
    masque = np.zeros((12, 12), bool)
    masque[2:9, 3:10] = True
    masque[4, 5] = False
    obj = SimpleNamespace(masque=lambda k: masque)
    carte = surfaces.polygones(obj, 0, [(1, [0,0, 5,0, 5,5, 0,5]), (2, [1,1, 3,1, 3,3, 1,3])])
    assert carte[2, 3] == 1 and carte[3, 4] == 2 and carte[4, 5] == 0
    assert carte[8, 9] == 0 and not carte[~masque].any()


def test_vote_et_faces_eloignees(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    centres = np.array([[i, 0, 10] for i in [0, 1, 2, 3, 4, 100]])
    obj = SimpleNamespace(jeu="martine", nom="test", C=[np.zeros(3)], R=[np.eye(3)], f=10,
                          maillage=SimpleNamespace(vertices=centres, faces=np.arange(6)[:, None].repeat(3, axis=1)),
                          lancer=lambda k, v, u: np.array([0, 1, 2, 3, 4, -1]))
    carte = np.array([[1, 1, 1, 1, 1, 2]], np.uint8)
    surfaces.depuis_cartes(obj, {0: carte}, ["a"], [], "test")
    base = tmp_path / "martine/test/verite/annotation/preannotation"
    assert np.load(base / "faces_eloignees.npy").tolist() == [False]*5 + [True]
    assert np.load(base / "materiau_faces.npy").tolist() == [1]*6
    assert json.loads((base / "materiaux.json").read_text("utf8"))["statut"] == "à relire"
    with pytest.raises(ValueError):
        pa.ecrire(obj, np.zeros(6), ["a"], [], "test")


def test_sphere(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    base = tmp_path / "martine/calibration/spheres/lambertian"
    (base / "d1/masks").mkdir(parents=True)
    (base / "sphere.json").write_text(json.dumps({"radius": 1, "views": [{"view": 0, "centre_cam": [0, 0, 10]}]}))
    intr = dict(width=10, height=10, sensorWidth=10, focalLength=20, principalPoint=[0, 0])
    (base / "d1/sfm.json").write_text(json.dumps({"intrinsics": [intr]}))
    masque = np.zeros((10, 10), np.uint8)
    masque[4:7, 4:7] = 255
    Image.fromarray(masque).save(base / "d1/masks/view_00.png")
    assert preannotation_objets.sphere("lambertian")[0] == 1
    assert np.array_equal(np.asarray(Image.open(base / "verite/annotation/preannotation/d1/view_00.png")), masque > 0)


def test_relecture_separee(tmp_path, monkeypatch):
    from donnees import annotation, peinture

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    annotation.materiaux("martine", "test", "preannotation", ["tissu", "gomme"])
    base = annotation.dossier("martine", "test", "preannotation")
    np.save(base / "materiau_faces.npy", np.array([1, 2], np.uint8))
    peinture.reprendre_legende("martine", "test", "copie", "preannotation")
    monkeypatch.setattr(peinture.geometrie, "charger", lambda *args: None)
    monkeypatch.setattr(peinture.labels, "projeter", lambda obj, faces, k: faces.reshape(1, 2).copy())
    session = peinture.Session("martine", "test", "copie", "d8", [0], "preannotation")
    assert session.depart(0).tolist() == [[1, 2]]
    cible = annotation.chemin_carte("martine", "test", "copie", "d8", 0)
    annotation.ecrire_carte(cible, np.array([[2, 2]], np.uint8))
    assert session.depart(0).tolist() == [[2, 2]]
    assert not (base / "d8/pose_00.png").exists()
    annotation.materiaux("martine", "test", "autre", ["gomme"])
    with pytest.raises(ValueError):
        peinture.reprendre_legende("martine", "test", "autre", "preannotation")

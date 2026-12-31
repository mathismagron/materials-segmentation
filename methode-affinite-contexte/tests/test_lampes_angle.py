"""La règle d'angle des lampes (`LAMPES_ANGLE`, `LAMPES_MIN`) : ce qu'elle écarte, où elle se branche, et ce qui la respecte. Ni carte, ni données, ni `embreex`."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from PIL import Image

from affinite_contexte import lecture
from affinite_contexte.extraction import _eclaires
from test_jetons import un_lot

ANGLES = np.array([5.0, 20, 40, 59, 61, 90, 130, 170])


def autour(angles, d=600.0):
    """Lampes à ces angles de l'axe z, vues de l'origine."""
    a = np.radians(angles)
    return np.stack([d * np.sin(a), 0 * a, d * np.cos(a)], 1)


def scene(V=2):
    lampes = autour(ANGLES)
    return SimpleNamespace(C=np.array([[0, 0, 500.0], [0, 0, -500.0]])[:V], centre=np.zeros(3), exclues=np.zeros((V, len(ANGLES)), bool), leds_monde=lambda k: (lampes, None), haut=np.zeros(3), sol=-np.inf)


def test_eteinte_par_defaut(monkeypatch):
    monkeypatch.delenv("LAMPES_ANGLE", raising=False)
    s = scene()
    assert lecture.garder_lampes_proches(s) is s and not s.exclues.any()


def test_ecarte_les_lampes_lointaines_pose_par_pose(monkeypatch):
    monkeypatch.setenv("LAMPES_ANGLE", "60"), monkeypatch.setenv("LAMPES_MIN", "2")
    s = scene()
    s.exclues[0, 1] = True  # déjà écartée : elle ne revient pas
    lecture.garder_lampes_proches(s)
    assert (~s.exclues).nonzero()[1].tolist() == [0, 2, 3, 6, 7]  # la seconde caméra est de l'autre côté : 130 et 170 degrés deviennent 50 et 10


def test_trop_peu_de_lampes_garde_les_plus_proches(monkeypatch):
    monkeypatch.setenv("LAMPES_ANGLE", "60"), monkeypatch.setenv("LAMPES_MIN", "5")
    s = scene()
    s.exclues[0, 0] = True
    lecture.garder_lampes_proches(s)
    assert np.flatnonzero(~s.exclues[0]).tolist() == [1, 2, 3, 4, 5]
    monkeypatch.setenv("LAMPES_MIN", "50")  # moins de lampes que le plancher : toutes restent
    s = lecture.garder_lampes_proches(scene())
    assert not s.exclues.any()


@pytest.mark.parametrize("angle", ["-5", "200"])
def test_un_angle_absurde_est_refuse(monkeypatch, angle):
    monkeypatch.setenv("LAMPES_ANGLE", angle)
    with pytest.raises(ValueError, match="LAMPES_ANGLE"):
        lecture.garder_lampes_proches(scene())


def triangle(chemin):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    v = np.array([[-10, -10, 0], [10, -10, 0], [0, 20, 0]], "<f4")
    entete = "ply\nformat binary_little_endian 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nelement face 1\nproperty list uchar int vertex_indices\nend_header\n"
    chemin.write_bytes(entete.encode() + v.tobytes() + b"\x03" + np.array([0, 1, 2], "<i4").tobytes())


def objet_libre(base):
    d = base / "jeu" / "libre"
    triangle(d / "maillage.ply")
    Image.new("L", (8, 8), 255).save(d / "m.png")
    pose = {"K": np.eye(3).tolist(), "R": np.eye(3).tolist(), "C": [0, 0, 500.0], "images": [f"{j}.exr" for j in range(len(ANGLES))], "masque": "m.png", "lumieres": autour(ANGLES).tolist()}
    (d / "objet.json").write_text(json.dumps({"maillage": "maillage.ply", "distance_reference": 650.0, "poses": [pose]}))


def objet_martine(base):
    d = base / "jeu" / "ordinaire"
    triangle(d / "gt/gt.ply")
    (d / "mvps/d8/images/pose_00").mkdir(parents=True)
    # caméra à 500 mm sur l'axe z du maillage, qui regarde l'origine. Les lampes sont dans son repère : z vers l'objet
    R = lecture.W @ np.diag([1.0, -1.0, -1.0])
    sfm = {"poses": [{"poseId": "1", "pose": {"transform": {"rotation": R.ravel().tolist(), "center": (lecture.W @ [0, 0, 500.0]).tolist()}}}], "views": [{"path": "pose_00.exr", "poseId": "1", "intrinsicId": "1"}],
           "intrinsics": [{"intrinsicId": "1", "width": 100, "height": 80, "focalLength": 50, "sensorWidth": 36, "principalPoint": [0, 0]}]}
    (d / "mvps/d8/sfm.json").write_text(json.dumps(sfm))
    L = (autour(ANGLES) - [0, 0, 500.0]) @ np.diag([1.0, -1.0, -1.0])
    (base / "jeu/calibration/lights").mkdir(parents=True)
    (base / "jeu/calibration/lights/anisotropic.json").write_text(json.dumps({"leds": [{"index": j, "position": p.tolist(), "I0": 1.0} for j, p in enumerate(L)]}))
    (base / "jeu/docs").mkdir()
    (base / "jeu/docs/mvps_led_exclusions.json").write_text(json.dumps({"all_objects": {"leds": {"1": [0]}}}))


@pytest.mark.parametrize("nom, faire, ordinaires", [("libre", objet_libre, []), ("ordinaire", objet_martine, [1])])
def test_les_deux_formats_suivent_la_regle(tmp_path, monkeypatch, nom, faire, ordinaires):
    from labo.reel import bonn

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path)), monkeypatch.delenv("LAMPES_ANGLE", raising=False), monkeypatch.setenv("LAMPES_MIN", "2")
    for m in (lecture, bonn):
        monkeypatch.setattr(m, "lancer_de_rayons", lambda s, f: None)
    faire(tmp_path)
    assert np.flatnonzero(lecture.charger_scene("jeu", nom, "d8").exclues[0]).tolist() == ordinaires
    monkeypatch.setenv("LAMPES_ANGLE", "60")
    assert np.flatnonzero(lecture.charger_scene("jeu", nom, "d8").exclues[0]).tolist() == sorted({*ordinaires, 4, 5, 6, 7})


def test_une_lampe_ecartee_n_eclaire_rien(monkeypatch):
    """La vue de référence, ses voisines et les rebonds passent tous par `_eclaires`."""
    monkeypatch.setenv("LAMPES_ANGLE", "60"), monkeypatch.setenv("LAMPES_MIN", "2")
    s = scene()
    s.rayons = SimpleNamespace(occulte=lambda o, d, t: np.zeros(len(o), bool))
    P, N = np.zeros((4, 3)), np.tile((0.0, 0, 1), (4, 1))
    assert _eclaires(s, 0, P, N).any(0).tolist() == [True] * 5 + [False] * 3  # sans la règle, 61 degrés éclaire encore
    assert _eclaires(lecture.garder_lampes_proches(s), 0, P, N).any(0).tolist() == [True] * 4 + [False] * 4


def test_la_base_les_tetes_et_les_reseaux_ne_lisent_pas_une_lampe_ecartee():
    """Une lampe sans `ok` peut porter n'importe quelle lumière : ni les photos des têtes, ni les canaux des réseaux, ni les mesures en plus ne bougent."""
    from dataclasses import replace

    from affinite_contexte.descripteurs import descripteurs
    from labo.lampes import images
    from labo.mesures2 import RETENUES, mesures2

    lot = un_lot(L=16)
    loin = torch.zeros(16, dtype=torch.bool)
    loin[[2, 5, 11]] = True
    lot = replace(lot, ok=lot.ok & ~loin, oka=lot.oka & ~loin)
    fausse = replace(lot, Y=torch.where(loin[None, :, None], 50 * lot.Y + 1, lot.Y), Ya=torch.where(loin[None, None, :, None], 50 * lot.Ya + 1, lot.Ya))
    (a, _, pris), (b, _, encore) = images(lot, 6), images(fausse, 6)
    assert np.array_equal(a, b) and pris == encore and not loin[pris].any()
    assert all(torch.equal(x, y) for x, y in zip(descripteurs(lot), descripteurs(fausse)))
    assert torch.equal(mesures2(lot, RETENUES), mesures2(fausse, RETENUES))


def test_le_veto_du_miroir_ne_lit_pas_une_lampe_ecartee(tmp_path, monkeypatch):
    """`labo.pic` lit les photos lui-même : une lampe écartée y serait un pic éclatant."""
    from argparse import Namespace

    from labo import pic

    h, w, L, d = 24, 24, 8, tmp_path / "pieces/moka_pot/3d"
    d.mkdir(parents=True)
    cellules = np.arange(h * w)
    np.savez(d / "moka_pot_surface.npz", matiere=np.zeros(5, np.uint8))
    np.savez(d / "moka_pot_d8_p00_v8.npz", forme=[h, w, 1], origine=[0, 0], cellules=cellules, e=np.zeros(h * w, np.uint8))
    torch.save({"P": torch.zeros(h * w, 3), "N": torch.tensor([[0.0, 0, 1]]).expand(h * w, 3), "place": {"cellules": cellules}}, tmp_path / "moka_pot_d8_p00_v8__0.pt")
    I = np.full((L, h, w, 3), 0.01, np.float32)
    I[0] = 1.0  # la lampe au miroir
    s = SimpleNamespace(pile=lambda p, c: (I.copy(), np.zeros(I.shape[:3])), C=np.array([[0, 0, 500.0]]), leds_monde=lambda p: (np.tile((0, 0, 600.0), (L, 1)), None), exclues=np.zeros((1, L), bool))
    monkeypatch.setattr(lecture, "charger_scene", lambda *a: s)
    a = Namespace(lot="martine:d8:0:moka_pot", preuve_finale=False, pieces=tmp_path / "pieces", rasters=tmp_path, sortie=tmp_path / "pic", fils=1)
    lus = lambda: (pic.lire(a), len(np.load(tmp_path / "pic/moka_pot.npz")["carreaux"]))[1]
    assert lus() > 0
    s.exclues[0, 0] = True
    assert lus() == 0

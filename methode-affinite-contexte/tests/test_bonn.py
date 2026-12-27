"""Lecteur du format `objet.json` sur un objet fabriqué : une sphère mate, deux caméras aux K différents, trois flashs."""

import json

import numpy as np
import OpenEXR
from PIL import Image

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.extraction import extraire
from affinite_contexte.lecture import charger_scene

ALBEDO, RAYON = 0.5, 30.0
FLASHS = np.array([[0.0, 100.0, -600.0], [300.0, -200.0, -550.0], [-350.0, 0.0, -500.0]])


def _objet(base):
    import trimesh

    dossier = base / "essai" / "boule"
    (dossier / "masques").mkdir(parents=True)
    trimesh.creation.icosphere(subdivisions=5, radius=RAYON).export(dossier / "maillage.ply")
    poses = []
    for k, (K, angle) in enumerate(((np.array([[900.0, 0, 61], [0, 930, 52], [0, 0, 1]]), 0.0),
                                    (np.array([[880.0, 2.0, 40], [0, 885, 70], [0, 0, 1]]), 0.5))):
        c, s = np.cos(angle), np.sin(angle)
        R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        C = -500.0 * R[:, 2]
        h, w = 130, 120
        y, x = np.mgrid[:h, :w]
        d = np.stack([x.ravel(), y.ravel(), np.ones(h * w)], 1) @ np.linalg.inv(K).T @ R.T
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        b = d @ C
        delta = b**2 - (C @ C - RAYON**2)
        touche = delta > 0
        P = C + d * np.where(touche, -b - np.sqrt(np.maximum(delta, 0)), 0)[:, None]
        N = P / RAYON
        Image.fromarray((touche.reshape(h, w) * 255).astype(np.uint8)).save(dossier / "masques" / f"v{k}.png")
        noms = []
        for j, f in enumerate(FLASHS):
            l = f - P
            r = np.linalg.norm(l, axis=1)
            im = ALBEDO * np.maximum((l * N).sum(1) / r, 0) * (650.0 / r) ** 2 * touche
            im = np.repeat(im.reshape(h, w, 1), 3, 2).astype(np.float32)
            noms.append(f"v{k}_{j}.exr")
            OpenEXR.File({"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage}, {"RGB": np.ascontiguousarray(im)}).write(str(dossier / noms[-1]))
        poses.append({"K": K.tolist(), "R": R.tolist(), "C": C.tolist(), "images": noms, "masque": f"masques/v{k}.png", "lumieres": FLASHS.tolist()})
    (dossier / "objet.json").write_text(json.dumps({"maillage": "maillage.ply", "gamma": 1.0, "distance_reference": 650.0, "poses": poses}))


def test_lecteur_libre(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    _objet(tmp_path)
    s = charger_scene("essai", "boule", "d8")
    assert s.poses == [0, 1] and s.taille(1) == (130, 120)
    # directions et projeter sont inverses l'une de l'autre, avec un K à cisaillement
    x, y = np.array([10.0, 70.0]), np.array([20.0, 99.0])
    u, v, z = s.projeter(1, s.C[1] + 400 * s.directions(1, x, y))
    assert np.allclose(u, x) and np.allclose(v, y) and (z > 0).all()
    # L'albédo se retrouve d'après les conventions de la lecture : albédo = pi * Y / (e n.l)
    for pose in (0, 1):
        c = extraire(s, pose, 2)
        t = c["touche"]
        P, N = c["points"][t].astype(float), c["normales"][t].astype(float)
        Y = (c["mesures"][t].astype(np.float32) / 64.0 / echelle_rvb()).mean(-1)
        ok = np.unpackbits(c["ok"], axis=1, count=3).astype(bool)[t]
        for j in range(3):
            l = c["led_pos"][0, j] - P
            r = np.linalg.norm(l, axis=1)
            nl = (l * N).sum(1) / r
            m = ok[:, j] & (nl > 0.5)
            albedo = np.pi * Y[m, j] / (c["led_I0"][j] / r[m] ** 2 * nl[m])
            assert m.sum() > 500 and abs(np.median(albedo) - ALBEDO) < 0.01
    # La seconde vue reçoit les points de la première au bon endroit : mêmes mesures sur une sphère mate
    c = extraire(s, 0, 2)
    a = c["autres"][:, 0].astype(np.float32).mean(-1)
    ok = np.unpackbits(c["ok_autres"], axis=1, count=3).astype(bool)
    ref = c["mesures"][c["rep"]].astype(np.float32).mean(-1)
    m = ok[:, 0] & (ref[:, 0] > np.median(ref[:, 0]))
    assert m.sum() > 500 and abs(np.median(a[m, 0] / ref[m, 0]) - 1) < 0.02


def test_echelle_des_mires(tmp_path, monkeypatch):
    """Les photos de Bonn 2011 sont remises à l'échelle de leurs mires, et seulement elles."""
    from labo.reel.bonn import MIRES_2011

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    _objet(tmp_path)
    neutre = charger_scene("essai", "boule", "d8").facteur
    (tmp_path / "essai").rename(tmp_path / "bonn2011")
    assert np.allclose(charger_scene("bonn2011", "boule", "d8").facteur / neutre, MIRES_2011, rtol=1e-5)
    monkeypatch.setenv("BONN_ECHELLE", "1")
    assert np.allclose(charger_scene("bonn2011", "boule", "d8").facteur, neutre)
    for lu, vrai in (((0.218, 0.230, 0.249), 0.97), ((0.064, 0.068, 0.073), 0.30)):
        assert np.allclose(np.multiply(lu, MIRES_2011), vrai, rtol=0.05)

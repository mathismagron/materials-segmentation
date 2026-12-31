"""OpenIllumination : un faux objet téléchargé (sphère mate, trois des caméras du jeu, lampes du banc) passe par les deux conversions."""

import json

import numpy as np
import pytest
from PIL import Image

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.extraction import extraire
from affinite_contexte.lecture import charger_scene
from labo.reel import openillum as O

ALBEDO, RAYON, NOIR = 0.5, 45.0, np.array([6, 5, 10])
VUES = ["A1", "A4", "C5"]


def _lampes():
    i = np.arange(24)
    z = 1 - 2 * (i + 0.5) / 24
    phi = i * np.pi * (3 - 5**0.5)
    return np.stack([np.sqrt(1 - z**2) * np.cos(phi), np.sqrt(1 - z**2) * np.sin(phi), z], 1)


def _regarde(C):
    z = -C / np.linalg.norm(C)
    x = np.cross([0.0, 1.0, 0.0], z)
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z], 1)


def _objet(base, monkeypatch):
    """Caméras proches de l'objet (300 mm au lieu de 1 000) et image quatre fois plus petite, pour aller vite."""
    monkeypatch.setattr(O, "TAILLE", (512, 512))
    monkeypatch.setattr(O, "POINTS_PRINCIPAUX", {"A1": (-12, 20), "A4": (15, -8), "C5": (0, 9)})
    d = base / "openillum" / "brut" / "boule"
    (d / "masques").mkdir(parents=True)
    positions = _lampes()
    np.save(d.parent / "light_pos.npy", positions)
    trames = {}
    for v, c in zip(VUES, ([0.0, 0.0, -0.3], [0.15, -0.05, -0.26], [-0.14, 0.06, -0.26])):
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = _regarde(np.array(c)), c
        trames[v] = {"transform_matrix": M.tolist(), "camera_angle_x": 2 * np.arctan(256 / 620)}
    for s, noms in (("train", VUES[:2]), ("test", VUES[2:])):
        (d / f"transforms_{s}.json").write_text(json.dumps({"frames": {v: trames[v] for v in noms}}))
    lampes = O.lampes_monde(positions)
    for v, (K, R, C) in O.cameras(d).items():
        y, x = np.mgrid[:512, :512]
        r = np.stack([x.ravel(), y.ravel(), np.ones(512 * 512)], 1) @ np.linalg.inv(K).T @ R.T
        r /= np.linalg.norm(r, axis=1, keepdims=True)
        b = r @ C
        delta = b**2 - (C @ C - RAYON**2)
        touche = delta > 0
        P = C + r * np.where(touche, -b - np.sqrt(np.maximum(delta, 0)), 0)[:, None]
        N = P / RAYON
        Image.fromarray((touche.reshape(512, 512) * 255).astype(np.uint8)).save(d / "masques" / f"{v}.png")
        (d / v).mkdir()
        for j, lampe in enumerate(lampes):
            vers = lampe - P
            n = np.linalg.norm(vers, axis=1)
            val = ALBEDO * np.maximum((vers * N).sum(1) / n, 0) * (O.MM / n) ** 2 * touche
            im = np.clip(np.round(val * 255 * O.BLANC)[:, None] + NOIR, 0, 255).astype(np.uint8)
            Image.fromarray(im.reshape(512, 512, 3)).save(d / v / f"{j:03d}.jpg", quality=100, subsampling=0)
    return d


def test_calibration_du_jeu():
    assert set(O.POINTS_PRINCIPAUX) == set(O.VUES) and len(O.VUES) == 22
    assert np.allclose(O.Q @ O.Q.T, np.eye(3), atol=1e-4) and np.linalg.det(O.Q) > 0.999
    assert O.lire_lampes("3", _lampes())[0] == 0 and len(set(O.lire_lampes("12", _lampes()))) == 12
    assert O.lire_lampes("4,7,", _lampes()) == [4, 7]


def test_reduction_du_K():
    """Projeter dans l'image réduite, c'est projeter dans l'image entière puis découper et moyenner."""
    K = np.array([[9000.0, 0, 1400], [0, 9000, 2100], [0, 0, 1]])
    X = np.array([12.0, -7.0, 1000.0])
    u = K @ X / X[2]
    v = O.reduire_K(K, 1000, 1700, 3) @ X / X[2]
    assert np.allclose(v[:2], (u[:2] - [1000, 1700] - 1) / 3)


def test_convertir_puis_lire(tmp_path, monkeypatch):
    import trimesh

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    _objet(tmp_path, monkeypatch)
    trimesh.creation.icosphere(subdivisions=5, radius=RAYON).export(tmp_path / "m.ply")
    sortie = O.convertir("boule", tmp_path / "m.ply", lampes=None, q=2)
    contenu = json.loads((sortie / "objet.json").read_text())
    assert len(contenu["poses"]) == 3 and len(contenu["poses"][0]["images"]) == 24
    pytest.importorskip("embreex")  # absent sur ARM : la suite lance des rayons
    s = charger_scene("openillum", "boule", "d8")
    assert len(s.poses) == 3 and len(s.leds["I0"]) == 24
    c = extraire(s, 0, 3)
    t = c["touche"]
    P, N = c["points"][t].astype(float), c["normales"][t].astype(float)
    Y = (c["mesures"][t].astype(np.float32) / 64.0 / echelle_rvb()).mean(-1)
    ok = np.unpackbits(c["ok"], axis=1, count=24).astype(bool)[t]
    bons = []
    for j in range(24):
        vers = c["led_pos"][0, j] - P
        r = np.linalg.norm(vers, axis=1)
        nl = (vers * N).sum(1) / r
        m = ok[:, j] & (nl > 0.5)
        if m.sum() > 300:
            bons.append(np.median(np.pi * Y[m, j] / (c["led_I0"][j] / r[m] ** 2 * nl[m])))
    assert len(bons) > 3 and abs(np.median(bons) - ALBEDO) < 0.02


def test_entree_rnbneus2(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    d = _objet(tmp_path, monkeypatch)
    sortie = O.preparer("boule", q=2)
    cams = np.load(sortie / "cameras.npz")
    assert len(cams.files) == 6 and np.allclose(cams["scale_mat_0"][:3, 3], 0, atol=1.5)
    assert RAYON <= cams["scale_mat_0"][0, 0] < 1.6 * RAYON
    for i, v in enumerate(json.loads((sortie / "vues.json").read_text())):
        K, R, C = O.cameras(d)[v]
        m = np.asarray(Image.open(sortie / "mask" / f"{i:03d}.png")) > 0
        lu = np.asarray(Image.open(sortie / "normal" / f"{i:03d}.png")).astype(float)
        assert lu.shape[:2] == m.shape
        # Pillow rend 8 bits sur un PNG 16 bits en couleur
        n = (lu[m] / 255 * 2 - 1) * [1, -1, -1] @ R.T
        y, x = np.nonzero(m)
        P = cams[f"world_mat_{i}"]
        r = np.linalg.solve(P[:3, :3], np.stack([x + 0.5, y + 0.5, np.ones(len(x))])).T
        r /= np.linalg.norm(r, axis=1, keepdims=True)
        b = r @ C
        t = -b - np.sqrt(np.maximum(b**2 - (C @ C - RAYON**2), 0))
        vraie = (C + r * t[:, None]) / RAYON
        face = -(vraie * r).sum(1) > 0.6
        ecart = np.degrees(np.arccos(np.clip((n * vraie).sum(1) / np.linalg.norm(n, axis=1), -1, 1)))
        assert np.median(ecart[face]) < 5, v


def test_controler(tmp_path, monkeypatch):
    """La sphère exacte colle aux masques et aux normales, une sphère trop petite non."""
    import trimesh

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    _objet(tmp_path, monkeypatch)
    O.preparer("boule", q=2)
    for nom, rayon in (("juste", RAYON), ("petite", 0.8 * RAYON)):
        trimesh.creation.icosphere(subdivisions=5, radius=rayon).export(tmp_path / f"{nom}.ply")
    juste = O.controler("boule", tmp_path / "juste.ply", sphere=True, planche=tmp_path / "p.png")
    assert juste["iou_pire"] > 0.98 and juste["angle_median"] < 5 and juste["ecart_sphere"] < 1e-3
    assert abs(juste["rayon_mm"] - RAYON) < 0.2 and (tmp_path / "p.png").stat().st_size
    assert O.controler("boule", tmp_path / "petite.ply")["iou_mediane"] < 0.7


def test_exporter(tmp_path):
    """Le petit morceau détaché disparaît et le nombre de faces est borné."""
    import trimesh

    pytest.importorskip("pymeshlab")
    grosse = trimesh.creation.icosphere(subdivisions=4, radius=RAYON)
    miette = trimesh.creation.icosphere(subdivisions=1, radius=2)
    miette.apply_translation([200, 0, 0])
    trimesh.util.concatenate([grosse, miette]).export(tmp_path / "m.obj")
    O.exporter(tmp_path / "m.obj", tmp_path / "s.ply", faces=1000)
    m = trimesh.load(tmp_path / "s.ply")
    assert len(m.faces) <= 1000 and np.linalg.norm(m.vertices, axis=1).max() < RAYON * 1.01


def test_gains_des_lampes(tmp_path, monkeypatch):
    """Une lampe deux fois plus forte se retrouve, et ses images sont ensuite ramenées aux autres."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    d = _objet(tmp_path, monkeypatch)
    fortes = [int(np.argmin(_lampes()[:, 2]))]  # face aux caméras, donc bien vue
    for v in VUES:
        for j in fortes:
            a = np.asarray(Image.open(d / v / f"{j:03d}.jpg"), float)
            Image.fromarray(np.clip((a - NOIR) * 1.5 + NOIR, 0, 255).round().astype(np.uint8)).save(d / v / f"{j:03d}.jpg", quality=100, subsampling=0)
    gains = O.calibrer_gains("boule", q=2)
    assert abs(gains[fortes[0]] - 1.5) < 0.08 and np.median(np.abs(gains - 1)) < 0.03
    assert np.allclose(np.load(d.parent / "gains.npy"), gains)


def test_libre(tmp_path, monkeypatch):
    """Le format libre : gains retirés, lampe 0 et lampes loin dessous écartées, et une sphère mate reste expliquée par le modèle de lampe du dépôt."""
    import trimesh

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    d = _objet(tmp_path, monkeypatch)
    trimesh.creation.icosphere(subdivisions=5, radius=RAYON).export(tmp_path / "m.ply")
    choix = O.lampes_libres(_lampes(), 12)
    assert len(set(choix)) == 12 and 0 not in choix
    assert (-O.lampes_monde(_lampes())[choix, 1] / O.MM > -np.sin(np.radians(45))).all()
    sortie = O.libre("boule", tmp_path / "m.ply", lampes=12, q=2)
    contenu = json.loads((sortie / "objet.json").read_text())
    assert len(contenu["poses"]) == 3 and contenu["lampes"] == choix and contenu["mu_corrige"] == 0
    assert np.allclose(np.linalg.norm(contenu["poses"][0]["lumieres"], axis=1), O.MM)
    pytest.importorskip("embreex")  # la chute autour de l'axe et la lecture lancent des rayons
    O.libre("boule", tmp_path / "m.ply", lampes=12, q=2, mu=1.0, sortie=tmp_path / "openillum_libre" / "chute")
    scene = charger_scene("openillum_libre", "boule", "d8")
    r = O.resumer(O.lambert(scene, O.releve(scene, scene.poses, 2)))
    assert r["correlation_mediane"] > 0.98 and r["erreur_mediane"] < 0.05 and abs(r["pente_log"] - 1) < 0.1
    assert abs(r["echelle_mediane"] - 1) < 0.02


def test_libre_lampes_proches(tmp_path, monkeypatch):
    """Chaque vue garde ses propres lampes, les plus proches de sa caméra, et les images suivent."""
    import trimesh

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    d = _objet(tmp_path, monkeypatch)
    trimesh.creation.icosphere(subdivisions=3, radius=RAYON).export(tmp_path / "m.ply")
    contenu = json.loads((O.libre("boule", tmp_path / "m.ply", lampes=8, q=2, proches=True) / "objet.json").read_text())
    monde = O.lampes_monde(_lampes())
    for p in contenu["poses"]:
        cote = monde @ np.array(p["C"])
        gardees = [int(x[-7:-4]) for x in p["images"]]
        assert 0 not in gardees and np.allclose(p["lumieres"], monde[gardees])
        assert cote[gardees].min() >= np.delete(cote, [0, *gardees]).max()
    assert len(contenu["gains"]) == len(contenu["lampes"]) == 8 and d.exists()


if __name__ == "__main__":
    pytest.main([__file__, "-q"])

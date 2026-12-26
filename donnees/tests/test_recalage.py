import json

import numpy as np
import trimesh
from objet_fabrique import camera
from PIL import Image

from donnees import geometrie, recalage


def test_retrouve_une_calibration_faussee(tmp_path, monkeypatch):
    """Boule tachetée vue sous huit poses. La calibration de deux poses est fausse : le recalage doit la retrouver."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    base = tmp_path / "essai" / "boule"
    base.mkdir(parents=True)
    boule = trimesh.creation.icosphere(subdivisions=6, radius=40)
    boule.export(base / "m.ply")
    h, w = 200, 200
    poses = []
    for k in range(8):
        R, C = camera(k * np.pi / 4, hauteur=80.0)
        poses.append({"K": [[520.0, 0, w / 2], [0, 520.0, h / 2], [0, 0, 1]], "R": R.tolist(), "C": C.tolist(), "masque": f"m{k}.png",
                      "images": [f"p{k}_{i}.png" for i in range(3)]})
        Image.new("L", (w, h), 255).save(base / f"m{k}.png")
    (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": poses}))
    obj = geometrie.charger("essai", "boule")
    recalage.refaire_masques(obj, base)
    hasard = np.random.default_rng(0)
    centres = hasard.normal(size=(150, 3))
    centres *= 40 / np.linalg.norm(centres, axis=1, keepdims=True)
    teintes = hasard.uniform(0.15, 1.0, (150, 3))
    couleurs = teintes[np.linalg.norm(np.asarray(obj.maillage.triangles_center)[:, None] - centres[None], axis=2).argmin(1)]
    normales = np.asarray(obj.maillage.face_normals)
    v, u = (x.ravel() for x in np.mgrid[:h, :w])
    for k in range(8):
        faces = obj.lancer(k, v, u)
        ok = faces >= 0
        for i in range(3):
            lampe = np.array([np.cos(2.1 * i + k), np.sin(2.1 * i + k), 1.5]) / np.sqrt(3.25)
            image = np.zeros((h * w, 3))
            image[ok] = couleurs[faces[ok]] * (0.4 + 0.6 * np.maximum(normales[faces[ok]] @ lampe, 0))[:, None]
            Image.fromarray((255 * image).astype(np.uint8).reshape(h, w, 3)).save(base / f"p{k}_{i}.png")
    faux = {2: (1.5, -1.0), 5: (-2.0, 0.6)}
    for k, (du, dv) in faux.items():
        poses[k]["K"][0][2] -= du
        poses[k]["K"][1][2] -= dv
    (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": poses}))
    trouves, gains = recalage.recaler("essai", "boule")
    attendus = np.array([faux.get(k, (0, 0)) for k in range(8)])
    assert np.abs(np.array(trouves) - attendus).max() < 0.35
    assert gains[0] > 0 and json.loads((base / "objet_origine.json").read_text())["poses"][2]["K"][0][2] == w / 2 - 1.5

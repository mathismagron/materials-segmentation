import json

import numpy as np
import pytest
import trimesh
from PIL import Image

from donnees import relief


def plaque(hauteur, cote=20.0, pas=0.1):
    """Plaque dont la hauteur est donnée par `hauteur(x, y)`."""
    x, y = np.meshgrid(np.arange(0, cote, pas), np.arange(0, cote, pas), indexing="ij")
    n = len(x)
    i = np.arange(n * n).reshape(n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    sommets = np.stack([x.ravel(), y.ravel(), hauteur(x, y).ravel()], 1)
    return trimesh.Trimesh(sommets, np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)]), process=False)


def test_lisse_cotes_et_tissu(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    formes = {
        "lisse": lambda x, y: 0 * x, "cotes": lambda x, y: 0.1 * np.sin(2 * np.pi * x),
        "tissu": lambda x, y: 0.1 * np.sin(2 * np.pi * x) * np.sin(2 * np.pi * y),
    }
    mesures = {}
    for nom, forme in formes.items():
        base = tmp_path / "essai" / nom
        base.mkdir(parents=True)
        plaque(forme).export(base / "m.ply")
        pose = {"K": [[100.0, 0, 32], [0, 100.0, 32], [0, 0, 1]], "R": np.diag([1.0, -1, -1]).tolist(), "C": [10, 10, 60], "masque": "m.png",
                "images": ["a.png"]}
        Image.new("L", (64, 64), 255).save(base / "m.png")
        (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": [pose]}))
        monkeypatch.setattr("donnees.cellules.FINESSE", 6000)
        r = relief.mesurer("essai", nom, rayons=(1.5,))
        mesures[nom] = {k: float(np.nanmedian(v)) for k, v in r.items()}
        assert relief.mesurer("essai", nom, rayons=(1.5,)).keys() == r.keys()
    assert mesures["lisse"]["rugosite_1.5"] < 1e-3 and mesures["lisse"]["grain"] < 1e-6
    # Une cellule moyenne la hauteur sur 0,26 mm : une ondulation de 1 mm y perd environ un cinquième.
    assert 0.75 < mesures["cotes"]["rugosite_1.5"] / (0.1 / np.sqrt(2)) < 1.05
    assert 0.6 < mesures["tissu"]["rugosite_1.5"] / 0.05 < 1.05
    assert mesures["cotes"]["sens_1.5"] > 0.9
    assert mesures["tissu"]["sens_1.5"] < 0.3


def test_rayon_plus_grand_que_l_objet():
    points = np.random.default_rng(0).uniform(0, 0.1, (500, 3)) * [1, 1, 0]
    with pytest.raises(ValueError, match="trop grand"):
        relief.rugosite(points, np.tile([0.0, 0, 1], (500, 1)), 1.0, 0.004)

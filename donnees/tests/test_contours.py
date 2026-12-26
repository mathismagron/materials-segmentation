import json

import numpy as np
import trimesh
from PIL import Image

from donnees import cellules, contours


def test_la_limite_se_cale_sur_la_rupture(tmp_path, monkeypatch):
    """Plaque de deux couleurs : le dessin se trompe de 2 mm, la limite revient sur le vrai bord."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    monkeypatch.setattr(cellules, "FINESSE", 10_000)
    base = tmp_path / "essai" / "plaque"
    base.mkdir(parents=True)
    g = np.arange(0, 40.01, 0.2)
    x, y = np.meshgrid(g, g, indexing="ij")
    n = len(g)
    i = np.arange(n * n).reshape(n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    trimesh.Trimesh(np.stack([x.ravel(), y.ravel(), 0 * x.ravel()], 1), np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)]),
                    process=False).export(base / "m.ply")
    pose = {"K": [[100.0, 0, 32], [0, 100.0, 32], [0, 0, 1]], "R": np.diag([1.0, -1, -1]).tolist(), "C": [20, 20, 90], "masque": "m.png", "images": ["a"]}
    Image.new("L", (64, 64), 255).save(base / "m.png")
    (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": [pose]}))
    s = cellules.ouvrir("essai", "plaque")
    x, y = s.position[:, 0], s.position[:, 1]
    vrai = np.where(x + 3 * np.sin(y / 5) > 20, 2, 1)  # bord ondulé
    dessin = np.where(x + 3 * np.sin(y / 5) > 22, 2, 1)
    bruit = np.random.default_rng(0).normal(0, 0.1, len(s))
    traits = np.stack([(vrai == 2) + bruit, bruit[::-1]], 1)
    traits[5] = np.nan
    liens = contours.voisines(s)
    graines = contours.coeurs(s, liens, dessin, 3.0)
    assert set(np.unique(graines)) == {0, 1, 2} and (graines[graines > 0] == vrai[graines > 0]).all()
    assert (dessin != vrai).mean() > 0.04
    assert (contours.ajuster(s, liens, graines, traits) != vrai).mean() < 0.005
    # Une marge propre à chaque zone : la zone 2 ne perd que ses cellules du bord, la zone 1 toute sa bande.
    fines = contours.coeurs(s, liens, dessin, [0, 3.0, 0.0])
    assert (fines == 2).sum() >= (dessin == 2).sum() * 0.95 and (fines == 1).sum() < (dessin == 1).sum() * 0.9
    assert np.isclose(contours.distance(s, liens, x < 1)[0].max(), 39, atol=3)

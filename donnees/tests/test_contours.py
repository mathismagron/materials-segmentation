import json

import numpy as np
import trimesh
from PIL import Image

from donnees import cellules, contours


def plaque(racine, monkeypatch, hauteur, finesse=10_000):
    """Plaque carrée de 40 de côté, de hauteur donnée par `hauteur(x, y)`."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(racine))
    monkeypatch.setattr(cellules, "FINESSE", finesse)
    base = racine / "essai" / "plaque"
    base.mkdir(parents=True)
    g = np.arange(0, 40.01, 0.2)
    x, y = np.meshgrid(g, g, indexing="ij")
    n = len(g)
    i = np.arange(n * n).reshape(n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    trimesh.Trimesh(np.stack([x.ravel(), y.ravel(), hauteur(x, y).ravel()], 1),
                    np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)]), process=False).export(base / "m.ply")
    pose = {"K": [[100.0, 0, 32], [0, 100.0, 32], [0, 0, 1]], "R": np.diag([1.0, -1, -1]).tolist(), "C": [20, 20, 90], "masque": "m.png",
            "images": ["a"]}
    Image.new("L", (64, 64), 255).save(base / "m.png")
    (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": [pose]}))
    return cellules.ouvrir("essai", "plaque")


def test_marche(tmp_path, monkeypatch):
    """Une surface bombée porte une pièce épaisse de 0,3. La marche la retrouve, et ne voit rien là où seule l'étiquette change."""
    s = plaque(tmp_path, monkeypatch, lambda x, y: (x - 20) ** 2 / 200 + np.where(y > 20, 0.3, 0))
    liens = contours.voisines(s)
    piece = np.where(s.position[:, 1] > 20.1, 2, 1)
    hauteur, part = contours.marche(s, liens, piece, 1, 2, rayon=3.5)
    assert np.isclose(hauteur, 0.3, atol=0.05) and part > 0.95
    assert np.isclose(contours.marche(s, liens, piece, 2, 1, rayon=3.5)[0], -0.3, atol=0.05)
    dessin = np.where(s.position[:, 1] > 10, 2, 1)
    assert abs(contours.marche(s, liens, dessin, 1, 2, rayon=3.5)[0]) < 0.02
    assert contours.marche(s, liens, dessin, 1, 3) is None


def test_la_limite_se_cale_sur_la_rupture(tmp_path, monkeypatch):
    """Plaque de deux couleurs : le dessin se trompe de 2 mm, la limite revient sur le vrai bord."""
    s = plaque(tmp_path, monkeypatch, lambda x, y: 0 * x)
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


def test_dessins():
    masque = np.ones((40, 60), bool)
    masque[:, :5] = False
    formes = [{"zone": "a", "reste": True}, {"zone": "b", "points": [[20, 10], [40, 10], [40, 30], [20, 30]]},
              {"zone": "a", "ligne": [[30, 0], [30, 39]], "largeur": 3}]
    c = contours.carte(masque, formes, ["a", "b"])
    assert c[20, 2] == 0 and c[20, 10] == 1 and c[20, 24] == 2 and c[20, 30] == 1 and c[20, 36] == 2
    assert contours.unanimes([[1, 1, 2, 0, 0], [1, 2, 0, 0, 3], [1, 1, 2, 3, 0]]).tolist() == [1, 0, 2, 0, 0]


def test_un_trait_presque_constant_ne_fait_pas_la_limite(tmp_path, monkeypatch):
    """Un trait bloqué à son plancher, sauf un écart infime, ne doit pas l'emporter sur un vrai bord de couleur."""
    s = plaque(tmp_path, monkeypatch, lambda x, y: 0 * x)
    x = s.position[:, 0]
    vrai = np.where(x > 20, 2, 1)
    graines = np.where(x < 14, 1, np.where(x > 26, 2, 0))
    plancher = np.where((x > 22) & (x < 23), 1.000001, 1.0)
    traits = np.stack([(vrai == 2) + np.random.default_rng(0).normal(0, 0.02, len(s)), plancher], 1)
    assert (contours.ajuster(s, contours.voisines(s), graines, traits) != vrai).mean() < 0.01

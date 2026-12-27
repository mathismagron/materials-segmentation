"""Descripteurs visuels : bonnes cellules, images alignées, aire sous la courbe. Sans réseau ni données."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
import torch
import torch.nn.functional as F
from PIL import Image

from labo.visuel import (aire, aires_pose, cellules_du_raster, cosinus, decrire_image, images_de, permettre, principal, srgb, tirer_paires,
                         verite_cellules)


class Faux:
    """Un « modèle » : la couleur moyenne de chaque jeton."""

    pas, noms = 16, ["couche_1"]

    def __call__(self, x):
        return [F.avg_pool2d(x, self.pas)[0]]


def _place(h=30, w=40, q=2, y0=7, x0=11):
    """Toutes les cellules d'un rectangle, sauf un bord de 2 cellules."""
    i, j = np.mgrid[2:h - 2, 2:w - 2]
    return {"forme": np.array([h, w, q]), "origine": np.array([y0, x0]), "cellules": (i * w + j).ravel()}


@pytest.mark.parametrize("cote", [72, 640])
def test_descripteurs_sur_les_bonnes_cellules(cote):
    place = _place()
    h, w, q = place["forme"]
    rgb = np.full((h * q, w * q, 3), 128, np.uint8)
    masque = np.zeros((h * q, w * q), bool)
    masque[2 * q:-2 * q, 2 * q:-2 * q] = True
    rouge, bleu = (255, 0, 0), (0, 0, 255)
    rgb[:, :w * q // 2], rgb[:, w * q // 2:] = rouge, bleu
    d, = decrire_image(Faux(), rgb, masque, place["forme"], place["cellules"], cote)
    assert d.shape == (len(place["cellules"]), 3) and d.dtype == np.float16
    i, j = place["cellules"] // w, place["cellules"] % w
    marge = 1.5 * 16 / (cote / (masque.sum(1).max())) / q  # un jeton et demi, en cellules
    loin = (i > marge) & (i < h - marge) & (j > marge) & (j < w - marge) & (np.abs(j + 0.5 - w / 2) > marge)
    if cote > 100:
        assert loin.sum() > 50
        np.testing.assert_allclose(d[loin], np.where((j[loin] < w // 2)[:, None], (1, 0, 0), (0, 0, 1)), atol=0.01)
    assert ((d[:, 0] > d[:, 2]) == (j < w // 2))[np.abs(j + 0.5 - w / 2) > 2].all()


def test_cellules_du_raster():
    place = _place(8, 8, 1)
    masque = torch.zeros(8, 12, dtype=torch.bool)  # raster élargi : l'ordre reste celui des cellules
    masque[2:6, 2:6] = True
    assert len(cellules_du_raster({"place": place, "masque": masque})) == 16
    masque[0, 0] = True
    with pytest.raises(AssertionError):
        cellules_du_raster({"place": place, "masque": masque})


class Plan:
    """Un plan à 500 mm, face à la caméra, albédo 0,2 à gauche et 0,6 à droite, quatre lampes d'intensités différentes."""

    C = [np.zeros(3)]
    exclues = np.array([[False, False, False, True]])
    haut, sol = np.zeros(3), -np.inf
    leds = {"mu": np.zeros(4), "I0": np.array([1.0, 2.0, 3.0, 5.0]) * 250_000}
    lampes = np.array([[-100.0, 0, 0], [100, 0, 0], [0, 100, 0], [0, -100, 0]])
    f, centre = 500.0, (40.0, 30.0)

    def __init__(self):
        self.rayons = SimpleNamespace(premier=self._premier, occulte=lambda o, d, t: np.zeros(len(o), bool),
                                      normales=lambda faces: np.tile((0.0, 0, -1), (len(faces), 1)))

    def _premier(self, o, d):
        return np.zeros(len(d), np.int64), (500 - o[:, 2]) / d[:, 2]

    def taille(self, k):
        return 60, 80

    def masque(self, k):
        m = np.zeros((60, 80), bool)
        m[10:50, 20:60] = True
        return m

    def directions(self, k, x, y):
        return np.stack([(x - self.centre[0]) / self.f, (y - self.centre[1]) / self.f, np.ones(len(x))], 1)

    def leds_monde(self, k):
        return self.lampes, np.broadcast_to((0.0, 0, 1), self.lampes.shape)

    def pile(self, k, cadre):
        from affinite_contexte.calibration import echelle_rvb

        y0, y1, x0, x1 = cadre
        y, x = np.mgrid[y0:y1, x0:x1]
        d = self.directions(k, x.ravel(), y.ravel())
        P = d * (500 / d[:, 2:])
        l = self.lampes[:, None] - P
        r = np.linalg.norm(l, axis=2)
        v = np.where(x.ravel() < 40, 0.2, 0.6) / np.pi * self.leds["I0"][:, None] * (-l[..., 2] / r) / r**2
        v = v.reshape(4, *x.shape)[..., None] * echelle_rvb()
        v[3] = 100  # lampe exclue : elle ne doit pas compter
        return v.astype(np.float32), np.zeros(v.shape[:3], np.float32)


def test_images():
    place = {"forme": np.array([22, 22, 2]), "origine": np.array([8, 18])}
    images, masque = images_de(Plan(), 0, place)
    assert masque.shape == (44, 44) and masque.sum() == 1600 and masque[2, 2] and not masque[1, 1]
    for nom, tolerance in (("base", 1e-3), ("moyenne", 0.03)):
        im = images[nom]
        gauche, droite = im[2:42, 2:22], im[2:42, 22:42]
        assert droite.mean() / gauche.mean() == pytest.approx(3, rel=tolerance), nom
        assert gauche.std() / gauche.mean() < 0.05 and (im[~masque] == 0).all()
    np.testing.assert_allclose(images["base"][20, 10], 0.2, rtol=1e-3)
    octets, expo = srgb(images["base"], masque)
    assert octets.dtype == np.uint8 and (octets[0, 0] == 128).all() and expo == pytest.approx(1.5, rel=1e-2)


def test_aires():
    rng = np.random.default_rng(0)
    e = rng.integers(0, 4, 3000)
    memes, autres = tirer_paires(e, rng)
    assert set(memes) == {1, 2, 3} and set(autres) == {(1, 2), (1, 3), (2, 3)}
    assert all(len(p) == 20_000 and (p[:, 0] != p[:, 1]).all() and (e[p] == m).all() for m, p in memes.items())
    assert all((e[p[:, 0]] == a).all() and (e[p[:, 1]] == b).all() for (a, b), p in autres.items())
    parfaits = np.eye(4, dtype=np.float32)[e]
    hasard = rng.normal(size=(3000, 16)).astype(np.float32)
    r = aires_pose({"parfait": cosinus(parfaits, parfaits.mean(0)), "hasard": cosinus(hasard, hasard.mean(0))}, memes, autres)
    assert set(r["parfait"]) == {"1|2", "1|3", "2|3", "total"}
    assert all(v == 1 for v in r["parfait"].values())
    assert all(v == pytest.approx(0.5, abs=0.03) for v in r["hasard"].values())
    assert aire(np.zeros(10), np.zeros(10)) == 0.5


def test_verite_cellules():
    m = np.zeros((10, 10), np.uint8)
    m[2:4, 2:4], m[2:4, 4:6], m[2:4, 5] = 1, 1, 2
    m[4:6, 2:4], m[4:6, 4] = 255, 1
    m[4, 5] = 0
    e = verite_cellules(m, (2, 2, 2), (2, 2), np.arange(4))
    assert e.tolist() == [1, 0, 0, 1]  # pure, mêlée, incertaine, pure avec du fond


def test_sneakers_refuse():
    permettre("moka_pot")
    permettre("sneakers", True)
    for objet in ("sneakers", "plate", "straw_hat"):
        with pytest.raises(SystemExit):
            permettre(objet)
    with pytest.raises(SystemExit):
        permettre("plate", True)
    with pytest.raises(SystemExit, match="preuve finale"):
        principal(["photo", "r", "s", "--lot", "martine:d4:0:sneakers"])


def test_commande_auc(tmp_path, capsys, monkeypatch):
    pytest.importorskip("donnees.notation")
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))  # la commande le change, il faut le rendre
    base = tmp_path / "bonn2011" / "minotaur" / "verite"
    (base / "d8" / "pose_00").mkdir(parents=True)
    (base / "materiaux.json").write_text(json.dumps({"materiaux": [{"nom": "a"}, {"nom": "b"}]}), encoding="utf-8")
    m = np.zeros((20, 20), np.uint8)
    m[:, :10], m[:, 10:] = 1, 2
    for nom, carte in (("materiau", m), ("zone", np.zeros_like(m))):
        Image.fromarray(carte).save(base / "d8" / "pose_00" / f"{nom}.png")
    cellules = np.arange(400)
    droite = (cellules % 20 >= 10).astype(np.float32)
    x = torch.from_numpy(np.stack([np.zeros(400), droite, droite, droite, droite]).astype(np.float16))
    place = {"forme": np.array([20, 20, 1]), "origine": np.array([0, 0]), "cellules": cellules}
    for dossier in ("r", "d", "z"):
        (tmp_path / dossier).mkdir()
    nom = "minotaur_d8_p00_v8__0"
    torch.save({"x": x, "masque": torch.ones(20, 20, dtype=torch.bool), "place": place}, tmp_path / "r" / f"{nom}.pt")
    np.savez(tmp_path / "d" / f"{nom}.npz", couche_1=np.stack([droite, 1 - droite], 1))
    np.savez(tmp_path / "z" / f"{nom}.npz", z=droite[:, None])
    principal(["auc", str(tmp_path / "d"), str(tmp_path / "r"), str(tmp_path), "--sortie", str(tmp_path / "a.json"), "--z", str(tmp_path / "z")])
    r = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))["objets"]["minotaur"]["moyenne"]
    assert set(r) == {"couche_1", "couleur", "canaux", "z"}
    assert all(v == {"a | b": 1.0, "total": 1.0} for v in r.values())

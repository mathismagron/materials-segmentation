"""Matières mesurées : BTF fabriquées en mémoire, et une fausse scène plane à la place du traceur. Sans carte ni réseau."""

import math
from types import SimpleNamespace

import numpy as np
import pytest
import torch

pytest.importorskip("cv2")  # groupe de dépendances `simulateur`

from labo.sim2 import matieres as M
from labo.sim2 import mesurees as B

L = H = 8
ALBEDO = np.array([0.6, 0.3, 0.2])
PENTE = (0.3, 0.2)  # BRDF * pi = albédo + 0.5 + 0.3 lx + 0.2 ly, toujours positive


def _directions():
    angles = np.radians([(0.0, 0.0)] + [(t, p) for t in (25, 50, 75) for p in range(0, 360, 15)])
    t, p = angles.T
    return np.stack([np.sin(t) * np.cos(p), np.sin(t) * np.sin(p), np.cos(t)], 1)


def _matiere(brdf, sur_la_vue=False):
    """BRDF x cos = `brdf(direction) / pi * cos(lumière)`, factorisée exactement : un facteur par (vue, lumière, canal)."""
    d = _directions()
    D = len(d)
    vue, lum = np.repeat(d[:, None], D, 1), np.repeat(d[None], D, 0)
    val = brdf(vue if sur_la_vue else lum) / math.pi * lum[..., 2:]  # [D, D, 3]
    U = np.log(val + B.EPS).reshape(D, D * 3, 1)
    return B.Matiere(U.astype(np.float32), np.ones((L * H, 1), np.float32), d, L, H, 36.0)


def _lineaire(w):
    return ALBEDO + 0.5 + PENTE[0] * w[..., 0:1] + PENTE[1] * w[..., 1:2]


def _unitaires(n, graine):
    g = np.random.default_rng(graine)
    a, r = g.uniform(0, 2 * math.pi, n), 0.8 * np.sqrt(g.random(n))
    return torch.tensor(np.stack([r * np.cos(a), r * np.sin(a), np.sqrt(1 - r * r)], 1), dtype=torch.float32)


def test_mat_parfait():
    mat = _matiere(lambda w: np.broadcast_to(ALBEDO, w.shape[:-1] + (3,)))
    rho0, gain = [0.5, 0.4, 0.1], [1.0, 2.0, 0.5]
    f = B.rapport(mat, torch.arange(20), _unitaires(20, 0), _unitaires(100, 1).view(20, 5, 3), gain, rho0)
    assert f.shape == (20, 5, 3)
    assert np.allclose(f.numpy(), ALBEDO * gain / rho0, rtol=0.01)


@pytest.mark.parametrize("sur_la_vue", [False, True])
def test_interpolation(sur_la_vue):
    """Une BRDF affine en (x, y) est exacte sous l'interpolation barycentrique, sur la lumière comme sur la vue."""
    mat = _matiere(_lineaire, sur_la_vue)
    vues, lum = _unitaires(30, 2), _unitaires(30, 3)
    f = B.rapport(mat, torch.arange(30), vues, lum[:, None])[:, 0]
    attendu = _lineaire((vues if sur_la_vue else lum).numpy())
    assert np.allclose(f.numpy(), attendu, rtol=0.01)


def test_texture_en_miroir():
    mat = SimpleNamespace(largeur=4, hauteur=2, cote_mm=4.0)  # un texel par mm en s, deux en t
    s = torch.tensor([0.5, 3.5, 4.5, 7.5, 8.5, -0.5])
    i, signe = B.texels(mat, torch.stack([s, torch.full_like(s, 0.5)], 1))
    assert i.tolist() == [4, 7, 7, 4, 4, 4]  # t croît vers le haut : premier rang en partant du bas, donc dernière ligne
    assert signe[:, 0].tolist() == [1, 1, -1, -1, 1, -1] and (signe[:, 1] == 1).all()


class Plan:
    """Le plan z = 0 pour seul maillage : deux faces de 200 mm."""

    def __init__(self):
        self.v = torch.tensor([[-100.0, -100, 0], [100, -100, 0], [100, 100, 0], [-100, 100, 0]])
        self.f = torch.tensor([[0, 1, 2], [0, 2, 3]])

    def premier(self, o, d):
        t = -o[:, 2] / d[:, 2]
        p = o + t[:, None] * d
        dedans = (p[:, :2].abs() <= 100).all(1) & (t > 0)
        return torch.where(dedans, (p[:, 1] > p[:, 0]).long(), -1), t


def scene(mats, matiere, miroir=False):
    m = Plan()
    coins = torch.zeros(2, 3, 16)
    coins[..., 8:10] = m.v[m.f][..., :2] * torch.tensor([1.0, -1.0 if miroir else 1.0]) + 500  # UV en mm
    N = SimpleNamespace(torch=lambda: torch.tensor([0.0, 0, 1]).repeat(4))
    return SimpleNamespace(maillage=m, n_objet=2, matiere=torch.tensor(matiere), coins_t=coins, N=N, desc={"mats": mats})


@pytest.mark.parametrize("miroir", [False, True])
def test_facteur_sur_un_plan(monkeypatch, miroir):
    """La lumière en +x, puis en +y du monde : la texture tourne avec les UV, le miroir en v retourne y, et les répétitions en miroir retournent l'axe."""
    mat = _matiere(_lineaire)
    monkeypatch.setattr(B, "charger", lambda nom, dev: mat)
    sc = scene([{"mesuree": "x01", "gain": [1.0] * 3, "rho0": [1.0] * 3}, {}], [0, 0], miroir)
    R = torch.diag(torch.tensor([1.0, -1, -1]))[None]
    C = torch.tensor([[0.0, 0, 600]])
    lampes = torch.tensor([[[3000.0, 0, 4000], [0, 3000, 4000]]])
    pix = torch.stack(torch.meshgrid(torch.arange(0.0, 200, 3), torch.arange(0.0, 200, 3), indexing="xy"), -1).view(-1, 2)
    f = B.facteur(sc, R, C, 1000.0, (99.5, 99.5), lampes, pix, torch.zeros(len(pix), dtype=torch.long))
    P = torch.stack([(pix[:, 0] - 99.5) * 0.6, -(pix[:, 1] - 99.5) * 0.6, torch.zeros(len(pix))], 1)
    st = P[:, :2] + torch.tensor([500.0, -500.0 if miroir else 500.0])  # en miroir, v = 500 - Y et t = -v
    texture = 36.0  # même découpage que `texels`
    retourne = torch.remainder(torch.floor(st / texture), 2) * -2 + 1
    interieur = ((torch.remainder(st, texture) - texture / 2).abs() < texture / 2 - 1.5).all(1)  # loin des coutures
    assert interieur.sum() > 1000
    for lampe in range(2):
        l = lampes[0, lampe] - P
        l = l / l.norm(dim=1, keepdim=True)
        # repère de la BTF : x = +X, y = n x x = +Y dans les deux cas : en miroir, t suit -v
        local = l[:, :2] * retourne
        attendu = _lineaire(local.numpy())
        assert np.allclose(f[:, lampe].numpy()[interieur], attendu[interieur], rtol=0.015)


def test_hors_matiere_mesuree(monkeypatch):
    mat = _matiere(lambda w: np.broadcast_to(ALBEDO, w.shape[:-1] + (3,)))
    monkeypatch.setattr(B, "charger", lambda nom, dev: mat)
    sc = scene([{"mesuree": "x01", "gain": [1.0] * 3, "rho0": [1.0] * 3}, {}], [0, 1])
    R, C = torch.diag(torch.tensor([1.0, -1, -1]))[None], torch.tensor([[0.0, 0, 600]])
    lampes = torch.tensor([[[0.0, 0, 600]]])
    # la face 0 (y < x) est mesurée, la face 1 ne l'est pas, le dernier pixel sort du plan
    pix = torch.tensor([[150.0, 150], [50, 50], [5000, 0], [99.5, 99.5]])
    f = B.facteur(sc, R, C, 1000.0, (99.5, 99.5), lampes, pix, torch.zeros(4, dtype=torch.long))[:, 0].numpy()
    assert np.allclose(f[0], ALBEDO, rtol=0.01) and np.allclose(f[1:3], 1)
    assert (f[3] > ALBEDO - 1e-3).all() and (f[3] < 1 + 1e-3).all()  # à cheval : un mélange


def test_regle_de_verite():
    table = {n: {"famille": B.FAMILLE[n[:-2]], "albedo": [0.3] * 3} for n in ("fabric01", "felt01", "leather01", "leather02", "stone01")}
    fab, feu, cuir, cuir2 = (B.neuve(n, table) for n in ("fabric01", "felt01", "leather01", "leather02"))
    simule = lambda sur, **k: B.neuve("fabric01", table) | {"mesuree": None, "sur": sur, "metal": 0.0, "f0": [0.04] * 3} | k
    assert M.separables(fab, feu, 0.3) and not M.separables(fab, fab, 0.3)
    assert not M.separables(cuir, cuir2, 0.3) and not M.distinctes(cuir, cuir2, 0.3, True)
    assert not M.separables(cuir, simule("cuir"), 0.3) and M.separables(fab, simule("tissu"), 0.3)
    assert M.separables(cuir, simule("plastique"), 0.3) and M.separables(cuir, simule("metal", metal=1.0), 0.3)
    assert B.disponibles(table, False) == {"tissu": ["fabric01", "felt01"], "cuir": ["leather01"], "pierre": ["stone01"]}
    assert B.disponibles(table, True) == {"cuir": ["leather02"]}

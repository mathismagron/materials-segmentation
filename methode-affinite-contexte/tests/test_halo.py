"""Le halo par point et sa teinte, dans le vrai traceur. Demande un GPU et Mitsuba."""
import numpy as np
import pytest
import torch

if not torch.cuda.is_available():
    pytest.skip("pas de GPU", allow_module_level=True)
pytest.importorskip("mitsuba")

from labo.sim2 import traceur as T  # noqa: E402


def plaque(halo=None, **m):
    """Un carré de 60 mm vu d'en haut, sous trois LED."""
    v = np.array([[-30, -30, 0], [30, -30, 0], [30, 30, 0], [-30, 30, 0]], np.float32)
    f = np.array([[0, 1, 2], [0, 2, 3]])
    un = lambda *x: np.tile(np.array(x, np.float32), (6, 1))
    geo = {"v": v, "f": f, "n": np.tile([[0, 0, 1.0]], (4, 1)), "e": np.zeros(2, int), "rho": un(0, 0, 0), "f0": un(0.8, 0.8, 0.8), "r1": un(0.12), "r2": un(0.55), "m": un(0), "uv": un(0, 0)}
    if halo is not None:
        geo["halo"] = un(halo)
    fiche = {"metal": 1.0, "w2": 0.2, "sigma": 0.0, "sheen": 0.0, "vernis": 0.0, "aniso": 0.0, "fond": 0.0} | m
    return T.Scene({"mats": [fiche], "support": None, "cible": [0, 0, 0]}, geo)


def lire(sc):
    R, C = np.diag([1.0, -1, -1])[None], np.array([[0, 0, 600.0]])
    led = np.array([[[0, 60, 600.0], [150, 0, 600], [330, 0, 520]]])
    axe = -led / np.linalg.norm(led, axis=2, keepdims=True)
    pix = torch.tensor([[50.0 + i, 50 + j] for i in range(-6, 7, 3) for j in range(-6, 7, 3)], device="cuda")
    return T.tracer(sc, R, C, 1000.0, (50, 50), led, axe, np.zeros(3), np.full(3, 1e6), pix, torch.zeros(len(pix), dtype=torch.long, device="cuda"), spp=64)[0]


def test_sans_halo_rien_ne_change():
    a, b = lire(plaque()), lire(plaque(0.0, halo_n=0.0))
    assert torch.allclose(a, b, rtol=1e-5)  # les sommes en parallèle changent le dernier chiffre
    assert torch.allclose(a[..., 0], a[..., 2])


def test_le_halo_prend_au_coeur():
    a, b = lire(plaque()).mean(0)[:, 1], lire(plaque(1.0)).mean(0)[:, 1]
    assert b[2] > 1.8 * a[2] and b[0] < a[0]  # plus de lumière loin du reflet, moins au plein reflet


def test_teinte_du_halo():
    y = lire(plaque(halo_n=3.0)).mean(0)
    bleu = y[:, 2] / y[:, 0]
    assert bleu[2] > 1.8 and bleu[0] < 1.1 and bleu[2] > bleu[0]
    assert torch.allclose(y[:, 1], lire(plaque()).mean(0)[:, 1], rtol=1e-5)  # le vert, au milieu, ne bouge pas


def test_halo_par_tuile():
    """Une tuile d'état uniforme et une valeur aux coins disent la même chose."""
    sc = plaque(1.0)
    geo_tuile = plaque(None, coteB=20.0)
    q = torch.zeros(8, 8, 8, device="cuda")
    q[..., 7] = 1
    t = geo_tuile.table.torch().view(-1, T.N_MAT).clone()
    t[0, T.SUR["nB"]], t[0, T.SUR["cB"]] = 8, 1 / 20
    geo_tuile.table, geo_tuile.tuiles = T.tampon(t), T.dr.cuda.ad.Float16(q.half().reshape(-1))
    geo_tuile.coins_t[:2, :, 10] = 1  # masque plein
    geo_tuile.coins = T.tampon(geo_tuile.coins_t)
    assert torch.allclose(lire(sc), lire(geo_tuile), rtol=1e-3)


def test_lueur():
    """La pièce se voit dans le métal, au niveau demandé, et rien ne change sans elle."""
    a, sc = lire(plaque()), plaque()
    sc.lueur = 1e-3
    d = (lire(sc) - a).mean((0, 2))
    e = 1e6 / torch.tensor([60.0**2 + 600**2, 150.0**2 + 600**2, 330.0**2 + 520**2], device="cuda")
    assert torch.allclose(d / e, torch.full((3,), 0.8e-3, device="cuda"), rtol=0.1)

"""Le filtre de la lumière indirecte enlève le grain, garde la trame de l'albédo et ne mélange pas deux matières."""

import inspect

import numpy as np
import pytest
import torch

from labo.sim2 import debruit


def scene(n=48):
    y, x = torch.meshgrid(torch.arange(n), torch.arange(n), indexing="ij")
    place = (y * n + x).reshape(-1)
    P = torch.stack([x, y, torch.zeros_like(x)], -1).reshape(-1, 3).float()
    N = torch.tensor([0.0, 0, 1]).expand(n * n, 3)
    mat = (x >= n // 2).long().reshape(-1)
    albedo = torch.where((x + y) % 2 == 0, 0.6, 0.2).reshape(-1, 1, 1).expand(-1, 1, 3)  # une trame d'un pixel
    irradiance = torch.where(mat == 0, 1.0, 3.0).reshape(-1, 1, 1, 1).expand(-1, 1, 2, 3)
    return place, P, N, mat, albedo, irradiance * (albedo + debruit.FOND)[:, :, None]


def test_le_grain_baisse_sans_effacer_la_trame_ni_la_frontiere():
    place, P, N, mat, albedo, vrai = scene()
    g = torch.Generator().manual_seed(0)
    a, b = (vrai * (1 + 0.3 * torch.randn(vrai.shape[:3], generator=g))[..., None] for _ in "ab")
    x = debruit.indirect(a, b, albedo, place, (48, 48), P, N, mat, 1.0)
    avant, apres = ((a + b) / 2 - vrai).abs().mean(), (x - vrai).abs().mean()
    assert apres < 0.35 * avant
    assert abs(float(x[mat == 0].mean() / vrai[mat == 0].mean()) - 1) < 0.03  # rien ne passe d'une matière à l'autre
    assert abs(float(x[mat == 1].mean() / vrai[mat == 1].mean()) - 1) < 0.03


def test_sans_grain_rien_ne_change():
    place, P, N, mat, albedo, vrai = scene()
    x = debruit.indirect(vrai.clone(), vrai.clone(), albedo, place, (48, 48), P, N, mat, 1.0)
    assert torch.allclose(x, vrai, rtol=1e-4)


def test_la_production_prend_le_remede():
    """Sans option, `produire` et `refaire` passent le même remède à `mesurer`."""
    from labo.sim2 import produire

    assert produire.REMEDE == "strate+debruit" == inspect.signature(produire.exemple).parameters["remede"].default


def _traceur():
    mi = pytest.importorskip("mitsuba")
    if "cuda_ad_rgb" not in mi.variants() or not torch.cuda.is_available():
        pytest.skip("il faut une carte NVIDIA")
    from labo.sim2 import traceur

    return traceur


def test_separer_ne_change_que_le_rangement():
    """Mêmes rayons, rangés à part : direct et indirect refont la radiance, et l'indirect existe (deux plans en équerre)."""
    T = _traceur()
    v = np.array([[-20, -20, 0], [20, -20, 0], [20, 20, 0], [-20, 20, 0], [20, -20, 0], [20, 20, 0], [20, 20, 30], [20, -20, 30]], np.float32)
    f = np.array([[0, 1, 2], [0, 2, 3], [4, 7, 6], [4, 6, 5]])
    n = np.array([[0, 0, 1]] * 4 + [[-1, 0, 0]] * 4, np.float32)
    coins = lambda x: np.full((len(f), 3, *np.shape(x)), x, np.float32)
    geo = {"v": v, "f": f, "n": n, "rho": coins([0.7, 0.5, 0.3]), "r1": coins([0.4]), "f0": coins([0.04] * 3), "r2": coins([0.4]), "uv": coins([0.0, 0.0]), "m": coins([0.0]), "e": np.zeros(len(f), int)}
    mat = {"metal": 0, "w2": 0.0, "sigma": 0.2, "sheen": 0.0, "vernis": 0.0, "aniso": 0.0, "fond": 0.0}
    sc = T.Scene({"mats": [mat], "support": None}, geo)
    R = np.array([[[1.0, 0, 0], [0, -1, 0], [0, 0, -1]]])
    k = dict(R=R, C=np.array([[0.0, 0, 200]]), focale=400.0, centre=(31.5, 31.5), led_p=np.array([[[-50.0, 0, 150], [-60, 40, 120]]]), led_a=np.array([[[0.0, 0, -1]] * 2]), mu=[1.0, 1.0], I0=[2e4, 2e4],
             pixels=np.stack(np.meshgrid(np.arange(8, 56, 3), np.arange(8, 56, 3)), -1).reshape(-1, 2).astype(np.float32), vue=np.zeros(256, int), spp=32, flou=0.5)
    y, vu = T.tracer(sc, **k)
    D, A, B, alb, vu2 = T.tracer(sc, separer=True, **k)
    assert torch.allclose(y, D + (A + B) / 2, rtol=1e-3, atol=1e-6) and torch.equal(vu, vu2)
    assert float(((A + B) / 2).sum()) > 0.001 * float(D.sum())
    assert torch.allclose(alb[vu > 0.99].mean(0).cpu(), torch.tensor([0.7, 0.5, 0.3]), atol=1e-3)
    z, _ = T.tracer(sc, strate=True, **k)
    assert abs(float(z.sum() / y.sum()) - 1) < 0.02  # mieux répartis, pas plus clairs

"""Contrôles de la sonde E050, sans les tables réelles."""
import numpy as np
import torch

from matseg.sonde import Sonde, directions, simuler


def test_invariance_ordre_et_masque():
    rng = np.random.default_rng(16)
    geo = directions(rng, 32, 24)
    x, ok, ref, expose = simuler(geo, rng, "ggx")
    assert x.shape == (2, len(ok), 24, 4)
    assert ref.shape == (2, len(expose))
    assert len(ok) and (ok.sum(1) >= 6).all()
    modele = Sonde()
    a = modele(x, ok)
    permutation = rng.permutation(24)
    b = modele(x[:, :, permutation], ok[:, permutation])
    c = modele(x.masked_fill(~ok[..., None], 100), ok)
    torch.testing.assert_close(a, b)
    torch.testing.assert_close(a, c)


def test_tirage_apparie():
    geo = directions(np.random.default_rng(23), 64, 30)
    for famille in ("ggx", "beckmann"):
        x, ok, _, expose = simuler(geo, np.random.default_rng(42), famille)
        y, masque, _, pres = simuler(geo, np.random.default_rng(42), famille, inverse=True)
        assert torch.equal(ok, masque) and np.array_equal(expose, pres)
        assert torch.equal(x[..., :3], y[..., :3]) and torch.equal(x[0, ..., :3], x[1, ..., :3])
        assert torch.isfinite(x).all() and torch.isfinite(y).all()
        assert not torch.equal(x[..., 3], y[..., 3])

"""Les lectures d'entraînement tassées se relisent : points exacts, descripteurs à moins de 0,4 % près."""

import pytest
import torch

pytest.importorskip("zstandard")  # groupe de dépendances `simulateur`

from labo.sim2.stockage import lire_lecture, tasser


def test_aller_retour(tmp_path):
    g = torch.Generator().manual_seed(0)
    d = {"x": (torch.randn(5, 300, generator=g) * 3).half(), "plus": torch.zeros(2, 300).half(), "P": (torch.randn(300, 3, generator=g) * 100).half(),
         "e": torch.randint(-1, 4, (300,), generator=g).to(torch.int8), "K": 4, "source": "x"}
    d["x"][0, 0] = 65504.0  # la plus grande valeur ne doit pas devenir infinie
    torch.save(tasser(d), tmp_path / "a.pt")
    r = lire_lecture(tmp_path / "a.pt")
    assert torch.equal(r["P"], d["P"]) and torch.equal(r["e"], d["e"]) and torch.equal(r["plus"], d["plus"]) and r["K"] == 4 and r["source"] == "x"
    assert r["x"].dtype == torch.float16 and r["x"].shape == d["x"].shape and torch.isfinite(r["x"]).all()
    a, b = d["x"].double(), r["x"].double()
    assert ((a - b).abs() <= 0.004 * a.abs() + 1e-7).all()
    torch.save(d, tmp_path / "b.pt")
    assert torch.equal(lire_lecture(tmp_path / "b.pt")["x"], d["x"])


def test_la_place_gagnee_va_jusqu_au_disque(tmp_path):
    d = {"x": torch.zeros(20, 5000).half()}
    torch.save(tasser(d), tmp_path / "a.pt")
    d["x"] = torch.randn(20, 5000, generator=torch.Generator().manual_seed(0)).half()
    torch.save(tasser(d), tmp_path / "b.pt")
    assert (tmp_path / "a.pt").stat().st_size < 4000 and (tmp_path / "b.pt").stat().st_size < 200_000  # 200 000 octets avant tassage

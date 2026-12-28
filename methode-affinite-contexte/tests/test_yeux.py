"""L'avis visuel donné au réseau : même ordre de cellules, absence tirée au sort, et la porte qui part de zéro."""

import io

import numpy as np
import pytest
import torch
from PIL import Image

from labo import yeux


def lecture(h=6, w=8, q=2):
    m = torch.zeros(h, w)
    m[1:5, 2:7] = 1
    mp = m.repeat_interleave(q, 0).repeat_interleave(q, 1)
    mp[2, 4:6] = 0
    n = int(m.sum())
    return {"masque": m > 0, "masque_px": mp > 0, "q": q, "P": torch.zeros(n, 3), "x": torch.zeros(4, n)}, n


def test_charger(tmp_path):
    d, n = lecture()
    f = tmp_path / "rasters/00012_3.pt"
    f.parent.mkdir()
    torch.save(d, f)
    Y = tmp_path / "yeux"
    Y.mkdir()
    (Y / "yeux.txt").write_text("x")
    assert yeux.est_yeux(Y) and yeux.verifier(f.parent, Y) == ["00012_3"]
    with pytest.raises(FileNotFoundError):
        yeux.charger([f], Y)
    np.savez(Y / "00012_3.npz", tete=np.arange(32 * n, dtype=np.float16).reshape(n, 32), biais=1.0)
    x = yeux.charger([f], Y)[0]["face"]
    assert x.shape == (yeux.N_YEUX, n) and (x[-1] == 1).all() and x[3, 2] == yeux.ECHELLE * (2 * 32 + 3)
    vides = [float(yeux.charger([f], Y, g)[0]["face"].abs().sum()) == 0 for g in range(200)]
    assert 0.15 < np.mean(vides) < 0.35


def test_toile_remise_en_place(tmp_path):
    d, _ = lecture()
    mp = d["masque_px"].numpy()
    y, x = np.nonzero(mp)
    s = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
    p = {}
    for j in range(3):
        t = io.BytesIO()
        Image.fromarray(np.full((*mp[s].shape, 3), 40 * j, np.uint8)).save(t, "JPEG", quality=95)
        p[f"i{j}"] = np.frombuffer(t.getvalue(), np.uint8)
    np.savez(tmp_path / "a.npz", m=np.zeros(1), **p)
    vues, base, m = yeux.toile_de(tmp_path / "a.npz", d, 2)
    assert len(vues) == 2 and base.tolist() == [True, False] and vues[1].shape == (*mp.shape, 3)
    assert abs(int(vues[1][s].mean()) - 40) < 3 and (vues[1][0] == 128).all()

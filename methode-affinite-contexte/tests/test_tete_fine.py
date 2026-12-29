import io

import numpy as np
import torch
from PIL import Image

from labo.tete_fine import PAS, Fine, Octets, pertes, poser_decor, transformer


def _exemple(tmp_path):
    m = np.zeros((200, 260), np.uint8)
    m[20:180, 20:130], m[20:180, 130:240] = 1, 2
    x = np.random.default_rng(0).integers(60, 200, (*m.shape, 3)).astype(np.uint8)
    d = {}
    for i in range(3):
        t = io.BytesIO()
        Image.fromarray(x).save(t, "JPEG", quality=95)
        d[f"i{i}"] = np.frombuffer(t.getvalue(), np.uint8)
    np.savez_compressed(tmp_path / "1_0.npz", m=m, pas=np.float32(0.3), **d)
    (tmp_path / "1_3.npz").write_bytes((tmp_path / "1_0.npz").read_bytes())
    x = {"fichier": str(tmp_path / "1_0.npz"), "metaux": [2], "soeurs": [str(tmp_path / "1_3.npz")]}
    return Octets([("simulee", x, (1, i)) for i in range(4)], 3, 0.5)


def test_transformer_garde_les_matieres_en_place(tmp_path):
    vues = list(_exemple(tmp_path))
    assert {len(v) for v in vues} <= {1, 2}
    for ex in (ex for v in vues for ex in v):
        toile, base, e, q, classes = transformer(ex, 256, "cpu", 1.0, 0.5)
        assert toile.shape[1:] == (3, 256, 256) and e.shape == (256 // PAS, 256 // PAS) and len(toile) == len(base)
        assert set(e.unique().tolist()) <= {0, 1, 2} and (e > 0).any()
        assert ((e > 0) == (q > 0)).all() and classes.tolist() == [0, 1001, 1002]


def test_la_tete_apprend_un_bord(tmp_path):
    torch.manual_seed(0)
    source, *x = "simulee", *transformer(_exemple(tmp_path)[0][0], 64, "cpu", 0.0)
    toile, base, e, q, classes = x
    e = torch.ones(32, 32, dtype=torch.long)
    e[:, 16:] = 2
    tete, g = Fine([8]), torch.Generator().manual_seed(0)
    couches = [torch.randn(len(toile), 8, 4, 4)]
    toile = torch.full_like(toile, 100)
    toile[:, :, :, 32:] = 160
    opt, L = torch.optim.Adam(tete.parameters(), 2e-3), []
    for _ in range(25):
        z = tete(couches, toile, base)
        assert z.shape == (32, 32, 32)
        a, b = pertes([(z, e, e), (z, e, e)], classes, tete.biais, True, g, n=200, ancres=100)
        opt.zero_grad(), (a + b).backward(), opt.step()
        L.append(float(b))
    assert L[-1] < 0.6 * L[0]


def test_un_decor_garde_les_reflets():
    """Sous une lampe, un reflet dépasse la base : il reste aussi fort et devient blanc, la surface change de couleur."""
    base = torch.full((3, 40, 40), 0.4)
    lin = torch.stack([base * 0.5, base * 0.5])
    lin[1, :, 10:20, 10:20] += 0.5
    r = poser_decor(lin, base, np.random.default_rng(3), torch.Generator().manual_seed(3), "cpu")
    change = (r[0] - lin[0]).abs().amax(0) > 1e-3
    assert change.any() and not change.all()
    pic = change[10:20, 10:20]
    if pic.any():
        assert (r[1, :, 10:20, 10:20] - r[0, :, 10:20, 10:20])[:, pic].min() > 0.2

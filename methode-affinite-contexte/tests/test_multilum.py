import io
import zipfile

import numpy as np
import torch
from PIL import Image

from labo import multilum
from labo.tete_fine import Octets, pertes


def test_morceaux():
    carte = np.zeros((200, 300), np.int32)
    carte[:, :100], carte[:, 100:200], carte[:, 200:] = 5, 7, 5
    m, classes = multilum.morceaux(carte)
    assert sorted(classes) == [0, 3005, 3005, 3007]  # la classe 5 fait deux morceaux
    assert m[100, 50] != m[100, 250] and m[100, 50] > 0
    assert (m[:, 98:102] == 0).all()  # bord rogné


def test_lecture_et_perte(tmp_path, monkeypatch):
    h, w = 160, 240
    carte = np.full((h, w), 5, np.uint8)
    carte[:, 80:160] = 7
    alea = np.random.default_rng(0)
    archive = tmp_path / "a.zip"

    def jpeg(x):
        b = io.BytesIO()
        Image.fromarray(x).save(b, "JPEG")
        return b.getvalue()

    with zipfile.ZipFile(archive, "w") as z:
        for j in range(multilum.SOURCES):
            z.writestr(f"maison_salon1/dir_{j}_mip2.jpg", jpeg(alea.integers(40, 200, (h, w, 3)).astype(np.uint8)))
    b = io.BytesIO()
    Image.fromarray(carte).save(b, "PNG")
    monkeypatch.setattr(multilum.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b.getvalue()))
    (tmp_path / "lampes").mkdir()
    assert multilum.une("maison_salon1", archive, tmp_path) == ("maison_salon1", None)
    multilum.lister(tmp_path)
    import json

    x = json.loads((tmp_path / "liste.json").read_text())[0]
    assert x["matieres"] == 2 and x["fichier"].endswith("maison-salon1_0.npz")
    source, octets, base, m, p, classes, *_ = Octets([("simulee", x, 0)], 5)[0][0]
    assert classes.tolist().count(3005) == 2 and len(octets) == len(base) + 1
    # deux morceaux d'une même classe ne comptent pas : les rapprocher ou les éloigner ne change pas la perte
    e = m[::2, ::2].long()
    z = torch.zeros(2, *e.shape)
    for loin in (0.0, 5.0):
        for j, c in enumerate(classes.tolist()):
            z[0][e == j], z[1][e == j] = (4.0 if c == 3007 else 0.0), (loin if j == classes.tolist().index(3005) else 0.0)
        v = float(pertes([(z, e, e)], classes, torch.tensor(3.0), True, torch.Generator().manual_seed(0))[0])
        if loin == 0.0:
            premier = v
    assert abs(v - premier) < 0.02

import json

import numpy as np
import pytest

from matseg import transfert_pics as tp


def test_classe_uniquement_sur_la_zone_sans_avis():
    y = np.array([0, 0, -1, 1, 1])
    z = np.array([2, 2, 1, 0, 0])
    r = tp.noter(y, z, np.array([True, False, True, True, True]))
    assert r["k_tous"] == 3 and r["k"] == 2 and r["miou"] == 1
    assert r["effectifs_notes"] == [2, 0, 2]
    json.dumps(r)
    z[2] = -1
    with pytest.raises(ValueError):
        tp.noter(y, z, y >= 0)


def test_masque_lego_uniquement_pour_la_note(monkeypatch):
    p = np.arange(15).reshape(5, 3)
    t = {"points": p, "debut": np.arange(6), "masque_transparent": np.array([0, 0, 1, 0, 1])}
    monkeypatch.setattr(tp, "charger_table", lambda chemin: t)
    monkeypatch.setattr(tp.etape_c, "table", lambda nom: nom)
    monkeypatch.setattr(tp.reel, "labels_martine", lambda *args: (None, None))
    assert tp.reference("lego_d8", p, None).tolist() == [0, 0, -1, 0, -1]
    with pytest.raises(ValueError):
        tp.reference("lego_d8", p[::-1], None)

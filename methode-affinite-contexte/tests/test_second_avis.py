"""Le second avis s'ajoute dans l'ordre des cellules, borné, et un poids nul ne change rien (E102)."""

import os

import numpy as np
import torch

os.environ.setdefault("W", "runs"), os.environ.setdefault("M", "runs")  # `labo.commun` les demande à l'import

from labo.surface import BORNE_AVIS, second_avis


def test_second_avis(tmp_path):
    z = np.array([[0.0, 0], [1, 0], [9, 0], [0, 1]], np.float16)
    np.savez(tmp_path / "x_p00_v8__0.npz", tete=z, biais=np.float32(2.0))
    s = second_avis(tmp_path, "x_p00_v8", torch.tensor([3, 0, 2]))
    assert torch.allclose(s, torch.tensor([[2.0, 1, -BORNE_AVIS], [1, 2, -BORNE_AVIS], [-BORNE_AVIS, -BORNE_AVIS, 2]]))


def test_region_melee_se_decoupe():
    from labo.surface import etiqueter

    P = np.c_[np.arange(20.0), np.zeros((20, 2))]
    N = np.tile([0.0, 0, 1], (20, 1))
    v = {"f": {"reg_appuis": np.zeros(20, int), "regions": np.zeros(40, int)}, "P": P, "N": N, "Pc": np.repeat(P, 2, 0), "Nc": np.repeat(N, 2, 0)}
    moitie = (np.arange(20) >= 10).astype(int)
    t = etiqueter(v, moitie, 2, 1.0)
    assert (t == np.repeat(moitie, 2)).mean() > 0.9  # deux matières dans une région : elle se découpe
    assert len(np.unique(etiqueter(v, moitie, 2, 1.0, pure=0))) == 1  # l'ancien vote
    presque = np.zeros(20, int)
    presque[3] = 1
    assert (etiqueter(v, presque, 2, 1.0) == 0).all()  # un seul appui contraire : la région reste entière

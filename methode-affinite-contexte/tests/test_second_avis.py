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

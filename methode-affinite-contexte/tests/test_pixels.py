import numpy as np
import torch

from labo.reel.pixels import decider


def test_le_bord_suit_la_description_fine():
    """Deux groupes séparés à la colonne 12 par les cellules, alors que la description change au pixel 14."""
    h, w, q = 10, 10, 3
    e = (np.arange(h * w) % w >= 4).astype(int)
    dense = torch.zeros(4, h * q, w * q)
    dense[0, :, 14:] = 3.0
    mu, var = torch.tensor([[0.0, 0, 0, 0], [3.0, 0, 0, 0]]), torch.zeros(2)
    guide = torch.zeros(3, h * q, w * q)
    r = decider(e, (h, w, q), np.arange(h * w), np.ones((h * q, w * q), bool), 1.0, torch.zeros(h * w, 2), [(1.0, mu, var, 2.0, torch.tensor([True, True]))], [dense], guide, portee=2.0)
    assert r.shape == (h * q, w * q) and set(np.unique(r)) == {1, 2}
    assert (r[:, :14] == 1).mean() > 0.97 and (r[:, 14:] == 2).mean() > 0.97

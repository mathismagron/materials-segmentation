"""Moyenner les descriptions avant de comparer : moins de bruit que moyenner les comparaisons, et les points jamais vus ensemble se comparent."""

import numpy as np
import torch

from labo.reel.moyenner import cote_moyenne
from labo.surface import nappe


def test_deux_moities_jamais_vues_ensemble():
    h = np.random.default_rng(0)
    P = np.c_[h.uniform(0, 100, 600), h.uniform(0, 20, 600), np.zeros(600)].astype(np.float32)
    m = (P[:, 0] // 25).astype(int) % 2  # quatre bandes, deux matières
    V = []
    for k in range(6):
        i = np.flatnonzero(P[:, 0] < 52 if k % 2 else P[:, 0] > 48)
        z = torch.tensor(np.c_[m[i] * 2.5, np.zeros(len(i))] + h.normal(0, 0.5, (len(i), 2)), dtype=torch.float32)
        V.append({"P": P[i], "N": np.tile(np.float32([0, 0, 1]), (len(i), 1)), "F": np.ones(len(i), np.float32), "Z": z, "S": cote_moyenne(z, 2.0)})
    Q, _, _, pool, s = nappe(V, valeurs=["Z"])
    x = (Q[:, 0] // 25).astype(int) % 2
    meme = torch.as_tensor(x[:, None] == x[None])
    loin = torch.as_tensor(abs(Q[:, None, 0] - Q[None, :, 0]) > 55)
    r = cote_moyenne(s["Z"], 2.0)
    juste = lambda c: float(((c > 0) == meme)[loin].float().mean())
    assert s["Z"].shape == (len(pool), 2) and juste(r) > 0.97 and juste(r) >= juste(s["S"])

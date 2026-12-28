"""La moyenne des vues qui penche vers la plus sévère."""

import numpy as np
import torch

from labo.surface import partager


def vues(n_vues=6, voient=2, n=400):
    """Un plan, deux matières. Deux vues sur six voient la différence nettement, les autres disent « même » sans conviction."""
    h = np.random.default_rng(0)
    P = np.c_[h.uniform(0, 100, (n, 2)), np.zeros(n)].astype(np.float32)
    m = P[:, 0] > 50
    V = []
    for k in range(n_vues):
        meme = torch.as_tensor(m[:, None] == m[None])
        S = torch.where(meme, 3.0, -4.0 if k < voient else 3.0) + 0.2 * torch.randn(n, n, generator=torch.Generator().manual_seed(k))
        V.append({"S": (S + S.T) / 2, "P": P, "N": np.tile(np.float32([0, 0, 1]), (n, 1)), "F": np.ones(n), "n": n})
    return V


def test_tau_garde_ce_que_peu_de_vues_voient():
    V = vues()
    P, _, e, _ = partager(V, 0.0, points=300)
    assert e.max() == 0  # la moyenne : 2/6 de -4 et 4/6 de 3, donc réunis
    P, _, e, _ = partager(V, 0.0, points=300, tau=1.0)
    m = P[:, 0] > 50
    assert e.max() == 1 and (len(set(e[m])), len(set(e[~m]))) == (1, 1)


def test_tau_nul_ne_change_rien():
    V = vues(voient=6)
    a, b = partager(V, 0.0, points=300), partager(V, 0.0, points=300, tau=1e-4)
    assert (a[2] == b[2]).all() and a[2].max() == 1

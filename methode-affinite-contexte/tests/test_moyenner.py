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


def test_a_angle_egal_ne_confond_pas_l_angle_et_la_matiere():
    """Une même matière vue de face ici et de biais là : sa description dérive avec l'angle. Comparée sous le même angle, elle redevient la même, et une autre matière reste une autre."""
    import numpy as np
    import torch

    from labo.reel.moyenner import a_angle_egal, cote_moyenne

    h = np.random.default_rng(0)
    P = np.c_[h.uniform(0, 100, (300, 2)), np.zeros(300)].astype(np.float32)
    N = np.tile(np.float32([0, 0, 1]), (300, 1))
    autre = P[:, 0] > 66
    V = []
    for k in range(8):  # la gauche se voit surtout de face, le milieu surtout de biais
        c = np.clip(np.where(P[:, 0] < 33, 0.95 - 0.05 * k, 0.45 + 0.05 * k), 0.3, 1).astype(np.float32)
        z = np.stack([8 * c + 6 * autre, h.normal(0, 0.1, 300)], 1).astype(np.float32)
        V.append({"P": P, "N": N, "F": c**2, "Z": torch.from_numpy(z)})
    S = a_angle_egal(V, P, N, "Z", 2.0)
    F = np.stack([v["F"] for v in V])
    m = torch.from_numpy((np.stack([v["Z"].numpy() for v in V]) * F[..., None]).sum(0) / F.sum(0)[:, None])
    M = cote_moyenne(m.float(), 2.0)
    g, c, d = P[:, 0] < 33, (P[:, 0] > 33) & ~autre, autre
    assert S[g][:, c].median() > 1.5 > M[g][:, c].median()
    assert S[c][:, d].median() < -4 and torch.allclose(S, S.T, atol=1e-4)

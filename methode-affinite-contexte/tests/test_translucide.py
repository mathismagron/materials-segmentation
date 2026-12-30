import numpy as np
import torch

from labo.translucide import cumuls, ecart, flou, gains


def scene(gain_rouge, n=12, C=24, L=30, mm=0.24, bruit=0.01, reflet=0.0, graine=0, albedo=(0.7, 0.7, 0.7)):
    """Un relief de bosses vu sous des lampes connues. Le rouge le voit atténué de `gain_rouge`."""
    h = np.random.default_rng(graine)
    a, r = h.uniform(0, 2 * np.pi, (n, L)), h.uniform(0.1, 0.95, (n, L))
    l = np.stack([r * np.cos(a), r * np.sin(a), np.sqrt(1 - r**2)], -1)
    p = torch.as_tensor(h.normal(size=(n, 2, C, C))).float()
    p = flou(p, torch.ones(n, C, C, dtype=torch.bool), 1.5)[0].numpy()
    p *= 0.15 / p.std()
    I = np.zeros((n, L, 3, C, C))
    v = np.tile([0.0, 0.0, 1.0], (n, 1))
    H = l + v[:, None]
    H /= np.linalg.norm(H, axis=-1, keepdims=True)
    for c, q in enumerate((gain_rouge, 1.0, 1.0)):
        N = np.concatenate([-q * p, np.ones((n, 1, C, C))], 1)
        N /= np.linalg.norm(N, axis=1, keepdims=True)
        I[:, :, c] = albedo[c] * np.einsum("nla,nayx->nlyx", l, N).clip(0) + reflet * np.einsum("nla,nayx->nlyx", H, N).clip(0) ** 200
    I += bruit * h.normal(size=I.shape)
    f = lambda x: torch.as_tensor(x).float()
    return cumuls(f(I), torch.ones(n, L, C, C, dtype=torch.bool), torch.ones(n, C, C, dtype=torch.bool), f(l), f(v), mm).numpy()


def test_le_gain_se_retrouve_malgre_le_bruit_et_le_reflet():
    for vrai in (0.8, 1.0):
        for reflet in (0.0, 1.0):
            G = gains(scene(vrai, bruit=0.02, reflet=reflet), np.zeros(12, int))[0]
            assert abs(np.exp(G[0]) - vrai) < 0.04, (vrai, reflet, np.exp(G[0]))


def test_deux_matieres_se_separent_et_une_teinte_differente_fait_taire():
    a, b, c = (gains(scene(q, graine=s, bruit=0.02), np.zeros(12, int))[0] for q, s in ((0.8, 1), (1.0, 2), (1.0, 3)))
    assert ecart(a, b) > 3 and ecart(b, c) < 2
    jaune = gains(scene(1.0, graine=4, albedo=(0.7, 0.7, 0.2)), np.zeros(12, int))[0]
    assert ecart(b, jaune) is None


def test_une_surface_lisse_se_tait():
    T = scene(1.0, bruit=0.0)
    T[:, :3] = 1e-9
    assert gains(T, np.zeros(12, int)) == {}

import numpy as np
import torch

from labo.miroir import cote, par_piece, regler, reponse


def scene(albedo, force, rugo=6.0, n=200, L=30, bruit=0.002, graine=0, penche=0.15):
    """Une surface plane, normale un peu fausse, sous un dôme : diffus d'albédo donné et reflet de force donnée autour du miroir."""
    h = np.random.default_rng(graine)
    a, r = h.uniform(0, 2 * np.pi, (n, L)), h.uniform(0.05, 0.85, (n, L))
    l = np.stack([r * np.cos(a), r * np.sin(a), np.sqrt(1 - r**2)], -1)
    b, s = h.uniform(0, 2 * np.pi, n), h.uniform(0, 0.4, n)
    v = np.stack([s * np.cos(b), s * np.sin(b), np.sqrt(1 - s**2)], -1)
    vraie = np.stack([h.normal(0, penche / 3, n), h.normal(0, penche / 3, n), np.ones(n)], -1)
    vraie /= np.linalg.norm(vraie, axis=1, keepdims=True)
    H = l + v[:, None]
    H /= np.linalg.norm(H, axis=-1, keepdims=True)
    angle = np.degrees(np.arccos(np.clip((H * vraie[:, None]).sum(-1), -1, 1)))
    y = albedo * (l * vraie[:, None]).sum(-1).clip(0) + force * np.exp(-(angle**2) / (2 * rugo**2)) + bruit * h.normal(size=(n, L))
    f = lambda x: torch.as_tensor(x).double()
    A, s = reponse(f(y), torch.ones(n, L, dtype=torch.bool), f(l), f(v))
    return A[s > 0].numpy(), float((s > 0).double().mean())


def test_la_teinture_ne_change_rien_et_le_reflet_se_lit():
    rouge, part = scene(0.30, 0.2)
    noir, _ = scene(0.04, 0.2, graine=0)
    mat, _ = scene(0.04, 0.0, graine=0)
    assert part > 0.4
    assert abs(np.median(rouge) - np.median(noir)) < 0.01 and np.median(noir) > 0.1 and abs(np.median(mat)) < 0.01


def test_une_piece_sans_miroir_se_tait():
    T = np.array([[0, 0, 0.2, 0.5, 0.1]] * 6 + [[1, 0, 0.2, 0.0, 0.1]] * 6)
    assert set(par_piece(T)) == {0}


def test_l_avis_reunit_un_peu_et_separe_beaucoup():
    h, V = np.random.default_rng(0), {}
    for o in range(6):
        V[f"o{o}"] = {k: [k % 4, [0.2, 1.0, 2.2, 3.5][k % 4] + h.normal(0, 0.15), 0.1] for k in range(40)}
    b = regler(V)
    c = cote([0.0, 1.0, 2.5], [0.1, 0.1, 0.1], b)
    assert 0 < c[0] <= 2 and c[1] < 0 and c[2] <= c[1] and c.min() >= -4

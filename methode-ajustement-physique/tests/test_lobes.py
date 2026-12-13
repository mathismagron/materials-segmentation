import numpy as np

from matseg import lobes
from matseg.mesures import normer


def scene_jouet(alpha, amplitude, albedo, n_poses=40, graine=0):
    """Un point de normale z, vu de 40 poses sous 30 LED, diffus libre par pose plus un lobe GGX connu."""
    rng = np.random.default_rng(graine)
    n = np.array([[0.0, 0.0, 1.0]])
    v = normer(rng.normal([0, 0, 3], 1, (n_poses, 3)))
    l = normer(rng.normal([0, 0, 2], 1, (n_poses, 30, 3)))
    miroir = 2 * (v @ n[0])[:, None] * n - v
    l[:, :10] = normer(miroir[:, None] + rng.normal(0, 0.05, (n_poses, 10, 3)))
    nl = l @ n[0]
    nv = np.broadcast_to((v @ n[0])[:, None], nl.shape)
    lv = (l * v[:, None]).sum(-1)
    vh = np.sqrt((1 + lv) / 2)
    nh = (nl + nv) / (2 * vh)
    q = albedo[None, None] * (1 + 0.1 * rng.random((n_poses, 1, 1))) + amplitude * lobes.lobe(nl, nv, nh, vh, alpha)[..., None]
    m = q * np.clip(nl, 0.01, None)[..., None] / np.pi
    return {"point": np.zeros(n_poses, int), "pose": np.arange(n_poses), "m": m.astype(np.float32), "l": l.astype(np.float32),
            "v": v, "lv": lv.astype(np.float32), "drapeaux": np.where(nl > 0.1, 0, 1).astype(np.uint8), "p": np.zeros((1, 3)), "n": n}


def test_lobe_retrouve_sans_dependre_de_l_albedo():
    for albedo in (np.array([0.1, 0.1, 0.1]), np.array([0.8, 0.3, 0.1])):
        S = lobes.statistiques(scene_jouet(0.1, np.array([0.04, 0.04, 0.04]), albedo))
        j, A, explique = lobes.meilleur_lobe(S)
        assert abs(np.log(lobes.ALPHAS[j[0]] / 0.1)) < np.log(1.3)
        assert np.allclose(A[0], 0.04, rtol=0.3)
        assert explique[0] > 0.9


def test_cout_du_meilleur_lobe():
    S = lobes.statistiques(scene_jouet(0.2, np.array([0.5, 0.3, 0.1]), np.array([0.0, 0.0, 0.0])))
    j, A, _ = lobes.meilleur_lobe(S)
    attendu = S["qq"].sum(1) - (S["qs"][:, j[0]] ** 2 / S["ss"][:, j[0], None]).sum(1)
    assert np.allclose(lobes.cout(S, j[0], A), attendu, rtol=1e-6, atol=1e-12)

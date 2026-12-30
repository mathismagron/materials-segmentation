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


def vues_plates(h, z_de, vues=8, points=300):
    """Des points sur un plan, vus sous des angles choisis par `z_de(k)` -> (cosinus, description)."""
    import numpy as np
    import torch

    P = np.c_[h.uniform(0, 100, (points, 2)), np.zeros(points)].astype(np.float32)
    N, V = np.tile(np.float32([0, 0, 1]), (points, 1)), []
    for k in range(vues):
        c, z = z_de(k, P)
        V.append({"cellules": {"P": P, "N": N, "cos": c.astype(np.float32)}, "Z": torch.from_numpy(z.astype(np.float32))})
    return P, N, V


def test_a_angle_egal_ne_confond_pas_l_angle_et_la_matiere():
    """Une même matière vue de face ici et de biais là : sa description dérive avec l'angle. Comparée sous le même angle, elle redevient la même, et une autre matière reste une autre."""
    import numpy as np
    import torch

    from labo.reel.moyenner import a_angle_egal, sans_bruit_des_vues

    h = np.random.default_rng(0)

    def z_de(k, P):  # la gauche se voit surtout de face, le milieu surtout de biais
        c = np.clip(np.where(P[:, 0] < 33, 0.95 - 0.05 * k, 0.45 + 0.05 * k), 0.3, 1)
        return c, np.stack([8 * c + 6 * (P[:, 0] > 66), h.normal(0, 0.1, len(P))], 1)

    P, N, V = vues_plates(h, z_de)
    S, M = a_angle_egal(V, P, N, "Z", 2.0), sans_bruit_des_vues(V, P, N, "Z", 2.0)
    g, d = P[:, 0] < 33, P[:, 0] > 66
    c = ~g & ~d
    assert S[g][:, c].median() > 1.5 > M[g][:, c].median()
    assert S[c][:, d].median() < -4 and torch.allclose(S, S.T, atol=1e-4)


def test_le_zero_ne_bouge_plus_avec_le_nombre_de_vues():
    """Une seule matière, une description bruitée. Entre deux points vus huit fois, la moyenne seule fait monter la cote. Corrigée, elle vaut celle de deux points vus une fois."""
    import numpy as np

    from labo.reel.moyenner import cote_moyenne, resumer, sans_bruit_des_vues, vus_par

    h = np.random.default_rng(1)
    vu = lambda k, P: np.where((k == 0) | (P[:, 0] > 50), 0.9, 0.1)  # la gauche ne se voit que dans la première vue
    P, N, V = vues_plates(h, lambda k, P: (vu(k, P), h.normal(0, 0.5, (len(P), 6))))
    m, n, s2 = resumer(vus_par(V, P, N, "Z"), len(P))
    g = P[:, 0] <= 50
    assert abs(s2 - 6 * 0.25) < 0.15 and n[g].max() < 1.01 and n[~g].min() > 7.5
    brute, juste = cote_moyenne(m, 5.0), sans_bruit_des_vues(V, P, N, "Z", 5.0)
    assert brute[~g][:, ~g].mean() - brute[g][:, g].mean() > 2
    assert abs(juste[~g][:, ~g].mean() - juste[g][:, g].mean()) < 0.3


def test_deux_points_jamais_vus_ne_se_ressemblent_pas():
    """Aucune vue ne les montre d'assez près : leur description vide les rendait identiques, donc surs d'être la même matière."""
    import numpy as np
    import torch

    from labo.reel.moyenner import sans_bruit_des_vues

    h = np.random.default_rng(2)
    P, N, V = vues_plates(h, lambda k, P: (np.full(len(P), 0.9), h.normal(0, 0.1, (len(P), 6))))
    Q = np.concatenate([P, P[:2] + [0, 0, 1e4]])
    N = np.concatenate([N, N[:2]])
    muet = sans_bruit_des_vues(V, Q, N, "Z", 5.0)
    assert muet[-2:].abs().max() == 0
    moyenne = torch.zeros(len(Q), 6)
    moyenne[-1] = 3.0
    S = sans_bruit_des_vues(V, Q, N, "Z", 5.0, moyenne)
    assert S[-1, -2] == -6 and S[-2, -2] > 3


def test_un_poids_par_famille():
    """Deux réseaux et une tête : les réseaux se partagent leur poids à parts égales, et la somme juge bien."""
    import torch

    from labo.reel.moyenner import par_famille

    torch.manual_seed(0)
    y = (torch.arange(2000) % 2).float()
    X = torch.stack([(2 * y - 1) * f + torch.randn(2000) for f in (2.0, 0.5, 1.0)], 1)
    r, c = par_famille([(X, y, torch.full((2000,), 1 / 2000))], [0, 1, 2], 2)
    assert r[0] == r[1] and r[2] > 0 and ((X.double() @ r - c > 0) == (y > 0)).float().mean() > 0.9

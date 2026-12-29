"""Tissus mesurés AxF : le mat parfait, le reflet, la recoloration et les jumeaux."""

import math
import random

import numpy as np
import pytest
import torch

from labo.sim2 import mesurees as B
from labo.sim2 import tissus_axf as A


def cartes(rho=(0.5, 0.4, 0.3), ks=0.0, a=(0.3, 0.3), angle=0.0, cote=8):
    c = {"rho": np.broadcast_to(np.float32(rho), (cote, cote, 3)), "ks": np.full((cote, cote, 3), ks, np.float32), "n": np.broadcast_to(np.float32([0, 0, 1]), (cote, cote, 3)),
         "a": np.broadcast_to(np.float32(a), (cote, cote, 2)), "angle": np.full((cote, cote), angle, np.float32), "f0": np.ones((cote, cote), np.float32), "pas": np.float32(0.07)}
    return {k: np.array(v) for k, v in c.items()}


def dirs(n, graine):
    g = np.random.default_rng(graine)
    a, r = g.uniform(0, 2 * math.pi, n), 0.8 * np.sqrt(g.random(n))
    return torch.tensor(np.stack([r * np.cos(a), r * np.sin(a), np.sqrt(1 - r * r)], 1), dtype=torch.float32)


def test_mat_parfait_et_gain():
    t = A.Tissu(cartes())
    f = t.rapport(torch.arange(20), dirs(20, 0), dirs(100, 1).view(20, 5, 3), [2.0, 1.0, 0.5], [0.5, 0.4, 0.3])
    assert np.allclose(f.numpy(), [2.0, 1.0, 0.5], rtol=0.01)


def test_le_reflet_conserve_l_energie_et_ne_se_teint_pas():
    t = A.Tissu(cartes(rho=(0, 0, 0), ks=0.2, a=(0.2, 0.2)))
    v = torch.tensor([[0.3, 0.0, math.sqrt(1 - 0.09)]])
    l = dirs(400_000, 2)
    l = torch.cat([l, dirs(1, 3)])
    # lumières tirées en cosinus dans un disque de rayon 0,8 : l'intégrale de f cos vaut la moyenne de pi f x 0,64
    f = t.rapport(torch.zeros(1, dtype=torch.long), v, l[None], [3.0, 3.0, 3.0], 1.0)[0]
    assert abs(float(f.mean()) * 0.64 - 0.2) < 0.02
    assert torch.allclose(f, t.rapport(torch.zeros(1, dtype=torch.long), v, l[None], 1.0, 1.0)[0])


def test_anisotropie_suit_l_angle():
    v = torch.tensor([[0.0, 0.0, 1.0]])
    l = torch.tensor([[[0.5, 0, math.sqrt(0.75)], [0, 0.5, math.sqrt(0.75)]]])
    droit = A.Tissu(cartes(rho=(0, 0, 0), ks=1.0, a=(0.5, 0.1))).rapport(torch.zeros(1, dtype=torch.long), v, l)[0, :, 0]
    tourne = A.Tissu(cartes(rho=(0, 0, 0), ks=1.0, a=(0.5, 0.1), angle=math.pi / 2)).rapport(torch.zeros(1, dtype=torch.long), v, l)[0, :, 0]
    assert droit[0] > 10 * droit[1] and torch.allclose(droit.flip(0), tourne, rtol=1e-2, atol=1e-4)


def test_texels_d_une_plaque_rectangulaire():
    c = cartes()
    c = {k: (v[:4] if v.ndim > 1 else v) for k, v in c.items()}  # 4 lignes, 8 colonnes
    t = A.Tissu(c)
    tx, m = B.texels(t, torch.tensor([[0.0, 0.0], [0.07 * 7.5, 0.07 * 3.5], [0.07 * 8.5, 0.0]]))
    assert tx.tolist() == [3 * 8, 7, 3 * 8 + 7] and m[2].tolist() == [-1.0, 1.0]


def test_jamais_deux_jumeaux():
    table = {"a": {"proches": ["b"]}, "b": {"proches": ["a"]}, "c": {}, "d": {}}
    for g in range(50):
        pris = B.sans_jumeaux(random.Random(g), sorted(table), 3, table)
        assert len(pris) == 3 and not {"a", "b"} <= set(pris)


def test_controle_selon_la_liste():
    table = {"axf0001": {"famille": "tissu", "controle": True}, "axf0002": {"famille": "tissu", "controle": False}, "fabric01": {"famille": "tissu"}}
    assert B.disponibles(table, False) == {"tissu": ["axf0002", "fabric01"]} and B.disponibles(table, True) == {"tissu": ["axf0001"]}


def test_les_deux_moities_se_completent():
    table = {f"axf{i:04d}": {"famille": "tissu", "controle": i > 90} for i in range(100)} | {"leather01": {"famille": "cuir"}}
    a, b = B.moitie(table, "A"), B.moitie(table, "B")
    assert set(a) | set(b) == set(table) == set(B.moitie(table, "")) and 30 < len(a) < 75
    e = B.moitie(table, "epais")
    assert set(e) < set(table) and all(k in e for k in table if not k.startswith("axf"))
    assert set(a) & set(b) == {"leather01", *(k for k, x in table.items() if x.get("controle"))}


def test_cadre_sans_bord_et_plaque_aplanie():
    c = cartes(cote=480)
    h = np.random.default_rng(0)
    c["n"][..., :2] += 0.1 * h.normal(size=(480, 480, 2)).astype(np.float32) + 0.1  # un grain, et une pente
    c["a"] = c["a"] * np.exp(0.1 * h.normal(size=c["a"].shape)).astype(np.float32)
    c["ks"] = c["ks"] + 0.1
    c["ks"][:48] = 3.0  # un autre tissu, sur une bande
    (a, b, l, r), hetero = A.cadrer(c)
    assert a >= 48 and b == 480 and (l, r) == (0, 480) and hetero < A.HETEROGENE
    n = A.aplanir(c["n"], 0.07).astype(np.float32)
    assert abs(n[..., 0].mean()) < 0.01 < c["n"][..., 0].mean() and n[..., 0].std() > 0.07


def test_loi_souples():
    from labo.sim2 import matieres as M
    from labo.sim2.banque import RACINE

    if not (RACINE / "banque/fiches.json").exists():
        pytest.skip("banque de textures absente")

    table = {f"axf{i:04d}": {"famille": "tissu", "controle": False, "albedo": [1, 1, 1], "couleur": [0.4, 0.3, 0.2]} for i in range(40)}
    piece = np.repeat(np.arange(12), 50)
    vus = []
    for g in range(12):
        mats, mat = B.substituer(g, "souples", [None] * 3, np.zeros(600, int), table, False, 0.4, piece)
        assert len(mats) == mat.max() + 1 >= 2 and all(len(np.unique(mat[piece == p])) == 1 for p in range(12))
        assert any("mesuree" in x for x in mats) and not M.verifier_scene(mats, 0.4, lambda a, b, p: M.distinctes(a, b, p, couleur_nette=True))
        une, autre = B.couleurs_souples(g, len(mats))
        assert une.shape == autre.shape == (len(mats), 3) and une.min() >= 0.02 and une.max() <= 0.92
        vus.append(any("mesuree" not in x for x in mats))
    assert np.mean(vus) > 0.6

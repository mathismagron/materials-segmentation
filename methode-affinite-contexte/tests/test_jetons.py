"""Jetons de lampes (E232) et second appareil (E231), sans GPU ni données."""

import math
import random

import numpy as np
import torch

from affinite_contexte.descripteurs import N_CANAUX, Lot, normer
from affinite_contexte.modele import N_ENTREE, Rasters
from labo.jetons import C, K, Ensemble, garder, jetons, permuter, proches, reduire_jetons


def un_lot(L=20, V=3, n=8, lampes=None):
    H = W = n
    g = torch.Generator().manual_seed(0)
    y, x = torch.meshgrid(torch.arange(n), torch.arange(n), indexing="ij")
    P = torch.stack([x.flatten() - n / 2, y.flatten() - n / 2, torch.zeros(n * n)], 1).float()
    N = torch.tensor([0.0, 0, 1]).expand(n * n, 3).clone()
    C_ = torch.tensor([[0, 0, 600.0], [300, 0, 500], [0, 300, 500]])[:V]
    if lampes is None:
        lampes = 600 * normer(torch.randn(L, 3, generator=g))
        lampes[:, 2] = lampes[:, 2].abs() + 20
    Lp = lampes[None].expand(V, -1, -1).clone()
    La = -normer(Lp)
    L = Lp.shape[1]
    I0 = torch.full((L,), 600.0**2)
    l = normer(Lp[0] - P[:, None])
    e = 600.0**2 / (Lp[0] - P[:, None]).norm(dim=-1) ** 2
    Y = (0.2 * (l * N[:, None]).sum(-1).clamp_min(0) * e)[..., None].expand(-1, -1, 3).clone()
    i = torch.arange(n * n)
    return Lot(H=H, W=W, q=1, pas=0.3, px=i, cellule=i, grille=i, rep=i, P=P, Ng=N, Y=Y, ok=l[..., 2] > 0.02, Ya=Y[:, None].expand(-1, V - 1, -1, -1).clone(), oka=(l[..., 2] > 0.02)[:, None].expand(-1, V - 1, -1).clone(),
               C=C_, Lp=Lp, La=La, mu=torch.zeros(L), I0=I0, axes=torch.eye(3), cases=torch.zeros(1, dtype=torch.long), recu=torch.zeros(1, V, L), ferme=torch.zeros(1), touchees=torch.full((1, 4), -1))


def test_proches_garde_un_plancher():
    lot = un_lot()
    g = garder(lot, 30, 6)
    assert g.shape == (3, 20) and bool((g.sum(1) >= 6).all())
    p = proches(lot, 30, 6)
    assert bool((p.ok <= lot.ok).all()) and p.ok.sum() < lot.ok.sum()
    assert proches(lot, 180) is lot


def test_jetons_mat_sans_exces():
    lot = un_lot()
    t = jetons(lot, lot.Ng, torch.zeros(64, 3, 20, 3))
    v = t.view(C, K, 64).float() / 32
    la = v[-1] > 0
    assert la.any(0).all()
    assert v[0][la].abs().max() < 0.12  # une surface mate : la mesure vaut la base partout
    assert v[1][la].abs().max() < 0.3
    assert v[2][la].abs().max() == 0


def test_reduire_et_permuter():
    t = torch.zeros(C * K, 4, 4, dtype=torch.int8)
    b = t.view(C, K, 4, 4)
    b[-1, :, 0, 0] = 1  # une seule cellule du bloc a des jetons : elle les donne tous
    b[2, :, 0, 0] = 32
    r = reduire_jetons(t, 2, 2, 2).view(C, K, 2, 2)
    assert int(r[-1, :, 0, 0].sum()) == K and int(r[-1, :, 1, 1].sum()) == 0 and int(r[2, 0, 0, 0]) == 32
    p = permuter(t, (1, 0, 2)).view(C, K, 4, 4)
    assert int(p[2, 0, 0, 0]) == -32 and int(p[3, 0, 0, 0]) == -32
    assert torch.equal(permuter(t, (0, 1, 2)), t)


def test_ensemble_sans_ordre_et_muet_au_depart():
    torch.manual_seed(0)
    f = Ensemble(16)
    t = torch.randint(-60, 60, (5, C, K), dtype=torch.int8)
    t[:, -1] = (torch.rand(5, K) < 0.7).to(torch.int8)
    assert float(f(t.flatten(1)).abs().max()) == 0
    torch.nn.init.normal_(f.fin[-1].weight)
    ordre = torch.randperm(K)
    assert torch.allclose(f(t.flatten(1)), f(t[:, :, ordre].flatten(1)), atol=1e-4)
    vide = t.clone()
    vide[:, -1] = 0
    assert float(f(vide.flatten(1)).abs().max()) == 0


def test_reseau_a_cadres_avec_jetons():
    from labo.multi import Cadre, ReseauCadres, decouper, reduire_cadre, tourner_cadre

    torch.manual_seed(0)
    H = 16
    m = torch.ones(H, H)
    r = Rasters(torch.randn(N_ENTREE, H, H), torch.randn(6, H, H), m, m, 1)
    jet = torch.randint(-60, 60, (C * K, H, H), dtype=torch.int8)
    jet.view(C, K, H, H)[-1] = 1
    c = Cadre(r, torch.randn(7, H, H), torch.zeros(H, H, dtype=torch.long), None, None, None, jet)
    a = ReseauCadres(16, 16, 48, 1, 2, 8, 8, globales=1, teinte=True).eval()
    b = ReseauCadres(16, 16, 48, 1, 2, 8, 8, globales=1, teinte=True, jetons=32).eval()
    b.load_state_dict(a.state_dict(), strict=False)
    assert torch.allclose(a([c])[0], b([c])[0], atol=1e-5)  # partis de zéro, les jetons ne changent rien
    b.train()
    b.sobre = True
    z = b([tourner_cadre(c, 5, (1, 0, 2), True), reduire_cadre(c, 2)], [0, 0])[0]
    z.square().sum().backward()
    assert b.ensemble.fin[-1].weight.grad is not None
    assert decouper(c, 0, 0, 8, 8).jet.shape == (C * K, 8, 8)


def test_rearmer():
    from labo.sim2.appareils import GENRES, rearmer

    C_ = [[0.0, 0.0, 700.0], [300.0, 0.0, 600.0]]
    desc = {"C": C_, "R": np.stack([np.eye(3)] * 2).tolist(), "cote": 600, "pas": 0.3, "focale": 1500.0, "support": {"z": -50, "rayon": 300, "albedo": 0.2}, "I0": [1.0] * 30}
    loin = []
    for n in range(60):
        d = rearmer(desc, n)
        L = len(d["I0"])
        assert L == len(d["led_pos"]) == len(d["mu"]) == len(d["prise"]["gain"]) and d["appareil"] in GENRES
        assert d["C"] is desc["C"] and abs(d["focale"] * d["pas"] - 450) < 1e-6
        if d["lampes_fixes"]:
            p = np.array(d["led_pos"])
            loin.append(np.degrees(np.arccos(p[:, 2] / np.linalg.norm(p, axis=1))))
            if d["support"]:
                assert p[:, 2].min() > 0
        assert rearmer(desc, n)["led_pos"] == d["led_pos"]
    assert np.concatenate(loin).max() > 120
    assert desc["I0"] == [1.0] * 30


def test_coller_deux_vrais_objets():
    from labo.multi import Cadre
    from labo.reels_lampes import coller

    H = 40
    torch.manual_seed(0)

    def cadre(v):
        m = torch.ones(H, H)
        return Cadre(Rasters(torch.randn(N_ENTREE, H, H) + v, torch.full((6, 2 * H, 2 * H), v), m, torch.ones(2 * H, 2 * H), 2), torch.full((7, H, H), v), torch.zeros(H, H, dtype=torch.long), None,
                     torch.full((44, H, H), v), torch.full((35, H, H), v), torch.full((C * K, H, H), int(v), dtype=torch.int8))

    g = torch.Generator().manual_seed(1)
    c = next(x for s in range(20) if (x := coller(cadre(1.0), cadre(2.0), random.Random(s), g)) is not None)
    ou = c.e == 1
    assert 300 <= int(ou.sum()) <= H * H - 300
    for x in (c.geo[0], c.plus[0], c.face[0], c.jet[0].float()):
        assert torch.equal(x, torch.where(ou, 2.0, 1.0))
    assert torch.equal(c.r.relief[0], torch.where(ou.repeat_interleave(2, 0).repeat_interleave(2, 1), 2.0, 1.0))


def test_objets_fermes_refuses():
    import pytest

    from labo.montages_reels import permis

    for o in ("obj_06_chicken", "obj_20_greenhead", "obj_08_sculpture2"):
        with pytest.raises(ValueError):
            permis([o])


def test_bloc_entier_et_controle_sans_soi_meme():
    from labo.controle_appareils import juger

    for f in (2, 3, 5, 7):  # toutes les cellules du bloc servent, ou autant que de jetons
        t = torch.zeros(C * K, f, f, dtype=torch.int8)
        b = t.view(C, K, f, f)
        b[-1], b[0] = 1, torch.arange(f * f).view(f, f)
        assert len(reduire_jetons(t, f, 1, 1).view(C, K)[0].unique()) == min(K, f * f)
    e = torch.arange(200) % 2
    assert juger(torch.zeros(200, 4), 1.0, e, torch.Generator().manual_seed(0))["aire"] == 0.5


def test_cavite_sans_les_lampes_ecartees():
    from dataclasses import replace as rep

    from affinite_contexte.descripteurs import descripteurs

    lot = un_lot()
    p = proches(lot, 40, 6)
    double = rep(lot, Y=torch.where(p.gardees[0][None, :, None], lot.Y, 3 * lot.Y), Ya=torch.where(p.gardees[1:][None, :, :, None], lot.Ya, 3 * lot.Ya))
    a, b = (descripteurs(proches(x, 40, 6))[0] for x in (lot, double))
    assert torch.allclose(a, b, atol=1e-5) and a.shape[1] == N_CANAUX


def test_rapprocher_les_matieres():
    from labo.apprendre import rapprocher
    from labo.multi import Cadre

    H = 24
    e = torch.zeros(H, H, dtype=torch.long)
    e[:, H // 2:], e[0] = 1, -1
    f = torch.zeros(35, H, H)
    f[:32] = torch.where(e == 1, 2.0, 0.0) + 0.1 * torch.randn(32, H, H)
    f[-1] = 1
    c = Cadre(Rasters(torch.zeros(N_ENTREE, H, H), torch.zeros(6, H, H), torch.ones(H, H), torch.ones(H, H), 1), torch.zeros(7, H, H), e, None, None, f)

    class Fixe:
        def uniform(self, a, b):
            return b if a == 0 else 0.0  # la force la plus grande, échelle un

    d = rapprocher([c], Fixe(), 0.5)[0]
    ecart = lambda x: float((x.face[:32, 1:, H // 2:].mean((1, 2)) - x.face[:32, 1:, : H // 2].mean((1, 2))).mean())
    assert abs(ecart(d) / ecart(c) - 0.5) < 0.01  # deux fois plus proches
    assert torch.allclose(d.face[:32, 1:, : H // 2].std(), c.face[:32, 1:, : H // 2].std(), atol=1e-3)  # même bruit dedans
    assert torch.equal(d.face[:, 0], c.face[:, 0]) and float(d.face[-1].min()) == 1

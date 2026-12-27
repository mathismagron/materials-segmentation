"""La recoloration liée à la matière ne touche que la couleur, et la couleur sépare alors les matières."""

import random

import torch

from affinite_contexte.descripteurs import N_CANAUX
from affinite_contexte.modele import N_ENTREE, Rasters
from labo.apprendre import I_MINI, I_MOY, lier_couleur
from labo.multi import Cadre


def _cadre(g):
    h = 24
    x = torch.randn(N_ENTREE, h, h, generator=g)
    x[I_MINI] = x[I_MOY] - 0.2
    m = torch.ones(h, h)
    m[:2] = 0
    e = (torch.arange(h) // 8).expand(h, h).clone()
    e[m == 0] = -1
    return Cadre(Rasters(x * m, torch.zeros(6, h, h), m, m, 1), torch.zeros(7, h, h), e)


def test_seule_la_couleur_change():
    g = torch.Generator().manual_seed(0)
    autres = [i for i in range(N_CANAUX) if i not in (I_MOY, I_MINI)]
    nets = 0
    for n in range(40):
        cs = [_cadre(g), _cadre(g)]
        neufs = lier_couleur(cs, {2}, random.Random(n))
        for c, d in zip(cs, neufs):
            assert torch.equal(c.r.x[autres], d.r.x[autres]) and torch.equal(c.e, d.e)
            assert float(d.r.x[:, d.r.masque == 0].abs().max()) == 0
            assert torch.allclose(c.r.x[I_MOY, c.e == 2], d.r.x[I_MOY, d.e == 2])  # un métal garde sa base
        t = [torch.cat([d.r.x[N_CANAUX:, d.e == k] for d in neufs], 1) for k in (0, 1)]
        entre = float((t[0].mean(1) - t[1].mean(1)).norm())
        dedans = float((t[0].std(1).norm() + t[1].std(1).norm()) / 2)
        nets += entre > dedans
    assert 12 < nets < 38  # la couleur suit souvent la matière, pas toujours

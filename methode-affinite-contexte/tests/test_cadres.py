import torch

from affinite_contexte.descripteurs import N_CANAUX
from affinite_contexte.modele import Rasters
from labo.multi import Cadre, reduire_cadre, tourner_cadre


def cadre(h=24, l=20):
    g = torch.Generator().manual_seed(0)
    m = torch.ones(h, l)
    e = (torch.arange(l) >= 9).long().expand(h, l).clone()
    p = torch.randn(13, h, l, generator=g) * 0.01 + e
    p[:, 0, 0] = torch.nan
    r = Rasters(torch.randn(N_CANAUX + 3, h, l, generator=g), torch.randn(6, h, l, generator=g), m, m.clone(), 1)
    return Cadre(r, torch.randn(7, h, l, generator=g), e, p)


def test_reflectance_suit_l_etiquette_de_son_bloc():
    c = reduire_cadre(cadre(), 4)
    assert c.p.shape == (13, *c.e.shape) and not c.p[:, c.e >= 0].isnan().any()
    assert (c.p[0] - c.e)[c.e >= 0].abs().max() < 0.05  # le bloc à cheval ne mélange pas les deux matières


def test_symetrie_et_couleurs():
    c = cadre()
    d = tourner_cadre(c, 5, (1, 2, 0), teinte=True)
    assert torch.equal(d.p[0].nan_to_num(9), c.p[0].flip(-1).T.nan_to_num(9))
    assert torch.equal(d.p[8].nan_to_num(9), c.p[9].flip(-1).T.nan_to_num(9)) and torch.equal(d.e, c.e.flip(-1).T)

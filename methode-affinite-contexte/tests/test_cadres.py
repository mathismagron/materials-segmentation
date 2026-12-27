import torch

from affinite_contexte.descripteurs import N_CANAUX
from affinite_contexte.modele import N_ENTREE, Rasters
from labo.multi import Cadre, ReseauCadres, paquets, reduire_cadre, remplir, tourner_cadre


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


def _quelconque(h, l, q, graine):
    """Un cadre de `h` x `l` cellules, avec un objet qui touche ses bords."""
    g = torch.Generator().manual_seed(graine)
    m = (torch.rand(h // 4, l // 4, generator=g) > 0.2).float().repeat_interleave(4, 0).repeat_interleave(4, 1)
    mp = m.repeat_interleave(q, 0).repeat_interleave(q, 1)
    r = Rasters(torch.randn(N_ENTREE, h, l, generator=g) * m, torch.randn(6, h * q, l * q, generator=g) * mp, m, mp, q)
    return Cadre(r, torch.randn(7, h, l, generator=g) * m, torch.where(m > 0, 1, -1))


def test_les_paquets_ne_changent_pas_la_lecture():
    """Calculer chaque cadre près de sa taille donne la même chose que tout remplir à la taille du plus grand."""
    torch.manual_seed(0)
    net = ReseauCadres(c1=16, c2=24, d=48, couches=3, tetes=4, dim_z=8, c_relief=8, globales=2).eval()
    for c in net.globales:
        torch.nn.init.constant_(c.e1, 0.1), torch.nn.init.constant_(c.e2, 0.1)
    cadres = [_quelconque(64, 64, 2, 1), _quelconque(24, 40, 2, 2), _quelconque(48, 32, 2, 3), _quelconque(16, 16, 2, 4), _quelconque(64, 56, 2, 5)]
    scene = [0, 0, 1, 2, 2]
    plan = paquets([c.r.masque.shape for c in cadres], lambda s: s[0] * s[1], 3)
    assert len(plan) == 3 and sorted(i for idx, _ in plan for i in idx) == list(range(5))
    with torch.no_grad():
        net.paquets = 1
        z1, j1, garde, *_ = net(cadres, scene)
        net.paquets = 3
        z3, j3, *_ = net(cadres, scene)
    m = torch.stack([remplir(c, 64, 64).r.masque for c in cadres]) > 0
    assert torch.allclose(z1.permute(0, 2, 3, 1)[m], z3.permute(0, 2, 3, 1)[m], atol=1e-4)
    assert torch.allclose(j1[garde], j3[garde], atol=1e-4)

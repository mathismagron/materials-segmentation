"""E124 : la greffe de rang bas."""

import types

import torch
from torch import nn

from labo.greffe import greffer, regreffer


class _Bloc(nn.Module):
    def __init__(self):
        super().__init__()
        self.mlp = nn.Sequential(nn.Linear(6, 12), nn.GELU(), nn.Linear(12, 6))

    def forward(self, x, force=1.0):
        return x + force * self.mlp(x)


class _Corps(nn.Module):
    def __init__(self):
        super().__init__()
        self.layer = nn.ModuleList(_Bloc() for _ in range(3))

    def forward(self, x):
        for b in self.layer:
            x = b(x, force=0.5)
        return x


def test_la_greffe_part_de_zero_apprend_et_se_repose():
    torch.manual_seed(0)
    corps = _Corps()
    neuf = _Corps()
    neuf.load_state_dict(corps.state_dict())
    x, cible = torch.randn(5, 6), torch.randn(5, 6)
    avant = corps(x).detach()
    libres = greffer(types.SimpleNamespace(m=corps), 2, 4)
    assert torch.equal(corps(x), avant) and len(libres) == 8 and all(k[0] in "12" for k in libres)
    assert {id(p) for p in corps.parameters() if p.requires_grad} == {id(p) for p in libres.values()}
    opt = torch.optim.Adam(libres.values(), 1e-2)
    for _ in range(30):
        l = (corps(x) - cible).square().mean()
        opt.zero_grad(), l.backward(), opt.step()
    assert l < 0.9 * (avant - cible).square().mean()
    with torch.no_grad():
        apres = corps(x)
    regreffer(types.SimpleNamespace(m=neuf), {"blocs": 2, "rang": 4, "poids": {k: v.detach() for k, v in libres.items()}})
    assert torch.allclose(neuf(x), apres, atol=1e-6)

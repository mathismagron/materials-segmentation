"""Mesures en plus : formes, bornes, couleurs, et le branchement à part du réseau."""

import math
import random

import pytest
import torch

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.descripteurs import descripteurs
from affinite_contexte.modele import N_ENTREE, Rasters
from labo.apprendre import melanger_scene
from labo.mesures2 import K, NOMS, RETENUES, TEINTE_PLUS, _log_teinte, depuis_fichier, mesures2
from labo.multi import Cadre, ReseauCadres, decouper, depuis, reduire_cadre, remplir, tourner_cadre
from test_descripteurs import _sphere


def _cadre(H=40, L=48, q=2, avec=True, graine=0):
    g = torch.Generator().manual_seed(graine)
    m = torch.zeros(H, L)
    m[4:36, 6:42] = 1
    mp = m.repeat_interleave(q, 0).repeat_interleave(q, 1)
    r = Rasters(torch.randn(N_ENTREE, H, L, generator=g) * m, torch.randn(6, H * q, L * q, generator=g) * mp, m, mp, q)
    geo = torch.randn(7, H, L, generator=g) * m
    e = torch.where(m > 0, (torch.arange(L) > 20).long().expand(H, L), -1)
    plus = None
    if avec:
        plus = torch.cat([torch.randn(K, H, L, generator=g), torch.rand(K, H, L, generator=g)]) * m
    return Cadre(r, geo, e, None, plus)


def test_bornes_et_confiances():
    for alpha in (0.05, 0.4):
        x = mesures2(_sphere(alpha, n=64))
        v, k = x[:, :K], x[:, K:]
        assert x.shape[1] == 2 * K and bool(torch.isfinite(x).all())
        assert float(k.min()) >= 0 and float(k.max()) <= 1 and float(v.abs().max()) <= 4
        assert bool((v[k == 0] == 0).all())  # rien vu : valeur nulle


def test_le_blanc_ne_change_pas_la_teinte_centree():
    """Un facteur sur les trois couleurs de toute la scène : la teinte du reflet moins sa médiane ne bouge pas."""
    lot = _sphere(0.1, albedo=0.3, n=64)
    p = lot.Y.new_tensor(echelle_rvb())
    faute = torch.tensor([1.15, 1.0, 0.87])
    a, b = mesures2(lot), mesures2(Lot_(lot, faute))
    k = a[:, K + TEINTE_PLUS[0]] > 0.5
    assert int(k.sum()) > 100
    for j in TEINTE_PLUS:
        assert float((a[k, j] - b[k, j]).abs().median()) < 0.03


def Lot_(lot, faute):
    from dataclasses import replace

    return replace(lot, Y=lot.Y * faute)


def test_la_couleur_du_reflet_se_voit():
    t = _log_teinte(torch.tensor([[1.0, 0.6, 0.3]]))
    assert float(t.norm()) > 0.5 and float(_log_teinte(torch.tensor([[1.0, 1.0, 1.0]]) * torch.as_tensor(echelle_rvb())).norm()) < 1.0


def test_permutation_et_symetries():
    c = _cadre()
    perm = (2, 0, 1)
    d = tourner_cadre(c, 0, perm, teinte=True)
    for j, i in enumerate(perm):
        assert torch.equal(d.plus[TEINTE_PLUS[j]], c.plus[TEINTE_PLUS[i]])
        assert torch.equal(d.plus[K + TEINTE_PLUS[j]], c.plus[K + TEINTE_PLUS[i]])
    autres = [j for j in range(2 * K) if j % K not in TEINTE_PLUS]
    assert torch.equal(d.plus[autres], c.plus[autres])
    assert torch.equal(tourner_cadre(c, 0, perm, teinte=False).plus, c.plus)
    for k in range(8):
        d = tourner_cadre(c, k, (0, 1, 2))
        x = c.plus
        x = x.flip(-1) if k & 1 else x
        x = x.flip(-2) if k & 2 else x
        x = x.transpose(-1, -2) if k & 4 else x
        assert torch.equal(d.plus, x)
    s = melanger_scene([c], random.Random(0), "cpu", torch.Generator().manual_seed(0), teinte=False, blanc=0.3)[0]
    assert torch.equal(s.plus.sum((1, 2)).sort().values, c.plus.sum((1, 2)).sort().values)


def test_blocs_et_tuiles():
    c = _cadre()
    c.plus[K + 1, 4:36, 6:24] = 0
    c.plus[1, 4:36, 6:24] = 0
    d = reduire_cadre(c, 2)
    assert d.plus.shape == (2 * K, *d.r.masque.shape)
    k = d.plus[K + 1]
    assert bool((d.plus[1][k == 0] == 0).all())
    # La valeur d'un bloc est la moyenne pondérée par la confiance
    y, x = 6, 16
    bloc_v, bloc_k = c.plus[1, 2 * y:2 * y + 2, 2 * x:2 * x + 2], c.plus[K + 1, 2 * y:2 * y + 2, 2 * x:2 * x + 2]
    assert float(d.plus[1, y, x]) == pytest.approx(float((bloc_v * bloc_k).sum() / bloc_k.sum().clamp_min(1e-6)), abs=1e-5)
    t = decouper(c, 4, 8, 24, 24)
    assert torch.equal(t.plus, c.plus[:, 4:28, 8:32])
    assert remplir(c, 48, 56).plus.shape == (2 * K, 48, 56)
    assert remplir(_cadre(avec=False), 48, 56).plus is None


def _sortie(res, cadres):
    with torch.no_grad():
        return res.eval()(cadres, [0] * len(cadres))[0]


def test_ancien_reseau_inchange():
    torch.manual_seed(0)
    petit = dict(c1=16, c2=24, d=48, couches=2, tetes=4, dim_z=8, c_relief=8, globales=1)
    ancien = ReseauCadres(**petit)
    with torch.no_grad():
        for p in ancien.parameters():
            p.add_(torch.randn_like(p) * 0.05)
    neuf = ReseauCadres(**petit, plus=list(NOMS[:5]))
    manque = neuf.load_state_dict(ancien.state_dict(), strict=False)
    assert not manque.unexpected_keys and all("plus" in k for k in manque.missing_keys)
    neuf.moyenne_plus[:] = 0.2
    c = [_cadre(), _cadre(graine=1)]
    ref = _sortie(ancien, c)
    assert torch.equal(_sortie(neuf, c), ref)
    # Appris : les mesures comptent, et leur absence rend exactement l'ancienne réponse
    with torch.no_grad():
        neuf.entree_plus.weight.add_(torch.randn_like(neuf.entree_plus.weight) * 0.3)
    assert not torch.equal(_sortie(neuf, c), ref)
    sans = [Cadre(x.r, x.geo, x.e) for x in c]
    assert torch.equal(_sortie(neuf, sans), ref)


def test_depuis(tmp_path):
    petit = dict(c1=16, c2=24, d=48, couches=2, tetes=4, dim_z=8, c_relief=8, globales=1)
    ancien = ReseauCadres(**petit)
    torch.save({"config": ancien.config, "ema": ancien.state_dict()}, tmp_path / "a.pt")
    neuf = depuis(tmp_path / "a.pt", plus=list(NOMS[:3]))
    assert neuf.plus == [0, 1, 2]
    torch.save({"config": neuf.config, "ema": neuf.state_dict()}, tmp_path / "b.pt")
    assert depuis(tmp_path / "b.pt").plus == [0, 1, 2]
    assert depuis(tmp_path / "a.pt").plus is None


def test_les_retenues_seules_valent_le_calcul_complet_et_se_relisent():
    lot = _sphere(0.1, n=64)
    tout, peu = mesures2(lot), mesures2(lot, RETENUES)
    n = len(RETENUES)
    places = [NOMS.index(x) for x in RETENUES]
    assert torch.allclose(peu[:, :n], tout[:, places]) and torch.allclose(peu[:, n:], tout[:, [K + i for i in places]])
    masque = torch.zeros(80, 80, dtype=torch.bool)
    masque.view(-1)[: len(peu)] = True
    lu = depuis_fichier({"plus": peu.T.half(), "plus_noms": RETENUES}, masque)
    assert lu.shape == (2 * K, 80, 80) and torch.allclose(lu[places][:, masque], peu[:, :n].T, atol=2e-3)
    assert not lu[[K + i for i in range(K) if i not in places]].any()


def test_reprendre_les_calculs_de_descripteurs_ne_change_rien():
    """La production passe à `mesures2` les rebonds et la stéréophotométrie de `descripteurs`, sur le même lot."""
    lot, deja = _sphere(0.1, n=64), {}
    descripteurs(lot, garder=deja)
    assert deja["pixels"] and torch.allclose(mesures2(lot, RETENUES, deja=deja), mesures2(lot, RETENUES))

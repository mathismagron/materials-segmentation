"""Empiler des avis : un avis juste prend le poids, un avis au hasard n'en prend presque pas, et le zéro se corrige."""

import torch

from labo.reel.empiler import apprendre, perte, tableau


def _objet(graine):
    g = torch.Generator().manual_seed(graine)
    T = {}
    for a, b in ((1, 1), (2, 2), (1, 2)):
        vrai = 1.0 if a == b else -1.0
        juste = 2 * vrai + 1.5 + torch.randn(200, generator=g)  # zéro décalé de 1,5
        T[(a, b)] = torch.stack([juste, 3 * torch.randn(200, generator=g)])
    return T


def test_poids_et_zero():
    objets = [tableau(_objet(i)) for i in range(4)]
    assert all(abs(float(w.sum()) - 1) < 1e-5 for _, _, w in objets)
    r, c = apprendre(objets, [0, 1])
    assert r[0] > 10 * r[1] and abs(c / float(r[0]) - 1.5) < 0.3
    dehors = tableau(_objet(9))
    assert perte(dehors, [0, 1], r, c) < 0.25
    assert perte(dehors, [1], *apprendre(objets, [1])) > 0.6

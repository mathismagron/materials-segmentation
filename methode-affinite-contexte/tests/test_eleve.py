"""E254 : un professeur étiquette des couples de pièces, et se tait quand il n'est pas sûr."""

import numpy as np
import pytest
import torch

from labo import eleve
from labo.tete_fine import pertes, relations


def test_objets_interdits():
    for o in ("sneakers", "obj_18_fabric_hat", "obj_06_chicken", "c17a", "d09_radio", "lego"):
        with pytest.raises(ValueError):
            eleve.permis(o)
    assert eleve.permis("obj_09_ball") == "obj_09_ball"


def test_relation_lue_couple_par_couple():
    r = torch.from_numpy(eleve.agrandie(np.array([[1, 0, -1], [0, 1, 1], [-1, 1, 1]], np.int8)).astype(np.int64))
    a = torch.tensor([1, 1, 2, 2, 0])
    b = torch.tensor([2, 3, 3, 2, 1])
    meme, dit = relations(a, b, r)
    assert meme.tolist() == [False, False, True, True, False] and dit.tolist() == [True, False, True, True, False]


def test_ce_que_le_professeur_tait_ne_pese_rien():
    e = torch.zeros(60, 60, dtype=torch.long)
    e[:, :20], e[:, 20:40], e[:, 40:] = 1, 2, 3
    r = torch.from_numpy(eleve.agrandie(np.array([[1, 0, -1], [0, 1, 0], [-1, 0, 1]], np.int8)).astype(np.int64))  # 1 et 3 : pas sûr

    def perte(z3):
        z = torch.zeros(2, 60, 60)
        z[0][e == 2] = 4.0
        z[1][e == 3] = z3
        return float(pertes([(z, e, e)], r, torch.tensor(3.0), True, torch.Generator().manual_seed(0))[0])

    assert abs(perte(0.0) - perte(1.5)) < 0.02  # éloigner 3 de 1 ne coûte ni ne rapporte
    plat = torch.zeros(2, 60, 60)
    assert float(pertes([(plat, e, e)], r, torch.tensor(3.0), True, torch.Generator().manual_seed(0))[0]) > perte(0.0) + 0.5  # confondre 2 avec les autres coûte

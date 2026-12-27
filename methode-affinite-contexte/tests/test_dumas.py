"""DuMaS : matière de base = morceau, texture = classe, petits morceaux et zones sans matière ignorés, décors de validation à part."""

import numpy as np
import torch

from labo import dumas
from labo.tete_visuelle import paires_voulues


def test_convertir():
    ids = np.zeros((100, 100), np.uint32)
    ids[:50, :40], ids[:50, 40:], ids[50:90], ids[95, :3] = 7, 9, 4, 30
    textures = np.where(np.isin(ids, (7, 9)), 21, np.where(ids == 4, 22, np.where(ids == 30, 23, 0))).astype(np.uint32)
    photo, carte, classes = dumas.convertir(np.full((100, 100, 3), 0.2, np.float32), ids, textures)
    assert photo.dtype == np.uint8 and classes == [0, 1022, 1021, 1021]
    assert carte[60, 0] == 1 and carte[0, 0] == 2 and carte[0, 60] == 3 and carte[95, 0] == 0 and carte[99, 0] == 0
    e = torch.tensor([2, 2, 3, 1])
    w = paires_voulues(e, torch.tensor(classes)[e])
    assert w[0, 1] and not w[0, 2] and w[0, 3] and w[2, 3]  # même matière de base, même motif ignoré, deux textures


def test_choisir():
    index = [(f"DuMaS_train/seed{g}_scene{d}_frame{f}_hiermatid.exr", 0, 0, 8) for g in range(4) for d in range(98) for f in range(5)]
    ecole, controle = dumas.choisir(index, 920, 60)
    decor = lambda L: {x[0].split("_scene")[1].split("_")[0] for x in L}
    assert len(ecole) == 920 and len(controle) == 60 and len(decor(controle)) == 6 and not decor(ecole) & decor(controle)
    assert dumas.choisir(index, 920, 60)[0] == ecole

"""L'affinage des bords : une bande fine que les points de la surface ont manquée revient si l'avis la voit, et rien ne bouge si l'avis ne dit rien."""

import numpy as np
import torch

from labo.bords import affiner_appuis, affiner_cellules

H = np.random.default_rng(0)
P = np.c_[H.uniform(0, 100, (3000, 2)), np.zeros(3000)].astype(np.float32)
N = np.tile(np.float32([0, 0, 1]), (3000, 1))
VRAI = ((P[:, 0] > 50) & (P[:, 0] < 56)).astype(int)
Z = torch.tensor(np.c_[VRAI * 2.0, np.zeros(3000)], dtype=torch.float32)
COTE = 2 - torch.cdist(Z, Z) ** 2


def test_le_bord_se_recale():
    brouillon = ((P[:, 0] > 52) & (P[:, 0] < 58)).astype(int)
    r = affiner_appuis(COTE, P, N, 1.8, brouillon, 2)
    assert (r == VRAI).mean() > 0.99 > (brouillon == VRAI).mean()


def test_sans_avis_les_grandes_zones_restent():
    r = affiner_appuis(torch.zeros(3000, 3000), P, N, 1.8, (P[:, 0] > 50).astype(int), 2)
    assert (r == (P[:, 0] > 50)).mean() > 0.97


def test_une_matiere_absente_du_voisinage_ne_vient_pas():
    sur = (P[:, 0] > 90).astype(int)
    r = affiner_appuis(torch.zeros(3000, 3000), P, N, 1.8, sur, 5)
    assert not r[P[:, 0] < 70].any() and r.max() <= 1


def test_les_cellules_suivent_leur_propre_valeur():
    Pc = np.c_[H.uniform(0, 100, (9000, 2)), np.zeros(9000)].astype(np.float32)
    vrai = ((Pc[:, 0] > 50) & (Pc[:, 0] < 56)).astype(int)
    Pc[:3000], vrai[:3000] = P, VRAI
    z = torch.tensor(np.c_[vrai * 2.0, np.zeros(9000)], dtype=torch.float32)
    r = affiner_cellules(P, N, Pc, np.tile(N[:1], (9000, 1)), np.arange(3000), 1.8, VRAI, 2, [(1.0, z, 2.0)])
    assert (r == vrai).mean() > 0.995

"""L'affinage des bords : une bande fine que les points de la surface ont manquée revient si l'avis la voit, et rien ne bouge si l'avis ne dit rien."""

import numpy as np
import torch

from scipy.spatial import cKDTree

from labo.bords import affiner_appuis, affiner_cellules, possibles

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


def test_le_bord_ne_bouge_que_de_l_ecart_entre_les_points():
    """Un avis qui ne voit qu'une matière partout ne peut pas effacer l'autre loin du bord."""
    nappe, sur = cKDTree(np.c_[P[:300], 0 * N[:300]]), (P[:, 0] > 50).astype(int)
    permis = possibles(nappe, sur[:300], np.c_[P, 0 * N], 2)
    faux = torch.where(torch.as_tensor(sur[:, None] == sur[None]), -1.0, 5.0)
    libre, tenu = (affiner_appuis(faux, P, N, 1.8, sur, 2, x) for x in (None, permis))
    loin = abs(P[:, 0] - 50) > 25
    assert (tenu[loin] == sur[loin]).all()
    assert (permis.sum(1) >= 1).all() and (libre != sur).sum() >= (tenu != sur).sum()

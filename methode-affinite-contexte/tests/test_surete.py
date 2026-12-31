import numpy as np
import torch

from labo import tete_fine as T
from labo.surete import AvecDoute, Doute, par_piece


class Fausse(torch.nn.Module):
    """Une tête de trois couches, comme les couches cachées de la vraie."""

    relief, biais = False, torch.tensor(3.0)

    def __init__(self):
        super().__init__()
        self.m16, self.m8, self.m4 = (torch.nn.Conv2d(3, c, 1) for c in (256, 192, 128))

    def forward(self, x):
        a, b, c = (m(torch.nn.functional.avg_pool2d(x, p)) for m, p in ((self.m16, 16), (self.m8, 8), (self.m4, 4)))
        return torch.zeros(32, x.shape[-2] // T.PAS, x.shape[-1] // T.PAS) + a.mean() * 0 + b.mean() * 0 + c.mean() * 0


def test_le_doute_est_positif_presque_nul_au_depart_et_apprend_seul():
    m = AvecDoute(Fausse(), Doute())
    z, h = m.deux(torch.rand(1, 3, 64, 64))
    assert h.shape == z.shape[-2:] and 0 < float(h.min()) and float(h.max()) < 0.2
    h.sum().backward()
    assert all(p.grad is None for p in m.tete.parameters()) and any(p.grad is not None and p.grad.abs().sum() > 0 for p in m.doute.parameters())


def test_le_doute_baisse_la_cote_des_deux_cotes():
    g = lambda: torch.Generator().manual_seed(0)
    z, e = torch.zeros(4, 20, 20), torch.ones(20, 20, dtype=torch.long)
    e[:, 10:] = 2  # deux matières que la tête décrit pareil
    vue, classes = [(z, e, e)], torch.tensor([0, 1000, 1001])
    perte = lambda d: float(T.pertes(vue, classes, torch.tensor(3.0), True, g(), doutes=[torch.full((20, 20), d)])[0])
    assert perte(1.5) < perte(0.0) and abs(perte(1.5) - np.log(2)) < 1e-3  # à zéro, elle ne dit plus rien


def test_un_doute_par_piece(tmp_path):
    (tmp_path / "p/o/3d").mkdir(parents=True), (tmp_path / "l").mkdir()
    np.savez(tmp_path / "p/o/3d/o_surface.npz", matiere=np.array([0, 1, 1]))
    np.savez(tmp_path / "p/o/3d/o_d8_p00_v8.npz", e=np.array([1, 0, 1]), cellules=np.array([7, 3, 5]))
    np.savez(tmp_path / "l/o_d8_p00_v8__0.npz", doute=np.array([1.0, 2.0, 4.0], np.float32))  # dans l'ordre des cellules 3, 5, 7
    h, n, _ = par_piece(tmp_path / "p", tmp_path / "l", "o")
    assert h.tolist() == [1.0, 3.0] and n.tolist() == [1, 2]

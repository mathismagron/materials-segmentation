from types import SimpleNamespace

import numpy as np
import torch

from affinite_contexte import fusion
from affinite_contexte.partition import absorber


def _poses(etiquette, bruit=0.0, taille=60, decalage=20):
    """Deux poses d'un même plan, qui n'en voient chacune qu'une partie. `z` code le matériau, au bruit près."""
    g = torch.Generator().manual_seed(0)
    lots, lus = [], []
    for k in range(2):
        y, x = torch.meshgrid(torch.arange(taille), torch.arange(taille) + k * decalage, indexing="ij")
        P = torch.stack([x, y, torch.zeros_like(x)], -1).reshape(-1, 3).float()
        n = torch.tensor([0.0, 0.0, 1.0]).expand_as(P)
        lots.append(SimpleNamespace(P=P, Ng=n, rep=torch.arange(len(P)), C=torch.tensor([[40.0, 30.0, 500.0]]), pas=1.0, q=1))
        e = etiquette(P[:, 0], P[:, 1], k)
        z = torch.zeros(len(P), 4)
        z[torch.arange(len(P)), e] = 3.0
        lus.append(([(z + bruit * torch.randn(z.shape, generator=g), torch.tensor(3.0))], torch.ones(taille, taille), np.ones(len(P), bool)))
    return lots, lus


def _scene(monkeypatch, *args, **k):
    lots, lus = _poses(*args, **k)
    suite = iter(lus)
    monkeypatch.setattr(fusion, "lire", lambda *a: next(suite))
    return fusion.Scene(SimpleNamespace(regle="brut"), lots)


def test_absorber_garde_les_numeros():
    e = np.zeros((20, 20), int) + 5
    e[:, 12:] = 2
    e[3:5, 3:5] = 0  # un îlot disparaît, les deux autres groupes gardent leur numéro
    r = absorber(e.ravel(), np.ones((20, 20))).reshape(20, 20)
    assert set(np.unique(r)) == {2, 5} and (r[:, 12:] == 2).all() and (r[:, :12] == 5).all()


def test_les_poses_partagent_leurs_etiquettes(monkeypatch):
    scene = _scene(monkeypatch, lambda x, y, k: (x > 45).long(), bruit=0.2)
    a, b = (e for e, _ in scene.partitionner(0.0))
    a, b = a.reshape(60, 60), b.reshape(60, 60)
    assert len(np.unique(np.concatenate([a, b]))) == 2
    assert (a[:, 20:] == b[:, :40]).mean() > 0.99


def test_un_ilot_vu_par_une_pose_ne_decale_pas_les_numeros(monkeypatch):
    """Des grains présents dans une seule pose ne doivent pas faire compter deux matériaux sur un objet uni."""
    grains = lambda x, y, k: ((k == 0) & (x < 18) & (x % 6 < 2) & (y % 6 < 2)).long()
    scene = _scene(monkeypatch, grains)
    assert len(np.unique(np.concatenate([e for e, _ in scene.partitionner(0.0)]))) == 1


def test_deux_moities_jamais_vues_ensemble_se_rejoignent():
    S = torch.tensor([[3.0, 2.0, 0.0], [2.0, 3.0, 2.0], [0.0, 2.0, 3.0]])
    connue = torch.tensor([[True, True, False], [True, True, True], [False, True, True]])
    T, sue = fusion.completer(S, connue)
    assert bool(sue.all()) and T[0, 2] > 1 and torch.allclose(T, T.T)
    S[1, 2] = S[2, 1] = -4.0
    T, _ = fusion.completer(S, connue)
    assert T[0, 2] < -1

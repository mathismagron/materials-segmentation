"""E054 à E056. Sans photos et sans connexion."""
import json

import numpy as np
import pytest
import torch

from matseg.apprendre import options, entrainer, charger
from matseg.materiaux_continus import materiaux, profil, simuler
from matseg.metrique import Signature, lot, objectif
from matseg.partition_ouverte import partition
from outils.suivi_e055 import bilan


def test_suivi_vulcan(tmp_path):
    assert "En attente" in bilan(tmp_path, 256)
    journal = tmp_path / "journal.jsonl"
    info = dict(pas=500, perte=.1, marge=.4, ordre=.8, couleur=.99, meme=.9, autre=.5,
                lr=.00015, paires_s=256, octets_max=2**30)
    journal.write_text(json.dumps(info) + "\n" + '{"pas":', encoding="utf-8")
    texte = bilan(tmp_path, 256)
    assert "27.64 h" in texte and "1.00 Gio" in texte and "dernier.pt absent" in texte
    (tmp_path / "dernier.pt").touch()
    fin = dict(info, pas=100000, marge=.3)
    journal.write_text(json.dumps(info) + "\n" + json.dumps(fin) + "\n", encoding="utf-8")
    texte = bilan(tmp_path, 256)
    assert "Objectif atteint" in texte and "0.4000 au pas 500" in texte
    assert "absent" not in texte


def test_reprise_exacte(tmp_path):
    base = options().parse_args(["--pas", "7", "--lot", "8", "--intervalle", "4"])
    base.sortie = tmp_path/"direct"
    entrainer(base)
    base.sortie = tmp_path/"interrompu"
    entrainer(base, stop=3)
    lire = lambda d: torch.load(tmp_path/d/"dernier.pt", map_location="cpu", weights_only=True)
    assert lire("interrompu")["pas"] == 3
    with pytest.raises(FileExistsError):
        entrainer(base)
    base.reprise = True
    entrainer(base)
    a, b = lire("direct"), lire("interrompu")
    assert a["pas"] == b["pas"] == 7
    for cle, t in a["modele"].items():
        assert torch.equal(t, b["modele"][cle])
    for cle, etat in a["optim"]["state"].items():
        for k, valeur in etat.items():
            assert torch.equal(valeur, b["optim"]["state"][cle][k])
    assert not charger(base.sortie/"meilleur.pt").training
    base.lot = 20
    with pytest.raises(ValueError):
        entrainer(base)


def test_physique_et_albedo():
    mat = torch.tensor([[.14, .04, .04, .04, 0.], [.14, .9, .7, .3, 1.],
                        [.14, .57, .57, .57, 1.]])
    torch.manual_seed(26)
    a = simuler(mat, defaut=0, albedo=torch.full((3, 3), .05))
    torch.manual_seed(26)
    b = simuler(mat, defaut=0, albedo=torch.full((3, 3), .8))
    assert torch.equal(a[0][1:], b[0][1:])
    assert not torch.equal(a[0][0], b[0][0])
    # Isoler le diffus sur les mesures communes, non saturées.
    ok = a[-1] & b[-1]
    fa = profil(*a[:-1], ok)[0]
    fb = profil(*b[:-1], ok)[0]
    torch.testing.assert_close(fa, fb, atol=1e-4, rtol=1e-4)
    torch.manual_seed(26)
    inverse = mat.clone()
    inverse[1, 1:4] = mat[2, 1:4]
    assert not torch.equal(a[0][1], simuler(inverse, defaut=0)[0][1])


def test_invariance_permutations_et_mesures_absentes():
    a = simuler(materiaux(9, "cpu"), vues=5, leds=16)
    x, nb = profil(*a)
    b = tuple(v.flip((1, 2)) for v in a)
    y, n = profil(*b)
    torch.testing.assert_close(x, y, atol=.0001, rtol=.0001)
    assert torch.equal(nb, n)
    vide, _ = profil(*a[:-1], torch.zeros_like(a[-1]))
    assert torch.all(vide == 0)


def test_transformer():
    torch.set_num_threads(2)
    net = Signature("moyen")
    mat, x, nb = lot(5, "cpu", 3, 19)
    z = net(x)
    assert z.shape == (10, 128)
    torch.testing.assert_close(z.norm(dim=1), torch.ones(10))
    perte = objectif(net, mat, x, nb)
    perte.backward()
    assert all(p.grad is not None and torch.isfinite(p.grad).all() for p in net.parameters())


@pytest.mark.parametrize("k", [1, 2, 3, 5, 8])
def test_partition_sans_k(k):
    rng = np.random.default_rng(42)
    xyz = rng.uniform(-5, 5, (200, 3))
    n = np.tile([0., 0., 1.], (len(xyz), 1))
    # Les mêmes signatures reviennent sans contrainte de connexité.
    y = np.arange(len(n)) % k
    z = np.eye(128)[y]
    nb = np.ones((len(n), 12))
    labels, _, _ = partition(xyz, n, z, nb)
    assert np.array_equal(labels[:, None] == labels, y[:, None] == y)
    labels, _, exp = partition(xyz, n, z, np.zeros_like(nb))
    assert not exp.any() and not labels.any()

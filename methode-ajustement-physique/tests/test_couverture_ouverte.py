import numpy as np
import pytest
import torch

from matseg.couverture_ouverte import retraits
from matseg.partition_ouverte import partition


def test_refus_bilan_incomplet(tmp_path):
    from matseg.couverture_ouverte import noter
    with pytest.raises(FileNotFoundError, match="moka_20000"):
        noter(tmp_path)
    assert not (tmp_path/"bilan.json").exists()


def test_reference_alignee(tmp_path, monkeypatch):
    from matseg.noter_ouverte import reference_banc
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    nom = "exemple_d8_2"
    t = tmp_path/"derived/mesures/synthetic-cluster"/nom
    v = tmp_path/"synthetic-cluster/exemple/verite"
    t.mkdir(parents=True)
    v.mkdir(parents=True)
    p = np.eye(3)[:2]
    ids = np.array([0, 1])
    np.save(t/"points.npy", p)
    np.save(t/"faces.npy", [1, 0])
    np.save(v/"materiau_faces.npy", [1, 2])
    assert reference_banc(nom, ids, p).tolist() == [1, 0]
    with pytest.raises(ValueError, match="alignées"):
        reference_banc(nom, ids, p[::-1])


def test_saturation_seule_et_pose_exploitable():
    from matseg.saturation_ouverte import masques
    from matseg.mesures import SATURE, OMBRE
    drapeaux = torch.zeros(4, 6, dtype=torch.uint8)
    drapeaux[1:, 0] = SATURE
    drapeaux[2, 0] |= OMBRE
    drapeaux[3, 1] = OMBRE
    nh = torch.full((4, 6), .8)
    nh[:, 0] = 1.
    initial, ajout = masques(nh, nh, nh, drapeaux)
    assert initial.tolist() == [True, False, False, False]
    assert ajout.tolist() == [False, True, False, False]


def test_table_sans_mesures_sur_certains_points():
    from matseg.couleur_ouverte import table_simulee
    p = np.zeros((5, 3))
    d = dict(local=np.array([1, 1, 3]), m=np.ones((3, 5, 3)),
             l=None, nh=None, angle_lh=None, drapeaux=None)
    t = table_simulee(d, p, p)
    assert t["debut"].tolist() == [0, 0, 2, 2, 3, 3]
    assert t["rvb_E"] is d["m"]


def test_retraits_apparies():
    angles = torch.tensor([1., 3., 6., 12., 30., 31., 32., 33., 34.]).repeat(1, 4, 1)
    nh = torch.deg2rad(angles).cos()
    ok = torch.ones_like(nh, dtype=torch.bool)
    ok[0, 1, -1] = False  # seulement quatre mesures pour le diffus
    ok[0, 2, 2] = False  # trop peu de témoins
    nl = torch.ones_like(nh)
    nl[0, 3, 0] = .2  # un seul reflet utilisable
    pic, autre = retraits(nl, nl, nh, ok, torch.Generator().manual_seed(59))
    assert pic.sum(-1).tolist() == [[2, 0, 0, 1]]
    assert torch.equal(pic.sum(-1), autre.sum(-1))
    assert torch.all(angles[pic] <= 5)
    assert torch.all((angles[autre] > 5) & (angles[autre] <= 22))
    assert torch.all(ok[autre | pic])


def test_recherche_restreinte_et_repli():
    p = np.arange(60.)[:, None] * np.array([[1., 0., 0.]])
    n = np.tile([0., 0., 1.], (len(p), 1))
    z = np.eye(2)[(p[:, 0] >= 30).astype(int)]
    nb = np.ones((len(p), 12))
    args = p, n, z, nb
    base = partition(*args)
    assert len(np.unique(base[0])) == 2
    labels, _, expose = partition(*args, candidats=p[:, 0] < 30)
    assert not labels.any() and np.array_equal(expose, base[2])
    repli = partition(*args, candidats=p[:, 0] < 4)
    for a, b in zip(base, repli):
        np.testing.assert_array_equal(a, b)

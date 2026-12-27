"""L'entraînement : poses d'une scène lues à part mais comparées, et scènes qui arrivent pendant le calcul."""

import random

import torch

from labo.apprendre import Traces, lectures
from labo.multi import ReseauCadres, perte_cadres
from test_cadres import _quelconque


def test_les_numeros_de_lecture():
    lus = lectures([], 3, False)
    lus += lectures(lus, 2, True)
    lus += lectures(lus, 2, False)
    assert lus == [0, 0, 0, 1, 2, 3, 3]


def test_poses_lues_a_part_et_comparees_dans_la_perte():
    torch.manual_seed(0)
    net = ReseauCadres(c1=16, c2=24, d=48, couches=2, tetes=4, dim_z=8, c_relief=8, globales=2)
    for c in net.globales:
        torch.nn.init.constant_(c.e1, 0.5), torch.nn.init.constant_(c.e2, 0.5)
    a, b = _quelconque(32, 32, 2, 1), _quelconque(32, 32, 2, 2)
    with torch.no_grad():
        seul_a, seul_b = net([a], [0])[0], net([b], [0])[0]
        a_part = net([a, b], [0, 1])
        ensemble = net([a, b], [0, 0])
    assert torch.allclose(a_part[0], torch.cat([seul_a, seul_b]), atol=1e-4)  # chaque pose lue comme si elle était seule
    assert not torch.allclose(ensemble[0], a_part[0], atol=1e-4)
    # La perte compare pourtant les deux poses quand on les dit de la même scène
    perte = lambda scene: float(perte_cadres((*a_part[:5], torch.tensor(scene)), net, torch.Generator().manual_seed(0), m_max=300, regions=0.0))
    assert abs(perte([0, 0]) - perte([0, 1])) > 1e-4


def test_les_scenes_qui_arrivent_sont_lues(tmp_path):
    def poser(n, ref):
        (tmp_path / f"{n:05d}_{ref}.pt").write_bytes(b"")

    poser(10000, 0), poser(10000, 3), poser(90000, 0)
    (tmp_path / "10001_0.tmp").write_bytes(b"")  # une lecture en cours d'écriture ne compte pas
    t = Traces([tmp_path], random.Random(0), [1, 0, 0, 0])
    assert [len(s) for s in t.scenes] == [2]
    poser(10001, 0)
    t.relire()
    assert len(t.scenes) == 1  # pas avant deux minutes
    t.vu -= 121
    t.relire()
    assert [s[0].name for s in t.scenes] == ["10000_0.pt", "10001_0.pt"]
    t.max, t.vu = 1, 0.0
    t.relire()
    assert len(t.scenes) == 1

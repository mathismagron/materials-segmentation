"""Le petit classifieur de paires d'E096 apprend et garde ses mesures dans le bon ordre."""

import types

import torch

from affinite_contexte.modele import N_ENTREE
from labo import posterieur as P
from labo.mesures2 import RETENUES


def _scene(chemin, g):
    m = torch.zeros(40, 60, dtype=torch.bool)
    m[2:38, 3:57] = True
    e = (torch.arange(60) // 20).expand(40, 60)[m]
    x = torch.randn(N_ENTREE, len(e), generator=g) * 0.3
    x[P.REFLET[40]] += 2.0 * (e == 1)  # une matière se reconnaît à son reflet
    x[P.COULEUR[2]] += 2.0 * torch.randn(3, generator=g)[e]  # la couleur est tirée au hasard
    torch.save({"x": x.half(), "plus": torch.zeros(2 * len(RETENUES), len(e)).half(), "masque": m, "e": torch.where(e == 2, 0, e).to(torch.int8), "P": torch.zeros(len(e), 3).half()}, chemin)


def test_apprendre(tmp_path, capsys):
    g = torch.Generator().manual_seed(0)
    (tmp_path / "s").mkdir()
    for n in range(30):
        _scene(tmp_path / "s" / f"{n:05d}_0.pt", g)
    for n in range(90000, 90006):
        _scene(tmp_path / "s" / f"{n}_0.pt", g)
    aires = {}
    for sans in ([], ["reflet"]):
        P.apprendre(types.SimpleNamespace(scenes=[tmp_path / "s"], sortie=tmp_path / "c.pt", sans=sans, max=60, pas=80, lot=8, graine=0))
        aires[len(sans)] = eval(capsys.readouterr().out.strip().splitlines()[-1])["aire"]
    assert aires[0] > 0.95 > 0.75 > aires[1]  # sans le reflet, 0,66 à 0,71 selon le tirage (processeur ou carte)

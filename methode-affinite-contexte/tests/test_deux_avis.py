"""E249 : un réseau qui lit deux avis par cellule, en couleur et sur les pièces repeintes en gris."""

import random

import numpy as np
import torch

from labo import yeux


def lot(tmp_path, n=50):
    d = {"P": torch.zeros(n, 3)}
    torch.save(d, tmp_path / "1_0.pt")
    for k, nom in enumerate(("couleur", "gris")):
        (tmp_path / nom).mkdir()
        (tmp_path / nom / "yeux.txt").write_text("x")
        np.savez(tmp_path / nom / "1_0.npz", tete=np.full((n, 32), k + 1.0, np.float16), biais=np.float32(0))
    (tmp_path / "double").mkdir()
    (tmp_path / "double" / "double.txt").write_text(f"{tmp_path / 'couleur'}\n{tmp_path / 'gris'}\n")
    return tmp_path


def test_un_avis_se_lit_comme_avant(tmp_path):
    d = lot(tmp_path)
    x = yeux.charger([d / "1_0.pt"], d / "couleur")[0]["face"]
    assert x.shape == (yeux.N_YEUX, 50) and x[0, 0] == 0.5 and x[-1].all()
    assert yeux.nombre(d / "couleur") == yeux.N_YEUX


def test_deux_avis_bout_a_bout_et_manquants_chacun_de_son_cote(tmp_path):
    d = lot(tmp_path)
    assert yeux.est_yeux(d / "double") and yeux.nombre(d / "double") == 2 * yeux.N_YEUX
    x = yeux.charger([d / "1_0.pt"], d / "double")[0]["face"]
    assert x.shape[0] == 70 and x[0, 0] == 0.5 and x[35, 0] == 1.0
    vus = {tuple(bool(v) for v in yeux.charger([d / "1_0.pt"], d / "double", graine=g)[0]["face"][[34, 69], 0]) for g in range(60)}
    assert vus == {(True, True), (True, False), (False, True), (False, False)}
    assert yeux.verifier(d, d / "double") == []


def test_rapprocher_agit_sur_chaque_avis():
    from types import SimpleNamespace

    from labo import apprendre
    from labo.multi import Cadre

    h, e = torch.zeros(70, 4, 4), torch.zeros(4, 4, dtype=torch.long)
    e[2:] = 1
    for j in (0, 35):
        h[j, 2:], h[j + 34] = 2.0, 1.0
    c = Cadre(SimpleNamespace(masque=torch.ones(4, 4)), torch.zeros(7, 4, 4), e, face=h)
    f = apprendre.rapprocher([c], random.Random(0), 0.5)[0].face
    for j in (0, 35):
        assert 0 < float(f[j, 2, 0] - f[j, 0, 0]) < 2.2 and f[j + 34].all()
    assert abs(float(f[0, 2, 0] - f[0, 0, 0]) - float(f[35, 2, 0] - f[35, 0, 0])) > 1e-3  # deux forces

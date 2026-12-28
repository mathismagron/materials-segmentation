"""DuMaS : formes, noms des poids, lecture aux points, symétrie et reprise, avec un modèle minuscule tiré au hasard. Ni réseau ni gros poids."""

import argparse

import numpy as np
import pytest
import torch
from PIL import Image

from labo import dumas_selection as D

TUILE = 56


@pytest.fixture(scope="module")
def petit():
    torch.manual_seed(0)
    m = D.DuMaS(d=32, profondeur=4, tetes=4, couches=(0, 1, 2, 3), c=32, tetes_c=4, tuile=TUILE)
    with torch.no_grad():
        for p in m.parameters():
            p.add_(0.05 * torch.randn_like(p))
    return m.eval()


def test_noms_des_poids():
    with torch.device("meta"):
        m = D.DuMaS()
    e = m.state_dict()
    assert len(e) == 303
    assert e["backbone_model.encoder.model.pos_embed"].shape == (1, 1370, 768)
    assert e["backbone_model.encoder.model.blocks.11.mlp.fc2.weight"].shape == (768, 3072)
    assert e["spatial_transform_4.0.project.0.weight"].shape == (1536, 3072)
    assert e["spatial_transform_1.2.weight"].shape == (256, 1536, 1, 1)
    assert e["cross_attention_2.get_reference_embedding.reference_feature_extractor.0.weight"].shape == (512, 258)
    assert e["fusion_3.resConfUnit2.conv1.bias"].shape == (256,) and "fusion_3.resConfUnit2.conv2.bias" not in e
    assert e["out_conv.6.weight"].shape == (2, 128)


@pytest.mark.parametrize("cote", [TUILE, 2 * TUILE])
def test_formes_lot_et_lecture_aux_points(petit, cote):
    x = torch.randn(1, 3, cote, cote)
    vu = petit.image(x)
    g = torch.arange(cote)
    tous = torch.cartesian_prod(g, g)
    lieux = torch.tensor([[3, 40], [cote - 1, 0], [20, 20]])
    carte = petit(vu, lieux, tous)
    assert carte.shape == (3, cote**2, 2)
    points = torch.tensor([[0, 0], [5, 17], [cote - 1, cote - 1]])
    lu = petit(vu, lieux, points)
    assert torch.allclose(lu, carte[:, points[:, 0] * cote + points[:, 1]], atol=1e-4)
    assert torch.allclose(petit(vu, lieux[1:2], points), lu[1:2], atol=1e-4)  # par lots ou une à une
    assert not torch.allclose(lu[0], lu[1])


def test_preparer_et_etaler():
    rgb = np.full((40, 90, 3), 200, np.uint8)
    masque = np.zeros((40, 90), bool)
    masque[10:30, 20:80] = True
    image, coin, s = D.preparer(rgb, masque, 128)
    assert image.shape == (1, 3, 128, 128)
    centre = ((np.array([20, 50]) - coin) * s).astype(int)
    assert np.allclose(centre, 64, atol=2)
    p = np.stack(np.meshgrid(np.arange(20), np.arange(20), indexing="ij"), -1).reshape(-1, 2)
    a = D.etaler(p, 25)
    assert len(set(a.tolist())) == 25 and (np.diff(a) > 0).all() and (a == D.etaler(p, 25)).all()
    assert (D.etaler(p, 1000) == np.arange(400)).all()


def ecrire_photos(dossier, cas):
    masque = np.zeros((48, 64), bool)
    masque[8:40, 8:56] = True
    q, w = 4, 16
    cellules = np.array([y * w + x for y in range(2, 10) for x in range(2, 14)])
    np.savez(dossier / f"{cas}__0.npz", masque=masque, forme=np.array([12, w, q]), origine=np.array([0, 0]), cellules=cellules)
    rgb = np.random.default_rng(0).integers(0, 255, (48, 64, 3), dtype=np.uint8)
    Image.fromarray(rgb).save(dossier / f"{cas}__0_base.png")
    return len(cellules)


def test_une_vue_symetrie_et_reprise(petit, tmp_path, capsys):
    photos, sortie = tmp_path / "photos", tmp_path / "avis"
    photos.mkdir()
    cas = "moka_pot_d8_p09_v8"
    nc = ecrire_photos(photos, cas)
    argv = [str(photos), str(sortie), "--n", "10", "--cote", "518", "--dev", "cpu", "--poids", str(tmp_path / "absent.ckpt")]
    a = argparse.Namespace(photos=photos, sortie=sortie, image="base", niveau="subtexture", n=10, cote=TUILE, lot=3, dev="cpu", objets=None, preuve_finale=False)
    D.traiter(petit, D.a_faire(a), a)
    f = sortie / f"{cas}__0.npz"
    with np.load(f) as z:
        ancres, score = z["ancres"], z["score"]
    assert ancres.shape == (10,) and ancres.max() < nc
    assert score.shape == (10, 10) and score.dtype == np.float16 and np.array_equal(score, score.T) and np.isfinite(score).all()
    avant = f.stat().st_mtime_ns
    assert D.a_faire(a) == []
    D.principal(argv)  # tout est écrit : le fichier de poids n'est même pas ouvert
    assert f.stat().st_mtime_ns == avant and "0 vues" in capsys.readouterr().out


def test_objet_non_permis(tmp_path):
    ecrire_photos(tmp_path, "straw_hat_d8_p09_v8")
    with pytest.raises(SystemExit):
        D.principal([str(tmp_path), str(tmp_path / "s"), "--dev", "cpu"])

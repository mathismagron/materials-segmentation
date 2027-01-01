import numpy as np
from PIL import Image

from labo import gris


def test_deux_couleurs_deviennent_la_meme(tmp_path):
    H, W, q = 20, 30, 2
    photos, pieces = tmp_path / "photos", tmp_path / "pieces" / "x" / "3d"
    photos.mkdir(), pieces.mkdir(parents=True)
    cel = np.arange(H * W).reshape(H, W)[2:18, 2:28].ravel()
    e = np.where(cel % W < 15, 0, 1).astype(np.uint16)
    np.savez(pieces / "x_d8_p00_v8.npz", e=e, forme=np.array([H, W, q]), origine=np.array([0, 0]), cellules=cel.astype(np.int32))
    m = np.full(H * W, -1)
    m[cel] = e
    m = m.reshape(H, W).repeat(q, 0).repeat(q, 1)
    rho = np.where(m == 0, 0.05, np.where(m == 1, 0.6, 0.2))
    lin = {"base": rho, "l0": 0.5 * rho, "l1": rho + np.where((m >= 0) & (np.arange(W * q) % 10 == 0), 0.2, 0)}
    for n, x in lin.items():
        Image.fromarray(np.round(255 * gris.srgb(np.clip(x, 0, 1))).astype(np.uint8)[..., None].repeat(3, 2)).save(photos / f"x_d8_p00_v8__0_{n}.png")
    np.savez(photos / "x_d8_p00_v8__0.npz", masque=m >= 0)
    gris.objet("x", tmp_path / "pieces", photos, tmp_path / "s")
    lu = {n: gris.clarte(tmp_path / "s" / f"x_d8_p00_v8__0_{n}.png") for n in lin}
    for n in lin:  # les deux pièces ne se distinguent plus, ni par la couleur ni par la force du reflet
        assert abs(lu[n][m == 0].mean() - lu[n][m == 1].mean()) < 0.03, n
    assert abs(lu["base"][m == 0].mean() - gris.GRIS) < 0.02
    haut = (m >= 0) & (np.arange(W * q) % 10 == 0)
    assert abs((lu["l1"] - lu["base"])[haut].mean() - 0.2) < 0.05  # le reflet garde sa force
    assert np.allclose(lu["base"][m < 0], 0.2, atol=0.01)          # le fond ne bouge pas
    assert (tmp_path / "s" / "x_d8_p00_v8__0.npz").exists()

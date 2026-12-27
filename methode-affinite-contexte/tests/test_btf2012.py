"""BTF « OBJECTS 2012 » fabriquée : deux matières mates colorées sur un carré, dont on doit retrouver l'albédo."""

import struct

import numpy as np
import pytest

from labo.reel import btf2012

# albédos RVB des moitiés gauche et droite de la texture
ALBEDOS = np.array([[0.6, 0.3, 0.2], [0.15, 0.4, 0.5]])
L = H = 16


def _directions():
    angles = [(0.0, 0.0)] + [(t, p) for t in (25, 50, 75) for p in range(0, 360, 15)]
    return np.radians(angles)


def _ecrire(chemin):
    """Le fichier au format DFMF. Matière mate : valeur = albédo / pi * cos(lumière), de rang 2 en logarithme."""
    angles = _directions().astype("<f4")
    n = len(angles)
    cos = np.tile(np.cos(angles[:, 0].astype(float)), n)  # ligne `vue * n + lumière`
    y = ALBEDOS @ [0.299, 0.587, 0.114]
    # U et V du modèle YUV, inverse de la matrice de lecture
    matrice = np.array([[1, 0, 1.13983], [1, -0.39465, -0.5806], [1, 2.03211, 0]])
    yuv = np.linalg.solve(matrice, ALBEDOS.T).T
    y = yuv[:, 0]
    colonne = np.tile(np.arange(L) >= L // 2, H).astype(int)
    facteurs = [(np.stack([np.log(cos), np.ones(n * n)], 1), np.stack([np.ones(L * H), np.log(y / np.pi)[colonne]], 1))]
    facteurs += [(np.ones((n * n, 1)), (yuv[:, c] / y)[colonne][:, None]) for c in (1, 2)]
    with open(chemin, "wb") as f:
        f.write(b"!DFMF08FCR" + struct.pack("<I", 12) + bytes(8) + struct.pack("<I", n))
        for a in angles:
            f.write(a.tobytes() + struct.pack("<I", n) + angles.tobytes())
        f.write(struct.pack("<3I", L, H, 0) + struct.pack("<2I", 2, 11) + bytes(48))
        for U, V in facteurs:
            k = U.shape[1]
            f.write(bytes([4]) + struct.pack("<3I", k, n * n, L * H) + bytes(4 * k))
            f.write(U.astype("<f4").tobytes() + V.astype("<f4").tobytes())


def _carre():
    """Carré de 100 mm dans le plan z = 0, UV sur toute la texture."""
    s = np.array([[-50.0, -50, 0], [50, -50, 0], [50, 50, 0], [-50, 50, 0]])
    uv = np.array([[0.0, 1], [1, 1], [1, 0], [0, 0]])
    faces = np.array([[0, 1, 2], [0, 2, 3]])
    return btf2012.Maillage(s, uv, np.array([[0.0, 0, 1]]), faces, faces, np.zeros_like(faces))


@pytest.mark.parametrize("dev", ["cpu", "torch"])
def test_albedo_retrouve(tmp_path, dev):
    if dev == "torch":
        pytest.importorskip("torch")
        dev = "cpu:0"  # la voie torch, sur processeur
    _ecrire(tmp_path / "mat.btf")
    btf = btf2012.lire_btf(tmp_path / "mat.btf")
    assert (btf.largeur, btf.hauteur) == (L, H) and len(btf.directions) == 73
    C = np.array([0.0, 0, 600])
    R = np.diag([1.0, -1, -1])
    K = np.array([[400.0, 0, 39.5], [0, 400, 39.5], [0, 0, 1]])
    lampes = np.array([[0.0, 0, 650], [300, -100, 400], [-500, 200, 250]])
    images, masque = btf2012.rendre(_carre(), btf2012.Evaluateur(btf, dev), (K, R, C), (80, 80), lampes)
    y, x = np.mgrid[:80, :80]
    P = np.stack([(x - 39.5) * 1.5, -(y - 39.5) * 1.5, np.zeros_like(x, float)], -1)  # à 600 mm, 1,5 mm par pixel
    for lampe, image in zip(lampes, images):
        vers = lampe - P
        r = np.linalg.norm(vers, axis=-1)
        attendu = vers[..., 2] / r * (650 / r) ** 2
        # loin du bord du carré et de la limite entre les deux matières
        for moitie, albedo in zip((x < 37, x > 42), ALBEDOS):
            ici = moitie & masque
            assert ici.sum() > 1000
            assert np.allclose(image[ici] / attendu[ici][:, None], albedo, rtol=0.01)


def test_ombre_portee(tmp_path):
    """Un écran entre la lampe et le carré éteint les points qu'il couvre."""
    _ecrire(tmp_path / "mat.btf")
    m = _carre()
    ecran = m.sommets * [0.2, 0.2, 1] + [0, 0, 100]
    faces = np.concatenate([m.faces, m.faces + 4])
    double = btf2012.Maillage(np.concatenate([m.sommets, ecran]), np.concatenate([m.uv, m.uv]), m.normales, faces, faces,
                              np.zeros_like(faces))
    camera = (np.array([[400.0, 0, 39.5], [0, 400, 39.5], [0, 0, 1]]), np.diag([1.0, -1, -1]), np.array([0.0, 0, 600]))
    evaluateur = btf2012.Evaluateur(btf2012.lire_btf(tmp_path / "mat.btf"))
    images, _ = btf2012.rendre(double, evaluateur, camera, (80, 80), np.array([[75.0, 0, 300], [-75.0, 0, 300]]))
    # l'écran de 20 mm, à 100 mm de haut, porte son ombre autour de x = -37,5 mm (colonne 15) puis de x = +37,5 mm
    a, b = images
    assert a[40, 15].sum() == 0 and a[40, 65].sum() > 0
    assert b[40, 65].sum() == 0 and b[40, 15].sum() > 0

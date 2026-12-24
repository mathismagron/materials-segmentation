import numpy as np

from affinite_contexte.lecture import axe_vertical


def _cameras(roulis=0.0):
    """Caméras sur une calotte autour d'un axe penché, un seul côté mieux couvert. Rend les poses et l'axe vrai."""
    h = np.random.default_rng(0)
    axe = np.array([0.2, -0.1, 1.0])
    axe /= np.linalg.norm(axe)
    e1 = np.cross(axe, [1.0, 0, 0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(axe, e1)
    R, C = [], []
    for _ in range(30):
        a, e = h.uniform(0, 4), np.radians(h.uniform(20, 70))  # tour incomplet : la moyenne des caméras penche
        c = 700 * (np.cos(e) * (np.cos(a) * e1 + np.sin(a) * e2) + np.sin(e) * axe)
        z = -c / np.linalg.norm(c)
        x = np.cross(z, axe)
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        r = roulis * h.uniform(-1, 1)
        R.append(np.stack([np.cos(r) * x + np.sin(r) * y, np.cos(r) * y - np.sin(r) * x, z], 1))
        C.append(c)
    return np.stack(R), np.stack(C), axe


def test_axe_vertical_tire_des_cameras():
    R, C, axe = _cameras()
    assert axe_vertical(R, C, np.zeros(3)) @ axe > 1 - 1e-9
    moyen = C.mean(0) / np.linalg.norm(C.mean(0))
    assert np.degrees(np.arccos(moyen @ axe)) > 5  # l'ancienne règle se trompe ici
    R, C, axe = _cameras(roulis=0.25)  # jusqu'à 14 degrés de roulis, comme sur un vrai bras
    assert np.degrees(np.arccos(axe_vertical(R, C, np.zeros(3)) @ axe)) < 3


def test_cameras_qui_tournent_sur_elles_memes():
    """Sans horizontale commune, on revient à la moyenne des caméras."""
    R, C, _ = _cameras(roulis=3.0)
    assert np.allclose(axe_vertical(R, C, np.zeros(3)), C.mean(0) / np.linalg.norm(C.mean(0)))

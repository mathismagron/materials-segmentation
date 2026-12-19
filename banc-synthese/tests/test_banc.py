import numpy as np

from banc.commun import normer
from banc.scenes import couper, sphere
from banc.verifier import Cam, cache_par_plateau


def test_coupe_sans_face_a_cheval():
    v, f, centre = sphere(np.zeros(3), np.array([0.0, 0.0, 1.0]), 50.0, subdivisions=4)
    n = normer(np.array([0.3, 0.1, 1.0]))
    v, f, cote = couper(v, f, centre, n)
    hauteur = (v[f] - centre) @ n
    assert np.all(hauteur[cote] >= -1e-6)
    assert np.all(hauteur[~cote] <= 1e-6)
    assert 0.4 < cote.mean() < 0.6


def test_decalage_du_centre_optique():
    pp = (-3.07, -7.9)
    largeur, hauteur = 1196, 797
    desc = {"camera": {"largeur": largeur, "hauteur": hauteur, "focale_mm": 41.8, "capteur_mm": 36.0,
                       "shift_x": -(pp[0] + 0.5) / largeur, "shift_y": (pp[1] + 0.5) / largeur},
            "poses": [{"R": np.eye(3).tolist(), "C": [0.0, 0.0, 0.0]}]}
    cam = Cam(desc)
    assert np.isclose(cam.cx, largeur / 2 + pp[0])
    assert np.isclose(cam.cy, hauteur / 2 + pp[1])


def test_plateau_cache_une_led_basse():
    desc = {"plateau": {"centre": [0.0, 0.0, 0.0], "axe": [0.0, 0.0, 1.0], "rayon": 100.0}}

    class C:
        R = np.eye(3)[None]
        C = np.zeros((1, 3))

    leds = {"position": np.array([[0.0, 0.0, -50.0], [0.0, 0.0, 50.0], [500.0, 0.0, -1.0]])}
    P = np.array([[0.0, 0.0, 10.0]])
    cache = cache_par_plateau(desc, C, leds, 0, P)
    assert cache.tolist() == [[True, False, False]]

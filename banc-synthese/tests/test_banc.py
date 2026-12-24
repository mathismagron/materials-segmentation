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


def test_materiau_sous_verre(tmp_path):
    import json
    from PIL import Image
    from banc.finaliser import ecrire_materiau_sous_verre

    # Caméra en (0, 0, 0) regardant vers +z (R = W = diag(1, -1, -1) -> après W dans lire_sfm, R = I, C = 0)
    sfm = {
        "intrinsics": [{"intrinsicId": "1", "width": "4", "height": "4", "focalLength": "36.0",
                        "sensorWidth": "36.0", "principalPoint": ["0.0", "0.0"]}],
        "poses": [{"poseId": "0", "pose": {"transform": {
            "rotation": ["1", "0", "0", "0", "-1", "0", "0", "0", "-1"],
            "center": ["0", "0", "0"],
        }}}],
        "views": [{"poseId": "0", "intrinsicId": "1", "path": "images/pose_00/lighting_00.exr"}],
    }
    mvps = tmp_path / "mvps" / "d4"
    mvps.mkdir(parents=True)
    (mvps / "sfm.json").write_text(json.dumps(sfm), encoding="utf-8")
    verite = tmp_path / "verite"
    vue = verite / "d4" / "pose_00"
    vue.mkdir(parents=True)
    # Matériau 1 = opaque, matériau 2 = verre. Pixels (y=1, x=1..2) = verre, reste = 0 ou 1
    mat_png = np.array([
        [0, 0, 0, 0],
        [0, 2, 2, 1],
        [0, 0, 0, 0],
        [0, 0, 0, 0],
    ], dtype=np.uint8)
    Image.fromarray(mat_png, mode="L").save(vue / "materiau.png")
    # Plan opaque qui couvre uniquement x < 0 (donc pixel x=1, cx=2 -> dx=-0.25) à z=10, pas x=2 (dx=0)
    sommets = np.array([
        [-5.0, -5.0, 10.0], [-0.5, -5.0, 10.0], [-0.5, 5.0, 10.0], [-5.0, 5.0, 10.0],
        [-5.0, -5.0, 5.0], [5.0, -5.0, 5.0], [5.0, 5.0, 5.0], [-5.0, 5.0, 5.0],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int32)
    g = {"sommets": sommets, "faces": faces, "materiau_face": np.array([0, 0, 1, 1], dtype=np.int32)}
    desc = {"tier": "d4", "verite_par_tier": True,
            "materiaux": [{"nom": "cadran", "verre": False}, {"nom": "verre", "verre": True}]}
    ecrire_materiau_sous_verre(tmp_path, verite, desc, g, [0])
    sous = np.asarray(Image.open(vue / "materiau_sous_verre.png"))
    assert sous[1, 1] == 1  # derrière le verre : cadran
    assert sous[1, 2] == 0  # derrière le verre : vide
    assert sous[1, 3] == 1  # hors verre : inchangé
    assert sous[0, 0] == 0

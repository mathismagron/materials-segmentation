import io
import struct
import zipfile

import numpy as np
import trimesh

from donnees import bonn2011


def zip64(contenus):
    """Petit ZIP dont le sommaire est réécrit comme dans les archives de plus de 4 Go : positions et tailles sur 64 bits."""
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        for nom, octets in contenus.items():
            z.writestr(nom, octets, zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(tampon) as z:
        infos, debut = z.infolist(), z.start_dir
    corps, table = tampon.getvalue()[:debut], b""
    for i in infos:
        extra = struct.pack("<HHQQQ", 1, 24, i.file_size, i.compress_size, i.header_offset)
        table += b"PK\x01\x02" + struct.pack("<HHHHHHIII", 45, 45, 0, i.compress_type, 0, 0, i.CRC, 0xFFFFFFFF, 0xFFFFFFFF)
        table += struct.pack("<HHHHHII", len(i.filename), len(extra), 0, 0, 0, 0, 0xFFFFFFFF) + i.filename.encode() + extra
    fin = b"PK\x06\x06" + struct.pack("<QHHIIQQQQ", 44, 45, 45, 0, 0, len(infos), len(infos), len(table), debut)
    localisateur = b"PK\x06\x07" + struct.pack("<IQI", 0, debut + len(table), 1)
    return corps + table + fin + localisateur + b"PK\x05\x06" + b"\0" * 18


def test_lecture_partielle_d_un_zip64():
    contenus = {"appearance/cl001_cv002_pl0.00_pv0.00_tl0.00_tv0.00.exr": b"photo" * 400, "vide.txt": b"x"}
    octets = zip64(contenus)

    def lire(debut, taille):
        return octets[debut:debut + taille]

    sommaire = bonn2011.sommaire(octets[-200:], lire)
    assert set(sommaire) == set(contenus)
    for nom, attendu in contenus.items():
        assert bonn2011.extraire(lire, *sommaire[nom]) == attendu


XML = """<measurement zoom="5"><cameras><camconfig camera="7"><calib3d>
<zoom zoom="4">0 0 0 0 OpenCV 1 0 1 0 1 1 0 0 1 0 0 0 0 0 0 1 0 0 0</zoom>
<zoom zoom="5">0 0 0 0
 OpenCV 6500 0 2000
 0 6500 1500
 0 0 1
 0 0 0 0
 1 2 60
 0 0 1.5707963267948966</zoom></calib3d></camconfig></cameras></measurement>"""


def test_camera_au_bon_zoom_et_en_mm():
    cam = bonn2011.cameras(XML)[7]
    assert cam["K"][0, 0] == 6500
    # Convention d'OpenCV : un point du monde X (cm) se voit en R X + t. Ici, en mm, par (X - C) @ R.
    X = np.array([3.0, -1.0, 4.0])
    attendu = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]]) @ X + [1, 2, 60]
    assert np.allclose((X * 10 - cam["C"]) @ cam["R"], attendu * 10)
    # Le flash est à côté de l'objectif, à quelques centimètres.
    assert np.isclose(np.linalg.norm(cam["flash"] - cam["C"]), np.linalg.norm(bonn2011.FLASH) * 10)


def test_silhouette_et_photo_reduite_restent_alignees():
    boite = trimesh.creation.box(extents=(100, 60, 40))
    cam = {**bonn2011.cameras(XML)[7], "C": np.array([0, 0, -560.0]), "R": np.eye(3)}
    masque, cadre, K = bonn2011.decrire(boite, cam)
    # Un coin de la boîte, projeté dans la photo entière, tombe au même endroit dans la photo réduite et recadrée.
    x, y, z = np.array([-50, -30, -20.0]) - cam["C"]
    u, v = cam["K"][0, 0] * x / z + cam["K"][0, 2], cam["K"][1, 1] * y / z + cam["K"][1, 2]
    u2, v2 = K[0, 0] * x / z + K[0, 2], K[1, 1] * y / z + K[1, 2]
    assert np.isclose((u - 0.5) / 2 - cadre[1].start, u2) and np.isclose((v - 0.5) / 2 - cadre[0].start, v2)
    lignes, colonnes = np.nonzero(masque)
    assert abs(colonnes.min() - u2) <= 1 and abs(lignes.min() - v2) <= 1
    image = np.zeros((3000, 4000, 1))
    image[int(np.ceil(v)):, int(np.ceil(u)):] = 1
    reduite = bonn2011.reduire(image)[cadre][..., 0]
    assert reduite.shape == masque.shape and reduite[lignes.min() + 1, colonnes.min() + 1] == 1
    assert reduite[lignes.min() - 2, colonnes.min() + 5] == 0


def test_flashs_repartis_du_plus_proche_au_plus_ecarte():
    angles = np.radians(np.arange(0, 180, 10))
    cams = {i: {"flash": 600 * np.array([np.sin(a), 0, np.cos(a)]), "C": 600 * np.array([np.sin(a), 0, np.cos(a)])}
            for i, a in enumerate(angles)}
    choix = bonn2011.choisir_flashs(cams[0], cams, list(cams), np.zeros(3), 5)
    assert choix[0] == 0 and choix == sorted(choix) and max(choix) == 8 and len(set(choix)) == 5

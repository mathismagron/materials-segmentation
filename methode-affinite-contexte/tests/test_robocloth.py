"""RoboCloth sans réseau : lecture du tar par morceaux, redressement, lampe après rotation, montages relus par la tête à plusieurs lampes."""

import io
import json
import math
import tarfile

import cv2
import numpy as np
import pytest

from labo import robocloth as rc
from labo import tete_lampes as tl

INTR = {"width": 640, "height": 480, "focal_length": 2000.0, "cx": 320.0, "cy": 240.0, "distortion": -0.3}
CENTRE = np.array([0.16, -0.11, -0.06])


@pytest.mark.parametrize("format", [tarfile.PAX_FORMAT, tarfile.USTAR_FORMAT])
def test_lecture_du_tar_par_morceaux(format):
    h = np.random.default_rng(0)
    contenus = {f"hdr/scan-{i:04d}.png": h.bytes(int(h.integers(1, 3000))) for i in range(5)}
    t = io.BytesIO()
    with tarfile.open(fileobj=t, mode="w", format=format) as f:
        for nom, c in contenus.items():
            info = tarfile.TarInfo(nom)
            info.size, info.mtime = len(c), 1.5  # une date à virgule force l'en-tête étendu PAX
            f.addfile(info, io.BytesIO(c))
    octets, lus = t.getvalue(), []

    def lire(a, n):
        lus.append(n)
        return octets[a : a + n]

    index = rc.parcourir(lire, len(octets))
    for nom, c in contenus.items():
        debut, n = index[nom.split("/")[1]]
        assert octets[debut : debut + n] == c and index[nom] == [debut, n]
    assert set(lus) == {512}  # les en-têtes seulement


def texture(x, y):
    """Sur le plan de l'échantillon (mètres depuis le centre) : une grille qui n'a aucune symétrie."""
    return 0.2 + 0.15 * np.sin(2 * math.pi * x / 0.012) * np.sin(2 * math.pi * y / 0.017) + 0.3 * ((x > 0.005) & (y > 0.01))


def photo(pose):
    """La photo qu'une caméra ferait du plan texturé : chaque pixel est suivi jusqu'au plan, avec la distorsion."""
    u, v = np.meshgrid(np.arange(INTR["width"]) + 0.5, np.arange(INTR["height"]) + 0.5)
    d = np.stack([(u - INTR["cx"]) / INTR["focal_length"], (v - INTR["cy"]) / INTR["focal_length"]], -1)
    d = d * (1 + INTR["distortion"] * (d**2).sum(-1, keepdims=True))
    rayon = np.stack([d[..., 0], -d[..., 1], -np.ones_like(u)], -1) @ pose["R"].T
    P = pose["C"] + rayon * ((CENTRE[2] - pose["C"][2]) / rayon[..., 2:])
    g = texture(P[..., 0] - CENTRE[0], P[..., 1] - CENTRE[1])
    return (20000 * np.repeat(g[..., None], 3, -1)).astype(np.uint16)


def pose_inclinee():
    R = rc.rotation(np.array([1.0, 0, 0]), 20) @ rc.rotation(np.array([0, 0, 1.0]), 15)
    return {"C": CENTRE + 0.4 * R[:, 2], "R": R, "L": CENTRE + np.array([0.1, 0.05, 0.4]), "axe": np.array([0, 0, -1.0])}


def test_redressement(monkeypatch):
    monkeypatch.setattr(rc, "CCM", np.eye(3, dtype=np.float32))
    monkeypatch.setattr(rc, "eclairement", lambda P, pose, table: np.ones(P.shape[:2]))
    monkeypatch.setattr(rc, "AIRE_LED", 1.0)
    pose, cote = pose_inclinee(), 0.05
    png = cv2.imencode(".png", photo(pose))[1].tobytes()
    r = rc.redresser(png, pose, CENTRE, cote, INTR, {}, 20000.0)
    n = round(cote * 1000 / rc.MM)
    P = rc.carre(CENTRE, cote, n)
    voulu = texture(P[..., 0] - CENTRE[0], P[..., 1] - CENTRE[1])
    assert r.shape == (n, n, 3) and np.abs(r[..., 0] - voulu).mean() < 0.01
    assert np.abs(r[..., 0] - voulu[::-1]).mean() > 0.05  # ni retourné
    assert np.abs(r[..., 0] - voulu.T).mean() > 0.05  # ni tourné


def test_recalage():
    h = np.random.default_rng(0)
    x = np.repeat(rc.flou(h.random((256, 256)).astype(np.float32), 2)[..., None], 3, -1)
    decale = cv2.warpAffine(x, np.float32([[1, 0, 5], [0, 1, -3]]), (256, 256), borderMode=cv2.BORDER_REFLECT)
    y, d, c = rc.recaler(decale, rc.trame(x))
    assert c > 0.9 and np.abs(np.array(d) - [-5, 3]).max() < 0.5 or np.abs(np.array(d) - [5, -3]).max() < 0.5
    assert np.abs(y[20:-20, 20:-20] - x[20:-20, 20:-20]).mean() < 0.2 * np.abs(decale - x)[20:-20, 20:-20].mean()


def test_la_lampe_tourne_avec_la_piece():
    a = np.radians([0, 90, 180, 270])
    lampes = np.stack([np.cos(a), np.sin(a), np.ones(4)], 1) / math.sqrt(2)
    a_droite = lampes[0]
    assert rc.choisir_lampe(lampes, a_droite, 0) == 0
    assert rc.choisir_lampe(lampes, a_droite, math.pi / 2) == 3  # pièce tournée d'un quart de tour : il fallait une lampe venant du bas
    # et l'image suit : une marque à droite dans la texture se retrouve en haut après un quart de tour
    t = np.zeros((64, 64, 3), np.float32)
    t[28:36, 44:52] = 1
    y, x = np.mgrid[-32:32, -32:32].astype(np.float32)
    v = rc.plaquer(t, x, y, math.pi / 2, (32, 32))[..., 0]
    ys, xs = np.nonzero(v > 0.5)
    assert ys.mean() < 24 and abs(xs.mean() - 32) < 3


def test_texture_periodique_sans_couture():
    x = np.tile(np.linspace(0, 1, 100, dtype=np.float32)[None], (80, 1))
    y = rc.periodique(x, 20)
    assert y.shape == (60, 80) and np.abs(y[:, -1] - y[:, 0]).max() < 0.05  # le saut de 1 entre les bords a disparu


def tissu(chemin, graine, teinte, k=8):
    h = np.random.default_rng(graine)
    cos = np.linspace(0.3, 0.95, k)
    az = np.arange(k) * 2.4
    lampes = np.stack([np.sqrt(1 - cos**2) * np.cos(az), np.sqrt(1 - cos**2) * np.sin(az), cos], 1)
    fond = cv2.resize(h.random((300 // (graine + 2), 300 // (graine + 2))).astype(np.float32), (300, 300))
    rectes = [np.ascontiguousarray((0.6 + 0.8 * np.roll(fond, j % 2, 1))[..., None] * np.float32(teinte) * c / math.pi, np.float32) for j, c in enumerate(cos)]
    np.savez(chemin, **rc.preparer(rectes, lampes))


def test_recoloration():
    x = np.float32([[[0.6, 0.02, 0.03], [0.9, 0.04, 0.05]]])  # un rouge vif et son reflet
    m = np.float32([0.6, 0.02, 0.03])
    blanc = np.float32([0.7, 0.69, 0.66])
    y = rc.recolorer(x, 1.0, m, blanc)
    assert np.allclose(y[0, 0], blanc, atol=1e-3) and np.ptp(y[0, 1] / blanc) < 0.05  # le reflet ne vire pas au turquoise


def test_montages_relus_par_la_tete(tmp_path):
    D = tmp_path / "tissus"
    D.mkdir()
    for i, teinte in enumerate([(0.5, 0.1, 0.1), (0.6, 0.6, 0.55), (0.05, 0.05, 0.08), (0.2, 0.4, 0.3)]):
        tissu(D / f"{i + 3}.npz", i, teinte)
    rc.monter(D, tmp_path / "sortie", n=3, lampes=6, graine=2, fils=2)
    liste = json.loads((tmp_path / "sortie/liste.json").read_text())
    assert [x["id"] for x in liste] == ["60000_0", "60001_0", "60002_0"] and all(x["matieres"] > 1 for x in liste)
    with np.load(liste[0]["fichier"]) as z:
        assert {f"i{j}" for j in range(7)} | {"m", "pas", "lampes"} <= set(z.files) and 0.2 <= float(z["pas"]) <= 0.6 and z["m"].dtype == np.uint8
        ims = [cv2.imdecode(z[f"i{j}"], 1) for j in range(7)]
        m = z["m"]
    assert all(i.shape[:2] == m.shape for i in ims) and abs(ims[0][m == 0].astype(float) - 128).mean() < 2
    assert (m.max() >= 2) and m.max() <= 4
    avant = rc.montage(np.random.default_rng((2, 60000)), sorted(str(f) for f in D.glob("*.npz")), np.zeros((4, 4), bool), 6)
    assert np.array_equal(avant["m"], m)  # même graine, même montage
    a = tl.argparse.Namespace(simulees=[tmp_path / "sortie/liste.json"], photos=None, dumas=None, part=1.0, part_dumas=0.0, pas=2, lot=2, graine=1)
    ordre, n, *_ = tl.ordre_de(a, np.random.default_rng(0))
    toiles, base, ou, e, c, _ = tl.Melange(ordre, 320, 16, 64, 5)[0]
    assert n == 3 and toiles.shape[1:] == (3, 320, 320) and len(base) == len(toiles) and c.max() >= 1000


def test_tissus_trop_proches_jamais_ensemble():
    S = [[0, 0, 0], [0.01, 0, 0], [1, 1, 1], [2, 0, 1]]
    proche, _ = rc.proches(S)
    assert proche[0, 1] and not proche[0, 2]
    for g in range(30):
        pris = rc.choisir_tissus(np.random.default_rng(g), proche, 4)
        assert not {0, 1} <= set(pris) and len(pris) == 3


def test_telecharger_de_bout_en_bout(tmp_path):
    """Un faux dépôt : deux tissus, l'un d'entraînement, l'autre de contrôle. La reprise ne relit rien."""
    scan, cams, contenu = [], [], {}
    for i in range(6):
        R = rc.rotation(np.array([1.0, 0, 0]), 3 * i)
        cams.append({"camera_id": i, "position": list(1000 * (CENTRE + 0.4 * R[:, 2])), "rotation_matrix": R.tolist()})
        G = np.eye(3)
        L = CENTRE + np.array([0.15 * math.cos(i), 0.15 * math.sin(i), 0.3])
        brut = np.linalg.solve(rc.B2_B1[:, :3], L - rc.B2_B1[:, 3]) - rc.T_L2G
        scan.append({"filename": f"p{i}.png", "camera_id": i, "light_id": i, "position_light": list(1000 * brut), "rotation_matrix_light": G.tolist(), "turn_angle": 0.0})
        contenu[f"p{i}.png"] = cv2.imencode(".png", photo({"C": CENTRE + 0.4 * R[:, 2], "R": R}))[1].tobytes()
    intr = {**INTR}
    tailles = [{"id_start": 0, "id_end": 9, "width": 0.05, "length": 0.05}]
    fichiers = {"globals/training_list_500.txt": b"1\n", "globals/test_list_500.txt": b"2\n", "globals/camera_factor.json": {"camera_factor_segments": [{"id_start": 0, "id_end": 9, "factor": 2}]},
                "globals/sample_size.json": {"sample_sizes": tailles}, "globals/emitter_calibration.json": {"data": {"0.5": 1.0, "89.5": 0.5}}}

    class Faux:
        plages = 0

        def fichier(self, f):
            if f in fichiers:
                v = fichiers[f]
            else:
                v = {"scan_log.json": scan, "rotated_camera.json": cams, "hdr_crop_bboxes.json": {"intrinsics": intr}, "bbox.json": {"bbox_center": list(CENTRE)}}[f.rsplit("/", 1)[1]]
            return v if isinstance(v, bytes) else json.dumps(v).encode()

        def index(self, mid):
            return {nom: [i, len(c)] for i, (nom, c) in enumerate(contenu.items())}

        def plage(self, mid, a, n):
            self.plages += 1
            return list(contenu.values())[a]

    s = Faux()
    assert rc.telecharger(tmp_path, "1,2", photos=4, fils=2, source=s) == []
    assert (tmp_path / "1.npz").exists() and (tmp_path / "controle/2.npz").exists() and s.plages == 8
    with np.load(tmp_path / "1.npz") as z:
        assert z["lampes"].shape == (4, 3) and (z["lampes"][:, 2] > 0.5).all() and {"base", "i4", "albedo", "signature"} <= set(z.files)
    rc.telecharger(tmp_path, "1-2", photos=4, fils=2, source=s)
    assert s.plages == 8


def test_les_coloris_d_une_etoffe_portent_la_meme_etiquette():
    """E165 : 0, 1 et 2 sont trois coloris d'une étoffe, 3 et 4 deux autres. Le couple douteux (3, 4) ne paraît jamais ensemble, et une étoffe ne revient pas deux fois."""
    etoffe, douteux = np.array([0, 0, 0, 1, 2, 3]), np.zeros((6, 6), bool)
    douteux[3, 4] = douteux[4, 3] = True
    vus = 0
    for g in range(60):
        q = rc.choisir_etoffes(np.random.default_rng(g), etoffe, douteux, 3)
        e = [{int(etoffe[i]) for i in p} for p in q]
        assert all(len(x) == 1 for x in e) and len(set.union(*e)) == len(q) and not {1, 2} <= set.union(*e)
        assert all(len(set(p)) == len(p) for p in q)
        vus += any(len(p) > 1 for p in q)
    assert vus > 30


def test_un_montage_de_voisins_prend_les_tissus_confondus():
    from labo.robocloth import choisir_voisins

    rng = np.random.default_rng(0)
    cotes = np.full((12, 12), -5.0)
    cotes[:4, :4] = 2.0  # quatre tissus que la tête confond
    proche = np.zeros((12, 12), bool)
    proche[0, 1] = proche[1, 0] = True  # et deux qui sont peut-être le même
    for _ in range(30):
        pris = choisir_voisins(rng, proche, cotes, 3, parmi=2)
        assert len(set(pris)) == 3 and not {0, 1} <= set(pris)
        if pris[0] < 4:
            assert sum(p < 4 for p in pris) >= 2  # le troisième se tire parmi les deux plus proches qui restent

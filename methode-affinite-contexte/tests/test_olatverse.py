"""OLATverse : deux faux objets au format supposé (une sphère blanche, une sphère colorée, cinq vues, 60 lampes) passent par toutes les commandes."""

import json
import shutil

import numpy as np
import pytest
from PIL import Image

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.lecture import charger_scene
from labo.reel import olatverse as V

BANC, RAYON_BANC = np.array([0.606, 1.551, 0.536]), 1.707  # m
CENTRE, RAYON = BANC * 1000 + [20.0, -30.0, 10.0], 100.0   # mm
TAILLE, N = (300, 220), 60
VUES = {"Cam01": (0, 0.1), "Cam02": (1, 0.4), "Cam03": (2.2, -0.2), "Cam05": (3.4, 0.6), "Cam07": (4.9, 0.2)}  # azimut et hauteur. Cam07 est polarisée
COULEUR = np.array([0.5, 0.3, 0.15])
BLANC = np.array([0.20, 0.30, 0.16])  # verdâtre, comme les vraies photos
GAINS = 1 + 0.25 * np.sin(np.arange(N) * 2.4)
# Un AVIF 8 bits se relit à une unité près, soit 1 à 3 % en linéaire : les tolérances en couleur viennent surtout de là
CLARTE = {"Cam01": 1.0, "Cam02": 1.1, "Cam03": 0.9, "Cam05": 1.0, "Cam07": 0.4}


def _lampes():
    i = np.arange(N)
    y = 1 - 1.85 * (i + 0.5) / N
    phi = i * np.pi * (3 - 5**0.5)
    return BANC + RAYON_BANC * np.stack([np.sqrt(1 - y**2) * np.cos(phi), y, np.sqrt(1 - y**2) * np.sin(phi)], 1)


def _camera(azimut, hauteur):
    """Matrice de la caméra au monde, axes d'OpenGL, en mètres."""
    u = np.array([np.cos(hauteur) * np.cos(azimut), np.sin(hauteur), np.cos(hauteur) * np.sin(azimut)])
    x = np.cross([0, 1.0, 0], u)
    x /= np.linalg.norm(x)
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = np.stack([x, np.cross(u, x), u], 1), CENTRE / 1000 + 1.5 * u
    return M


def _srgb(x):
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)


def _fabriquer(base, nom, couleur):
    d = base / "olatverse/brut/OLATverse_Tr0001-0070" / nom
    for x in ("mask", "pbr", "masked_olat"):
        (d / x).mkdir(parents=True)
    h, w = TAILLE
    K, lampes, trames = np.array([[1000.0, 0, 108], [0, 1000, 155], [0, 0, 1]]), _lampes() * 1000, []
    y, x = np.mgrid[:h, :w]
    for v, angles in VUES.items():
        M = _camera(*angles)
        trames.append({"cam_idx": v, "transform_matrix": M.tolist(), "camera_intrinsics": K.tolist()})
        C = M[:3, 3] * 1000 - CENTRE
        r = np.stack([x.ravel(), y.ravel(), np.ones(h * w)], 1) @ np.linalg.inv(K).T @ (M[:3, :3] * [1, -1, -1]).T
        r /= np.linalg.norm(r, axis=1, keepdims=True)
        b = r @ C
        delta = b**2 - (C @ C - RAYON**2)
        m = delta > 0
        P = C + r[m] * (-b[m] - np.sqrt(delta[m]))[:, None]
        Image.fromarray((m.reshape(h, w) * 255).astype(np.uint8)).save(d / "mask" / f"{v}.png")
        (d / "masked_olat" / v).mkdir()
        vers = lampes[:, None] - CENTRE - P
        n = np.linalg.norm(vers, axis=2)
        olat = np.maximum((vers * P / RAYON).sum(2) / n, 0) * (V.REFERENCE / n) ** 2 * GAINS[:, None]
        olat = olat[..., None] * couleur * BLANC * CLARTE[v]
        pleines, total = V.pleine_lumiere()
        for k in range(total):
            j = [i for i in range(N) if V.numero(i) == k]
            lin = olat[j[0]] if j else olat.sum(0) * 0.06 if k in pleines else olat[:20].sum(0) * 0.02
            im = np.zeros((h * w, 3), np.uint8)
            im[m] = np.clip(np.round(255 * _srgb(2 * lin)), 0, 255)
            Image.fromarray(im.reshape(h, w, 3)).save(d / "masked_olat" / v / f"{nom}.{k:06d}.avif", quality=100, speed=10, subsampling="4:4:4")
    (d / "all_cam.json").write_text(json.dumps({"frames": trames}))
    return d


class _Sphere:
    """Lancer de rayons exact sur la sphère que dessine le maillage lu, car embreex est absent sur ARM."""

    def __init__(self, sommets, faces):
        self.sommets, self.faces = sommets, faces
        self.c = sommets.astype(float).mean(0)
        self.r = np.linalg.norm(sommets - self.c, axis=1).mean()

    def _toucher(self, o, d):
        o = o - self.c
        b = (o * d).sum(1)
        delta = b**2 - (o * o).sum(1) + self.r**2
        t = -b - np.sqrt(np.maximum(delta, 0))
        return np.where((delta > 0) & (t > 1e-3), t, np.inf)

    def premier(self, o, d):
        """La « face » est ici le rang du rayon, ce qui suffit à retrouver la normale du point touché."""
        t = self._toucher(o, d)
        self.points = o + d * np.where(np.isfinite(t), t, 0)[:, None]
        return np.where(np.isfinite(t), np.arange(len(t)), -1), t

    def occulte(self, o, d, distances):
        return self._toucher(o, d) < distances

    def normales(self, faces):
        return (self.points[faces] - self.c) / self.r


@pytest.fixture(scope="module")
def jeu(tmp_path_factory):
    """Les constantes du vrai jeu réduites, deux objets, et l'étalonnage sur le blanc."""
    mp = pytest.MonkeyPatch()
    base = tmp_path_factory.mktemp("donnees")
    mp.setenv("MATERIALS_SEG_DATA", str(base))
    for nom, x in (("TAILLE", TAILLE), ("N_LAMPES", N), ("N_VUES", len(VUES)), ("TRAPPE", {4, 11})):
        mp.setattr(V, nom, x)
    (base / "olatverse/shared").mkdir(parents=True)
    trames = [{"file_path": f"obj_id.{V.numero(j):06d}", "light_idx": j, "pl_intensity": [1, 1, 1], "pl_pos": p.tolist()} for j, p in enumerate(_lampes())]
    (base / "olatverse/shared/all_lights.json").write_text(json.dumps({"frames": trames * 2}))
    _fabriquer(base, "data-000000-C001", np.full(3, V.ALBEDO_BLANC))
    _fabriquer(base, "data-000000-C002", COULEUR)
    V.etalonner("data-000000-C001", q=3)
    yield base
    mp.undo()


def _maillage(chemin, rayon=RAYON, centre=CENTRE, unite=1.0):
    import trimesh

    m = trimesh.creation.icosphere(subdivisions=5, radius=rayon)
    m.apply_translation(centre)
    m.apply_scale(unite)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    m.export(chemin)
    return chemin


def test_numeros_du_vrai_jeu():
    """Les correspondances que donne le README du jeu."""
    assert [V.numero(j) for j in (0, 1, 19, 20, 329, 330)] == [15, 16, 35, 36, 360, 361]
    pleines, total = V.pleine_lumiere()
    assert total == 363 and len(pleines) == 18 and {14, 34, 55, 362} <= set(pleines)
    assert len(V.TRAPPE) == 21 and len(V.POLARISEES) == 5


def test_inspecter(jeu, capsys):
    bilan = V.inspecter("data-000000-C002")
    assert all(ok for ok, _ in bilan), capsys.readouterr().out
    assert len(bilan) >= 9


def test_inspecter_voit_les_lampes_deplacees(jeu, monkeypatch):
    """Lampes en miroir, puis décalées d'un rang : c'est dit, pas avalé."""
    vraies = V.lire_lampes()
    P = vraies[0].copy()
    P[:, 0] = 2 * vraies[1][0] - P[:, 0]
    for fausses in (P, np.roll(vraies[0], 1, axis=0)):
        monkeypatch.setattr(V, "lire_lampes", lambda f=None, x=fausses: (x, *vraies[1:]))
        assert any(not ok and t.startswith("place des lampes") for ok, t in V.inspecter("data-000000-C002"))


def test_repere_des_cameras(jeu, tmp_path):
    """Une autre convention est refusée, et l'erreur dit laquelle prendre."""
    d = tmp_path / "x"
    shutil.copytree(V.brut("data-000000-C002") / "mask", d / "mask")
    contenu = json.loads((V.brut("data-000000-C002") / "all_cam.json").read_text())
    justes = V.Objet("data-000000-C002").cams
    for repere in ("monde_opencv", "camera_opengl", "camera_opencv"):
        autre = json.loads(json.dumps(contenu))
        for t in autre["frames"]:
            M = np.array(t["transform_matrix"]) @ np.diag([1, -1, -1, 1] if repere.endswith("opencv") else [1, 1, 1, 1])
            t["transform_matrix"] = (np.linalg.inv(M) if repere.startswith("camera") else M).tolist()
        (d / "all_cam.json").write_text(json.dumps(autre))
        with pytest.raises(ValueError, match=repere):
            V.lire_cameras(d, BANC * 1000, RAYON_BANC * 1000)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(V, "REPERE", repere)
            for v, (_, R, C) in V.lire_cameras(d, BANC * 1000, RAYON_BANC * 1000).items():
                assert np.allclose(R, justes[v][1]) and np.allclose(C, justes[v][2])
    with pytest.raises(ValueError, match="K inattendu"):
        V.lire_K([[1000, 0, 155 * 1.3], [0, 1000, 60], [0, 0, 1]])
    assert np.allclose(V.lire_K([108, 155, 1000, 1000]), [[1000, 0, 108], [0, 1000, 155], [0, 0, 1]])


def test_etalon(jeu):
    gains, vu, blancs, _ = V.lire_etalon()
    assert vu.sum() > 0.8 * N and "Cam07" not in blancs
    rapport = gains[vu] / GAINS[vu]
    assert np.std(rapport / np.median(rapport)) < 0.05 < np.std(GAINS)
    for v, b in blancs.items():
        assert np.allclose(b * np.median(rapport), BLANC * CLARTE[v], rtol=0.08), v


def test_choisir_lampes(jeu):
    ob = V.Objet("data-000000-C002")
    dire = lambda x: x / np.linalg.norm(x, axis=-1, keepdims=True)
    for v in ob.vues:
        C = ob.cams[v][2]
        angle = np.degrees(np.arccos(dire(ob.lampes - ob.centre) @ dire(C - ob.centre)))
        bas = np.degrees(np.arcsin(dire(ob.lampes - ob.centre)[:, 1]))
        choix = V.choisir_lampes(ob.lampes, C, ob.centre, 8)
        assert len(set(choix)) == 8 and not V.TRAPPE & set(choix) and bas[choix].min() > V.SOUS
        assert angle[choix].max() <= V.ANGLE and angle[choix].max() > 40  # réparties, pas tassées
        nombreux = V.choisir_lampes(ob.lampes, C, ob.centre, 40)  # plus qu'il n'y en a près de la caméra : les plus proches complètent
        permises = [j for j in range(N) if j not in V.TRAPPE and bas[j] > V.SOUS]
        assert set(nombreux) == set(np.array(permises)[np.argsort(angle[permises])[:40]])


@pytest.mark.parametrize("unite", [1.0, 0.001])
def test_convertir_puis_lire(jeu, tmp_path, monkeypatch, unite):
    """La scène lue par la chaîne redonne la forme et la couleur de la sphère, que le maillage soit en millimètres ou en mètres."""
    sortie = V.convertir("data-000000-C002", _maillage(tmp_path / "m.ply", unite=unite), lampes=10)
    contenu = json.loads((sortie / "objet.json").read_text())
    assert [p["nom"] for p in contenu["poses"]] == ["Cam01", "Cam02", "Cam03", "Cam05"]
    monkeypatch.setattr("labo.reel.bonn.lancer_de_rayons", _Sphere)
    scene = charger_scene("olatverse", "data-000000-C002", "d8")
    assert np.allclose(scene.centre, CENTRE, atol=0.01) and len(scene.leds["I0"]) == 10 and scene.coupe
    for k in scene.poses:
        m = scene.masque(k)
        y, x = np.nonzero(m)
        d = scene.directions(k, x, y)
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        face, t = scene.rayons.premier(np.broadcast_to(scene.C[k], d.shape), d)
        assert (face >= 0).mean() > 0.99
        y, x, P = y[face >= 0], x[face >= 0], scene.C[k] + d[face >= 0] * t[face >= 0, None]
        u, r, z = scene.projeter(k, P)
        assert np.abs(u - x).max() < 1e-6 and np.abs(r - y).max() < 1e-6 and z.min() > 0
        normale = (P - CENTRE) / RAYON
        pile, brut = scene.pile(k, (0, m.shape[0], 0, m.shape[1]))
        Y = pile[:, y, x] / echelle_rvb().astype(np.float32)
        lampes, _ = scene.leds_monde(k)
        albedos = []
        for j, s in enumerate(lampes):
            vers = s - P
            n = np.linalg.norm(vers, axis=1)
            cos = (vers * normale).sum(1) / n
            bon = (cos > 0.4) & (brut[j, y, x] < 0.9)
            albedos.append(np.median(np.pi * Y[j, bon] / (scene.leds["I0"][j] * cos[bon] / n[bon] ** 2)[:, None], axis=0))
        assert np.allclose(np.median(albedos, axis=0), COULEUR, rtol=0.08), (k, np.median(albedos, axis=0))
        assert np.allclose(albedos, np.broadcast_to(COULEUR, (10, 3)), rtol=0.15), k  # chaque lampe à sa place et à son intensité


def test_pixels_coupes(jeu, tmp_path, monkeypatch):
    """Une photo saturée est signalée par le plafond du format, au lieu de passer pour une mesure."""
    d = tmp_path / "data-000000-C003"
    shutil.copytree(V.brut("data-000000-C002"), d)
    lampe = V.choisir_lampes(V.Objet(d).lampes, V.Objet(d).cams["Cam01"][2], V.Objet(d).centre, 10)[3]
    f = V.fichiers(d, "Cam01")[V.numero(lampe)]
    a = np.array(Image.open(f))
    a[130:180, 90:130] = 255
    Image.fromarray(a).save(f, quality=100, speed=10, subsampling="4:4:4")
    V.convertir(str(d), _maillage(tmp_path / "m.ply"), lampes=10)
    monkeypatch.setattr("labo.reel.bonn.lancer_de_rayons", _Sphere)
    scene = charger_scene("olatverse", d.name, "d8")
    _, brut = scene.pile(0, (0, *scene.taille(0)[:1], 0, scene.taille(0)[1]))
    parts = (brut[:, scene.masque(0)] > 0.99).mean(1)
    assert parts[3] > 0.1 and np.delete(parts, 3).max() < 0.01


def test_maillage_et_controle(jeu, tmp_path, monkeypatch):
    """Sans maillage, entrée de RNb-NeuS2 aux bonnes normales. Puis le contrôle accepte le bon maillage et refuse un trop petit."""
    with pytest.raises(FileNotFoundError, match="preparer_maillage"):
        V.trouver_maillage(V.Objet("data-000000-C002"))
    sortie = V.preparer_maillage("data-000000-C002", q=1, lampes=30)
    cams = np.load(sortie / "cameras.npz")
    assert len(cams.files) == 8 and np.allclose(cams["scale_mat_0"][:3, 3], CENTRE, atol=3)
    assert len({Image.open(f).size for f in (sortie / "normal").iterdir()}) == 1
    _maillage(jeu / "olatverse/maillages/data-000000-C002.ply")
    monkeypatch.setattr("labo.reel.bonn.lancer_de_rayons", _Sphere)
    V.convertir("data-000000-C002", lampes=10)
    r = V.controler("data-000000-C002", planche=tmp_path / "p.png")
    assert not r["fautes"] and r["iou_pire"] > 0.97 and r["angle_median"] < 6 and (tmp_path / "p.png").stat().st_size, r
    assert abs(r["modele_mat"]["pente_log"] - 1) < 0.1 and r["modele_mat"]["correlation_mediane"] > 0.97
    V.convertir("data-000000-C002", _maillage(tmp_path / "petit.ply", rayon=0.85 * RAYON), lampes=10)
    assert any(f.startswith("silhouettes") for f in V.controler("data-000000-C002")["fautes"])
    with pytest.raises(ValueError, match="pas à la place"):
        V.convertir("data-000000-C002", _maillage(tmp_path / "loin.ply", centre=CENTRE + 500), lampes=10)
    (V.racine() / "data-000000-C002/verite").mkdir()
    import trimesh

    grossier = trimesh.creation.icosphere(subdivisions=3, radius=RAYON)
    grossier.apply_translation(CENTRE)
    grossier.export(tmp_path / "autre.ply")
    with pytest.raises(ValueError, match="déjà annoté"):
        V.convertir("data-000000-C002", tmp_path / "autre.ply", lampes=10)


def test_donnees_privees(jeu, tmp_path, monkeypatch):
    """Rien dans un dépôt git, et une chaussure scellée ne se convertit pas par mégarde."""
    (tmp_path / "depot/.git").mkdir(parents=True)
    with pytest.raises(PermissionError, match="dépôt git"):
        V.hors_depot(tmp_path / "depot/a/b.png")
    with pytest.raises(PermissionError, match="dépôt git"):
        V.hors_depot(V.__file__)
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path / "depot/donnees"))
    with pytest.raises(PermissionError, match="dépôt git"):
        V.sortie_de("data-000000-C002")
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    scellee = sorted(V.SCELLEES)[0]
    with pytest.raises(PermissionError, match="scellée"):
        V.sortie_de(scellee)
    assert V.sortie_de(scellee, preuve=True) == tmp_path / "olatverse_scelle" / scellee


if __name__ == "__main__":
    pytest.main([__file__, "-q"])

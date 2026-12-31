"""Le juge des chaussures, sans carte graphique : recettes, pièces, matières, photos, maillage reconstruit, format écrit et vérité, sur un cube à deux matières."""

import json

import numpy as np
import pytest
from PIL import Image

from labo import juge230 as J

COTE = 40.0


def _recette(**plus):
    return {"type": "running", "modele": {"fichier": "cube.glb", "titre": "Cube", "auteur": "moi", "licence": "CC0-1.0", "longueur": COTE, "arete": 6.0},
            "pieces": [["haut|*", "cuir/noir"], ["bas|*", "gomme/noir"], ["*", None]], "pieges": ["même noir"],
            "matieres": {"cuir": {"sur": "cuir", "r": 0.3, "couleurs": {"noir": [0.04, 0.04, 0.04]}, "tuile": ["cuir_lisse", 100, 30.0]},
                         "gomme": {"sur": "caoutchouc", "r": 0.7, "couleurs": {"noir": [0.04, 0.04, 0.04]}, "etat": ["poussiere", 101, 40.0, 0.5, "bas"]}}, **plus}


@pytest.fixture(scope="module")
def cube(tmp_path_factory):
    """Un cube de deux couches, et un objet de décor à retirer."""
    trimesh = pytest.importorskip("trimesh")
    s = trimesh.Scene()
    for nom, y in (("haut", 0.5), ("bas", -0.5), ("sol", -3.0)):
        m = trimesh.creation.box((2, 1, 2))
        m.apply_translation((0, y, 0))
        m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(name=nom))
        s.add_geometry(m, node_name=nom)
    f = tmp_path_factory.mktemp("j") / "cube.glb"
    s.export(f)
    return J.preparer(_recette(), f)


def _premier(z):
    """Lancer de rayons naïf : (origines, directions) -> face ou -1, distance."""
    A, B, C = (np.asarray(z["v"], float)[z["f"][:, k]] for k in range(3))
    e1, e2 = B - A, C - A

    def premier(o, d):
        o, d = np.asarray(o, float), np.asarray(d, float)
        I, T = np.full(len(o), -1), np.full(len(o), np.inf)
        for a in range(0, len(o), 4000):
            q, w = o[a:a + 4000, None], d[a:a + 4000, None]
            h = np.cross(w, e2[None])
            det = (h * e1).sum(-1)
            det = np.where(np.abs(det) < 1e-12, np.inf, det)
            s = q - A[None]
            u = (s * h).sum(-1) / det
            k = np.cross(s, e1[None])
            v, t = (w * k).sum(-1) / det, (e2 * k).sum(-1) / det
            t = np.where((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-6), t, np.inf)
            j = t.argmin(1)
            T[a:a + 4000] = t[np.arange(len(j)), j]
            I[a:a + 4000] = np.where(np.isfinite(T[a:a + 4000]), j, -1)
        return I, T

    return premier


def test_recettes_de_developpement():
    livre = J.lire_recettes()
    r = livre["chaussures"]
    assert sorted(r) == [f"c{k:02d}" for k in range(1, 13)]  # jamais une scellée dans le dépôt
    assert not J.fautes(r, set(), set())
    assert {x["etat"] for x in r.values()} == {"neuve", "portée", "usée"}
    for x in r.values():
        noms = J.etiquettes(x)[1]
        for couple in x["voisins"]:  # chaque explication parle de matières qui existent
            assert all(q in x["matieres"] for q in couple.split(" / ")), couple
        assert len(noms) == len(set(noms)) and J.entrees(x)
        for m in x["matieres"].values():
            assert all(t[1] >= 100 for t in (m.get("tuile"), m.get("etat")) if t)
            assert "mesuree" not in m or m["mesuree"].startswith("axf") or int(m["mesuree"][-2:]) % 2 == 0  # UBO2014 : les numéros pairs seulement


def test_controle_des_interdits(tmp_path):
    u = "0" * 31 + "1"
    bon = _recette()
    bon["matieres"] |= {k: {"couleurs": {"x": [0, 0, 0]}} for k in "abc"}
    bon["pieces"] = [[k, k + "/x"] for k in "abc"] + bon["pieces"]
    assert not J.fautes({"c01": bon}, set(), set())
    faux = json.loads(json.dumps(bon))
    faux["modele"] |= {"uid": u, "etiquettes": "sport Reebok_nano", "licence": "CC-BY-NC-4.0"}
    faux["matieres"]["a"]["mesuree"] = "leather01"
    texte = " ".join(J.fautes({"c01": faux, "c02": faux}, {u}, {"leather01"}))
    for mot in ("déjà appris", "même modèle", "licence", "marque interdite", "mesurée déjà apprise"):
        assert mot in texte
    assert "0 matières" not in texte and "2 matières" in " ".join(J.fautes({"c01": _recette()}, set(), set()))
    (tmp_path / "lot").mkdir()
    (tmp_path / "lot/recettes.jsonl").write_text(json.dumps({"n": 1, "source": u, "mats": [{"nom": "axf0001", "sorte": "mesuree"}, {"nom": "cuir", "sorte": "cuir"}]}) + "\n")
    assert u in J.modeles_appris(scenes=tmp_path) and J.matieres_apprises(tmp_path) == {"axf0001"}


def test_etiquettes_communes_et_incertaines():
    r = _recette()
    r["matieres"] = {"film": {"etiquette": "tpu"}, "fil": {"incertain": True}, "coque": {"etiquette": "tpu"}, "cuir": {}}
    de, noms = J.etiquettes(r)
    assert noms == ["tpu", "cuir"] and de == {"film": 1, "fil": 255, "coque": 1, "cuir": 2}
    with pytest.raises(ValueError):
        J.role_de("inconnu", [["a*", "x/y"]])


def test_preparer(cube):
    v, f = cube["v"], cube["f"]
    assert np.allclose(np.ptp(v, axis=0), COTE, atol=0.01) and abs(v[:, 2].min()) < 1e-3  # le décor est parti, l'échelle est la bonne
    assert set(np.unique(cube["e"])) == {1, 2} and cube["uv"].shape == (len(f), 3, 2) and np.isfinite(cube["uv"]).all()
    bas = v[f].mean(1)[:, 2] < COTE / 2 - 0.1
    assert (cube["e"][bas] == 2).all() and (cube["e"][~bas & (v[f].mean(1)[:, 2] > COTE / 2 + 0.1)] == 1).all()
    n = np.asarray(cube["n"])[f]
    assert np.abs(n).max(-1).min() > 0.999  # les arêtes vives d'un cube restent vives
    arete = np.linalg.norm(v[f] - np.roll(v[f], 1, 1), axis=2)
    assert arete.max() <= 6.0 + 1e-3


def test_subdiviser_arrondit_sans_ouvrir():
    trimesh = pytest.importorskip("trimesh")
    m = trimesh.creation.icosphere(subdivisions=1, radius=10.0)
    n = m.vertices / 10.0
    v, f, *_ = J.subdiviser(np.array(m.vertices), np.array(m.faces), np.array(n), np.zeros((len(m.faces), 3, 2)), {"p": np.zeros(len(m.faces), int)}, 1.5)
    r = np.linalg.norm(v, axis=1)
    assert r.min() > 9.9 and r.max() < 10.1  # les cordes du départ passaient à 9,5
    assert trimesh.Trimesh(v, f, process=False).is_watertight


def test_scene_au_format_du_traceur(cube):
    r = _recette()
    r["matieres"]["cuir"]["patine"] = 0.2
    desc, geo = J.scene(r, cube, {"z": -0.05, "rayon": 100.0, "albedo": 0.03})
    F = len(cube["f"])
    assert [m["nom"] for m in desc["mats"]] == ["cuir", "gomme"] and geo["rho"].shape == (3 * F, 3) and geo["tan"].shape == (3 * F, 3)
    assert set(np.unique(geo["e"])) == {0, 1} and set(np.unique(geo["e_vrai"])) == {1, 2}
    assert geo["tA0_h"].shape[0] == geo["tA0_h"].shape[1] and desc["mats"][0]["coteA"] == 30.0 and any(k.startswith("tB1_") for k in geo)
    haut = np.asarray(cube["v"])[cube["f"].ravel()][:, 2] > 35
    assert geo["m"][haut].max() == 0 and geo["m"].max() > 0.05  # la poussière reste en bas
    for k, x in geo.items():
        assert np.isfinite(x).all(), k
    r["matieres"]["cuir"]["tuile"][1] = 3
    with pytest.raises(AssertionError, match="déjà vue"):
        J.scene(r, cube)


def test_teinter_une_mesure_garde_son_reflet():
    torch = pytest.importorskip("torch")
    from types import SimpleNamespace

    cos = torch.tensor([1.0, 0.9, 0.8, 0.7, 0.6, 0.6])
    brdf = torch.full((1, 6, 3), 0.2)
    brdf[0, 1] += 0.5  # une seule lumière est au miroir, reflet blanc
    mat = SimpleNamespace(largeur=1, hauteur=1, cote_mm=1.0, dome=lambda l: (torch.tensor([[[1, 1, 1], [3, 3, 3]]]), torch.tensor([[[1.0, 0, 0], [1.0, 0, 0]]])))
    mat.dome = type("D", (), {"cos": cos, "__call__": lambda self, l: (torch.tensor([[[1, 1, 1], [3, 3, 3]]]), torch.tensor([[[1.0, 0, 0], [1.0, 0, 0]]]))})()
    import labo.sim2.mesurees as B

    avant, B.valeurs = B.valeurs, lambda m, t, v: brdf * cos[None, :, None]
    try:
        x = J.Teintee(mat).rapport(torch.zeros(1, dtype=torch.long), None, torch.zeros(1, 2, 3), [0.1, 0.1, 0.1], 1.0) / np.pi
    finally:
        B.valeurs = avant
    assert torch.allclose(x[0, 0], torch.full((3,), 0.52), atol=1e-4) and torch.allclose(x[0, 1], torch.full((3,), 0.02), atol=1e-4)


def test_poses_et_lampes(cube, tmp_path):
    A = J.lire_recettes()["appareils"]
    v = np.asarray(cube["v"], float)
    leds = [{"index": k, "position": [300 * np.cos(k), 300 * np.sin(k), 100.0]} for k in range(30)]
    (tmp_path / "d.json").write_text(json.dumps({"leds": leds}))
    for x, borne in (("a", 60), ("b", 180)):
        P, centre = J.poses(v, A[x]["poses"], 5)
        L = J.lampes({**A[x]["lampes"], "graine": 3}, P, centre, tmp_path / "d.json")
        assert L.shape == (24, 30, 3) and len(P) == 24
        for K, R, C, (h, w) in P:
            q = (v - C) @ R
            q = q @ K.T
            u = q[:, :2] / q[:, 2:]
            assert (q[:, 2] > 0).all() and u.min() > 5 and (u.max(0) < [w - 5, h - 5]).all() and np.allclose(R.T @ R, np.eye(3)) and np.linalg.det(R) > 0
            assert R[2, 1] < 0  # y vers le bas de l'image, donc vers le sol
        a = J.angles_camera(L, P, centre)
        assert a.max() < borne
        if x == "b":  # fixes, tout autour, comme demandé : de 5 à 165 degrés, médiane près de 90
            assert (L == L[0]).all() and a.min() < 15 and a.max() > 160 and 75 < np.median(a) < 105
        else:  # liées à la caméra
            assert np.allclose((L[0] - P[0][2]) @ P[0][1], (L[7] - P[7][2]) @ P[7][1])


def test_photos_et_blancs_coupes():
    A = J.lire_recettes()["appareils"]
    v = np.zeros((4, 8, 8, 3), np.float32) + np.linspace(0, 1, 8, dtype=np.float32)[None, None, :, None]
    x, coupe = J.photographier(v, {**A["a"]["photos"], "bruit": [0, 0]}, 0)
    assert np.allclose(x, v, atol=1e-6) and coupe.shape == (4, 3) and (coupe > 1).all()
    x, coupe = J.photographier(100 * v, A["a"]["photos"], 0)
    assert np.allclose(x[:, :, -1], coupe[:, None])  # le capteur de MARTINE se coupe aussi
    force = np.array([0.5, 1.0, 1.5, 2.0])
    x, coupe = J.photographier(v, {**A["b"]["photos"], "bruit": [0, 0], "jpeg": None}, 0, 1.0, force)
    assert np.allclose(coupe[:, 0], 1 / force) and np.allclose(x[0], v[0], atol=0.5 / 255 / 0.5 + 1e-6)
    assert np.allclose(x[3, :, -1], 0.5) and len(np.unique(np.round(x[1] * 255))) <= 256
    y, _ = J.photographier(v, A["b"]["photos"], 0, 1.0, force)
    assert np.abs(y - x).mean() < 0.02
    f = J.intensites({**A["b"]["lampes"], "graine": 1}, 30)
    assert len(f) == 30 and 0.1 < np.log(f).std() < 0.35


def test_scan_et_reconstruction(cube):
    pytest.importorskip("skimage")
    A = J.lire_recettes()["appareils"]
    v, f = J.scanner(cube, A["a"]["maillage"])
    deg, mm = J.ecart_normales(v, f, cube)
    assert deg < 1.5 and mm < 0.2
    v = np.array([[x, y, z] for x in (-20.0, 20.0) for y in (-20.0, 20.0) for z in (0.0, 40.0)])
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])  # douze faces : le lancer naïf reste rapide
    z = {"v": v, "f": f}
    w, g = J.reconstruire(z, _premier(z), {**A["b"]["maillage"], "maille_mm": 2.0, "vues": 26})
    deg, mm = J.ecart_normales(w, g, z)
    assert 5 < deg < 14 and mm < 0.8  # à 2 mm par maille, les arêtes du cube comptent beaucoup
    assert abs(J.aires(w.astype(float), g).sum() / (6 * COTE**2) - 1) < 0.2 and np.abs(np.ptp(w, axis=0) - COTE).max() < 3
    assert 1.2 < np.sqrt(J.aires(w.astype(float), g).mean() * 4 / 3**0.5) < 2.4


def test_verite_et_lecture(cube, tmp_path, monkeypatch):
    """Le dossier écrit se lit par `charger_scene`, avec ses pixels coupés, et la vérité a le format des autres objets."""
    OpenEXR = pytest.importorskip("OpenEXR")
    assert OpenEXR
    from labo.reel.btf2012 import ecrire_exr, ecrire_ply

    r, d = _recette(), tmp_path / "juge230b" / "c01b"
    (d / "masques").mkdir(parents=True)
    premier = _premier(cube)
    P, _ = J.poses(np.asarray(cube["v"], float), {"n": 2, "elevation": [30, 40], "distance": 500.0, "mm_px": 2.0}, 0)
    v, f = J.scanner(cube, J.lire_recettes()["appareils"]["a"]["maillage"])
    ecrire_ply(d / "maillage.ply", v, f)
    poses = []
    for k, (K, R, C, (h, w)) in enumerate(P):
        y, x = np.mgrid[:h, :w]
        q = np.stack([x.ravel(), y.ravel(), np.ones(h * w)], 1) @ np.linalg.inv(K).T @ R.T
        m = (premier(np.broadcast_to(C, q.shape), q / np.linalg.norm(q, axis=1, keepdims=True))[0] >= 0).reshape(h, w)
        Image.fromarray(m.astype(np.uint8) * 255).save(d / f"masques/vue_{k:03d}.png")
        for j in range(2):
            im = np.full((h, w, 3), 0.25, np.float32)
            im[: h // 2] = 0.5  # coupé sous la première lampe seulement
            ecrire_exr(d / f"v{k}_{j}.exr", im)
        poses.append({"K": K.tolist(), "R": R.tolist(), "C": C.tolist(), "images": [f"v{k}_0.exr", f"v{k}_1.exr"], "masque": f"masques/vue_{k:03d}.png", "lumieres": [[0, 0, 500.0], [300, 0, 400.0]]})
    (d / "objet.json").write_text(json.dumps({"maillage": "maillage.ply", "gamma": 1.0, "distance_reference": 1000.0, "coupe": [[0.5] * 3, [2.0] * 3], "haut": [0, 0, 1.0], "sol": -0.05, "poses": poses}))
    J.verite("c01", r, cube, d, premier)
    carte, purs = (np.asarray(Image.open(d / f"verite/d8/pose_00/{n}.png")) for n in ("materiau", "purete"))
    m = np.asarray(Image.open(d / "masques/vue_000.png")) > 127
    assert ((carte > 0) == m).all() and set(np.unique(carte)) == {0, 1, 2} and (purs[~m] == 0).all() and (purs > 0).mean() > 0.5 * m.mean()
    haut = np.nonzero(carte == 1)[0].mean()
    assert haut < np.nonzero(carte == 2)[0].mean()  # la couche du haut est en haut de l'image
    e, points = np.load(d / "verite/materiau_points.npy"), np.load(d / "verite/points.npy")
    assert len(e) == len(points) == 1_000_000 and (e[points[:, 2] > COTE / 2 + 0.1] == 1).all()
    assert len(np.load(d / "verite/materiau_faces.npy")) == len(f)
    assert [x["nom"] for x in json.loads((d / "verite/materiaux.json").read_text())["materiaux"]] == ["cuir", "gomme"]

    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    from labo.reel.frontieres import verite_pixels

    assert (verite_pixels("c01b_d8_p00_v8") == carte).all()
    from affinite_contexte.lecture import charger_scene
    from labo.reel import bonn

    monkeypatch.setattr(bonn, "lancer_de_rayons", lambda v, f: None)  # embreex n'existe pas sur ARM, et cette lecture ne lance aucun rayon
    s = charger_scene("juge230b", "c01b", "d8")
    I, brut = s.pile(0, (0, s.taille(0)[0], 0, s.taille(0)[1]))
    h = s.taille(0)[0]
    assert np.allclose(brut[0, : h // 2], 1.0, atol=1e-3) and np.allclose(brut[0, h // 2:], 0.5, atol=1e-3) and brut[1].max() < 0.9
    assert s.sol == -0.05 and s.haut[2] == 1 and np.allclose(I[1, 0, 0] / s.plafond[1], 0.25, atol=1e-3)


def test_scellees_refusees(monkeypatch):
    from labo import visuel

    monkeypatch.delenv("PREUVES_OUVERTES", raising=False)
    for n in ("c01a", "c12b", "c03_xbaaa"):
        visuel.permettre(n)
    for n in ("c13a", "c24b", "c18_xabbb"):
        with pytest.raises(SystemExit, match="scellée"):
            visuel.permettre(n)
    for n in ("c00a", "c25a", "c01", "c01_xba"):
        with pytest.raises(SystemExit):
            visuel.permettre(n)
    monkeypatch.setenv("PREUVES_OUVERTES", "juge230")
    visuel.permettre("c13a")


def test_noms_et_commandes(capsys, tmp_path):
    assert J.nommer("c01", "aaaa") == ("juge230a", "c01a") and J.nommer("c01", "bbbb") == ("juge230b", "c01b") and J.nommer("c01", "baaa") == ("juge230x", "c01_xbaaa")
    J.dire("c13", "12 s", "secret"), J.dire("c01", "12 s", "ouvert")
    assert capsys.readouterr().out == "c13 12 s\nc01 12 s ouvert\n"
    with pytest.raises(SystemExit, match="scellées"):
        J.principal(["apercu", "c13"])
    with pytest.raises(SystemExit, match="il manque"):
        J.verifier_machine({"matieres": {"x": {"mesuree": "leather98"}}}, tmp_path / "rien.json")


def test_rendre_du_debut_a_la_fin(cube, tmp_path, monkeypatch):
    """Toute la commande `rendre`, avec un traceur de remplacement : un mat éclairé, sans ombre portée. Le vrai demande une carte NVIDIA."""
    import sys
    import types

    torch = pytest.importorskip("torch")
    pytest.importorskip("OpenEXR")
    premier = _premier(cube)

    class Maille:
        v = torch.as_tensor(cube["v"])

        def premier(self, o, d):
            return tuple(torch.as_tensor(x) for x in premier(o.numpy(), d.numpy()))

    class Scene:
        def __init__(self, desc, geo):
            self.desc, self._mats, self.maillage_objet, self.appels = desc, True, Maille(), 0

    def tracer_net(sc, spp, graine, strate, flou, pixels, vue, led_p, led_a, mu, I0, R, C, focale, centre):
        assert led_p.shape[1:] == led_a.shape[1:] == (len(mu), 3) and len(vue) == len(pixels) and led_p.dtype == torch.float32
        d = torch.cat([(pixels - torch.tensor(centre)) / focale, torch.ones(len(pixels), 1)], 1) @ R[0].T
        d = d / d.norm(dim=1, keepdim=True)
        i, t = premier(np.broadcast_to(C[0].numpy(), d.shape), d.numpy())
        p, n = C[0] + d * torch.as_tensor(t, dtype=torch.float32).nan_to_num(posinf=0)[:, None], torch.as_tensor(J.normales_faces(cube["v"], cube["f"])[np.maximum(i, 0)], dtype=torch.float32)
        l = led_p[0][None] - p[:, None]
        r2 = (l * l).sum(-1)
        cos = ((l * n[:, None]).sum(-1) / r2.sqrt()).clamp_min(0)
        return (0.5 / np.pi * cos * I0 / r2)[..., None].expand(-1, -1, 3), None

    faux = types.ModuleType("labo.sim2.traceur")
    faux.Scene, faux.tracer_net = Scene, tracer_net
    monkeypatch.setitem(sys.modules, "labo.sim2.traceur", faux)
    mesurer = types.ModuleType("labo.sim2.mesurer")

    def couverture(sc, R, C, f, c, W, H):
        y, x = np.mgrid[:H, :W]
        q = np.stack([(x.ravel() - c[0]) / f, (y.ravel() - c[1]) / f, np.ones(W * H)], 1) @ R.numpy().T
        return torch.as_tensor(premier(np.broadcast_to(C.numpy(), q.shape), q / np.linalg.norm(q, axis=1, keepdims=True))[0] >= 0).view(H, W)

    mesurer.couverture = couverture
    monkeypatch.setitem(sys.modules, "labo.sim2.mesurer", mesurer)
    monkeypatch.setattr(J, "moteur", lambda: faux), monkeypatch.setattr(J, "CARTE", "cpu")
    monkeypatch.setattr(J, "reconstruire", lambda z, premier, p: J.scanner(z, {"graine": 0, "erreur_mm": 0.0, "echelle_mm": 9.0}))
    A = J.lire_recettes()["appareils"]
    for x in "ab":
        A[x]["poses"] |= {"n": 3, "mm_px": 2.5}
    leds = [{"index": k, "position": [300 * np.cos(k), 300 * np.sin(k), 100.0]} for k in range(16)]
    (tmp_path / "d.json").write_text(json.dumps({"leds": leds}))
    for lettres, L in (("aaaa", 16), ("bbbb", 30), ("abbb", 16)):
        jeu, objet = J.nommer("c01", lettres)
        d = tmp_path / jeu / objet
        J.rendre("c01", _recette(), cube, A, tuple(lettres), d, tmp_path / "d.json", spp=1)
        c = json.loads((d / "objet.json").read_text())
        assert len(c["poses"]) == 3 and np.shape(c["coupe"]) == (L, 3) and ("sol" in c) == (lettres[0] == "a")
        assert c["distance_reference"] == (650.0 if lettres[2] == "a" else 1000.0)
        # la valeur écrite est bien albédo cos (référence / distance)^2, sur la face du dessus
        from affinite_contexte.lecture import lire_exr

        p = c["poses"][0]
        K, R, C, l = (np.array(p[k]) for k in ("K", "R", "C", "lumieres"))
        haut = np.array([0.0, 0.0, COTE])
        q = K @ (R.T @ (haut - C))
        u, v = (np.round(q[:2] / q[2])).astype(int)
        for j in np.flatnonzero(l[:, 2] > COTE + 100)[:4]:
            r = l[j] - haut
            vrai = 0.5 * r[2] / np.linalg.norm(r) * (c["distance_reference"] / np.linalg.norm(r)) ** 2
            lu = lire_exr(d / p["images"][j])[v - 1:v + 2, u - 1:u + 2].mean()
            assert lu == pytest.approx(min(vrai, c["coupe"][j][0]), rel=0.06, abs=0.01)
        assert 0 <= c["part_coupee"] < 0.2
    # reprise : seule la pose effacée se refait
    d = tmp_path / "juge230b/c01b"
    avant = {f: (d / f"images/vue_{f:03d}/lampe_00.exr").stat().st_mtime_ns for f in range(3)}
    (d / "faites/pose_01.json").unlink()
    J.rendre("c01", _recette(), cube, A, tuple("bbbb"), d, tmp_path / "d.json", spp=1)
    apres = {f: (d / f"images/vue_{f:03d}/lampe_00.exr").stat().st_mtime_ns for f in range(3)}
    assert [avant[k] == apres[k] for k in range(3)] == [True, False, True]
    with pytest.raises(SystemExit, match="autre recette"):
        J.rendre("c01", _recette(etat="usée"), cube, A, tuple("bbbb"), d, tmp_path / "d.json", spp=1)

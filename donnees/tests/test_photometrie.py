import json

import numpy as np
import pytest
import trimesh
from objet_fabrique import camera
from PIL import Image

from donnees import bonn2011, cellules, geometrie, photometrie

BLANC = 0.6


def test_un_mur_mat_rend_la_meme_reflectance_partout(tmp_path, monkeypatch):
    """Images calculées pour un matériau mat de réflectance connue, avec un pilier qui fait de l'ombre."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    base = tmp_path / "essai" / "mur"
    base.mkdir(parents=True)
    sol = trimesh.creation.box(extents=(80, 80, 10))
    pilier = trimesh.creation.box(extents=(8, 8, 40), transform=trimesh.transformations.translation_matrix([0, 0, 25]))
    maillage = trimesh.util.concatenate([sol, pilier])
    for _ in range(4):
        maillage = maillage.subdivide()
    maillage.export(base / "m.ply")
    h, w = 90, 120
    K = [[260.0, 0, w / 2], [0, 260.0, h / 2], [0, 0, 1]]
    lampes = [[200.0, 0, 300], [-150, 150, 350], [0, -250, 200]]
    poses = []
    for k in range(3):
        R, C = camera(2.1 * k, hauteur=250.0)
        poses.append({"K": K, "R": R.tolist(), "C": C.tolist(), "masque": f"m{k}.png", "lumieres": lampes,
                      "images": [f"p{k}_{i}.exr" for i in range(3)]})
        Image.new("L", (w, h), 255).save(base / f"m{k}.png")
    (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": poses, "distance_reference": 300.0}))
    obj = geometrie.charger("essai", "mur")
    for k in range(3):
        v, u = np.nonzero(np.ones((h, w), bool))
        faces, lieux = obj.lancer(k, v, u, points=True)
        ok = faces >= 0
        masque = np.zeros((h, w), np.uint8)
        masque[v[ok], u[ok]] = 255
        Image.fromarray(masque).save(base / f"m{k}.png")
        n, p = np.asarray(obj.maillage.face_normals)[faces[ok]], lieux[ok]
        for i, lampe in enumerate(np.array(lampes)):
            vers = lampe - p
            d = np.linalg.norm(vers, axis=1)
            vers /= d[:, None]
            eclaire = ~obj.rayons.intersects_any(p + 0.05 * n, vers)
            image = np.zeros((h, w, 3), np.float32)
            image[v[ok], u[ok]] = (BLANC * np.maximum((n * vers).sum(1), 0) * (300 / d) ** 2 * eclaire)[:, None]
            bonn2011.ecrire_exr(base / f"p{k}_{i}.exr", image)
    reflectance, nombre = photometrie.mesurer("essai", "mur", processus=1)
    mesures = reflectance[..., 1][nombre > 0]
    assert len(mesures) > 3000 and np.isclose(np.median(mesures), BLANC, atol=0.01)
    # Les ombres du pilier sont écartées : presque rien ne tombe à zéro. Reste le bord des ombres et des arêtes.
    assert (np.abs(mesures - BLANC) < 0.1).mean() > 0.9
    ids = np.flatnonzero((nombre > 0).any(0))
    lignes = photometrie.resume(reflectance, nombre, ids)
    assert np.allclose(lignes[np.isfinite(lignes[:, 0])], [BLANC, 1, 1], atol=0.03)
    # Lisser une surface uniforme ne la change pas, et les angles demandés sont bien ceux qu'on moyenne.
    surface = cellules.ouvrir("essai", "mur")
    voisins = photometrie.voisinage(surface, 3.0)
    lisse, mesures = photometrie.lisser(reflectance, nombre, voisins, 10, 50)
    assert np.isclose(np.median(lisse[mesures > 0]), BLANC, atol=0.01)
    seule = voisins[1].sum(1) == 1
    assert np.allclose(mesures[seule], nombre[3:7].sum(0)[seule])
    # Des photos deux fois plus claires sous le même nom : la mesure gardée ne doit pas resservir.
    for chemin in base.glob("p*.exr"):
        bonn2011.ecrire_exr(chemin, 2 * obj.image(int(chemin.stem[1]), int(chemin.stem[3])))
    double = photometrie.mesurer("essai", "mur", processus=1)[0][..., 1]
    assert np.isclose(np.nanmedian(double), 2 * BLANC, atol=0.02)
    # Un grand maillage fait ses ombres sur une copie simplifiée : même résultat, sauf au ras des arêtes.
    monkeypatch.setattr(photometrie, "FACES_MAX", surface.n_faces - 1)
    monkeypatch.setattr(photometrie, "VERSION", -1)
    simple, n_simple = photometrie.mesurer("essai", "mur", processus=1)
    assert (surface.dossier / "ombres.npz").exists()
    assert np.isclose(np.nanmedian(simple[..., 1]), 2 * BLANC, atol=0.02) and abs(n_simple.sum() / nombre.sum() - 1) < 0.05
    # Le maillage change, pas le nombre de cellules ni les photos : ni la mesure ni les ombres ne doivent resservir.
    avant = photometrie.marque(surface)
    with np.load(surface.dossier / "ombres.npz") as z:
        ombres = str(z["marque"])
    maillage.apply_translation([0.5, 0, 0])
    maillage.export(base / "m.ply")
    neuve = cellules.ouvrir("essai", "mur")
    photometrie.preparer_ombres(neuve)
    with np.load(neuve.dossier / "ombres.npz") as z:
        assert str(z["marque"]) != ombres and np.isclose(z["sommets"][:, 0].min(), maillage.bounds[0, 0], atol=0.1)
    assert photometrie.marque(neuve) != avant


def test_simplifier_garde_la_forme():
    boite = trimesh.creation.box(extents=(10, 20, 30))
    for _ in range(5):
        boite = boite.subdivide()
    sommets, faces = photometrie.simplifier(np.asarray(boite.vertices), np.asarray(boite.faces), 1.0)
    assert len(faces) < len(boite.faces) / 2
    assert np.isclose(trimesh.Trimesh(sommets, faces, process=False).area, boite.area, rtol=0.1)


def test_lampes_sans_echelle_refusees(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    base = tmp_path / "essai" / "nu"
    base.mkdir(parents=True)
    pose = {"K": np.eye(3).tolist(), "R": np.eye(3).tolist(), "C": [0, 0, 0], "masque": "m.png", "images": ["a.exr"], "lumieres": [[0, 0, 1]]}
    (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": [pose]}))
    Image.new("L", (4, 4), 255).save(base / "m.png")
    with pytest.raises(ValueError, match="distance_reference"):
        photometrie.lampes(geometrie.charger("essai", "nu"), 0)

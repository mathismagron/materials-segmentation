"""Chaussures de TexVerse : tri des fiches, mise debout, pièces, coordonnées en mm. Un petit .glb est fabriqué ici : ni réseau, ni carte graphique, ni données."""

import json

import numpy as np
import pytest

pytest.importorskip("cv2")  # groupe de dépendances `simulateur`
trimesh = pytest.importorskip("trimesh")

from labo.sim2 import texverse as T

# (emplacement, taille, centre) d'une chaussure de 30 unités le long de X, en axes glTF (Y vers le haut), la pointe vers +X
BLOCS = [("semelle_noire", (30, 2, 10), (0, 1, 0)), ("tige", (28, 6, 9), (0, 5, 0)), ("tige", (10, 4, 8), (-9, 10, 0)), ("languette_a", (4, 3, 4), (-1, 9.5, 0)), ("logo_g", (4, 2, 0.4), (2, 5, 4.7)),
         ("logo_d", (4, 2, 0.4), (2, 5, -4.7))]
ROLES = {"semelle_noire": "semelle", "tige": "empeigne", "languette_a": "languette", "logo_g": "logo:1", "logo_d": "logo:1", "sol": "a_retirer"}


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    """Une paire posée sur un sol, comme les fichiers de Sketchfab, et le `modeles.json` qui va avec."""
    couleurs = {"semelle_noire": 20, "tige": 200, "languette_a": 120, "logo_g": 60, "logo_d": 60, "sol": 255}
    mats = {n: trimesh.visual.material.PBRMaterial(name=n, baseColorFactor=[c, c, c, 255], metallicFactor=0.0) for n, c in couleurs.items()}
    s = trimesh.Scene()
    for cote in (-8, 8):
        for i, (nom, taille, centre) in enumerate(BLOCS):
            m = trimesh.creation.box(taille, trimesh.transformations.translation_matrix(np.add(centre, (0, 0, cote))))
            uv = m.vertices[:, [0, 1]] / (50.0, 10.0)  # dépliage étiré cinq fois dans un sens
            m.visual = trimesh.visual.TextureVisuals(uv=uv, material=mats[nom])
            s.add_geometry(m, node_name=f"{nom}{i}{cote}", geom_name=f"{nom}{i}{cote}")
    sol = trimesh.creation.box((90, 0.1, 90), trimesh.transformations.translation_matrix((0, -0.05, 0)))
    sol.visual = trimesh.visual.TextureVisuals(material=mats["sol"])
    s.add_geometry(sol, node_name="sol", geom_name="sol")
    (tmp_path / "glbs").mkdir()
    s.export(tmp_path / "glbs/a.glb")
    fiche = {"titre": "essai", "auteur": "nous", "page": "https://exemple.org/a", "licence": "CC0-1.0", "chemin": "glbs/a.glb"}
    regle = {"genre": "basket", "roles": ROLES}
    u, d, pourquoi = T._examiner(("a" * 32, fiche, str(tmp_path), regle))
    assert d, pourquoi
    (tmp_path / "modeles.json").write_text(json.dumps({u: d}), encoding="utf-8")
    return tmp_path


def test_une_chaussure_debout_aux_bonnes_pieces(dossier):
    fiche = T.modeles(dossier)["a" * 32]
    assert fiche["paire"] and fiche["dos"] < 0.01
    assert next(e for e in fiche["emplacements"] if e["nom"] == "sol")["part"] == 0
    for graine in range(4):
        d = T.vraie(graine, dossier, 200.0)
        v, f = d["v"], d["f"]
        assert T.FACES[0] <= len(f) <= T.FACES[1]
        assert sorted(d["noms"]) == ["empeigne", "languette", "logo", "semelle"]  # le sol est parti, les deux logos ne font qu'une pièce
        assert len(d["piece"]) == len(d["bord"]) == len(d["couleur"]) == len(f) and d["uv"].shape == (3 * len(f), 2) and d["piece"].max() == 3
        assert np.ptp(v[:, 1]) == pytest.approx(200, rel=1e-3) and v[:, 2].min() == pytest.approx(0, abs=1e-3) and np.ptp(v[:, 0]) < 80
        c = v[f].mean(1)
        z = [c[d["piece"] == d["noms"].index(n), 2].mean() for n in ("semelle", "empeigne", "languette")]
        assert z[0] < z[1] < z[2]
        assert v[v[:, 2] > 0.85 * v[:, 2].max(), 1].mean() < 100  # la cheville est au talon, la pointe vers +y
        assert np.allclose(np.linalg.norm(d["n"], axis=1), 1, atol=1e-3)
        g = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        assert ((g * d["n"][f].mean(1)).sum(1) > 0).all()
        assert (g * (c - v.mean(0))).sum(1).mean() > 0  # faces tournées vers l'extérieur


def test_uv_en_mm_sans_etirement():
    m = trimesh.creation.box((40, 30, 20)).subdivide()
    v, f = np.asarray(m.vertices, float), np.asarray(m.faces)
    haut = np.abs(m.face_normals[:, 2]) > 0.9
    f = f[haut]
    piece = np.zeros(len(f), int)
    uv = v[f][..., :2] / (400.0, 7.0)
    mm, part = T.uv_en_mm(v, f, uv, piece)
    assert part == pytest.approx(1)
    for x in (mm, T.uv_en_mm(v, f, np.full_like(uv, np.nan), piece)[0]):  # dépliage repris, puis projection quand il manque
        for a, b in ((0, 1), (1, 2), (2, 0)):
            assert np.allclose(np.linalg.norm(x[:, a] - x[:, b], axis=1), np.linalg.norm(v[f[:, a]] - v[f[:, b]], axis=1), rtol=1e-3)


def test_les_memes_cles_que_les_autres_chaussures(dossier):
    from labo.sim2.chaussures import chaussure

    autre = chaussure(3, None, echelle=200, mode="procedural", piqures=False)
    d = T.vraie(0, dossier, 200)
    assert set(d) == set(autre)
    for k in ("v", "f", "n", "piece", "uv", "bord", "couleur"):
        assert d[k].dtype == autre[k].dtype and d[k].ndim == autre[k].ndim, k


def test_tri_des_fiches():
    bon = {"name": "Trail_Running Shoe", "license": "CC Attribution", "faceCount": 50_000, "tags": [], "description": ""}
    assert T.est_candidat(bon)
    for change in ({"license": "CC Attribution-NonCommercial"}, {"name": "Reebok shoe"}, {"tags": ["reebok"]}, {"name": "Nano X4 sneaker"}, {"name": "Puss in Boots"}, {"name": "Chair"}, {"faceCount": 100}):
        assert not T.est_candidat({**bon, **change}), change


def test_table_des_roles():
    t, permis = T.table(), T.roles_permis()
    assert not set(t["modeles"]) & set(t["ecarter"])
    from labo.sim2.chaussures import TABLE

    for u, r in t["modeles"].items():
        roles = {y.split(":")[0] for x in r["roles"].values() for y in x.split("/")}
        assert roles <= permis, (u, roles - permis)
        assert r["genre"] in TABLE["genres"], u
        assert len(roles - {"a_retirer"}) >= 3, u

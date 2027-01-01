import numpy as np

from labo.reel.fautes_matieres import fautes, genre


def test_fautes():
    C = np.array([[60, 5, 0], [0, 5, 0], [10, 0, 20]], float)  # la première matière : 5 dans un groupe partagé à égalité, la troisième : 10 dans le groupe de la première
    F = {x[:3]: x[3] for x in fautes(C, ["cuir", "mousse", "toile"])}
    assert F["réunie", "toile", "cuir"] == 10.0 and F["coupée", "cuir", ""] == 5.0
    assert abs(sum(F.values()) - 20.0) < 1e-9
    assert genre("maille_ajouree") == "tissu" and genre("inconnu") == "autre" and genre("caoutchouc_semelle") == "caoutchouc"


def test_noms_du_juge_sans_decalage(tmp_path, monkeypatch):
    import json

    from labo.reel.fautes_matieres import noms_des_lignes

    d = tmp_path / "juge230a" / "c03a" / "verite"
    d.mkdir(parents=True)
    (d / "materiaux.json").write_text(json.dumps({"materiaux": [{"id": 0, "nom": "cuir"}, {"id": 1, "nom": "lacet"}]}))
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    assert noms_des_lignes("c03a", [1, 2]) == ["cuir", "lacet"]  # une étiquette vaut `id` + 1

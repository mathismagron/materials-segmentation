import numpy as np

from labo.reel.fautes_matieres import fautes, genre


def test_fautes():
    C = np.array([[60, 5, 0], [0, 5, 0], [10, 0, 20]], float)  # la première matière : 5 dans un groupe partagé à égalité, la troisième : 10 dans le groupe de la première
    F = {x[:3]: x[3] for x in fautes(C, ["cuir", "mousse", "toile"])}
    assert F["réunie", "toile", "cuir"] == 10.0 and F["coupée", "cuir", ""] == 5.0
    assert abs(sum(F.values()) - 20.0) < 1e-9
    assert genre("maille_ajouree") == "tissu" and genre("inconnu") == "autre" and genre("caoutchouc_semelle") == "caoutchouc"

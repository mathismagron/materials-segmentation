from types import SimpleNamespace

import numpy as np
import pytest
from scipy import ndimage

from donnees import annotation, chaussure, labels, peau, peinture, preannotation


def test_voisinage_par_arete():
    # Deux triangles contigus, un troisième ne touche que par un sommet.
    triangles = np.array([[0, 1, 2], [2, 1, 3], [3, 4, 5]])
    adj = peau.voisins(triangles)
    assert adj.tolist() == [[0, 1, 0], [0, 1, 1], [2, 2, 2]]
    assert peau.voisins(triangles[:1]).tolist() == [[0, 0, 0]]
    # Il n'y a pas de voisin unique quand trois faces ont une arête commune.
    adj = peau.voisins(np.array([[0, 1, 2], [2, 1, 3], [1, 2, 4]]))
    assert np.all(adj == np.arange(3)[:, None])


def test_lissage_et_ilots():
    tetra = np.array([[0, 1, 2], [2, 1, 3], [2, 3, 0], [0, 3, 1]])
    adj = peau.voisins(np.vstack([tetra, tetra + 4]))
    valeurs = np.array([3, 1, 1, 1, 3, 3, 3, 3], np.uint8)
    assert len(np.unique(peau.composantes(valeurs, adj))) == 3
    lisses = valeurs.copy()
    peau.lisser(lisses, adj, pas=2)
    assert lisses.tolist() == [1, 1, 1, 1, 3, 3, 3, 3]
    assert peau.nettoyer(valeurs, adj, minimum=2) == 1
    assert np.array_equal(valeurs, lisses)
    assert peau.nettoyer(valeurs, adj, minimum=2) == 0


def test_languette_et_fond():
    # Deux points à la même adresse dans la carte oblique du dessus, séparés en profondeur.
    x = np.array([8., -63.])
    y = np.array([-18., -18.]) + .025*x - 1
    z = np.array([37., -34.]) + .065*x - .04*y
    points = np.column_stack((x, y, z)) @ np.linalg.inv(chaussure.REPERE)
    assert chaussure.etiqueter(points).tolist() == [8, 6]


def test_marquages():
    masque = chaussure.nano()
    assert ndimage.label(masque)[1] == 4
    assert ndimage.label(~masque)[1] == 2  # intérieur du O
    assert chaussure.NOMS[13:] == ["reebok_flanc", "nano_talon"]
    assert len(annotation.COULEURS) > len(chaussure.NOMS)
    with pytest.raises(ValueError, match="d4"):
        chaussure.generer(SimpleNamespace(jeu="martine", nom="sneakers", tier="d8"))


def test_relecture_sans_dos(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    # Un triangle de face, son dos, un rayon sans intersection et le fond.
    mesh = SimpleNamespace(vertices=np.array([[0., 0, 1], [0, 1, 1], [1, 0, 1]]),
                           faces=np.array([[0, 1, 2], [2, 1, 0]]))
    obj = SimpleNamespace(jeu="martine", nom="test", maillage=mesh, C=np.zeros((1, 3)),
                          masque=lambda k: np.array([[True, True, True, False]]),
                          lancer=lambda k, v, u: np.array([0, 1, -1]))
    f = np.array([1, 2], np.uint8)
    assert labels.projeter(obj, f, 0).tolist() == [[1, 2, 255, 0]]
    assert labels.projeter(obj, f, 0, ignorer_dos=True).tolist() == [[1, 255, 255, 0]]
    preannotation.ecrire(obj, f, ["a", "b"], [], "test", annotateur="v2", ignorer_dos=True)
    assert not annotation.dossier("martine", "test", "preannotation").exists()
    monkeypatch.setattr(peinture.geometrie, "charger", lambda *args: obj)
    session = peinture.Session("martine", "test", "copie", "d4", [0], "v2")
    assert session.depart(0).tolist() == [[1, 0, 0, 0]]
    assert f.tolist() == [1, 2]
    obj.n_poses = 1
    monkeypatch.setattr(annotation.geometrie, "charger", lambda *args: obj)
    annotation.finaliser("martine", "test", "v2", ["d4"])
    carte = annotation.lire_carte(annotation.dossier_verite("martine", "test") / "d4" / "pose_00" / "materiau.png")
    assert carte.tolist() == [[1, 255, 255, 0]]

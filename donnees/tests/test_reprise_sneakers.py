from types import SimpleNamespace

import numpy as np
import pytest

from donnees import reprise_sneakers as reprise


def test_peinture_et_indices_inactifs():
    original = np.full((20, 20), 1, np.uint8)
    original[:3] = 0
    original[6, 8:10] = [5, 11]
    original[9:, 9:] = 17
    touche = original == 17
    propre = reprise.nettoyer_peinture(original, touche)
    assert np.all(propre[:3] == 0)
    assert propre[6, 8:10].tolist() == [1, 1]
    assert propre[14, 14] == 17
    touche[6, 8] = True
    with pytest.raises(ValueError, match="légende"):
        reprise.nettoyer_peinture(original, touche)


def test_profondeur_et_faces_cachees():
    obj = SimpleNamespace(hauteur=2, largeur=3, cx=0, cy=0, f=1,
                          C=[np.zeros(3)], R=[np.eye(3)],
                          pixels_masque=lambda k: (np.zeros(3, int), np.arange(3)),
                          directions=lambda k, v, u: np.column_stack((u, v, np.ones(3))))
    sommets = np.array([[0, 0, 2], [0, 6, 2], [6, 0, 2]])
    triangles = np.array([[0, 1, 2], [0, 2, 1]])
    z = reprise.grille_profondeur(obj, 0, sommets, triangles, lambda *args: np.array([0, 1, -1]))
    assert z[0].tolist() == [2, 0, 0]
    points = np.array([[0, 0, 2], [0, 0, 4], [2, 0, 2], [4, 0, 2], [-2, 0, 2]])
    ids, _, _ = reprise.pixels(obj, points, 0, np.ones(5, bool), {0: z})
    assert ids.tolist() == [0]


def test_complements_du_scan():
    carte = np.full((40, 40), 1, np.uint8)
    carte[:2] = 0
    carte[3, 10] = 255
    carte[12:35, 8:35] = 255
    image = np.zeros((40, 40, 3), np.uint8)
    image[14:25, 10:28] = 110
    reprise.combler(carte, image)
    assert (carte[:2] == 0).all()
    assert carte[3, 10] == 1
    assert carte[19, 20] == 7
    assert carte[32, 30] == 6
    assert set(np.unique(carte)) == {0, 1, 6, 7}


def test_export_preserve_la_relecture(tmp_path, monkeypatch):
    a = reprise.annotation
    monkeypatch.setattr(a.commun, "racine", lambda: tmp_path)
    brute = np.zeros((35, 40), np.uint8)
    brute[2:-2, 5:-5] = 1
    brute[12:19, 17:26] = 4
    brute[8, 8] = 4
    brute[20, 20] = 255
    obj = SimpleNamespace(jeu="martine", nom="sneakers", tier="d4", masque=lambda k: brute > 0)
    reprise.exporter_vue(obj, 8, brute, None)
    fichier = a.chemin_carte(obj.jeu, obj.nom, reprise.RELECTURE, "d4", 8)
    touche = fichier.with_name("pose_08_touche.png")
    assert not np.any(a.lire_carte(touche))
    c = a.lire_carte(fichier).copy()
    assert np.array_equal(c > 0, brute > 0)
    assert c[8, 8] == 1 and c[16, 20] == 4 and c[20, 20] == 1
    assert brute[20, 20] == 255
    c[6, 6] = 18
    a.ecrire_carte(fichier, c)
    a.ecrire_carte(touche, c == 18)
    reprise.exporter_vue(obj, 8, brute, None)
    assert a.lire_carte(fichier)[6, 6] == 18 and a.lire_carte(touche)[6, 6] == 1
    cible = a.dossier(obj.jeu, obj.nom, reprise.CIBLE)
    assert a.lire_carte(cible / "complements/d4/pose_08.png").sum() == 1
    assert a.lire_carte(cible / "d4/pose_08.png")[6, 6] == 1


def test_revers_sans_ilot_du_recto():
    f = np.array([6, 8, 8, 6, 8, 7], np.uint8)
    adj = np.array([[0, 0, 1], [1, 0, 2], [2, 1, 3], [3, 2, 4], [4, 3, 5], [5, 5, 4]], np.int32)
    reprise.nettoyer_revers(f, adj)
    assert f.tolist() == [6, 6, 6, 6, 8, 7]

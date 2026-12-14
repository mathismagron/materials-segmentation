from types import SimpleNamespace

import numpy as np
import pytest

from donnees import fusion_sneakers as fusion


def chaine(n):
    ids = np.arange(n, dtype=np.int32)
    return np.column_stack((np.maximum(ids-1, 0), ids, np.minimum(ids+1, n-1)))


def test_voisinage_ne_saute_pas_entre_deux_brins():
    adj = np.vstack([chaine(10), chaine(10)+10])
    ids, inverse, voisins, distance = fusion.voisinage(adj, np.array([4]), 3)
    assert ids.tolist() == list(range(1, 8))
    assert np.all(inverse[10:] == -1)
    assert distance.tolist() == [3, 2, 1, 0, 1, 2, 3]
    assert voisins.min() == 0 and voisins.max() == len(ids)-1


def test_fermeture_respecte_les_autres_matieres():
    f = np.array([7, 7, 8, 7, 7, 17, 7, 7, 8, 8, 8, 8, 7, 7], np.uint8)
    fusion.fermer_lacets(f, chaine(len(f)), pas=1)
    assert f.tolist() == [7, 7, 7, 7, 7, 17, 7, 7, 8, 8, 8, 8, 7, 7]


def test_fusion_prefere_la_correction_et_protege_les_inscriptions():
    avant = np.full(21, 8, np.uint8)
    avant[8] = 18
    obs = {}
    for k, valeur, poids in [(26, 7, 2.), (8, 8, .2)]:
        obs[k] = (np.array([10]), np.array([valeur]), np.array([poids]), np.array([k == 26]))
    apres = fusion.votes(avant, chaine(21), obs)
    assert apres[10] == 7 and apres[8] == 18
    assert avant[10] == 8
    obs[26][-1][:] = False
    assert np.array_equal(fusion.votes(avant, chaine(21), obs), avant)


def test_interieur_sans_ecraser_le_scan():
    carte = np.full((80, 130), 255, np.uint8)
    carte[22, 65] = 6
    photo = np.full((80, 130, 3), 150, np.uint8)
    apres = fusion.interieur(carte, photo, 45)
    assert apres[22, 65] == 6 and apres[23, 65] == 7
    assert apres[60, 65] == 6 and apres[23, 110] == 6
    assert 255 not in apres


def test_export_ne_touche_pas_la_v3(tmp_path, monkeypatch):
    a = fusion.annotation
    monkeypatch.setattr(a.commun, "racine", lambda: tmp_path)
    brute = np.full((30, 30), 7, np.uint8)
    obj = SimpleNamespace(jeu="martine", nom="sneakers", tier="d4", masque=lambda k: brute > 0)
    with pytest.raises(ValueError, match="retouches"):
        fusion.lire(obj, "alice", 26)
    fusion.exporter_vue(obj, 26, brute, None)
    for nom in (fusion.CIBLE, fusion.RELECTURE):
        chemin = a.chemin_carte(obj.jeu, obj.nom, nom, obj.tier, 26)
        assert np.array_equal(a.lire_carte(chemin), brute)
        assert not a.lire_carte(chemin.with_name("pose_26_touche.png")).any()
    assert not a.dossier(obj.jeu, obj.nom, fusion.v3.CIBLE).exists()

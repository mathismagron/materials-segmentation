import json

import numpy as np
import pytest

from matseg import controle_couleur as cc
from matseg import hors_famille as hf


def grille():
    # Deux axes principaux distincts et deux plans qui se croisent à parts égales.
    return np.array([[x, y, 0.] for x in (-5, -4, -3, 3, 4, 5) for y in (-2, -1, 1, 2)])


def donnees_jouet():
    pts = grille()
    normales = np.tile([0., 0., 1.], (len(pts), 1))
    l = np.tile([[0., 0., 1.], [0.6, 0., 0.8], [0., 0.8, 0.6]], (len(pts), 1, 1))
    d = dict(n0=normales, i=np.arange(len(pts)), v=normales, l=l, lv=l[:, :, 2])
    return d, pts, normales, np.ones(len(pts), bool)


def test_second_tirage_limite_au_capteur(monkeypatch):
    d, pts, _, vus = donnees_jouet()

    def essai(nom):
        dd, y, c = cc.simuler(d, pts, vus, "deux_matieres", nom)
        return dd["m"], y, c

    a, y, couleurs = essai("A")
    a2, y2, couleurs2 = essai("A2")
    assert np.array_equal(y, y2) and np.array_equal(couleurs, couleurs2)
    assert not np.array_equal(a, a2)
    assert np.array_equal(a2, essai("A2")[0])
    # À bruit de mesure nul, il reste les erreurs de gain, de normales et d'ombre, communes aux deux A.
    monkeypatch.setitem(hf.DEFAUTS, "bruit", 0.)
    monkeypatch.setitem(hf.DEFAUTS, "ombres_manquees", 0.5)
    monkeypatch.setattr(hf, "BRUIT_NOIR", 0.)
    assert np.array_equal(essai("A")[0], essai("A2")[0])
    assert not np.array_equal(essai("A")[0], essai("B")[0])


def test_une_partition_constante_est_stable_mais_echoue_a_separer():
    pts = grille()
    e = {n: np.zeros(len(pts), int) for n in (*cc.COLORATIONS, "A2")}
    assert cc.noter(pts, "une_matiere", e, True)["reussi"]
    b = cc.noter(pts, "deux_matieres", e, True)
    assert b["tenu"] and b["stable_bruit"] and b["tenu_etendu"]
    assert not b["reussi"]


def test_frontiere_orthogonale_et_bruit_separes():
    pts = grille()
    y = cc.matiere(pts, "deux_matieres")
    t = cc.matiere(pts, cc.TRANSVERSE)
    assert cc.aj.ari(y, t) < 0.1
    e = {"A": y, "B": 1 - y, "gris": y, "A2": 1 - y}
    assert cc.noter(pts, "deux_matieres", e, True)["reussi"]
    assert not cc.noter(pts, cc.TRANSVERSE, e, True)["reussi"]
    e["A2"] = t
    b = cc.noter(pts, "deux_matieres", e, True)
    assert b["tenu"] and not b["stable_bruit"] and not b["reussi"]
    e["A2"], e["B"] = y, t
    b = cc.noter(pts, "deux_matieres", e, True)
    assert b["stable_bruit"] and not b["tenu"] and not b["reussi"]


def test_cache_partiel_reprise_et_bilan_sans_simulation(tmp_path, monkeypatch):
    monkeypatch.setattr(cc, "donnees", lambda objet: donnees_jouet())
    appels = []

    def predire(methode, d, tous, normales, vus, k_vrai):
        appels.append(methode)
        return cc.matiere(tous, "deux_matieres"), {}

    monkeypatch.setattr(cc.bc, "predire", predire)
    scenes, methodes = ["deux_matieres"], ["test_un", "test_deux"]
    cc.lancer("objet", scenes, cc.COLORATIONS, methodes, tmp_path)
    ancien = cc.bilan("objet", tmp_path)["deux_matieres"]
    assert "position" not in ancien and "points.npy" not in cc.bilan("objet", tmp_path)
    assert ancien["test_un"]["tenu"]
    assert "reussi" not in cc.bilan("objet", tmp_path, True)["deux_matieres"]["test_un"]
    cc.lancer("objet", scenes, (*cc.COLORATIONS, "A2"), methodes, tmp_path)
    assert appels == methodes * 4
    resultat = cc.bilan("objet", tmp_path, True)
    assert resultat["deux_matieres"]["test_deux"]["reussi"]
    assert resultat == json.loads((tmp_path / "objet.json").read_text(encoding="utf-8"))
    np.save(tmp_path / "objet" / "points.npy", grille()[::-1])
    with pytest.raises(ValueError, match="Tirage différent"):
        cc.lancer("objet", scenes, ["A"], methodes, tmp_path)

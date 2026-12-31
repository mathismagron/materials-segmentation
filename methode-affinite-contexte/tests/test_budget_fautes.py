import numpy as np

from labo.reel import budget_fautes as b


def test_un_groupe_en_trop_ne_recoit_rien():
    C = np.zeros((3, 4))
    C[1, 1], C[2, 2], C[1, 3] = 100, 50, 20
    assert b.apparier(C).tolist() == [0, 1, 2, 0]


def test_chaque_faute_a_une_seule_cause(monkeypatch):
    """Trois bandes. La troisième matière est réunie à la deuxième par sa pièce entière, la première déborde d'un pixel, et une pièce mêle deux matières."""
    m = np.zeros((60, 90), int)
    m[:, :30], m[:, 30:60], m[:, 60:80] = 1, 2, 3  # le reste n'est pas jugé
    g = np.where(m == 1, 1, 2) * (m > 0)
    g[:, 30] = 1  # un contour décalé d'un pixel
    p = m.copy()
    p[:10, 60:70] = 2  # un coin de la troisième matière dans une pièce de la deuxième
    monkeypatch.setattr(b, "lire", lambda *_: iter([("v", m, g, p, 0.5)]))
    monkeypatch.setattr("labo.reel.couples_tetes.noms_de", lambda o: {1: "a", 2: "b", 3: "c"})
    T = np.array([[0, -3, -3], [-3, 0, 2.0], [-3, 2.0, 0]]) * 100
    monkeypatch.setattr(b, "cotes", lambda *_: (T, np.array([10, 10, 10])))
    monkeypatch.setattr(b.Path, "exists", lambda self: True)
    from types import SimpleNamespace

    _, r = b.un(("x", SimpleNamespace(cartes=b.Path("."), pieces=["."], niveau=-0.6, mesures=None, trame=None)))
    total, n = {c: sum(f[c] for f in r["fautes"]) for c in b.CAUSES}, (m > 0).sum()
    assert abs(total["bord"] * n - (60 + 120)) < 1  # la colonne décalée, et le millimètre de c qui touche b
    assert abs(total["pièce"] * n - 80) < 1 and total["décision"] == 0 and abs(total["avis"] * n - (1200 - 120 - 80)) < 1
    assert abs(sum(total.values()) - r["faux"]) < 1e-9


def test_dev3_est_ouvert_et_les_preuves_non(tmp_path, monkeypatch):
    import json

    import pytest

    from labo.reel.couples_tetes import noms_de

    lus = []
    monkeypatch.setattr(b, "ProcessPoolExecutor", lambda n: type("E", (), {"__enter__": lambda s: s, "__exit__": lambda *a: None, "map": lambda s, f, L: lus.append([o for o, _ in L]) or []})())
    monkeypatch.setattr(b, "dire", lambda *a: None)
    b.principal(["cartes", "--pieces", "p", "--niveau", "-0.6", "--objets", "e01_basket_basse,e04_montante_toile"])
    assert lus == [["e01_basket_basse", "e04_montante_toile"]]
    for o in ("obj_16_friends_cup", "straw_hat"):
        with pytest.raises(AssertionError):
            b.principal(["cartes", "--pieces", "p", "--niveau", "-0.6", "--objets", o])
    monkeypatch.setenv("HOME", str(tmp_path))
    d = tmp_path / "donnees/dev3-affinite/e01_basket_basse/verite"
    d.mkdir(parents=True)
    (d / "materiaux.json").write_text(json.dumps({"materiaux": [{"id": 1, "nom": "toile"}, {"id": 2, "nom": "gomme"}]}))
    assert noms_de("e01_basket_basse") == {1: "toile", 2: "gomme"}

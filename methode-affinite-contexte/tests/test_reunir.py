"""E151 : réunir des pièces en matières, sur des objets fabriqués où la réponse est connue."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from labo import reunir as R

LOBE, MAT = np.r_[2.5, 2.4, 2.1, 1.8, 1.4, 1.0, 0.6, 0.3, np.zeros(5)], np.full(13, 0.2)
BLANC, BLEU = (0.0, 0.0, 0.0, -0.3), (-0.8, -0.3, 1.1, -2.0)


def objet(reflets, teintes, cotes, n=None, par_piece=40):
    """Un objet d'autant de pièces que de reflets, `par_piece` atomes chacune, qui couvrent les mêmes inclinaisons. `cotes` : cote moyenne entre pièces, `n` : points de chaque pièce."""
    K, h = len(reflets), np.random.default_rng(0)
    n = np.full(K, 100.0) if n is None else np.array(n, float)
    piece = np.repeat(np.arange(K), par_piece)
    A = np.zeros((len(piece), R.FORME.stop))
    A[:, R.CELLULES], A[:, R.SUR] = 10, 60
    A[:, R.FORCE] = 60 * (np.array(reflets)[piece] + h.normal(0, 0.05, (len(piece), 13)))
    A[:, R.FORME] = 10 * np.c_[np.tile(np.linspace(0.4, 0.9, par_piece), K), np.full(len(piece), 0.02)]
    l = np.repeat(np.arange(K), 50)
    P = np.c_[l * 10.0 + np.tile(np.arange(50) / 10, K), np.zeros((len(l), 2))]
    M = {"objet": "essai", "T": np.array(cotes, float) * n[:, None] * n, "n": n, "noeuds": np.full(K, 50), "couleur": 50 * np.array(teintes), "piece": piece, "atomes": A, "bord": np.zeros((K, K)), "reseaux": np.zeros((0, K, K)), "relais": np.arange(K), "l": l, "P": P, "N": P * 0, "noeud": np.arange(len(l)), "e": l * 0 + 1}
    return M | {"sommes": np.stack([np.bincount(piece, y, K) for y in A.T], 1)}


def deux(a=LOBE, b=LOBE, ta=BLANC, tb=BLEU, cote=-1.5):
    """Deux pièces qui se touchent sur tout leur tour, comme un décor et son support."""
    return objet([a, b], [ta, tb], [[4, cote], [cote, 4]]) | {"bord": 9 * (1 - np.eye(2))}


def groupes(M, **k):
    return len(np.unique(R.reunir(M, **k)))


def test_la_cote_seule_reunit_comme_la_chaine():
    from labo.reel.plafond import regrouper

    h = np.random.default_rng(1)
    k, z = np.repeat(np.arange(12), 5), h.normal(size=(12, 3)).repeat(5, 0) + h.normal(0, 0.1, (60, 3))
    S = 2 - ((z[:, None] - z[None]) ** 2).sum(-1)
    u = np.eye(12)[k]
    attendu = regrouper(S.astype(np.float32), k, [-1, 0, 1])
    for x, g in attendu.items():
        ici = R.par_la_cote(u.T @ S @ u, u.sum(0), x)[k]
        assert np.array_equal(ici[:, None] == ici, g[:, None] == g)


def test_un_decor_sur_une_matiere_brillante_ne_fait_qu_une_matiere():
    M = deux()
    assert groupes(M, seuil=0) == 2 and groupes(M) == 1


@pytest.mark.parametrize("autre", [dict(b=0.6 * LOBE), dict(a=MAT, b=MAT), dict(tb=(0.1, 0.0, -0.1, -2.0)), dict(cote=-2.5)], ids=["autre reflet", "mats", "même teinte", "cote très basse"])
def test_l_epreuve_ne_reunit_rien_d_autre(autre):
    assert groupes(deux(**autre)) == 2


def test_une_autre_teinte_de_reflet_est_une_autre_matiere():
    M = deux()
    M["sommes"][1, R.REFLET] = (0.4 * M["sommes"][1, R.CELLULES], 0, 0)
    assert groupes(M) == 2


def test_le_reflet_se_compare_a_geometrie_egale():
    M = deux()
    A, bas = M["atomes"], M["atomes"][:, R.FORME][:, 0] < 6.5
    A[bas, R.FORCE] *= 0.5  # un reflet deux fois plus faible sur les surfaces inclinées, dans les deux pièces
    a, b = np.array([True, False]), np.array([False, True])
    assert R.ecart_de_reflet(M, a, b) < 0.05
    garde = (M["piece"] == 0) == bas  # la première pièce n'est vue qu'inclinée, la seconde que de face
    M["atomes"], M["piece"] = A[garde], M["piece"][garde]
    assert not R.ecart_de_reflet(M, a, b) < 0.05, "rien de comparable ne doit passer pour un même reflet"


def test_l_epreuve_recommence_sur_le_groupe_reuni():
    rouge = (1.2, -0.5, -0.7, -1.0)
    M = objet([LOBE, LOBE, LOBE, MAT], [BLANC, BLEU, rouge, rouge], np.full((4, 4), -1.0) + 5 * np.eye(4))
    M["bord"] = np.array([[0, 9, 0, 1], [9, 0, 9, 1], [0, 9, 0, 1], [1, 1, 1, 0.0]])
    assert R.reunir(M).tolist() == [0, 0, 0, 3]


def test_un_decor_touche_son_support_ou_un_reseau_physique_dit_oui():
    """Deux plastiques brillants, vert et jaune, posés loin l'un de l'autre : le même reflet ne suffit pas à en faire une matière."""
    M = deux()
    loin = M | {"bord": np.zeros((2, 2))}
    assert groupes(M) == 1 and groupes(loin) == 2
    non, oui = (100.0**2 * np.array([[[4, x], [x, 4]]]) for x in (-1.2, 0.7))
    assert groupes(loin | {"reseaux": non}) == 2 and groupes(loin | {"reseaux": np.r_[non, oui]}) == 1
    a_peine = np.array([[0, 2, 9], [2, 0, 9], [9, 9, 0.0]])  # deux onzièmes du tour, comme la semelle et la coque d'une chaussure
    trois = objet([LOBE, LOBE, MAT], [BLANC, BLEU, BLANC], np.full((3, 3), -1.5) + 5.5 * np.eye(3)) | {"bord": a_peine}
    assert groupes(trois) == 3


def test_le_contact_reunit_un_morceau_entoure_et_pas_une_piece_posee_ailleurs():
    """Trois pièces mates : la deuxième est tout entourée par la première, la troisième a la même cote mais ne touche rien."""
    M = objet([MAT] * 3, [BLANC] * 3, [[4, 0.4, 0.4], [0.4, 4, 0.4], [0.4, 0.4, 4]], n=[300, 20, 20])
    M["bord"][0, 1] = M["bord"][1, 0] = 7.0
    assert R.reunir(M, -0.6).tolist() == [0, 1, 2] and R.reunir(M, -0.6, contact=0.5).tolist() == [0, 0, 2]


def test_le_contact_se_mesure_sur_le_plus_petit_des_groupes_reunis():
    T, n = np.array([[4, 9, 0], [9, 4, 0], [0, 0, 4.0]]), np.ones(3)
    n[2] = 3
    F = np.array([[0, 5, 1], [5, 0, 3], [1, 3, 0.0]])  # les deux premières se réunissent : leur contour commun devient 4, tout entier contre la troisième
    assert R.par_la_cote(T, n, -0.9, F, 1).tolist() == [0, 0, 0] and R.par_la_cote(T, n, -1.1, F, 1).tolist() == [0, 0, 2]


def test_une_piece_sans_point_suit_la_plus_proche():
    M = objet([LOBE] * 3, [BLANC] * 3, np.full((3, 3), -3.0), n=[100, 100, 0])
    M["relais"] = np.array([0, 1, 1])
    assert R.reunir(M).tolist() == [0, 1, 1]


def test_resumer_compte_les_points_et_trouve_le_relais():
    x = torch.arange(30.0)
    d = {"objet": "essai", "P": torch.stack([x, x * 0, x * 0], 1), "N": torch.zeros(30, 3), "atome": torch.arange(30) // 2, "aretes": torch.stack([torch.arange(14), torch.arange(1, 15)]), "longueur": torch.arange(14.0), "S": {"n": torch.full((15,), 2.0), "couleur": torch.ones(15, 4)}}
    l = np.repeat([0, 1, 2], (10, 18, 2))
    P = d["P"].numpy()[[1, 3, 12, 14, 16]]
    M = R.resumer(d, l, P, np.ones((5, 5), np.float32), np.ones(5, int), [np.full((5, 5), 2.0)])
    assert M["reseaux"].shape == (1, 3, 3) and M["reseaux"][0, 0, 1] == 12
    assert M["n"].tolist() == [2, 3, 0] and M["relais"].tolist() == [0, 1, 1] and M["T"][0, 1] == 6
    assert M["noeuds"].tolist() == [10, 18, 2] and M["couleur"][:, 0].tolist() == [5, 9, 1]
    assert M["bord"].tolist() == [[0, 4, 0], [4, 0, 13], [0, 13, 0]], "les atomes 4 et 5, puis 13 et 14, sont de part et d'autre"


def test_une_cellule_hors_du_maillage_ne_compte_pas():
    """Son point et sa normale valent zéro : gardée, elle irait à la pièce la plus proche de l'origine et en fausserait la cote."""
    P, N = np.array([[5.0, 0, 0], [0, 0, 0], [6.0, 0, 0]]), np.array([[0, 0, 1.0], [0, 0, 0], [0, 1.0, 0]])
    p, t, e = R.sur_le_maillage(N, P, np.arange(9.0).reshape(3, 3), np.array([1, 0, 2]))
    assert p.tolist() == [[5, 0, 0], [6, 0, 0]] and t.tolist() == [[0, 2], [6, 8]] and e.tolist() == [1, 2]


def test_la_carte_se_lit_comme_les_autres(tmp_path):
    from labo.reel.noter import carte_pleine

    place = {"forme": np.array([3, 4, 2]), "origine": np.array([1, 1]), "cellules": np.array([6, 1, 2, 5, 9])}  # cellules en désordre, comme dans un raster
    t, rangee = R.cellules(place, [True, True, False, True, True], np.array([0, 2, 2, 1]))  # triées : 1, 2, 5, 6, 9
    assert rangee["cellules"].tolist() == [1, 2, 5, 6, 9] and t.tolist() == [0, 2, 0, 2, 1]
    M = objet([LOBE] * 3, [BLANC] * 3, np.zeros((3, 3))) | {"vues": {"essai_d8_p00_v8": (t, rangee)}, "noeuds": np.array([10, 50, 90])}
    assert R.ecrire(M, np.array([0, 1, 1]), -0.3, tmp_path) == 2
    g, couvert = carte_pleine(tmp_path / "essai_d8_p00_v8.npz", (8, 10))
    assert couvert.sum() == 5 * 4 and g[1, 3] == 2 and g[1, 5] == 1, "la matière la plus étendue porte le numéro 1"
    assert np.array_equal(g, carte_pleine(tmp_path / "essai_d8_p00_v8.npz", (8, 10), -0.3)[0])
    with np.load(tmp_path / "essai_surface.npz") as z:
        assert z["matiere"].dtype == np.uint8 and np.array_equal(z["matiere"], (M["l"] == 0).astype(int))


def test_les_mesures_se_rangent_par_atome(tmp_path):
    x = np.zeros((125, 4), np.float32)
    x[R.COUVERTURE:R.COUVERTURE + R.B] = np.log1p([2.0, 2.0, 0.1, 50.0])  # la troisième cellule n'est presque pas éclairée, la dernière compte vingt au plus
    x[R.PROFIL:R.PROFIL + R.B], x[R.INCLINAISON] = [1.0, 3.0, 9.0, 1.0], [0.5, 0.7, 0.9, 1.0]
    torch.save({"x": torch.as_tensor(x[:, [0, 1, 2, 2, 3]])}, tmp_path / "c__0.pt")
    d = {"cas": ["c"], "noeud": [torch.tensor([0, 1, 1, 2])], "sur": [torch.tensor([True, True, False, True, True])], "atome": torch.tensor([0, 0, 1]), "S": {"n": torch.ones(2)}}
    A = R.lire_atomes(d, tmp_path)
    assert A[:, R.CELLULES].tolist() == [3, 1] and np.allclose(A[:, R.SUR], [[4], [20]]) and np.allclose(A[:, R.FORCE], [[8], [20]])
    assert np.allclose(A[:, R.FORME][:, 0], [2.1, 1.0])


def test_un_objet_ne_choisit_jamais_son_reglage():
    h = np.random.default_rng(0)
    A = {o: h.random((len(R.NIVEAUX), len(R.CONTACTS), len(R.SEUILS))) for o in ("a", "b", "c", "d12_jarre")}
    note, choix = R.de_cote(A)
    autre, choix_b = R.de_cote(A | {"a": 1 - A["a"]})
    assert choix["a"] == choix_b["a"] and autre["a"] == pytest.approx(1 - note["a"])
    assert R.de_cote(A | {"d12_jarre": -A["d12_jarre"]})[1] == choix, "un objet hors règle ne choisit pour personne"


def test_chaque_version_reste_dans_sa_part_de_la_grille():
    h = np.random.default_rng(0)
    A = {o: h.random((3, len(R.NIVEAUX), len(R.CONTACTS), len(R.SEUILS))) for o in ("a", "b", "d01_masque", "d02_theiere")}
    J = R.juger(A)
    reglages = {n: [c.split() for c in r["choix"]] for n, r in J.items()}
    assert all(c[1:] == ["0", "0"] for c in reglages["chaîne"]) and all(c[1] == "0" for c in reglages["règle"])
    assert J["contact"]["commun"][0] >= J["règle"]["commun"][0] >= J["chaîne"]["commun"][0] and "rendus vers réels" in J["règle"]


def test_un_reglage_isole_ne_gagne_pas():
    A = np.zeros((1, 9, 1, 2))
    A[0, 1, 0, 0], A[0, 5:8, 0, 1] = 1.0, 0.9
    assert R.choisir(A) == (6, 0, 1)
    B = np.zeros((1, 5, 5, 1))
    B[0, 0, 0], B[0, 2:5, 2:5] = 1.0, 0.7
    assert R.choisir(B)[:2] == (3, 3)


def test_noter_relit_les_cartes_et_la_part_detachee(tmp_path, capsys):
    M = deux() | {"vues": {}}
    M["objet"] = "plate"
    f = R.mesures_de(tmp_path, "t13", "plate")
    f.parent.mkdir(parents=True)
    torch.save(M, f)
    for nom, seuil in (("t13@-0.3", R.SEUIL), ("t13_sans_decor@-0.3", 0)):
        R.ecrire(M, R.reunir(M, -0.3, seuil), -0.3, tmp_path / nom / "plate" / "3d")
        (tmp_path / nom / "reunion.json").write_text(json.dumps({"essai": "t13", "niveau": -0.3, "seuil": seuil, "contact": 0}))
    a = SimpleNamespace(sortie=tmp_path, officielle=False, cartes=sorted(f.parent for f in tmp_path.glob("*/reunion.json")))
    _, r = R.noter_un("plate", a)
    assert r["t13@-0.3"]["tirages"] == [1, 1, 1] and r["t13@-0.3"]["detachee"] == 0
    assert r["t13_sans_decor@-0.3"]["tirages"] == [0] and r["t13_sans_decor@-0.3"]["detachee"] == 0.5
    R.tableau({"plate": r})
    assert "détachée, plate" in capsys.readouterr().out


def test_straw_hat_ne_se_lit_pas(tmp_path):
    with pytest.raises(AssertionError, match="straw_hat"):
        R.principal(["faire", str(tmp_path), "r.json", str(tmp_path), "--essai", "t13", "--niveaux", "-1,-0.3", "--objets", "straw_hat"])


def test_deux_chaines_en_conflit():
    """L'autre chaîne met les pièces 0, 1 et 2 ensemble. 0 et 1 ont une cote faible mais positive : réunies. 2 est négative avec elles : elle reste seule. 3, ailleurs dans l'autre chaîne, ne bouge pas malgré une cote positive."""
    from labo.reunir import reconcilier

    n = np.array([10.0, 20, 10, 10])
    c = np.array([[2, 0.2, -0.5, 0.3], [0.2, 2, -0.5, 0.3], [-0.5, -0.5, 2, 0.3], [0.3, 0.3, 0.3, 2]])
    M = {"n": n, "T": c * n[:, None] * n, "l": np.repeat(np.arange(4), 50)}
    autre = np.repeat([0, 0, 0, 1], 50)
    g, faites = reconcilier(M, np.arange(4), autre)
    assert g.tolist() == [0, 0, 2, 3] and [round(x[0], 3) for x in faites] == [0.2]
    autre[:25] = 1  # la pièce 0 est à cheval : on ne la réunit plus
    assert reconcilier(M, np.arange(4), autre)[0].tolist() == [0, 1, 2, 3]


def test_sous_la_borne_le_reflet_doit_etre_le_meme(monkeypatch):
    """E198 : deux groupes que la cote sépare franchement ne passent l'épreuve du décor que si leurs reflets sont presque identiques."""
    from labo import reunir

    M = {"T": np.array([[0, -5.0], [-5.0, 0]]), "n": np.ones(2), "bord": np.zeros((2, 2)), "relais": np.arange(2)}
    monkeypatch.setattr(reunir, "candidats", lambda M, g, plancher=-2.0: [(0, 1)] if plancher == -np.inf and g[0] != g[1] else [])
    for ecart, serre, groupes in ((0.05, 0, 2), (0.05, 0.10, 1), (0.20, 0.10, 2)):
        monkeypatch.setattr(reunir, "ecart_de_reflet", lambda *a, e=ecart: e)
        assert len(np.unique(reunir.reunir(reunir.avec_serre(M, serre), -0.6))) == groupes


def test_les_vues_d_un_objet_se_lisent_dans_son_dossier(tmp_path):
    from labo.reunir import cas_de

    for x in ("a_d8_p02_v8__0.pt", "a_d8_p00_v8__0.pt", "ab_d8_p00_v8__0.pt", "a_d8_p00_v8__1.pt"):
        (tmp_path / x).touch()
    assert cas_de("a", tmp_path) == ["a_d8_p00_v8", "a_d8_p02_v8"]


def test_un_endroit_jamais_vu_ne_tombe_pas_dans_la_piece_voisine():
    from labo.reunir import pres_des_pieces

    g = np.stack(np.meshgrid(np.arange(10.0), np.arange(10.0)), -1).reshape(-1, 2)
    noeuds = np.c_[g, np.zeros(100)]
    assert pres_des_pieces(np.array([[4.2, 4.2, 0], [9.5, 9.0, 0], [4, 4, 5.0], [15, 4, 0]]), noeuds).tolist() == [True, True, False, False]


def test_niveau_relatif():
    from labo.reunir import dire_niveau, lire_niveau, niveau_relatif, par_la_cote

    # deux matières, trois pièces chacune : dedans +5, entre -9. Puis les mêmes avis décalés de +3, comme sur une vraie photo
    n = np.full(6, 10.0)
    k = np.array([0, 0, 0, 1, 1, 1])
    for plus in (0.0, 3.0):
        Q = np.where(k[:, None] == k, 5.0, -9.0) + plus
        M = {"n": n, "T": Q * n[:, None] * n}
        x = niveau_relatif(M)
        assert abs(x + (5 + plus - 0.35 * 14)) < 1e-9
        assert len(np.unique(par_la_cote(M["T"], n, x))) == 2
    M = {"n": n, "T": np.full((6, 6), 4.0) * n[:, None] * n}  # une seule matière : l'étendue est nulle, la borne protège
    assert len(np.unique(par_la_cote(M["T"], n, niveau_relatif(M)))) == 1
    assert lire_niveau("rel_0.35_10_0.25") == (0.35, 10.0, 0.25) and dire_niveau((0.35, 10.0, 0.25)) == "rel_0.35_10_0.25" and lire_niveau("-0.6") == -0.6


def test_deux_groupes_que_rien_ne_distingue_se_reunissent_malgre_le_niveau():
    jumelles = dict(tb=BLANC, cote=1.5)
    assert groupes(deux(**jumelles), niveau=-3) == 2  # le niveau demande plus que la cote
    assert groupes(R.avec_identique(deux(**jumelles), 0.15, 0.10), niveau=-3) == 1
    for autre in (dict(tb=BLEU, cote=1.5), dict(tb=BLANC, cote=-0.5), dict(tb=BLANC, cote=1.5, b=0.6 * LOBE)):  # autre teinte, avis contraires, autre reflet
        assert groupes(R.avec_identique(deux(**autre), 0.15, 0.10), niveau=-3, seuil=0) == 2, autre


def test_le_reseau_physique_pese_moins_la_ou_une_piece_brille():
    M = objet([LOBE, MAT, MAT], [BLANC] * 3, np.zeros((3, 3)))
    D, P = np.array([[3.0, -2, -2], [-2, 3, -2], [-2, -2, 3]]), np.array([[3.0, 1, 1], [1, 3, 1], [1, 1, 3]])
    w = M["n"][:, None] * M["n"]
    M |= {"T": (D + P) * w, "reseaux": [D * w]}
    Q = R.avec_doute(M, 0.5)["T"] / w
    assert np.isclose(Q[0, 1], 0.5 * -2 + 1.5 * 1) and np.isclose(Q[1, 0], Q[0, 1])  # la première brille
    assert np.isclose(Q[1, 2], -1)  # deux pièces mates : rien ne change
    assert np.isclose(Q[0, 0], 6) and R.avec_doute(M, 1) is M

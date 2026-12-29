"""E149 : le juge des pièces, sur des cas où la réponse est connue. Ni photo, ni carte graphique."""

import numpy as np
import torch

from labo import juge as J

AVIS = ["t13", "M1", "L1"]


def scene(matieres=(0, 0, 1, 1, 2), vues=2, graine=0):
    """Une scène au format d'`ouvrir` : une pièce par entrée de `matieres`, dont chaque avis voit la matière avec un peu de bruit."""
    h = torch.Generator().manual_seed(graine)
    K, m = len(matieres), torch.tensor(matieres)
    n = torch.full((K, vues), 50.0)
    e = torch.zeros(K, int(m.max()) + 2)
    e[torch.arange(K), m + 1] = torch.arange(K) + 100.0
    centre = 2 * torch.nn.functional.one_hot(m, 8).float()
    avis = {}
    for a in AVIS:
        z = centre[:, None] + 0.05 * torch.randn(K, vues, 8, generator=h)
        avis[a] = (z * n[..., None], ((z**2).sum(-1) + 0.1) * n, torch.full((vues,), 3.0))
    mes = torch.rand(K, vues, J.NM, generator=h)
    aretes = torch.stack([torch.arange(K - 1), torch.arange(1, K)])
    return {"n": n, "aire": e.sum(1), "P": torch.randn(K, 3, generator=h) * e.sum(1, keepdim=True), "N": torch.randn(K, 3, generator=h), "e": e, "pas": 1.0, "mes": mes * n[..., None], "mes2": (mes**2 + 0.01) * n[..., None],
            "aretes": aretes, "bord": torch.rand(K - 1, 2 + J.BORDS, generator=h), "avis": avis, "niveaux": {}, "source": f"objet{graine}"}


def lot(*scenes):
    return J.garder_grandes(J.empiler(list(scenes), AVIS, "cpu"))


def modele(L, **k):
    x, c, _ = J.indices(L, J.cotes(L, AVIS), AVIS, **k)
    torch.manual_seed(0)
    return J.Juge(AVIS, x.shape[-1], c.shape[-1], d=32, c=16, couches=2, **k).eval()


def sortie(m, L):
    C = J.cotes(L, AVIS)
    b = J.chaine(C, AVIS, L["la"])
    x, c, vif = J.indices(L, C, AVIS, **J.quoi(m.config))
    return b, m(x, c, vif, b, L["aire"])


def eveiller(m):
    """Une correction non nulle : la dernière couche part de zéro."""
    torch.nn.init.normal_(m.fin[-1].weight, std=0.5, generator=torch.Generator().manual_seed(1))
    return m


def test_au_depart_le_juge_rend_la_cote_de_la_chaine():
    L = lot(scene(), scene((0, 1), graine=1))
    for k in ({}, {"mesures": False}, {"contenu": True}):
        b, M = sortie(modele(L, **k), L)
        assert torch.equal(b, M)


def test_la_sortie_est_symetrique_et_suit_l_ordre_des_pieces():
    r = scene()
    L = lot(r)
    m = eveiller(modele(L))
    b, M = sortie(m, L)
    assert not torch.allclose(b, M) and torch.allclose(M, M.transpose(1, 2), atol=1e-4)
    aire = L["aire"].clone()
    p = torch.tensor([3, 0, 4, 1, 2])
    X = {k: x[:, p] if k in ("n", "aire", "P", "N", "e", "mes", "mes2") or k[-2:] in ("|s", "|c") else x for k, x in L.items()}
    X["aretes"] = p.argsort()[L["aretes"]]
    _, N = sortie(m, X)
    vrais = torch.arange(X["aretes"].shape[2]) < 4  # le reste du tableau est vide
    assert torch.equal(X["aire"], aire[:, p]) and vrais.sum() == 4
    assert torch.allclose(N[0], M[0][p][:, p], atol=1e-3)


def test_une_piece_vide_ne_change_pas_les_autres():
    petite, grande = scene(), scene(tuple([0] * 9), graine=2)
    seule, avec = lot(petite), lot(petite, grande)
    m = eveiller(modele(avec))
    assert torch.allclose(sortie(m, seule)[1][0], sortie(m, avec)[1][0][:5, :5], atol=1e-3)


def test_reunir_deux_pieces_ajoute_leurs_sommes():
    L = lot(scene())
    vers = torch.tensor([[0, 0, 2, 3, 4]])
    r = J.reunir_pieces(L, vers, 5)
    assert torch.allclose(r["n"][0, 0], L["n"][0, 0] + L["n"][0, 1]) and r["aire"][0, 1] == 0
    assert torch.allclose(r["t13|s"][0, 0], L["t13|s"][0, 0] + L["t13|s"][0, 1])
    assert not (r["aretes"] == 1).any()


def test_la_cote_ferme_est_la_moyenne_des_cotes_de_toutes_les_paires():
    h = torch.Generator().manual_seed(0)
    x, y = 0.5 * torch.randn(30, 6, generator=h), 0.5 * torch.randn(20, 6, generator=h) + 0.5
    s = lambda z: (z.sum(0)[None, None], (z**2).sum()[None, None])
    a, b = s(x), s(y)
    L = {"n": torch.tensor([[[30.0], [20.0]]]), "t13|s": torch.stack([a[0][:, 0], b[0][:, 0]], 1)[:, :, None], "t13|c": torch.stack([a[1][:, 0], b[1][:, 0]], 1)[:, :, None], "t13|b": torch.tensor([[2.0]])}
    assert abs(float(J.cotes(L, ["t13"])["t13"][0][0, 0, 1]) - float((2 - torch.cdist(x, y) ** 2).mean())) < 1e-4


def test_les_cibles_pesent_autant_meme_et_autre():
    y, w = J.cibles(lot(scene(), scene((0, 0, 0), graine=3)))
    assert abs(float(w[0][y[0]].sum()) - 0.5) < 1e-5 and abs(float(w[0][~y[0]].sum()) - 0.5) < 1e-5
    assert abs(float(w[1].sum()) - 1) < 1e-5 and float(w[1][~y[1]].sum()) == 0  # une seule matière : que des paires « même »


def test_la_fusion_et_sa_note():
    M = np.where(np.equal.outer([0, 0, 1, 1], [0, 0, 1, 1]), 2.0, -1.0)
    e = np.array([[0, 5, 0], [0, 3, 0], [0, 0, 4], [9, 0, 4]])
    g = J.reunir(M, [5, 3, 4, 4], [-3, 0, 5])
    assert len(set(g[-3])) == 4 and len(set(g[0])) == 2 and len(set(g[5])) == 1
    assert J.ari_des_pieces(g[0], e) == 1.0 and J.ari_des_pieces(g[5], e) == 0.0
    # une cote moyenne se pèse par les aires : la grande pièce décide
    M = np.array([[0, 1, -1], [1, 0, 0.5], [-1, 0.5, 0]])
    assert len(set(J.reunir(M, [10, 1, 1], [0])[0])) == 2


def test_les_augmentations_gardent_des_nombres_finis_et_les_matieres():
    L = J.empiler([scene(graine=i) for i in range(6)] + [scene((0, 1, 1), vues=1, graine=9)], AVIS, "cpu")
    g = torch.Generator().manual_seed(0)
    for _ in range(20):
        X = J.varier(L, AVIS, g)
        C, presents = J.brouiller(J.cotes(X, AVIS), AVIS, g, X["la"])
        x, c, _ = J.indices(X, C, AVIS)
        b = J.chaine(C, AVIS, presents)
        assert all(torch.isfinite(t).all() for t in (x, c, b)) and (X["n"].sum((1, 2)) > 0).all()
        assert torch.allclose(X["e"].sum(1), L["e"].sum(1)) and x.abs().max() < 1e3


def test_aucun_objet_n_est_des_deux_cotes():
    R = [{"source": f"o{i % 40}"} for i in range(200)]
    a, b = J.partager(R, 0.2)
    assert len(a) + len(b) == 200 and not {R[i]["source"] for i in a} & {R[i]["source"] for i in b}


def test_les_essais_retenus_gardent_l_echelle():
    z = torch.ones(4, 32 * 12) / 12**0.5  # douze lectures bout à bout
    assert torch.allclose((J.deux_essais(z, 2) ** 2).sum(1), (z**2).sum(1)) and J.deux_essais(z, 2).shape == (4, 64)


def test_un_objet_en_miettes_garde_ses_grandes_pieces():
    r = scene((0, 1, 1, 0, 2, 2)) | {"niveaux": {4.0: torch.tensor([0, 1, 1, 2, 3, 3])}}
    p = J.limiter(r, 4)  # les aires croissent : les deux premières sortent
    assert p["aire"].tolist() == r["aire"][2:].tolist() and p["aretes"].tolist() == [[0, 1, 2], [1, 2, 3]]
    assert torch.equal(p["bord"], r["bord"][2:]) and p["niveaux"][4.0].tolist() == [0, 1, 2, 2]


def test_la_perte_de_partition_ne_pousse_que_les_couples_mal_ranges():
    y = torch.tensor(np.equal.outer([0, 0, 1], [0, 0, 1]))[None]
    aire, w = torch.ones(1, 3), torch.ones(1, 3, 3) * ~torch.eye(3, dtype=torch.bool)
    juste = torch.where(y, 3.0, -3.0).requires_grad_()
    assert float(J.perte_partition(juste, y, w, aire)) == 0
    faux = torch.full((1, 3, 3), 2.0, requires_grad=True)  # tout est réuni
    p = J.perte_partition(faux, y, w, aire)
    p.backward()
    assert float(p) > 0 and (faux.grad[0][~y[0]] > 0).all() and (faux.grad[0][y[0]] == 0).all()



def test_un_avis_absent_ne_compte_pas():
    r = scene()
    sans = {**r, "avis": {a: x for a, x in r["avis"].items() if a != "M1"}}
    L = J.garder_grandes(J.empiler([r, sans], AVIS, "cpu"))
    assert L["la"].tolist() == [[1, 1, 1], [1, 0, 1]]
    C = J.eteindre(J.cotes(L, AVIS), AVIS, L["la"])
    b = J.chaine(C, AVIS, L["la"])
    w, i, j = J.POIDS, *torch.tensor([[0], [1]])
    attendu = (w["t13"] * C["t13"][0][1, i, j] + w["tetes"] * C["L1"][0][1, i, j]) * (w["t13"] + w["M1"] + w["tetes"]) / (w["t13"] + w["tetes"]) - w["zero"]
    assert torch.allclose(b[1, i, j], attendu) and (C["M1"][0][1] == 0).all()


def test_une_tete_lue_sur_une_vue_sur_deux_donne_la_moyenne_de_cette_vue():
    r = scene()
    s, c, b = r["avis"]["L1"]
    moitie = {**r, "avis": {**r["avis"], "L1": (s * torch.tensor([1.0, 0.0])[None, :, None], c * torch.tensor([1.0, 0.0]), b * torch.tensor([1.0, 0.0]))}}
    seule = {**r, "n": r["n"][:, :1], "mes": r["mes"][:, :1], "mes2": r["mes2"][:, :1], "avis": {a: (x[:, :1], y[:, :1], z[:1]) for a, (x, y, z) in r["avis"].items()}}
    f = lambda q: J.cotes(J.empiler([q], AVIS, "cpu"), AVIS)["L1"][0]
    assert torch.allclose(f(moitie), f(seule), atol=1e-4)


def test_les_couleurs_melangees_ne_changent_que_la_couleur():
    L = lot(scene((0, 0, 1, 1, 2, 2)))
    m = J.melanger_couleurs(L, torch.Generator().manual_seed(3), 1.0)
    autres = [k for k in range(J.NM) if k not in J.DE_LA_BASE]
    assert torch.equal(m["mes"][..., autres], L["mes"][..., autres]) and not torch.allclose(m["mes"][..., J.DE_LA_BASE], L["mes"][..., J.DE_LA_BASE])
    moyenne = lambda X: (X["mes"].sum(2) / X["n"].sum(2)[..., None])[0][:, J.DE_LA_BASE[0]].sort().values
    assert torch.allclose(moyenne(m), moyenne(L), atol=1e-4), "les mêmes couleurs, à d'autres pièces"
    assert torch.equal(m["bord"][..., [0, 1, 2, 5, 6, 7, 8]], L["bord"][..., [0, 1, 2, 5, 6, 7, 8]])
    assert torch.equal(J.melanger_couleurs(L, torch.Generator().manual_seed(3), 0.0)["mes"], L["mes"])


def test_sans_couleur_rien_ne_depend_de_la_couleur():
    r = scene()
    autre = {**r, "mes": r["mes"].clone(), "bord": r["bord"].clone()}
    autre["mes"][..., [*J.DE_LA_BASE, *J.DU_REFLET]] *= 3
    autre["bord"][..., 3:5] += 1
    L, X = lot(r), lot(autre)
    a, b = (J.indices(Y, J.cotes(Y, AVIS), AVIS, couleur=False) for Y in (L, X))
    assert torch.allclose(a[0], b[0]) and torch.allclose(a[1], b[1])

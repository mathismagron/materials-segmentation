"""E146 : découper la surface en pièces, sur des cas où la réponse est connue."""

import numpy as np
import torch

from labo import pieces3d as p3


def damier(cote=24, k=3):
    """Une plaque plane de `cote` x `cote` nœuds, en `k` bandes de matières différentes. Rend l'objet prêt à fusionner et la bande de chaque nœud."""
    y, x = np.mgrid[:cote, :cote].reshape(2, -1)
    bande = torch.as_tensor(x * k // cote)
    n, h = len(x), torch.Generator().manual_seed(0)
    bruit = lambda d, s: s * torch.randn(n, d, generator=h)
    q = torch.nn.functional.one_hot(bande, 8).float() * 3 + bruit(8, 0.1)
    z = torch.nn.functional.one_hot(bande, 8).float() * 3 + bruit(8, 0.1)
    i = torch.arange(n).view(cote, cote)
    a = torch.cat([torch.stack([i[:, :-1].flatten(), i[:, 1:].flatten()]), torch.stack([i[:-1].flatten(), i[1:].flatten()])], 1)
    S = {"n": torch.ones(n), "P": torch.stack([torch.as_tensor(x), torch.as_tensor(y), torch.zeros(n, dtype=torch.long)], 1).float(), "N": torch.tensor([[0.0, 0.0, 1.0]]).repeat(n, 1)}
    S |= {"q": q, "q²": (q**2).sum(1), "couleur": bruit(4, 0.01), "trame": bruit(6, 0.01)}
    for c in ("t13", "M1"):
        S |= {c: torch.stack([z, z + 1], 1) * 4, f"{c}²": torch.stack([(z**2).sum(1), ((z + 1) ** 2).sum(1)], 1) * 4}  # deux vues, quatre cellules par nœud, chaque vue dans son repère
    S["vus"] = torch.full((n, 2), 4.0)
    return {"objet": "plaque", "S": S, "aretes": a, "longueur": torch.ones(a.shape[1]), "biais": {"q": 4.0, "t13": 4.0, "M1": 4.0}, "atome": torch.arange(n)}, bande


def pareil(a, b):
    """Deux partitions égales, aux numéros près."""
    c = np.unique(np.c_[a, b], axis=0)
    return len(c) == len(np.unique(a)) == len(np.unique(b))


def test_fusionner_respecte_le_nombre_et_les_voisins():
    a = torch.tensor([[0, 1, 2, 4], [1, 2, 3, 5]])  # deux morceaux : 0-1-2-3 et 4-5
    S = {"n": torch.ones(6), "x": torch.tensor([[0.0], [0.1], [5.0], [5.1], [0.0], [0.0]])}
    cout = lambda S, a, b: ((S["x"][a[0]] / S["n"][a[0], None] - S["x"][a[1]] / S["n"][a[1], None]) ** 2).sum(1)
    l, photos = p3.fusionner(a, torch.ones(4, 1), S, cout, 3, garder=[5, 4])
    assert int(l.max()) + 1 == 3 and pareil(l.numpy(), [0, 0, 1, 1, 2, 2])
    assert [int(photos[k].max()) + 1 for k in (5, 4)] == [5, 4]
    fin, _ = p3.fusionner(a, torch.ones(4, 1), S, cout, 1)
    assert pareil(fin.numpy(), [0, 0, 0, 0, 1, 1]), "deux morceaux qui ne se touchent pas ne se réunissent jamais"


def test_les_sommes_de_frontiere_se_cumulent():
    a, b = p3.refaire_aretes(torch.tensor([[0, 0, 1], [1, 2, 3]]), torch.tensor([[1.0], [2.0], [4.0]]), torch.tensor([0, 0, 1, 1]))
    assert a.tolist() == [[0], [1]] and b.tolist() == [[6.0]]


def test_trois_bandes_donnent_trois_pieces():
    d, bande = damier()
    l = p3.decouper(d, p3.DEPART, voulu=3, garder=[3])[1][3]
    assert pareil(l.numpy(), bande.numpy())


def test_la_confiance_arrete_la_fusion_aux_vraies_frontieres():
    d, bande = damier()
    l = p3.decouper(d, p3.DEPART, voulu=40, garder=[40])[1][40]
    assert int(l.max()) + 1 == 40
    assert pareil(p3.reunir_sures(d, l, p3.DEPART, [0.0])[0.0].numpy(), bande.numpy())


def test_l_ordre_des_atomes_ne_change_rien():
    d, bande = damier()
    p = torch.randperm(len(bande), generator=torch.Generator().manual_seed(1))
    inverse = p.argsort()
    e = {**{k: x for k, x in d.items() if k != "bord"}, "S": {k: x[p] for k, x in d["S"].items()}, "aretes": inverse[d["aretes"]]}
    l = p3.decouper(e, p3.DEPART, voulu=3, garder=[3])[1][3]
    assert pareil(l.numpy()[inverse.numpy()], bande.numpy())


def test_la_regle_apprise_garde_le_sens_de_chaque_indice():
    h = torch.Generator().manual_seed(0)
    X = torch.randn(400, len(p3.INDICES), generator=h)
    y = X[:, 0] - X[:, 1] > 0
    X[:, 2] = y.float() + 0.1 * torch.randn(400, generator=h)  # une teinte qui change au sein d'une matière : elle ne doit pas devenir une raison de réunir
    r, _ = p3.ajuster([(X, y, torch.ones(400))])
    assert r["poids"][0] > 0 and r["poids"][1] < 0 and r["poids"][2] <= 0


def test_plafond_d_un_decoupage_plus_fin_et_d_un_seul_groupe():
    e = np.array([1, 1, 1, 2, 2, 2, 0, 0])
    assert p3.plafond(e, np.array([0, 1, 1, 2, 2, 3, 4, 4])) == 1.0
    assert p3.plafond(e, np.zeros(8, int)) == 0.0


def test_un_eclat_isole_se_raccroche():
    P = torch.tensor([[float(i), 0.0, 0.0] for i in range(2000)] + [[5.0, 3.0, 0.0]])
    a = torch.stack([torch.arange(1999), torch.arange(1, 2000)])
    b = p3.raccrocher(P, a)
    assert b.shape[1] == 2000 and b[:, -1].tolist() == [5, 2000]


def test_les_vues_d_un_objet_neuf_viennent_de_ses_lectures(tmp_path):
    d = tmp_path / "t13" / "lectures"
    d.mkdir(parents=True)
    for n in ("obj_01_egg_d8_p03_v8", "obj_01_egg_d8_p00_v8", "obj_010_d8_p00_v8"):
        (d / f"{n}.pt").touch()
    assert p3.cas_de("obj_01_egg", tmp_path) == ["obj_01_egg_d8_p00_v8", "obj_01_egg_d8_p03_v8"]

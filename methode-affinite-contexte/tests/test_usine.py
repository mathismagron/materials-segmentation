"""Règle de vérité, découpe des frontières et stockage du nouveau simulateur (`labo/sim2`). Sans GPU ni données."""

import math
import random
from types import SimpleNamespace

import numpy as np
import pytest
import torch

pytest.importorskip("cv2")  # groupe de dépendances `simulateur`

from labo.sim2 import matieres as M
from labo.sim2.banque import Fiches
from labo.sim2.stockage import A, B, _delta, _entier, coder, decoder
from labo.sim2.usine import couper, normales

PAS = 0.3


def setup_module():
    """Une petite table de tuiles : la règle ne lit que des mesures, pas les images."""
    plat = lambda x: [x] * 6
    Fiches.table = {k: {"cote": 40.0, "famille": k, "genre": "relief", "vue": plat(v), "fin": plat(0.01), "r_moyen": 0.0, "s_moyen": 0.0}
                    for k, v in {"relief-toile-0": 0.3, "relief-toile-1": 0.28, "relief-serge-0": 0.3, "relief-bois_pores-0": 0.08, "relief-lisse-0": 0.01}.items()}


def teardown_module():
    Fiches.table = None


def matiere(**k):
    m = {"sorte": "plastique_satine", "nom": "x", "sur": "plastique", "metal": 0.0, "f0": [0.04] * 3, "r": 0.3, "w2": 0.0, "ratio2": 1.0, "sheen": 0.0, "vernis": 0.0, "vernis_r": 0.06, "A": None}
    return m | k


def metal(nom, r=0.3, A=None):
    return matiere(sorte="metal", sur="metal", metal=1.0, f0=list(M.METAUX[nom]), r=r, A=A)


def test_un_metal_garde_son_etiquette_sous_toutes_ses_finitions():
    for r in (0.05, 0.2, 0.6):
        assert not M.separables(metal("acier"), metal("acier", r), PAS)
    assert not M.separables(metal("aluminium", 0.1), metal("aluminium", 0.3, ("relief", "toile", 0)), PAS)
    assert M.separables(metal("acier"), metal("cuivre"), PAS) and M.separables(metal("nickel"), metal("or"), PAS)
    assert not M.separables(metal("acier"), metal("chrome"), PAS)  # deux gris que rien ne distingue
    terne = metal("aluminium") | {"f0": [0.38 * x for x in M.METAUX["aluminium"]]}
    assert not M.separables(metal("aluminium"), terne, PAS)  # nervures usinées et corps brut de `moka_pot`


def test_bois_cuir_pierre_et_ceramique_gardent_la_leur_brute_ou_polie():
    for sur in M.NATURELLES:
        assert not M.separables(matiere(sur=sur, r=0.25), matiere(sur=sur, r=0.8), PAS)
        assert M.separables(matiere(sur=sur, r=0.8), matiere(sur=sur, r=0.8, vernis=1.0), PAS)  # une laque est une autre substance


def test_deux_plastiques_lisses_ne_se_separent_que_par_une_brillance_nette():
    assert not M.separables(matiere(r=0.3), matiere(r=0.36), PAS)
    assert M.separables(matiere(r=0.1), matiere(r=0.6), PAS)
    assert M.separables(matiere(), metal("acier"), PAS)


def test_la_trame_visible_decide():
    toile = matiere(sur="tissu", A=("relief", "toile", 0), r=0.8)
    assert not M.separables(toile, matiere(sur="tissu", A=("relief", "toile", 1), r=0.5), PAS)  # même trame, autre lustre
    assert M.separables(toile, matiere(r=0.8), PAS)  # tissu contre plastique lisse aussi mat


def test_separables_est_symetrique():
    alea = random.Random(0)
    refs = [None, ("relief", "toile", 0), ("relief", "serge", 0), ("relief", "bois_pores", 0), ("relief", "lisse", 0)]
    ms = [matiere(sur=alea.choice(["plastique", "tissu", "bois", "cuir"]), r=alea.uniform(0.05, 1), sheen=alea.choice([0, 0.5]), vernis=alea.choice([0, 1]), A=alea.choice(refs)) for _ in range(30)]
    ms += [metal(alea.choice(sorted(M.METAUX)), alea.uniform(0.05, 0.6)) for _ in range(15)]
    assert all(M.separables(a, b, PAS) == M.separables(b, a, PAS) for a in ms for b in ms)
    assert not any(M.separables(a, a, PAS) for a in ms)


def grille(n=30):
    u = np.linspace(-10, 10, n)
    X, Y = np.meshgrid(u, u, indexing="ij")
    v = np.stack([X, Y, 0 * X], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    f = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    m = SimpleNamespace(v=v, f=f, n=normales(v, f), piece=np.zeros(len(f), int), uv=v[f][:, :, :2].reshape(-1, 2).copy())
    return m


def aire(m):
    return np.linalg.norm(np.cross(m.v[m.f[:, 1]] - m.v[m.f[:, 0]], m.v[m.f[:, 2]] - m.v[m.f[:, 0]]), axis=1) / 2


def test_couper_suit_la_frontiere_exacte():
    m, champ = grille(), lambda x: 6.0 - np.linalg.norm(x, axis=1)
    couper(m, champ)
    d = champ(m.v)[m.f]
    assert not ((d > 0.05).any(1) & (d < -0.05).any(1)).any()  # plus aucune face à cheval
    dedans = champ(m.v[m.f].mean(1)) > 0
    assert abs(aire(m)[dedans].sum() / (math.pi * 36) - 1) < 0.01 and abs(aire(m).sum() - 400) < 1e-6
    assert np.allclose(m.uv.reshape(-1, 3, 2), m.v[m.f][:, :, :2]) and len(m.piece) == len(m.f)
    assert (np.cross(m.v[m.f[:, 1]] - m.v[m.f[:, 0]], m.v[m.f[:, 2]] - m.v[m.f[:, 0]])[:, 2] >= 0).all()


def test_stockage_perd_moins_que_le_bruit_du_capteur():
    x = torch.exp(torch.linspace(math.log(1e-5), math.log(1.0), 4000))[:, None]
    y = decoder(_entier(_delta(coder(x))))
    assert ((x - y).abs() <= 0.27 * torch.sqrt(A + B * x) + 1e-7).all()


def test_nervures_sans_changer_de_matiere():
    """Loi v5 : les triangles nervurés gardent la vraie matière de leur plastique, et rien d'autre ne bouge."""
    from labo.sim2.usine import nervurer

    n = 40
    x, y = np.meshgrid(np.linspace(0, 60, n), np.linspace(0, 60, n))
    v = np.stack([x.ravel(), y.ravel(), np.zeros(n * n)], 1)
    a = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    f = np.concatenate([np.stack([a, a + 1, a + n], 1), np.stack([a + 1, a + n + 1, a + n], 1)])
    vus = 0
    for g in range(12):
        m = SimpleNamespace(v=v.copy(), n=np.tile([0.0, 0, 1], (len(v), 1)), f=f.copy(), piece=(f.min(1) % n > n // 2).astype(int))
        m.mat = m.piece.copy()
        mats, vrais = [matiere(), matiere(sur="tissu", sorte="tissu")], [0, 1]
        nervurer(m, mats, vrais, random.Random(g), np.random.default_rng(g), 60.0)
        assert len(mats) == len(vrais) and set(vrais[2:]) <= {0} and m.mat.max() < len(mats)
        assert (np.array(vrais)[m.mat] == m.piece).all()
        assert all(k["A"][0] == "relief" and k["r"] == mats[0]["r"] for k in mats[2:])
        vus += len(mats) > 2 and (m.mat > 1).any()
    assert vus >= 4


class ToutesTuiles(dict):
    """N'importe quelle tuile : sa pente visible dépend de son nom, entre lisse et trame franche."""

    def __missing__(self, k):
        return {"cote": 40.0, "famille": k, "genre": "relief", "vue": [(sum(map(ord, k.rsplit("-", 1)[0])) % 7) * 0.05] * 6, "fin": [0.01] * 6, "r_moyen": 0.0, "s_moyen": 0.0}


def test_des_voisines_surement_separables(monkeypatch):
    """Loi v6 : deux ou trois matières du même genre, que la règle de vérité sépare toujours."""
    from labo.sim2.matieres import ECLATS, ETOFFES, METAUX, TEINTES_METAL, separables, voisines

    monkeypatch.setattr(Fiches, "table", ToutesTuiles())

    assert {x for l in TEINTES_METAL.values() for x in l} == set(METAUX)
    genres = {}
    for g in range(300):
        s, genre, n = voisines(random.Random(g), 2 + g % 4, "tout", PAS)
        assert all(separables(a, b, PAS) for i, a in enumerate(s) for b in s[:i])
        assert all(x["sorte"] in {"metaux": ("metal",), "eclats": ECLATS, "etoffes": ETOFFES}[genre] for x in s[:n])
        genres.setdefault(genre, []).append(n)
    assert all(np.mean(np.array(x) >= 2) > 0.9 for x in genres.values()) and len(genres) == 3
    couleurs = {k: c for c, l in TEINTES_METAL.items() for k in l}
    deux = [len({couleurs[x["nom"]] for x in s[:n]}) >= 2 for g in range(300) for s, genre, n in [voisines(random.Random(g), 3, "tout", PAS)] if genre == "metaux"]
    assert np.mean(deux) > 0.9


def test_l_eclat_seul(monkeypatch):
    """Loi v7 : les voisines n'ont aucune trame, la règle les sépare quand même, et elles sont marquées pour partager leur couleur."""
    from labo.sim2.matieres import ECLATS, separables, voisines

    monkeypatch.setattr(Fiches, "table", ToutesTuiles())
    for g in range(100):
        s, genre, n = voisines(random.Random(g), 2 + g % 3, "tout", PAS, genre="eclat seul")
        assert genre == "eclats" and all(x["A"] is None and x["sorte"] in ECLATS and x["voisine"] for x in s[:n])
        assert not any(x.get("voisine") for x in s[n:])
        assert all(separables(a, b, PAS) for i, a in enumerate(s) for b in s[:i])


def test_les_anciennes_lois_tirent_les_memes_metaux(monkeypatch):
    monkeypatch.setattr(Fiches, "table", ToutesTuiles())
    a, b = random.Random(3), random.Random(3)
    assert [M.substance(a, "metal", PAS)["nom"] for _ in range(20)] == [M.substance(b, "metal", PAS, None)["nom"] for _ in range(20)]

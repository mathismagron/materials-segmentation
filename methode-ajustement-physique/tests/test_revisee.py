"""Garde-fous de la chaîne révisée d'E015 et E016. Scènes jouets, sans données."""

import numpy as np

from matseg import ajustement as aj
from matseg import calcul, chaine
from matseg.etape_b import COULEURS, PROPRE, simuler
from matseg.mesures import normer


def scene(n_points=150, n_vues=40, graine=0):
    rng = np.random.default_rng(graine)
    i = np.repeat(np.arange(n_points), n_vues)
    v = normer(np.array([0.0, 0.0, 1.0]) + 0.5 * rng.standard_normal((len(i), 3)))
    l = normer(v[:, None] + 0.35 * rng.standard_normal((len(i), 30, 3))).astype(np.float32)
    lv = np.einsum("nki,ni->nk", l, v).astype(np.float32)
    d = {"i": i, "v": v, "l": l, "lv": lv, "n0": np.tile([0.0, 0.0, 1.0], (n_points, 1))}
    d["drapeaux"], d["ok"] = np.zeros(l.shape[:2], np.uint8), np.ones(l.shape[:2], bool)
    return d, rng


def test_portage_pytorch_donne_les_memes_couts():
    d, rng = scene()
    materiau, couleur = np.arange(150) % 2, rng.integers(0, len(COULEURS), 150)
    m = simuler(d, [0.1, 0.4], materiau, couleur, PROPRE, rng)
    reference, _, _ = aj.couts(d, m, d["n0"], d["drapeaux"] == 0, 0.0, True, chaine.PLANCHER, chaine.RASANT, metaux=True)
    t = calcul.tenseurs(d, m, 0, len(d["i"]), calcul.appareil("cpu"))
    gris, metal, n_mesures = calcul.couts(t, t["n0"], chaine.PLANCHER, chaine.RASANT, True)
    assert np.allclose(gris.numpy(), reference.gris, rtol=1e-6, atol=1e-9)
    assert np.allclose(metal.numpy(), reference.metal, rtol=1e-4, atol=1e-6)
    assert (n_mesures.numpy() == aj.nombre_de_mesures(d, d["n0"], d["drapeaux"] == 0, chaine.RASANT)).all()


def test_lots_ne_coupent_aucun_point():
    i = np.repeat(np.arange(50), np.random.default_rng(0).integers(1, 9, 50))
    tranches = calcul.lots(i, 20)
    assert tranches[0][0] == 0 and tranches[-1][1] == len(i)
    for (a, b), (c, _) in zip(tranches[:-1], tranches[1:]):
        assert b == c and i[b - 1] != i[b]


def test_chaine_revisee_resiste_aux_ombres_manquees():
    d, rng = scene(n_points=200)
    materiau, couleur = (np.arange(200) >= 100).astype(int), rng.integers(0, len(COULEURS), 200)
    m = simuler(d, [0.1, 0.4], materiau, couleur, PROPRE, rng)
    m = m * np.where(rng.random(m.shape[:2]) < 0.01, 0.2, 1.0)[..., None].astype(np.float32)
    points = np.c_[np.arange(200) % 10, np.arange(200) // 10, np.zeros(200)].astype(float)
    r = chaine.segmenter_revisee(d, m, points, np.ones(200, bool), metaux=False, device="cpu")
    assert r["k"] == 2 and aj.ari(r["etiquettes"], materiau) > 0.95


def test_mesure_saturee_compte_comme_borne_basse():
    d, rng = scene()
    m = simuler(d, [0.05], np.zeros(150, int), np.zeros(150, int), PROPRE, rng)
    sature = m.mean(-1) > 1.0
    assert 10 < sature.sum() < 0.05 * sature.size
    d["drapeaux"] = np.where(sature, 4, 0).astype(np.uint8)
    m = np.minimum(m, 1.0)
    dev = calcul.appareil("cpu")
    t = calcul.tenseurs_robustes(d, m, 0, len(d["i"]), dev)
    nl, nv, _ = calcul.angles(t, t["n0"])
    oka = (nl > chaine.RASANT) & (nv > chaine.RASANT)
    w = (1.0 / (t["gris"].clamp(min=0) + chaine.PLANCHER) ** 2).double()
    b = calcul.bases(t, t["n0"], w, t["valide"] & oka)
    mats = [(np.nan, 0.0, 0.0, 0.0, 0), (0.05, 0.04, 0.04, 0.04, 0)]
    sans = calcul.cout_materiaux(t, b, mats).numpy()
    avec = calcul.cout_materiaux(t, b, mats, calcul.satures(t, b, oka, chaine.PLANCHER)).numpy()
    touche = np.bincount(d["i"], sature.sum(1), 150) > 0
    assert (avec[touche, 0] > sans[touche, 0] + 0.5).all()
    assert np.allclose(avec[:, 1], sans[:, 1], atol=1e-3)


def test_graphe_sans_arete_entre_faces_opposees():
    rng = np.random.default_rng(0)
    xy = rng.random((200, 2))
    points = np.r_[np.c_[xy, np.zeros(200)], np.c_[xy, np.full(200, 0.001)]]
    normales = np.r_[np.tile([0.0, 0.0, -1.0], (200, 1)), np.tile([0.0, 0.0, 1.0], (200, 1))]
    i, j = aj.graphe_voisins(points, 6).nonzero()
    assert ((i < 200) != (j < 200)).any()
    i, j = aj.graphe_voisins(points, 6, normales).nonzero()
    assert not ((i < 200) != (j < 200)).any()


def test_chemin_d_elagage_retire_le_materiau_inutile():
    rng = np.random.default_rng(0)
    points = rng.random((300, 3))
    vrai = (points[:, 0] > 0.5).astype(int)
    u = np.where(np.arange(2)[None] == vrai[:, None], 0.0, 20.0)
    u = np.c_[u, np.full(300, 5.0)]
    chemin = chaine.chemin_d_elagage(u, aj.graphe_voisins(points, 10), 0.3)
    assert [len(c[0]) for c in chemin] == [3, 2, 1]
    assert chemin[1][0] == [0, 1] and aj.ari(chemin[1][1], vrai) == 1.0
    assert chemin[1][2] - chemin[0][2] < 1.0 < chemin[2][2] - chemin[1][2]

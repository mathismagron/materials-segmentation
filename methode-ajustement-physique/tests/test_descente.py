"""Garde-fous de la descente au point d'E019. Scènes jouets, sans données."""

import numpy as np

from matseg import descente


def plaque(cote=60, graine=0):
    """Une plaque de points : aucun pic à gauche, 5 % de pics à droite, 10 mesures par point."""
    rng = np.random.default_rng(graine)
    x, y = np.meshgrid(np.arange(cote, dtype=float), np.arange(cote, dtype=float))
    tous = np.stack([x.ravel(), y.ravel(), np.zeros(cote * cote)], 1)
    verite = (tous[:, 0] >= cote / 2).astype(int)
    R = np.full(len(tous), 10)
    return tous, verite, {"R": R, "K": rng.binomial(R, 0.05 * verite)}


def test_le_cout_prefere_le_bon_taux():
    u = descente.cout(np.array([100, 100]), np.array([0, 5]), np.array([0.001, 0.05]))
    assert u.argmin(1).tolist() == [0, 1]


def test_la_fenetre_retrouve_une_frontiere_sans_arete():
    tous, verite, c = plaque()
    e = descente.par_fenetre(tous, np.ones(len(tous), bool), c, np.array([0.001, 0.05]))
    assert (e == verite).mean() > 0.9


def test_la_coupe_retrouve_la_frontiere_si_lam_est_faible_et_lisse_tout_sinon():
    tous, verite, c = plaque()
    vus, taux = np.ones(len(tous), bool), np.array([0.001, 0.05])
    assert (descente.par_coupe(tous, vus, c, taux, lam=0.3) == verite).mean() > 0.9
    assert len(np.unique(descente.par_coupe(tous, vus, c, taux, lam=30.0))) == 1


def test_juger_compte_les_cotes():
    r = descente.juger(np.array([0, 0, 1, 1]), np.array([0, 0, 1, -1]), np.array([True, True, True, False]))
    assert r["k"] == 2 and r["points_a_mesures"]["part_dans_son_groupe"] == [1.0, 1.0] and r["points_a_mesures"]["groupes_distincts"]


def test_la_chimere_garde_chaque_sphere_de_son_cote():
    rng = np.random.default_rng(0)
    u = rng.standard_normal((4000, 3))
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    tous = np.concatenate([30 * u[:2000] + [5.0, 0, 0], 30 * u[2000:] + 1e4])
    vus = np.ones(4000, bool)
    c = {"R": (u[:, 2] > 0).astype(int)}
    for forme, part in (("moitie_0", 0.5), ("moitie_90", 0.5), ("tache_boule", 0.03), ("tache_mate", 0.97)):
        positions, garde, verite, (axe, e1, e2) = descente.chimere(forme, tous, vus, c)
        assert (verite == (np.flatnonzero(garde) >= 2000)).all()
        assert abs(verite.mean() - part) < 0.03 and abs(len(positions) - 2000) < 150
        assert np.abs(np.linalg.norm(positions, axis=1) - 30).max() < 2 and axe[2] > 0.95

import numpy as np

from matseg import invariant, lobes
from tests.test_lobes import scene_jouet


def test_diffus_colore_hors_lambert_ne_laisse_aucune_trace():
    """Un diffus coloré qui s'écarte de Lambert par des formes retirées ne change rien aux sommes : la couleur est
    éliminée par construction, et non seulement en moyenne."""
    base = scene_jouet(0.1, np.array([0.04, 0.04, 0.04]), np.zeros(3))
    nl = np.einsum("pkj,j->pk", base["l"], base["n"][0])
    lv = base["lv"]
    sommes = []
    for albedo in (np.zeros(3), np.array([0.8, 0.3, 0.05]), np.array([0.05, 0.05, 0.9])):
        d = dict(base)
        ecart = 1 + 0.3 * lv + 0.2 * nl + 0.5 * (1 - nl.clip(0, 1)) ** 5
        q_diffus = albedo[None, None] * ecart[..., None]
        d["m"] = (base["m"] + q_diffus * np.clip(nl, 0.01, None)[..., None] / np.pi).astype(np.float32)
        with invariant.diffus_invariant():
            sommes.append(lobes.statistiques(d))
    for S in sommes[1:]:
        assert np.allclose(S["qs"], sommes[0]["qs"], rtol=1e-3, atol=1e-6)
        assert np.allclose(S["qq"], sommes[0]["qq"], rtol=1e-3, atol=1e-6)


def test_lobe_gris():
    with invariant.diffus_invariant():
        S = lobes.statistiques(scene_jouet(0.1, np.array([0.06, 0.03, 0.01]), np.array([0.2, 0.2, 0.2])))
    j, A, _ = lobes.meilleur_lobe(S)
    assert np.allclose(A[0], A[0].mean())


def test_normale_fausse_ne_laisse_pas_passer_la_couleur():
    """E034 : le diffus coloré vu sous une normale fausse de 5° disparaît des sommes, quelle que soit sa couleur."""
    base = scene_jouet(0.1, np.array([0.04, 0.04, 0.04]), np.zeros(3))
    n_vraie = np.array([np.sin(np.radians(5)), 0.0, np.cos(np.radians(5))])
    nl_vrai = np.einsum("pkj,j->pk", base["l"], n_vraie)
    sommes = []
    for albedo in (np.zeros(3), np.array([0.8, 0.3, 0.05])):
        d = dict(base)
        d["m"] = (base["m"] + albedo[None, None] * np.clip(nl_vrai, 0, None)[..., None] / np.pi).astype(np.float32)
        with invariant.diffus_invariant(invariant.FORMES_E034):
            sommes.append(lobes.statistiques(d))
    assert np.allclose(sommes[1]["qs"], sommes[0]["qs"], rtol=1e-3, atol=1e-6)
    assert np.allclose(sommes[1]["qq"], sommes[0]["qq"], rtol=1e-3, atol=1e-6)

"""E048 : l'observateur retrouve un modèle exact, et sépare un grand écart mieux qu'un placebo."""

import numpy as np

from matseg import separabilite as S


def test_observateur_sur_modele_exact():
    d = S.observations("martine", 600)
    bruit = S.BRUITS["ideal"]
    nuis = S.nuisances(d, bruit, graine=3)
    base = S.materiau(0.15, S.F0_PLASTIQUE)
    autre = S.materiau(0.45, S.F0_PLASTIQUE)
    st = S.statistiques(d, S.simuler(d, base, bruit, nuis), bruit)
    st_autre = S.statistiques(d, S.simuler(d, autre, bruit, nuis), bruit)
    haut = np.nonzero(d["expose"] & st["utiles"])[0]
    z1, z2 = haut[:30], haut[30:60]
    # chi² par mesure proche de 1 : la couleur éliminée et le bruit pondéré sont cohérents
    n_mesures = 3 * np.isin(d["i"], z1).sum()
    assert 0.8 < S.cout(st, z1) / n_mesures < 1.3
    # rugosité et force retrouvées sur la zone
    A, B, C = st["a"][z1].sum(0), st["b"][z1].sum(0), st["c"][z1].sum(0)
    g = (A[None] - np.clip(B, 0, None) ** 2 / C).sum(1).argmin()
    assert abs(np.log(S.GRILLE[g] / 0.15)) < np.log(1.15)
    assert np.allclose(B[g] / C[g], S.F0_PLASTIQUE, rtol=0.15)
    # un rapport de rugosité de 3 l'emporte largement sur le placebo
    assert S.gain(st, z1, st_autre, z2) > 100 * max(S.gain(st, z1, st, z2), 1.0)


def test_la_couleur_ne_change_pas_le_modele_sans_bruit():
    d = S.observations("martine", 300)
    bruit = {**S.BRUITS["ideal"]}
    nuis = S.nuisances(d, bruit, graine=5)
    base = S.materiau(0.2, S.F0_PLASTIQUE)
    y = S.simuler(d, base, bruit, nuis)
    nuis2 = {**nuis, "rho": nuis["rho"][::-1].copy()}
    y2 = S.simuler(d, base, bruit, nuis2)
    zone = np.nonzero(d["expose"])[0][:40]
    st, st2 = S.statistiques(d, y, bruit), S.statistiques(d, y2, bruit)

    def meilleur(s):
        A, B, C = s["a"][zone].sum(0), s["b"][zone].sum(0), s["c"][zone].sum(0)
        return (A[None] - np.clip(B, 0, None) ** 2 / C).sum(1).argmin()

    assert meilleur(st) == meilleur(st2)

"""Garde-fous des groupes d'E020. Scènes jouets, sans données."""

import numpy as np

from matseg import descente, groupes
from tests.test_descente import plaque


def scene(taux_droite):
    tous, verite, c = plaque()
    c["K"] = np.random.default_rng(1).binomial(c["R"], taux_droite * verite)
    vus = np.ones(len(tous), bool)
    return tous, verite, vus, c, descente.fenetres(tous, vus, c)


def test_deux_matieres_donnent_deux_groupes_et_la_bonne_frontiere():
    tous, verite, vus, c, f = scene(0.05)
    for taux in (groupes.modes(f, c["R"], c["K"], 0.001), groupes.melange(c["R"], c["K"], 0.001)):
        assert len(taux) == 2 and taux[0] < 0.005 and 0.03 < taux[1] < 0.07
        assert (descente.par_fenetre(tous, vus, c, taux, f) == verite).mean() > 0.9


def test_une_seule_matiere_donne_un_groupe():
    for taux_droite, attendu in ((0.0, 0.001), (None, 0.05)):
        tous, verite, vus, c, f = scene(0.0)
        if taux_droite is None:
            c["K"] = np.random.default_rng(2).binomial(c["R"], 0.05)
            f = descente.fenetres(tous, vus, c)
        for taux in (groupes.modes(f, c["R"], c["K"], 0.001), groupes.melange(c["R"], c["K"], 0.001)):
            assert len(taux) == 1 and abs(taux[0] - attendu) < 0.01

"""Le score global S est fixé avant les essais : ces valeurs figées signalent tout changement de définition."""

import copy
from pathlib import Path

import pytest

from affinite_contexte.score_global import lire, score, termes

RESULTATS = Path(__file__).resolve().parents[1] / "resultats"


@pytest.mark.parametrize("fichier, attendu", [("final", 0.580), ("t10_t11_poids", 0.610), ("t13", 0.530), ("t12", 0.515)])
def test_versions_publiees(fichier, attendu):
    assert score(lire(RESULTATS / f"{fichier}.json")) == pytest.approx(attendu, abs=6e-4)


def test_termes_de_t09():
    t = termes(lire(RESULTATS / "final.json"))
    attendus = dict(realistes=0.785, banc_sans_bol=0.894, bol=0.0, moka=0.374, sneakers=0.281, lego=0.883, temoins=0.846)
    assert t == pytest.approx(attendus, abs=1.1e-3)


def test_un_cas_manquant_annule_le_score():
    s = copy.deepcopy(lire(RESULTATS / "final.json"))
    s["moka"]["30"] = None
    assert score(s) is None

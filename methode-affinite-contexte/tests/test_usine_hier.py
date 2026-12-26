"""La loi v1 refait les scènes d'hier. `recettes_v1.json` : quarante recettes du lot publié `temoin_corrige` (graines 2000 à 2999, commit 4e31054).

Il faut les ressources de l'usine (modèles, scans, banque de tuiles) dans `SIM2`, par défaut `~/s` : sans elles, le test se saute."""

import json
import os
from pathlib import Path

import pytest

RACINE = Path(os.environ.get("SIM2", Path.home() / "s"))
if not (RACINE / "glb/modeles.json").exists() or not (RACINE / "banque/fiches.json").exists() or not (RACINE / "chaussures").exists():
    pytest.skip("pas de ressources de l'usine", allow_module_level=True)

from labo.sim2.usine import Ressources, fabriquer

RECETTES = json.loads((Path(__file__).parent / "recettes_v1.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def res():
    return Ressources(RACINE)


@pytest.mark.parametrize("r", RECETTES, ids=lambda r: str(r["n"]))
def test_la_graine_d_hier_redonne_sa_scene(res, r):
    desc, _ = fabriquer(r["n"], res, jumeau=r["jumeau"])
    lu = {"famille": desc["famille"], "source": desc["source"], "K": len(desc["mats"]), "vues": len(desc["C"]), "pas": round(desc["pas"], 3), "couleurs": desc["couleurs"], "mats": [m["nom"] for m in desc["mats"]]}
    assert lu == {c: r[c] for c in lu}

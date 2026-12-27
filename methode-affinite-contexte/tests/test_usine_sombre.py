"""La loi `sombre` s'ajoute à `v2` sans rien lui changer. `empreintes_v2.json` : somme de trente scènes v2 refaites avant l'ajout.

Comme `test_usine_hier.py`, il faut les ressources de l'usine dans `SIM2` (par défaut `~/s`) : sans elles, le test se saute.
`python -m tests.test_usine_sombre` réécrit les empreintes."""

import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pytest
import torch

RACINE = Path(os.environ.get("SIM2", Path.home() / "s"))
if not (RACINE / "glb/modeles.json").exists() or not (RACINE / "banque/fiches.json").exists() or not (RACINE / "chaussures").exists():
    pytest.skip("pas de ressources de l'usine", allow_module_level=True)

from labo.sim2.usine import Ressources, fabriquer

EMPREINTES = Path(__file__).parent / "empreintes_v2.json"
GRAINES = range(10000, 10030)


@pytest.fixture(scope="module")
def res():
    torch.set_num_threads(1)
    return Ressources(RACINE)


def empreinte(res, graine):
    desc, geo = fabriquer(graine, res, tour=graine % 2 == 0, loi="v2")
    s = hashlib.sha256(json.dumps(desc, sort_keys=True).encode())
    for k in sorted(geo):
        s.update(k.encode() + np.ascontiguousarray(geo[k]).tobytes())
    return s.hexdigest()[:16]


@pytest.mark.parametrize("graine", GRAINES)
def test_la_loi_v2_ne_change_pas_d_un_octet(res, graine):
    assert empreinte(res, graine) == json.loads(EMPREINTES.read_text())[str(graine)]


@pytest.mark.parametrize("graine", range(20000, 20012))
def test_sombre_deux_matieres_non_metalliques_tres_sombres(res, graine):
    """`fabriquer` vérifie elle-même que les matières sont séparables deux à deux (`verifier_scene`)."""
    desc, geo = fabriquer(graine, res, loi="sombre")
    assert desc["loi"] == "sombre" and 2 <= len(desc["mats"]) <= 5
    coins = np.repeat(geo["e"], 3)
    rho = np.asarray(geo["rho"], float).mean(1)
    sombres = [k for k, m in enumerate(desc["mats"]) if not m["metal"] and np.median(rho[coins == k]) < 0.08]
    assert len(sombres) >= 2


if __name__ == "__main__":
    torch.set_num_threads(1)
    r = Ressources(RACINE)
    EMPREINTES.write_text(json.dumps({str(g): empreinte(r, g) for g in GRAINES}))

"""`exr_v1` doit rester celui de `methode/hybride-unifie`, au bit près."""

import subprocess
import types

import numpy as np
import pytest

from affinite_contexte.recoloration import MODES, recolorer_exr

# Correction du contrôle de recoloration, fusionnée dans `methode/hybride-unifie`
REF = "6cbe4b61539b0a20e1d1af68bf53940670f23940:methode-hybride-unifie/src/hybride_unifie/"


def _source(nom):
    r = subprocess.run(["git", "show", REF + nom], capture_output=True)
    if r.returncode:
        pytest.skip("commit de référence absent : git fetch origin methode/hybride-unifie")
    return r.stdout.decode("utf-8")


@pytest.mark.parametrize("mode", MODES)
def test_identique_a_la_reference(mode, monkeypatch):
    texte = _source("fusion.py")
    debut = texte.index("def appliquer_recoloration_diffuse_non_isometrique")
    fin = texte.index("\ndef ", debut + 10)
    fusion = types.ModuleType("hybride_unifie.fusion")
    exec("from __future__ import annotations\nimport numpy as np\n" + texte[debut:fin], fusion.__dict__)
    monkeypatch.setitem(__import__("sys").modules, "hybride_unifie", types.ModuleType("hybride_unifie"))
    monkeypatch.setitem(__import__("sys").modules, "hybride_unifie.fusion", fusion)
    reference = types.ModuleType("reference")
    exec(_source("recoloration.py"), reference.__dict__)
    rng = np.random.default_rng(0)
    images = rng.gamma(1.0, 0.05, (30, 40, 50, 3)).astype(np.float32)
    images[3, 5:8, 5:8] = 0.98
    masque = rng.random((40, 50)) > 0.3
    np.testing.assert_array_equal(recolorer_exr(images, masque, mode), reference.recolorer_exr(images, masque, mode))

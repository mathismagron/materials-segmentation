"""Toute la chaîne d'E118 sur des objets fabriqués : l'écart propre doit battre la cote quand le désordre interne varie."""

import json
from types import SimpleNamespace

import numpy as np
import torch

from labo.reel import regler_regions as RR


def objet(graine, L=600):
    h = np.random.default_rng(graine)
    P = np.c_[h.uniform(0, 100, (L, 2)), np.zeros(L)]
    piece = (P[:, 0] // 20).astype(int)  # cinq pièces, trois matières : 0 et 3 la même, texturée
    mat = np.array([1, 2, 3, 1, 2])[piece]
    centres = {1: (0, 0, 0, 3), 2: (1.0, 0, 0, 0), 3: (0, 1.0, 0, 0)}
    desordre = {1: 0.6, 2: 0.1, 3: 0.1}
    z = np.stack([np.array(centres[m]) + desordre[m] * h.normal(size=4) for m in mat]) + 0.1 * h.normal(size=(5, 4))[piece]
    Z = torch.as_tensor(z, dtype=torch.float32)
    return {"P": P, "N": np.tile([0, 0, 1.0], (L, 1)), "pas": 1.0, "pool": [], "cellules": 20_000, "avis": ["a", "b"], "S": torch.stack([5 - torch.cdist(Z, Z) ** 2, 3 - 0.5 * torch.cdist(Z, Z) ** 2]).half(), "e": mat,
            "noms": ["", "x", "y", "z"]}


def test_apprendre(tmp_path, capsys):
    (tmp_path / "o").mkdir()
    for i, n in enumerate(["moka_pot", "buddha", "Shoe", "minotaur"]):
        torch.save(objet(i), tmp_path / "o" / f"{n}.pt")
    (tmp_path / "r.json").write_text(json.dumps({"a+b": {"poids": {"a": 0.5, "b": 0.5}, "zero": 0.0}}))
    RR.apprendre(SimpleNamespace(dossier=tmp_path / "o", sortie=tmp_path / "s.json", reglages=tmp_path / "r.json", essai="a+b", regles=["somme"], regler_sneakers=False, marge=0.8, fils=0))
    r = json.loads((tmp_path / "s.json").read_text())
    print(capsys.readouterr().out)
    assert r["somme, cote et écart"]["perte_hors"] < r["somme, cote"]["perte_hors"]
    assert set(r["somme, cote"]["par_objet"]) <= {"moka_pot", "buddha", "Shoe", "minotaur"}  # un objet sans deux régions sûres ne donne pas de couple

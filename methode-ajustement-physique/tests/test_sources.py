import json

import numpy as np

from matseg import reel, sources


def _objet(racine, version):
    base = racine / "martine" / "pot"
    (base / "gt").mkdir(parents=True)
    (base / "verite").mkdir()
    np.save(base / "gt" / "gt_pcd.npy", np.array([[0.0, 0, 0], [10, 0, 0], [20, 0, 0], [30, 0, 0]]))
    np.save(base / "verite" / "materiau_pcd.npy", np.array([2, 3, 255, 0], np.uint8))
    fiche = {"version": version, "statut": "relu", "materiaux": [{"nom": "a"}, {"nom": "b"}, {"nom": "c"}]}
    (base / "verite" / "materiaux.json").write_text(json.dumps(fiche), encoding="utf-8")


def test_labels_publies(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    monkeypatch.setattr(sources, "assurer", lambda *args, **kwargs: None)
    _objet(tmp_path, 1)
    points = np.array([[1.0, 0, 0], [9, 0, 0], [21, 0, 0], [29, 0, 0]])
    y, fiche = sources.labels_martine("pot", "d8", points)
    assert y.tolist() == [1, 2, -1, -1]
    assert fiche["version"] == 1
    monkeypatch.setattr(reel, "CAS", {"pot_d8": ("pot_d8",)})
    monkeypatch.setattr(reel, "labels_martine", sources.labels_martine)
    y, origine = reel.verite("pot_d8", points, np.array([0, 4]), detail=True)
    assert y.tolist() == [0, 1, -1, -1]
    assert origine["version"] == 1 and origine["materiaux"] == ["a", "b", "c"]


def test_version_zero_ignoree(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    monkeypatch.setattr(sources, "assurer", lambda *args, **kwargs: None)
    _objet(tmp_path, 0)
    y, fiche = sources.labels_martine("pot", "d8", np.zeros((2, 3)))
    assert y is None and fiche["version"] == 0
    monkeypatch.setattr(reel, "CAS", {"pot_d8": ("pot_d8",)})
    y, origine = reel.verite("pot_d8", np.zeros((2, 3)), np.array([0, 2]), detail=True)
    assert y.tolist() == [0, 0] and origine["source"] == "une seule matière"


def test_provenance(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    monkeypatch.setenv("MATSEG_HF_REVISION", "labels-v3")
    from donnees import commun

    commun.ecrire_marqueur("synthetic/s03/d8", tmp_path, [], {"type": "huggingface", "commit": "abc"})
    commun.ecrire_marqueur("synthetic/s04/d8", tmp_path, [], {"type": "huggingface", "commit": "def"})
    p = sources.provenance("synthetic", ["s03"])
    assert p == {"revision_demandee": "labels-v3", "elements": {"synthetic/s03/d8": {"type": "huggingface", "commit": "abc"}}}

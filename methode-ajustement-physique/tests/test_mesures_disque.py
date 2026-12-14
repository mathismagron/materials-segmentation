"""Le format sur disque garde l'ordre par point, quelle que soit la séquence des poses."""

from types import SimpleNamespace

import numpy as np

from matseg import mesures


def test_permutation_par_tranches_de_led():
    colonne = np.arange(60).reshape(4, 5, 3)
    ordre = np.array([3, 0, 2, 1])
    attendu = colonne[ordre]
    mesures._ordonner(colonne, ordre, tampon=colonne[:, :2].nbytes)
    assert np.array_equal(colonne, attendu)


def test_mesures_sur_disque_identiques_en_memoire(tmp_path, monkeypatch):
    scene = SimpleNamespace(C=np.zeros((5, 3)))
    points = np.arange(8)

    def visibles(scene, k, points, *args):
        return (points < 7) & (k != 1) & ((points + k) % 3 != 0), None

    def pose(scene, k, points, *args, visible):
        i = np.flatnonzero(visible)
        x = i * 10 + k
        return i, {"nv": x / 7, "drapeaux": x[:, None], "rvb_E": x[:, None, None] + np.arange(6).reshape(2, 3)}

    monkeypatch.setattr(mesures, "visibles", visibles)
    monkeypatch.setattr(mesures, "mesures_pose", pose)
    poses = [4, 1, 0, 3, 0]
    ref = mesures.rassembler(scene, points, None, None, poses)
    mesures.rassembler(scene, points, None, None, poses, dossier=tmp_path)
    for nom, colonne in ref.items():
        sur_disque = np.load(tmp_path / f"{nom}.npy")
        assert colonne.dtype == sur_disque.dtype
        assert np.array_equal(colonne, sur_disque)
    assert ref["debut"][-2] == ref["debut"][-1]

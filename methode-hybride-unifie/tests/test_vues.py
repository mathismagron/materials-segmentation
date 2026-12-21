import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from hybride_unifie.raycast import MeshRaycaster
from hybride_unifie.vues import compter_mesures_reflet, selection_gloutonne


def _scene(centres, leds):
    """Caméras au-dessus d'une plaque z=0, LED données dans le repère monde (R identité retournée)."""
    R = np.tile(np.diag([1.0, -1.0, -1.0]), (len(centres), 1, 1))
    n = len(leds)
    return SimpleNamespace(
        C=np.asarray(centres, float), R=R, f=100.0, cx=500.0, cy=500.0, largeur=1000, hauteur=1000,
        led_pos=np.asarray(leds, float), exclues=np.zeros((len(centres), n), bool),
        maillage=trimesh.creation.box(extents=(20, 20, 1), transform=trimesh.transformations.translation_matrix([0, 0, -0.5])),
    )


def _compter(scene):
    haut = np.array([[0.0, 0.0, 1.0]])
    return compter_mesures_reflet(scene, MeshRaycaster(scene.maillage), np.zeros((1, 3)), haut, haut)


def test_compte_le_reflet_et_respecte_les_exclusions_et_les_ombres():
    # LED confondue avec la caméra : le demi-vecteur suit la normale pour la vue du dessus seulement.
    s = _scene([[0, 0, 100], [60, 0, 100], [0, 60, 100]], [[0, 0, 0]])
    c = _compter(s)
    assert c[0, 0].tolist() == [1, 0, 0, 0]
    assert c[1:].sum() == 0
    s.exclues[0, 0] = True
    assert _compter(s).sum() == 0
    s.exclues[:] = False
    # Un écran entre la plaque et la caméra masque le reflet.
    s.maillage = trimesh.util.concatenate([
        s.maillage, trimesh.creation.box(extents=(5, 5, 1), transform=trimesh.transformations.translation_matrix([0, 0, 50])),
    ])
    assert _compter(s).sum() == 0


def test_selection_couvre_la_zone_aveugle_a_budget_egal():
    comptes = np.zeros((5, 10, 1), np.uint8)
    comptes[0, :8] = 2
    comptes[1:4, :8] = 9  # redondant avec la pose cible
    comptes[4, 8:] = 1    # seule vue informative sur les points 8 et 9
    assert selection_gloutonne(comptes, 0, 2, [0, 1, 2, 3, 4]) == [0, 4]
    # Sans gain restant, on suit l'ordre de repli. Le choix est emboîté, unique et borné.
    choix = selection_gloutonne(comptes, 0, 4, [0, 3, 1, 2, 4])
    assert choix[:3] == [0, 4, 3] and len(set(choix)) == 4
    assert sorted(selection_gloutonne(comptes, 0, 99, [0, 3])) == [0, 1, 2, 3, 4]


def test_poses_imposees_incoherentes_refusees():
    from hybride_unifie.cache import extraire_cache_scene

    if not (Path(os.environ.get("MATERIALS_SEG_DATA", ".")) / "synthetic-cluster" / "s01_sphere_coupee").is_dir():
        pytest.skip("Banc de synthèse absent")
    with pytest.raises(ValueError, match="Poses imposées"):
        extraire_cache_scene("synthetic-cluster", "s01_sphere_coupee", n_vues=8, poses=[0, 1])

"""Tests du garde anti-triche et du blocage des objets fermes."""

from __future__ import annotations

from pathlib import Path
import pytest

from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee


@pytest.mark.parametrize(
    "nom",
    [
        "plate",
        "martine/plate/mvps/d8",
        "straw_hat",
        "synthetic/s30_test",
        "30001",
        "scene_30420_d8",
        "30999",
    ],
)
def test_objets_fermes_refuses(nom: str) -> None:
    with pytest.raises(PermissionError):
        verifier_scene_autorisee(nom)


@pytest.mark.parametrize(
    "nom",
    [
        "rock",
        "moka_pot",
        "sneakers",
        "lego",
        "s03_croisement",
        "s09_relief",
        "s15_tore_croisement",
        "calibration/spheres/lambertian",
    ],
)
def test_objets_autorises(nom: str) -> None:
    verifier_scene_autorisee(nom)


def test_garde_verite_bloque_et_compte(tmp_path: Path) -> None:
    f = tmp_path / "verite" / "materiau.png"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"secret")
    GARDE_VERITE.reset()
    with GARDE_VERITE:
        with pytest.raises(PermissionError):
            open(f, "rb")
    assert GARDE_VERITE.verite_open_count == 1
    assert str(f) in GARDE_VERITE.chemins_bloques
    GARDE_VERITE.reset()
    assert GARDE_VERITE.verite_open_count == 0

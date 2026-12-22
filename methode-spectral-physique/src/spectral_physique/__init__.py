"""Segmentation de materiaux multi-vues/multi-eclairages 100 % CPU, 0 NN, 0 VFM."""

from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee
from spectral_physique.types import (
    ConfigDecoupage,
    ConfigSolveur,
    DescripteursRegions,
    ResultatDecoupage,
    ResultatSegmentation,
)

__all__ = [
    "ConfigDecoupage",
    "ConfigSolveur",
    "DescripteursRegions",
    "GARDE_VERITE",
    "ResultatDecoupage",
    "ResultatSegmentation",
    "verifier_scene_autorisee",
]

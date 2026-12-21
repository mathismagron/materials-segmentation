"""Adaptateur vers la garde unique `hybride_unifie.garde` (zero duplication de hook d'audit)."""

from __future__ import annotations

import os
from pathlib import Path

from hybride_unifie.garde import GARDE_VERITE, SCENES_INTERDITES, verifier_scene_autorisee


def racine_donnees() -> Path:
    val = os.environ.get("MATERIALS_SEG_DATA")
    if not val:
        raise RuntimeError("Variable d'environnement MATERIALS_SEG_DATA absente.")
    return Path(val)


__all__ = ["GARDE_VERITE", "SCENES_INTERDITES", "racine_donnees", "verifier_scene_autorisee"]

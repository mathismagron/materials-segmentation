"""Adaptateur vers la garde unique `hybride_unifie.garde` (zero duplication de hook d'audit)."""

from hybride_unifie.garde import GARDE_VERITE as AUDIT_GUARD
from hybride_unifie.garde import SCENES_INTERDITES as FORBIDDEN_OBJECTS
from hybride_unifie.garde import verifier_scene_autorisee as assert_scene_allowed

__all__ = ["AUDIT_GUARD", "FORBIDDEN_OBJECTS", "assert_scene_allowed"]

"""Garde anti-triche (`verite_open_count == 0`) et blocage des objets strictement fermes."""

from __future__ import annotations

import builtins
from contextlib import ContextDecorator
from pathlib import Path
import re
from typing import Any

OBJETS_FERMES = frozenset({"plate", "straw_hat", "s30"})
_MOTIFS_OBJETS_FERMES = (
    re.compile(r"(^|[/_\-\.\s])plate($|[/_\-\.\s])"),
    re.compile(r"(^|[/_\-\.\s])straw[_\-\s]?hat($|[/_\-\.\s])"),
    re.compile(r"(^|[/_\-\.\s])s30($|[/_\-\.\s])"),
    re.compile(r"(^|[^0-9])30[0-9]{3}([^0-9]|$)"),
)
_MOTIFS_VERITE = (
    "/verite/",
    "\\verite\\",
    "materiau.png",
    "materiau_sous_verre.png",
    "materiau_faces.npy",
    "materiau_pcd.npy",
    "purete.png",
)


def verifier_scene_autorisee(nom_ou_chemin: str | Path) -> None:
    """Refuse l'acces aux objets strictement fermes (plate, straw_hat, lot S30 30001..30999)."""
    texte = str(nom_ou_chemin).lower().replace("\\", "/")
    for motif in _MOTIFS_OBJETS_FERMES:
        if motif.search(texte):
            raise PermissionError(f"Objet strictement ferme interdit : {nom_ou_chemin}")


def _est_chemin_verite(chemin: Any) -> bool:
    if chemin is None or not isinstance(chemin, (str, Path)):
        return False
    texte = str(chemin).lower().replace("\\", "/")
    if texte.endswith("/verite") or texte == "verite":
        return True
    return any(motif.replace("\\", "/") in texte for motif in _MOTIFS_VERITE)


class GardeVerite(ContextDecorator):
    """Compteur et verrou sur les lectures de fichiers `verite/` pendant calibration et prediction."""

    def __init__(self) -> None:
        self._profondeur = 0
        self._open_orig = builtins.open
        self.verite_open_count = 0
        self.chemins_bloques: list[str] = []

    def reset(self) -> None:
        self.verite_open_count = 0
        self.chemins_bloques.clear()

    def _open_surveille(self, file: Any, *args: Any, **kwargs: Any) -> Any:
        if _est_chemin_verite(file):
            self.verite_open_count += 1
            self.chemins_bloques.append(str(file))
            raise PermissionError(f"Lecture de verite terrain interdite sous GARDE_VERITE : {file}")
        if isinstance(file, (str, Path)):
            verifier_scene_autorisee(file)
        return self._open_orig(file, *args, **kwargs)

    def __enter__(self) -> "GardeVerite":
        if self._profondeur == 0:
            self._open_orig = builtins.open
            builtins.open = self._open_surveille  # type: ignore[assignment]
        self._profondeur += 1
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._profondeur -= 1
        if self._profondeur == 0:
            builtins.open = self._open_orig


GARDE_VERITE = GardeVerite()

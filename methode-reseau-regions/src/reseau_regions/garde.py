"""Gardes anti-fuite `verite/` et verrouillage strict des objets fermes (`plate`, `straw_hat`, lot S30).

Ce module installe :
1. Un controle permanent interdisant toute lecture/ouverture/evaluation sur les scenes fermees
   (`plate`, `straw_hat`, graines S30 `30001` a `30999`).
2. Une garde re-entrante `GARDE_VERITE` bloquant tout acces a `/verite/` pendant la calibration,
   l'entrainement et la prediction, via `sys.addaudithook` ET des enveloppes explicites sur les
   lecteurs C++/natifs (`OpenEXR.File`, `OpenEXR.InputFile`, `PIL.Image.open`, `imageio`, `cv2`).
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

SCENES_INTERDITES: frozenset[str] = frozenset({"plate", "straw_hat"})
_RE_S30_GRAINE = re.compile(r"(?:^|[^0-9])30\d{3}(?:$|[^0-9])")
_RE_S30_NOM = re.compile(r"(?:^|[/_\\-])s30(?:$|[/_\\-])")


def normaliser_chemin(brut: Any) -> tuple[str, str]:
    """Renvoie `(absolu_normalise, relatif_normalise)` en minuscules avec `/`."""
    if brut is None or isinstance(brut, (int, float)):
        return "", ""
    try:
        texte = os.fsdecode(brut)
    except TypeError:
        texte = str(brut)
    rel = texte.replace("\\", "/").lower()
    try:
        abs_p = os.path.abspath(texte).replace("\\", "/").lower()
    except Exception:
        abs_p = rel
    return abs_p, rel


def est_chemin_interdit_permanent(brut: Any) -> str | None:
    """Detecte les objets strictement fermes (`plate`, `straw_hat`, lot S30 graines 30001-30999)."""
    abs_p, rel = normaliser_chemin(brut)
    for texte in (abs_p, rel):
        if not texte:
            continue
        segments = [s for s in texte.split("/") if s]
        for seg in segments:
            if seg in SCENES_INTERDITES:
                return f"Objet strictement ferme detecte ({seg}) : {texte}"
            if seg.startswith("plate_") or seg.startswith("straw_hat_"):
                return f"Objet strictement ferme detecte ({seg}) : {texte}"
        if _RE_S30_NOM.search(texte):
            # Autoriser uniquement les chemins de documentation/plan s'il y en avait, bloquer donnees/runs
            if "/materials-seg-data/" in texte or "/synthetic" in texte or "/banc-synthese" in texte:
                return f"Lot S30 strictement ferme detecte : {texte}"
        if "/synthetic" in texte or "/banc-synthese" in texte or "/materials-seg-data/" in texte:
            m = _RE_S30_GRAINE.search(texte)
            if m:
                val = int(re.search(r"30\d{3}", m.group(0)).group(0))
                if 30001 <= val <= 30999:
                    return f"Graine S30 strictement fermee ({val}) detectee : {texte}"
    return None


def verifier_scene_autorisee(objet: str) -> None:
    """Refuse immediatement toute scene fermee ou graine S30."""
    nom = str(objet).strip().lower()
    if nom in SCENES_INTERDITES or nom.startswith("plate_") or nom.startswith("straw_hat_"):
        raise ValueError(f"Scene strictement interdite : {objet}")
    m = _RE_S30_GRAINE.search(nom)
    if m:
        val = int(re.search(r"30\d{3}", m.group(0)).group(0))
        if 30001 <= val <= 30999:
            raise ValueError(f"Scene du lot S30 strictement interdite : {objet}")
    if _RE_S30_NOM.search(nom):
        raise ValueError(f"Lot S30 strictement interdit : {objet}")


def est_chemin_verite(brut: Any) -> bool:
    """Detecte tout chemin pointant vers un dossier ou fichier `verite/`."""
    abs_p, rel = normaliser_chemin(brut)
    return (
        "/verite/" in abs_p
        or abs_p.endswith("/verite")
        or "/verite/" in rel
        or rel.startswith("verite/")
        or rel == "verite"
    )


class _GardeVerite:
    """Garde anti-fuite re-entrante bloquant `verite/` et les objets fermes.

    Couvre `sys.addaudithook` (`open`, `os.listdir`, `os.scandir`, `os.stat`, `os.lstat`,
    `io.FileIO`), `OpenEXR.File`, `OpenEXR.InputFile`, `PIL.Image.open`, `imageio` et `cv2`.
    """

    def __init__(self) -> None:
        self.actif = False
        self.ouvertures: list[str] = []
        self.ouvertures_interdites: list[str] = []
        self._installe = False
        self._profondeur = 0
        self._orig_hooks: dict[str, Any] = {}

    def verifier_chemin(self, brut: Any) -> None:
        motif = est_chemin_interdit_permanent(brut)
        if motif is not None:
            self.ouvertures_interdites.append(motif)
            raise RuntimeError(motif)
        if not self.actif:
            return
        if est_chemin_verite(brut):
            abs_p, _ = normaliser_chemin(brut)
            self.ouvertures.append(abs_p)
            raise RuntimeError(f"Fuite verite/ detectee hors notation : {abs_p}")

    def _hook(self, event: str, args: tuple[Any, ...]) -> None:
        if not args:
            return
        if event in ("open", "os.listdir", "os.scandir", "os.stat", "os.lstat"):
            # Toujours bloquer les objets fermes meme hors bloc GARDE_VERITE
            motif = est_chemin_interdit_permanent(args[0])
            if motif is not None:
                self.ouvertures_interdites.append(motif)
                raise RuntimeError(motif)
            if self.actif and est_chemin_verite(args[0]):
                abs_p, _ = normaliser_chemin(args[0])
                self.ouvertures.append(abs_p)
                raise RuntimeError(f"Fuite verite/ detectee hors notation ({event}) : {abs_p}")

    def _envelopper(self, mod: Any, attr: str, cle: str) -> None:
        if mod is None or not hasattr(mod, attr):
            return
        orig = getattr(mod, attr)
        self._orig_hooks[cle] = (mod, attr, orig)
        garde = self

        def _wrapper(chemin: Any, *args: Any, **kwargs: Any) -> Any:
            garde.verifier_chemin(chemin)
            return orig(chemin, *args, **kwargs)

        setattr(mod, attr, _wrapper)

    def _installer_enveloppes(self) -> None:
        try:
            import OpenEXR  # type: ignore

            self._envelopper(OpenEXR, "File", "OpenEXR.File")
            self._envelopper(OpenEXR, "InputFile", "OpenEXR.InputFile")
        except Exception:
            pass
        try:
            from PIL import Image  # type: ignore

            self._envelopper(Image, "open", "PIL.Image.open")
        except Exception:
            pass
        for mod_name, attrs in (("imageio.v3", ("imread",)), ("imageio.v2", ("imread",)), ("cv2", ("imread",))):
            mod = sys.modules.get(mod_name)
            if mod is not None:
                for attr in attrs:
                    self._envelopper(mod, attr, f"{mod_name}.{attr}")

    def _restaurer_enveloppes(self) -> None:
        for _, (mod, attr, orig) in list(self._orig_hooks.items()):
            try:
                setattr(mod, attr, orig)
            except Exception:
                pass
        self._orig_hooks.clear()

    def __enter__(self) -> "_GardeVerite":
        if not self._installe:
            sys.addaudithook(self._hook)
            self._installe = True
        if self._profondeur == 0:
            self.ouvertures.clear()
            self.actif = True
            self._installer_enveloppes()
        self._profondeur += 1
        return self

    def __exit__(self, exc_type: Any, *_: Any) -> None:
        self._profondeur = max(0, self._profondeur - 1)
        if self._profondeur == 0:
            self.actif = False
            self._restaurer_enveloppes()
            if self.ouvertures and exc_type is None:
                raise RuntimeError(f"Fuite verite/ detectee pendant la garde : {self.ouvertures[0]}")


GARDE_VERITE = _GardeVerite()
# Installe le hook d'audit des l'import afin que le blocage des objets fermes (plate, straw_hat, S30) soit toujours actif
if not GARDE_VERITE._installe:
    sys.addaudithook(GARDE_VERITE._hook)
    GARDE_VERITE._installe = True


def racine_donnees() -> Path:
    """Lit `MATERIALS_SEG_DATA` sans jamais coder de chemin absolu en dur."""
    val = os.environ.get("MATERIALS_SEG_DATA")
    if not val:
        raise EnvironmentError("Variable d'environnement MATERIALS_SEG_DATA non definie.")
    return Path(val)

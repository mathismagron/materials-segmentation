"""Garde anti-fuite stricte (audit hook + wrappers C++ OpenEXR/cv2/imageio/PIL).

Deux niveaux de protection :
1. Objets fermes / reserves (`plate`, `straw_hat`, graines S30 `30001`..`30999`) : bloques EN PERMANENCE,
   y compris pendant l'evaluation.
2. Dossiers `verite/` : bloques pendant toute calibration, extraction et inference (`with AUDIT_GUARD:`),
   avec compteur exact `verite_open_count` verifie meme si une exception est avalee.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

FORBIDDEN_OBJECTS: frozenset[str] = frozenset({"plate", "straw_hat"})
_S30_SEED_RE = re.compile(r"(?<!\d)(30(?:00[1-9]|0[1-9]\d|[1-9]\d\d))(?!\d)")
_FORBIDDEN_SEGMENT_RE = re.compile(r"(?:^|/)(?:plate|straw_hat)(?:/|$)")
_VERITE_SEGMENT_RE = re.compile(r"(?:^|/)verite(?:/|$)")


def _decode_path(raw: Any) -> str | None:
    if raw is None or isinstance(raw, (int, float, bool)):
        return None
    try:
        return os.fsdecode(raw)
    except TypeError:
        return str(raw)


def _normalize_variants(text: str) -> tuple[str, str]:
    rel = text.replace("\\", "/").lower()
    try:
        abs_p = os.path.abspath(text).replace("\\", "/").lower()
    except (OSError, ValueError):
        abs_p = rel
    return rel, abs_p


def is_forbidden_closed_path(raw: Any) -> str | None:
    """Retourne la raison si `raw` touche un objet ferme (`plate`, `straw_hat`, S30 30001..30999)."""
    text = _decode_path(raw)
    if text is None:
        return None
    rel, abs_p = _normalize_variants(text)
    for candidate in (rel, abs_p):
        if _FORBIDDEN_SEGMENT_RE.search(candidate):
            return f"Objet ferme interdit (plate/straw_hat) : {text}"
        m = _S30_SEED_RE.search(candidate)
        if m is not None:
            return f"Graine S30 reservee interdite ({m.group(1)}) : {text}"
    return None


def is_verite_path(raw: Any) -> bool:
    """Retourne True si `raw` pointe dans ou sur un dossier `verite/`."""
    text = _decode_path(raw)
    if text is None:
        return False
    rel, abs_p = _normalize_variants(text)
    return bool(_VERITE_SEGMENT_RE.search(rel) or _VERITE_SEGMENT_RE.search(abs_p))


def assert_scene_allowed(scene_name: str) -> None:
    """Verifie explicitement qu'un nom de scene n'appartient pas au jeu ferme."""
    low = str(scene_name).strip().lower()
    if low in FORBIDDEN_OBJECTS:
        raise RuntimeError(f"Acces interdit a la scene fermee : {scene_name}")
    m = _S30_SEED_RE.search(low)
    if m is not None:
        raise RuntimeError(f"Acces interdit a la graine S30 reservee ({m.group(1)}) : {scene_name}")


class AuditGuard:
    """Garde re-entrante couvrant `sys.addaudithook` et les lecteurs C++/images."""

    _AUDITED_EVENTS: frozenset[str] = frozenset({
        "open",
        "os.listdir",
        "os.scandir",
        "os.stat",
        "os.lstat",
        "glob.glob",
        "pathlib.Path.glob",
        "shutil.copyfile",
    })

    def __init__(self) -> None:
        self._hook_installed: bool = False
        self._depth: int = 0
        self.verite_active: bool = False
        self.verite_opens: list[str] = []
        self.closed_opens: list[str] = []
        self._saved_wrappers: list[tuple[Any, str, Any]] = []

    @property
    def verite_open_count(self) -> int:
        return len(self.verite_opens)

    def install_permanent_hook(self) -> None:
        if not self._hook_installed:
            sys.addaudithook(self._audit_hook)
            self._hook_installed = True

    def check_path(self, raw: Any, *, check_verite: bool | None = None) -> None:
        reason = is_forbidden_closed_path(raw)
        if reason is not None:
            self.closed_opens.append(str(raw))
            raise RuntimeError(reason)
        do_verite = self.verite_active if check_verite is None else check_verite
        if do_verite and is_verite_path(raw):
            text = _decode_path(raw) or str(raw)
            self.verite_opens.append(text)
            raise RuntimeError(f"Fuite verite/ detectee pendant la garde : {text}")

    def _audit_hook(self, event: str, args: tuple[Any, ...]) -> None:
        if event not in self._AUDITED_EVENTS or not args:
            return
        self.check_path(args[0])
        if event == "shutil.copyfile" and len(args) > 1:
            self.check_path(args[1])

    def _wrap_callable(self, module_obj: Any, attr_name: str) -> None:
        if module_obj is None or not hasattr(module_obj, attr_name):
            return
        orig = getattr(module_obj, attr_name)
        if getattr(orig, "_dino_relief_guarded", False):
            return
        guard = self

        def _guarded(path: Any, *args: Any, **kwargs: Any) -> Any:
            guard.check_path(path)
            return orig(path, *args, **kwargs)

        _guarded._dino_relief_guarded = True  # type: ignore[attr-defined]
        setattr(module_obj, attr_name, _guarded)
        self._saved_wrappers.append((module_obj, attr_name, orig))

    def _install_native_wrappers(self) -> None:
        # OpenEXR (lecteur C++ pouvant contourner sys.addaudithook "open")
        try:
            import OpenEXR  # type: ignore

            self._wrap_callable(OpenEXR, "File")
            self._wrap_callable(OpenEXR, "InputFile")
        except Exception:
            pass
        # Lecteurs natifs optionnels si deja charges en memoire
        for mod_name, fn_name in (
            ("cv2", "imread"),
            ("imageio", "imread"),
            ("imageio.v2", "imread"),
            ("imageio.v3", "imread"),
        ):
            mod = sys.modules.get(mod_name)
            if mod is not None:
                self._wrap_callable(mod, fn_name)
        try:
            from PIL import Image

            self._wrap_callable(Image, "open")
        except Exception:
            pass

    def _restore_native_wrappers(self) -> None:
        for mod_obj, attr_name, orig in reversed(self._saved_wrappers):
            try:
                setattr(mod_obj, attr_name, orig)
            except Exception:
                pass
        self._saved_wrappers.clear()

    def reset_counters(self) -> None:
        self.verite_opens.clear()
        self.closed_opens.clear()

    def __enter__(self) -> "AuditGuard":
        self.install_permanent_hook()
        if self._depth == 0:
            self.verite_opens.clear()
            self.verite_active = True
            self._install_native_wrappers()
        self._depth += 1
        return self

    def __exit__(self, exc_type: Any, *_: Any) -> None:
        self._depth = max(0, self._depth - 1)
        if self._depth == 0:
            self.verite_active = False
            self._restore_native_wrappers()
            if self.verite_opens and exc_type is None:
                raise RuntimeError(
                    f"Fuite verite/ detectee (count={len(self.verite_opens)}) : {self.verite_opens[0]}"
                )


AUDIT_GUARD = AuditGuard()
AUDIT_GUARD.install_permanent_hook()

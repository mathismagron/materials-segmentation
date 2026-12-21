"""Garde anti-fuite verite/ et blocage strict des jeux fermes (plate, straw_hat, S30).

Intercepte les ouvertures de fichiers Python (`sys.addaudithook`) ainsi que les lecteurs
C++ / externes (`OpenEXR.File`, `OpenEXR.InputFile`, `PIL.Image.open`, `numpy.load`,
`matplotlib.image.imread`).

Regles appliquees :
1. `plate`, `straw_hat` et les graines S30 (30001 a 30999) sont STRICTEMENT interdits en tout temps.
2. Tout chemin contenant `/verite/` est interdit dans le contexte `GARDE_VERITE` (calibration et
   prediction), avec comptage exact dans `verite_open_count`.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

SCENES_INTERDITES: frozenset[str] = frozenset({"plate", "straw_hat"})
_RE_SEED_S30 = re.compile(r"(?:^|[^0-9])(30(?:00[1-9]|0[1-9][0-9]|[1-9][0-9]{2}))(?:[^0-9]|$)")
_RE_S30_LOT = re.compile(r"(?:^|[/\\_-])s30(?:[/\\_-]|$)")


def verifier_scene_autorisee(nom: str) -> None:
    """Refuse immediatement toute reference aux scenes fermees (plate, straw_hat, S30)."""
    norm = str(nom).strip().lower().replace("\\", "/")
    for interdite in SCENES_INTERDITES:
        if (
            interdite == norm
            or norm.startswith(f"{interdite}_")
            or f"/{interdite}/" in f"/{norm}/"
            or f"/{interdite}_" in f"/{norm}/"
        ):
            raise RuntimeError(f"Acces interdit a une scene fermee : {nom}")
    if _RE_S30_LOT.search(norm) or _RE_SEED_S30.search(norm):
        raise RuntimeError(f"Acces interdit au lot reserve S30 (graines 30001-30999) : {nom}")


def _est_chemin_interdit_permanent(texte: str) -> bool:
    norm = texte.replace("\\", "/").lower()
    for interdite in SCENES_INTERDITES:
        if (
            f"/{interdite}/" in norm
            or f"/{interdite}_" in norm
            or norm.endswith(f"/{interdite}")
            or norm == interdite
            or norm.startswith(f"{interdite}_")
        ):
            return True
    if _RE_S30_LOT.search(norm):
        return True
    # Ne bloquer les nombres 30001-30999 que dans des chemins de donnees / scenes / graines
    if any(tok in norm for tok in ("synthetic", "martine", "seed", "graine", "banc", "s30")):
        if _RE_SEED_S30.search(norm):
            return True
    return False


def _est_chemin_verite(texte: str) -> bool:
    rel = texte.replace("\\", "/").lower()
    try:
        abs_p = os.path.abspath(texte).replace("\\", "/").lower()
    except Exception:
        abs_p = rel
    for p in (rel, abs_p):
        if "/verite/" in p or p.endswith("/verite") or p.startswith("verite/") or p == "verite":
            return True
    return False


class _GardeVerite:
    """Context manager re-entrant bloquant `verite/` et les objets fermes."""

    def __init__(self) -> None:
        self.actif: bool = False
        self.ouvertures_verite: list[str] = []
        self.ouvertures_interdites: list[str] = []
        self._installe_hook: bool = False
        self._profondeur: int = 0
        self._sauvegardes: list[tuple[Any, str, Any]] = []

    @property
    def verite_open_count(self) -> int:
        return len(self.ouvertures_verite)

    @property
    def ouvertures(self) -> list[str]:
        return self.ouvertures_verite

    @property
    def verite_opens(self) -> list[str]:
        return self.ouvertures_verite

    def reset_counters(self) -> None:
        self.ouvertures_verite.clear()
        self.ouvertures_interdites.clear()

    def check_path(self, brut: Any, *, check_verite: bool | None = None) -> None:
        v = self.actif if check_verite is None else check_verite
        self._verifier_chemin(brut, verifier_verite=v)

    def verifier_chemin(self, brut: Any) -> None:
        self._verifier_chemin(brut, verifier_verite=self.actif)

    def _verifier_chemin(self, brut: Any, verifier_verite: bool = True) -> None:
        if brut is None or isinstance(brut, (int, float, bool)):
            return
        try:
            texte = os.fsdecode(brut)
        except TypeError:
            texte = str(brut)
        if _est_chemin_interdit_permanent(texte):
            self.ouvertures_interdites.append(texte)
            raise RuntimeError(f"Acces interdit a un objet ferme (plate/straw_hat/S30) : {texte}")
        if verifier_verite and self.actif and _est_chemin_verite(texte):
            self.ouvertures_verite.append(texte)
            raise RuntimeError(f"Fuite verite/ detectee hors notation : {texte}")

    def _hook(self, event: str, args: tuple[Any, ...]) -> None:
        if event in (
            "open",
            "os.listdir",
            "os.scandir",
            "os.stat",
            "os.lstat",
            "glob.glob",
            "pathlib.Path.glob",
            "shutil.copyfile",
        ) and args:
            self._verifier_chemin(args[0], verifier_verite=self.actif)
            if event == "shutil.copyfile" and len(args) > 1:
                self._verifier_chemin(args[1], verifier_verite=self.actif)

    def _envelopper(self, module_nom: str, attr: str) -> None:
        mod = sys.modules.get(module_nom)
        if mod is None:
            try:
                mod = __import__(module_nom, fromlist=[attr])
            except Exception:
                return
        orig = getattr(mod, attr, None)
        if orig is None:
            return
        garde = self

        def _wrapper(chemin: Any, *args: Any, **kwargs: Any) -> Any:
            garde._verifier_chemin(chemin, verifier_verite=garde.actif)
            return orig(chemin, *args, **kwargs)

        setattr(mod, attr, _wrapper)
        self._sauvegardes.append((mod, attr, orig))

    def _installer_enveloppes(self) -> None:
        self._sauvegardes.clear()
        for mod_nom, attr in (
            ("OpenEXR", "File"),
            ("OpenEXR", "InputFile"),
            ("PIL.Image", "open"),
            ("numpy", "load"),
            ("matplotlib.image", "imread"),
        ):
            self._envelopper(mod_nom, attr)
        for mod_nom, attr in (
            ("cv2", "imread"),
            ("imageio", "imread"),
            ("imageio.v2", "imread"),
            ("imageio.v3", "imread"),
        ):
            if mod_nom in sys.modules:
                self._envelopper(mod_nom, attr)

    def _restaurer_enveloppes(self) -> None:
        for mod, attr, orig in reversed(self._sauvegardes):
            try:
                setattr(mod, attr, orig)
            except Exception:
                pass
        self._sauvegardes.clear()

    def installer_garde_permanente(self) -> None:
        """Installe le hook d'audit pour bloquer plate/straw_hat/S30 meme hors bloc `with`."""
        if not self._installe_hook:
            sys.addaudithook(self._hook)
            self._installe_hook = True

    def __enter__(self) -> "_GardeVerite":
        self.installer_garde_permanente()
        if self._profondeur == 0:
            self.ouvertures_verite.clear()
            self.actif = True
            self._installer_enveloppes()
        self._profondeur += 1
        return self

    def __exit__(self, exc_type: Any, *_: Any) -> None:
        self._profondeur = max(0, self._profondeur - 1)
        if self._profondeur == 0:
            self.actif = False
            self._restaurer_enveloppes()
            if self.ouvertures_verite and exc_type is None:
                raise RuntimeError(
                    f"Fuite verite/ enregistree pendant la garde : {self.ouvertures_verite[0]}"
                )


GARDE_VERITE = _GardeVerite()
GARDE_VERITE.installer_garde_permanente()

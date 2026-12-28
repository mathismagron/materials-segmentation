"""Garde anti-fuite : interdit `verite/` pendant la prédiction, et les objets fermés en permanence.

Adaptée de la garde de `methode/dino-microrelief`. Les lecteurs C++ (OpenEXR, Pillow) contournent l'audit `open` de
Python, d'où les enveloppes explicites. Le compteur `verite_open_count` cumule sur tout le processus.
"""

import os
import re
import sys

_VERITE = re.compile(r"(?:^|/)verites?(?:[./]|$)")
_S30 = re.compile(r"(?<!\d)30(?:00[1-9]|0[1-9]\d|[1-9]\d\d)(?!\d)")
# `plate` est ouvert depuis E111 (contrôle du piège de la couleur). `straw_hat` ne s'ouvre qu'une fois, pour la preuve finale : PREUVE_FINALE=straw_hat dans l'environnement
_FERMES = re.compile(r"(?:^|/)jamais_ouvert(?:[/_.]|$)" if os.environ.get("PREUVE_FINALE") == "straw_hat" else r"(?:^|/)straw_hat(?:[/_.]|$)")
_DONNEES = re.compile(r"(?:materials-seg-data|synthetic|martine|banc-synthese)")
_EVENEMENTS = {"open", "os.listdir", "os.scandir"}


def _normaliser(brut):
    if brut is None or isinstance(brut, int):
        return ""
    try:
        return os.path.abspath(os.fsdecode(brut)).replace("\\", "/").lower()
    except (TypeError, ValueError):
        return ""


def chemin_ferme(chemin):
    chemin = _normaliser(chemin)
    if not _DONNEES.search(chemin):
        return False
    if "/.cache/huggingface/" in chemin:  # noms temporaires au hasard, où une graine S30 peut apparaître par accident
        return bool(_FERMES.search(chemin))
    return bool(_FERMES.search(chemin) or _S30.search(chemin))


def scene_fermee(nom):
    nom = str(nom).lower()
    return bool(_FERMES.search("/" + nom) or _S30.search(nom) or re.search(r"(?:^|_)s30(?:_|$)", nom))


class _Garde:
    def __init__(self):
        self.profondeur = 0
        self.verite_ouvertes = []
        self.fermes_ouverts = []
        self._originaux = []
        sys.addaudithook(self._audit)

    @property
    def verite_open_count(self):
        return len(self.verite_ouvertes)

    def verifier(self, brut):
        if chemin_ferme(brut):
            self.fermes_ouverts.append(str(brut))
            raise RuntimeError(f"objet fermé : {brut}")
        if self.profondeur and _VERITE.search(_normaliser(brut)):
            self.verite_ouvertes.append(str(brut))
            raise RuntimeError(f"lecture de verite/ pendant la prédiction : {brut}")

    def _audit(self, evenement, arguments):
        if evenement in _EVENEMENTS and arguments:
            self.verifier(arguments[0])

    def _envelopper(self, module, nom):
        original = getattr(module, nom)

        def enveloppe(chemin, *args, **kwargs):
            if isinstance(chemin, (str, os.PathLike)):
                self.verifier(chemin)
            return original(chemin, *args, **kwargs)

        setattr(module, nom, enveloppe)
        self._originaux.append((module, nom, original))

    def __enter__(self):
        if self.profondeur == 0:
            from PIL import Image

            self._envelopper(Image, "open")
            try:
                import OpenEXR
            except ImportError:
                pass
            else:
                self._envelopper(OpenEXR, "File")
        self.profondeur += 1
        return self

    def __exit__(self, *_):
        self.profondeur -= 1
        if self.profondeur == 0:
            while self._originaux:
                module, nom, original = self._originaux.pop()
                setattr(module, nom, original)


GARDE_VERITE = _Garde()

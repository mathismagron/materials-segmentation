"""Données partagées du BE PBI 3D. Voir `docs/donnees-partagees.md`."""

import os

# Plus de connexions en parallèle pour les transferts Xet. Lu à l'import de huggingface_hub, d'où sa place ici.
# HF_XET_HIGH_PERFORMANCE=0 dans l'environnement le désactive.
os.environ.setdefault("HF_XET_HIGH_PERFORMANCE", "1")

from .acces import assurer, etat, publier, vider
from .commun import racine

__all__ = ["assurer", "etat", "publier", "racine", "vider"]

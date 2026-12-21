"""Décider si un objet a assez de relief fin pour donner les micro-pentes au réseau (E013).

Sur un objet lisse, les micro-pentes ne contiennent que du bruit et des restes de courbure, et le réseau
y voit de faux matériaux. Le seuil vient des seules références, deux sphères lisses et rock.
"""

from __future__ import annotations

import math

import numpy as np

from hybride_unifie.gnn.types import DonneesRegions


def relief_median(donnees: DonneesRegions) -> float:
    """Médiane sur l'objet de la plus grande amplitude de pente à l'échelle fine."""
    if donnees.micro_relief is None:
        raise ValueError("Régions extraites sans micro-pentes")
    pente = np.asarray(donnees.micro_relief, dtype=np.float64)[:, 0]
    pente = pente[np.isfinite(pente)]
    return float(np.median(pente)) if len(pente) else 0.0


def seuil_relief(spheres_lisses: list[DonneesRegions], rock: DonneesRegions) -> float:
    """Moyenne géométrique entre la sphère la plus bruitée et rock, infinie si rock ne s'en détache pas."""
    bruit, relief = max(relief_median(s) for s in spheres_lisses), relief_median(rock)
    return math.sqrt(bruit * relief) if relief > 2.0 * bruit > 0.0 else math.inf

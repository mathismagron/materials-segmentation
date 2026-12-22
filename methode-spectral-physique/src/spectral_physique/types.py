"""Contrats de donnees partages entre decoupage, descripteurs et solveur."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class ConfigDecoupage:
    """Parametres physiques du decoupage en superpixels invariant exr_v1."""

    taille_region_mm: float = 1.6
    poids_normale: float = 1.0
    poids_photometrie: float = 2.0
    poids_relief: float = 1.0
    poids_spatial: float = 0.5
    n_iterations: int = 8
    min_pixels_region: int = 8
    seuil_ombre_cos: float = 0.08
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResultatDecoupage:
    """Sortie du module autonome de decoupage en superpixels invariants."""

    labels_regions: np.ndarray  # (H, W) int32, -1 hors masque, 0..R-1 dans le masque
    masque: np.ndarray  # (H, W) bool
    n_regions: int
    aires_px: np.ndarray  # (R,) int64
    centroides_3d: np.ndarray  # (R, 3) float32 en mm
    normales_3d: np.ndarray  # (R, 3) float32 unitaires
    aretes: np.ndarray  # (E, 2) int32 paires (i, j) avec i < j
    longueurs_frontiere: np.ndarray  # (E,) float32 nombre de pixels de frontiere
    scores_frontiere: np.ndarray  # (E,) float32 contraste invariant le long de la frontiere
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass
class DescripteursRegions:
    """Descripteurs physiques par region issus de la representation unifiee."""

    n_regions: int
    # Factorisation BRDF angulaire sans albedo diffus (coordonnees physiques theta_h, theta_d)
    profil_speculaire: np.ndarray  # (R, D_spec) float32
    energie_speculaire: np.ndarray  # (R,) float32
    rugosite_effective: np.ndarray  # (R,) float32 estimee depuis les lobes angulaires
    # Chromaticite speculaire et metallicite (Q14)
    chroma_speculaire: np.ndarray  # (R, 3) float32 normalisee ou projetee
    score_metallique: np.ndarray  # (R,) float32 dans [0, 1]
    # Micro-relief 2,5D sans albedo (F1-4 spectral, anisotrope, periodique)
    relief_spectral: np.ndarray  # (R, D_rel) float32
    energie_relief: np.ndarray  # (R,) float32
    # Fiabilite, visibilite et garde ombres/cavites
    observabilite: np.ndarray  # (R,) float32 dans [0, 1]
    score_cavite: np.ndarray  # (R,) float32 dans [0, 1]
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConfigSolveur:
    """Parametres du clustering spectral tolerant a l'usure (Q15) et de la selection de K (P4)."""

    poids_speculaire: float = 1.0
    poids_chroma_metal: float = 1.0
    poids_relief: float = 1.0
    tau_homogeneite: float = 0.20
    tau_fusion: float = 0.35
    tau_barriere: float = 0.30
    k_non_local: int = 8
    penalite_mdl: float = 1.0
    k_max: int = 24
    regime_v1: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResultatSegmentation:
    """Sortie finale de segmentation sur une vue cible (Q16 : 100 % du masque etiquete)."""

    carte_labels: np.ndarray  # (H, W) int32, 0 hors masque, 1..K dans le masque
    masque: np.ndarray  # (H, W) bool
    k_pred: int
    couverture_masque: float
    labels_regions: np.ndarray | None = None  # (R,) int32 dans 1..K
    confiance: np.ndarray | None = None  # (H, W) float32 optionnel dans [0, 1]
    diagnostics: dict[str, Any] = field(default_factory=dict)

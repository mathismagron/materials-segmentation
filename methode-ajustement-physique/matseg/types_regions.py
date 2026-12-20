"""Contrat de donnees partage pour le pivot E080 (regions denses, photometrie corrigee et fusion RAG).

Ce module ne contient que les dataclasses d'interface entre :
- `matseg.photometrie_dense` (extraction physique, gains LED P8, regions compactes 2D/3D)
- `matseg.fusion_rag_dense` (VarPro dielectrique/conducteur, fusion locale RAG-1 et non locale RAG-2)
- `matseg.e080_fusion_regions` (CLI calibrer/predire/noter/figures, garde verite/, SLURM Vulcan)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

TRANCHES_DEFAUT: tuple[tuple[float, float], ...] = (
    (0.0, 4.0),
    (4.0, 8.0),
    (8.0, 14.0),
    (14.0, 22.0),
    (22.0, 35.0),
    (35.0, 60.0),
)


@dataclass(frozen=True)
class ConfigPhotometrie:
    """Reglages d'extraction photometrique et de decoupage en petites regions compactes."""

    taille_region_mm: float = 2.0
    mode_decoupage: str = "geo"  # "geo" (variantes A, C) ou "geo_albedo" (variantes B, D)
    tranches_theta_h: tuple[tuple[float, float], ...] = TRANCHES_DEFAUT
    seuil_diffus_deg: float = 25.0
    min_led_diffus: int = 4
    seuil_nl: float = 0.25
    seuil_nv: float = 0.20
    seuil_saturation: float = 0.90
    bruit_a: float = 1e-6
    bruit_b: float = 5e-4
    calibrer_gains: bool = True
    calculer_micro_pentes: bool = False
    poids_albedo_decoupage: float = 1.0
    poids_spec_decoupage: float = 1.0
    cos_discontinuite: float = 0.8191520442889918  # cos(35 deg)
    version_schema: str = "e080-v1"


@dataclass
class DonneesRegions:
    """Statistiques suffisantes a 2 plis par region compacte et graphe d'adjacence."""

    n_regions: int
    n_tranches: int
    tranches_centres_deg: np.ndarray   # [B], float64
    poids_px: np.ndarray               # [R], float64 (aire / nombre de pixels)
    centres_3d: np.ndarray             # [R, 3], float64 (mm)
    normales_moy: np.ndarray           # [R, 3], float64 (unitaires)
    aretes: np.ndarray                 # [E, 2], int32 (u < v)
    longueurs_aretes: np.ndarray       # [E], float64 (pixels de frontiere commune)
    # Statistiques a 2 plis disjoints (pli 0 et pli 1)
    exces_rvb: np.ndarray              # [R, 2, B, 3], float64 (normalise en bruit sigma_I, NaN si vide)
    exces_brut_rvb: np.ndarray         # [R, 2, B, 3], float64 (en unites I/(E*nl) - rho, NaN si vide)
    poids_ang: np.ndarray              # [R, 2, B], float64 (somme des poids effectifs, 0 si vide)
    compte_ang: np.ndarray             # [R, 2, B], int32 (observations valides non saturees)
    compte_sature: np.ndarray          # [R, 2, B], int32 (pics satures non ombres)
    taux_sature: np.ndarray            # [R, 2, B], float64 in [0, 1]
    chi_spec: np.ndarray               # [R, 2, 2], float64 (log(R/G), log(B/G) speculaire non sature, NaN si vide)
    poids_chi: np.ndarray              # [R, 2], float64
    albedo_rvb: np.ndarray             # [R, 3], float64 (diffus hors reflet, NaN si vide)
    albedo_lab: np.ndarray             # [R, 3], float64 (CIELab, NaN si vide)
    gains_led: np.ndarray              # [M], float64 (P8, M arbitraire)
    sigma_diffus: float
    micro_relief: np.ndarray | None = None    # [R, 4], float64 optionnel (gx_rms, gy_rms, aniso, shadow_mad)
    carte_regions: np.ndarray | None = None   # [H, W], int32 (-1 hors masque, 0..R-1 sur 100 % du masque)
    masque: np.ndarray | None = None          # [H, W], bool
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConfigFusion:
    """Hyperparametres du moteur de fusion RAG-1 (local) + RAG-2 (non local) + K (P4)."""

    variante_albedo: str = "A"  # "A", "B", "C" ou "D" (plan S30)
    tau_loc: float = 2.5
    tau_glob: float = 3.0
    poids_albedo: float = 0.35
    poids_metal: float = 1.5
    poids_sature: float = 1.5
    poids_relief: float = 1.0
    facteur_derive_locale: float = 1.25
    min_obs_region: int = 8
    min_poids_veto: float = 2.0
    seuil_veto_fraction: float = 0.50
    min_pixels_composante: int = 12
    nu_student: float = 4.0
    n_atomes_ggx: int = 10
    device: str = "cpu"


@dataclass
class ResultatFusion:
    """Sortie complete de la fusion RAG (couverture 100 % Q16 et K estime P4)."""

    labels_regions: np.ndarray                # [R], int32 in 0..K-1
    k_rag1: int
    k_final: int
    confiance_regions: np.ndarray             # [R], float64 in [0, 1]
    est_conducteur: np.ndarray                # [R], bool
    n_fusions_rag1: int
    n_fusions_rag2: int
    n_vetos: int
    carte_labels: np.ndarray | None = None    # [H, W], int32 (0..K-1 sur masque, -1 hors masque)
    diagnostics: dict[str, Any] = field(default_factory=dict)

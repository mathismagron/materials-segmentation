# Provenance : vendore en autonomie depuis `methode/reseau-regions` (commit ac55f86 sur base V4.5 7994485, audit PASS).
# Import interne reecrit vers `hybride_unifie.gnn`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Contrats de donnees pour le substrat 2 mm, le modele neuronal et le solveur RAG."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

# 7 tranches de theta_h en degres : resolution fine autour du pic speculaire (0-18 deg)
# tout en gardant assez d'observations par region 2 mm des V = 1.
TRANCHES_DEFAUT: tuple[tuple[float, float], ...] = (
    (0.0, 3.5),
    (3.5, 7.0),
    (7.0, 12.0),
    (12.0, 19.0),
    (19.0, 29.0),
    (29.0, 44.0),
    (44.0, 65.0),
)


@dataclass(frozen=True)
class ConfigPhotometrie:
    """Reglages d'extraction photometrique et de decoupage en super-regions compactes de 2 mm."""

    taille_region_mm: float = 2.0
    mode_decoupage: str = "geo_albedo"  # "geo" ou "geo_albedo"
    poids_albedo_decoupage: float = 0.25
    poids_spec_decoupage: float = 0.35
    tranches_theta_h: tuple[tuple[float, float], ...] = TRANCHES_DEFAUT
    seuil_diffus_deg: float = 25.0
    min_led_diffus: int = 4
    seuil_nl: float = 0.20
    seuil_nv: float = 0.15
    seuil_saturation: float = 0.90
    bruit_a: float = 1e-6
    bruit_b: float = 2e-3
    cos_discontinuite: float = 0.8191520442889918  # cos(35 deg)
    calibrer_gains: bool = True
    calculer_micro_pentes: bool = False
    echelle_rvb: tuple[float, float, float] | None = None
    recoloration_graine: int | None = None  # None = normal ; int = permutation/modulation de l'albedo diffus
    recoloration_mode: str = "defaut"  # Sur points ou, pour le contrôle P1 commun, "exr_v1_<mode>" avant projection.


@dataclass
class DonneesRegions:
    """Statistiques suffisantes a 2 plis par super-region compacte et graphe d'adjacence (RAG)."""

    n_regions: int
    n_tranches: int
    tranches_centres_deg: np.ndarray  # [B]
    tranches_bornes_deg: np.ndarray  # [B, 2]
    poids_px: np.ndarray  # [R]
    centres_3d: np.ndarray  # [R, 3]
    normales_moy: np.ndarray  # [R, 3]
    courbure_locale: np.ndarray  # [R] dispersion des normales intra-region (1 - ||sum n|| / count)
    aretes: np.ndarray  # [E, 2] int32, u < v
    longueurs_aretes: np.ndarray  # [E] float64
    exces_rvb: np.ndarray  # [R, 2, B, 3] exces normalise par sigma_scene
    exces_brut_rvb: np.ndarray  # [R, 2, B, 3] exces physique (rvb/E - rho*nl)*nv * echelle_rvb
    poids_ang: np.ndarray  # [R, 2, B] precision exacte par tranche et pli
    compte_ang: np.ndarray  # [R, 2, B] int32 observations non saturees
    compte_sature: np.ndarray  # [R, 2, B] int32 observations saturees
    taux_sature: np.ndarray  # [R, 2, B] fraction saturee
    chi_spec: np.ndarray  # [R, 2, 2] log-chromaticite speculaire (Q14)
    poids_chi: np.ndarray  # [R, 2] poids SNR^2 de chi_spec
    albedo_rvb: np.ndarray  # [R, 3] diffuse albedo (hors encodeur neuronal pur, utilise en geo_albedo/temoin)
    albedo_lab: np.ndarray  # [R, 3] CIELab
    gains_led: np.ndarray  # [M]
    sigma_diffus: float
    micro_relief: np.ndarray | None = None  # [R, 8] multi-echelles F1-4 (aveugle couleur)
    carte_regions: np.ndarray | None = None  # [H, W] int32 (-1 hors masque)
    masque: np.ndarray | None = None  # [H, W] bool
    rgb_moy: np.ndarray | None = None  # [H, W, 3] float32
    pix_phot: np.ndarray | None = None  # [n_hit, 11] float16 (ex_b0..3, sat_b0..1, chi_r/b, n_xyz; aveugle albedo)
    pix_yx: np.ndarray | None = None  # [n_hit, 2] int16 (coordonnees y, x des pixels masques)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConfigSolveur:
    """Reglages du solveur hierarchique sans mur Multicut (RAG-1 local + RAG-2 non local)."""

    tau_loc: float = 0.45
    tau_glob: float = 0.45
    poids_emb_loc: float = 0.0
    poids_emb_glob: float = 0.15
    poids_varpro: float = 0.0  # 0.0 = pur neuronal ; > 0 = hybride neuronal + VarPro
    varpro_echelle: float = 6.0
    seuil_drift_attenuation: float = 0.50
    min_px_eclat: int = 45
    min_frac_eclat: float = 0.0025
    max_reg_eclat: int = 2
    seuil_chi_protege: float = 0.18
    seuil_sat_protege: float = 0.15
    diffuser_aveugle: bool = True
    sigma_lab_diffusion: float = 12.0
    plancher_alb_diffusion: float = 0.12
    raffiner_corridor_px: bool = True
    corridor_mm: float = 3.0
    # Descente vérifiée après RAG-1. Un seuil nul la désactive et redonne le solveur d'E004.
    seuil_descente: float = 0.0
    min_obs_noyau: int = 100  # régions vues près du reflet, sous lesquelles le score cumulé est instable
    facteurs_descente: tuple[float, ...] = (0.5, 0.25, 0.12, 0.06, 0.03, 0.015)


@dataclass
class ResultatSegmentation:
    """Sortie complete de la segmentation d'une scene."""

    labels_regions: np.ndarray  # [R] int32 dans 0..K-1
    n_groupes: int
    carte_pixels: np.ndarray | None  # [H, W] int32 (-1 hors masque, >= 0 dans masque)
    p_diff_aretes: np.ndarray  # [E] float32
    p_drift_aretes: np.ndarray  # [E] float32
    p_blind_aretes: np.ndarray  # [E] float32
    embeddings: np.ndarray  # [R, D] float32
    meta: dict[str, Any] = field(default_factory=dict)

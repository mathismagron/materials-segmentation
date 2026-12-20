"""Contrats de types, constantes physiques et conventions partagees (Blueprint 1 V1).

Conventions geometriques (docs/martine.md) :
- Repere maillage vs AliceVision sfm.json : W = diag(1, -1, -1).
  R' = W @ R, C' = W @ C, X_gt = C' + R' @ X_cam.
- Les tenseurs spatialises suivent l'ordre PyTorch [B, K, C, H, W] ou [B, C, H, W].
- Aucune constante de nombre de LED (P8) : K et M sont toujours dynamiques.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import torch

# Transformation camera AliceVision -> repere maillage gt.ply (docs/martine.md)
W_MARTINE: np.ndarray = np.diag([1.0, -1.0, -1.0]).astype(np.float64)

# Bruit capteur MARTINE mesure sur rock d8 (docs/banc-synthese.md), canaux R, V, B
NOISE_A_DEFAULT: tuple[float, float, float] = (5.3e-9, 1.8e-10, 1.3e-9)
NOISE_B_DEFAULT: tuple[float, float, float] = (2.4e-5, 7.6e-6, 1.1e-5)

# Etiquettes disjointes de l'oracle D^2 unifie (Blueprint 1, section 2.2)
LABEL_J: int = 0       # Saut franc (Jump)
LABEL_C: int = 1       # Continu / lisse / imprimé plat (Continuous)
LABEL_U: int = 2       # Indecis / bande aveugle (Unobservable)
LABEL_IGNORE: int = -1 # Zone tampon [9, 16) ou cas intermediaires

# Groupes GroupDRO (Blueprint 1, section 2.3)
GROUP_NAMES: tuple[str, ...] = (
    "bande_aveugle",
    "metaux",
    "imprimes_vernis",
    "trame_noir_blanc",
    "normales_s08",
    "vue_unique_general",
)
NUM_GROUPS: int = len(GROUP_NAMES)


@dataclass
class BarrierConfig:
    """Reglages de la barriere physique F1."""

    gain_passes: int = 5
    gain_q_low: float = 0.20
    gain_q_high: float = 0.70
    gain_bootstrap_blocks: int = 8
    gain_sigma_ref: float = 0.02
    gain_sigma_thresh: float = 0.03

    gn_steps: int = 3
    gn_huber_delta: float = 0.1
    gn_max_step_deg: float = 4.0
    gn_damping: float = 1e-3
    gn_spec_quantile: float = 0.75
    smooth_radius_mm: float = 2.0

    rank_margin: int = 8
    use_fallback_4th_col: bool = False
    eps_d_fallback_thresh: float = 0.01
    principled_f0: float = 0.04
    principled_power: float = 5.0
    ref_albedo_weights: float = 0.5

    micro_spec_quantile: float = 0.75
    micro_shadow_quantile: float = 0.15
    micro_irls_passes: int = 3
    micro_ridge: float = 1e-4
    micro_tau_g: float = 1e-2
    eps_rho: float = 1e-3
    symlog_scale: float = 1e-2

    noise_a: tuple[float, float, float] = NOISE_A_DEFAULT
    noise_b: tuple[float, float, float] = NOISE_B_DEFAULT


@dataclass
class ModelConfig:
    """Reglages du reseau V1 (1 membre SetConv2D multi-echelles + Transformer 1D)."""

    in_channels: int = 8
    geom_dim: int = 10
    trunk_channels: tuple[int, int, int, int] = (32, 64, 96, 128)
    pma_seeds: int = 4
    num_scales: int = 3
    stencil_positions: int = 8
    stencil_tangential_offsets: int = 4
    stencil_step_mm_s0: float = 0.5
    edge_hidden_dim: int = 256
    edge_num_layers: int = 2
    edge_num_heads: int = 4
    descriptor_dim: int = 32
    student_df: float = 4.0
    dropout: float = 0.05


@dataclass
class GuardConfig:
    """Reglages de la garde d'albedo certifiee en 2 temps et du solveur Multicut."""

    tau_j: float = 0.60
    tau_u: float = 0.20
    z_alpha: float = 2.0
    m0: float = 0.25
    nu0: float = 1.0
    eta_a: float = 0.50
    c_max: float = 4.0
    s_max: float = 3.0
    kappa_f: float = 1.0
    tau_0: float = 0.50
    corridor_radius_mm: float = 3.0
    veto_certified_frac: float = 0.60
    merge_delta: float = 0.35
    min_region_blocks: int = 3
    undecided_pu_thresh: float = 0.50
    h_max_bits: float = 8.0
    student_df: float = 4.0
    eps_tot_multiview: float = 0.005
    eps_tot_singleview: float = 0.02
    min_speck_nodes: int = 0
    block_size_mm: float = 8.0


@dataclass
class ChartBatch:
    """Lot de chartes 2D/surface (simulateur F2 ou patch reel MARTINE/banc).

    Formes :
    - radiance        : [B, K, 3, H, W] float32 (lineaire, image noire soustraite)
    - radiance_recol  : [B, K, 3, H, W] float32 ou None (jumeau recolore pour L_inv)
    - irradiance      : [B, K, H, W]    float32 (E_o = I0 * max(0, a.(-l))^mu / d^2)
    - light_dirs      : [B, K, 3, H, W] float32 (unitaires surface -> LED)
    - view_dirs       : [B, K, 3, H, W] float32 (unitaires surface -> camera)
    - normals_mesh    : [B, 3, H, W]    float32 (normales macro / maillage, potentiellement s08)
    - valid_mask      : [B, K, H, W]    bool    (observations valides hors exclusions/ombres)
    - led_ids         : [B, K]          int64   (indices LED 0..M-1, -1 si rembourrage)
    - view_ids        : [B, K]          int64   (indices de vue 0..V-1, -1 si rembourrage)
    - geom_film       : [B, K, 10]      float32 (angles + log E + vue unique + log kappa)
    - kappa           : [B]             float32 (facteur d'inflation de bruit >= 1)
    - edge_coords     : [B, E, 4]       float32 (y, x, ny, nx) en coordonnees texel
    """

    radiance: torch.Tensor
    irradiance: torch.Tensor
    light_dirs: torch.Tensor
    view_dirs: torch.Tensor
    normals_mesh: torch.Tensor
    valid_mask: torch.Tensor
    led_ids: torch.Tensor
    view_ids: torch.Tensor
    geom_film: torch.Tensor
    kappa: torch.Tensor
    pixel_size_mm: float = 0.25

    radiance_recol: torch.Tensor | None = None
    tangent_u: torch.Tensor | None = None
    tangent_v: torch.Tensor | None = None

    # Cibles d'entrainement (toujours None lors de l'inference sur donnees reelles)
    edge_coords: torch.Tensor | None = None
    edge_labels: torch.Tensor | None = None
    edge_d2_ref: torch.Tensor | None = None
    edge_jump_target: torch.Tensor | None = None
    edge_slope_target: torch.Tensor | None = None
    site_material_ids: torch.Tensor | None = None
    group_ids: torch.Tensor | None = None
    is_recolor_positive: torch.Tensor | None = None

    noise_a: torch.Tensor | None = None
    noise_b: torch.Tensor | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to(self, device: torch.device | str) -> ChartBatch:
        """Deplace tous les tenseurs non nuls vers `device`."""
        kwargs: dict[str, Any] = {}
        for f_name in self.__dataclass_fields__:
            val = getattr(self, f_name)
            if isinstance(val, torch.Tensor):
                kwargs[f_name] = val.to(device)
            else:
                kwargs[f_name] = val
        return ChartBatch(**kwargs)


@dataclass
class BarrierOutput:
    """Sortie de la barriere physique F1.

    - features   : [B, K, 8, H, W] (symlog(R) 3, levier 1, validite 1, g_hat 2, s_ombre 1)
    - residual   : [B, K, 3, H, W] (residu projete pondere R = P W^{1/2} Y~)
    - albedo_hat : [B, 3, H, W]    (uniquement pour budget B_e et corridor etape 2, jamais entre dans le reseau)
    - normal_hat : [B, 3, H, W]    (normales affinees par 3 pas GN lisses)
    - micro_slope: [B, 2, H, W]    (g_hat hors-speculaire, lemme F1-4)
    - shadow_mad : [B, 1, H, W]    (s_ombre hors-speculaire)
    - leverage   : [B, K, H, W]    (diagonale du projecteur de la base diffuse)
    - gains_hat  : [B, M] ou None  (gains globaux estimes par LED)
    - basis_cols : [B]             (nombre de colonnes retenues dans la base diffuse)
    """

    features: torch.Tensor
    residual: torch.Tensor
    albedo_hat: torch.Tensor
    normal_hat: torch.Tensor
    micro_slope: torch.Tensor
    shadow_mad: torch.Tensor
    leverage: torch.Tensor
    gains_hat: torch.Tensor | None = None
    basis_cols: torch.Tensor | None = None


@dataclass
class EdgePrediction:
    """Sortie du reseau SharedPyrStencilNet."""

    logits_jcu: torch.Tensor               # [B, E, 3] logits (J, C, U)
    probs_jcu: torch.Tensor                # [B, E, 3] probabilites softmax
    jump_pred: torch.Tensor                # [B, E, 1] amplitude de saut predite
    slope_pred: torch.Tensor               # [B, E, 1] pente predite
    site_descriptors: torch.Tensor         # [B, D_z, H, W] descripteurs de voisinage z_x
    pred_mean: torch.Tensor | None = None  # [B, K_hold, 3, H, W] tete predictive masquee
    pred_scale: torch.Tensor | None = None # [B, K_hold, 3, H, W] echelle Student-t4 (gradient coupe)
    pred_mask: torch.Tensor | None = None  # [B, K_hold] indices ou masque des images tenues a part


@dataclass
class SegmentationResult:
    """Resultat de la garde d'albedo en 2 temps, du solveur Multicut et de la fusion non locale."""

    labels_stage1: np.ndarray        # [H, W] ou [N] etiquettes a = 0 (fixe K_1)
    labels_stage2: np.ndarray        # [H, W] ou [N] etiquettes apres corridor avec a_e (meme K_1)
    labels_final: np.ndarray         # [H, W] ou [N] etiquettes apres fusion non locale (100% couverts)
    certified_edges: np.ndarray      # [E] bool chi_e
    edge_costs_zero_albedo: np.ndarray  # [E] float64 c_e(0)
    edge_costs_with_albedo: np.ndarray  # [E] float64 c_e(a)
    confidence_pu: np.ndarray        # [H, W] ou [N] carte de confiance p_U (Q16)
    k_stage1: int
    k_final: int
    solver_used: str
    diagnostics: dict[str, Any] = field(default_factory=dict)

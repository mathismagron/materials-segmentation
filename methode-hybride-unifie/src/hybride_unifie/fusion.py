"""Interface modulaire de fusion hybride unifiee (Part B).

Permet de brancher sans couplage circulaire :
1. Les probabilites d'aretes `p_same` issues d'un reseau GNN (`RegionPhysGNN`, `methode/reseau-regions`)
   directement sur les conductances `W_ij` de la diffusion harmonique (`ext_edge_prob`).
2. Les descripteurs de micro-relief insensibles aux couleurs (`SpecFreeDINOv2DoRA`, `dino_relief.api`)
   sur les surfels de `sneakers` d4 pour enrichir la decouverte d'ancres sur micro-textures mates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class SignauxExternes:
    """Signaux optionnels injectables dans la diffusion harmonique certifiee."""

    edge_p_same: np.ndarray | None = None  # [E] probabilite d'identite de materiau sur chaque arete
    micro_features: np.ndarray | None = None  # [R, D] descripteurs de micro-relief par surfel
    source: str = "aucun"


def calculer_affinite_micro_aretes(
    micro_features: np.ndarray,
    aretes: np.ndarray,
    sigma_cos: float = 0.25,
) -> np.ndarray:
    """Convertit des descripteurs de micro-relief par surfel en affinites d'aretes `[E]` dans `[0, 1]`."""
    if len(aretes) == 0 or len(micro_features) == 0:
        return np.ones(len(aretes), dtype=np.float64)
    f = np.asarray(micro_features, dtype=np.float64)
    f = f / np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-8)
    u, v = aretes[:, 0], aretes[:, 1]
    d_cos = np.clip(1.0 - (f[u] * f[v]).sum(axis=1), 0.0, 2.0)
    return np.exp(-d_cos / max(sigma_cos, 1e-3))


def charger_signaux_externes_npz(chemin_npz: str | None) -> SignauxExternes:
    """Charge un fichier `.npz` optionnel de signaux externes (ex. export `dino_relief` ou `neural-regions`)."""
    if not chemin_npz:
        return SignauxExternes()
    with np.load(chemin_npz, allow_pickle=False) as z:
        return SignauxExternes(
            edge_p_same=z["edge_p_same"] if "edge_p_same" in z else None,
            micro_features=z["micro_features"] if "micro_features" in z else None,
            source=str(chemin_npz),
        )

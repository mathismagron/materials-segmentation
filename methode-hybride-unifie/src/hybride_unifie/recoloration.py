"""Contrôle P1 sur les mêmes images par LED dans les trois branches."""

from __future__ import annotations

import numpy as np


MODES_P1 = ("iso", "gains", "noniso3x")
VERSION_P1 = "exr_v1"


def recolorer_exr(images: np.ndarray, masque: np.ndarray, mode: str) -> np.ndarray:
    """Transforme une pile [LED, H, W, 3] après soustraction du noir.

    La médiane par pixel sert de proxy du diffus. Le supplément au-dessus de
    1,25 fois le niveau médian ne reçoit plus de correction supplémentaire.
    Ce contrôle sur les images ne remplace pas un nouveau rendu physique.
    """
    if mode not in MODES_P1:
        raise ValueError(f"Recoloration P1 inconnue {mode!r}")
    sortie = images.copy()
    if not masque.any():
        return sortie
    px = images[:, masque, :]
    med = np.median(px, axis=0)
    if mode == "noniso3x":
        from hybride_unifie.fusion import appliquer_recoloration_diffuse_non_isometrique

        cible = appliquer_recoloration_diffuse_non_isometrique(med, graine=2026)
    else:
        cible = med[:, [1, 2, 0]]
        if mode == "gains":
            cible = cible * np.random.default_rng(42).uniform(0.65, 1.35, 3)
    lumiere = np.maximum(px.mean(axis=-1), 0.0)
    niveau = np.maximum(med.mean(axis=-1), 1e-5)
    poids = np.minimum(lumiere / niveau[None, :], 1.25)
    delta = (cible - med)[None, :, :] * poids[..., None]
    sature = px.max(axis=-1, keepdims=True) >= 0.96
    sortie[:, masque, :] = np.where(sature, px, np.maximum(px + delta, 0.0))
    return sortie

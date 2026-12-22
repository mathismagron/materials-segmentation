"""Contrôle de recoloration `exr_v1`, repris à l'identique de `origin/fix/hybride-controle-permutation`.

La transformation s'applique aux EXR linéaires d'une pose, après soustraction de l'image noire et avant toute autre
étape. Elle remplace la couleur diffuse de chaque pixel (médiane sur les LED) et garde l'excès spéculaire.
"""

import numpy as np

from .plan import MODES


def _cible_non_isometrique(rho, graine=2026):
    rho = np.maximum(np.asarray(rho, dtype=np.float64), 0.0)
    lum = rho.mean(axis=-1)
    positifs = lum[lum > 1e-4]
    mediane = float(np.median(positifs)) if len(positifs) else 0.1
    ratio = np.clip(lum / max(mediane, 1e-4), 0.05, 8.0)
    facteur = 0.42 + 2.15 * np.exp(-1.65 * ratio)
    pair = int(graine) % 2 == 0
    perm = (2, 0, 1) if pair else (1, 2, 0)
    gains = np.array([1.75, 0.48, 1.32] if pair else [0.52, 1.68, 1.28], dtype=np.float64)
    nouveau = rho[..., perm] * gains * facteur[..., None]
    return np.where((lum > 1e-4)[..., None], nouveau, rho)


def recolorer_exr(images, masque, mode):
    """`images` : [LED, H, W, 3] sans le noir. `masque` : [H, W] de la pose. Rend une copie recolorée."""
    if mode not in MODES:
        raise ValueError(f"recoloration inconnue : {mode!r}")
    sortie = images.copy()
    if not masque.any():
        return sortie
    px = images[:, masque, :]
    med = np.median(px, axis=0)
    if mode == "noniso3x":
        cible = _cible_non_isometrique(med, graine=2026)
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

"""E052. Correction relative des LED d'une seule pose, sans lecture des labels."""
import torch
from torch.nn.functional import normalize

from matseg.simulation_locale import masques


def corriger(zone, rvb, iterations=4):
    """Un gain par LED et par variante. Le lot doit appartenir à la même pose.

    Un reflet blanc ajoute la même intensité à chaque canal. L'écart max-min
    suit donc le diffus hors saturation. Repli vers les gris loin du reflet
    si la pose ne contient pas assez de points colorés.
    """
    ok = masques(zone)
    p = (zone.l*zone.n[:, :, None]).sum(-1)
    h = normalize(zone.l+zone.v[:, :, None], dim=-1)
    nh = (h*zone.n[:, :, None]).sum(-1)
    chroma = rvb.amax(-1) - rvb.amin(-1)
    gris = rvb.mean(-1)
    barre = (chroma*ok).sum(-1) / ok.sum(-1).clamp_min(1)
    colores = (barre > .025) & (ok.sum(-1) >= 8)
    couleur = (colores.sum((-2, -1)) >= 40)[:, None, None, None]
    valeurs = torch.where(couleur, chroma, gris)
    utile = ok & (p > .35) & torch.where(couleur, colores[..., None] & (nh < .99), nh < .92)
    utile &= utile.sum(-1, keepdim=True) >= 7
    # Ajuster un Lambert à normale libre, puis estimer le défaut commun à chaque LED.
    l = zone.l*utile[..., None]
    lt = l.transpose(-1, -2)
    proj = torch.linalg.solve(lt @ l + 1e-5*torch.eye(3, device=l.device, dtype=l.dtype), lt)
    gains = torch.ones_like(valeurs[:, :1, :1])
    for _ in range(iterations):
        corr = valeurs / gains
        pred = (l @ (proj @ corr[..., None])).squeeze(-1)
        garder = utile & (pred > .01)
        ratio = (corr/pred.clamp_min(.01)).masked_fill(~garder, torch.nan)
        facteur = ratio.flatten(1, 2).nanmedian(1).values[:, None, None]
        facteur = torch.where(garder.sum((1, 2), keepdim=True) >= 16, facteur, 1.)
        gains = gains * facteur.clamp(.8, 1.2)
        gains = gains / gains.median(-1, keepdim=True).values
    return rvb / gains[..., None], gains

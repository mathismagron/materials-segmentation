"""E124 : une greffe de rang bas sur les derniers blocs du modèle visuel (LoRA, Hu et al., arXiv:2106.09685).

Les poids pré-entraînés ne bougent pas. À côté de chaque couche linéaire des `n` derniers blocs, une petite correction `x A B` apprend, nulle au départ :
le modèle greffé rend d'abord exactement la même chose. Une greffe de rang 16 sur douze blocs de ViT-L pèse environ 3 millions de nombres, contre 150 millions pour les blocs eux-mêmes.
"""

import torch
from torch import nn
from torch.utils.checkpoint import checkpoint


class Greffe(nn.Module):
    def __init__(self, lineaire, rang):
        super().__init__()
        self.lineaire = lineaire
        self.a = nn.Parameter(torch.randn(lineaire.in_features, rang, device=lineaire.weight.device) / rang**0.5 / 8)
        self.b = nn.Parameter(torch.zeros(rang, lineaire.out_features, device=lineaire.weight.device))

    def forward(self, x):
        return self.lineaire(x) + (x @ self.a.to(x.dtype)) @ self.b.to(x.dtype)


def greffer(modele, blocs, rang=16):
    """Pose les greffes sur les `blocs` derniers blocs de `modele.m` (`labo.visuel.Dino`), et gèle tout le reste. Rend {nom: paramètre}."""
    m = modele.m
    m.requires_grad_(False)
    n = len(m.layer)
    libres = {}
    for i in range(n - blocs, n):
        bloc = m.layer[i]
        for nom, x in [(k, v) for k, v in bloc.named_modules() if isinstance(v, nn.Linear)]:
            parent, _, feuille = nom.rpartition(".")
            g = Greffe(x, rang)
            setattr(bloc.get_submodule(parent), feuille, g)
            libres[f"{i}.{nom}.a"], libres[f"{i}.{nom}.b"] = g.a, g.b
        if not hasattr(bloc, "sans_reprise"):  # refaire le bloc au retour coûte du temps, mais garder ses calculs prendrait toute la carte
            bloc.sans_reprise = bloc.forward
            bloc.forward = lambda *x, f=bloc.sans_reprise, **k: checkpoint(f, *x, use_reentrant=False, **k) if torch.is_grad_enabled() else f(*x, **k)
    return libres


@torch.no_grad()
def regreffer(modele, etat):
    """Repose une greffe gardée : `etat` = {"blocs", "rang", "poids"}."""
    libres = greffer(modele, etat["blocs"], etat["rang"])
    assert set(libres) == set(etat["poids"]), "la greffe ne correspond pas au modèle"
    for k, p in libres.items():
        p.copy_(etat["poids"][k].to(p))
    return modele

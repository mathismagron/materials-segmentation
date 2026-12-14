"""E055. Embedding de matériau. Aucun neurone de sortie par classe."""
import torch
from torch import nn
from torch.nn import functional as F

from matseg.materiaux_continus import BANDES, CANAUX, distance_physique, materiaux, profil, simuler

FORMATS = {"cpu": (192, 0), "moyen": (384, 8), "grand": (768, 12)}


class Signature(nn.Module):
    def __init__(self, taille="cpu"):
        super().__init__()
        d, profondeur = FORMATS[taille]
        self.profondeur = profondeur
        if profondeur:
            self.jetons = nn.Linear(CANAUX, d)
            self.position = nn.Parameter(torch.randn(1, BANDES+1, d)*.02)
            self.corps = nn.Sequential(*[
                nn.TransformerEncoderLayer(d, d//64, 4*d, dropout=0., activation="gelu",
                                           batch_first=True, norm_first=True)
                for _ in range(profondeur)])
        else:
            self.corps = nn.Sequential(nn.Flatten(), nn.Linear(BANDES*CANAUX, d), nn.LayerNorm(d),
                                       nn.SiLU(), nn.Linear(d, d), nn.SiLU())
        self.sortie = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, 128))
        self.aux = nn.Linear(128, 5)

    def forward(self, x):
        if self.profondeur:
            tokens = self.jetons(x)
            x = torch.cat([torch.zeros_like(tokens[:, :1]), tokens], 1) + self.position
            h = self.corps(x)[:, 0]
        else:
            h = self.corps(x)
        return F.normalize(self.sortie(h).float(), dim=-1)


def lot(n, device, vues, leds):
    mat = materiaux(n, device)
    x, nb = profil(*simuler(mat.repeat(2, 1), vues, leds))
    return mat, x, nb


def objectif(modele, mat, x, nb):
    # Deux acquisitions indépendantes de chaque matière. Les voisins physiques restent des positifs partiels.
    z = modele(x)
    a, b = z.chunk(2)
    coord = distance_physique(mat)
    cible = torch.exp(-.5*torch.cdist(coord, coord).square())
    similarite = a @ b.T
    preuve = (.2+.8*(nb[:, :5].sum(-1)/3).clamp_max(1))
    u, v = preuve.chunk(2)
    poids = u[:, None]*v[None, :]
    metrique = (((similarite-cible)**2)*poids).sum()/poids.sum()
    positif = ((1-similarite.diag())*u*v).mean()
    cible_aux = coord.clone()
    cible_aux[:, :2] += 2
    prediction = modele.aux(z)
    physique = F.smooth_l1_loss(prediction, cible_aux.repeat(2, 1))
    return metrique + .16*positif + .10*physique

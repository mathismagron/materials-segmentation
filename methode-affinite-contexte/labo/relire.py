"""Relire une partie d'un objet : le reste est masqué, et les canaux centrés sur la scène se recentrent sur la partie gardée.

Un raster complet est gardé sur disque (`runs/rasters/`). Relire une région ne coûte donc que le passage du réseau, 0,1 à 0,5 s par essai.
"""

import torch

from affinite_contexte.entrainement import charger_reseau
from affinite_contexte.descripteurs import N_CANAUX, centrer
from affinite_contexte.modele import I_POSITION, Rasters
from affinite_contexte.partition import plongements
from affinite_contexte.porte import COTE, raster_de
from labo.commun import RUNS, M, W

POIDS = {"t13": W / "retenu/poids.pt", "t09": M / "final/poids.pt"}


def reseau(nom="t13"):
    return charger_reseau(POIDS[nom], "cpu")[0]


def cache(nom):
    for c in (M / "caches", W / "caches_validation", RUNS / "caches"):
        if (c / f"{nom}.npz").exists():
            return c / f"{nom}.npz"
    raise FileNotFoundError(nom)


def raster(nom, vues=8):
    return raster_de([cache(nom)], vues, RUNS / "rasters", "cpu")[0]


def recentrer(x):
    """`x` : canaux des cellules gardées [N, C]. Refait les canaux qui dépendent de la scène : écarts à la médiane, couleur, position."""
    x = torch.cat([centrer([x[:, :N_CANAUX].clone()])[0], x[:, N_CANAUX:]], 1)
    x[:, N_CANAUX:] = (x[:, N_CANAUX:] - x[:, N_CANAUX:].median(0).values).clamp(-4, 4)
    p = x[:, I_POSITION:I_POSITION + 3]
    p = p - p.mean(0)
    x[:, I_POSITION:I_POSITION + 3] = p / p.norm(dim=-1).quantile(0.9).clamp_min(1e-3)
    return x


def restreindre(r, garde):
    """Raster des seules cellules gardées (booléen par cellule, dans l'ordre du masque), recadré. Rend aussi le recadrage."""
    m = r.masque > 0
    g = torch.zeros_like(m)
    g[m] = torch.as_tensor(garde, device=m.device)
    y, x = torch.nonzero(g, as_tuple=True)
    y0, x0 = int(y.min()) // 4 * 4, int(x.min()) // 4 * 4
    y1, x1 = -(-(int(y.max()) + 1) // 4) * 4, -(-(int(x.max()) + 1) // 4) * 4
    c = (slice(y0, y1), slice(x0, x1))
    q = r.q
    cq = (slice(y0 * q, y1 * q), slice(x0 * q, x1 * q))
    ici = g[c]
    canaux = r.x.new_zeros(r.x.shape[0], *ici.shape)
    canaux[:, ici] = recentrer(r.x[:, c[0], c[1]][:, ici].T).T
    fin = ici.repeat_interleave(q, 0).repeat_interleave(q, 1).float()
    mp = r.masque_px[cq] * fin
    return Rasters(canaux, r.relief[:, cq[0], cq[1]] * mp, ici.float(), mp, q)


@torch.no_grad()
def lire(res, r, essais=8, debut=0, cote=COTE):
    """`z` [essais, cellules, D] et biais, dans l'ordre du masque de `r`."""
    s = plongements(res, r, essais, debut=debut, cote=cote, tous=True)
    return torch.stack([z for z, _ in s]), [float(b) for _, b in s]

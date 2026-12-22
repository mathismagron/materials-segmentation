"""De l'affinité à la partition : regroupement par corrélation dense, sans nombre de matériaux donné.

On groupe des cellules d'appui par liaison moyenne sur leurs log-cotes. Deux groupes fusionnent tant que la log-cote
moyenne entre eux est positive, donc K sort tout seul. Les autres cellules rejoignent ensuite le groupe auquel elles
ressemblent le plus.
"""

import numpy as np
import torch
from scipy import ndimage
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from .modele import log_cotes, transformer

APPUIS = 3000
BORNE = 8.0
CELLULES_MIN = 20


@torch.no_grad()
def plongements(reseau, raster, essais=8, graine=0):
    """`z` par cellule de l'objet, pour plusieurs symétries et permutations de couleur : liste de [Nc, D]."""
    perms = [(0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)]
    H, W = raster.masque.shape
    sorties = []
    for t in range(essais):
        k = (t * 3) % 8
        r = transformer(raster, k, perms[t % 6])
        with torch.autocast(r.x.device.type, dtype=torch.bfloat16, enabled=r.x.device.type == "cuda"):
            z = reseau([r])[0][0].float()
        if k & 4:
            z = z.transpose(-1, -2)
        if k & 2:
            z = z.flip(-2)
        if k & 1:
            z = z.flip(-1)
        sorties.append(z.reshape(z.shape[0], H * W)[:, raster.masque.flatten() > 0].T)
    return sorties


def _affinite(zs, i, j, biais):
    return sum(log_cotes(z[i], z[j], biais).clamp(-BORNE, BORNE) for z in zs) / len(zs)


@torch.no_grad()
def partitionner(zs, biais, masque, graine=0, seuil=0.0):
    """Étiquette de chaque cellule de l'objet, dans l'ordre du masque. Rend aussi la confiance par cellule."""
    n = len(zs[0])
    rng = np.random.default_rng(graine)
    appuis = np.sort(rng.permutation(n)[:APPUIS])
    ia = torch.as_tensor(appuis, device=zs[0].device)
    S = _affinite(zs, ia, ia, biais)
    S = (S + S.T) / 2
    d = (BORNE - S).double().cpu().numpy()
    np.fill_diagonal(d, 0)
    e = fcluster(linkage(squareform(d, checks=False), "average"), BORNE - seuil, "distance") - 1

    def moyennes(lignes, e):
        k = e.max() + 1
        u = torch.zeros(len(e), k, device=S.device)
        u[torch.arange(len(e)), torch.as_tensor(e, device=S.device)] = 1
        u = u / u.sum(0)
        blocs = [_affinite(zs, lignes[a:a + 8192], ia, biais) @ u for a in range(0, len(lignes), 8192)]
        return torch.cat(blocs)

    toutes = torch.arange(n, device=S.device)
    for _ in range(6):
        e = np.unique(e, return_inverse=True)[1]
        M = moyennes(toutes, e)
        carte = M.argmax(1).cpu().numpy()
        tailles = np.bincount(carte, minlength=e.max() + 1)
        # Fusion des groupes que leurs membres jugent identiques, puis retrait des miettes
        nouveau = carte[appuis]
        petits = np.flatnonzero(tailles < CELLULES_MIN)
        if len(petits) and len(petits) < len(tailles):
            M[:, torch.as_tensor(petits, device=M.device)] = -1e9
            nouveau = M.argmax(1).cpu().numpy()[appuis]
        if (nouveau == e).all():
            break
        e = nouveau
    e = np.unique(e, return_inverse=True)[1]
    M = moyennes(toutes, e)
    haut = M.topk(min(2, M.shape[1]), dim=1).values
    confiance = (haut[:, 0] - haut[:, 1]).cpu().numpy() if M.shape[1] > 1 else np.full(n, 2 * BORNE)
    carte = M.argmax(1).cpu().numpy()
    return nettoyer(carte, masque), confiance


def nettoyer(etiquettes, masque):
    """Rattache les îlots de moins de quelques cellules au matériau qui les entoure."""
    m = np.asarray(masque.cpu() if torch.is_tensor(masque) else masque) > 0
    carte = np.full(m.shape, -1)
    carte[m] = etiquettes
    for _ in range(2):
        ilots = np.zeros_like(m)
        for k in np.unique(etiquettes):
            comp, nb = ndimage.label(carte == k, np.ones((3, 3)))
            if nb:
                tailles = np.bincount(comp.ravel())
                tailles[0] = 10**9
                ilots |= tailles[comp] < 6
        if not ilots.any():
            break
        sources = m & ~ilots
        if not sources.any():
            break
        _, (i, j) = ndimage.distance_transform_edt(~sources, return_indices=True)
        carte = np.where(ilots, carte[i, j], carte)
    return np.unique(carte[m], return_inverse=True)[1]

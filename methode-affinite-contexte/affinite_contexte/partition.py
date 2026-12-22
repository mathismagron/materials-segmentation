"""De l'affinité à la partition : regroupement par corrélation dense, sans nombre de matériaux donné.

On groupe des cellules d'appui par liaison moyenne sur leurs log-cotes, à plusieurs seuils. Chaque partition obtenue
reçoit un score : l'accord avec toutes les paires, plus la log-probabilité que le réseau donne à son nombre de
groupes. La meilleure est gardée, puis les autres cellules rejoignent le groupe auquel elles ressemblent le plus.
"""

import numpy as np
import torch
from scipy import ndimage
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from .modele import CELLULES_MIN, K_MAX, log_cotes, reduire, transformer

APPUIS = 3000
BORNE = 8.0
SEUILS = (5.0, 4.0, 3.0, 2.0, 1.5, 1.0, 0.5, 0.0, -0.5, -1.0, -1.5, -2.0, -3.0, -4.0, -5.0, -6.0)
POIDS_PAIRES = 4.0  # valeur de départ, remplacée par celle que `entrainement.regler` mesure en simulation


@torch.no_grad()
def plongements(reseau, raster, essais=8, cote=None):
    """Plongements sous plusieurs symétries et permutations de couleur : liste de `z` [Nc, D], et loi de K.

    `cote` : plus grand côté accepté, en cellules. Au-delà, les cellules sont regroupées, un essai sur deux.
    """
    perms = [(0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)]
    H, W = raster.masque.shape
    sorties, comptes = [], []
    f = max(1, -(-max(H, W) // cote)) if cote else 1
    grossier = reduire(raster, f)
    for t in range(essais):
        k = (t * 3) % 8
        reduit = f > 1 and t % 2 == 0
        r = transformer(grossier if reduit else raster, k, perms[t % 6])
        with torch.autocast(r.x.device.type, dtype=torch.bfloat16, enabled=r.x.device.type == "cuda"):
            s = reseau([r])
        z = s[0][0].float()
        comptes.append(torch.log_softmax(s[4][0].float(), 0))
        if k & 4:
            z = z.transpose(-1, -2)
        if k & 2:
            z = z.flip(-2)
        if k & 1:
            z = z.flip(-1)
        if reduit:
            z = z.repeat_interleave(f, -2).repeat_interleave(f, -1)[:, :H, :W]
        sorties.append(z.reshape(z.shape[0], H * W)[:, raster.masque.flatten() > 0].T)
    return sorties, torch.stack(comptes).mean(0).cpu().numpy()


def _affinite(zs, i, j, biais):
    return sum(log_cotes(z[i], z[j], biais).clamp(-BORNE, BORNE) for z in zs) / len(zs)


def _appartenance(e, dev):
    u = torch.zeros(len(e), int(e.max()) + 1, device=dev)
    u[torch.arange(len(e), device=dev), torch.as_tensor(e, device=dev)] = 1
    return u


def _affiner(S, e, part):
    """Déplace chaque appui vers le groupe le plus proche en moyenne et dissout les miettes, jusqu'à stabilité."""
    for _ in range(8):
        e = np.unique(e, return_inverse=True)[1]
        u = _appartenance(e, S.device)
        M = S @ (u / u.sum(0))
        tailles = u.sum(0) * part
        if bool((tailles >= CELLULES_MIN).any()):
            M[:, tailles < CELLULES_MIN] = -1e9
        nouveau = M.argmax(1).cpu().numpy()
        if (nouveau == e).all():
            break
        e = nouveau
    return np.unique(e, return_inverse=True)[1]


def candidats(S, part):
    """Partitions distinctes des appuis, avec leur accord moyen aux paires."""
    d = (BORNE - S).double().cpu().numpy()
    np.fill_diagonal(d, 0)
    arbre = linkage(squareform(d, checks=False), "average")
    vus = {}
    for seuil in SEUILS:
        e = _affiner(S, fcluster(arbre, BORNE - seuil, "distance") - 1, part)
        if e.max() < 2 * K_MAX:
            u = _appartenance(e, S.device)
            vus[e.tobytes()] = (e, float(((S @ u) * u).sum() / S.numel()))
    un = np.zeros(len(S), dtype=np.int64)
    vus.setdefault(un.tobytes(), (un, float(S.mean())))
    return list(vus.values())


def choisir(liste, log_k, poids=POIDS_PAIRES):
    score = lambda c: poids * c[1] + log_k[min(int(c[0].max()), K_MAX - 1)]
    return max(liste, key=score)[0]


@torch.no_grad()
def preparer(zs, biais, graine=0):
    """Cellules d'appui et partitions candidates."""
    n = len(zs[0])
    ia = torch.as_tensor(np.sort(np.random.default_rng(graine).permutation(n)[:APPUIS]), device=zs[0].device)
    S = _affinite(zs, ia, ia, biais)
    return ia, candidats((S + S.T) / 2, n / len(ia))


@torch.no_grad()
def partitionner(zs, log_k, biais, masque, poids=POIDS_PAIRES, prepare=None):
    """Étiquette de chaque cellule de l'objet, dans l'ordre du masque. Rend aussi la confiance par cellule."""
    n = len(zs[0])
    ia, liste = prepare or preparer(zs, biais)
    e = choisir(liste, log_k, poids)
    u = _appartenance(e, ia.device)
    u = u / u.sum(0)
    toutes = torch.arange(n, device=ia.device)
    M = torch.cat([_affinite(zs, toutes[a:a + 8192], ia, biais) @ u for a in range(0, n, 8192)])
    haut = M.topk(min(2, M.shape[1]), dim=1).values
    confiance = (haut[:, 0] - haut[:, 1]).cpu().numpy() if M.shape[1] > 1 else np.full(n, 2 * BORNE)
    return nettoyer(M.argmax(1).cpu().numpy(), masque), confiance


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

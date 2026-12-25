"""E045 : les tuiles ne votent, au moment de réunir deux régions, que si la plus mince est trop fine pour la lecture entière."""

from scipy import ndimage
from scipy.spatial import cKDTree

from affinite_contexte.partition import SURDECOUPE, _arbre, optimiser
from labo.pyramide import *

BLOCS_FINS = 8  # deux jetons du transformeur : en dessous, une pièce n'est pas résolue par la lecture entière
U_REGIONS, U_LARGE, U_FINE = {"entier": 1, "tuiles": 1}, {"entier": 1, "gros": 1}, {"entier": 1, "gros": 1, "tuiles": 1}


def epaisseurs(regions, yx, masque):
    """Épaisseur moyenne de chaque région, en cellules : quatre fois la distance moyenne au bord. `yx` : place des appuis."""
    m = np.asarray(masque) > 0
    cel = np.argwhere(m)
    carte = np.full(m.shape, -1)
    carte[m] = regions[cKDTree(yx).query(cel)[1]]
    s = np.zeros(int(regions.max()) + 1)
    for k in range(len(s)):
        c = carte == k
        d = ndimage.distance_transform_edt(np.pad(c, 1))[1:-1, 1:-1]
        s[k] = 4 * (d[c].mean() - 0.5) if c.any() else 0
    return s


def moyennes_regions(S, u, n):
    return ((u.T @ S @ u) / n[:, None] / n[None]).numpy().astype(np.float64)


def fusionner(R, n, decalages):
    """Réunit les régions par log-cote moyenne, la plus haute d'abord. Groupe de chaque région à chaque décalage."""
    R, n, actifs, etapes = R.copy(), n.astype(np.float64).copy(), list(range(len(R))), []
    k = len(R)
    while len(actifs) > 1:
        x = R[np.ix_(actifs, actifs)].copy()
        np.fill_diagonal(x, -np.inf)
        i, j = sorted(divmod(int(x.argmax()), len(x)))
        a, b = actifs[i], actifs[j]
        etapes.append((R[a, b], a, b))
        ligne = (n[a] * R[a] + n[b] * R[b]) / (n[a] + n[b])
        R[a], R[:, a] = ligne, ligne
        n[a] += n[b]
        actifs.remove(b)
    s = []
    for d in decalages:
        g = np.arange(k)
        for cote, a, b in etapes:
            if cote + d <= 0:
                break
            g[g == b] = a
        s.append(np.unique(g, return_inverse=True)[1])
    return s


def par_epaisseur(niv, yx, masque, f, mini, decalages, u_fine=U_FINE, u_regions=U_REGIONS, u_large=U_LARGE):
    """Région de chaque appui, groupe de chaque région à chaque décalage, épaisseur de chaque région en blocs."""
    S1 = melanger(niv, u_regions)
    e = optimiser(S1, mini, SURDECOUPE, _arbre(S1.numpy()))
    u = torch.zeros(len(e), int(e.max()) + 1)
    u[torch.arange(len(e)), torch.as_tensor(e)] = 1
    n = u.sum(0)
    ep = epaisseurs(e, yx, masque) / f
    fine = np.minimum(ep[:, None], ep[None]) < BLOCS_FINS
    R = np.where(fine, moyennes_regions(melanger(niv, u_fine), u, n), moyennes_regions(melanger(niv, u_large), u, n))
    return e, fusionner(R, n.numpy(), decalages), ep

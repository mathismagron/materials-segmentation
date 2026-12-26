"""De l'affinité à la partition : regroupement par corrélation dense, sans nombre de matériaux donné.

On cherche la partition de cellules d'appui qui maximise la somme des log-cotes à l'intérieur des groupes. Départ par
liaison moyenne à plusieurs seuils, puis recherche locale : déplacements, scissions et fusions tant que la somme
augmente. K sort du calcul. Les autres cellules rejoignent ensuite le groupe auquel elles ressemblent le plus.
"""

import numpy as np
import torch
from scipy import ndimage
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from .descripteurs import N_CANAUX
from .modele import CELLULES_MIN, I_NORMALE, log_cotes, reduire, transformer

APPUIS = 3000
BORNE = 8.0
SEUILS = (4.0, 2.0, 1.0, 0.0, -1.0, -2.0, -4.0)
DECALAGE = 0.0  # ajouté aux log-cotes. Valeur de départ, remplacée par celle que `entrainement.regler` mesure


RASANT = 0.2  # cosinus en dessous duquel une vue est rasante, soit plus de 78 degrés
ARETE = 12.0  # degrés entre les normales lissées de deux cellules voisines, au-delà desquels une arête passe entre elles


def fiables(raster):
    """Cellules vues d'assez face, loin d'une arête et de la silhouette, d'après la seule géométrie.

    Ailleurs, une cellule mélange deux orientations : elle recevra une étiquette, mais ne peut pas fonder un matériau.
    """
    m = raster.masque > 0
    n = torch.nn.functional.normalize(raster.x[I_NORMALE:I_NORMALE + 3], dim=0)
    b = m & (raster.x[N_CANAUX - 9] > RASANT)
    for axe in (1, 2):
        for pas in (1, -1):
            v = torch.roll(m, pas, axe - 1)
            b &= v & ((n * torch.roll(n, pas, axe)).sum(0) > np.cos(np.radians(ARETE)))
    b = b[m].cpu().numpy()
    return b if b.mean() > 0.2 else np.ones(len(b), bool)


@torch.no_grad()
def plongements(reseau, raster, essais=8, debut=0, cote=None, tous=False, phases=False):
    """Plongements sous plusieurs symétries et permutations de couleur : liste de (`z` [Nc, D], biais).

    `debut` : numéro du premier essai, pour que deux réseaux ne voient pas les mêmes symétries.
    `cote` : plus grand côté accepté, en cellules. Au-delà, les cellules sont regroupées, un essai sur deux, ou à tous
    les essais avec `tous`. `phases` : les blocs changent de place à chaque essai. Deux cellules voisines ne partagent alors
    plus toujours le même bloc, et la moyenne des essais retrouve des bords plus fins (E031).
    """
    perms = [(0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)]
    H, W = raster.masque.shape
    sorties = []
    f = max(1, -(-max(H, W) // cote)) if cote else 1
    ordre = [(p % f, p // f) for p in np.random.default_rng(f).permutation(f * f)] if phases else [(0, 0)]
    for t in range(debut, debut + essais):
        k = (t * 3) % 8
        reduit = f > 1 and (tous or t % 2 == 0)
        dy, dx = ordre[t % len(ordre)]
        r = transformer(reduire(raster, f, dy, dx) if reduit else raster, k, perms[t % 6])
        with torch.autocast(r.x.device.type, dtype=torch.bfloat16, enabled=r.x.device.type == "cuda"):
            z = reseau([r])[0][0]
        z = z.float()
        if k & 4:
            z = z.transpose(-1, -2)
        if k & 2:
            z = z.flip(-2)
        if k & 1:
            z = z.flip(-1)
        if reduit:
            z = z.repeat_interleave(f, -2).repeat_interleave(f, -1)[:, dy:dy + H, dx:dx + W]
        sorties.append((z.reshape(z.shape[0], H * W)[:, raster.masque.flatten() > 0].T, reseau.biais.detach()))
    return sorties


def _affinite(zs, i, j):
    return sum(log_cotes(z[i], z[j], biais).clamp(-BORNE, BORNE) for z, biais in zs) / len(zs)


def _appartenance(e, dev):
    u = torch.zeros(len(e), int(e.max()) + 1, device=dev)
    u[torch.arange(len(e), device=dev), torch.as_tensor(e, device=dev)] = 1
    return u


def _arbre(S):
    d = BORNE * 2 - S.astype(np.float64)
    np.fill_diagonal(d, 0)
    return linkage(squareform(d, checks=False), "average")


def _coupes(S, seuils=SEUILS, arbre=None):
    """Partitions par liaison moyenne d'une matrice de log-cotes (numpy), une par seuil."""
    arbre = _arbre(S) if arbre is None else arbre
    return [fcluster(arbre, BORNE * 2 - s, "distance") - 1 for s in seuils]


def _somme(S, e):
    u = _appartenance(e, S.device)
    return float(((S @ u) * u).sum())


def _deplacer(S, e, mini):
    """Chaque appui va au groupe qui augmente le plus la somme. Les groupes trop petits sont dissous."""
    for _ in range(10):
        e = np.unique(e, return_inverse=True)[1]
        u = _appartenance(e, S.device)
        M = S @ u
        petits = u.sum(0) < mini
        if bool(petits.any()) and not bool(petits.all()):
            M[:, petits] = -1e9
        nouveau = M.argmax(1).cpu().numpy()
        if (nouveau == e).all():
            break
        e = nouveau
    return np.unique(e, return_inverse=True)[1]


def _fusionner(S, e):
    while e.max() > 0:
        u = _appartenance(e, S.device)
        entre = u.T @ S @ u
        entre.fill_diagonal_(-1e9)
        k = int(entre.argmax())
        if float(entre.flatten()[k]) <= 0:
            break
        i, j = divmod(k, entre.shape[0])
        e = np.unique(np.where(e == j, i, e), return_inverse=True)[1]
    return e


def _scinder(S, e, mini):
    """Coupe un groupe en morceaux d'au moins `mini` appuis quand cela augmente la somme."""
    e = e.copy()
    for k in range(int(e.max()) + 1):
        i = np.flatnonzero(e == k)
        if len(i) < 2 * mini:
            continue
        ti = torch.as_tensor(i, device=S.device)
        sous = S[ti][:, ti]
        essais = [_deplacer(sous, c, mini) for c in _coupes(sous.cpu().numpy(), (1.0, 0.0, -1.0, -2.0)) if 0 < c.max() < 200]
        if essais:
            notes = [_somme(sous, c) for c in essais]
            m = int(np.argmax(notes))
            if notes[m] > float(sous.sum()) + 1e-3 and essais[m].max() > 0:
                e[i] = np.where(essais[m] > 0, e.max() + essais[m], k)
    return e


def optimiser(S, mini, decalage=0.0, arbre=None):
    """Partition des appuis qui maximise la somme des log-cotes internes, par recherche locale.

    `arbre` : liaison moyenne de `S` déjà calculée. Ajouter un décalage ne change que la hauteur des coupes.
    """
    arbre = _arbre(S.cpu().numpy()) if arbre is None else arbre
    S = S + decalage if decalage else S
    departs = [_deplacer(S, c, mini) for c in _coupes(None, [s - decalage for s in SEUILS], arbre) if c.max() < 200]
    departs.append(np.zeros(len(S), np.int64))
    e = max(departs, key=lambda c: _somme(S, c))
    note = _somme(S, e)
    for _ in range(4):
        f = _fusionner(S, _deplacer(S, _scinder(S, e, mini), mini))
        n = _somme(S, f)
        if n <= note + 1e-3:
            break
        e, note = f, n
    return e


SURDECOUPE = -2.0


def en_deux_temps(S, mini, decalages, arbre=None):
    """Sur-découpe, puis réunit les régions dont la log-cote moyenne dépasse l'opposé du décalage.

    Rend la région de chaque appui, et le groupe de chaque région à chaque décalage. Une petite zone très sûre d'elle ne peut plus attirer des cellules une à une : seules des régions entières se comparent,
    et chacune compte par sa moyenne et non par sa somme (E029).
    """
    e = optimiser(S, mini, SURDECOUPE, arbre)
    u = _appartenance(e, S.device)
    n = u.sum(0)
    M = ((u.T @ S @ u) / n[:, None] / n[None]).cpu().numpy().astype(np.float64)
    n, groupes = n.cpu().numpy().astype(np.float64), np.arange(len(M))
    actifs, etapes = list(range(len(M))), []  # ordre des fusions : il ne dépend pas du décalage, seul l'arrêt en dépend
    while len(actifs) > 1:
        x = M[np.ix_(actifs, actifs)].copy()
        np.fill_diagonal(x, -np.inf)
        i, j = sorted(divmod(int(x.argmax()), len(x)))
        a, b = actifs[i], actifs[j]
        etapes.append((M[a, b], a, b))
        ligne = (n[a] * M[a] + n[b] * M[b]) / (n[a] + n[b])
        M[a], M[:, a] = ligne, ligne
        n[a] += n[b]
        actifs.remove(b)
    sorties = []
    for d in decalages:
        g = groupes.copy()
        for cote, a, b in etapes:
            if cote + d <= 0:
                break
            g[g == b] = a
        sorties.append(np.unique(g, return_inverse=True)[1])
    return e, sorties


def optimiser_petit(M, seuils=(4.0, 2.0, 1.0, 0.0, -1.0, -2.0)):
    """Même but qu'`optimiser`, pour quelques dizaines de morceaux : coupes de la liaison moyenne, puis déplacements et
    fusions. Environ 1 ms, assez rapide pour servir dans une perte."""
    M = np.asarray(M, np.float64)
    n = len(M)

    def ameliorer(e):
        for _ in range(6):
            u = np.eye(e.max() + 1)[e]
            f = (M @ u).argmax(1)
            f = np.unique(f, return_inverse=True)[1]
            u = np.eye(f.max() + 1)[f]
            entre = u.T @ M @ u
            np.fill_diagonal(entre, -1)
            i, j = divmod(int(entre.argmax()), len(entre))
            if entre[i, j] > 0:
                f = np.unique(np.where(f == j, i, f), return_inverse=True)[1]
            if len(f) == len(e) and (f == e).all():
                break
            e = f
        return e

    arbre = _arbre(M)
    candidats = [np.zeros(n, np.int64)] + [ameliorer(e) for e in _coupes(None, seuils, arbre)]
    return max(candidats, key=lambda e: float((M * (e[:, None] == e[None])).sum()))


def affinites(zs, graine=0, fiable=None):
    """Cellules d'appui tirées au hasard parmi les cellules fiables, et leurs log-cotes deux à deux."""
    libres = np.arange(len(zs[0][0])) if fiable is None else np.flatnonzero(fiable)
    ia = torch.as_tensor(np.sort(np.random.default_rng(graine).permutation(libres)[:APPUIS]), device=zs[0][0].device)
    S = _affinite(zs, ia, ia)
    return ia, (S + S.T) / 2


@torch.no_grad()
def rattacher(zs, ia, coupes, moyenne=False):
    """Groupe de chaque cellule pour plusieurs partitions des appuis, données avec leur décalage.

    Une cellule va là où elle augmente le plus la somme des log-cotes, décalage compris : le même critère que la partition.
    La ranger par moyenne défaisait une partie de la partition (E030). `moyenne` garde cet ancien calcul, pour refaire les
    versions publiées avant. Les affinités aux appuis ne se calculent qu'une fois.
    """
    u = [_appartenance(e, ia.device) for e, _ in coupes]
    ajout = torch.cat([d * x.sum(0) for (_, d), x in zip(coupes, u)])
    if moyenne:
        u, ajout = [x / x.sum(0) for x in u], 0.0
    tout, bornes = torch.cat(u, 1), np.cumsum([0] + [x.shape[1] for x in u])
    toutes = torch.arange(len(zs[0][0]), device=ia.device)
    M = torch.cat([_affinite(zs, t, ia) @ tout + ajout for t in toutes.split(8192)])
    return [M[:, a:b].argmax(1).cpu().numpy() for a, b in zip(bornes, bornes[1:])], M


def appuis_min(appuis, cellules):
    return max(3, round(CELLULES_MIN * appuis / cellules))


@torch.no_grad()
def partitionner(zs, masque, decalage=DECALAGE, prepare=None, fiable=None, deux_temps=False,
                moyenne=False):
    """Étiquette de chaque cellule de l'objet, dans l'ordre du masque. Rend aussi la confiance par cellule.

    `deux_temps` : voir `en_deux_temps`. `moyenne` : voir `rattacher`.
    """
    n = len(zs[0][0])
    ia, S = prepare or affinites(zs, fiable=fiable)
    mini = appuis_min(len(ia), n if fiable is None else fiable.sum())
    if deux_temps:
        regions, (groupe,) = en_deux_temps(S, mini, [decalage])
        (e,), M = rattacher(zs, ia, [(regions, SURDECOUPE)], moyenne)
        e = groupe[e]
    else:
        (e,), M = rattacher(zs, ia, [(optimiser(S + decalage, mini), decalage)], moyenne)
    haut = M.topk(min(2, M.shape[1]), dim=1).values
    confiance = (haut[:, 0] - haut[:, 1]).cpu().numpy() / (1 if moyenne else len(ia)) if M.shape[1] > 1 else np.full(n, 2 * BORNE)
    return nettoyer(e, masque), confiance


def absorber(etiquettes, masque):
    """Rattache les îlots de moins de quelques cellules au matériau qui les entoure. Les numéros ne changent pas."""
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
    return carte[m]


def nettoyer(etiquettes, masque):
    """`absorber`, puis numéros de 0 à K-1."""
    return np.unique(absorber(etiquettes, masque), return_inverse=True)[1]

"""E041 : lire un objet à plusieurs tailles que le réseau connaît, et moyenner les log-cotes par niveau.

Niveaux : `entier` (objet ramené à 176 cellules au plus, la lecture actuelle), `gros` (regroupé une fois de plus), `tuiles` (fenêtres de 176
cellules prises dans la grille pleine, recouvertes de moitié). Deux cellules jamais vues dans la même tuile n'ont pas ce niveau.
"""

from affinite_contexte.partition import _arbre
from labo.commun import *
from labo.relire import *

ESSAIS = {"entier": 8, "gros": 4, "tuiles": 2}
CELLULES_TUILE = 1500  # une tuile qui montre moins de cellules de l'objet est sautée : ses voisines la couvrent


def departs(long, cote=COTE):
    """Débuts de fenêtres recouvertes de moitié, la dernière collée au bord."""
    reste = max(long - cote, 0)
    n = -(-reste // (cote // 2))
    return sorted({round(i * reste / max(n, 1)) // 4 * 4 for i in range(n)} | {reste})


def tuiles(r, cote=COTE):
    """Masques de cellules [cellules], une fenêtre chacun. Vide si l'objet tient déjà dans une fenêtre."""
    m = r.masque > 0
    if max(m.shape) <= cote:
        return []
    y, x = torch.nonzero(m, as_tuple=True)
    s = []
    for y0 in departs(m.shape[0], cote):
        for x0 in departs(m.shape[1], cote):
            g = (y >= y0) & (y < y0 + cote) & (x >= x0) & (x < x0 + cote)
            if int(g.sum()) >= CELLULES_TUILE:
                s.append(g.cpu().numpy())
    return s


def lectures(res, r, jeu=0, niveaux=("entier", "gros", "tuiles"), essais=ESSAIS):
    """Une ligne par passage : (niveau, cellules lues ou None pour toutes, z [essais, cellules lues, D], biais). `jeu` change les essais."""
    f = max(1, -(-max(r.masque.shape) // COTE))
    s = []
    for n in niveaux:
        e = essais[n]
        if n == "entier":
            s.append((n, None, *lire(res, r, e, debut=jeu * 8)))
        elif n == "gros":
            s.append((n, None, *lire(res, r, e, debut=jeu * 8 + 3, cote=-(-max(r.masque.shape) // (f + 1)))))
        else:
            for k, g in enumerate(tuiles(r)):
                s.append((n, np.flatnonzero(g), *lire(res, restreindre(r, g), e, debut=jeu * 8 + k * e)))
    return s


def aux_appuis(ls, ia):
    """Les mêmes lectures, réduites aux cellules `ia` (triées) : (niveau, rangs dans `ia`, z, biais)."""
    s = []
    for n, c, z, b in ls:
        if c is None:
            s.append((n, np.arange(len(ia)), z[:, ia], b))
        else:
            p = np.searchsorted(c, ia).clip(max=len(c) - 1)
            v = np.flatnonzero(c[p] == ia)
            s.append((n, v, z[:, p[v]], b))
    return s


def par_niveau(la, n):
    """{niveau: (log-cotes moyennes [n, n], vu [n, n])} à partir de lectures aux appuis."""
    s = {}
    for niv, v, z, b in la:
        if niv not in s:
            s[niv] = (torch.zeros(n, n, device=z.device), torch.zeros(n, n, device=z.device))
        if len(v):
            i = torch.as_tensor(np.asarray(v, dtype=np.int64), device=z.device)
            s[niv][0][i[:, None], i] += cotes(z, b)
            s[niv][1][i[:, None], i] += 1
    return {k: (a / c.clamp_min(1), c > 0) for k, (a, c) in s.items()}


def melanger(niv, poids):
    """Moyenne pondérée des niveaux présents pour chaque paire."""
    num, den = 0, 0
    for k, w in poids.items():
        if k in niv and w:
            num, den = num + w * niv[k][0] * niv[k][1], den + w * niv[k][1]
    return num / den.clamp_min(1e-9) if torch.is_tensor(den) else num


def garder(chemin, la, ia, n):
    """Écrit les lectures aux appuis, pour rejouer mélanges et décisions sans le réseau."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"lectures": [(k, v.astype(np.int32), z.half().cpu(), b) for k, v, z, b in la], "appuis": np.asarray(ia), "cellules": n}, chemin)


def reprendre(chemin):
    d = torch.load(chemin, weights_only=False)
    return [(k, v, z.float(), b) for k, v, z, b in d["lectures"]], d["appuis"], d["cellules"]


def appuis(n, graine=0, nombre=3000):
    """Les mêmes cellules d'appui que `partition.affinites`."""
    return np.sort(np.random.default_rng(graine).permutation(np.arange(n))[:nombre])


def purete(S, vu, base, yx, f, mini):
    """Part des appuis voisins (à moins de deux blocs) qui sont dans la même région fine. Faible là où un bloc mélange deux pièces.

    `S`, `vu` : niveau des tuiles. `base` : log-cotes prises où deux appuis ne partagent aucune tuile. `f` : cellules par bloc de `entier`."""
    from scipy.spatial import cKDTree

    from affinite_contexte.partition import SURDECOUPE, optimiser

    X = torch.where(vu, S, base)
    X = (X + X.T) / 2
    e = optimiser(X, mini, SURDECOUPE, _arbre(X.numpy()))
    v = cKDTree(yx).query_ball_point(yx, 2 * f + 0.5)
    return np.array([np.mean(e[i] == e[k]) for k, i in enumerate(v)]), X


def choisir_echelle(niv, poids, yx, f, mini):
    """Log-cotes grossières entre cellules dont le bloc est pur, tuiles ailleurs (E042). `poids` : mélange des niveaux grossiers."""
    G = melanger(niv, poids)
    if "tuiles" not in niv or f == 1:
        return G
    h, X = purete(*niv["tuiles"], G, yx, f, mini)
    a = torch.as_tensor(h[:, None] * h[None], dtype=torch.float32)
    return a * G + (1 - a) * X


def reunir_petits(R, n, base, part=0.05):
    """Un groupe de moins de `part` de l'objet rejoint celui qui fait le plus baisser la variation d'information attendue, s'il y en a un (E065).

    La perte par paires laisse de petits groupes en trop (https://arxiv.org/abs/1505.03339). Un petit groupe très différent reste seul."""
    n, p = n.astype(float), 1 / (1 + np.exp(-R))
    np.fill_diagonal(p, np.maximum(np.diag(p), 0.5))
    F = lambda c: float((n[c] * (2 * np.log(p[np.ix_(c, c)] @ n[c]) - np.log(n[c].sum()))).sum())
    g = [list(np.flatnonzero(base == k)) for k in range(base.max() + 1)]
    while len(g) > 1:
        mieux = (1e-9, 0, 0)
        for i in range(len(g)):
            if n[g[i]].sum() < part * n.sum():
                for j in range(len(g)):
                    if j != i:
                        mieux = max(mieux, (F(g[i] + g[j]) - F(g[i]) - F(g[j]), i, j))
        if mieux[0] <= 1e-9:
            break
        _, i, j = mieux
        g[j] = g[j] + g[i]
        del g[i]
    e = np.zeros(len(n), int)
    for a, c in enumerate(g):
        e[c] = a
    return e


def deux_matrices(S_regions, S_fusion, mini, decalages, petits=False):
    """Comme `en_deux_temps`, mais la sur-découpe lit une matrice et la fusion des régions une autre (E044)."""
    from affinite_contexte.partition import SURDECOUPE, optimiser

    e = optimiser(S_regions, mini, SURDECOUPE, _arbre(S_regions.numpy()))
    u = torch.zeros(len(e), int(e.max()) + 1)
    u[torch.arange(len(e)), torch.as_tensor(e)] = 1
    n = u.sum(0)
    R = ((u.T @ S_fusion @ u) / n[:, None] / n[None]).numpy().astype(np.float64)
    n, actifs, etapes = n.numpy().astype(np.float64), list(range(len(R))), []
    R0, n0 = R.copy(), n.copy()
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
    sorties = []
    for d in decalages:
        g = np.arange(len(R))
        for cote, a, b in etapes:
            if cote + d <= 0:
                break
            g[g == b] = a
        sorties.append(np.unique(g, return_inverse=True)[1])
    if petits:
        return e, sorties, [reunir_petits(R0, n0, g) for g in sorties]
    return e, sorties

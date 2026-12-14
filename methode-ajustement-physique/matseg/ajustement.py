"""Ajustement physique par objet : lobes de reflet partagés, couleur diffuse de chaque point éliminée par le calcul.

Un matériau candidat est un couple (rugosité GGX, force du reflet). Pour un point et un candidat, le modèle est
linéaire en la couleur diffuse du point : la meilleure couleur se calcule directement, et le coût du candidat est le
résidu qui reste. La couleur ne peut donc pas peser sur le choix du matériau.

Le diffus d'Oren-Nayar s'écrit n·l × (A + B t) : il est linéaire en deux fonctions, n·l et n·l × t. Avec
`diffus_libre`, chaque point a un coefficient libre sur chacune, par canal. Sa rugosité de diffus est alors
éliminée comme sa couleur, sans grille.
"""

import numpy as np
from scipy.spatial import cKDTree

from matseg.diffus import oren_nayar
from matseg.mesures import normer

ALPHAS = np.geomspace(0.01, 0.8, 19)  # jusqu'aux reflets nets d'un vernis (E013), pas de 1,275
FORCES = np.geomspace(0.005, 1.0, 16)  # ponytail: échelle de la simulation, à rapporter à l'échelle des images sur le réel
# Avec les métaux, les mesures doivent être en réflectance absolue. Un diélectrique a un reflet gris de F0 0,02 à 0,1
# environ, un métal un reflet coloré de F0 0,5 à 1 (or, cuivre, acier, aluminium). Les bornes laissent une marge.
F0_DIELECTRIQUE_MAX = 0.25
FORCES_METAL = np.geomspace(0.25, 1.25, 12)


def angles(d, n):
    """n·l, n·v et n·h de chaque mesure pour une normale par point."""
    ni = n[d["i"]].astype(np.float32)
    v = d["v"].astype(np.float32)
    nl = np.einsum("nki,ni->nk", d["l"], ni)
    nv = np.clip((v * ni).sum(1), 1e-3, None)[:, None]
    nh = np.einsum("nki,ni->nk", normer(d["l"] + v[:, None]), ni)
    return nl, nv, nh


def ggx(nl, nv, nh, alpha):
    """Reflet GGX multiplié par n·l, sans Fresnel : D G / (4 n·v), masquage de Smith. Nul si la LED est derrière."""
    a2 = alpha * alpha
    D = a2 / (np.pi * (nh * nh * (a2 - 1) + 1) ** 2)
    c = np.clip(nl, 1e-3, None)
    g = (2 * c / (c + np.sqrt(a2 + (1 - a2) * c * c))) * (2 * nv / (nv + np.sqrt(a2 + (1 - a2) * nv * nv)))
    return np.where(nl > 0, D * g / (4 * nv), 0.0)


def diffus(nl, nv, lv, sigma):
    """Diffus d'albédo 1 multiplié par n·l, de Lambert (sigma = 0) à Oren-Nayar."""
    c = np.clip(nl, 0, None)
    return c * oren_nayar(c, nv, lv, sigma) / np.pi


def explique(b0, b1, d00, d01, d11):
    """Énergie expliquée par deux fonctions de base à coefficients positifs. Une seule compte si d11 est nul."""
    det = d00 * d11 - d01 * d01
    with np.errstate(divide="ignore", invalid="ignore"):
        x0, x1 = (d11 * b0 - d01 * b1) / det, (d00 * b1 - d01 * b0) / det
        seule = np.maximum(np.clip(b0, 0, None) ** 2 / d00, np.where(d11 > 0, np.clip(b1, 0, None) ** 2 / d11, 0.0))
        return np.where((det > 1e-9 * d00 * d11) & (x0 >= 0) & (x1 >= 0), b0 * x0 + b1 * x1, seule)


def couts(d, m, n, ok, sigma=0.0, diffus_libre=False, plancher=None, rasant=0.0, metaux=False):
    """Résidu de chaque point pour chaque candidat. Renvoie les coûts [points, candidats], les candidats et la couleur mate.

    Avec `plancher`, le résidu est relatif : chaque mesure pèse 1 / (valeur + plancher)², ce qui convient à un bruit
    proportionnel au signal et évite que les reflets les plus forts dominent le coût. `rasant` écarte les mesures
    dont n·l ou n·v est sous ce seuil : les modèles de diffus s'y contredisent, et aucun reflet du dôme n'y tombe.

    Avec `metaux`, `m` doit être en réflectance absolue. Les candidats diélectriques gardent un reflet gris d'au plus
    `F0_DIELECTRIQUE_MAX` et un diffus libre. S'y ajoutent des métaux : aucun diffus, une force de reflet par canal
    (Q14). Les coûts sont alors renvoyés dans un objet `Couts`. La 3e colonne des candidats vaut 1 pour un métal gris.
    """
    nl, nv, nh = angles(d, n)
    ok = ok & (nl > rasant) & (nv > rasant)
    point, n_points = np.broadcast_to(d["i"][:, None], ok.shape)[ok], len(n)
    poids = 1.0 if plancher is None else (1.0 / (np.maximum(m.mean(-1), 0) + plancher) ** 2)[ok]

    def somme(x):
        return np.bincount(point, x[ok].astype(np.float64) * poids, n_points)

    if diffus_libre:
        f0 = np.clip(nl, 0, None) / np.pi
        f1 = f0 * np.clip(d["lv"] - nl * nv, 0, None) / np.maximum(np.maximum(nl, nv), 1e-3)
    else:
        f0, f1 = diffus(nl, nv, d["lv"], sigma), np.zeros_like(nl)
    d00, d01, d11 = (x[:, None] for x in (np.maximum(somme(f0 * f0), 1e-30), somme(f0 * f1), somme(f1 * f1)))
    A = np.stack([somme(m[..., c] ** 2) for c in range(3)], 1)
    B0 = np.stack([somme(m[..., c] * f0) for c in range(3)], 1)
    B1 = np.stack([somme(m[..., c] * f1) for c in range(3)], 1)
    candidats, colonnes = [(np.nan, 0.0, 0)], [(A - explique(B0, B1, d00, d01, d11)).sum(1)]
    forces = FORCES[FORCES <= F0_DIELECTRIQUE_MAX] if metaux else FORCES
    metal = np.zeros((n_points, len(ALPHAS), len(FORCES_METAL), 3), np.float32) if metaux else None
    for a, alpha in enumerate(ALPHAS):
        g = ggx(nl, nv, nh, alpha)
        G, H0, H1 = somme(g * g)[:, None], somme(f0 * g)[:, None], somme(f1 * g)[:, None]
        C = np.stack([somme(m[..., c] * g) for c in range(3)], 1)
        for s in forces:
            reste = A - 2 * s * C + s * s * G - explique(B0 - s * H0, B1 - s * H1, d00, d01, d11)
            candidats.append((alpha, s, 0))
            colonnes.append(reste.sum(1))
        if metaux:
            for j, s in enumerate(FORCES_METAL):
                metal[:, a, j] = A - 2 * s * C + s * s * G
                candidats.append((alpha, s, 1))
                colonnes.append(metal[:, a, j].sum(1))
    cout = np.stack(colonnes, 1)
    if metaux:
        cout = Couts(cout, metal)
    return cout, np.array(candidats), np.clip(B0, 0, None) / d00


class Couts:
    """Coûts des candidats gris [points, candidats], et coûts des métaux par canal [points, rugosités, forces, 3].

    Un matériau est soit l'indice d'une colonne grise, soit un métal coloré (rugosité, force R, force V, force B).
    Le coût d'un métal coloré est la somme de ses trois canaux : il ne se tabule pas, il se calcule à la demande.
    """

    def __init__(self, gris, metal=None):
        self.gris, self.metal = gris, metal

    def __len__(self):
        return len(self.gris)

    def __getitem__(self, sel):
        return Couts(self.gris[sel], None if self.metal is None else self.metal[sel])

    def colonne(self, materiau):
        if isinstance(materiau, tuple):
            a, *j = materiau
            return sum(self.metal[:, a, j[c], c].astype(np.float64) for c in range(3))
        return self.gris[:, materiau]

    def matrice(self, choisis):
        return np.stack([self.colonne(c) for c in choisis], 1)

    def meilleur(self, sel, ref=None):
        """Le matériau qui sert le mieux les points `sel` : colonne grise ou métal coloré, forces choisies par canal.

        Avec `ref`, on minimise la somme des log(coût / ref) : chaque point pèse autant, quel que soit son résidu.
        Les forces d'un métal restent choisies par moindres carrés, canal par canal.
        """
        mesure = (lambda c, r: c.sum(0)) if ref is None else (lambda c, r: np.log(np.maximum(c, 1e-300) / r).sum(0))
        r = None if ref is None else ref[sel][:, None]
        totaux = mesure(self.gris[sel], r)
        gris = int(totaux.argmin())
        if self.metal is None:
            return gris
        par_canal = self.metal[sel].sum(0, dtype=np.float64)
        j = par_canal.argmin(1)
        metaux = [(a, *map(int, j[a])) for a in range(len(j))]
        total = np.array([mesure(self[sel].colonne(c)[:, None], r)[0] for c in metaux])
        a = int(total.argmin())
        return gris if totaux[gris] <= total[a] else metaux[a]


def decrire(materiau, candidats):
    """(rugosité, force R, force V, force B, métal) d'un matériau."""
    if isinstance(materiau, tuple):
        a, *j = materiau
        return (float(ALPHAS[a]), *(float(FORCES_METAL[x]) for x in j), 1)
    alpha, s, metal = candidats[materiau]
    return (float(alpha), float(s), float(s), float(s), int(metal))


def regrouper(cout, k_max, log=False):
    """Matériaux ajoutés un à un parmi les candidats, puis affinés par alternance.

    Chaque point va au candidat retenu le moins coûteux, chaque groupe reprend le candidat qui le sert le mieux.
    Avec `log`, le coût d'un point est log(résidu / son meilleur résidu gris) : chaque point pèse autant, et un
    matériau présent sur peu de points n'est plus noyé sous les points mal expliqués par tous les candidats (E013).
    Renvoie, pour k = 1 à k_max : les étiquettes, les candidats retenus et le coût total.
    """
    cout = cout if isinstance(cout, Couts) else Couts(cout)
    ref = np.maximum(cout.gris.min(1), 1e-300) if log else None
    f = (lambda c: c) if ref is None else (lambda c: np.log(np.maximum(c, 1e-300) / ref[:, None]))
    gris = f(cout.gris)
    choisis, etapes = [], []
    for _ in range(k_max):
        actuel = f(cout.matrice(choisis)).min(1) if choisis else np.full(len(cout), np.inf)
        choisis = choisis + [int(np.minimum(gris, actuel[:, None]).sum(0).argmin())]
        for _ in range(50):
            etiquettes = f(cout.matrice(choisis)).argmin(1)
            nouveaux = [cout.meilleur(etiquettes == j, ref) if (etiquettes == j).any() else c for j, c in enumerate(choisis)]
            if nouveaux == choisis:
                break
            choisis = nouveaux
        m = f(cout.matrice(choisis))
        etiquettes = m.argmin(1)
        etapes.append((etiquettes, list(choisis), float(m.min(1).sum())))
    return etapes


def supports(cout, etapes, facteur=1.5):
    """Pour chaque ajout d'un matériau, nombre de points dont le résidu baisse d'au moins `facteur`."""
    cout = cout if isinstance(cout, Couts) else Couts(cout)
    meilleurs = [cout.matrice(e[1]).min(1) for e in etapes]
    return [int((a > facteur * b).sum()) for a, b in zip(meilleurs[:-1], meilleurs[1:])]


def nombre_de_materiaux(etapes, gain_mini):
    """Plus petit k tel qu'un matériau de plus réduit le résidu de moins de `gain_mini` fois le résidu plancher."""
    totaux = np.array([e[2] for e in etapes])
    gains = (totaux[:-1] - totaux[1:]) / max(totaux[-1], 1e-30)
    trop_faibles = np.flatnonzero(gains < gain_mini)
    return int(trop_faibles[0]) + 1 if len(trop_faibles) else len(totaux)


def lisser(points, cout, choisis, voisins=20):
    """Étiquettes après mise en commun des coûts de chaque point avec ceux de ses plus proches voisins."""
    # ponytail: voisinage fixe sur le nuage de points, coupe de graphe sur le maillage si les frontières comptent
    proches = cKDTree(points).query(points, voisins)[1]
    m = cout.matrice(choisis) if isinstance(cout, Couts) else cout[:, choisis]
    return m[proches].sum(1).argmin(1)


def nombre_de_mesures(d, n, ok, rasant=0.0):
    """Mesures de chaque point qui entrent dans son coût (mêmes règles que `couts`)."""
    nl, nv, _ = angles(d, n)
    return np.bincount(d["i"], (ok & (nl > rasant) & (nv > rasant)).sum(1), len(n))


def vraisemblance(cout, n_mesures):
    """Coût en nats de chaque matériau pour chaque point, à partir des résidus.

    Le bruit de chaque point est inconnu : la log-vraisemblance profilée d'un modèle gaussien vaut −n/2 log(résidu).
    Un point dont les candidats laissent presque le même résidu, comme un point qui ne voit jamais de reflet, ne
    départage presque rien. Un point sans mesure ne départage rien.
    """
    mini = cout.min(1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        u = 0.5 * n_mesures[:, None] * np.log(cout / mini)
    return np.where(np.isfinite(u), u, 0.0)


def graphe_voisins(points, voisins, normales=None):
    """Graphe symétrique des plus proches voisins, poids 1.

    Avec `normales`, une arête entre deux points de normales opposées est retirée : ils sont proches dans l'espace
    mais sur deux faces d'une paroi mince, donc loin sur la surface (E015).
    """
    from scipy.sparse import coo_matrix

    j = cKDTree(points).query(points, voisins + 1)[1][:, 1:].ravel()
    i = np.repeat(np.arange(len(points)), voisins)
    if normales is not None:
        garde = (normales[i] * normales[j]).sum(1) > 0
        i, j = i[garde], j[garde]
    w = coo_matrix((np.ones(i.size), (i, j)), shape=(len(points),) * 2).tocsr()
    return ((w + w.T) > 0).astype(np.float64)


def _aretes(graphe, lam):
    """Une seule copie de chaque arête du graphe symétrique, avec son coût de séparation."""
    from scipy.sparse import triu

    haut = triu(graphe, k=1, format="coo")
    return haut.row, haut.col, lam * haut.data


def _energie(u, aretes, etiquettes):
    i, j, poids = aretes
    return float(u[np.arange(len(u)), etiquettes].sum() + poids[etiquettes[i] != etiquettes[j]].sum())


def energie(u, graphe, lam, etiquettes):
    """Énergie de Potts, avec une pénalité `lam * graphe[i, j]` par arête coupée."""
    return _energie(u, _aretes(graphe, lam), etiquettes)


def couper(u, graphe, lam, depart=None, echelle=100.0, tours=5):
    """Minimum de l'énergie de Potts par α-expansion (Boykov, Veksler et Zabih, 2001), coupes de graphe exactes.

    À chaque pas, tous les points peuvent passer d'un coup au matériau α. Une grande région qui penche faiblement vers
    le mauvais matériau change donc en bloc si ses bords la contredisent, ce que le champ moyen, qui avance point par
    point, ne fait pas. Le résultat est à un facteur 2 près du minimum global. Les coûts sont arrondis à
    1 / `echelle` nat, car le flot de scipy demande des capacités entières.
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow

    n, k = u.shape
    u = np.clip(u - u.min(1, keepdims=True), 0, 1e4)
    f = u.argmin(1) if depart is None else depart.copy()
    aretes = _aretes(graphe, lam)
    a, b, poids = aretes
    source, puits = n, n + 1
    meilleure = _energie(u, aretes, f)
    for _ in range(tours):
        progres = False
        for alpha in range(k):
            t0, t1 = u[np.arange(n), f].copy(), u[:, alpha].copy()
            A = poids * (f[a] != f[b])
            B, C = poids * (f[a] != alpha), poids * (alpha != f[b])
            np.add.at(t1, a, C - A)
            np.add.at(t1, b, -C)
            lien = B + C - A
            bas = np.minimum(t0, t1)
            t0, t1 = t0 - bas, t1 - bas
            lignes = np.concatenate([np.full(n, source), np.arange(n), a])
            colonnes = np.concatenate([np.arange(n), np.full(n, puits), b])
            capa = np.rint(np.concatenate([t1, t0, lien]) * echelle).astype(np.int64)
            garde = capa > 0
            g = coo_matrix((capa[garde].astype(np.int32), (lignes[garde], colonnes[garde])), shape=(n + 2, n + 2)).tocsr()
            g.sum_duplicates()
            flot = maximum_flow(g, source, puits).flow
            reste = (g - flot).tocsr()
            reste.data[reste.data < 0] = 0
            reste.eliminate_zeros()
            cote_source = np.zeros(n + 2, bool)
            cote_source[breadth_first_order(reste, source, return_predecessors=False)] = True
            essai = np.where(cote_source[:n], f, alpha)
            e = _energie(u, aretes, essai)
            if e < meilleure - 1e-9:
                f, meilleure, progres = essai, e, True
        if not progres:
            break
    return f


def ari(a, b):
    """Indice de Rand ajusté entre deux étiquetages."""
    if len(a) == 0:
        return None
    table = np.zeros((a.max() + 1, b.max() + 1))
    np.add.at(table, (a, b), 1)

    def paires(x):
        return (x * (x - 1) / 2).sum()

    ensemble, attendu = paires(table), paires(table.sum(1)) * paires(table.sum(0)) / paires(table.sum())
    maxi = (paires(table.sum(1)) + paires(table.sum(0))) / 2
    return float((ensemble - attendu) / (maxi - attendu)) if maxi != attendu else 1.0

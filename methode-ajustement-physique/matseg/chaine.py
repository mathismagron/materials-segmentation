"""La chaîne de segmentation complète, la même pour la simulation et pour le réel.

1. Rugosité du diffus de l'objet : celle qui laisse le plus petit résidu mat (E008).
2. Normale de chaque point : par le diffus s'il l'explique, sinon par le centre de son reflet (E012).
3. Coût de chaque matériau candidat pour chaque point, couleur diffuse éliminée (E010). Diélectriques et métaux.
4. Matériaux ajoutés un à un, nombre de matériaux par le gain minimal de résidu (E010).
5. Coupe de graphe sur tous les points, vus ou non : chaque point reçoit un matériau (E011).
6. Un matériau qui garde moins de `PART_MINI` des points après la coupe est retiré, et la coupe refaite (E014).
"""

import numpy as np

from matseg import ajustement as aj
from matseg.diffus import SIGMAS, affiner_normales, normales, prediction, residu

PLANCHER = 0.02
RASANT = 0.2
K_MAX = 6
MESURES_MINI = 30
GAIN_MINI = 0.05
VOISINS = 10
LAM = 3.0  # choisi sur une seule scène simulée (E011), au milieu du plateau de 1 à 30
PART_MINI = 0.01  # ponytail: seuil fixe, un vrai petit matériau (vis, étiquette) sous 1 % disparaît


def choisir_sigma(d, m):
    dd = {**d, "m": m}
    essais = {s: affiner_normales(dd, s) for s in SIGMAS[:4]}
    return min(essais, key=lambda s: float(np.nanmedian(residu(dd, prediction(dd, essais[s], s)))))


def couper_et_elaguer(u, graphe, lam, choisis):
    """Coupe de graphe, puis retrait des matériaux qui ne gardent presque aucun point, jusqu'à stabilité."""
    while True:
        etiquettes = aj.couper(u, graphe, lam)
        petits = np.bincount(etiquettes, minlength=u.shape[1]) < PART_MINI * len(u)
        if not petits.any() or petits.all():
            return etiquettes, choisis
        u, choisis = u[:, ~petits], [c for c, p in zip(choisis, petits) if not p]


def preparer(d, m, metaux=True):
    """La partie lente, étapes 1 à 3 : rugosité du diffus, normales, coût de chaque candidat pour chaque point vu."""
    ok = d["drapeaux"] == 0
    sigma = choisir_sigma(d, m)
    n, info = normales(d, m, sigma)
    cout, candidats, _ = aj.couts(d, m, n, ok, sigma, True, PLANCHER, RASANT, metaux=metaux)
    n_mesures = aj.nombre_de_mesures(d, n, ok, RASANT)
    return {"cout": cout, "candidats": candidats, "n_mesures": n_mesures, "sigma": sigma, "info_normales": info, "normales": n}


def segmenter(d, m, tous, vus, metaux=True, lams=(LAM,), k=None):
    """Étiquettes de tous les points `tous` (dont `vus` sont ceux de `d`, dans l'ordre), pour chaque `lam`."""
    return etiqueter(preparer(d, m, metaux), tous, vus, lams, k)


def etiqueter(prep, tous, vus, lams=(LAM,), k=None):
    """Étapes 4 à 6, à partir des coûts de `preparer` : matériaux, nombre, coupe de graphe, élagage."""
    cout, candidats, n_mesures, sigma = prep["cout"], prep["candidats"], prep["n_mesures"], prep["sigma"]
    info, n = prep["info_normales"], prep["normales"]
    assez = n_mesures >= MESURES_MINI
    etapes = aj.regrouper(cout[assez], K_MAX)
    k = k or aj.nombre_de_materiaux(etapes, GAIN_MINI)
    choisis = etapes[k - 1][1]
    matrice = cout.matrice(choisis) if isinstance(cout, aj.Couts) else cout[:, choisis]
    u = np.zeros((len(tous), k))
    u[vus] = aj.vraisemblance(matrice, n_mesures)
    graphe = aj.graphe_voisins(tous, VOISINS)
    totaux = np.array([e[2] for e in etapes])
    coupes = {lam: couper_et_elaguer(u, graphe, lam, choisis) for lam in lams}
    gardes = coupes.get(LAM, coupes[lams[0]])[1]
    return {
        "par_lam": {lam: c[0] for lam, c in coupes.items()},
        "brut": u.argmin(1),
        "k_avant_elagage": k,
        "k": len(gardes),
        "materiaux": [[round(x, 3) for x in aj.decrire(c, candidats)] for c in gardes],
        "gains": np.round((totaux[:-1] - totaux[1:]) / totaux[-1], 4).tolist(),
        "sigma": sigma,
        "normales": {c: round(v, 4) for c, v in info.items()},
        "normales_valeurs": n,
    }


def chemin_d_elagage(u, graphe, lam):
    """Retire les matériaux un à un, chaque fois celui dont le retrait coûte le moins d'énergie après une nouvelle coupe.

    Renvoie, de tous les matériaux à un seul : (matériaux gardés, étiquettes, énergie par point).
    """
    actifs = list(range(u.shape[1]))
    f = aj.couper(u, graphe, lam)
    chemin = [(list(actifs), f, aj.energie(u, graphe, lam, f) / len(u))]
    while len(actifs) > 1:
        essais = []
        for j in actifs:
            reste = [a for a in actifs if a != j]
            g = aj.couper(u[:, reste], graphe, lam) if len(reste) > 1 else np.zeros(len(u), int)
            essais.append((aj.energie(u[:, reste], graphe, lam, g) / len(u), reste, g))
        e, actifs, f = min(essais, key=lambda x: x[0])
        chemin.append((list(actifs), f, e))
    return chemin

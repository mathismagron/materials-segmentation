"""La chaîne de segmentation complète, la même pour la simulation et pour le réel.

1. Rugosité du diffus de l'objet : celle qui laisse le plus petit résidu mat (E008).
2. Normale de chaque point : par le diffus s'il l'explique, sinon par le centre de son reflet (E012).
3. Coût de chaque matériau candidat pour chaque point, couleur diffuse éliminée (E010). Diélectriques et métaux.
4. Matériaux ajoutés un à un, nombre de matériaux par le gain minimal de résidu (E010).
5. Coupe de graphe sur tous les points, vus ou non : chaque point reçoit un matériau (E011).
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


def choisir_sigma(d, m):
    dd = {**d, "m": m}
    essais = {s: affiner_normales(dd, s) for s in SIGMAS[:4]}
    return min(essais, key=lambda s: float(np.nanmedian(residu(dd, prediction(dd, essais[s], s)))))


def segmenter(d, m, tous, vus, metaux=True, lams=(LAM,), k=None):
    """Étiquettes de tous les points `tous` (dont `vus` sont ceux de `d`, dans l'ordre), pour chaque `lam`."""
    ok = d["drapeaux"] == 0
    sigma = choisir_sigma(d, m)
    n, info = normales(d, m, sigma)
    cout, candidats, _ = aj.couts(d, m, n, ok, sigma, True, PLANCHER, RASANT, metaux=metaux)
    n_mesures = aj.nombre_de_mesures(d, n, ok, RASANT)
    assez = n_mesures >= MESURES_MINI
    etapes = aj.regrouper(cout[assez], K_MAX)
    k = k or aj.nombre_de_materiaux(etapes, GAIN_MINI)
    choisis = etapes[k - 1][1]
    matrice = cout.matrice(choisis) if isinstance(cout, aj.Couts) else cout[:, choisis]
    u = np.zeros((len(tous), k))
    u[vus] = aj.vraisemblance(matrice, n_mesures)
    graphe = aj.graphe_voisins(tous, VOISINS)
    totaux = np.array([e[2] for e in etapes])
    return {
        "par_lam": {lam: aj.couper(u, graphe, lam) for lam in lams},
        "brut": u.argmin(1),
        "k": k,
        "materiaux": [[round(x, 3) for x in aj.decrire(c, candidats)] for c in choisis],
        "gains": np.round((totaux[:-1] - totaux[1:]) / totaux[-1], 4).tolist(),
        "sigma": sigma,
        "normales": {c: round(v, 4) for c, v in info.items()},
        "normales_valeurs": n,
    }

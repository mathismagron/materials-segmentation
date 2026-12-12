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


def chemin_d_elagage(u, graphe, lam, unite=1.0, par_point_pris=False, essais_coupes=2):
    """Retire les matériaux un à un, chaque fois celui dont le retrait coûte le moins après une nouvelle coupe.

    Le coût d'un retrait est la hausse d'énergie par point, divisée par `unite`. Avec `par_point_pris`, il est rapporté
    aux seuls points que le matériau étiquetait. Renvoie, de tous les matériaux à un seul : les matériaux gardés, les
    étiquettes, et le coût du retrait qui a mené là (0 au départ).
    """
    # ponytail: seuls les `essais_coupes` retraits les moins chers avant coupe sont recoupés, tous si un doute apparaît
    actifs = list(range(u.shape[1]))
    f = aj.couper(u, graphe, lam)
    e = aj.energie(u, graphe, lam, f)
    chemin = [(list(actifs), f, 0.0)]
    while len(actifs) > 1:
        essais = []
        for rang, j in enumerate(actifs):
            reste = [a for a in actifs if a != j]
            depart = np.where(f == rang, u[:, reste].argmin(1), f - (f > rang))
            part = max((f == rang).mean(), 1 / len(u)) if par_point_pris else 1.0
            essais.append([(aj.energie(u[:, reste], graphe, lam, depart) - e) / part, reste, depart, part])
        resultats = []
        for borne, reste, depart, part in sorted(essais, key=lambda x: x[0])[:essais_coupes]:
            g = aj.couper(u[:, reste], graphe, lam, depart) if len(reste) > 1 else depart
            e_reste = aj.energie(u[:, reste], graphe, lam, g)
            resultats.append(((e_reste - e) / len(u) / unite / part, reste, g, e_reste))
        cout, actifs, f, e = min(resultats, key=lambda x: x[0])
        chemin.append((list(actifs), f, float(cout)))
    return chemin


SEUIL_MATERIAU = 0.047  # règle A : milieu géométrique de la plage juste sur la scène de réglage (E016), sans unité
SEUIL_PAR_POINT_PRIS = 0.376  # règle B, même règle de réglage, coût rapporté aux seuls points du matériau


def etiqueter_par_energie(prep, tous, vus, lam=LAM, par_point_pris=False, seuil=None, normales_tous=None):
    """Étapes 5 et 6 révisées (E016) : une seule énergie décide du nombre de matériaux et des étiquettes.

    L'énergie est celle de la coupe de graphe : coût en nats de chaque point pour son matériau, plus `lam` par arête
    entre deux matériaux. On part des matériaux candidats de `calcul.preparer_robuste` et on retire le moins utile
    tant que son retrait coûte moins que le seuil. Le coût d'un retrait est rapporté à la moitié du nombre médian de
    mesures par point : c'est la baisse moyenne du log du résidu que le matériau apportait, sans unité, qui ne dépend
    ni du nombre de vues ni du nombre de LED. Règle A, par défaut : la moyenne porte sur tous les points. Règle B
    (`par_point_pris`) : sur les seuls points du matériau. Elle trouve un matériau qui couvre 3 % de la surface,
    mais elle perd le troisième matériau de `lego` et garde des matériaux en trop sur l'aluminium (E016).
    """
    seuil = (SEUIL_PAR_POINT_PRIS if par_point_pris else SEUIL_MATERIAU) if seuil is None else seuil
    C, nm = np.maximum(prep["cout_materiaux"], 1e-300), prep["n_mesures"]
    u = np.zeros((len(tous), C.shape[1]))
    u[vus] = 0.5 * nm[:, None] * np.log(C / C.min(1, keepdims=True))
    graphe = aj.graphe_voisins(tous, VOISINS, normales_tous)
    chemin = chemin_d_elagage(u, graphe, lam, 0.5 * np.median(nm), par_point_pris)
    retraits = [c[2] for c in chemin[1:]]
    trop_chers = [j for j, x in enumerate(retraits) if x >= seuil]
    gardes, etiquettes, _ = chemin[trop_chers[0] if trop_chers else len(chemin) - 1]
    return {
        "etiquettes": etiquettes,
        "k": len(gardes),
        "materiaux": [[round(float(x), 3) for x in prep["materiaux"][j]] for j in gardes],
        "retraits": np.round(retraits, 4).tolist(),
        "sigma": prep["sigma"],
        "normales": {c: round(v, 4) for c, v in prep["info_normales"].items()},
        "ecart_normale_median_deg": [round(float(np.median(prep["ecart_normale"][:, j])), 2) for j in gardes],
    }


def segmenter_revisee(d, m, tous, vus, metaux=True, device=None, normales_tous=None):
    """La chaîne révisée d'E016, de bout en bout, chaîne par défaut de la méthode depuis le 2026-12-12.

    `segmenter` reste la chaîne d'origine, pour rejouer E011 à E014.
    """
    from matseg import calcul

    return etiqueter_par_energie(calcul.preparer_robuste(d, m, metaux, device), tous, vus, normales_tous=normales_tous)

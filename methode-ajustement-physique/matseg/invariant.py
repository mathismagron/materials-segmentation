"""E033 : E027 et E031 avec un diffus retiré par construction sans laisser passer la couleur.

Défaut d'E031 (fiche E031) : un lobe très large, à amplitude libre par canal, absorbe l'écart entre le vrai diffus et
la forme retirée. Cet écart est proportionnel à l'albédo, donc la couleur entre dans la décision (`lego` coupé en 3).
Deux changements, rien d'autre :

1. plus de formes de diffus retirées par vue, chacune avec un coefficient libre par point, par vue et par canal
   (`lobes.formes_diffus` : rasant, rétrodiffusion, n·l). Un coefficient libre par canal ne peut rien laisser de la
   couleur dans ce qui reste
2. amplitude du lobe commune aux trois canaux (`lobes.GRIS`) : le reflet d'un diélectrique est gris, la couleur ne
   peut plus passer par le lobe

Coût connu, accepté : la couleur du reflet d'un métal (Q14, or contre acier) n'est plus vue. Elle devra revenir par
une hypothèse « métal » séparée, sans diffus, et non par une amplitude libre pour tous les points.
"""

from contextlib import contextmanager

import numpy as np

from matseg import lobes, placebo

FORMES = ("rasant", "retro", "nl")
# E034 : diffus de Lambert à normale libre par vue (E033 laissait passer l'effet coloré d'une normale fausse)
FORMES_E034 = ("lambert_libre", "rasant", "retro")


@contextmanager
def diffus_invariant(formes=FORMES):
    avant = lobes.FORMES_DIFFUS, lobes.GRIS
    lobes.FORMES_DIFFUS, lobes.GRIS = formes, True
    try:
        yield
    finally:
        lobes.FORMES_DIFFUS, lobes.GRIS = avant


def segmenter_lobes(d):
    with diffus_invariant():
        return lobes.segmenter(d)


def segmenter_regions(d):
    with diffus_invariant():
        return placebo.segmenter_regions(d)


def segmenter_lobes_e034(d):
    with diffus_invariant(FORMES_E034):
        return lobes.segmenter(d)


def segmenter_regions_e034(d):
    with diffus_invariant(FORMES_E034):
        return placebo.segmenter_regions(d)


# E035 : deux nuisances proportionnelles à l'albédo restaient (fiche E034), corrigées par des rapports, donc sans
# couleur :
# - l'erreur d'intensité de chaque LED (3 % simulés, 8 à 16 % mesurés sur les LED basses de `rock`) multiplie le diffus,
#   donc la couleur. On l'estime sur l'objet : pour chaque LED, la médiane du rapport entre la mesure et un diffus de
#   Lambert à normale libre ajusté dans la vue, loin du reflet
# - une ombre manquée assombrit une mesure d'une quantité proportionnelle à sa couleur. Une mesure sous `SOMBRE` fois ce
#   même diffus est écartée
LOIN_DEG = 20.0  # loin du reflet : angle entre la normale et la bissectrice au-dessus de 20°
SOMBRE = 0.3  # comme E016 et E015
TOURS_GAIN = 2


def lambert_par_vue(d, garder):
    """Diffus de Lambert à normale et albédo libres par point, par vue et par canal, ajusté sur `garder`."""
    l = d["l"].astype(np.float64)
    w = garder.astype(np.float64)
    M = np.einsum("rl,rli,rlj->rij", w, l, l) + 1e-9 * np.eye(3)
    b = np.einsum("rl,rli,rlc->ric", w, l, d["m"].astype(np.float64))
    coef = np.linalg.solve(M, b)  # (lignes, 3, canaux)
    return np.einsum("rli,ric->rlc", l, coef)


def nettoyer(d):
    """Gains des LED estimés sur l'objet, mesures trop sombres écartées. Ni l'un ni l'autre ne lit la couleur."""
    from matseg.mesures import OMBRE

    n = d["n"][d["point"]]
    v = d["v"]
    nl = np.einsum("rlk,rk->rl", d["l"], n)
    nv = (n * v).sum(1)[:, None]
    vh = np.sqrt(np.clip((1 + d["lv"]) / 2, 1e-6, 1))
    nh = (nl + nv) / (2 * vh)
    base = (d["drapeaux"] == 0) & (nl > lobes.NL_MINI) & (nv > lobes.NL_MINI)
    loin = base & (nh < np.cos(np.radians(LOIN_DEG)))
    loin &= loin.sum(1, keepdims=True) >= 8
    m = d["m"].astype(np.float64)
    gains = np.ones(d["l"].shape[1])
    for _ in range(TOURS_GAIN):
        pred = lambert_par_vue({**d, "m": m}, loin)
        rapport = m.sum(2) / np.maximum(pred.sum(2), 1e-9)
        utile = loin & (pred.sum(2) > 1e-6)
        g = np.array([np.median(rapport[utile[:, k], k]) if utile[:, k].sum() > 100 else 1.0 for k in range(len(gains))])
        g = g / np.median(g)
        gains *= g
        m = m / g[None, :, None]
    pred = lambert_par_vue({**d, "m": m}, loin)
    sombre = base & (nh < np.cos(np.radians(LOIN_DEG))) & (m.sum(2) < SOMBRE * pred.sum(2))
    drapeaux = d["drapeaux"].copy()
    drapeaux[sombre] |= OMBRE
    return {**d, "m": m.astype(np.float32), "drapeaux": drapeaux}, {"gains_led": np.round(gains, 3).tolist(),
                                                                     "mesures_sombres": int(sombre.sum())}


def segmenter_lobes_e035(d):
    d, info = nettoyer(d)
    with diffus_invariant(FORMES_E034):
        r = lobes.segmenter(d)
    return {**r, **info}


def segmenter_regions_e035(d):
    d, info = nettoyer(d)
    with diffus_invariant(FORMES_E034):
        r = placebo.segmenter_regions(d)
    return {**r, **info}

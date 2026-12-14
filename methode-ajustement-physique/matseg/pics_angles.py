"""E037. Compter les pics par fenêtre en tenant compte des angles réellement couverts.

On estime sur l'objet le profil d'une matière supposée unique. Une occasion compte d'autant plus
que sa classe angulaire donne souvent des pics. On obtient une exposition pour des comptes de
Poisson, sans interpréter le taux corrigé comme une probabilité.
"""

import numpy as np
from scipy.spatial import cKDTree

from matseg import descente, groupes, pics, profil

# Diagnostics d'E039 uniquement. La quatrième combinaison est E037, sans option.
ABLATIONS = {
    "e039_double_brut": dict(doublement=True, corriger=False),
    "e039_double_angles": dict(doublement=True, corriger=True),
    "e039_absolu_brut": dict(doublement=False, corriger=False),
}


def exposition(s, n):
    """Exposition par point vu et profil global. La somme des expositions conserve le nombre d'occasions."""
    proche = s["reflet"]
    cases = np.digitize(s["theta"][proche], profil.ANGLES[1:-1])
    total = np.bincount(cases, minlength=len(profil.ANGLES) - 1)
    positifs = np.bincount(cases[s["pic"][proche]], minlength=len(total))
    taux = positifs / np.maximum(total, 1)
    if not positifs.any():
        return np.zeros(n), taux
    poids = taux[cases] * (total.sum() / positifs.sum())
    return np.bincount(s["point"][proche], weights=poids, minlength=n), taux


def etiqueter(tous, f, taux):
    """Vraisemblance de Poisson par fenêtre, puis plus proche voisin pour les points sans avis."""
    avis = f["avis"]
    z = np.zeros(len(tous), int)
    if len(taux) < 2 or not avis.any():
        return z
    cout = f["R"][avis, None] * taux - f["K"][avis, None] * np.log(taux)
    z[avis] = cout.argmin(1)
    if not avis.all():
        voisin = cKDTree(tous[avis]).query(tous[~avis])[1]
        z[~avis] = z[avis][voisin]
    return np.unique(z, return_inverse=True)[1].ravel()


def segmenter(d, m, tous, vus, *, doublement=False, corriger=True):
    s = pics.mesurer(d, m, doublement=doublement)
    n = len(d["n0"])
    c = descente.compter(s, n)
    info = {}
    if corriger:
        c["R"], profil_objet = exposition(s, n)
        info["taux_par_angle"] = profil_objet.tolist()
    if c["R"].sum() < pics.MESURES_MINI:
        return np.zeros(len(tous), int), dict(info, fenetres_avec_avis=0)
    plancher = max(pics.TAUX_PLANCHER, float(c["Kt"].sum() / max(c["Rt"].sum(), 1)))
    f = descente.fenetres(tous, vus, c)
    # Un centre sans reflet peut avoir une fenêtre informative. Estimer les taux sur les fenêtres,
    # comme l'histogramme qui sélectionne les modes. Les fenêtres voisines se recouvrent.
    taux = groupes.modes(f, f["R"], f["K"], plancher)
    info.update(fenetres_avec_avis=int(f["avis"].sum()), taux_des_groupes=taux.tolist(), plancher=plancher)
    return etiqueter(tous, f, taux), info

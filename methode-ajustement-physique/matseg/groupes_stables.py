"""E064. Découper la surface selon les contrastes répétables des signatures."""
import numpy as np

from matseg.ajustement import couper
from matseg.contrastes import axe, centrer, champs, coupure, diffuser, transition
from matseg.prolongement import graphe_surface


def contraste(x, poids, indices, minimum):
    fiables = indices[poids[:, indices].min(0) >= .02]
    if len(fiables) < max(128, 2*minimum):
        return None
    complet, a, b = x[:, fiables]
    v = axe(a, b)
    sa, sb = centrer(a @ v), centrer(b @ v)
    corr = sa @ sb/max(np.linalg.norm(sa)*np.linalg.norm(sb), 1e-12)
    projection = complet @ v
    t, gain = coupure(projection, minimum/len(fiables))
    if corr < .70 or gain < .50 or projection.std() < .05:
        return None
    ecart = projection[projection > t].mean() - projection[projection <= t].mean()
    return v, t, ecart, dict(corr=float(corr), gain=gain, amplitude=float(projection.std()),
                             valides=len(fiables))


def diviser(x, poids, donnees, graphe=None):
    """Nombre de feuilles déterminé par les données. Un point appartient à une seule feuille."""
    n = x.shape[1]
    minimum = max(8, int(np.ceil(.03*n)))
    brut, ok = donnees[0]
    centre = brut[ok].mean(0) if ok.any() else np.zeros(brut.shape[1])
    z = np.zeros(n, int)
    journal = []
    pile = [np.arange(n)]
    while pile:
        ids = pile.pop()
        resultat = contraste(x, poids, ids, minimum)
        if resultat is None:
            continue
        v, t, ecart, info = resultat
        score = (x[0, ids] @ v - t)/ecart
        groupe = score > 0
        if graphe is not None:
            individuel = ((brut[ids]-centre) @ v - t)/ecart
            cout = np.clip(individuel, -1, 1)*ok[ids] + .25*np.clip(score, -1, 1)
            u = np.column_stack([cout, -cout])
            groupe = couper(u, graphe[ids][:, ids], .2).astype(bool)
        if min(groupe.sum(), (~groupe).sum()) < minimum:
            continue
        journal.append(dict(info, taille=len(ids), enfants=[int((~groupe).sum()), int(groupe.sum())]))
        z[ids[groupe]] = len(journal)
        pile.extend([ids[~groupe], ids[groupe]])
    return z, journal


def variantes(r):
    p, n = r["points"], r["normales"]
    g = transition(p, n)
    graphe = graphe_surface(p, n, 12, "opposition")
    for mode in ("brut", "corrige"):
        d = champs(r, mode)
        for tours in (4, 12, 36):
            x, poids = diffuser(g, d, tours)
            for fin in (False, True):
                cle = f"{mode}_{tours}" + ("_coupe" if fin else "")
                yield cle, diviser(x, poids, d, graphe if fin else None)

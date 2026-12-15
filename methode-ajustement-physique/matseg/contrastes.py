"""S28. Contrastes de signatures mesurés sur deux sous-ensembles de poses."""
import numpy as np
from scipy.sparse import diags

from matseg.ajustement import ari
from matseg.partition_ouverte import appuis
from matseg.prolongement import graphe_surface


def transition(p, n):
    if len(p) < 2:
        return diags(np.ones(len(p)))
    g = graphe_surface(p, n, 12, "opposition")
    return diags(1/np.maximum(np.asarray(g.sum(1)).ravel(), 1e-12)) @ g


def centrer(x):
    return x - x.mean(0)


def champs(r, mode):
    """Valeurs centrées sur les seuls points admissibles. Pas de vote des points sans mesure."""
    if mode == "normales":
        return [(r["normales"].astype(float), np.ones(len(r["points"]), bool))]*3
    donnees = []
    for i, (z, nb) in enumerate(zip(r["signatures"], r["comptes"])):
        vu, expose, _ = appuis(nb)
        masque = expose
        h = np.column_stack([np.log1p(nb), nb > 0]).astype(float)
        if mode == "comptes":
            x, masque = h, vu
        elif mode == "dispersion":
            texture = r["variation"][i]
            x, masque = texture[:, :1], texture[:, 1] >= 2
        elif mode in ("brut", "corrige"):
            x = z.astype(float)
            if mode == "corrige" and masque.any():
                a = centrer(h[masque])
                b = np.linalg.solve(a.T @ a + np.eye(a.shape[1]), a.T @ centrer(x[masque]))
                x = x - h @ b
        else:
            raise ValueError(mode)
        donnees.append((x, masque))
    return donnees


def diffuser(g, donnees, tours):
    resultats, poids = [], []
    for x, masque in donnees:
        y = np.zeros((len(x), x.shape[1]+1))
        if masque.any():
            y[masque, :-1] = centrer(x[masque])
            y[masque, -1] = 1.
        for _ in range(tours):
            y = g @ y
        w = y[:, -1]
        resultats.append(y[:, :-1]/np.maximum(w[:, None], 1e-8))
        poids.append(w)
    return np.stack(resultats), np.stack(poids)


def coupure(s, minimum=.03):
    """Seuil minimisant la somme des variances intra-groupes pondérées."""
    x = np.sort(s.astype(float))
    m = max(1, int(np.ceil(minimum*len(x))))
    i = np.arange(m, len(x)-m+1)
    i = i[x[i-1] < x[i]]
    if not len(i):
        return np.inf, 0.
    t = x-x.mean()
    gain = np.cumsum(t)[i-1]**2 * len(t)/(i*(len(t)-i))
    j = gain.argmax()
    k = i[j]
    return (x[k-1]+x[k])/2, float(gain[j]/(t @ t))


def axe(a, b):
    ab = centrer(a).T @ centrer(b)
    return np.linalg.eigh(ab+ab.T)[1][:, -1]


def analyser(x, poids):
    ok = (poids.min(0) >= .02)
    if ok.sum() < 30:
        return np.zeros(len(ok), int), dict(valides=int(ok.sum()))
    complet, a, b = x[:, ok]
    v = axe(a, b)
    t, gain = coupure(complet @ v)
    divisions = []
    for u in (a, b):
        s = u @ axe(u, u)
        divisions.append((s > coupure(s)[0]).astype(int))
    sa, sb = centrer(a @ v), centrer(b @ v)
    corr = sa @ sb / max(np.linalg.norm(sa)*np.linalg.norm(sb), 1e-12)
    z = (x[0] @ v > t).astype(int)
    return z, dict(valides=int(ok.sum()), partage=float(z.mean()), gain=gain, correlation=float(corr),
                   accord=ari(*divisions), amplitude=float(np.std(complet @ v)))

"""Choisir les photos par ce qu'elles montrent, d'après la seule géométrie : maillage, caméras, LED. Aucune image n'est lue, sauf le masque de la référence.

Le dôme est fixé à la caméra : un point ne montre son reflet que sur les photos qui le regardent presque de face. `choisir_vues` prend les poses les plus
éloignées entre elles, sans regarder si elles montrent un reflet (E055)."""

import numpy as np

from affinite_contexte.extraction import _eclaires, _leds_monde


def exposition(s, ref, n=700):
    """Plus petit angle au miroir [poses, points] que montre chaque pose, pour des points vus par la référence. 90 : pas vu, ou à l'ombre."""
    y, x = np.nonzero(s.masque(ref))
    i = np.random.default_rng(0).choice(len(y), min(n, len(y)), False)
    d = np.stack([(x[i] - s.cx) / s.f, (y[i] - s.cy) / s.f, np.ones(len(i))], 1) @ s.R[ref].T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    f, t = s.rayons.premier(np.broadcast_to(s.C[ref], d.shape), d)
    k = f >= 0
    P, N = s.C[ref] + d[k] * t[k, None], s.rayons.normales(f[k])
    N[(N * d[k]).sum(1) > 0] *= -1
    H = np.full((len(s.R), len(P)), 90.0)
    for v in s.poses:
        w = s.C[v] - P
        r = np.linalg.norm(w, axis=1)
        w /= r[:, None]
        j = np.flatnonzero((w * N).sum(1) > 0.05)
        j = j[~s.rayons.occulte(P[j] + 0.05 * N[j], w[j], r[j] - 0.5)]
        if len(j):
            ok = _eclaires(s, v, P[j], N[j])
            L = _leds_monde(s, v)[0][None] - P[j][:, None]
            h = L / np.linalg.norm(L, axis=2, keepdims=True) + w[j][:, None]
            h /= np.linalg.norm(h, axis=2, keepdims=True)
            H[v, j] = np.where(ok, np.degrees(np.arccos(np.clip((h * N[j][:, None]).sum(2), -1, 1))), 90).min(1)
    return H


def choisir_par_reflet(s, ref, n=8):
    """La référence, puis à chaque fois la photo qui montre le plus de surface nouvelle à moins de 7 degrés du miroir (et, pour 0,3, à moins de 13)."""
    H = exposition(s, ref)
    q, m = [ref], H[ref].copy()
    while len(q) < min(n, len(s.poses)):
        g = [-1.0 if v in q or v not in s.poses else (np.minimum(m, H[v]) < 7).mean() + 0.3 * (np.minimum(m, H[v]) < 13).mean() for v in range(len(H))]
        q.append(int(np.argmax(g)))
        m = np.minimum(m, H[q[-1]])
    return q


def au_hasard(s, ref, n=8, graine=1):
    """La référence et des photos tirées au hasard entre 12 et 62 degrés d'elle, la même zone que `choisir_vues`."""
    d = s.C - s.centre
    d = d / np.linalg.norm(d, axis=1, keepdims=True)
    a = np.degrees(np.arccos(np.clip(d @ d[ref], -1, 1)))
    c = [k for k in s.poses if k != ref and 12 <= a[k] <= 62]
    c = c if len(c) >= n - 1 else [k for k in s.poses if k != ref]
    return [ref] + [int(k) for k in np.random.default_rng([graine, ref]).permutation(c)[: n - 1]]

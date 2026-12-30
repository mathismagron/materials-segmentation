"""E179 : des mesures lues au pixel dans les fenêtres de `labo.fenetres`. Chacune rend [n fenêtres, D], sans apprentissage et sans vérité.

Témoins, qui ne doivent pas suffire : `geometrie` (inclinaison, distance, lampes), `clarte` (couleur moyenne).
Candidates : `residu` (E178), `sens` (E180).
"""

from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np

FILS = 10


def par_fenetre(f, banc, fils=FILS, bloc=400):
    """`f(I [L, 3, C, C], ok [L, C, C], pur [C, C], l [L, 3], v [3], J [2, 2]) -> vecteur`, sur toutes les fenêtres."""
    T = [(f, banc.I[a:a + bloc], banc.valides(slice(a, a + bloc)), banc.pur[a:a + bloc], banc.l[a:a + bloc], banc.v[a:a + bloc], banc.J[a:a + bloc]) for a in range(0, len(banc), bloc)]
    with ProcessPoolExecutor(fils) as ex:
        return np.concatenate(list(ex.map(_bloc, T)))


def _bloc(t):
    f, I, *reste = t
    return np.stack([f(i.astype(np.float32), *(x[k] for x in reste)) for k, i in enumerate(I)])


def geometrie(b):
    lv = np.einsum("nli,ni->nl", b.l, b.v)
    return np.c_[b.v[:, 2], np.log(np.abs(np.linalg.det(b.J))), b.l[..., 2].mean(1), lv.mean(1), b.valides().mean((1, 2, 3))]


def clarte(b):
    M = (b.pur[:, None, None] * b.I.astype(np.float32)).sum((1, 3, 4)) / b.pur.sum((1, 2))[:, None] / b.l[..., 2].clip(0.05).sum(1)[:, None]
    return np.log(M.clip(1e-4))


def normaliser(I, ok, pur, l, part=0.9):
    """(X [L', C, C] luminance divisée par la moyenne du pixel, pixels gardés, lampes gardées, clarté du pixel), ou rien. Seules restent les lampes qui éclairent presque toute la fenêtre, puis les pixels éclairés par toutes."""
    lampes = np.flatnonzero((ok & pur).sum((1, 2)) >= part * max(pur.sum(), 1))
    if len(lampes) < 10:
        return None
    px = pur & ok[lampes].all(0)
    if px.sum() < 80:
        return None
    Y = I[lampes].mean(1)
    m = np.where(px, Y.mean(0), 1).clip(1e-4)
    return Y / m * px, px, lampes, m


def _decaler(X, px, dy, dx):
    """Produit moyen d'une carte par elle-même décalée, sur les pixels gardés des deux côtés, lampe par lampe."""
    H, W = px.shape
    a, b = (slice(0, H - dy), slice(max(0, -dx), W - max(0, dx))), (slice(dy, H), slice(max(0, dx), W + min(0, dx)))
    q = px[a] & px[b]
    return (X[:, a[0], a[1]] * X[:, b[0], b[1]] * q).sum((1, 2)) / max(q.sum(), 1)


def diffus(X, px, l):
    """Ce qu'un mat de n'importe quelle pente explique : par pixel, moindres carrés sur les directions connues des lampes (trois inconnues). Rend (résidu, composantes [3, C, C])."""
    A = np.linalg.pinv(l)
    B = np.einsum("il,lyx->iyx", A, X)
    return (X - np.einsum("li,iyx->lyx", l, B)) * px, B


def _residu(I, ok, pur, l, v, J):
    z = normaliser(I, ok, pur, l)
    if z is None:
        return np.full(12, np.nan)
    X, px, lampes, _ = z
    l = l[lampes]
    R, B = diffus(X, px, l)
    moyen = R.sum((1, 2)) / px.sum()  # la part commune à toute la fenêtre : un reflet large
    R = (R - moyen[:, None, None]) * px
    c = lambda d: 0.5 * (_decaler(R, px, 0, d) + _decaler(R, px, d, 0))
    c0, c1, c2, c4 = (R**2).sum((1, 2)) / px.sum(), c(1), c(2), c(4)  # le bruit de lecture n'est pas corrélé d'un pixel à l'autre : c1 et c2 n'en ont pas
    s = lambda x: np.log(np.maximum(x.mean(), 1e-7))
    lisse = sum(np.roll(R, (a, b), (1, 2)) for a in (0, 1) for b in (0, 1)) / 4
    q = lisse[:, px]
    var = q.var() + 1e-9
    h = l + v
    h /= np.linalg.norm(h, axis=1, keepdims=True)
    proche = l @ l.T  # deux lampes voisines montrent-elles le même motif ? un reflet se déplace, un relief mal ajusté reste
    C = q @ q.T / q.shape[1] / var
    pres, loin = (proche > np.cos(np.radians(25))) & ~np.eye(len(l), dtype=bool), proche < np.cos(np.radians(50))
    pente = np.polyfit(h[:, 2], np.log(q.var(1) + 1e-9), 1)[0] if np.ptp(h[:, 2]) > 0.02 else 0
    return np.array([s(c0), s(c1), s(c2), c1.mean() / (c0.mean() + 1e-9), c4.mean() / (c1.mean() + 1e-7), (q**3).mean() / var**1.5, np.log((q**4).mean() / var**2),
                     C[pres].mean() if pres.any() else 0, C[loin].mean() if loin.any() else 0, pente, np.log(moyen.std() + 1e-4), np.quantile(q, 0.99) / var**0.5])


def residu(b):
    """E178 : ce qui reste quand on retire, à chaque pixel, tout ce qu'un mat peut faire. Force, taille et forme des motifs restants, et la façon dont ils changent d'une lampe à l'autre."""
    return par_fenetre(_residu, b)


def _sens(I, ok, pur, l, v, J):
    z = normaliser(I, ok, pur, l)
    if z is None:
        return np.full(9, np.nan)
    X, px, lampes, _ = z
    l = l[lampes]
    # 1. relief fin éclairé de côté : des fils parallèles ne font d'ombre que si la lampe les croise
    fin = X - sum(np.roll(X, (a, b), (1, 2)) for a in (-2, 0, 2) for b in (-2, 0, 2)) / 9
    bord = px & np.roll(px, 2, 0) & np.roll(px, -2, 0) & np.roll(px, 2, 1) & np.roll(px, -2, 1)
    if bord.sum() < 60:
        return np.full(9, np.nan)
    E = _decaler(fin, bord, 0, 1) + _decaler(fin, bord, 1, 0)  # sans le bruit
    t = np.hypot(l[:, 0], l[:, 1])
    phi = np.arctan2(l[:, 1], l[:, 0])
    A = np.c_[np.ones(len(l)), t**2, t**2 * np.cos(2 * phi), t**2 * np.sin(2 * phi)]
    w = np.linalg.lstsq(A, E, rcond=None)[0]
    force = np.hypot(w[2], w[3])
    axe = 0.5 * np.arctan2(w[3], w[2])  # azimut de lampe qui fait le plus de relief : en travers des fils
    # 2. reflet moyen de la fenêtre selon l'azimut du demi-vecteur, pris par rapport aux fils
    m = X.sum((1, 2)) / px.sum() / l[:, 2].clip(0.1)
    h = l + v
    h /= np.linalg.norm(h, axis=1, keepdims=True)
    psi, r = np.arctan2(h[:, 1], h[:, 0]) - axe, 1 - h[:, 2]
    B = np.c_[np.ones(len(l)), r, r**2, r * np.cos(2 * psi), r * np.sin(2 * psi), 1 - l[:, 2]]
    q, *_ = np.linalg.lstsq(B, m / m.mean(), rcond=None)
    e = m / m.mean() - B @ q
    # 3. éclat rasant d'un poil ou d'un duvet : la réponse monte quand la lampe s'incline
    return np.array([np.log(max(E.mean(), 1e-7)), force / (abs(w[1]) + abs(w[0]) + 1e-7), np.log(force + 1e-7), q[1], q[2], q[3], abs(q[4]), q[5], np.log(e.std() + 1e-4)])


def sens(b):
    """E180 : le sens du reflet et des ombres selon les fils ou les poils."""
    return par_fenetre(_sens, b)


def tout(b):
    return np.c_[residu(b), sens(b)]


def apprise(b, tetes=None, dev=None):
    """E182 : la description d'une fenêtre par les têtes de `labo.reflets` (variable `REFLETS`, séparées par des virgules). NaN quand la tête ne donne presque aucun poids à la fenêtre."""
    import os

    from labo import reflets

    dev = dev or os.environ.get("REFLETS_DEV", "cpu")
    T = [reflets.charger(x, dev) for x in (tetes or os.environ["REFLETS"].split(","))]
    z, w = zip(*(reflets.decrire_fenetres(T, b.I[a:a + 400].astype(np.float32).mean(2), b.valides(slice(a, a + 400)), b.pur[a:a + 400], b.l[a:a + 400], b.v[a:a + 400], b.J[a:a + 400]) for a in range(0, len(b), 400)))
    z, w = np.concatenate(z), np.concatenate(w).mean(1)
    return np.where(w[:, None] > 0.02, z.reshape(len(z), -1), np.nan)

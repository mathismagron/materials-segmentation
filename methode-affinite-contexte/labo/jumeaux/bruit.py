"""Le bruit du capteur, lu sur les photos elles-mêmes : python -m labo.jumeaux.bruit <jeu> <objet> <tier> --poses 0,43

Deux pixels voisins se suivent d'une lampe à l'autre à un facteur près. Ce qui ne suit pas est du bruit (ou un petit reflet : on prend l'écart médian). Variance = a + b I, par couleur, en valeurs de capteur."""

import argparse
from concurrent.futures import ThreadPoolExecutor  # noqa: F401

import numpy as np

from affinite_contexte.lecture import charger_scene


def lire_bruit(s, k, pas=1):
    m = s.masque(k)
    y, x = np.nonzero(m)
    c = (int(y.min()), int(y.max()) + 1, int(x.min()), int(x.max()) + 1)
    im, brut = s.pile(k, c)
    m = m[c[0]:c[1], c[2]:c[3]]
    bon = m[:, :-2 * pas] & m[:, 2 * pas:] & m[:, pas:-pas]
    a, b, d = im[:, :, :-2 * pas], im[:, :, pas:-pas], im[:, :, 2 * pas:]
    a, b, d = (q[:, bon] for q in (a, b, d))  # [L, n, 3]
    v = (a + d) / 2
    f = (b * v).sum(0) / (v * v).sum(0).clip(1e-12)
    r = b - f * v  # bruit de b, plus f fois celui de la moyenne de deux : variance 1 + f² / 2
    r = r / np.sqrt(1 + f * f / 2)
    return b, r


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("jeu"), p.add_argument("objet"), p.add_argument("tier"), p.add_argument("--poses", default="0,43")
    a = p.parse_args()
    s = charger_scene(a.jeu, a.objet, a.tier)
    for c in range(3):
        I, R = zip(*((b[..., c].ravel(), r[..., c].ravel()) for b, r in (lire_bruit(s, int(k)) for k in a.poses.split(","))))
        I, R = np.concatenate(I), np.concatenate(R)
        q = np.quantile(I, np.linspace(0.02, 0.98, 13))
        M = []
        for u, v in zip(q, q[1:]):
            k = (I >= u) & (I < v)
            M.append((np.median(I[k]), (1.4826 * np.median(np.abs(R[k]))) ** 2))
        M = np.array(M)
        w = 1 / M[:, 1]
        A = np.stack([np.ones(len(M)), M[:, 0]], 1) * w[:, None]
        z = np.linalg.lstsq(A, M[:, 1] * w, rcond=None)[0]
        print("RVB"[c], f"a {z[0]:.2e} b {z[1]:.2e} |", " ".join(f"{i:.1e}:{v ** .5:.1e}" for i, v in M))

"""Ce qui rend deux trames semblables à l'image (E265) : une signature par tuile de la banque, à la finesse des vraies photos.

    python -m labo.sim2.signatures <sortie.json> [--coeurs 4]

Signature, lue à 0,27 mm par pixel sur une fenêtre de 35 mm : où est l'énergie du relief entre 0,7 et 20 mm, si elle a un sens préféré (rayures) ou deux (toile), la part qui revient à période fixe, et la force du motif de couleur
et de brillance. La force du relief n'y est pas : `mesuree_loi` la règle à part. `voisines(ref, n)` rend les tuiles de même substance les plus proches.
"""

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

PIXEL, COTE = 0.27, 128
TABLE = Path(__file__).with_name("signatures_tuiles.json")
BANDES = np.geomspace(1 / 20, 1 / 0.7, 8)  # cycles par mm


def fenetre(x, cote, q=3):
    """Le canal `x` [n, n] d'une tuile répétée, moyenné par pixel de 0,27 mm."""
    n = x.shape[0]
    i = np.floor((np.arange(COTE * q) + 0.5) * PIXEL / q / cote * n).astype(int) % n
    return x[np.ix_(i, i)].reshape(COTE, q, COTE, q).mean((1, 3))


def signature(t):
    from labo.sim2.tuile import pentes

    s = {}
    w = np.hanning(COTE)[:, None] * np.hanning(COTE)
    k = np.fft.fftfreq(COTE, PIXEL)
    r, a = np.hypot(k[:, None], k[None]), np.arctan2(k[:, None], k[None])
    if t.h is not None:
        P = sum(np.abs(np.fft.fft2((y - y.mean()) * w)) ** 2 for y in (fenetre(z, t.cote) for z in pentes(t.h, t.cote)))
        b = np.array([P[(r >= u) & (r < v)].sum() for u, v in zip(BANDES, [*BANDES[1:], 2.0])])
        tot = b.sum() + 1e-12
        s["bandes"] = (b / tot).round(4).tolist()
        ici = (r > 1 / 20) & (r < 1.5)
        s["sens"] = [round(float(abs((P * np.exp(1j * m * a))[ici].sum()) / (P[ici].sum() + 1e-12)), 4) for m in (2, 4)]
        v = np.sort(P[ici])[::-1]
        s["repete"] = round(float(v[:24].sum() / (v.sum() + 1e-12)), 4)
        s["pente"] = round(float(math.sqrt(sum(fenetre(z, t.cote).var() for z in pentes(t.h, t.cote)))), 4)
    else:
        s |= {"bandes": [1 / 8] * 8, "sens": [0.0, 0.0], "repete": 0.0, "pente": 0.0}
    from labo.sim2.banque import creuser

    c = np.zeros((t.h if t.h is not None else t.c[..., 0] if t.c is not None else t.r).shape, np.float32)
    if t.c is not None:
        c = c + t.c.mean(-1)
    if t.h is not None and t.creux:
        c = c + creuser(t)[..., 0]
    s["motif"] = round(float(fenetre(c, t.cote).std()), 4)
    s["eclat"] = round(float(fenetre(t.r, t.cote).std()), 4) if t.r is not None else 0.0
    return s


def _un(ref):
    from labo.sim2.matieres import _tuile

    try:
        return "-".join(map(str, ref)), signature(_tuile.__wrapped__(*ref))
    except Exception as x:
        return "-".join(map(str, ref)), {"echec": repr(x)}


def vecteur(s):
    return np.r_[2.0 * np.sqrt(s["bandes"]), 1.5 * np.array(s["sens"]), 1.0 * s["repete"], 2.0 * min(s["motif"], 0.6), 1.5 * min(s["eclat"], 0.5)]


@lru_cache(1)
def table():
    return {k: vecteur(s) for k, s in json.loads(TABLE.read_text(encoding="utf-8")).items() if "echec" not in s}


@lru_cache(64)
def _groupe(sur):
    """Tuiles de relief permises sur cette substance : (références, vecteurs)."""
    from labo.sim2 import matieres as M
    from labo.sim2.banque import VARIANTES

    R = [("relief", k, g) for k in M._reliefs(sur, "relief") for g in range(VARIANTES)] + [("texture", k, 0) for k in M._textures(sur, "relief")]
    R = [r for r in R if "-".join(map(str, r)) in table()]
    return R, np.stack([table()["-".join(map(str, r))] for r in R])


def voisines(ref, sur, n=12, autre_famille=True):
    """Les `n` tuiles les plus proches de `ref`. `autre_famille` : sans les variantes de la même trame, qui seraient la même matière."""
    R, V = _groupe(sur)
    c = table().get("-".join(map(str, ref)))
    if c is None:
        return []
    d = np.linalg.norm(V - c, axis=1)
    L = [(float(d[i]), R[i]) for i in np.argsort(d) if not (autre_famille and R[i][:2] == tuple(ref)[:2])]
    return L[:n]


if __name__ == "__main__":
    from labo.sim2.banque import references

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path), p.add_argument("--coeurs", type=int, default=4)
    a = p.parse_args()
    R = sorted({tuple(r) for r in references() if r[0] in ("relief", "texture")})
    with ProcessPoolExecutor(a.coeurs) as ex:
        T = dict(ex.map(_un, R, chunksize=8))
    print(len(T), "tuiles,", sum("echec" in s for s in T.values()), "échecs", next((s for s in T.values() if "echec" in s), ""))
    a.sortie.write_text(json.dumps(T))

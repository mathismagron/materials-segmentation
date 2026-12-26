"""Banque de tuiles prêtes à tracer : les canaux que lit le traceur, et ce que l'image en montre à chaque taille de pixel.

python -m labo.sim2.banque <racine> [--coeurs 14]
Écrit `<racine>/banque/<origine>-<nom>-<graine>.npy` (float16 [n, n, 8]) et `<racine>/banque/fiches.json`. Tout se refait à l'identique depuis le code et les textures : ce n'est qu'un cache.
"""

import argparse
import json
import os
from collections import OrderedDict
from pathlib import Path

import numpy as np

VARIANTES = 16          # tirages par famille fabriquée. Un zoom, une rotation et un décalage continus s'y ajoutent dans chaque scène
PAS = (0.1, 0.15, 0.22, 0.32, 0.47, 0.7)  # mm par pixel
RACINE = Path(os.environ.get("SIM2", Path.home() / "s"))


def nom(ref):
    return f"{ref[0]}-{ref[1]}-{ref[2]}"


def paquet(t):
    """[n, n, 8] : pente en u, pente en v, log de la rugosité, log de F0, log de la couleur (creux compris). Pentes d'une spline cubique, comme l'interpolation de Blender."""
    n = next(x for x in (t.h, t.r, t.c, t.s) if x is not None).shape[0]
    x = np.zeros((n, n, 8), np.float32)
    if t.h is not None:
        p = t.cote / n
        lisse = lambda y, a: (np.roll(y, 1, a) + 4 * y + np.roll(y, -1, a)) / 6
        x[..., 0] = lisse((np.roll(t.h, -1, 1) - np.roll(t.h, 1, 1)) / (2 * p), 0)
        x[..., 1] = lisse((np.roll(t.h, -1, 0) - np.roll(t.h, 1, 0)) / (2 * p), 1)
        if t.creux and t.genre == "relief":
            x[..., 4:7] += creuser(t)
    if t.r is not None:
        x[..., 2] = t.r
    if t.s is not None:
        x[..., 3] = t.s
    if t.c is not None:
        x[..., 4:7] += t.c
    return x


def creuser(t):
    """Creux de la trame plus sombres, en logarithme de couleur [n, n, 1]."""
    a, b = np.quantile(t.h[::2, ::2], [0.02, 0.98])
    return np.log(1 - t.creux * (1 - np.clip((t.h - a) / max(b - a, 1e-9), 0, 1)))[..., None].astype(np.float32)


def references():
    from labo.sim2.reliefs import NOMS
    from labo.sim2.textures import noms

    return [("relief", k, g) for k in NOMS for g in range(VARIANTES)] + [("texture", k, 0) for k in noms()]


def _un(ref):
    from labo.sim2.matieres import _tuile
    from labo.sim2.tuile import fiche

    f = RACINE / "banque" / f"{nom(ref)}.npy"
    try:
        t = _tuile.__wrapped__(*ref)
        if not f.exists():
            np.save(f.with_suffix(".tmp.npy"), paquet(t).astype(np.float16))
            os.replace(f.with_suffix(".tmp.npy"), f)
        d = {"cote": t.cote, "famille": t.famille, "genre": t.genre, "periode": t.periode, "vue": [], "fin": [], "couleur": [], "brillance": [],
             "r_moyen": float(t.r.mean()) if t.r is not None else 0.0, "s_moyen": float(t.s.mean()) if t.s is not None else 0.0}
        for p in PAS:
            q = fiche(t, p)
            d["vue"].append(q.get("pente_vue", 0.0)), d["fin"].append(max(0.0, q.get("pente", 0.0) ** 2 - q.get("pente_vue", 0.0) ** 2))
            d["couleur"].append(q.get("couleur_vue", 0.0)), d["brillance"].append(q.get("brillance_vue", 0.0))
        return nom(ref), d
    except Exception as e:
        return nom(ref), {"echec": repr(e)}


class Fiches:
    """Mesures des tuiles, lues une fois."""

    table = None

    @classmethod
    def lire(cls, ref, quoi, pas=None):
        if cls.table is None:
            cls.table = json.loads((RACINE / "banque" / "fiches.json").read_text(encoding="utf-8"))
        d = cls.table[nom(ref)]
        return d[quoi] if pas is None else float(np.interp(np.log(pas), np.log(PAS), d[quoi]))


class SurGPU:
    """Tuiles gardées en mémoire du GPU, les plus anciennes sorties d'abord."""

    def __init__(self, octets=9e9):
        self.d, self.max, self.total = OrderedDict(), octets, 0

    def __call__(self, ref):
        import torch

        k = nom(ref)
        if k in self.d:
            self.d.move_to_end(k)
            return self.d[k]
        x = torch.as_tensor(np.load(RACINE / "banque" / f"{k}.npy")).to("cuda")
        self.d[k], self.total = x, self.total + x.numel() * 2
        while self.total > self.max:
            _, y = self.d.popitem(last=False)
            self.total -= y.numel() * 2
        return x


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--coeurs", type=int, default=14)
    a = p.parse_args()
    from concurrent.futures import ProcessPoolExecutor

    (RACINE / "banque").mkdir(parents=True, exist_ok=True)
    refs = references()
    with ProcessPoolExecutor(a.coeurs) as ex:
        T = dict(ex.map(_un, refs, chunksize=4))
    rates = {k: v for k, v in T.items() if "echec" in v}
    (RACINE / "banque" / "fiches.json").write_text(json.dumps({k: v for k, v in T.items() if k not in rates}), encoding="utf-8")
    print(len(T) - len(rates), "tuiles", len(rates), "échecs", list(rates.items())[:3])

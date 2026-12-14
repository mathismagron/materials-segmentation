"""E046. Croiser la taille relative du voisinage et le nombre de points sur la cafetière."""

from pathlib import Path

import numpy as np

from matseg import bilan_contours as bilan
from matseg import contours, pics, pics_adaptatifs as pa, plafond_contours, reel
from matseg.echelle import ECHELLE_RVB

SORTIE = Path("runs/E046")
OBJET = "moka_pot_d8"


def predire(n, voisins):
    d, points, normales, vus, _ = reel.donnees((OBJET,), n)
    m = (d["m"] * ECHELLE_RVB).astype(np.float32)
    comptes = contours.comptes(d, m, points, vus)
    del d, m
    lumiere, pas = contours.descendre(comptes, points, normales, k_max=voisins)
    return points, lumiere, pas


def comparer(n):
    autre = 20000 if n == 6000 else 6000
    voisins = round(n * pics.POINTS_PAR_MORCEAU / autre)
    points, l, pas = predire(n, voisins)
    with np.load(bilan.SORTIE / "reel" / OBJET / str(n) / "cartes.npz") as f:
        if not np.array_equal(f["points"], points) or not np.array_equal(f["expose"], l.expose):
            raise ValueError("Tirages ou expositions incompatibles avec E044")
        base = plafond_contours.diagnostic(f["y"], f[bilan.BASE], f["sur"], f["expose"])
        variante = plafond_contours.diagnostic(f["y"], l.base, l.sur, l.expose)
    np.savez_compressed(SORTIE / f"{n}.npz", points=points, z=l.base, marge=l.marge, expose=l.expose)
    r = {"base": base, "variante": variante, "voisins": voisins, "pas": pas}
    bilan.ecrire(SORTIE / f"{n}.json", r)
    print(n, r, flush=True)


if __name__ == "__main__":
    SORTIE.mkdir(parents=True, exist_ok=True)
    pa.LOT = 250  # Limiter la mémoire avec 8 333 voisins, sans changer l'ordre des sommes par point.
    for densite in (6000, 20000):
        comparer(densite)

"""E046 et E047. Isoler la taille du voisinage puis les taux cibles de la descente sur la cafetière."""

import argparse
from pathlib import Path

import numpy as np

from matseg import bilan_contours as bilan
from matseg import contours, pics, pics_adaptatifs as pa, plafond_contours, reel
from matseg.echelle import ECHELLE_RVB
from matseg.transfert_pics import noter

SORTIE = Path("runs/E046")
OBJET = "moka_pot_d8"


def charger(n):
    d, points, normales, vus, _ = reel.donnees((OBJET,), n)
    m = (d["m"] * ECHELLE_RVB).astype(np.float32)
    return points, normales, contours.comptes(d, m, points, vus)


def predire(n, voisins):
    points, normales, comptes = charger(n)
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


def seuil(taux):
    a, b = taux
    return float((b - a) / np.log(b / a))


def echanger(sortie=Path("runs/E047")):
    """Seule la dernière affectation emprunte les deux taux de l'autre tirage."""
    sortie.mkdir(parents=True, exist_ok=True)
    essais = {n: charger(n) for n in (6000, 20000)}
    for n, autre in ((6000, 20000), (20000, 6000)):
        points, normales, (R, K, taux, expose) = essais[n]
        cibles = essais[autre][2][2]
        theta, _, _ = pa.propager(R, K, points, normales)
        base = pa.affecter(theta, R, taux, points)
        z = pa.affecter(theta, R, cibles, points)
        with np.load(bilan.SORTIE / "reel" / OBJET / str(n) / "cartes.npz") as f:
            if not (np.array_equal(points, f["points"]) and np.array_equal(expose, f["expose"])
                    and np.array_equal(base, f[bilan.BASE])):
                raise ValueError("La base ne reproduit pas E044")
            r = {"taux": taux.tolist(), "seuil": seuil(taux), "seuil_emprunte": seuil(cibles),
                 "changements": int((z != base).sum()), "base": noter(f["y"], base, f["vus"]),
                 "echange": noter(f["y"], z, f["vus"])}
        np.savez_compressed(sortie / f"{n}.npz", points=points, z=z, theta=theta, R=R, K=K, taux=taux)
        bilan.ecrire(sortie / f"{n}.json", r)
        print(n, r, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--echanger", action="store_true", help="E047, échanger les taux au lieu du voisinage")
    if ap.parse_args().echanger:
        echanger()
    else:
        SORTIE.mkdir(parents=True, exist_ok=True)
        pa.LOT = 250  # Limiter la mémoire avec 8 333 voisins, sans changer l'ordre des sommes par point.
        for densite in (6000, 20000):
            comparer(densite)

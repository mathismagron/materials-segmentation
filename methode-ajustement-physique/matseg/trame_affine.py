"""E074b. Covariance après retrait de la tendance spatiale des pentes."""
import argparse
from itertools import product

import numpy as np
from scipy.ndimage import correlate1d, uniform_filter

from matseg.trame_s29 import (DOMES, PEINTURES, SCENES, SEUIL, SORTIE, configurations,
                              dispositifs, noter, pentes, predire, rendu)

METHODES = ("local", "complet", "grand", "affine")


def energie(a, b, rayon):
    """Produit scalaire des résidus. Base orthogonale sur une fenêtre carrée complète."""
    taille = 2*rayon+1
    x = np.arange(-rayon, rayon+1, dtype=float)
    poids = x/(taille*np.sqrt(np.mean(x*x)))

    def moyen(v):
        return uniform_filter(v, size=(taille, taille, 1))

    def projection(v, axe):
        s = correlate1d(v, poids, axis=axe)
        return uniform_filter(s, size=(taille, 1, 1) if axe == 1 else (1, taille, 1))

    def bords(v):
        # Aux bords on prend la fenêtre complète la plus proche.
        return np.pad(v[rayon:-rayon, rayon:-rayon], rayon, mode="edge")

    centre = (moyen(a*b)-moyen(a)*moyen(b)).sum(-1)
    tendance = sum((projection(a, j)*projection(b, j)).sum(-1) for j in (0, 1))
    return bords(centre), bords(centre-tendance)


def variantes(m, d, pas):
    a, b = pentes(m, d)
    complet = energie(a, b, round(.5/pas))[0]
    grand, affine = energie(a, b, round(1./pas))
    return dict(local=predire(m, d, pas)["local"], complet=complet > SEUIL,
                grand=grand > SEUIL, affine=affine > SEUIL)


def reserve():
    for nom, pas, angle, scene, rotation, graine, trame in product(
            DOMES, (.25, .50), (3.5, 7), SCENES, (0, 1), range(7411, 7414), (1.6, 2.4)):
        if (scene == "plan" and angle == 7) or (scene in ("plan", "lent") and trame == 2.4):
            continue
        yield f"{trame}_{nom}_{pas}_{angle}_{scene}_{rotation}_{graine}", nom, pas, angle, scene, rotation, graine


def produire():
    for serie, cas in (("initial", configurations()), ("reserve", reserve())):
        dossier = SORTIE/serie
        dossier.mkdir(exist_ok=True, parents=True)
        for cle, nom, pas, angle, scene, rotation, graine in cas:
            f = dossier/f"{cle}.npz"
            if f.exists():
                continue
            d = dispositifs(nom)
            params = {} if serie == "initial" else dict(lente=16., trame=float(cle.split("_")[0]), phase=.7)
            lignes = {}
            for v in PEINTURES:
                m = rendu(pas, rotation, angle, scene, d, v, graine, **params)
                for methode, z in variantes(m, d, pas).items():
                    lignes[f"{methode}_{v}"] = z.astype("u1")
            if serie == "initial":
                with np.load(SORTIE/f.name) as ancien:
                    for v in PEINTURES:
                        np.testing.assert_array_equal(ancien["local_"+v], lignes["local_"+v])
            np.savez_compressed(f, **lignes)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    if ap.parse_args().action == "predire":
        produire()
    else:
        noter(SORTIE/"initial", configurations(), METHODES)
        noter(SORTIE/"reserve", reserve(), METHODES)

"""Échelle absolue des mesures : réflectance par unité de rvb/E, mesurée sur la sphère mate de calibration.

Les intensités des LED n'ont qu'une échelle commune arbitraire. Pour distinguer un métal (F0 de 0,5 à 1) d'un
diélectrique (F0 de 0,04 environ), il faut une échelle absolue, mais une précision de 50 % suffit : le seuil entre les
deux familles est à F0 = 0,25 (`ajustement.F0_DIELECTRIQUE_MAX`).

La sphère mate, imprimée en 3D, est crème. Sur le canal rouge, son albédo est supposé valoir 0,75 (plage plausible
0,6 à 0,9, non mesurée). Toutes les images de MARTINE et des sphères ont la même exposition (f/20, 1 s, 100 ISO).

Essai écarté (E013) : l'énergie du reflet de la boule de billard, de F0 connu. Ses reflets saturent en pleine
résolution dans toutes les vues regardées, l'énergie mesurée est tronquée.
"""

import json
from pathlib import Path

import numpy as np

from matseg.diffus import charger, prediction, residu
from matseg.mesures import charger_table
from matseg.spheres import dossier_table_sphere

ALBEDO_ROUGE_SUPPOSE = 0.75
ECHELLE = 0.1748  # mesurée le 2026-12-12 (E013) : 0,75 / 4,2898, canal rouge
COULEUR_LED = np.array([1.13, 1.024, 0.846])  # couleur du reflet de la boule, pics à plus de 3 fois le diffus (E013)
# Échelle par canal : le reflet d'un diélectrique, de la couleur de la LED, devient gris. Le rouge garde ECHELLE.
ECHELLE_RVB = ECHELLE * COULEUR_LED[0] / COULEUR_LED


def albedos(cas, n_points=20000):
    """Albédo diffus de Lambert de chaque point, en unités de rvb/E, avec les normales exactes de la sphère.

    Même convention que le modèle ajusté (`ajustement.diffus`) : valeur = albédo × n·l / π.
    """
    d = charger(charger_table(dossier_table_sphere(cas, n_points)), n_points)
    p = prediction(d, d["n0"], 0.0)
    ok = d["ok"] & (p > 0.1)
    point = np.broadcast_to(d["i"][:, None], ok.shape)[ok]
    pp = np.bincount(point, (p * p)[ok], len(d["n0"]))
    a = np.stack([np.bincount(point, (d["m"][..., c] * p)[ok], len(d["n0"])) for c in range(3)], 1) / np.maximum(pp, 1e-30)[:, None]
    return np.pi * a, pp > 0, float(np.nanmedian(residu(d, p)))


def couleur_reflet(rapport_mini=3.0):
    """Couleur du reflet de la boule de billard vernie, donc de la lumière des LED vue par la caméra.

    Mesures où l'excès sur le diffus de Lambert vaut au moins `rapport_mini` fois le diffus : le reflet y domine,
    et la couleur jaune de la boule y pèse peu. Plus le seuil monte, plus la couleur se resserre (E013).
    """
    d = charger(charger_table(dossier_table_sphere("specular", 20000)), 20000)
    p = prediction(d, d["n0"], 0.0)
    a, _, _ = albedos("specular")
    diffus = (a / np.pi)[d["i"]][:, None, :] * p[..., None]
    exces = d["m"] - diffus
    z = (d["drapeaux"] == 0) & (p > 0.1) & (exces.mean(-1) >= rapport_mini * diffus.mean(-1))
    somme = exces[z].sum(0)
    return somme / somme.mean(), int(z.sum())


def mesurer():
    a, vu, r = albedos("lambertian")
    a = a[vu]
    rouge = float(np.median(a[:, 0]))
    b, vu, r_boule = albedos("specular")
    b = b[vu]
    echelle = ALBEDO_ROUGE_SUPPOSE / rouge
    couleur, n_pics = couleur_reflet()
    return {
        "couleur_led": couleur.round(3).tolist(),
        "mesures_de_pic": n_pics,
        "albedo_sphere_mate_rvb_E": np.median(a, 0).round(4).tolist(),
        "dispersion_relative_rouge": round(float(np.std(a[:, 0]) / rouge), 4),
        "residu_mat_median": round(r, 4),
        "echelle": round(echelle, 5),
        "albedo_sphere_mate_absolu": (np.median(a, 0) * echelle).round(3).tolist(),
        "albedo_diffus_boule_absolu": (np.median(b, 0) * echelle).round(3).tolist(),
        "residu_mat_boule_median": round(r_boule, 4),
    }


if __name__ == "__main__":
    sortie = Path("runs/E013_echelle")
    sortie.mkdir(parents=True, exist_ok=True)
    r = mesurer()
    (sortie / "echelle.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(json.dumps(r))

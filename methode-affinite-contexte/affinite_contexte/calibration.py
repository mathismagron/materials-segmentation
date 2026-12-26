"""Calibration radiométrique d'un jeu sur ses objets de calibration, jamais sur les objets à segmenter.

- `echelle` : réponse RVB à une surface blanche. La sphère mate est supposée neutre, d'albédo `ALBEDO_SPHERE`
  (supposition : une impression 3D blanche, à 10 % près).
- Les gains par LED sont contrôlés sur la sphère mate et sur `rock`, sans être appliqués : la sphère les donne à 1 à
  1 % près, `rock` s'en écarte de 5 à 15 %, ce qui vient donc plutôt de sa surface que des LED.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from .extraction import ECHELLE, extraire
from .garde import GARDE_VERITE
from .lecture import charger_scene, charger_sphere

ALBEDO_SPHERE = 0.95
FICHIER = Path(__file__).with_name("calibration.json")


def rapports(cache):
    """Rapport image sur éclairement prédit, par pixel et par LED, loin du reflet miroir. NaN si inutilisable."""
    p, n = cache["points"].astype(float), cache["normales"].astype(float)
    ok = np.unpackbits(cache["ok"], axis=1, count=int(cache["n_led"])).astype(bool)
    v = cache["cameras"][0] - p
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    y = cache["mesures"].astype(np.float32) / ECHELLE
    sortie = np.full(y.shape, np.nan, np.float32)
    for j in range(y.shape[1]):
        l = cache["led_pos"][0, j] - p
        d = np.linalg.norm(l, axis=1)
        l /= d[:, None]
        e = cache["led_I0"][j] * np.maximum(-(l @ cache["led_axe"][0, j]), 0) ** cache["led_mu"][j] / d**2
        nl = (l * n).sum(1)
        h = l + v
        nh = (h * n).sum(1) / np.linalg.norm(h, axis=1)
        bon = ok[:, j] & (nl > 0.35) & ((v * n).sum(1) > 0.35) & (nh < np.cos(np.radians(12)))
        sortie[bon, j] = y[bon, j] / (e * nl)[bon, None]
    return sortie


def gains_led(liste):
    x = np.concatenate([np.log(np.maximum(r.mean(-1)[::7], 1e-6)) for r in liste])
    x = x[np.isfinite(x).sum(1) >= 8]
    g = np.zeros(x.shape[1])
    for _ in range(20):
        a = np.nanmedian(x - g, axis=1, keepdims=True)
        g = np.nanmedian(x - a, axis=0)
        g = np.where(np.isfinite(g), g, 0.0)
        g -= g.mean()
    return np.exp(g)


def echelle_rvb():
    return np.array(json.loads(FICHIER.read_text(encoding="utf-8"))["echelle"])


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.parse_args(argv)
    with GARDE_VERITE:
        mate = charger_sphere("lambertian")
        r_sphere = [rapports(extraire(mate, k, 1)) for k in (0, 5, 10, 15)]
        rock = charger_scene("martine", "rock", "d8")
        r_rock = [rapports(extraire(rock, k, 1)) for k in (0, 24, 40, 60)]
    g_sphere, g_rock = gains_led(r_sphere), gains_led(r_rock)
    print("sphère", np.round(g_sphere, 3), "\nrock  ", np.round(g_rock, 3))
    print("corrélation", np.corrcoef(g_sphere, g_rock)[0, 1], "écart absolu médian", np.median(abs(g_sphere - g_rock)))
    blanc = np.nanmedian(np.concatenate([(r / g_sphere[None, :, None]).reshape(-1, 3) for r in r_sphere]), axis=0)
    table = {"echelle": (blanc * np.pi / ALBEDO_SPHERE).round(4).tolist(), "albedo_sphere": ALBEDO_SPHERE,
             "gains_sphere": g_sphere.round(3).tolist(), "gains_rock": g_rock.round(3).tolist()}
    FICHIER.write_text(json.dumps(table, indent=1), encoding="utf-8")
    print(table["echelle"])


if __name__ == "__main__":
    principal()

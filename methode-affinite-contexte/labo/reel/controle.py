"""Contrôle chiffré des lampes et des ombres : l'éclairement prédit (n.l / d², avec les ombres portées) explique-t-il les photos ?

python -m labo.reel.controle jeu:tier:objet:pose[,pose] ...   (par exemple martine:d8:moka_pot:0,30 bonn2011:d8:minotaur:0,10)

Aucune vérité n'est lue. Pixels de la référence vus assez de face, et seules les LED loin du reflet (angle au miroir de plus de 20 degrés) :
- `pixel` : corrélation, sur les LED, entre luminance et éclairement prédit d'un même pixel (nul à l'ombre), médiane des pixels
- `sans_ombre` : la même sans le lancer de rayons
- `ombre/lumiere` : luminance rapportée à l'éclairement, dans les ombres portées prédites, en part de celle des LED qui éclairent le même pixel.
  0 : l'ombre tombe juste. 1 : elle ne change rien à la photo
"""

import sys

import numpy as np

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.extraction import _eclaires, extraire
from affinite_contexte.lecture import charger_scene


def mesurer(scene, pose):
    c = extraire(scene, pose, 1)
    n_led = int(c["n_led"])
    y = (c["mesures"].astype(np.float32) / 64.0 / echelle_rvb()).mean(-1)     # [pixels, LED]
    p, n = c["points"].astype(float), c["normales"].astype(float)
    v = c["cameras"][0] - p
    touche = c["touche"]
    ok = np.zeros(y.shape, bool)                                              # éclairé par la seule géométrie, la saturation à part
    ok[touche] = _eclaires(scene, pose, p[touche], n[touche])
    sature = np.unpackbits(c["ok"], axis=1, count=n_led).astype(bool) < ok
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    pred, miroir = np.zeros_like(y), np.zeros_like(ok)
    for j in range(n_led):
        l = c["led_pos"][0, j] - p
        d = np.linalg.norm(l, axis=1)
        l /= d[:, None]
        pred[:, j] = c["led_I0"][j] * np.maximum(-(l @ c["led_axe"][0, j]), 0) ** c["led_mu"][j] / d**2 * np.maximum((l * n).sum(1), 0)
        h = l + v
        miroir[:, j] = (h * n).sum(1) / np.linalg.norm(h, axis=1) > np.cos(np.radians(20))
    lignes = np.flatnonzero(touche & ((v * n).sum(1) > 0.35))
    lignes = lignes[:: max(1, len(lignes) // 4000)]
    y, ok, pred, miroir = y[lignes], ok[lignes], pred[lignes], miroir[lignes] | sature[lignes]
    res = {}
    for nom, m in (("pixel", np.where(ok, pred, 0)), ("sans_ombre", pred)):
        r = []
        for i in range(len(lignes)):
            a, b = m[i][~miroir[i]], y[i][~miroir[i]]
            if len(a) >= 8 and a.std() > 0 and b.std() > 0:
                r.append(np.corrcoef(a, b)[0, 1])
        res[nom] = float(np.median(r))
    devant = (pred > 0.3 * np.median(pred[pred > 0])) & ~miroir
    q = y / np.maximum(pred, 1e-9)
    niveau = np.ma.median(np.ma.masked_array(q, ~(devant & ok)), axis=1).filled(np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        rel = q / niveau[:, None]
    ombre = devant & ~ok & np.isfinite(rel)
    res["ombre/lumiere"] = float(np.median(rel[ombre])) if ombre.any() else float("nan")
    res["part_ombre"] = float(ombre.sum() / max(devant.sum(), 1))
    return res


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        jeu, tier, objet, poses = arg.split(":")
        scene = charger_scene(jeu, objet, tier)
        r = [mesurer(scene, int(k)) for k in poses.split(",")]
        print(f"{objet:10s} " + "  ".join(f"{k} {np.nanmean([x[k] for x in r]):.3f}" for k in r[0]), flush=True)

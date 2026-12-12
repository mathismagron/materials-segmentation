"""Échelle absolue des mesures : réflectance par unité de rvb/E, mesurée sur la boule de billard vernie.

Les intensités des LED n'ont qu'une échelle commune arbitraire. Pour distinguer un métal (F0 de 0,5 à 1) d'un
diélectrique (F0 de 0,04 environ), il faut l'échelle absolue. La boule de billard a un vernis de F0 connu à 20 % près :
résine phénolique d'indice 1,5 à 1,6, donc F0 de 0,040 à 0,053.

Le reflet de la boule est plus net qu'un pixel. On compare donc des énergies, qui ne dépendent pas de la netteté :
pour chaque vue et chaque LED, la somme sur les pixels du reflet mesuré (diffus retiré) contre la somme du reflet
prédit par un lobe GGX étroit de F0 = 1. Mêmes pixels, même éclairement : le rapport donne F0 en unités de rvb/E.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg.mesures import N_LED, normer
from matseg.spheres import _vue, charger_scene_sphere

F0_VERNIS = 0.046  # indice 1,55, milieu de la plage 1,5 à 1,6
ZONE_REFLET_DEG = 15.0
HORS_REFLET_DEG = 25.0


def pixels_sphere(scene, k):
    """Pixels du cadre réduit dans le masque, avec leur point sur la sphère et sa normale."""
    z = _vue(scene.cas, k)
    y, x = np.nonzero(z["masque"])
    xy = np.c_[x, y] + z["origine"]
    rayon = normer(np.c_[(xy - [scene.cx, scene.cy]) / scene.f, np.ones(len(xy))] @ scene.R[k].T)
    oc = scene.C[k] - scene.centre
    b = (rayon * oc).sum(1)
    disc = b * b - (oc * oc).sum() + scene.rayon**2
    garde = disc > 0
    t = -b[garde] - np.sqrt(disc[garde])
    p = scene.C[k] + t[:, None] * rayon[garde]
    return y[garde], x[garde], p, (p - scene.centre) / scene.rayon


def mesurer_vue(scene, k, alpha):
    z = _vue(scene.cas, k)
    y, x, p, n = pixels_sphere(scene, k)
    v = normer(scene.C[k] - p)
    sources = scene.C[k] + scene.led_pos @ scene.R[k].T
    axes = scene.led_axe @ scene.R[k].T
    l = sources[None] - p[:, None]
    dist = np.linalg.norm(l, axis=-1)
    l /= dist[..., None]
    E = scene.led_i0 * np.clip(-(l * axes).sum(-1), 0, None) ** scene.led_mu / dist**2
    nl, nv = (l * n[:, None]).sum(-1), np.clip((v * n).sum(1), 1e-3, None)[:, None]
    nh = (normer(l + v[:, None]) * n[:, None]).sum(-1)
    theta = np.degrees(np.arccos(np.clip(nh, -1, 1)))
    rvb = z["images"][:, y, x].astype(np.float32).transpose(1, 0, 2) - z["noire"][y, x].astype(np.float32)[:, None]
    m = rvb / E[..., None]
    f = np.clip(nl, 0, None) / np.pi
    loin = (theta > HORS_REFLET_DEG) & (nl > 0.2) & (nv > 0.2)
    albedo = (m * (f * loin)[..., None]).sum(1) / np.maximum((f * f * loin).sum(1), 1e-12)[:, None]
    exces = m - albedo[:, None] * f[..., None]
    prevu = aj.ggx(nl, nv, nh, alpha)
    zone = (theta < ZONE_REFLET_DEG) & (nl > 0.2) & (nv > 0.2) & (loin.sum(1) >= 10)[:, None]
    sortie = []
    for led in range(N_LED):
        z_ = zone[:, led]
        if z_.sum() < 20:
            continue
        mesure = exces[z_, led].mean(1).sum()
        sortie.append({"vue": k, "led": led, "pixels": int(z_.sum()), "f0_brut": float(mesure / prevu[z_, led].sum()), "max_image": float(z["images"][led].max())})
    return sortie


def mesurer(alpha=0.03):
    scene = charger_scene_sphere("specular")
    lignes = [r for k in range(len(scene.C)) for r in mesurer_vue(scene, k, alpha)]
    f0 = np.array([r["f0_brut"] for r in lignes])
    return {
        "alpha_du_lobe_predit": alpha,
        "mesures": len(lignes),
        "f0_brut_quantiles_10_50_90": np.percentile(f0, [10, 50, 90]).tolist(),
        "echelle": F0_VERNIS / float(np.median(f0)),
        "max_image_reduite": max(r["max_image"] for r in lignes),
        "lignes": lignes,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E013_echelle"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    resultats = {str(alpha): mesurer(alpha) for alpha in (0.02, 0.03, 0.05)}
    (a.sortie / "echelle.json").write_text(json.dumps(resultats, indent=1), encoding="utf-8")
    for alpha, r in resultats.items():
        print(alpha, {c: r[c] for c in r if c != "lignes"})

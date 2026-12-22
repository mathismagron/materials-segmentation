"""Refabrique les images d'une scène réaliste avec la seule lumière directe (E018). Diagnostic, lit la vérité.

Le modèle suit le Principled de Blender 5.2 : GGX, Fresnel exact pour les diélectriques, diffus EON. Les ombres viennent du
maillage. Avec `--rugosite-constante`, chaque matière prend sa rugosité médiane. La sortie est une racine de données complète,
à donner à la chaîne par `MATERIALS_SEG_DATA`. Les vraies normales de chaque pose sont écrites à côté, dans `normales/`.

`python outils/diagnostics/rendu_direct.py --sortie runs/E018/donnees_D --scene s11_camera_cinema --poses 0 24 73`
"""

import argparse
import json
from pathlib import Path
import shutil

import numpy as np
import OpenEXR
from PIL import Image
from scipy.ndimage import map_coordinates

from hybride_unifie.gnn.garde import racine_donnees
from hybride_unifie.gnn.geometrie import _occultes_distance, charger_scene, lancer_pixels_pose, normer

RUGOSITES, COSINUS = np.linspace(0.05, 1, 20), np.linspace(0.03, 1, 33)
C2 = 2 / 3 - 28 / (15 * np.pi)


def lire(chemin: Path) -> np.ndarray:
    return next(iter(OpenEXR.File(str(chemin)).channels().values())).pixels


def fresnel(c, ior=1.5):
    g = np.sqrt(np.maximum(ior * ior - 1 + c * c, 0))
    a, b = (g - c) / (g + c), (c * (g + c) - 1) / (c * (g - c) + 1)
    return 0.5 * a * a * (1 + b * b)


def table_albedo_reflet() -> np.ndarray:
    """Albédo directionnel du reflet diélectrique `[rugosité, cosinus]`, par tirage des normales visibles de GGX."""
    r = np.random.default_rng(0).random((2, 20000))
    table = np.zeros((len(RUGOSITES), len(COSINUS)))
    for i, rug in enumerate(RUGOSITES):
        a = rug * rug
        for j, c in enumerate(COSINUS):
            v = np.array([np.sqrt(1 - c * c), 0, c])
            vh = normer(v * np.array([a, a, 1]))
            t1 = np.array([0, 1.0, 0])
            t2 = np.cross(vh, t1)
            x, y = np.sqrt(r[0]) * np.cos(2 * np.pi * r[1]), np.sqrt(r[0]) * np.sin(2 * np.pi * r[1])
            s = 0.5 * (1 + vh[2])
            y = (1 - s) * np.sqrt(1 - x**2) + s * y
            h = x[:, None] * t1 + y[:, None] * t2 + np.sqrt(np.maximum(0, 1 - x**2 - y**2))[:, None] * vh
            h = normer(h * np.array([a, a, 1]))
            vd = h @ v
            lz = 2 * vd * h[:, 2] - v[2]
            nl = np.maximum(lz, 1e-6)
            g1 = 2 * nl / (nl + np.sqrt(a * a + (1 - a * a) * nl * nl))
            table[i, j] = np.mean(np.where(lz > 0, fresnel(np.clip(vd, 0, 1)) * g1, 0))
    return table


def diffus_eon(rho, s, nl, nv, lv):
    A = 1 / (1 + (0.5 - 2 / (3 * np.pi)) * s)
    st = lv - nl * nv
    t = np.where(st > 0, np.maximum(np.maximum(nl, nv), 1e-4), 1)

    def E(m):
        c = 1 - m
        return A * (1 + s * c * (0.0571085289 + c * (0.491881867 + c * (-0.332181442 + 0.0714429953 * c))))

    moyen = A * (1 + C2 * s)
    multiple = rho * rho * moyen[..., None] / (1 - rho * (1 - moyen[..., None]))
    perdu = (1 - E(nv)) * (1 - E(nl)) / np.maximum(1 - moyen, 1e-6)
    return ((A * (1 + s * st / t))[..., None] * rho + multiple * perdu[..., None]) / np.pi


def rendre(sc, verite: Path, desc: dict, pose: int, constante: bool, table: np.ndarray, geom: dict | None = None):
    """Lumière directe `[P, LED, 3]` aux pixels touchés, sans l'image noire, et la géométrie utilisée."""
    g = geom or lancer_pixels_pose(sc, pose)
    y, x, p, ng = g["hit_y"], g["hit_x"], g["points"], g["normales"]
    v = verite / "d4" / f"pose_{pose:02d}"
    matiere = np.asarray(Image.open(v / "materiau.png"))[y, x].astype(int)
    n = normer(lire(v / "normale.exr")[y, x].astype(float))
    rho = lire(v / "albedo.exr")[y, x].astype(float)
    rug = lire(v / "rugosite.exr")[y, x].astype(float)
    M = desc["materiaux"]
    bon = (matiere > 0) & (matiere <= len(M))
    m = np.where(bon, matiere, 1) - 1
    metal, sigma, ior = (np.array([q.get(k, 0) for q in M])[m] for k in ("metal", "rugosite_diffuse", "ior"))
    if constante:
        for i in range(len(M)):
            q = bon & (m == i)
            if q.any():
                rug[q] = np.median(rug[q])
    vers_cam = normer(sc.C[pose] - p)
    sources, axes = sc.C[pose] + sc.led_pos @ sc.R[pose].T, sc.led_axe @ sc.R[pose].T
    nv = np.clip((n * vers_cam).sum(1), 1e-3, 1)
    couleur = desc["exposition"]["k"] * np.array(desc["leds"]["couleur"])
    a2 = np.maximum(rug * rug, 1e-4) ** 2
    pertes = map_coordinates(table, [(np.clip(rug, 0.05, 1) - 0.05) / 0.95 * 19, (np.clip(nv, 0.03, 1) - 0.03) / 0.97 * 32],
                             order=1, mode="nearest")
    image = np.zeros((len(p), len(sources), 3), np.float32)
    for j, source in enumerate(sources):
        l = source - p
        d = np.linalg.norm(l, axis=1)
        l /= d[:, None]
        nl = (l * n).sum(1)
        q = np.flatnonzero((nl > 0) & ((l * ng).sum(1) > 0) & bon)
        q = q[~_occultes_distance(sc, p[q], ng[q], l[q], d[q])]
        E = sc.led_i0[j] * np.clip(-(l[q] @ axes[j]), 0, None) ** sc.led_mu[j] / d[q] ** 2
        h = normer(l[q] + vers_cam[q])
        nh, vh = np.clip((h * n[q]).sum(1), 0, 1), np.clip((h * vers_cam[q]).sum(1), 0, 1)
        L, V, A2, me = nl[q], nv[q], a2[q], metal[q][:, None]
        D = A2 / (np.pi * (nh * nh * (A2 - 1) + 1) ** 2)
        vis = 0.5 / np.maximum(L * np.sqrt(A2 + (1 - A2) * V * V) + V * np.sqrt(A2 + (1 - A2) * L * L), 1e-9)
        F = me * (rho[q] + (1 - rho[q]) * ((1 - vh) ** 5)[:, None]) + (1 - me) * fresnel(vh, ior[q])[:, None]
        diffus = diffus_eon(rho[q], sigma[q], L, V, (l[q] * vers_cam[q]).sum(1))
        f = (D * vis)[:, None] * F + (1 - me) * (1 - pertes[q])[:, None] * diffus
        image[q, j] = f * (E * L)[:, None] * couleur
    return image, dict(g, normales_vraies=n, matiere=matiere)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jeu", default="validation-d4-s11-s14")
    p.add_argument("--scene", required=True)
    p.add_argument("--poses", type=int, nargs="+", required=True)
    p.add_argument("--rugosite-constante", action="store_true")
    p.add_argument("--comparer", action="store_true", help="Affiche le rapport au vrai rendu au lieu d'écrire les images")
    p.add_argument("--sortie", type=Path)
    a = p.parse_args()
    if not a.comparer and a.sortie is None:
        p.error("--sortie est nécessaire pour écrire les images")
    rac = racine_donnees()
    source = rac / a.jeu / a.scene
    desc = json.loads((source / "verite" / "scene.json").read_text(encoding="utf-8"))
    bruit = json.loads((source / "verite" / "reglages_martine.json").read_text(encoding="utf-8"))["bruit"]
    sc, table = charger_scene(a.scene, "d4", a.jeu), table_albedo_reflet()
    if not a.comparer:
        cible = a.sortie / a.jeu / a.scene
        for f in ("gt/gt.ply", "mvps/d4/sfm.json"):
            (cible / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source / f, cible / f)
        for f in ("calibration/lights/anisotropic.json", "docs/mvps_led_exclusions.json"):
            (a.sortie / "martine" / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(rac / "martine" / f, a.sortie / "martine" / f)
        (a.sortie / "normales").mkdir(exist_ok=True)
    for k in a.poses:
        image, g = rendre(sc, source / "verite", desc, k, a.rugosite_constante, table)
        y, x, noir = g["hit_y"], g["hit_x"], sc.noire(k)
        if a.comparer:
            vrai = np.stack([sc.image(k, j)[y, x] - noir[y, x] for j in range(sc.n_leds)], 1).mean(-1)
            calcul = image.mean(-1)
            for i, m in enumerate(desc["materiaux"], 1):
                q = (g["matiere"] == i)[:, None] & (calcul > 1e-5) & ~sc.exclues[k]
                if q.sum() > 5000:
                    print(f"p{k} {m['nom']:24s} rendu / direct, quantiles 10-50-90 {np.quantile(vrai[q] / calcul[q], [.1, .5, .9]).round(3)}")
            continue
        dst = cible / "mvps" / "d4"
        for s in ("masks", "dark", f"images/pose_{k:02d}"):
            (dst / s).mkdir(parents=True, exist_ok=True)
        for f in (f"masks/pose_{k:02d}.png", f"dark/pose_{k:02d}.exr"):
            shutil.copy(source / "mvps" / "d4" / f, dst / f)
        hasard = np.random.default_rng(1000 + k)
        for j in range(sc.n_leds):
            plein = np.zeros((sc.hauteur, sc.largeur, 3), np.float32)
            v = image[:, j]
            plein[y, x] = np.clip(v + noir[y, x] + hasard.normal(size=v.shape) * np.sqrt(np.array(bruit["a"]) + np.array(bruit["b"]) * v), 0, 1)
            OpenEXR.File({"type": OpenEXR.scanlineimage, "compression": OpenEXR.ZIP_COMPRESSION},
                         {"RGB": OpenEXR.Channel(plein.astype(np.float16))}).write(str(dst / f"images/pose_{k:02d}/lighting_{j:02d}.exr"))
        np.savez(a.sortie / "normales" / f"{a.scene}_{k}.npz", points=g["points"], normales=g["normales_vraies"])
        print(a.scene, k, flush=True)


if __name__ == "__main__":
    main()

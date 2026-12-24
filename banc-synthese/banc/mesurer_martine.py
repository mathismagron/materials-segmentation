"""Réglages du banc tirés de MARTINE : maillage de rock décimé, plateau, exposition, bruit de capteur.

Écrit `synthetic/sources/rock_decime.ply` et `synthetic/sources/reglages_martine.json`.
"""

import argparse
import json
import time

import fast_simplification
import matplotlib.image as mpimg
import numpy as np
import trimesh
from scipy.ndimage import binary_erosion, distance_transform_edt, uniform_filter
from scipy.optimize import least_squares
from trimesh.ray.ray_pyembree import RayMeshIntersector

from banc.commun import (MARGE_FOND_PX, N_LED, OBJET_MODELE, TIER, eclairement, lire_exr, lire_leds, lire_sfm,
                         marge_fond, martine, normer, projeter, sources)

ALBEDO_REFERENCE = 0.3
DECALAGE_RAYON = 0.05


def dossier_objet():
    return martine() / OBJET_MODELE / "mvps" / TIER


def decimer_rock(n_faces):
    sortie = sources() / "rock_decime.ply"
    if sortie.exists():
        return trimesh.load(sortie, process=False)
    complet = trimesh.load(martine() / OBJET_MODELE / "gt" / "gt.ply", process=False)
    v, f = fast_simplification.simplify(np.asarray(complet.vertices, np.float32), np.asarray(complet.faces),
                                        target_reduction=1 - n_faces / len(complet.faces))
    maillage = trimesh.Trimesh(v, f, process=True)
    maillage.remove_unreferenced_vertices()
    sortie.parent.mkdir(parents=True, exist_ok=True)
    maillage.export(sortie)
    print(f"rock : {len(complet.faces)} faces décimées en {len(maillage.faces)}")
    return maillage


def axe_plateau(cam):
    """Axe du plateau tournant et un point de cet axe, d'après l'élévation de chaque pose donnée par MARTINE."""
    elevation = np.radians(json.loads((martine() / "docs" / "mvps_led_exclusions.json").read_text(encoding="utf-8"))
                           ["camera_elevation_deg"])

    def residus(x):
        u = np.array([np.sin(x[0]) * np.cos(x[1]), np.sin(x[0]) * np.sin(x[1]), np.cos(x[0])])
        d = normer(cam.C - x[2:5])
        return np.arcsin(np.clip(d @ u, -1, 1)) - elevation

    centre0 = cam.C.mean(0) + 700 * normer(cam.R[:, :, 2].mean(0))
    meilleur = None
    for t in np.linspace(0.2, np.pi - 0.2, 6):
        for p in np.linspace(-np.pi, np.pi, 8, endpoint=False):
            r = least_squares(residus, np.r_[t, p, centre0])
            if meilleur is None or r.cost < meilleur.cost:
                meilleur = r
    x = meilleur.x
    u = np.array([np.sin(x[0]) * np.cos(x[1]), np.sin(x[0]) * np.sin(x[1]), np.cos(x[0])])
    return u, x[2:5], np.degrees(np.abs(meilleur.fun))


def bilineaire(image, xy):
    x0, y0 = np.floor(xy).astype(int).T
    a, b = (xy[:, 0] - x0)[:, None], (xy[:, 1] - y0)[:, None]
    return ((image[y0, x0] * (1 - a) + image[y0, x0 + 1] * a) * (1 - b)
            + (image[y0 + 1, x0] * (1 - a) + image[y0 + 1, x0 + 1] * a) * b)


def masque(k, dossier=None):
    m = mpimg.imread((dossier or dossier_objet()) / "masks" / f"pose_{k:02d}.png")
    return (m[..., 0] if m.ndim == 3 else m) > 0.5


def exposition_et_plateau(cam, leds, maillage, u, hauteur, poses, n_points=20000):
    """k ρ / π sur rock (surface supposée mate) et sur le plateau visible dans la marge, par canal."""
    rayons = RayMeshIntersector(maillage)
    points, faces = trimesh.sample.sample_surface(maillage, n_points, seed=0)[:2]
    normales = maillage.face_normals[faces]
    exclues = json.loads((martine() / "docs" / "mvps_led_exclusions.json").read_text(encoding="utf-8"))["all_objects"]["leds"]
    objet, plateau = [], []
    for k in poses:
        noire = lire_exr(dossier_objet() / "dark" / f"pose_{k:02d}.exr")
        images = [lire_exr(dossier_objet() / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr") - noire
                  for j in range(N_LED)]
        actives = [j for j in range(N_LED) if k not in exclues.get(str(j), [])]
        m = masque(k)

        xy, z = projeter(cam, k, points)
        v = normer(cam.C[k] - points)
        ok = (z > 0) & ((normales * v).sum(1) > 0.3)
        ok &= (xy[:, 0] > 1) & (xy[:, 0] < cam.largeur - 2) & (xy[:, 1] > 1) & (xy[:, 1] < cam.hauteur - 2)
        i = np.flatnonzero(ok)
        x0, y0 = np.round(xy[i]).astype(int).T
        i = i[binary_erosion(m, iterations=2)[y0, x0]]
        i = i[~rayons.intersects_any(points[i] + DECALAGE_RAYON * normales[i], v[i])]
        E, l, _ = eclairement(cam, leds, k, points[i])
        nl = (l * normales[i][:, None]).sum(-1)
        for j in actives:
            sel = nl[:, j] > 0.4
            ombre = rayons.intersects_any(points[i][sel] + DECALAGE_RAYON * normales[i][sel], l[sel, j])
            idx = np.flatnonzero(sel)[~ombre]
            valeur = bilineaire(images[j], xy[i][idx])
            objet.append(valeur / (E[idx, j] * nl[idx, j])[:, None])

        distance = distance_transform_edt(~m)
        bande = (distance > 4) & (distance < MARGE_FOND_PX - 4)
        py, px = np.nonzero(bande)
        rayon = normer(np.c_[(px - cam.cx) / cam.f, (py - cam.cy) / cam.f, np.ones(len(px))] @ cam.R[k].T)
        t = (hauteur - cam.C[k] @ u) / (rayon @ u)
        sur = t > 0
        P = cam.C[k] + t[sur, None] * rayon[sur]
        n = np.broadcast_to(u if (cam.C[k] - P[0]) @ u > 0 else -u, P.shape)
        E, l, _ = eclairement(cam, leds, k, P)
        nl = (l * n[:, None]).sum(-1)
        for j in actives:
            sel = nl[:, j] > 0.2
            ombre = rayons.intersects_any(P[sel] + 0.5 * n[sel], l[sel, j])
            idx = np.flatnonzero(sel)[~ombre]
            valeur = images[j][py[sur][idx], px[sur][idx]]
            plateau.append(valeur / (E[idx, j] * nl[idx, j])[:, None])
        print(f"  pose {k:02d} : {len(i)} points de rock, {sur.sum()} pixels de plateau")
    objet, plateau = np.concatenate(objet), np.concatenate(plateau)
    return {
        "k_rho_sur_pi_rock": np.median(objet, 0).tolist(),
        "k_rho_sur_pi_rock_q25_q75": np.percentile(objet, [25, 75], 0).tolist(),
        "k_rho_sur_pi_plateau": np.median(plateau, 0).tolist(),
        "k_rho_sur_pi_plateau_q25_q75": np.percentile(plateau, [25, 75], 0).tolist(),
        "n_mesures_rock": len(objet),
        "n_mesures_plateau": len(plateau),
    }


def bruit(poses, paires, dossier=None, marge=MARGE_FOND_PX):
    """Modèle σ² = a + b I par canal. `a` et le décalage sur les images noires, `b` sur des paires de LED voisines :
    le rapport de deux LED proches efface la couleur de la surface, le résidu garde le bruit. `dossier` : un dossier
    `mvps/<tier>` de MARTINE, rock à la résolution du banc par défaut."""
    dossier = dossier or dossier_objet()
    noires = []
    for k in poses:
        noire = lire_exr(dossier / "dark" / f"pose_{k:02d}.exr")
        zone = (distance_transform_edt(~masque(k, dossier)) < marge - 2) & np.all(noire != 0, -1)
        noires.append((noire, zone))
    decalage = np.median(np.concatenate([n[z] for n, z in noires]), 0)
    residus_noirs = []
    for n, z in noires:
        r = n - uniform_filter(n, (3, 3, 1))
        residus_noirs.append(r[binary_erosion(z, iterations=2)])
    residus_noirs = np.concatenate(residus_noirs)
    mad = np.median(np.abs(residus_noirs - np.median(residus_noirs, 0)), 0)
    a = (1.4826 * mad) ** 2 * 9 / 8

    lignes_x, lignes_r, lignes_d1, lignes_d2 = [], [], [], []
    for k in poses:
        m = binary_erosion(masque(k, dossier), iterations=4)
        noire = lire_exr(dossier / "dark" / f"pose_{k:02d}.exr")
        for i, j in paires:
            Ii = lire_exr(dossier / "images" / f"pose_{k:02d}" / f"lighting_{i:02d}.exr") - noire
            Ij = lire_exr(dossier / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr") - noire
            q = uniform_filter(Ii, (5, 5, 1)) / np.maximum(uniform_filter(Ij, (5, 5, 1)), 1e-6)
            d = Ii - q * Ij
            r = d - uniform_filter(d, (3, 3, 1))
            sel = m & np.all((Ii > 0) & (Ij > 0), -1)
            sel &= np.all((q > 0.5) & (q < 2), -1)
            sel[:, -2:] = False
            sel &= np.roll(sel, -1, 1) & np.roll(sel, -2, 1)
            lignes_x.append(np.stack([1 + q[sel] ** 2, Ii[sel] + q[sel] ** 2 * Ij[sel]], -1))
            lignes_r.append(r[sel] * np.sqrt(9 / 8))
            lignes_d1.append((np.roll(d, -1, 1) - d)[sel])
            lignes_d2.append((np.roll(d, -2, 1) - d)[sel])
    X = np.concatenate(lignes_x)
    R, D1, D2 = np.concatenate(lignes_r), np.concatenate(lignes_d1), np.concatenate(lignes_d2)

    def variance(v):
        return (1.4826 * np.median(np.abs(v))) ** 2

    b_residu, b_variogramme = [], []
    for c in range(3):
        x1, x2 = X[:, c, 0], X[:, c, 1]
        bornes = np.quantile(x2, np.linspace(0, 1, 21))
        cases = np.clip(np.searchsorted(bornes, x2) - 1, 0, 19)
        pr, pv = [], []
        for case in range(20):
            s = cases == case
            s2_residu = variance(R[s, c])
            s2_vario = (4 * variance(D1[s, c]) - variance(D2[s, c])) / 6
            pr.append((s2_residu - a[c] * np.median(x1[s])) / np.median(x2[s]))
            pv.append((s2_vario - a[c] * np.median(x1[s])) / np.median(x2[s]))
        b_residu.append(float(np.median(pr)))
        b_variogramme.append(float(np.median(pv)))
    return {
        "decalage_noir": decalage.tolist(),
        "a": a.tolist(),
        "b": b_variogramme,
        "b_residu_borne_haute": b_residu,
        "b_methode": "variogramme aux pas 1 et 2 d'une différence de deux LED voisines, relief supposé lisse à 2 px",
        "niveau_signal_median": np.median(X[:, :, 1] / 2, 0).tolist(),
        "n_pixels_paires": len(X),
    }


PAIRES_LED = [(i, i + 1) for i in range(0, 9, 2)] + [(i, i + 1) for i in range(10, 19, 2)]


def bruit_par_tier(tier, objet, poses):
    """Bruit de capteur à la résolution `tier`, sans les images de rock à cette résolution : le rapport tier / d8 de a,
    b et du décalage noir est mesuré sur un objet présent aux deux résolutions, puis appliqué aux valeurs de rock en
    d8. Ajoute `bruit_par_tier[tier]` à reglages_martine.json."""
    chemin = sources() / "reglages_martine.json"
    reglages = json.loads(chemin.read_text(encoding="utf-8"))
    d8 = bruit(poses, PAIRES_LED, martine() / objet / "mvps" / "d8", marge_fond("d8"))
    dt = bruit(poses, PAIRES_LED, martine() / objet / "mvps" / tier, marge_fond(tier))
    rapports = {c: (np.array(dt[c]) / np.array(d8[c])).tolist() for c in ("a", "b", "decalage_noir")}
    reference = reglages["bruit"]
    reglages.setdefault("bruit_par_tier", {})[tier] = {
        **{c: (np.array(reference[c]) * np.array(rapports[c])).tolist() for c in ("a", "b", "decalage_noir")},
        "methode": f"rapport {tier} / d8 mesuré sur {objet} (mêmes poses, mêmes paires de LED), appliqué aux valeurs "
                   f"de {OBJET_MODELE} en d8",
        "objet_mesure": objet, "poses_mesurees": poses, "rapports": rapports,
        f"{objet}_d8": d8, f"{objet}_{tier}": dt,
    }
    chemin.write_text(json.dumps(reglages, indent=1), encoding="utf-8")
    print(json.dumps(reglages["bruit_par_tier"][tier], indent=1))


def principal():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--faces-rock", type=int, default=300000)
    ap.add_argument("--poses", type=int, nargs="*", default=[2, 8, 15, 22, 31, 40, 47, 55, 60, 68, 75, 83])
    ap.add_argument("--bruit-tier", help="seulement le bruit à cette résolution (d4), par rapport à d8 sur --objet")
    ap.add_argument("--objet", default="lego", help="objet de MARTINE présent en d8 et à --bruit-tier")
    a = ap.parse_args()
    if a.bruit_tier:
        bruit_par_tier(a.bruit_tier, a.objet, a.poses)
        return
    debut = time.time()
    cam = lire_sfm(dossier_objet() / "sfm.json")
    leds = lire_leds()
    maillage = decimer_rock(a.faces_rock)
    u, point_axe, residu_deg = axe_plateau(cam)
    if (cam.C.mean(0) - point_axe) @ u < 0:
        u = -u
    hauteurs = np.asarray(maillage.vertices) @ u
    hauteur = float(np.min(hauteurs))
    print(f"axe {u.round(4)}, résidu d'élévation médian {np.median(residu_deg):.3f} deg, max {residu_deg.max():.3f}")
    expo = exposition_et_plateau(cam, leds, maillage, u, hauteur, a.poses)
    paires = PAIRES_LED
    reglages = {
        "objet_modele": OBJET_MODELE,
        "tier": TIER,
        "poses_mesurees": a.poses,
        "rock_decime": {"faces": len(maillage.faces), "sommets": len(maillage.vertices)},
        "plateau": {
            "axe": u.tolist(),
            "point_axe": point_axe.tolist(),
            "hauteur": hauteur,
            "residu_elevation_deg_median": float(np.median(residu_deg)),
            "residu_elevation_deg_max": float(residu_deg.max()),
        },
        "albedo_reference_rock": ALBEDO_REFERENCE,
        "exposition": expo,
        "bruit": bruit(a.poses, paires),
    }
    rock, plateau = np.array(expo["k_rho_sur_pi_rock"]), np.array(expo["k_rho_sur_pi_plateau"])
    couleur = plateau / plateau.mean()
    k = float(np.mean(np.pi * rock / couleur) / ALBEDO_REFERENCE)
    reglages["couleur_led"] = couleur.tolist()
    reglages["k"] = k
    reglages["albedo_rock"] = (np.pi * rock / (couleur * k)).tolist()
    reglages["albedo_plateau"] = (np.pi * plateau / (couleur * k)).tolist()
    sortie = sources() / "reglages_martine.json"
    sortie.write_text(json.dumps(reglages, indent=1), encoding="utf-8")
    print(json.dumps(reglages, indent=1))
    print(f"{time.time() - debut:.0f} s")


if __name__ == "__main__":
    principal()

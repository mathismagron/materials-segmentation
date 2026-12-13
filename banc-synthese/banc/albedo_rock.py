"""Albédo de chaque sommet de rock, mesuré sur les vraies images de MARTINE, pour la scène s05_rock.

Pour chaque sommet vu par la caméra et éclairé sans ombre par une LED, l'image (moins l'image noire) divisée par
k · couleur / π · E · n·l donne un albédo. Deux passes sur les poses et les LED : moyenne du logarithme de la
luminance, puis moyenne des mesures à moins de 25 % de cette valeur, ce qui écarte reflets et ombres mal prévues.
Rock est supposé mat, comme pour le réglage de l'exposition. Écrit `synthetic/sources/rock_albedo.npy`.
"""

import argparse
import json
import time

import numpy as np
import trimesh
from scipy.ndimage import binary_erosion
from trimesh.ray.ray_pyembree import RayMeshIntersector

from banc.commun import N_LED, eclairement, lire_exr, lire_leds, lire_sfm, martine, normer, projeter, sources
from banc.mesurer_martine import DECALAGE_RAYON, bilineaire, dossier_objet, masque
from banc.scenes import rock_nettoye

MIN_MESURES = 5


def principal():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--poses", type=int, nargs="*", default=list(range(0, 84, 2)))
    a = ap.parse_args()
    debut = time.time()
    reglages = json.loads((sources() / "reglages_martine.json").read_text(encoding="utf-8"))
    k_exp, couleur = reglages["k"], np.array(reglages["couleur_led"])
    haut, hauteur = np.array(reglages["plateau"]["axe"]), reglages["plateau"]["hauteur"]
    cam, leds = lire_sfm(dossier_objet() / "sfm.json"), lire_leds()
    v, f = rock_nettoye()
    maillage = trimesh.Trimesh(v, f, process=False)
    n = np.asarray(maillage.vertex_normals)
    rayons = RayMeshIntersector(maillage)
    depart = v + DECALAGE_RAYON * n
    exclues = json.loads((martine() / "docs" / "mvps_led_exclusions.json").read_text(encoding="utf-8"))["all_objects"]["leds"]

    def mesurer(passe, reference=None):
        somme, nombre = np.zeros((len(v), 3)), np.zeros(len(v))
        for k in a.poses:
            noire = lire_exr(dossier_objet() / "dark" / f"pose_{k:02d}.exr")
            xy, z = projeter(cam, k, v)
            vue = normer(cam.C[k] - v)
            ok = (z > 0) & ((n * vue).sum(1) > 0.3)
            ok &= (xy[:, 0] > 1) & (xy[:, 0] < cam.largeur - 2) & (xy[:, 1] > 1) & (xy[:, 1] < cam.hauteur - 2)
            i = np.flatnonzero(ok)
            x0, y0 = np.round(xy[i]).astype(int).T
            i = i[binary_erosion(masque(k), iterations=2)[y0, x0]]
            i = i[~rayons.intersects_any(depart[i], vue[i])]
            E, l, _ = eclairement(cam, leds, k, v[i])
            nl = (l * n[i][:, None]).sum(-1)
            sources_led = cam.C[k] + leds["position"] @ cam.R[k].T
            for j in range(N_LED):
                if k in exclues.get(str(j), []) or sources_led[j] @ haut < hauteur + 5:
                    continue
                sel = np.flatnonzero(nl[:, j] > 0.3)
                sel = sel[~rayons.intersects_any(depart[i[sel]], l[sel, j])]
                image = lire_exr(dossier_objet() / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr") - noire
                rho = np.pi * bilineaire(image, xy[i[sel]]) / (k_exp * couleur * (E[sel, j] * nl[sel, j])[:, None])
                s_ = i[sel]
                lum = np.log(np.maximum(rho.mean(1), 1e-4))
                if passe == 1:
                    np.add.at(somme, s_, lum[:, None])
                    np.add.at(nombre, s_, 1)
                else:
                    garde = np.abs(lum - reference[s_]) < np.log(1.25)
                    np.add.at(somme, s_[garde], rho[garde])
                    np.add.at(nombre, s_[garde], 1)
            print(f"  passe {passe}, pose {k:02d} : {len(i)} sommets vus", flush=True)
        return somme, nombre

    somme, nombre = mesurer(1)
    reference = somme[:, 0] / np.maximum(nombre, 1)
    somme, nombre = mesurer(2, reference)
    albedo = np.where((nombre >= MIN_MESURES)[:, None], somme / np.maximum(nombre, 1)[:, None], np.nan)
    manque = np.isnan(albedo[:, 0])
    voisins = maillage.vertex_neighbors
    for _ in range(50):
        if not manque.any():
            break
        for s in np.flatnonzero(manque):
            connus = [t for t in voisins[s] if not manque[t]]
            if connus:
                albedo[s] = albedo[connus].mean(0)
        manque = np.isnan(albedo[:, 0])
    albedo[manque] = np.nanmedian(albedo, 0)
    albedo = np.clip(albedo, 0.02, 0.9)
    np.save(sources() / "rock_albedo.npy", albedo.astype(np.float32))
    bilan = {"sommets": len(v), "mesures_par_sommet_median": float(np.median(nombre)),
             "sommets_sans_mesure": int((nombre < MIN_MESURES).sum()),
             "albedo_median": np.median(albedo, 0).tolist(),
             "albedo_q05_q95": np.percentile(albedo, [5, 95], 0).tolist(), "duree_s": round(time.time() - debut)}
    (sources() / "rock_albedo.json").write_text(json.dumps(bilan, indent=1), encoding="utf-8")
    print(json.dumps(bilan, indent=1))


if __name__ == "__main__":
    principal()

"""Contrôles d'une scène rendue : radiométrie, somme des LED, caméras, lecture par une méthode, vérité terrain, bruit.

Écrit `verite/controles.json`. Chaque contrôle renvoie ses chiffres et un verdict.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.ndimage import binary_erosion
from trimesh.ray.ray_pyembree import RayMeshIntersector

from banc.commun import N_LED, eclairement, lire_exr, lire_leds, lire_sfm, normer, racine, synthetique


def charger(scene):
    verite = synthetique() / scene / "verite"
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    return verite, desc


def leds_scene(desc):
    L = desc["leds"]
    return {"position": np.array(L["position_cam"]), "axe": np.array(L["axe_cam"]), "mu": np.array(L["mu"]),
            "I0": np.array(L["puissance"]) / (4 * np.pi * desc["exposition"]["k"])}


class Cam:
    def __init__(self, desc):
        c = desc["camera"]
        self.R = np.array([p["R"] for p in desc["poses"]])
        self.C = np.array([p["C"] for p in desc["poses"]])
        self.largeur, self.hauteur = c["largeur"], c["hauteur"]
        self.f = c["focale_mm"] * self.largeur / c["capteur_mm"]
        self.cx = self.largeur / 2 - c["shift_x"] * self.largeur - 0.5
        self.cy = self.hauteur / 2 + c["shift_y"] * self.largeur - 0.5


def rayons_pixels(cam, k, px, py):
    d = np.c_[(px - cam.cx) / cam.f, (py - cam.cy) / cam.f, np.ones(len(px))] @ cam.R[k].T
    return normer(d)


def verite_pose(brut, k):
    parts = lire_exr(brut / f"pose_{k:02d}" / "verite.exr")
    return {nom.split(".")[0]: v for nom, v in parts.items()}


def cache_par_plateau(desc, cam, leds, k, P):
    """Vrai si le segment du point à la LED traverse le disque du plateau. Forme [P, 30]."""
    c0, haut, rayon = np.array(desc["plateau"]["centre"]), np.array(desc["plateau"]["axe"]), desc["plateau"]["rayon"]
    S = cam.C[k] + leds["position"] @ cam.R[k].T
    hp, hs = (P - c0) @ haut, (S - c0) @ haut
    t = hp[:, None] / np.where(hp[:, None] - hs[None] != 0, hp[:, None] - hs[None], np.inf)
    X = P[:, None] + t[..., None] * (S[None] - P[:, None])
    r = X - c0
    r -= (r @ haut)[..., None] * haut
    return (hs[None] < 0) & (hp[:, None] > 0) & (np.linalg.norm(r, axis=-1) < rayon)


def radiometrie(scene, brut, poses):
    """Sphère mate : pixels contre albédo/π k couleur Σ E n·l, LED par LED, hémisphère haut seulement."""
    verite, desc = charger(scene)
    g = np.load(verite / "geometrie.npz")
    centre = g["sommets"].mean(0)
    rayon = np.linalg.norm(g["sommets"] - centre, axis=1).mean()
    haut = np.array(desc["plateau"]["axe"])
    rho = 0.5
    k_exp = desc["exposition"]["k"]
    couleur = np.array(desc["leds"]["couleur"])
    cam, leds = Cam(desc), leds_scene(desc)
    rapports = [[] for _ in range(N_LED)]
    for k in poses:
        v = verite_pose(brut, k)
        dedans = binary_erosion(v["objet"] > 0.999, iterations=2)
        py, px = np.nonzero(dedans)
        d = rayons_pixels(cam, k, px.astype(float), py.astype(float))
        oc = cam.C[k] - centre
        b = d @ oc
        disc = b**2 - (oc @ oc - rayon**2)
        t = -b - np.sqrt(np.maximum(disc, 0))
        P = cam.C[k] + t[:, None] * d
        n = normer(P - centre)
        garde = (disc > 0) & (n @ haut > 0.2)
        P, n, px, py = P[garde], n[garde], px[garde], py[garde]
        E, l, _ = eclairement(cam, leds, k, P)
        nl = np.clip((l * n[:, None]).sum(-1), 0, None)
        prevu = k_exp * rho / np.pi * E * nl * ~cache_par_plateau(desc, cam, leds, k, P)
        for j in range(N_LED):
            image = lire_exr(brut / f"pose_{k:02d}" / f"led_{j:02d}.exr")[py, px]
            s = prevu[:, j] > 0.2 * prevu[:, j].max()
            if s.sum() > 50:
                rapports[j].append((image[s].sum(0), (prevu[s, j, None] * couleur).sum(0), s.sum()))
    par_led = np.array([sum(a for a, _, _ in r) / sum(b for _, b, _ in r) for r in rapports if r])
    mesure = sum(a for r in rapports for a, _, _ in r)
    prevu_total = sum(b for r in rapports for _, b, _ in r)
    resultat = {
        "poses": poses,
        "rapport_moyen_par_canal": (mesure / prevu_total).tolist(),
        "rapport_par_led_min_max": [float(par_led.min()), float(par_led.max())],
        "rapport_par_led_ecart_type": float(par_led.mean(1).std()),
        "n_leds": len(par_led),
        "rapport_par_led": par_led.mean(1).round(4).tolist(),
        "n_pixels_led": int(sum(n for r in rapports for _, _, n in r)),
    }
    resultat["ok"] = bool(np.all(np.abs(np.array(resultat["rapport_moyen_par_canal"]) - 1) < 0.01))
    return resultat


def somme(scene, brut, poses):
    ecarts = []
    for k in poses:
        d = brut / f"pose_{k:02d}"
        s = sum(lire_exr(d / f"led_{j:02d}.exr").astype(np.float64) for j in range(N_LED))
        t = lire_exr(d / "toutes.exr").astype(np.float64)
        m = t > 1e-3
        ecarts.append(np.abs(s[m] - t[m]) / t[m])
    e = np.concatenate(ecarts)
    return {"ecart_relatif_median": float(np.median(e)), "ecart_relatif_q99": float(np.percentile(e, 99)),
            "ok": bool(np.percentile(e, 99) < 0.01)}


CONTROLES = {"radiometrie": radiometrie, "somme": somme}


def principal():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scene")
    ap.add_argument("--brut")
    ap.add_argument("--poses", type=int, nargs="*", default=[0])
    ap.add_argument("--controles", nargs="*", default=list(CONTROLES))
    a = ap.parse_args()
    verite, _ = charger(a.scene)
    brut = Path(a.brut) if a.brut else verite / "brut"
    sortie = verite / "controles.json"
    resultats = json.loads(sortie.read_text(encoding="utf-8")) if sortie.exists() else {}
    for nom in a.controles:
        resultats[nom] = CONTROLES[nom](a.scene, brut, a.poses)
        print(nom, json.dumps(resultats[nom], ensure_ascii=False))
    sortie.write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()

"""Scènes d'entraînement sur la géométrie d'objets à segmenter (E056) : leur maillage, leurs caméras et leurs LED sont des entrées, leurs matières sont tirées au
hasard. Ni leurs photos ni leurs étiquettes ne sont lues, et les pièces du maillage ne guident aucun découpage.

python -m labo.trace.objet <dossier> <debut> <n par objet> --objets jeu:objet:tier:poses,... [--part i/n]"""

import argparse
import json
import math
import random
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.garde import GARDE_VERITE
from affinite_contexte.lecture import charger_scene, choisir_vues, lire_ply, racine
from affinite_contexte.maillages import FormeGardee
from labo.photos import choisir_par_reflet
from labo.trace.fabriquer import decouper, habiller_geometrie


def objet(jeu, nom, tier):
    """Géométrie et dispositif, tournés pour que la verticale du support soit z."""
    s = charger_scene(jeu, nom, tier)
    v, f = lire_ply(racine() / jeu / nom / "gt/gt.ply")
    z = s.haut
    x = np.cross([0.0, 1.0, 0.0] if abs(z[1]) < 0.9 else [1.0, 0.0, 0.0], z)
    x /= np.linalg.norm(x)
    Q = np.stack([x, np.cross(z, x), z])
    v = v.astype(np.float64) @ Q.T
    aire = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    f = f[aire > 1e-10]
    return s, v, f, Q


def simplifier(v, f, faces=400_000):
    """Un maillage à relief fin ou scanné compte des millions de faces : inutile pour poser des matières."""
    if len(f) <= faces:
        return v, f
    import trimesh

    m = trimesh.Trimesh(v, f, process=True).simplify_quadric_decimation(face_count=faces)
    return np.asarray(m.vertices, float), np.asarray(m.faces)


def normales(v, f, angle=35.0):
    """Normales lisses, sauf aux arêtes vives : un sommet se dédouble entre faces qui tournent de plus de `angle` degrés."""
    from affinite_contexte.maillages import accorder

    g = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n, f[:, k], g)
    n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-20)
    return accorder(v, f, n, angle)[:3]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("debut", type=int)
    p.add_argument("n", type=int)
    p.add_argument("--objets", required=True)
    p.add_argument("--part", default="0/1")
    a = p.parse_args()
    i, parts = map(int, a.part.split("/"))
    torch.set_num_threads(1 if parts > 1 else 8)
    a.sortie.mkdir(parents=True, exist_ok=True)
    with GARDE_VERITE:
        for r, o in enumerate(a.objets.split(",")):
            jeu, nom, tier, poses = o.split(":")
            poses = [int(k) for k in poses.split("+")]
            s, v, f, Q = objet(jeu, nom, tier)
            v, f = simplifier(v, f)
            v, f, nn = normales(v, f)
            toutes, vues = list(s.poses), {}
            for k in poses:
                s.poses = toutes
                vues[k] = choisir_par_reflet(s, k, 8) if len(toutes) > 8 else choisir_vues(s, k, 8)
            taille = float(np.linalg.norm(v - (v.min(0) + v.max(0)) / 2, axis=1).max()) / 1.25
            v, f, nn, piece = decouper(v, f, nn, np.zeros(len(f), int), max(0.9, taille / 60))
            forme = FormeGardee(taille, 1)
            for j in range(a.n):
                n = a.debut + r * a.n + j
                if n % parts != i or (a.sortie / f"{n:05d}").exists():
                    continue
                alea = random.Random(f"objet {n}")
                ks = vues[poses[j % len(poses)]]
                R, C = np.stack([Q @ s.R[k] for k in ks]), np.stack([Q @ s.C[k] for k in ks])
                cadres = []
                for Rk, Ck in zip(R, C):
                    q = (v - Ck) @ Rk
                    u = s.f * q[:, :2] / q[:, 2:] + [s.cx, s.cy]
                    (x0, y0), (x1, y1) = np.floor(u.min(0)).astype(int) - 8, np.ceil(u.max(0)).astype(int) + 9
                    cadres.append([int(max(x0, 0)), int(max(y0, 0)), int(min(x1, s.largeur)), int(min(y1, s.hauteur))])
                disp = {"R": R, "C": C, "focale": s.f, "led_pos": s.leds["pos"], "led_axe": s.leds["axe"], "mu": s.leds["mu"], "I0": s.leds["I0"],
                        "taille_image": [s.largeur, s.hauteur], "centre_image": [s.cx, s.cy], "cadres": cadres,
                        "support": {"z": float(v[:, 2].min()), "rayon": 350.0, "albedo": math.exp(alea.uniform(math.log(0.015), math.log(0.08)))}}
                cote = max(max(x1 - x0, y1 - y0) for x0, y0, x1, y1 in cadres)
                desc, geo = habiller_geometrie(n, v, f, nn, piece, forme, nom, disp, alea, cote, False, alea.random() < 0.45, 0.5)
                d = a.sortie / f"{n:05d}"
                d.mkdir(parents=True)
                np.savez(d / "geo.npz", **geo)
                (d / "scene.tmp").write_text(json.dumps(desc))
                (d / "scene.tmp").rename(d / "scene.json")
                print(n, nom, "faces", len(f), "K", len(desc["mats"]), flush=True)
    assert GARDE_VERITE.verite_open_count == 0

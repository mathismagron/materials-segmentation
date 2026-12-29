"""La carte finale posée sur le maillage : une matière par face, un nuage coloré, et de quoi la donner à une autre méthode (DyNSR).

    python -m labo.reel.surface_pleine <dossier 3d des cartes> <sortie> --lot jeu:tier:objet [--faces_max 400000] [--points 300000]

Chaque face prend la matière la plus lue sur les vues qui la voient (`labo.reel.noter.voter_points`, au centre de la face). Une face jamais vue prend celle de la face vue la plus proche. Aucune vérité n'est lue.
Écrit `<objet>_matieres.npz` (`materiau_faces` à partir de 1, `vue` : la face a été vue, `accord` : part des vues d'accord) et `<objet>_matieres.ply`, un nuage de points coloré à ouvrir dans MeshLab ou Blender.
"""

import argparse
import re
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

TEINTES = np.array([(230, 60, 60), (60, 180, 75), (70, 110, 255), (255, 200, 40), (190, 80, 210), (60, 210, 220), (250, 140, 40), (150, 100, 60), (255, 170, 200), (150, 220, 130), (120, 90, 200), (0, 120, 120), (200, 200, 120), (240, 240, 240)], np.uint8)


def lire_vues(scene, cartes, P, N, bloc=2_000_000):
    """Votes [n, K] des vues pour chaque point. `cartes` : {pose: étiquettes pleines à partir de 1}."""
    K = max(int(c.max()) for c in cartes.values()) + 1
    votes = np.zeros((len(P), K), np.uint8)
    for pose, c in cartes.items():
        m = scene.masque(pose)
        for a in range(0, len(P), bloc):
            p, n = P[a:a + bloc], N[a:a + bloc]
            x, y, z = scene.projeter(pose, p)
            vers = scene.C[pose] - p
            d = np.linalg.norm(vers, axis=1)
            vers = vers / d[:, None]
            x, y = np.nan_to_num(np.rint(x), nan=-1).astype(np.int64), np.nan_to_num(np.rint(y), nan=-1).astype(np.int64)
            i = np.flatnonzero((z > 0) & (np.abs((vers * n).sum(1)) > 0.15) & (x >= 0) & (x < m.shape[1]) & (y >= 0) & (y < m.shape[0]))
            i = i[m[y[i], x[i]]]
            i = i[~scene.rayons.occulte(p[i] + 0.2 * vers[i], vers[i], d[i] - 0.5)]
            e = c[y[i], x[i]]
            np.add.at(votes, (a + i[e > 0], e[e > 0]), 1)
    votes[:, 0] = 0
    return votes


def decider(votes, P):
    """Matière de chaque point, s'il a été vu, et part des vues d'accord."""
    n = votes.sum(1, dtype=np.int64)
    vue, e = n > 0, votes.argmax(1)
    if (~vue).any() and vue.any():
        e[~vue] = e[vue][cKDTree(P[vue]).query(P[~vue])[1]]
    return e.astype(np.uint8), vue, (votes.max(1) / np.maximum(n, 1)).astype(np.float32)


def ecrire_nuage(chemin, P, couleurs):
    t = np.zeros(len(P), [("p", "<f4", 3), ("c", "u1", 3)])
    t["p"], t["c"] = P, couleurs
    tete = f"ply\nformat binary_little_endian 1.0\nelement vertex {len(P)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n"
    chemin.write_bytes(tete.encode() + t.tobytes())


def principal():
    from affinite_contexte.lecture import charger_scene
    from labo.reel.noter import carte_pleine

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cartes", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--lot", required=True, help="jeu:tier:objet")
    p.add_argument("--faces_max", type=int, default=0, help="n'écrit que ce nombre de faces, tirées au hasard (0 : toutes)")
    p.add_argument("--points", type=int, default=300_000)
    a = p.parse_args()
    jeu, tier, objet = a.lot.split(":")
    scene = charger_scene(jeu, objet, tier)
    cartes = {int(re.search(r"_p(\d+)_v", f.name).group(1)): f for f in sorted(a.cartes.glob(f"{objet}_*_v8.npz"))}
    cartes = {k: carte_pleine(f, scene.masque(k).shape)[0] for k, f in cartes.items()}
    s, f = scene.rayons.sommets, scene.rayons.faces
    qui = np.arange(len(f)) if not a.faces_max or len(f) <= a.faces_max else np.sort(np.random.default_rng(0).choice(len(f), a.faces_max, replace=False))
    P = s[f[qui]].mean(1).astype(np.float64)
    e, vue, accord = decider(lire_vues(scene, cartes, P, scene.rayons.normales(qui)), P)
    a.sortie.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(a.sortie / f"{objet}_matieres.npz", materiau_faces=e, faces=qui.astype(np.int64), vue=vue, accord=accord)
    i = np.random.default_rng(1).choice(len(P), min(a.points, len(P)), replace=False)
    ecrire_nuage(a.sortie / f"{objet}_matieres.ply", P[i], TEINTES[(e[i].astype(int) - 1) % len(TEINTES)])
    print(f"{objet} : {len(qui)} faces, {len(np.unique(e))} matières, {vue.mean():.1%} vues, accord moyen {accord[vue].mean():.3f}", flush=True)


if __name__ == "__main__":
    principal()

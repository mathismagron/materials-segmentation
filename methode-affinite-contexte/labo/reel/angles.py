"""E096 : le reflet de chaque matière d'un objet de Bonn est-il seulement photographié ? Angle entre la normale et le demi-vecteur le plus proche, sans les ombres.

    python -m labo.reel.angles <dossier de l'objet> [--voisines 8]

Un lobe poli ne s'étend que sur un ou deux degrés : au-delà, sa force et sa largeur ne se mesurent pas.
"""

import argparse
import json
from pathlib import Path

import numpy as np

SANS = 90.0  # face non éclairée ou non vue


def ecarts(P, N, C, L):
    """Angle au miroir le plus proche, en degrés, de chaque point pour une caméra `C` et ses lampes `L`."""
    unite = lambda x: x / np.linalg.norm(x, axis=-1, keepdims=True)
    V, l = unite(C - P), unite(L[None] - P[:, None])
    a = np.degrees(np.arccos(np.clip((unite(l + V[:, None]) * N[:, None]).sum(2), -1, 1)))
    a[(l * N[:, None]).sum(2) < 0.1] = SANS
    a[(V * N).sum(1) < 0.2] = SANS
    return a.min(1)


def principal():
    import trimesh

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("objet", type=Path)
    p.add_argument("--voisines", type=int, default=8)
    a = p.parse_args()
    o = json.loads((a.objet / "objet.json").read_text(encoding="utf-8"))
    m, f = trimesh.load(a.objet / o["maillage"], process=False), np.load(a.objet / "verite" / "materiau_faces.npy")
    noms = [x["nom"] for x in json.loads((a.objet / "verite" / "materiaux.json").read_text(encoding="utf-8"))["materiaux"]]
    alea, C = np.random.default_rng(0), np.array([q["C"] for q in o["poses"]], float)
    pres = np.argsort(np.linalg.norm(C[:, None] - C[None], axis=2), 1)[:, :a.voisines]
    for k, nom in enumerate(noms, 1):
        i = np.nonzero(f == k)[0]
        i = alea.choice(i, 3000, p=m.area_faces[i] / m.area_faces[i].sum())
        H = np.stack([ecarts(m.triangles_center[i], m.face_normals[i], c, np.array(q["lumieres"])) for c, q in zip(C, o["poses"])], 1)
        groupe = np.concatenate([H[H[:, r] < SANS][:, w].min(1) for r, w in enumerate(pres)])
        dire = lambda x: "/".join(f"{v:.1f}" for v in np.percentile(x, [25, 50, 75]))
        print(f"{nom:20s} une pose {dire(H[H < SANS]):16s} {a.voisines} poses {dire(groupe):16s} toutes {dire(H.min(1)):16s} part au-delà de 5° à {a.voisines} poses {np.mean(groupe > 5):.2f}")


if __name__ == "__main__":
    principal()

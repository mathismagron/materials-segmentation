"""Part de la surface visible qui peut être mesurée à moins de 7 et 12 degrés du reflet (E020).

Géométrie seule, avec ombres : maillage, caméras et LED, ni image ni vérité. Compare les huit vues du réseau, huit vues choisies une
à une pour couvrir le plus de surface nouvelle, et toutes les poses.

`python outils/diagnostics/couverture_reflets.py validation-d4-s11-s14 d4 s11_camera_cinema 0 20 40 60`
"""

import argparse

import numpy as np

from hybride_unifie.gnn.geometrie import (
    _occultes_distance, charger_scene, lancer_pixels_pose, lisser_normales_aretes, normer, selectionner_poses, visibles,
)


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("jeu")
    a.add_argument("tier")
    a.add_argument("scene")
    a.add_argument("poses", type=int, nargs="+")
    a.add_argument("--points", type=int, default=2500)
    a = a.parse_args()
    sc = charger_scene(a.scene, a.tier, a.jeu)
    toutes = range(len(sc.C))
    for cible in a.poses:
        g = lancer_pixels_pose(sc, cible)
        q = np.random.default_rng(0).permutation(len(g["points"]))[: a.points]
        P, ng = g["points"][q], g["normales"][q]
        n = lisser_normales_aretes(sc, g["points"], g["normales"])[q]
        vu = np.zeros((len(toutes), len(q), 2), bool)
        for k in toutes:
            i = np.flatnonzero(visibles(sc, k, P, n, ng)[0])
            if len(i) == 0:
                continue
            v = normer(sc.C[k] - P[i])
            l = (sc.C[k] + sc.led_pos @ sc.R[k].T)[None] - P[i][:, None]
            d = np.linalg.norm(l, axis=-1)
            l /= d[..., None]
            theta = np.degrees(np.arccos(np.clip((normer(l + v[:, None]) * n[i][:, None]).sum(-1), -1, 1)))
            ok = ((l * n[i][:, None]).sum(-1) > 0.2) & ((n[i] * v).sum(-1)[:, None] > 0.15) & ~sc.exclues[k] & (theta < 12)
            r, c = np.nonzero(ok)
            cache = _occultes_distance(sc, P[i][r], ng[i][r], l[r, c], d[r, c])
            ok[r[cache], c[cache]] = False
            vu[k, i, 0], vu[k, i, 1] = (ok & (theta < 7)).any(1), ok.any(1)
        choix = [cible]
        while len(choix) < 8:
            deja = vu[choix, :, 0].any(0)
            choix.append(max((k for k in toutes if k not in choix), key=lambda k: (vu[k, :, 0] & ~deja).sum()))
        part = {nom: vu[list(s)].any(0).mean(0).round(2) for nom, s in
                (("8 vues du réseau", selectionner_poses(sc, cible, 8)), ("8 vues par reflets", choix), ("toutes", toutes))}
        print(f"{a.scene} p{cible}", "  ".join(f"{k} {x[0]:.2f} / {x[1]:.2f}" for k, x in part.items()), "choix", choix, flush=True)


if __name__ == "__main__":
    main()

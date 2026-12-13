"""Piège 8 : une scène déjà finalisée dont le maillage donné à la méthode (`gt/gt.ply`) est dégradé.

Les images, masques, caméras et la vérité sont des liens physiques vers la scène source, sans nouveau rendu.
`verite/maillage_exact.ply` et `gt/gt_pcd.npy` restent exacts. Écrit `verite/degradation.json`.
"""

import argparse
import json
import os
import shutil

import fast_simplification
import numpy as np
import trimesh

from banc.commun import synthetique
from banc.scenes import bruit_3d

AMPLITUDE_BRUIT_MM = 0.085

VARIANTES = {
    "bruite": "sommets déplacés le long de la normale par un bruit lisse (longueurs d'onde 3 et 6 mm) d'écart type "
              "0,085 mm, soit environ 5 degrés d'erreur de normale",
    "lisse": "maillage décimé à 3 % des faces puis lissé (Taubin, 10 itérations), comme une reconstruction grossière",
}


def lier(source, cible):
    for chemin in source.rglob("*"):
        if chemin.is_dir():
            continue
        relatif = chemin.relative_to(source)
        if relatif.parts[0] == "brut" or relatif.parts[:2] == ("gt", "gt.ply"):
            continue
        destination = cible / relatif
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            destination.unlink()
        os.link(chemin, destination)


def degrader(maillage, variante, graine):
    if variante == "bruite":
        hauteur = AMPLITUDE_BRUIT_MM * bruit_3d(np.asarray(maillage.vertices), graine, longueurs=(3.0, 6.0))
        v = maillage.vertices + maillage.vertex_normals * hauteur[:, None]
        return trimesh.Trimesh(v, maillage.faces, process=False)
    v, f = fast_simplification.simplify(np.asarray(maillage.vertices, np.float32), np.asarray(maillage.faces),
                                        target_reduction=0.97)
    m = trimesh.Trimesh(v, f, process=True)
    trimesh.smoothing.filter_taubin(m, iterations=10)
    return m


def ecarts(exact, degrade, graine):
    points = trimesh.sample.sample_surface(degrade, 50000, seed=graine)[0]
    _, distance, faces = trimesh.proximity.closest_point(exact, points)
    _, _, faces_d = trimesh.proximity.closest_point(degrade, points)
    angle = np.degrees(np.arccos(np.clip((exact.face_normals[faces] * degrade.face_normals[faces_d]).sum(1), -1, 1)))
    return {"distance_mm_mediane": float(np.median(distance)), "distance_mm_q99": float(np.percentile(distance, 99)),
            "angle_normale_deg_median": float(np.median(angle)), "angle_normale_deg_q90": float(np.percentile(angle, 90))}


def principal(source, variante, graine=8):
    nom = f"s08_{source.split('_')[0]}_{variante}"
    dossier_source, dossier = synthetique() / source, synthetique() / nom
    if dossier.exists():
        shutil.rmtree(dossier)
    lier(dossier_source, dossier)
    exact = trimesh.load(dossier_source / "verite" / "maillage_exact.ply", process=False)
    degrade = degrader(exact, variante, graine)
    degrade.export(dossier / "gt" / "gt.ply")
    info = {"source": source, "variante": variante, "description": VARIANTES[variante], "graine": graine,
            "faces_exactes": len(exact.faces), "faces_donnees": len(degrade.faces), **ecarts(exact, degrade, graine)}
    (dossier / "verite" / "degradation.json").write_text(json.dumps(info, indent=1, ensure_ascii=False),
                                                       encoding="utf-8")
    chemin = synthetique() / "docs" / "mvps_led_exclusions.json"
    exclusions = json.loads(chemin.read_text(encoding="utf-8"))
    exclusions["per_object"]["objects"][nom] = exclusions["per_object"]["objects"].get(source, {})
    chemin.write_text(json.dumps(exclusions, indent=1, ensure_ascii=False), encoding="utf-8")
    print(nom, json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source")
    ap.add_argument("variante", choices=sorted(VARIANTES))
    a = ap.parse_args()
    principal(a.source, a.variante)

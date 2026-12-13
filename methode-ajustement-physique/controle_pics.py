"""E018. Diagnostic des sphères du banc, sans extraction ni lecture des cartes de réflectance.

Ce contrôle indépendant utilise NumPy et OpenCV avec EXR pour décoder les deux moitiés en mémoire.
Les masques et les étiquettes ne servent pas à chercher les pics.
"""
import argparse
import io
import json
import os
import tarfile
from pathlib import Path

import numpy as np

SCENES = ("s00_sphere_mate", "s00_sphere_brillante", "s01_sphere_coupee")


def unitaire(x):
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def sphere(archive, nom):
    chemin = f"banc/{nom}/verite/"
    desc = json.load(archive.extractfile(chemin + "scene.json"))
    with np.load(io.BytesIO(archive.extractfile(chemin + "geometrie.npz").read()), allow_pickle=False) as g:
        v = g["sommets"]
        centre = (v.max(0) + v.min(0)) / 2
        rayons = np.linalg.norm(v - centre, axis=1)
        if np.ptp(rayons) > 0.1:
            raise ValueError("Géométrie non sphérique")
        coupe = None
        if nom == "s01_sphere_coupee":
            # Plan de vérité réservé au bilan. Son axe pointe vers le matériau d'indice 1.
            f, m = g["faces"], g["materiau_face"].ravel()
            bord = np.intersect1d(f[m == 0], f[m == 1])
            _, _, vt = np.linalg.svd(v[bord] - centre, full_matrices=False)
            axe = vt[-1]
            coupe = axe * np.sign((v[f[m == 1]].mean((0, 1)) - centre) @ axe)
            if np.max(np.abs((v[bord] - centre) @ coupe)) > 0.1:
                raise ValueError("Coupe non plane")
    return desc, centre, float(np.median(rayons)), coupe


def positions(desc, k, centre, rayon):
    """Point de la sphère dont la normale bissecte les directions vers caméra et LED proches."""
    pose, c = desc["poses"][k], desc["camera"]
    R, C = np.array(pose["R"]), np.array(pose["C"])
    leds = C + np.array(desc["leds"]["position_cam"]) @ R.T
    p = centre
    for _ in range(12):
        h = unitaire(unitaire(C - p) + unitaire(leds - p))
        p = centre + rayon * h
    if np.max(np.abs(h - unitaire(unitaire(C - p) + unitaire(leds - p)))) > 1e-8:
        raise ValueError("Position du reflet non convergée")
    w = c["largeur"]
    focale = c["focale_mm"] * w / c["capteur_mm"]
    origine = [(w-1)/2 - w*c["shift_x"], (c["hauteur"]-1)/2 + w*c["shift_y"]]
    local = (p - C) @ R
    return p, origine + focale * local[:, :2] / local[:, 2:]


def mesurer(rendus, pose, led, xy):
    import cv2

    x, y = np.rint(xy).astype(int)
    dy, dx = np.mgrid[-8:9, -8:9]
    r2 = (x + dx - xy[0])**2 + (y + dy - xy[1])**2
    profils = []
    for prefixe in ("", "b/"):
        chemin = f"brut/pose_{pose:02d}/{prefixe}led_{led:02d}.exr"
        buf = np.frombuffer(rendus.extractfile(chemin).read(), np.uint8)
        image = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
        if image is None or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError(f"Image RVB illisible dans {chemin}")
        patch = image[y-8:y+9, x-8:x+9].mean(axis=-1, dtype=np.float64)
        if patch.shape != (17, 17) or not np.isfinite(patch).all():
            raise ValueError(f"Fenêtre invalide dans {chemin}")
        fond = np.median(patch[(r2 >= 25) & (r2 <= 64)])
        if fond <= 0:
            return None
        profils.append(patch / fond)
    commun = np.minimum(*profils)
    score = float(commun[r2 <= 4].max())
    moyenne = np.mean(profils, axis=0)
    seuil = 1 + (moyenne[r2 <= 4].max() - 1) / 2
    aire = int(((r2 <= 16) & (moyenne >= seuil)).sum()) if score >= 3 else None
    return {"rapport": score, "aire_mi_hauteur": aire}


def bilan(lignes):
    valides = [x for x in lignes if "rapport" in x]
    pics = [x for x in valides if x["rapport"] >= 3]
    return {
        "couples": len(lignes), "fond_nul": len(lignes) - len(valides), "pics": len(pics),
        "rapport_p10_mediane_p90": (np.percentile([x["rapport"] for x in valides], [10, 50, 90])
                                    .round(3).tolist() if valides else None),
        "aire_mediane_pics": float(np.median([x["aire_mi_hauteur"] for x in pics])) if pics else None,
    }


def analyser(racine, nom):
    with tarfile.open(racine / "cluster/banc.tar") as entrees:
        desc, centre, rayon, coupe = sphere(entrees, nom)
    lignes = []
    with tarfile.open(racine / "synthetic/cluster" / (nom + ".tar")) as rendus:
        for k in range(0, len(desc["poses"]), 7):
            meta = [json.load(rendus.extractfile(f"brut/pose_{k:02d}/{s}fait")) for s in ("", "b/")]
            if meta[0]["graine"] == meta[1]["graine"] or sum(m["echantillons"] for m in meta) != desc["echantillons"]:
                raise ValueError(f"Demi-rendus incohérents pour la pose {k}")
            points, pixels = positions(desc, k, centre, rayon)
            for j, (p, xy) in enumerate(zip(points, pixels)):
                mesure = mesurer(rendus, k, j, xy)
                cle = "sphere"
                if coupe is not None:
                    d = (p - centre) @ coupe
                    cle = "bord" if abs(d) < 6 else "brillant" if d > 0 else "mat"
                lignes.append({"pose": k, "led": j, "zone": cle, **(mesure or {})})
    stats = {z: bilan([x for x in lignes if x["zone"] == z]) for z in sorted({x["zone"] for x in lignes})}
    sortie = Path("runs/E018_controle_pics")
    sortie.mkdir(exist_ok=True, parents=True)
    (sortie / f"{nom}.json").write_text(json.dumps({"bilan": stats, "mesures": lignes}, indent=2), encoding="utf-8")
    print(nom, stats, flush=True)


if __name__ == "__main__":
    os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenes", nargs="+", choices=SCENES)
    for scene in ap.parse_args().scenes:
        analyser(Path(os.environ["MATERIALS_SEG_DATA"]), scene)

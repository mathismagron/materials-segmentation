"""Met une scène rendue au format de MARTINE : images bruitées, images noires, masques, caméras, maillage, vérité.

Lit `verite/brut/` (sortie de `blender/rendre.py`) et écrit `mvps/<tier>/`, `gt/` et les cartes de vérité par pose
(`verite/<tier>/pose_KK/` pour les scènes rangées par résolution, `verite/pose_KK/` pour les 12 scènes d8 d'origine).
"""

import argparse
import json
import shutil
from concurrent.futures import ProcessPoolExecutor

import matplotlib.image as mpimg
import numpy as np
import trimesh
from scipy.ndimage import uniform_filter, distance_transform_edt

from banc.commun import (N_LED, OBJET_MODELE, bruit_tier, dossier_vue, ecrire_exr, intrinseques_tier, lire_exr,
                         lire_sfm, marge_fond, martine, synthetique)
from banc.verifier import rayons_pixels, verite_pose

N_POINTS_GT = 1_000_000


def ecrire_png(chemin, image):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    mpimg.imsave(chemin, image, cmap="gray", vmin=0, vmax=255)


def ecrire_png_gris(chemin, image):
    from PIL import Image
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image.astype(np.uint8), mode="L").save(chemin)


def sfm_synthetique(n_poses, tier="d8"):
    """Le sfm.json de rock en d8, passé à `tier` et réduit à ce que lisent les méthodes : une vue par image, les
    poses, la caméra."""
    sfm = json.loads((martine() / OBJET_MODELE / "mvps" / "d8" / "sfm.json").read_text(encoding="utf-8"))
    if tier != "d8":
        sfm["intrinsics"] = [intrinseques_tier(i, tier) for i in sfm["intrinsics"]]
    vues = {}
    for v in sfm["views"]:
        k = int(v["path"].split("pose_")[1][:2])
        vues.setdefault(k, v)
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == vues[0]["intrinsicId"])
    intr = {c: intr[c] for c in ("intrinsicId", "width", "height", "sensorWidth", "sensorHeight", "type",
                                 "focalLength", "pixelRatio", "principalPoint", "distortionParams",
                                 "distortionType", "undistortionType", "locked") if c in intr}
    poses = {p["poseId"]: p for p in sfm["poses"]}
    views = []
    for k in range(n_poses):
        for j in range(N_LED):
            views.append({"viewId": str(100000 + k * 100 + j), "poseId": vues[k]["poseId"],
                          "intrinsicId": intr["intrinsicId"], "path": f"images/pose_{k:02d}/lighting_{j:02d}.exr",
                          "width": intr["width"], "height": intr["height"]})
    return {"version": sfm["version"], "intrinsics": [intr], "views": views,
            "poses": [poses[vues[k]["poseId"]] for k in range(n_poses)],
            "note": f"banc de synthèse : caméras de martine/rock/mvps/d8 passées en {tier}, maillage dans "
                    "W = diag(1, -1, -1) fois ce repère"}


def images_noires(images, noire, masque):
    """Règle de MARTINE : p99 de (image − noire) dans le masque sous 2 % de la médiane des 30 LED de la pose."""
    p99 = np.array([np.percentile((im - noire)[masque], 99) for im in images])
    return np.flatnonzero(p99 < 0.02 * np.median(p99))


FENETRE_VARIANCE = 5


def image_rendue(d, moitie_b, j, sl=np.s_[:, :]):
    """Image propre d'une LED et variance du bruit de rendu par pixel. Avec deux moitiés rendues à deux graines,
    l'image est leur moyenne et ((A - B) / 2)², moyenné sur 5 × 5 pixels, estime la variance de cette moyenne."""
    A = np.maximum(lire_exr(d / f"led_{j:02d}.exr")[sl].astype(np.float64), 0)
    if moitie_b is None:
        return A, np.zeros_like(A)
    B = np.maximum(lire_exr(moitie_b / f"led_{j:02d}.exr")[sl].astype(np.float64), 0)
    variance = uniform_filter(((A - B) / 2) ** 2, (FENETRE_VARIANCE, FENETRE_VARIANCE, 1))
    return (A + B) / 2, variance


def variance_ajoutee(propre, variance_rendu, a, b):
    """Bruit de capteur à ajouter pour que le bruit total (rendu et capteur) vaille celui de MARTINE, a + b I."""
    return np.maximum(a + b * propre - variance_rendu, 0)


def finaliser_pose(nom, k):
    """Une pose : images bruitées, image noire, masque et vérité. Renvoie les LED dont l'image est noire."""
    dossier = synthetique() / nom
    verite = dossier / "verite"
    brut = verite / "brut"
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    reglages = json.loads((synthetique() / "sources" / "reglages_martine.json").read_text(encoding="utf-8"))
    tier = desc.get("tier", "d8")
    bruit = bruit_tier(reglages, tier)
    a, b, o = np.array(bruit["a"]), np.array(bruit["b"]), np.array(bruit["decalage_noir"])
    mvps = dossier / "mvps" / tier
    d = brut / f"pose_{k:02d}"
    if not (d / "fait").exists():
        raise FileNotFoundError(f"pose {k:02d} non rendue : {d}")
    v = verite_pose(brut, k)
    masque = v["objet"] > 0.5
    zone = distance_transform_edt(~masque) <= marge_fond(tier)
    hasard = np.random.default_rng([desc["graine"], k])
    noire = np.where(zone[..., None], o + hasard.normal(size=zone.shape + (3,)) * np.sqrt(a), 0.0)
    noire = np.clip(noire, 0, 1).astype(np.float32)
    ecrire_exr(mvps / "dark" / f"pose_{k:02d}.exr", noire)
    images = []
    moitie_b = d / "b" if (d / "b" / "fait").exists() else None
    ys, xs = np.nonzero(zone)
    sl = np.s_[max(ys.min() - 3, 0):ys.max() + 4, max(xs.min() - 3, 0):xs.max() + 4]
    for j in range(N_LED):
        propre, variance_rendu = image_rendue(d, moitie_b, j, sl)
        bruit = hasard.normal(size=propre.shape) * np.sqrt(variance_ajoutee(propre, variance_rendu, a, b))
        image = np.zeros(zone.shape + (3,), np.float32)
        image[sl] = np.where(zone[sl][..., None], np.clip(propre + o + bruit, 0, 1), 0.0)
        ecrire_exr(mvps / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr", image)
        images.append(image)
    ecrire_png_gris(mvps / "masks" / f"pose_{k:02d}.png", masque * 255)

    p = dossier_vue(verite, desc, k)
    identifiant = np.rint(v["materiau"]).astype(np.uint8)
    ecrire_png_gris(p / "materiau.png", identifiant)
    voisins = [np.roll(np.roll(identifiant, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
    pur = np.all([x == identifiant for x in voisins], 0) & (identifiant > 0)
    ecrire_png_gris(p / "purete.png", pur * 255)
    ecrire_exr(p / "albedo.exr", v["albedo"][..., :3])
    ecrire_exr(p / "rugosite.exr", v["rugosite"])
    ecrire_exr(p / "normale.exr", v["normale"], demi=False)
    profondeur = np.where(v["profondeur"] < 1e9, v["profondeur"], 0)
    ecrire_exr(p / "profondeur.exr", profondeur, demi=False)
    return k, [int(j) for j in images_noires(images, noire, masque)]


def ecrire_materiau_sous_verre(dossier, verite, desc, g, poses):
    """Pour les scènes qui contiennent du verre : écrit `materiau_sous_verre.png` par pose, égal à `materiau.png` hors
    verre et au premier matériau non vitré rencontré le long du rayon droit caméra sur les pixels de verre (0 si rien
    d'opaque derrière). Approximation sans réfraction : juste sur une vitre fine, décalée sur une lentille courbe."""
    verre_ids = [i + 1 for i, m in enumerate(desc["materiaux"]) if m.get("verre")]
    if not verre_ids:
        return
    from PIL import Image
    tier = desc.get("tier", "d8")
    sfm_cam = lire_sfm(dossier / "mvps" / tier / "sfm.json")
    mat_face = g["materiau_face"].astype(np.uint8) + 1
    opaque = ~np.isin(mat_face, verre_ids)
    maillage_opaque = trimesh.Trimesh(g["sommets"], g["faces"][opaque], process=False)
    mat_opaque = mat_face[opaque]
    for k in poses:
        p = dossier_vue(verite, desc, k)
        identifiant = np.asarray(Image.open(p / "materiau.png"), dtype=np.uint8)
        sous = identifiant.copy()
        masque_verre = np.isin(identifiant, verre_ids)
        if masque_verre.any():
            ys, xs = np.nonzero(masque_verre)
            sous[ys, xs] = 0
            d = rayons_pixels(sfm_cam, k, xs.astype(float), ys.astype(float))
            o = np.broadcast_to(sfm_cam.C[k], d.shape)
            i_face, i_rayon = maillage_opaque.ray.intersects_id(o, d, multiple_hits=False)[:2]
            sous[ys[i_rayon], xs[i_rayon]] = mat_opaque[i_face]
        ecrire_png_gris(p / "materiau_sous_verre.png", sous)


def finaliser(nom, supprimer_brut=False, processus=8, poses=None):
    dossier = synthetique() / nom
    verite = dossier / "verite"
    brut = verite / "brut"
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    tier = desc.get("tier", "d8")
    mvps = dossier / "mvps" / tier
    n_poses = len(desc["poses"])
    poses = list(range(n_poses)) if poses is None else poses
    noires_scene = {}
    with ProcessPoolExecutor(processus) as groupe:
        for k, noires in groupe.map(finaliser_pose, [nom] * len(poses), poses):
            for j in noires:
                noires_scene.setdefault(str(j), []).append(k)
    print(f"{len(poses)} poses finalisées", flush=True)

    shutil.copyfile((synthetique() / "sources" / "reglages_martine.json"), verite / "reglages_martine.json")
    sfm = sfm_synthetique(n_poses, tier)
    (mvps / "sfm.json").write_text(json.dumps(sfm, indent=1, ensure_ascii=False), encoding="utf-8")

    g = np.load(verite / "geometrie.npz")
    ecrire_materiau_sous_verre(dossier, verite, desc, g, poses)
    maillage = trimesh.Trimesh(g["sommets"], g["faces"], process=False)
    (dossier / "gt").mkdir(exist_ok=True)
    maillage.export(verite / "maillage_exact.ply")
    if (verite / "maillage_donne.npz").exists():
        donne = np.load(verite / "maillage_donne.npz")
        maillage = trimesh.Trimesh(donne["sommets"], donne["faces"], process=False)
        maillage.export(dossier / "gt" / "gt.ply")
    else:
        shutil.copyfile(verite / "maillage_exact.ply", dossier / "gt" / "gt.ply")
    np.save(verite / "materiau_faces.npy", g["materiau_face"].astype(np.uint8) + 1)
    points, faces = trimesh.sample.sample_surface(maillage, N_POINTS_GT, seed=desc["graine"])[:2]
    np.save(dossier / "gt" / "gt_pcd.npy", np.asarray(points, np.float32))
    np.save(verite / "materiau_pcd.npy", g["materiau_face"][faces].astype(np.uint8) + 1)
    couleurs = g["couleur_face"] if "couleur_face" in g and g["couleur_face"].size else g["couleur_coin"][:, 0]
    np.save(verite / "couleur_pcd.npy", couleurs[faces].astype(np.float16))
    materiaux = {"identifiants": "0 = fond et plateau, k = desc['materiaux'][k - 1]",
                 "materiaux": desc["materiaux"], "piege": desc["piege"], "notes": desc["notes"]}
    (verite / "materiaux.json").write_text(json.dumps(materiaux, indent=1, ensure_ascii=False), encoding="utf-8")

    calibration = synthetique() / "calibration" / "lights"
    calibration.mkdir(parents=True, exist_ok=True)
    for f in ("anisotropic.json", "isotropic.json", "README.md"):
        shutil.copyfile(martine() / "calibration" / "lights" / f, calibration / f)
    exclusions_martine = json.loads((martine() / "docs" / "mvps_led_exclusions.json").read_text(encoding="utf-8"))
    chemin = synthetique() / "docs" / "mvps_led_exclusions.json"
    chemin.parent.mkdir(exist_ok=True)
    exclusions = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {
        "description": "Banc de synthèse : mêmes LED 24 et 25 que MARTINE (all_objects), images noires mesurées "
                       "sur chaque scène avec la règle de MARTINE (per_object).",
        "all_objects": exclusions_martine["all_objects"],
        "per_object": {"rule": exclusions_martine["per_object"]["rule"], "objects": {}},
        "camera_elevation_deg": exclusions_martine["camera_elevation_deg"],
    }
    exclusions["per_object"]["objects"][nom] = {j: sorted(p) for j, p in sorted(noires_scene.items())}
    chemin.write_text(json.dumps(exclusions, indent=1, ensure_ascii=False), encoding="utf-8")
    if supprimer_brut:
        shutil.rmtree(brut)
    print(f"{nom} : images noires {exclusions['per_object']['objects'][nom]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scene")
    ap.add_argument("--supprimer-brut", action="store_true")
    ap.add_argument("--poses", type=int, nargs="*", help="seulement ces poses (essais)")
    ap.add_argument("--processus", type=int, default=8)
    a = ap.parse_args()
    finaliser(a.scene, a.supprimer_brut, a.processus, a.poses)

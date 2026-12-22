"""Un seul graphe de régions pour tout l'objet, segmenté une fois puis reprojeté dans chaque vue (E016).

Les points sont ceux que voient les poses cibles, réunis sur la surface. Chaque région réunit les mesures de toutes les
images. Le réseau et ses seuils sont ceux de `banc_poses`, sans réentraînement. La notation reste dans `banc_poses noter`.
"""

import argparse
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import time

import numpy as np
from scipy.spatial import cKDTree

from hybride_unifie.banc_poses import _jeu_tier, _modele
from hybride_unifie.decision_3d import _en_image, coordonnees
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee


def poses_reparties(centres: np.ndarray, milieu: np.ndarray, n: int, premiere: int = 0) -> list[int]:
    """Poses les plus éloignées les unes des autres autour de l'objet, sans pose cible."""
    d = centres - milieu
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    choisies = [premiere]
    while len(choisies) < min(n, len(d)):
        proche = (d @ d[choisies].T).max(axis=1)
        proche[choisies] = np.inf
        choisies.append(int(proche.argmin()))
    return choisies


def aretes_surface(points: np.ndarray, normales: np.ndarray, pas: float, cos_min: float) -> np.ndarray:
    """Paires de points voisins dont les normales s'accordent."""
    d, j = cKDTree(points).query(points, k=7, distance_upper_bound=1.9 * pas, workers=-1)
    i = np.repeat(np.arange(len(points)), 6)
    j, d = j[:, 1:].ravel(), d[:, 1:].ravel()
    ok = np.isfinite(d)
    a = np.unique(np.sort(np.stack([i[ok], j[ok]], axis=1), axis=1), axis=0)
    return a[(normales[a[:, 0]] * normales[a[:, 1]]).sum(axis=1) >= cos_min]


def construire(jeu: str, objet: str, tier: str, surface: list[int], images: list[int], echelle, cache: Path,
               mode: str = "geo_albedo", recol: str | None = None):
    """Graphe de l'objet et points du graphe. `surface` donne les poses qui définissent les points."""
    from hybride_unifie.gnn.geometrie import charger_scene, lancer_pixels_pose, lisser_normales_aretes, mesures_pose
    from hybride_unifie.gnn.photometrie import charger_regions_npz, construire_regions_depuis_table, sauver_regions_npz
    from hybride_unifie.gnn.types import ConfigPhotometrie

    cle = hashlib.sha256(json.dumps([jeu, objet, tier, surface, images, list(echelle), mode, recol]).encode()).hexdigest()[:16]
    base = cache / f"objet_{objet}_{tier}_{len(images)}im_{cle}"
    fichier_points = base.with_name(base.name + "_points.npz")
    if fichier_points.exists():
        d = charger_regions_npz(base, hash_attendu=cle)
        if d is not None:
            with np.load(fichier_points) as z:
                return d, z["points"], z["normales"]
    with GARDE_VERITE:
        scene = charger_scene(objet, tier=tier, jeu=jeu)
        vues = [lancer_pixels_pose(scene, pose=p) for p in surface]
        pas = float(np.median([v["pas_mm"] for v in vues]))
        pts, ng = (np.concatenate([v[c] for v in vues]) for c in ("points", "normales"))
        _, un = np.unique(np.round(coordonnees(pts, ng, pas)).astype(np.int64), axis=0, return_index=True)
        pts, ng = pts[un], ng[un]
        n = lisser_normales_aretes(scene, pts, ng, rayon=0.25, cos_min=0.85)
        cfg = ConfigPhotometrie(taille_region_mm=1.4 if tier == "d8" else 2.0, mode_decoupage=mode, echelle_rvb=tuple(echelle))
        obs = []
        for k in images:
            idx, t = mesures_pose(scene, k, pts, n, ng, seuil_saturation=cfg.seuil_saturation, recoloration_exr=recol)
            obs.append({"pose": int(k), "idx": idx, "rvb": t["rvb"], "E": t["E"], "nl": t["nl"], "nv": t["nv"],
                        "theta_h": np.degrees(np.arccos(np.clip(t["nh"], -1.0, 1.0))).astype(np.float32),
                        "drapeaux": t["drapeaux"], "led_ids": np.arange(t["rvb"].shape[1]), "l": None})
        aretes = aretes_surface(pts, n, pas, float(cfg.cos_discontinuite))
        # Image fictive, un pixel par point, pour récupérer la région de chaque point.
        cote = math.ceil(math.sqrt(len(pts)))
        hy, hx = np.divmod(np.arange(len(pts)), cote)
        masque = np.zeros((cote, cote), dtype=bool)
        masque[hy, hx] = True
        d = construire_regions_depuis_table(pts, n, aretes, obs, scene.n_leds, pas, cfg, hit_y=hy, hit_x=hx, masque_2d=masque)
        # Le réseau a appris des longueurs comptées en paires de pixels, deux par point.
        d.longueurs_aretes = d.longueurs_aretes * (2.0 * len(pts) / max(len(aretes), 1))
        vu = np.zeros(len(pts), dtype=np.int32)
        for o in obs:
            vu[o["idx"]] += 1
        d.meta.update(jeu=jeu, objet=objet, tier=tier, poses=[int(k) for k in images], surface=[int(k) for k in surface],
                      images_par_point=float(vu.mean()), recoloration_exr=recol)
        if GARDE_VERITE.verite_open_count:
            raise RuntimeError("Lecture de vérité pendant l'extraction")
    cache.mkdir(parents=True, exist_ok=True)
    sauver_regions_npz(d, base, cle)
    np.savez_compressed(fichier_points, points=pts.astype(np.float32), normales=ng.astype(np.float32))
    return d, pts, ng


def segmenter(modele, d, cal: dict) -> tuple[np.ndarray, int]:
    """Groupe de chaque point du graphe, avec les seuils de la chaîne actuelle."""
    from hybride_unifie.gnn.solveur import segmenter_regions
    from hybride_unifie.gnn.types import ConfigSolveur

    cfg = replace(ConfigSolveur(poids_varpro=0.0, raffiner_corridor_px=False),
                  tau_loc=cal["gnn"]["tau_loc"], tau_glob=cal["gnn"]["tau_glob"])
    r = segmenter_regions(modele, d, cfg)
    regions = d.carte_regions[d.masque][: d.meta["n_points"]]
    return r.labels_regions[regions], r.n_groupes


def main() -> None:
    import torch

    from hybride_unifie.gnn.geometrie import charger_scene, lancer_pixels_pose

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, required=True, help="Dossier de `banc_poses`, calibration et cartes par pose")
    p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--cache", type=Path, default=Path("runs/E016/cache"))
    p.add_argument("--poids", type=Path, default=Path("runs/gnn_v45/best.pt"))
    p.add_argument("--scenes", nargs="+", required=True)
    p.add_argument("--images", type=int, nargs="+", help="Poses lues. Sans elles, `--n-images` poses réparties")
    p.add_argument("--n-images", type=int, default=24)
    p.add_argument("--recoloration", choices=("iso", "gains", "noniso3x"))
    p.add_argument("--fils", type=int, default=4)
    args = p.parse_args()
    torch.set_num_threads(args.fils)
    args.sortie.mkdir(parents=True, exist_ok=True)
    cal = json.loads((args.reference / "calibration.json").read_text(encoding="utf-8"))
    modele = _modele(args.poids)
    for objet in args.scenes:
        verifier_scene_autorisee(objet)
        t0 = time.perf_counter()
        fichiers = {int(f.stem.split("__p")[1]): f for f in args.reference.glob(f"{objet}__p*.npz")}
        cibles = sorted(fichiers)
        with np.load(fichiers[cibles[0]]) as z:
            jeu, tier = (str(x) for x in z["source"]) if "source" in z else _jeu_tier(objet)
        with GARDE_VERITE:
            scene = charger_scene(objet, tier=tier, jeu=jeu)
            images = args.images or poses_reparties(scene.C, scene.maillage.vertices.mean(axis=0), args.n_images)
            d, pts, ng = construire(jeu, objet, tier, cibles, images, cal["echelle_rvb"], args.cache, recol=args.recoloration)
            t1 = time.perf_counter()
            lab, k = segmenter(modele, d, cal)
            t2 = time.perf_counter()
            pas = d.meta["pas_mm"]
            arbre = cKDTree(coordonnees(pts, ng, pas))
            for c in cibles:
                v = lancer_pixels_pose(scene, pose=c)
                carte = _en_image(lab[arbre.query(coordonnees(v["points"], v["normales"], pas), workers=-1)[1]], v,
                                  v["masque"].astype(bool))
                with np.load(fichiers[c]) as z:
                    avant = z["carte"]
                np.savez_compressed(args.sortie / f"{objet}__p{c}.npz", carte=carte, fusion=carte, gnn=avant,
                                    physique=avant, masque=v["masque"].astype(bool), source=np.array([jeu, tier]))
            if GARDE_VERITE.verite_open_count:
                raise RuntimeError("Lecture de vérité pendant la prédiction")
        print(json.dumps({"objet": objet, "k": k, "regions": d.n_regions, "images": images,
                          "images_par_point": round(d.meta["images_par_point"], 2), "mesures_s": round(t1 - t0),
                          "segmentation_s": round(t2 - t1)}), flush=True)


if __name__ == "__main__":
    main()

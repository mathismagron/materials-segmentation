# Provenance : vendore en autonomie depuis `methode/reseau-regions` (commit ac55f86 sur base V4.5 7994485, audit PASS).
# Import interne reecrit vers `hybride_unifie.gnn`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Chargement des scenes MARTINE, spheres de calibration et lancer de rayons sans OOM `rtree`.

Conventions verifiees :
- Repere MARTINE / banc synthetique : `W = diag(1, -1, -1)` sur `R` et `C` (`PROJET.md`, `docs/martine.md`).
- Independance au dispositif (P8) : nombre de LED lu dynamiquement depuis `anisotropic.json` (`len(led_pos)`).
- Ombres portees exactes : test vers chaque LED avec borne de distance `t < d_led` ET test du plan plateau.
- Repli sans `embreex` (Vulcan) : lancer par paquets Moller-Trumbore en memoire bornee, jamais `rtree`.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import matplotlib.image as mpimg
import numpy as np
import OpenEXR
import trimesh
from scipy.spatial import cKDTree

from hybride_unifie.gnn.garde import GARDE_VERITE, racine_donnees, verifier_scene_autorisee
from hybride_unifie.recoloration import recolorer_exr

W = np.diag([1.0, -1.0, -1.0])
OMBRE, NL_NEGATIF, SATURE, LED_EXCLUE = 1, 2, 4, 8
DECALAGE_RAYON = 0.05  # mm
RAYON_SPHERE_MM = {"lambertian": 60.5 / 2.0, "specular": 60.2 / 2.0}
FACTEUR_SPHERE = 4


def normer(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def lire_exr(chemin: Path | str) -> np.ndarray:
    GARDE_VERITE.verifier_chemin(chemin)
    return OpenEXR.File(str(chemin)).channels()["RGB"].pixels.astype(np.float32)


# ---------------------------------------------------------------- lancer de rayons (Embree + repli sans rtree)

def _moller_trumbore_pinhole_batch(
    v0: np.ndarray,
    v1: np.ndarray,
    v2: np.ndarray,
    rx: np.ndarray,
    ry: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Intersection rayon-triangle exacte (origine 0, direction `(rx, ry, 1)`)."""
    e1 = v1 - v0
    e2 = v2 - v0
    px = ry * e2[:, 2] - e2[:, 1]
    py = e2[:, 0] - rx * e2[:, 2]
    pz = rx * e2[:, 1] - ry * e2[:, 0]
    det = e1[:, 0] * px + e1[:, 1] * py + e1[:, 2] * pz
    ok = np.abs(det) > 1e-12
    inv_det = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    u_b = -(v0[:, 0] * px + v0[:, 1] * py + v0[:, 2] * pz) * inv_det
    ok &= (u_b >= -1e-6) & (u_b <= 1.0 + 1e-6)
    if not ok.any():
        return ok, np.empty(0, dtype=np.float64)
    qx = -v0[:, 1] * e1[:, 2] + v0[:, 2] * e1[:, 1]
    qy = -v0[:, 2] * e1[:, 0] + v0[:, 0] * e1[:, 2]
    qz = -v0[:, 0] * e1[:, 1] + v0[:, 1] * e1[:, 0]
    v_b = (rx * qx + ry * qy + qz) * inv_det
    ok &= (v_b >= -1e-6) & (u_b + v_b <= 1.0 + 1e-6)
    z_hit = (e2[:, 0] * qx + e2[:, 1] * qy + e2[:, 2] * qz) * inv_det
    ok &= z_hit > 1e-4
    return ok, z_hit


class _RaycasterFallback:
    """Repli en memoire bornee sans `rtree` (Vulcan sans `embreex`), par paquets Moller-Trumbore."""

    def __init__(self, maillage: trimesh.Trimesh) -> None:
        self.verts = np.ascontiguousarray(maillage.vertices, dtype=np.float32)
        self.faces = np.ascontiguousarray(maillage.faces, dtype=np.int32)
        self.face_normals = np.ascontiguousarray(maillage.face_normals, dtype=np.float32)
        v0 = self.verts[self.faces[:, 0]]
        v1 = self.verts[self.faces[:, 1]]
        v2 = self.verts[self.faces[:, 2]]
        self.tri_min = np.minimum(np.minimum(v0, v1), v2)
        self.tri_max = np.maximum(np.maximum(v0, v1), v2)

    def cast_pinhole(
        self,
        R: np.ndarray,
        C: np.ndarray,
        f: float,
        cx: float,
        cy: float,
        masque: np.ndarray,
        face_chunk: int = 300_000,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Lancer stenope exact par projection de boites de triangles et Moller-Trumbore."""
        h, w = masque.shape
        rot32 = np.asarray(R, dtype=np.float32)
        cen32 = np.asarray(C, dtype=np.float32)
        p_cam = (self.verts - cen32[None, :]) @ rot32
        best_z = np.full((h, w), np.inf, dtype=np.float64)
        best_tri = np.full((h, w), -1, dtype=np.int32)
        inv_f = 1.0 / float(f)
        n_faces = len(self.faces)

        for f0 in range(0, n_faces, face_chunk):
            f1 = min(n_faces, f0 + face_chunk)
            fc = self.faces[f0:f1]
            t0 = p_cam[fc[:, 0]]
            t1 = p_cam[fc[:, 1]]
            t2 = p_cam[fc[:, 2]]
            in_front = (t0[:, 2] > 1e-3) & (t1[:, 2] > 1e-3) & (t2[:, 2] > 1e-3)
            if not in_front.any():
                continue
            idx_f = np.flatnonzero(in_front)
            t0, t1, t2 = t0[idx_f], t1[idx_f], t2[idx_f]
            u0 = f * (t0[:, 0] / t0[:, 2]) + cx
            v0p = f * (t0[:, 1] / t0[:, 2]) + cy
            u1 = f * (t1[:, 0] / t1[:, 2]) + cx
            v1p = f * (t1[:, 1] / t1[:, 2]) + cy
            u2 = f * (t2[:, 0] / t2[:, 2]) + cx
            v2p = f * (t2[:, 1] / t2[:, 2]) + cy

            x_lo = np.maximum(np.floor(np.minimum(np.minimum(u0, u1), u2)).astype(np.int32), 0)
            x_hi = np.minimum(np.ceil(np.maximum(np.maximum(u0, u1), u2)).astype(np.int32), w - 1)
            y_lo = np.maximum(np.floor(np.minimum(np.minimum(v0p, v1p), v2p)).astype(np.int32), 0)
            y_hi = np.minimum(np.ceil(np.maximum(np.maximum(v0p, v1p), v2p)).astype(np.int32), h - 1)
            valid = (x_lo <= x_hi) & (y_lo <= y_hi)
            if not valid.any():
                continue
            idx_v = np.flatnonzero(valid)
            nx = (x_hi[idx_v] - x_lo[idx_v] + 1).astype(np.int64)
            ny = (y_hi[idx_v] - y_lo[idx_v] + 1).astype(np.int64)
            area = nx * ny
            # Traite par sous-blocs pour borner la memoire a ~1M paires
            pos = 0
            while pos < len(idx_v):
                cum = np.cumsum(area[pos:])
                end_rel = int(np.searchsorted(cum, 1_000_000, side="right"))
                end_rel = max(end_rel, 1)
                sl = slice(pos, pos + end_rel)
                sub = idx_v[sl]
                counts = area[sl]
                tot = int(counts.sum())
                rep_tri = np.repeat(sub, counts)
                offs = np.arange(tot, dtype=np.int64) - np.repeat(np.cumsum(counts) - counts, counts)
                nxs = np.repeat(nx[sl], counts)
                px = np.repeat(x_lo[sub], counts) + (offs % nxs)
                py = np.repeat(y_lo[sub], counts) + (offs // nxs)
                in_m = masque[py, px]
                if in_m.any():
                    rep_tri, px, py = rep_tri[in_m], px[in_m], py[in_m]
                    rx = (px.astype(np.float64) - cx) * inv_f
                    ry = (py.astype(np.float64) - cy) * inv_f
                    hit, z_hit = _moller_trumbore_pinhole_batch(
                        t0[rep_tri].astype(np.float64),
                        t1[rep_tri].astype(np.float64),
                        t2[rep_tri].astype(np.float64),
                        rx,
                        ry,
                    )
                    if hit.any():
                        px_h, py_h, z_h = px[hit], py[hit], z_hit[hit]
                        tri_g = f0 + idx_f[rep_tri[hit]]
                        better = z_h < best_z[py_h, px_h]
                        if better.any():
                            px_h, py_h, z_h, tri_g = px_h[better], py_h[better], z_h[better], tri_g[better]
                            ordre = np.argsort(z_h)[::-1]
                            best_z[py_h[ordre], px_h[ordre]] = z_h[ordre]
                            best_tri[py_h[ordre], px_h[ordre]] = tri_g[ordre]
                pos += end_rel

        hy, hx = np.nonzero((best_tri >= 0) & masque)
        faces_hit = best_tri[hy, hx]
        z_vals = best_z[hy, hx]
        rx = (hx.astype(np.float64) - cx) * inv_f
        ry = (hy.astype(np.float64) - cy) * inv_f
        p_c = np.stack([rx * z_vals, ry * z_vals, z_vals], axis=1)
        locs = p_c @ np.asarray(R, dtype=np.float64).T + np.asarray(C, dtype=np.float64)[None, :]
        n_geo = self.face_normals[faces_hit].astype(np.float64).copy()
        dirs = normer(locs - np.asarray(C, dtype=np.float64)[None, :])
        n_geo[(n_geo * (-dirs)).sum(axis=1) < 0] *= -1.0
        return hy, hx, locs, n_geo, faces_hit

    def shadow_occluded(
        self,
        origines: np.ndarray,
        directions: np.ndarray,
        max_dists: np.ndarray,
        ray_chunk: int = 2048,
        tri_chunk: int = 20_000,
    ) -> np.ndarray:
        """Test d'occlusion exact borne par `t < max_dists` sans `rtree` (repli CPU/Vulcan)."""
        n_r = len(origines)
        occ = np.zeros(n_r, dtype=bool)
        if n_r == 0:
            return occ
        orig = np.asarray(origines, dtype=np.float32)
        dirs = np.asarray(directions, dtype=np.float32)
        md = np.asarray(max_dists, dtype=np.float32)
        # Boite englobante par segment de rayon pour elagage rapide
        ends = orig + dirs * md[:, None]
        r_min = np.minimum(orig, ends)
        r_max = np.maximum(orig, ends)

        n_f = len(self.faces)
        for f0 in range(0, n_f, tri_chunk):
            f1 = min(n_f, f0 + tri_chunk)
            fc = self.faces[f0:f1]
            v0 = self.verts[fc[:, 0]]
            e1 = self.verts[fc[:, 1]] - v0
            e2 = self.verts[fc[:, 2]] - v0
            tmin = self.tri_min[f0:f1]
            tmax = self.tri_max[f0:f1]
            # Boite globale du paquet de triangles
            g_min = tmin.min(axis=0)
            g_max = tmax.max(axis=0)
            actifs = np.flatnonzero(~occ & (r_max >= g_min).all(axis=1) & (r_min <= g_max).all(axis=1))
            for r0 in range(0, len(actifs), ray_chunk):
                idx = actifs[r0 : r0 + ray_chunk]
                o_b = orig[idx][:, None, :]  # [B, 1, 3]
                d_b = dirs[idx][:, None, :]
                m_b = md[idx][:, None]
                # Filtrage AABB par paire (rayon, triangle) via sous-paquets de triangles
                for t0 in range(0, len(fc), 256):
                    t1 = min(len(fc), t0 + 256)
                    # [B, T, 3]
                    ov = (r_max[idx][:, None, :] >= tmin[None, t0:t1, :]).all(axis=2) & (
                        r_min[idx][:, None, :] <= tmax[None, t0:t1, :]
                    ).all(axis=2)
                    ri, ti = np.nonzero(ov)
                    if len(ri) == 0:
                        continue
                    ti_g = t0 + ti
                    # Moller-Trumbore vectorise sur les seules paires AABB actives
                    pvec = np.cross(dirs[idx[ri]], e2[ti_g])
                    det = (e1[ti_g] * pvec).sum(axis=1)
                    ok = np.abs(det) > 1e-9
                    if not ok.any():
                        continue
                    ri, ti_g, pvec, det = ri[ok], ti_g[ok], pvec[ok], det[ok]
                    inv_d = 1.0 / det
                    tvec = orig[idx[ri]] - v0[ti_g]
                    u = (tvec * pvec).sum(axis=1) * inv_d
                    ok = (u >= -1e-5) & (u <= 1.0 + 1e-5)
                    if not ok.any():
                        continue
                    ri, ti_g, tvec, inv_d, u = ri[ok], ti_g[ok], tvec[ok], inv_d[ok], u[ok]
                    qvec = np.cross(tvec, e1[ti_g])
                    v = (dirs[idx[ri]] * qvec).sum(axis=1) * inv_d
                    ok = (v >= -1e-5) & (u + v <= 1.0 + 1e-5)
                    if not ok.any():
                        continue
                    ri, ti_g, qvec, inv_d = ri[ok], ti_g[ok], qvec[ok], inv_d[ok]
                    t_val = (e2[ti_g] * qvec).sum(axis=1) * inv_d
                    hit = (t_val > 1e-4) & (t_val < md[idx[ri]] - 0.5)
                    if hit.any():
                        occ[idx[ri[hit]]] = True
        return occ


def _creer_raycaster(maillage: trimesh.Trimesh) -> tuple[Any, bool]:
    """Cree un intersecteur Embree si disponible, sinon repli Moller-Trumbore sans `rtree`."""
    try:
        from trimesh.ray.ray_pyembree import RayMeshIntersector

        return RayMeshIntersector(maillage), True
    except Exception:
        return _RaycasterFallback(maillage), False


# ---------------------------------------------------------------- scenes

@dataclass
class Scene:
    objet: str
    dossier: Path
    R: np.ndarray  # [P, 3, 3]
    C: np.ndarray  # [P, 3]
    f: float
    cx: float
    cy: float
    largeur: int
    hauteur: int
    led_pos: np.ndarray  # [M, 3]
    led_axe: np.ndarray  # [M, 3]
    led_mu: np.ndarray  # [M]
    led_i0: np.ndarray  # [M]
    exclues: np.ndarray  # [P, M]
    maillage: trimesh.Trimesh
    rayons: Any
    est_embree: bool
    axe_haut: np.ndarray  # [3] vecteur unitaire vers les cameras (plateau = plan bas)
    z_plateau: float  # cote minimale du maillage le long de `axe_haut`

    @property
    def n_leds(self) -> int:
        return int(len(self.led_pos))

    @cached_property
    def arbre_faces(self) -> cKDTree:
        return cKDTree(self.maillage.triangles_center)

    def masque(self, k: int) -> np.ndarray:
        p = self.dossier / "masks" / f"pose_{k:02d}.png"
        GARDE_VERITE.verifier_chemin(p)
        return mpimg.imread(p) > 0.5

    def image(self, k: int, led: int) -> np.ndarray:
        return lire_exr(self.dossier / "images" / f"pose_{k:02d}" / f"lighting_{led:02d}.exr")

    def noire(self, k: int) -> np.ndarray:
        return lire_exr(self.dossier / "dark" / f"pose_{k:02d}.exr")


@lru_cache(maxsize=4)
def _vue_sphere_cache(chemin_str: str) -> dict[str, np.ndarray]:
    GARDE_VERITE.verifier_chemin(chemin_str)
    with np.load(chemin_str) as z:
        return {k: z[k].copy() for k in z.files}


@dataclass
class SceneSphere(Scene):
    cas: str = ""
    centre: np.ndarray | None = None
    rayon: float = 0.0

    def _coller(self, valeurs: np.ndarray, k: int) -> np.ndarray:
        z = _vue_sphere_cache(str(self.dossier / f"vue_{k:02d}.npz"))
        toile = np.zeros((self.hauteur, self.largeur, *valeurs.shape[2:]), valeurs.dtype)
        x0, y0 = z["origine"]
        toile[y0 : y0 + valeurs.shape[0], x0 : x0 + valeurs.shape[1]] = valeurs
        return toile

    def masque(self, k: int) -> np.ndarray:
        z = _vue_sphere_cache(str(self.dossier / f"vue_{k:02d}.npz"))
        return self._coller(z["masque"], k)

    def image(self, k: int, led: int) -> np.ndarray:
        z = _vue_sphere_cache(str(self.dossier / f"vue_{k:02d}.npz"))
        return self._coller(z["images"][led].astype(np.float32), k)

    def noire(self, k: int) -> np.ndarray:
        z = _vue_sphere_cache(str(self.dossier / f"vue_{k:02d}.npz"))
        return self._coller(z["noire"].astype(np.float32), k)


def _estimer_plan_plateau(maillage: trimesh.Trimesh, C: np.ndarray) -> tuple[np.ndarray, float]:
    """Estime la direction verticale vers les cameras et la cote du plateau support (P8)."""
    centre_obj = np.asarray(maillage.vertices, dtype=np.float64).mean(axis=0)
    u_haut = normer(C.mean(axis=0) - centre_obj)
    z_min = float((np.asarray(maillage.vertices, dtype=np.float64) @ u_haut).min())
    return u_haut, z_min - 0.5


def charger_scene(
    objet: str,
    tier: str = "d8",
    jeu: str = "martine",
    modele_led: str = "anisotropic",
    retournement_w: bool = True,
) -> Scene:
    """Charge une scene MARTINE ou `synthetic-cluster` sans jamais lire `verite/` ni objet ferme."""
    verifier_scene_autorisee(objet)
    rac = racine_donnees() / jeu
    dossier = rac / objet / "mvps" / tier
    GARDE_VERITE.verifier_chemin(dossier)
    if not (dossier / "sfm.json").is_file():
        raise FileNotFoundError(f"sfm.json introuvable : {dossier / 'sfm.json'}")

    sfm = json.loads((dossier / "sfm.json").read_text(encoding="utf-8"))
    transformations = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
    n_poses = len(vues)
    if sorted(vues) != list(range(n_poses)):
        raise ValueError(f"Poses non contigues dans {dossier / 'sfm.json'}")
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == vues[0]["intrinsicId"])
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    M = W if retournement_w else np.eye(3)
    R = np.stack([M @ np.array(transformations[vues[k]["poseId"]]["rotation"], float).reshape(3, 3) for k in range(n_poses)])
    C = np.stack([M @ np.array(transformations[vues[k]["poseId"]]["center"], float) for k in range(n_poses)])

    led_path = rac / "calibration" / "lights" / f"{modele_led}.json"
    if not led_path.is_file():
        led_path = racine_donnees() / "martine" / "calibration" / "lights" / f"{modele_led}.json"
    leds = sorted(json.loads(led_path.read_text(encoding="utf-8"))["leds"], key=lambda d: int(d["index"]))
    n_leds = len(leds)

    excl_path = rac / "docs" / "mvps_led_exclusions.json"
    if not excl_path.is_file():
        excl_path = racine_donnees() / "martine" / "docs" / "mvps_led_exclusions.json"
    exclues = np.zeros((n_poses, n_leds), dtype=bool)
    if excl_path.is_file():
        exclusions = json.loads(excl_path.read_text(encoding="utf-8"))
        listes = [
            exclusions.get("all_objects", {}).get("leds", {}),
            exclusions.get("per_object", {}).get("objects", {}).get(objet, {}),
        ]
        for liste in listes:
            for led_k, poses_list in liste.items():
                li = int(led_k)
                if 0 <= li < n_leds:
                    for pi in poses_list:
                        if 0 <= int(pi) < n_poses:
                            exclues[int(pi), li] = True

    mesh_path = rac / objet / "gt" / "gt.ply"
    GARDE_VERITE.verifier_chemin(mesh_path)
    maillage = trimesh.load(mesh_path, process=False)
    rayons, est_embree = _creer_raycaster(maillage)
    axe_haut, z_plateau = _estimer_plan_plateau(maillage, C)

    return Scene(
        objet=objet,
        dossier=dossier,
        R=R,
        C=C,
        f=float(intr["focalLength"]) * largeur / float(intr["sensorWidth"]),
        cx=largeur / 2.0 + float(intr["principalPoint"][0]),
        cy=hauteur / 2.0 + float(intr["principalPoint"][1]),
        largeur=largeur,
        hauteur=hauteur,
        led_pos=np.array([d["position"] for d in leds], dtype=np.float64),
        led_axe=np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64),
        led_mu=np.array([d.get("mu", 0.0) for d in leds], dtype=np.float64),
        led_i0=np.array([d["I0"] for d in leds], dtype=np.float64),
        exclues=exclues,
        maillage=maillage,
        rayons=rayons,
        est_embree=est_embree,
        axe_haut=axe_haut,
        z_plateau=z_plateau,
    )


def charger_scene_sphere(cas: str) -> SceneSphere:
    """Charge une sphere de calibration MARTINE (`lambertian` ou `specular`) depuis `derived/spheres/`."""
    if cas not in RAYON_SPHERE_MM:
        raise ValueError(f"Sphere inconnue : {cas}")
    src = racine_donnees() / "martine" / "calibration" / "spheres" / cas / "d1"
    reduit = racine_donnees() / "derived" / "spheres" / f"{cas}_d{FACTEUR_SPHERE}"
    GARDE_VERITE.verifier_chemin(src)
    GARDE_VERITE.verifier_chemin(reduit)
    if not (reduit / "vue_00.npz").is_file():
        raise FileNotFoundError(f"Cache reduit de sphere introuvable : {reduit}")

    sfm = json.loads((src / "sfm.json").read_text(encoding="utf-8"))
    ajuste = json.loads((src.parent / "sphere.json").read_text(encoding="utf-8"))
    echelle = RAYON_SPHERE_MM[cas] / float(ajuste["radius"])
    poses = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    ids = [v["poseId"] for v in sorted(ajuste["views"], key=lambda v: v["view"])]
    R = np.stack([np.array(poses[i]["rotation"], float).reshape(3, 3) for i in ids])
    C = np.stack([np.array(poses[i]["center"], float) for i in ids]) * echelle
    intr = sfm["intrinsics"][0]
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    f = float(intr["focalLength"]) * largeur / float(intr["sensorWidth"])
    cx = largeur / 2.0 + float(intr["principalPoint"][0])
    cy = hauteur / 2.0 + float(intr["principalPoint"][1])

    leds = sorted(
        json.loads((racine_donnees() / "martine" / "calibration" / "lights" / "anisotropic.json").read_text(encoding="utf-8"))["leds"],
        key=lambda d: int(d["index"]),
    )
    n_leds = len(leds)
    centre = np.array(ajuste["centre"], dtype=np.float64) * echelle
    rayon = float(RAYON_SPHERE_MM[cas])
    maillage = trimesh.creation.icosphere(subdivisions=6, radius=rayon)
    maillage.apply_translation(centre)
    rayons, est_embree = _creer_raycaster(maillage)
    axe_haut, z_plateau = _estimer_plan_plateau(maillage, C)

    return SceneSphere(
        objet=f"sphere_{cas}",
        dossier=reduit,
        R=R,
        C=C,
        f=f / FACTEUR_SPHERE,
        cx=(cx - (FACTEUR_SPHERE - 1.0) / 2.0) / FACTEUR_SPHERE,
        cy=(cy - (FACTEUR_SPHERE - 1.0) / 2.0) / FACTEUR_SPHERE,
        largeur=largeur // FACTEUR_SPHERE,
        hauteur=hauteur // FACTEUR_SPHERE,
        led_pos=np.array([d["position"] for d in leds], dtype=np.float64),
        led_axe=np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64),
        led_mu=np.array([d.get("mu", 0.0) for d in leds], dtype=np.float64),
        led_i0=np.array([d["I0"] for d in leds], dtype=np.float64),
        exclues=np.zeros((len(ids), n_leds), dtype=bool),
        maillage=maillage,
        rayons=rayons,
        est_embree=est_embree,
        axe_haut=axe_haut,
        z_plateau=z_plateau,
        cas=cas,
        centre=centre,
        rayon=rayon,
    )


# ---------------------------------------------------------------- poses, rayons, ombres et interpolation

def selectionner_poses(scene: Scene, pose_cible: int = 0, n_vues: int = 8) -> list[int]:
    """Selectionne `pose_cible` puis `n_vues - 1` poses reparties a 360 deg (farthest-point deterministe)."""
    n_poses = len(scene.C)
    if n_vues <= 1 or n_poses <= 1:
        return [int(pose_cible)]
    centre = np.asarray(scene.maillage.vertices, dtype=np.float64).mean(axis=0)
    dirs = normer(scene.C - centre[None, :])
    ang_cible = np.degrees(np.arccos(np.clip(dirs @ dirs[pose_cible], -1.0, 1.0)))
    ang_all = np.degrees(np.arccos(np.clip(dirs @ dirs.T, -1.0, 1.0)))

    pref = [i for i in range(n_poses) if i != pose_cible and 12.0 <= ang_cible[i] <= 62.0]
    sec = [i for i in range(n_poses) if i != pose_cible and i not in pref and ang_cible[i] <= 78.0]
    reste = [i for i in range(n_poses) if i != pose_cible and i not in pref and i not in sec]

    choisies = [int(pose_cible)]
    for pool in (pref, sec, reste):
        dispo = list(pool)
        while len(choisies) < n_vues and dispo:
            meilleur = max(
                dispo,
                key=lambda idx: (min(float(ang_all[idx, c]) for c in choisies), -abs(float(ang_cible[idx]) - 35.0)),
            )
            choisies.append(int(meilleur))
            dispo.remove(meilleur)
    return choisies


def lancer_pixels_pose(scene: Scene, pose: int = 0) -> dict[str, Any]:
    """Lancer de rayons primaire pour tous les pixels du masque de la pose cible."""
    masque = scene.masque(pose)
    if scene.est_embree:
        vy, vx = np.nonzero(masque)
        d_loc = np.stack([(vx - scene.cx) / scene.f, (vy - scene.cy) / scene.f, np.ones(len(vx))], axis=1)
        dirs = normer(d_loc @ scene.R[pose].T)
        orig = np.broadcast_to(scene.C[pose], dirs.shape)
        locs, idx_ray, faces = scene.rayons.intersects_location(orig, dirs, multiple_hits=False)
        ordre = np.argsort(idx_ray)
        locs = np.asarray(locs[ordre], dtype=np.float64)
        idx_ray = np.asarray(idx_ray[ordre], dtype=np.int64)
        faces = np.asarray(faces[ordre], dtype=np.int64)
        hit_y = vy[idx_ray]
        hit_x = vx[idx_ray]
        if isinstance(scene, SceneSphere) and scene.centre is not None:
            n_geo = normer(locs - scene.centre[None, :])
        else:
            n_geo = np.asarray(scene.maillage.face_normals[faces], dtype=np.float64).copy()
            vers_cam = -dirs[idx_ray]
            n_geo[(n_geo * vers_cam).sum(axis=1) < 0] *= -1.0
    else:
        hit_y, hit_x, locs, n_geo, faces = scene.rayons.cast_pinhole(
            scene.R[pose], scene.C[pose], scene.f, scene.cx, scene.cy, masque
        )
        if isinstance(scene, SceneSphere) and scene.centre is not None:
            n_geo = normer(locs - scene.centre[None, :])

    dist_cam = np.linalg.norm(scene.C[pose] - locs, axis=1)
    pas_mm = float(np.median(dist_cam) / scene.f) if len(dist_cam) else 0.5
    return {
        "masque": masque,
        "hit_y": hit_y.astype(np.int64),
        "hit_x": hit_x.astype(np.int64),
        "points": locs.astype(np.float64),
        "normales": n_geo.astype(np.float64),
        "pas_mm": pas_mm,
    }


def lisser_normales_aretes(
    scene: Scene,
    points: np.ndarray,
    n_geo: np.ndarray,
    rayon: float = 0.25,
    cos_min: float = 0.85,
) -> np.ndarray:
    """Lisse les normales sur les points visibles (`cKDTree(points)` en memoire bornee, 100x moins de RAM que les millions de faces)."""
    if isinstance(scene, SceneSphere) or len(points) == 0:
        return n_geo
    # Rayon adaptatif couvrant au moins 1,5 pas pixel pour les maillages scannes denses (d8 ~ 0,5 mm, d4 ~ 0,25 mm)
    r_eff = max(float(rayon), 0.75)
    arbre = cKDTree(points)
    voisins = arbre.query_ball_point(points, r_eff, workers=1)
    nombre = np.fromiter(map(len, voisins), int, len(voisins))
    if nombre.sum() == 0:
        return n_geo
    i = np.repeat(np.arange(len(points)), nombre)
    j = np.concatenate(voisins).astype(int)
    nf = n_geo[j]
    poids = ((nf * n_geo[i]).sum(1) >= cos_min).astype(np.float64)
    n = np.zeros((len(points), 3), dtype=np.float64)
    np.add.at(n, i, nf * poids[:, None])
    norme = np.linalg.norm(n, axis=1, keepdims=True)
    bon = norme[:, 0] > 1e-12
    out = n_geo.copy()
    out[bon] = n[bon] / norme[bon]
    return out


def projeter(scene: Scene, k: int, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    pc = (points - scene.C[k]) @ scene.R[k]
    with np.errstate(divide="ignore", invalid="ignore"):
        xy = scene.f * pc[:, :2] / pc[:, 2:3] + np.array([scene.cx, scene.cy])
    return xy, pc[:, 2]


def _occultes_distance(
    scene: Scene,
    origines: np.ndarray,
    n_geo: np.ndarray,
    directions: np.ndarray,
    max_dists: np.ndarray,
) -> np.ndarray:
    """Teste l'occlusion de rayons en bornant strictement l'impact a `t < max_dists`."""
    n = len(origines)
    if n == 0:
        return np.zeros(0, dtype=bool)
    depart = origines + DECALAGE_RAYON * n_geo
    if scene.est_embree:
        locs, idx_ray, _ = scene.rayons.intersects_location(depart, directions, multiple_hits=False)
        occ = np.zeros(n, dtype=bool)
        if len(idx_ray) > 0:
            dist_hit = np.linalg.norm(locs - depart[idx_ray], axis=1)
            occ[idx_ray[dist_hit < max_dists[idx_ray] - 0.5]] = True
        return occ
    return scene.rayons.shadow_occluded(depart, directions, max_dists)


def visibles(
    scene: Scene,
    k: int,
    points: np.ndarray,
    normales: np.ndarray,
    n_geo: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Points visibles depuis la camera `k` (devant, face visible, dans le masque, non occultes)."""
    xy, z = projeter(scene, k, points)
    vec = scene.C[k] - points
    dist_cam = np.linalg.norm(vec, axis=1)
    v = vec / np.maximum(dist_cam[:, None], 1e-12)
    ok = (z > 0) & ((n_geo * v).sum(1) > 0) & ((normales * v).sum(1) > 0)
    ok &= (xy[:, 0] >= 0) & (xy[:, 0] < scene.largeur - 1) & (xy[:, 1] >= 0) & (xy[:, 1] < scene.hauteur - 1)
    masque = scene.masque(k)
    x0, y0 = np.floor(xy[ok]).astype(int).T
    ok[ok] = masque[y0, x0] & masque[y0, x0 + 1] & masque[y0 + 1, x0] & masque[y0 + 1, x0 + 1]
    idx = np.flatnonzero(ok)
    if len(idx):
        occ = _occultes_distance(scene, points[idx], n_geo[idx], v[idx], dist_cam[idx])
        ok[idx[occ]] = False
    return ok, xy


def bilineaire(image: np.ndarray, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x0, y0 = np.floor(xy).astype(int).T
    a, b = (xy[:, 0] - x0)[:, None], (xy[:, 1] - y0)[:, None]
    c00 = image[y0, x0]
    c10 = image[y0, x0 + 1]
    c01 = image[y0 + 1, x0]
    c11 = image[y0 + 1, x0 + 1]
    val = (c00 * (1.0 - a) + c10 * a) * (1.0 - b) + (c01 * (1.0 - a) + c11 * a) * b
    maxi = np.maximum(np.maximum(c00, c10), np.maximum(c01, c11)).max(axis=-1)
    return val, maxi


def mesures_pose(
    scene: Scene,
    k: int,
    points: np.ndarray,
    normales: np.ndarray,
    n_geo: np.ndarray,
    soustraire_noir: bool = True,
    seuil_saturation: float = 0.90,
    recoloration_exr: str | None = None,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Mesures multi-LED d'une pose avec ombres portees exactes (`t < d_led` + plateau) et P8 (`n_leds` libre)."""
    n_leds = scene.n_leds
    vis, xy_all = visibles(scene, k, points, normales, n_geo)
    i = np.flatnonzero(vis)
    if len(i) == 0:
        return i.astype(np.int32), {
            "nv": np.zeros(0, dtype=np.float32),
            "l": np.zeros((0, n_leds, 3), dtype=np.float32),
            "E": np.zeros((0, n_leds), dtype=np.float32),
            "nl": np.zeros((0, n_leds), dtype=np.float32),
            "nh": np.zeros((0, n_leds), dtype=np.float32),
            "rvb": np.zeros((0, n_leds, 3), dtype=np.float32),
            "drapeaux": np.zeros((0, n_leds), dtype=np.uint8),
        }

    p, n, ng = points[i], normales[i], n_geo[i]
    xy = xy_all[i]
    v = normer(scene.C[k] - p)
    sources = scene.C[k] + scene.led_pos @ scene.R[k].T  # [M, 3]
    axes = scene.led_axe @ scene.R[k].T  # [M, 3]

    l_vec = sources[None, :, :] - p[:, None, :]
    d_led = np.linalg.norm(l_vec, axis=-1)
    l_dir = l_vec / np.maximum(d_led[..., None], 1e-12)
    E = scene.led_i0[None, :] * (np.clip(-(l_dir * axes[None, :, :]).sum(-1), 0.0, None) ** scene.led_mu[None, :]) / np.maximum(d_led**2, 1e-12)
    nl = (l_dir * n[:, None, :]).sum(-1)
    h = normer(l_dir + v[:, None, :])
    nh = (h * n[:, None, :]).sum(-1)

    drapeaux = np.zeros((len(i), n_leds), dtype=np.uint8)
    drapeaux[nl <= 0] |= NL_NEGATIF
    face_eclairee = (l_dir * ng[:, None, :]).sum(-1) > 0
    drapeaux[(nl > 0) & ~face_eclairee] |= OMBRE

    # Ombres portees du plateau (LED sous le plan support)
    led_sous_plateau = (sources @ scene.axe_haut) < scene.z_plateau
    if led_sous_plateau.any():
        drapeaux[:, led_sous_plateau] |= OMBRE

    # Ombres portees exactes par lancer de rayons borne a `t < d_led`
    a_tester = (nl > 0) & face_eclairee & ~scene.exclues[k][None, :] & ~led_sous_plateau[None, :]
    ii, ll = np.nonzero(a_tester)
    if len(ii):
        occ = _occultes_distance(scene, p[ii], ng[ii], l_dir[ii, ll], d_led[ii, ll])
        drapeaux[ii[occ], ll[occ]] |= OMBRE
    drapeaux[:, scene.exclues[k]] |= LED_EXCLUE

    with ThreadPoolExecutor(8) as fils:
        images = list(fils.map(lambda led: scene.image(k, led), range(n_leds)))
    if recoloration_exr is not None:
        if not soustraire_noir:
            raise ValueError("La recoloration EXR exige la soustraction du noir")
        pile = np.stack(images)
        del images
        noir = scene.noire(k)
        pile -= noir
        images = recolorer_exr(pile, scene.masque(k), recoloration_exr)
        del pile
        # La saturation du GNN se mesure avant correction du noir, comme sur l'original.
        images += noir
    rvb = np.empty((len(i), n_leds, 3), dtype=np.float32)
    for led, img in enumerate(images):
        rvb[:, led], maxi = bilineaire(img, xy)
        drapeaux[maxi >= seuil_saturation, led] |= SATURE
    if soustraire_noir:
        if recoloration_exr is None:
            noir = scene.noire(k)
        rvb -= bilineaire(noir, xy)[0][:, None, :]

    return i.astype(np.int32), {
        "nv": (n * v).sum(-1).astype(np.float32),
        "l": l_dir.astype(np.float32),
        "E": E.astype(np.float32),
        "nl": nl.astype(np.float32),
        "nh": nh.astype(np.float32),
        "rvb": rvb,
        "drapeaux": drapeaux,
    }


def calibrer_echelle_spheres(
    albedo_rouge_ref: float = 0.75,
    n_vues: int = 8,
    pose_cible: int = 0,
) -> dict[str, Any]:
    """Mesure l'echelle physique et la teinte des LED directement sur les deux spheres de calibration (P8).

    Aucune constante codee en dur : l'echelle est lue sur `sphere_lambertian` et la balance des blancs du
    reflet speculaire sur `sphere_specular` (pics >= 3x le diffus, hors saturation).
    """
    with GARDE_VERITE:
        s_lamb = charger_scene_sphere("lambertian")
        g_l = lancer_pixels_pose(s_lamb, pose=pose_cible)
        poses_l = selectionner_poses(s_lamb, pose_cible=pose_cible, n_vues=min(n_vues, len(s_lamb.C)))
        rhos_l = []
        for k in poses_l:
            idx, tab = mesures_pose(s_lamb, k, g_l["points"], g_l["normales"], g_l["normales"], soustraire_noir=True)
            if len(idx) == 0:
                continue
            ok = (tab["drapeaux"] == 0) & (tab["nl"] > 0.25) & (tab["E"] > 0)
            if ok.any():
                ratio = tab["rvb"][ok] / (tab["E"][ok, None] * tab["nl"][ok, None])
                rhos_l.append(ratio[:: max(1, len(ratio) // 50000)])
        rho_lamb = np.median(np.concatenate(rhos_l, axis=0), axis=0) if rhos_l else np.ones(3)
        # Convention BRDF physique : `rvb / (E * nl) = (1 / echelle) * (rho / pi)`, donc `echelle = albedo_ref / (pi * rho_brut)`
        echelle_r = float(albedo_rouge_ref / max(float(np.pi * rho_lamb[0]), 1e-6))

        s_spec = charger_scene_sphere("specular")
        g_s = lancer_pixels_pose(s_spec, pose=pose_cible)
        poses_s = selectionner_poses(s_spec, pose_cible=pose_cible, n_vues=min(n_vues, len(s_spec.C)))
        pics_rgb = []
        for k in poses_s:
            idx, tab = mesures_pose(s_spec, k, g_s["points"], g_s["normales"], g_s["normales"], soustraire_noir=True)
            if len(idx) == 0:
                continue
            th = np.degrees(np.arccos(np.clip(tab["nh"], -1.0, 1.0)))
            ok_d = (tab["drapeaux"] == 0) & (tab["nl"] > 0.25) & (tab["E"] > 0) & (th >= 25.0)
            ratio = np.divide(tab["rvb"], np.maximum(tab["E"][..., None] * tab["nl"][..., None], 1e-9))
            # Mediane par point
            n_pts_v = len(idx)
            rho_p = np.full((n_pts_v, 3), np.nan, dtype=np.float64)
            cnt = ok_d.sum(axis=1)
            bon = cnt >= 4
            if bon.any():
                vals = np.where(ok_d[bon, :, None], ratio[bon], np.nan)
                rho_p[bon] = np.nanmedian(vals, axis=1)
                diff = rho_p[:, None, :] * tab["E"][..., None] * tab["nl"][..., None]
                exces = tab["rvb"] - diff
                pic = (tab["drapeaux"] == 0) & bon[:, None] & (tab["nl"] > 0.25) & (th < 15.0) & (
                    exces.mean(axis=-1) >= 3.0 * np.maximum(diff.mean(axis=-1), 1e-4)
                )
                if pic.any():
                    pics_rgb.append(exces[pic])
        if pics_rgb:
            somme = np.concatenate(pics_rgb, axis=0).sum(axis=0)
            couleur_led = somme / max(float(somme.mean()), 1e-12)
        else:
            couleur_led = np.ones(3, dtype=np.float64)
        echelle_rvb = echelle_r * couleur_led[0] / np.maximum(couleur_led, 1e-6)

    return {
        "echelle_rouge": float(echelle_r),
        "couleur_led": [float(x) for x in couleur_led],
        "echelle_rvb": [float(x) for x in echelle_rvb],
        "rho_sphere_mate_brut": [float(x) for x in rho_lamb],
    }

# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Lecture stricte P8 des scenes MARTINE / banc de synthese, streaming par vue et ombres portees exactes.

Points cles :
- Aucun chemin absolu code en dur : lit exclusivement `MATERIALS_SEG_DATA`.
- Aucune constante de nombre de LED (`M` vient de la calibration des lumieres, P8).
- Ombres portees exactes par lancer de rayons avec borne `t < d_led - 0.5 mm` ET occlusion par le plan du plateau.
- Lissage de normales en grille 2D preservant les aretes vives (`cos >= 0.85`), sans cKDTree sur 28 M de faces.
- Repli Moller-Trumbore par lots borne en memoire (jamais de `rtree` OOM sur Vulcan).
"""

from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import OpenEXR
from PIL import Image
import trimesh

from hybride_unifie.microrelief.guard import AUDIT_GUARD, assert_scene_allowed

W_MARTINE = np.diag([1.0, -1.0, -1.0])
FLAG_SHADOW = 1
FLAG_NL_NEG = 2
FLAG_SATURATED = 4
FLAG_LED_EXCLUDED = 8
FLAG_TURNTABLE_SHADOW = 16
RAY_OFFSET_MM = 0.05
SHADOW_BATCH_SIZE = 300_000


def data_root() -> Path:
    val = os.environ.get("MATERIALS_SEG_DATA")
    if not val:
        raise EnvironmentError(
            "La variable d'environnement MATERIALS_SEG_DATA doit etre definie."
        )
    return Path(val)


def read_exr(path: Path) -> np.ndarray:
    AUDIT_GUARD.check_path(path)
    return OpenEXR.File(str(path)).channels()["RGB"].pixels.astype(np.float32)


def normalize_rows(v: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    nrm = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.divide(v, np.maximum(nrm, eps))


class _BatchedMollerTrumbore:
    """Repli sans Embree ni rtree (memoire bornee, pour Vulcan sans pyembree)."""

    def __init__(self, mesh: trimesh.Trimesh, tri_chunk: int = 8192) -> None:
        verts = np.asarray(mesh.vertices, dtype=np.float32)
        faces = np.asarray(mesh.faces, dtype=np.int64)
        self.v0 = verts[faces[:, 0]]
        self.e1 = verts[faces[:, 1]] - self.v0
        self.e2 = verts[faces[:, 2]] - self.v0
        self.tri_min = np.minimum(self.v0, np.minimum(verts[faces[:, 1]], verts[faces[:, 2]]))
        self.tri_max = np.maximum(self.v0, np.maximum(verts[faces[:, 1]], verts[faces[:, 2]]))
        self.tri_chunk = int(tri_chunk)

    def intersects_location(
        self, origins: np.ndarray, directions: np.ndarray, multiple_hits: bool = False
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        del multiple_hits
        orig = np.asarray(origins, dtype=np.float32)
        dirs = np.asarray(directions, dtype=np.float32)
        n_rays = len(orig)
        best_t = np.full(n_rays, np.inf, dtype=np.float32)
        best_f = np.full(n_rays, -1, dtype=np.int64)
        n_tri = len(self.v0)
        ray_chunk = 256
        for r0 in range(0, n_rays, ray_chunk):
            r1 = min(r0 + ray_chunk, n_rays)
            ro = orig[r0:r1]  # [R, 3]
            rd = dirs[r0:r1]  # [R, 3]
            bt = best_t[r0:r1]
            bf = best_f[r0:r1]
            for t0 in range(0, n_tri, self.tri_chunk):
                t1 = min(t0 + self.tri_chunk, n_tri)
                v0 = self.v0[t0:t1]
                e1 = self.e1[t0:t1]
                e2 = self.e2[t0:t1]
                pvec = np.cross(rd[:, None, :], e2[None, :, :])  # [R, T, 3]
                det = (e1[None, :, :] * pvec).sum(axis=-1)
                ok = np.abs(det) > 1e-8
                inv_det = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
                tvec = ro[:, None, :] - v0[None, :, :]
                u = (tvec * pvec).sum(axis=-1) * inv_det
                ok &= (u >= 0.0) & (u <= 1.0)
                qvec = np.cross(tvec, e1[None, :, :])
                v = (rd[:, None, :] * qvec).sum(axis=-1) * inv_det
                ok &= (v >= 0.0) & (u + v <= 1.0)
                t = (e2[None, :, :] * qvec).sum(axis=-1) * inv_det
                ok &= (t > 1e-5) & (t < bt[:, None])
                if ok.any():
                    t_masked = np.where(ok, t, np.inf)
                    loc_min_idx = np.argmin(t_masked, axis=1)
                    loc_min_t = t_masked[np.arange(r1 - r0), loc_min_idx]
                    upd = loc_min_t < bt
                    bt[upd] = loc_min_t[upd]
                    bf[upd] = t0 + loc_min_idx[upd]
            best_t[r0:r1] = bt
            best_f[r0:r1] = bf
        hit = best_f >= 0
        idx = np.flatnonzero(hit)
        locs = orig[idx] + best_t[idx, None] * dirs[idx]
        return locs.astype(np.float64), idx.astype(np.int64), best_f[idx].astype(np.int64)


def _build_intersector(mesh: trimesh.Trimesh) -> Any:
    try:
        from trimesh.ray.ray_pyembree import RayMeshIntersector

        return RayMeshIntersector(mesh)
    except Exception:
        return _BatchedMollerTrumbore(mesh)


@dataclass
class SceneP8:
    """Scene multi-vues multi-eclairages stricte P8 (aucune constante 30 LED)."""

    dataset: str
    name: str
    tier: str
    mvps_dir: Path
    R: np.ndarray              # [P, 3, 3] camera->world
    C: np.ndarray              # [P, 3] camera center in mesh frame (mm)
    f: float
    cx: float
    cy: float
    width: int
    height: int
    led_pos: np.ndarray        # [M, 3] in camera frame (mm)
    led_axis: np.ndarray       # [M, 3] in camera frame
    led_mu: np.ndarray         # [M]
    led_i0: np.ndarray         # [M]
    excluded: np.ndarray       # [P, M] bool
    mesh: trimesh.Trimesh
    intersector: Any
    turntable_up: np.ndarray   # [3] unit vector pointing up from turntable
    turntable_h: float         # scalar height of turntable plane along turntable_up

    @property
    def n_poses(self) -> int:
        return int(len(self.R))

    @property
    def n_leds(self) -> int:
        return int(len(self.led_pos))

    def mask(self, pose: int) -> np.ndarray:
        p = self.mvps_dir / "masks" / f"pose_{pose:02d}.png"
        AUDIT_GUARD.check_path(p)
        return np.asarray(Image.open(p).convert("L")) > 127

    def image(self, pose: int, led: int) -> np.ndarray:
        return read_exr(self.mvps_dir / "images" / f"pose_{pose:02d}" / f"lighting_{led:02d}.exr")

    def dark(self, pose: int) -> np.ndarray:
        p = self.mvps_dir / "dark" / f"pose_{pose:02d}.exr"
        if p.exists():
            return read_exr(p)
        return np.zeros((self.height, self.width, 3), dtype=np.float32)


def load_scene(
    name: str,
    dataset: str = "martine",
    tier: str = "d8",
    light_model: str = "anisotropic",
    load_mesh: bool = True,
) -> SceneP8:
    """Charge une scene au format MARTINE / synthetic-cluster en P8 strict."""
    assert_scene_allowed(name)
    base_ds = data_root() / dataset
    mvps_dir = base_ds / name / "mvps" / tier
    sfm_path = mvps_dir / "sfm.json"
    AUDIT_GUARD.check_path(sfm_path)
    sfm = json.loads(sfm_path.read_text(encoding="utf-8"))

    transforms = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    views: dict[int, dict[str, Any]] = {}
    for v in sfm["views"]:
        m = re.search(r"pose_(\d+)", v["path"])
        if m is not None:
            views[int(m.group(1))] = v
    n_poses = len(views)
    pose_ids = sorted(views)
    if pose_ids != list(range(n_poses)):
        raise ValueError(f"Indices de poses non contigus dans {sfm_path}")

    intr_id = views[0]["intrinsicId"]
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == intr_id)
    width, height = int(intr["width"]), int(intr["height"])
    R = np.stack([
        W_MARTINE @ np.array(transforms[views[k]["poseId"]]["rotation"], dtype=np.float64).reshape(3, 3)
        for k in range(n_poses)
    ])
    C = np.stack([
        W_MARTINE @ np.array(transforms[views[k]["poseId"]]["center"], dtype=np.float64)
        for k in range(n_poses)
    ])
    f = float(intr["focalLength"]) * width / float(intr["sensorWidth"])
    cx = width / 2.0 + float(intr["principalPoint"][0])
    cy = height / 2.0 + float(intr["principalPoint"][1])

    lights_path = base_ds / "calibration" / "lights" / f"{light_model}.json"
    if not lights_path.exists():
        lights_path = data_root() / "martine" / "calibration" / "lights" / f"{light_model}.json"
    AUDIT_GUARD.check_path(lights_path)
    leds = sorted(json.loads(lights_path.read_text(encoding="utf-8"))["leds"], key=lambda d: int(d["index"]))
    n_leds = len(leds)

    excluded = np.zeros((n_poses, n_leds), dtype=bool)
    excl_path = base_ds / "docs" / "mvps_led_exclusions.json"
    if not excl_path.exists() and dataset == "martine":
        excl_path = data_root() / "martine" / "docs" / "mvps_led_exclusions.json"
    if excl_path.exists():
        AUDIT_GUARD.check_path(excl_path)
        excl = json.loads(excl_path.read_text(encoding="utf-8"))
        for table in (excl.get("all_objects", {}).get("leds", {}), excl.get("per_object", {}).get("objects", {}).get(name, {})):
            for led_str, pose_list in table.items():
                li = int(led_str)
                if 0 <= li < n_leds:
                    for pk in pose_list:
                        if 0 <= int(pk) < n_poses:
                            excluded[int(pk), li] = True

    mesh_path = base_ds / name / "gt" / "gt.ply"
    AUDIT_GUARD.check_path(mesh_path)
    mesh = trimesh.load(mesh_path, process=False) if load_mesh else trimesh.Trimesh()
    intersector = _build_intersector(mesh) if load_mesh else None

    # Vecteur vertical du plateau deduit geometriquement des centres cameras (calotte 20-70 deg)
    cam_dirs = normalize_rows(C)
    turntable_up = normalize_rows(cam_dirs.mean(axis=0, keepdims=True))[0]
    if load_mesh and len(mesh.vertices) > 0:
        verts = np.asarray(mesh.vertices, dtype=np.float64)
        # Sous-echantillonnage si maillage tres dense (> 2 M sommets)
        step = max(1, len(verts) // 500_000)
        h_vals = verts[::step] @ turntable_up
        turntable_h = float(np.quantile(h_vals, 0.001)) - 0.5
    else:
        turntable_h = -1e6

    return SceneP8(
        dataset=dataset,
        name=name,
        tier=tier,
        mvps_dir=mvps_dir,
        R=R,
        C=C,
        f=f,
        cx=cx,
        cy=cy,
        width=width,
        height=height,
        led_pos=np.array([d["position"] for d in leds], dtype=np.float64),
        led_axis=np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64),
        led_mu=np.array([d.get("mu", 0.0) for d in leds], dtype=np.float64),
        led_i0=np.array([d["I0"] for d in leds], dtype=np.float64),
        excluded=excluded,
        mesh=mesh,
        intersector=intersector,
        turntable_up=turntable_up,
        turntable_h=turntable_h,
    )


def select_farthest_poses(C: np.ndarray, target_pose: int = 0, n_views: int = 8) -> list[int]:
    """Selection deterministe farthest-point des poses autour de `target_pose` (P8)."""
    n_poses = len(C)
    if n_views <= 1 or n_poses <= 1:
        return [int(target_pose)]
    dirs = normalize_rows(C)
    ang_target = np.degrees(np.arccos(np.clip(dirs @ dirs[target_pose], -1.0, 1.0)))
    ang_all = np.degrees(np.arccos(np.clip(dirs @ dirs.T, -1.0, 1.0)))
    pref = [i for i in range(n_poses) if i != target_pose and 12.0 <= ang_target[i] <= 62.0]
    sec = [i for i in range(n_poses) if i != target_pose and i not in pref and ang_target[i] <= 78.0]
    rest = [i for i in range(n_poses) if i != target_pose and i not in pref and i not in sec]
    chosen = [int(target_pose)]
    for pool in (pref, sec, rest):
        avail = list(pool)
        while len(chosen) < n_views and avail:
            best = max(
                avail,
                key=lambda idx: (
                    min(float(ang_all[idx, c]) for c in chosen),
                    -abs(float(ang_target[idx]) - 35.0),
                ),
            )
            chosen.append(int(best))
            avail.remove(best)
    return chosen


def smooth_normals_2d_bilateral(
    mask_hit: np.ndarray,
    points_map: np.ndarray,
    normals_map: np.ndarray,
    sigma_mm: float = 1.5,
    cos_min: float = 0.85,
    pas_mm: float = 0.25,
) -> np.ndarray:
    """Lissage bilateral de normales sur grille 2D (0.05 s, O(HW) RAM, preserve les aretes > 30 deg).

    Produit une normale macro lisse `n_macro` a l'echelle `sigma_mm` sans effacer les aretes vives (`cos_min`),
    de sorte que le micro-relief (< 2-3 mm, y compris les nervures resolues par le scan Artec Spider 0.05 mm)
    reste integralement encode dans les micro-pentes F1-4.
    """
    h, w = mask_hit.shape
    radius = int(np.clip(round(2.0 * sigma_mm / max(pas_mm, 1e-4)), 1, 7))
    # Sous-echantillonnage du voisinage si radius >= 5 pour rester tres rapide sur d4
    step = 2 if radius >= 5 else 1
    acc = np.zeros_like(normals_map, dtype=np.float64)
    w_tot = np.zeros((h, w), dtype=np.float64)
    inv_2sig2 = 0.5 / max(sigma_mm * sigma_mm, 1e-6)
    n0 = normals_map.astype(np.float64)
    p0 = points_map.astype(np.float64)

    for dy in range(-radius, radius + 1, step):
        y_src0 = max(0, -dy)
        y_src1 = min(h, h - dy)
        y_dst0 = max(0, dy)
        y_dst1 = min(h, h + dy)
        for dx in range(-radius, radius + 1, step):
            x_src0 = max(0, -dx)
            x_src1 = min(w, w - dx)
            x_dst0 = max(0, dx)
            x_dst1 = min(w, w + dx)

            m_dst = mask_hit[y_dst0:y_dst1, x_dst0:x_dst1]
            m_src = mask_hit[y_src0:y_src1, x_src0:x_src1]
            both = m_dst & m_src
            if not both.any():
                continue
            nd = n0[y_dst0:y_dst1, x_dst0:x_dst1]
            ns = n0[y_src0:y_src1, x_src0:x_src1]
            cos_a = (nd * ns).sum(axis=-1)
            pd = p0[y_dst0:y_dst1, x_dst0:x_dst1]
            ps = p0[y_src0:y_src1, x_src0:x_src1]
            d2 = ((pd - ps) ** 2).sum(axis=-1)
            wt = np.where(both & (cos_a >= cos_min), np.exp(-d2 * inv_2sig2), 0.0)
            acc[y_dst0:y_dst1, x_dst0:x_dst1] += ns * wt[..., None]
            w_tot[y_dst0:y_dst1, x_dst0:x_dst1] += wt

    nrm = np.linalg.norm(acc, axis=-1, keepdims=True)
    ok = (w_tot > 1e-12) & (nrm[..., 0] > 1e-12)
    out = n0.copy()
    out[ok] = acc[ok] / nrm[ok]
    return out


def raycast_view_pixels(
    scene: SceneP8,
    pose: int,
    macro_sigma_mm: float = 1.5,
    fine_sigma_mm: float = 0.30,
) -> dict[str, Any]:
    """Lancer de rayons pour tous les pixels du masque de la pose `pose`.

    Retourne un dictionnaire compact recadre sur la boite englobante du masque :
    - `bbox`: `(y0, y1, x0, x1)`
    - `mask`: `[Hb, Wb]` bool (masque objet)
    - `hit_mask`: `[Hb, Wb]` bool (pixels front-facing touches par le maillage)
    - `points`: `[N_hit, 3]` float64
    - `normals_geo`: `[N_hit, 3]` float64 (normale de face brute)
    - `normals_fine`: `[N_hit, 3]` float64 (lissage fin 0.30 mm)
    - `normals_macro`: `[N_hit, 3]` float64 (lissage macro 1.5 mm preservant les aretes > 30 deg)
    - `hit_y`, `hit_x`: `[N_hit]` indices dans la boite englobante
    - `full_y`, `full_x`: `[N_hit]` indices dans l'image complete
    - `pas_mm`: taille mediane d'un pixel en mm
    """
    mask_full = scene.mask(pose)
    vy, vx = np.nonzero(mask_full)
    if len(vy) == 0:
        raise ValueError(f"Masque vide pour {scene.name} pose {pose}")

    y0, y1 = int(vy.min()), int(vy.max()) + 1
    x0, x1 = int(vx.min()), int(vx.max()) + 1
    hb, wb = y1 - y0, x1 - x0

    d_loc = np.stack([(vx - scene.cx) / scene.f, (vy - scene.cy) / scene.f, np.ones(len(vx))], axis=1)
    dirs = normalize_rows(d_loc @ scene.R[pose].T)
    orig = np.broadcast_to(scene.C[pose], dirs.shape)

    locs_list, idx_list, face_list = [], [], []
    for s in range(0, len(vx), SHADOW_BATCH_SIZE):
        e = min(s + SHADOW_BATCH_SIZE, len(vx))
        loc, ri, fi = scene.intersector.intersects_location(orig[s:e], dirs[s:e], multiple_hits=False)
        if len(ri):
            locs_list.append(np.asarray(loc, dtype=np.float64))
            idx_list.append(np.asarray(ri, dtype=np.int64) + s)
            face_list.append(np.asarray(fi, dtype=np.int64))

    if not idx_list:
        raise RuntimeError(f"Aucune intersection maillage sur {scene.name} pose {pose}")

    locs = np.concatenate(locs_list, axis=0)
    idx_ray = np.concatenate(idx_list, axis=0)
    faces = np.concatenate(face_list, axis=0)
    order = np.argsort(idx_ray)
    locs, idx_ray, faces = locs[order], idx_ray[order], faces[order]

    n_geo = np.asarray(scene.mesh.face_normals[faces], dtype=np.float64).copy()
    to_cam = -dirs[idx_ray]
    dot_vc = (n_geo * to_cam).sum(axis=1)
    # Si un maillage synthetique a son orientation globale inversee, retourner globalement (jamais par pixel)
    if float(np.mean(dot_vc > 0)) < 0.2:
        n_geo = -n_geo
        dot_vc = -dot_vc
    front = dot_vc > 0.05
    locs = locs[front]
    idx_ray = idx_ray[front]
    n_geo = n_geo[front]

    full_y = vy[idx_ray]
    full_x = vx[idx_ray]
    hit_y = full_y - y0
    hit_x = full_x - x0

    dist_cam = np.linalg.norm(scene.C[pose] - locs, axis=1)
    pas_mm = float(np.median(dist_cam) / scene.f) if len(dist_cam) else 0.5

    hit_mask = np.zeros((hb, wb), dtype=bool)
    pts_map = np.zeros((hb, wb, 3), dtype=np.float64)
    n_map = np.zeros((hb, wb, 3), dtype=np.float64)
    hit_mask[hit_y, hit_x] = True
    pts_map[hit_y, hit_x] = locs
    n_map[hit_y, hit_x] = n_geo

    n_fine_map = smooth_normals_2d_bilateral(
        hit_mask, pts_map, n_map, sigma_mm=fine_sigma_mm, cos_min=0.85, pas_mm=pas_mm
    )
    n_macro_map = smooth_normals_2d_bilateral(
        hit_mask, pts_map, n_map, sigma_mm=macro_sigma_mm, cos_min=0.85, pas_mm=pas_mm
    )

    return {
        "pose": int(pose),
        "shape_full": (scene.height, scene.width),
        "bbox": (y0, y1, x0, x1),
        "mask_full": mask_full,
        "mask": mask_full[y0:y1, x0:x1],
        "hit_mask": hit_mask,
        "hit_y": hit_y.astype(np.int32),
        "hit_x": hit_x.astype(np.int32),
        "full_y": full_y.astype(np.int32),
        "full_x": full_x.astype(np.int32),
        "points": locs,
        "normals_geo": n_geo,
        "normals_fine": n_fine_map[hit_y, hit_x],
        "normals_macro": n_macro_map[hit_y, hit_x],
        "pas_mm": pas_mm,
    }


def compute_cast_shadows(
    scene: SceneP8,
    points: np.ndarray,
    n_geo: np.ndarray,
    light_dirs: np.ndarray,
    light_dists: np.ndarray,
    check_mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Teste les ombres portees exactes (borne `t < d_led - 0.5 mm`) et les ombres du plateau.

    Retourne `(mesh_shadow [N, M], turntable_shadow [N, M])`.
    """
    n_pts, n_leds = light_dists.shape
    mesh_shadow = np.zeros((n_pts, n_leds), dtype=bool)
    tt_shadow = np.zeros((n_pts, n_leds), dtype=bool)

    # 1. Occlusion par le plan horizontal du plateau tournant
    up = scene.turntable_up
    p_h = points @ up
    l_u = light_dirs @ up
    # Si le rayon descend vers le plateau (l_u < -1e-4) et coupe le plan avant la LED
    going_down = check_mask & (l_u < -1e-4)
    if going_down.any():
        with np.errstate(divide="ignore", invalid="ignore"):
            t_plane = (scene.turntable_h - p_h[:, None]) / np.where(going_down, l_u, -1.0)
        tt_shadow = going_down & (t_plane > 0.5) & (t_plane < (light_dists - 0.5))

    # 2. Occlusion par le maillage 3D avec borne stricte t < d_led - 0.5 mm
    active = check_mask & ~tt_shadow
    ii, ll = np.nonzero(active)
    if len(ii) > 0:
        for s in range(0, len(ii), SHADOW_BATCH_SIZE):
            e = min(s + SHADOW_BATCH_SIZE, len(ii))
            i_b = ii[s:e]
            l_b = ll[s:e]
            orig = points[i_b] + RAY_OFFSET_MM * n_geo[i_b]
            dirs = light_dirs[i_b, l_b]
            locs, ri, _ = scene.intersector.intersects_location(orig, dirs, multiple_hits=False)
            if len(ri):
                hit_d = np.linalg.norm(locs - orig[ri], axis=1)
                occluded = hit_d < (light_dists[i_b[ri], l_b[ri]] - 0.5)
                if occluded.any():
                    mesh_shadow[i_b[ri[occluded]], l_b[ri[occluded]]] = True

    return mesh_shadow, tt_shadow


def measure_view_streaming(
    scene: SceneP8,
    pose: int,
    geom: dict[str, Any],
    *,
    normal_key: str = "normals_macro",
    subtract_dark: bool = True,
    sat_threshold: float = 0.90,
    max_workers: int = 8,
) -> dict[str, Any]:
    """Lit en flux les M images EXR d'une seule pose pour les pixels touches de `geom` (P8)."""
    pts = geom["points"]
    n_use = geom[normal_key]
    n_geo = geom["normals_geo"]
    fy, fx = geom["full_y"], geom["full_x"]
    n_pts = len(pts)
    n_leds = scene.n_leds

    v = normalize_rows(scene.C[pose] - pts)
    sources = scene.C[pose] + scene.led_pos @ scene.R[pose].T  # [M, 3]
    axes = scene.led_axis @ scene.R[pose].T                     # [M, 3]

    l_vec = sources[None, :, :] - pts[:, None, :]               # [N, M, 3]
    d = np.linalg.norm(l_vec, axis=-1)                          # [N, M]
    l_dir = l_vec / np.maximum(d[..., None], 1e-12)
    cos_beam = np.clip(-(l_dir * axes[None, :, :]).sum(axis=-1), 0.0, None)
    E = (scene.led_i0[None, :] * (cos_beam ** scene.led_mu[None, :])) / np.maximum(d * d, 1e-6)
    nl = (l_dir * n_use[:, None, :]).sum(axis=-1)
    nl_geo = (l_dir * n_geo[:, None, :]).sum(axis=-1)
    nv = (n_use * v).sum(axis=-1)
    h = normalize_rows(l_dir + v[:, None, :])
    nh = np.clip((h * n_use[:, None, :]).sum(axis=-1), -1.0, 1.0)
    theta_h_deg = np.degrees(np.arccos(nh))

    flags = np.zeros((n_pts, n_leds), dtype=np.uint8)
    flags[nl <= 0.0] |= FLAG_NL_NEG
    flags[(nl > 0.0) & (nl_geo <= 0.0)] |= FLAG_SHADOW
    flags[:, scene.excluded[pose]] |= FLAG_LED_EXCLUDED

    check_shadow = (nl > 0.0) & (nl_geo > 0.0) & ~scene.excluded[pose][None, :]
    m_sh, tt_sh = compute_cast_shadows(scene, pts, n_geo, l_dir, d, check_shadow)
    flags[m_sh] |= FLAG_SHADOW
    flags[tt_sh] |= FLAG_TURNTABLE_SHADOW

    dark_px = scene.dark(pose)[fy, fx] if subtract_dark else np.zeros((n_pts, 3), dtype=np.float32)

    def _read_led_pixels(led_idx: int) -> tuple[np.ndarray, np.ndarray]:
        img = scene.image(pose, led_idx)
        px = img[fy, fx]
        sat = px.max(axis=-1) >= sat_threshold
        if subtract_dark:
            px = px - dark_px
        return px, sat

    rvb = np.empty((n_pts, n_leds, 3), dtype=np.float32)
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for led_idx, (px, sat) in enumerate(pool.map(_read_led_pixels, range(n_leds))):
            rvb[:, led_idx, :] = px
            flags[sat, led_idx] |= FLAG_SATURATED

    return {
        "pose": int(pose),
        "n_leds": n_leds,
        "rvb": rvb,
        "E": E.astype(np.float32),
        "l": l_dir.astype(np.float32),
        "nl": nl.astype(np.float32),
        "nv": nv.astype(np.float32),
        "theta_h": theta_h_deg.astype(np.float32),
        "flags": flags,
        "R_cam": scene.R[pose].copy(),
    }


def project_view_onto_target(
    scene: SceneP8,
    pose_src: int,
    points_tgt: np.ndarray,
    normals_tgt: np.ndarray,
    n_geo_tgt: np.ndarray,
    mask_src: np.ndarray,
    bbox_src: tuple[int, int, int, int],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Projette les points 3D de la vue cible dans une autre vue `pose_src` (avec visibilite et occlusion exacte).

    Retourne `(visible [N], y_crop [N_vis], x_crop [N_vis], weight [N_vis])`.
    """
    pc = (points_tgt - scene.C[pose_src]) @ scene.R[pose_src]
    z = pc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = scene.f * pc[:, 0] / z + scene.cx
        v = scene.f * pc[:, 1] / z + scene.cy
    to_cam = normalize_rows(scene.C[pose_src] - points_tgt)
    nv = (normals_tgt * to_cam).sum(axis=1)
    nv_geo = (n_geo_tgt * to_cam).sum(axis=1)

    y0, y1, x0, x1 = bbox_src
    hb, wb = y1 - y0, x1 - x0
    yc = v - y0
    xc = u - x0
    ok = (
        (z > 1.0)
        & (nv > 0.25)
        & (nv_geo > 0.05)
        & (yc >= 0.0)
        & (yc < hb - 1.0)
        & (xc >= 0.0)
        & (xc < wb - 1.0)
    )
    if ok.any():
        yi = np.rint(yc[ok]).astype(np.int32)
        xi = np.rint(xc[ok]).astype(np.int32)
        ok[ok] = mask_src[yi, xi]

    idx = np.flatnonzero(ok)
    if len(idx) > 0:
        d_cam = np.linalg.norm(scene.C[pose_src] - points_tgt[idx], axis=1)
        occ = np.zeros(len(idx), dtype=bool)
        for s in range(0, len(idx), SHADOW_BATCH_SIZE):
            e = min(s + SHADOW_BATCH_SIZE, len(idx))
            ib = idx[s:e]
            orig = points_tgt[ib] + RAY_OFFSET_MM * n_geo_tgt[ib]
            dirs = to_cam[ib]
            locs, ri, _ = scene.intersector.intersects_location(orig, dirs, multiple_hits=False)
            if len(ri):
                hit_d = np.linalg.norm(locs - orig[ri], axis=1)
                occ[s + ri[hit_d < (d_cam[s + ri] - 0.5)]] = True
        ok[idx[occ]] = False

    vis_idx = np.flatnonzero(ok)
    weights = np.clip(nv[vis_idx], 0.0, 1.0) ** 2
    return ok, yc[vis_idx].astype(np.float32), xc[vis_idx].astype(np.float32), weights.astype(np.float32)

"""Lecteur des donnees reelles (MARTINE) et du banc de synthese, sans jamais lire `verite/` pour l'entrainement.

Conventions (`docs/martine.md`) :
- `sfm.json` d'AliceVision, `W = diag(1, -1, -1)`, `R_gt = W @ R_sfm`, `C_gt = W @ C_sfm`.
- `cx = largeur / 2 + principalPoint[0]`, `f = focalLength * largeur / sensorWidth`.
- LED dans le repere du maillage : `X_led = C_gt + R_gt @ S_cam`, axe `a_led = R_gt @ axis_cam`.
- Eclairement : `E = I0 * max(0, a . (-l))^mu / d^2`.

`load_view_patch` ne lit que `mvps/<tier>/`, `dark/`, `masks/`, `gt/gt.ply` et la calibration des LED. La verite
terrain n'est accessible que par `load_eval_ground_truth_view`, reservee a l'evaluation.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import torch

from .merl import compute_geom_film
from .types import ChartBatch, NOISE_A_DEFAULT, NOISE_B_DEFAULT, W_MARTINE

BENCHMARK_NAMES: tuple[str, ...] = ("banc-synthese", "synthetic", "synthetic-cluster")
_TRAINING_GUARD: contextvars.ContextVar[bool] = contextvars.ContextVar("reseau_voisinage_training_guard", default=False)


class TrainingDataLeakError(RuntimeError):
    """Un acces d'entrainement a touche le banc de synthese (evaluation) ou une verite terrain."""


def assert_no_benchmark_path(path: Path | str) -> None:
    """Leve `TrainingDataLeakError` si un composant du chemin designe le banc (`banc-synthese`, `synthetic*`)."""
    for part in Path(str(path)).parts:
        low = part.lower()
        if low.startswith("banc-synthese") or low.startswith("synthetic"):
            raise TrainingDataLeakError(f"acces d'entrainement au banc interdit : {path}")


def _assert_not_verite(path: Path | str) -> None:
    """Refuse tout chemin qui passe par un dossier `verite/` sous la racine des donnees."""
    p = Path(str(path))
    root = os.environ.get("MATERIALS_SEG_DATA")
    if root:
        try:
            p = p.relative_to(Path(root))
        except ValueError:
            pass
    if any(part.lower() == "verite" for part in p.parts):
        raise TrainingDataLeakError(f"lecture de verite/ interdite hors evaluation : {path}")


@contextlib.contextmanager
def training_path_guard() -> Iterator[None]:
    """Dans ce contexte, toute resolution de dossier vers le banc de synthese leve `TrainingDataLeakError`."""
    token = _TRAINING_GUARD.set(True)
    try:
        yield
    finally:
        _TRAINING_GUARD.reset(token)


def get_data_root() -> Path:
    root = os.environ.get("MATERIALS_SEG_DATA")
    if not root:
        raise RuntimeError(
            "variable d'environnement MATERIALS_SEG_DATA absente : indiquer la racine des donnees "
            "(sous-dossiers martine/, materials/, synthetic/, derived/)"
        )
    return Path(root)


def resolve_dataset_dir(jeu: str, objet: str, tier: str = "d8", auto_download: bool = False) -> tuple[Path, Path]:
    """Rend `(dataset_root, object_dir)`. `synthetic` retombe sur `synthetic-cluster` si l'objet n'y est que la."""
    root = get_data_root()
    jeu_dir = jeu
    if jeu == "synthetic" and not (root / "synthetic" / objet).is_dir() and (root / "synthetic-cluster" / objet).is_dir():
        jeu_dir = "synthetic-cluster"
    if _TRAINING_GUARD.get():
        assert_no_benchmark_path(Path(jeu_dir) / objet)
    object_dir = root / jeu_dir / objet
    if auto_download and not (object_dir / "mvps" / tier / "sfm.json").exists():
        import donnees

        donnees.assurer(jeu_dir, objet, tier, verite=False)
    return root / jeu_dir, object_dir


def load_led_calibration(dataset_root: Path, model: str = "anisotropic") -> dict[str, np.ndarray]:
    """`position [M, 3]`, `axis [M, 3]`, `mu [M]`, `I0 [M]` (repere camera, mm). `M` vient du fichier (P8)."""
    path = Path(dataset_root) / "calibration" / "lights" / f"{model}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    leds = sorted(data["leds"], key=lambda d: d.get("index", 0))
    return {
        "position": np.array([d["position"] for d in leds], dtype=np.float64).reshape(-1, 3),
        "axis": np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64).reshape(-1, 3),
        "mu": np.array([d.get("mu", 0.0) for d in leds], dtype=np.float64),
        "I0": np.array([d["I0"] for d in leds], dtype=np.float64),
    }


def load_led_exclusions(dataset_root: Path, objet: str) -> set[tuple[int, int]]:
    """Paires `(pose_idx, led_idx)` a ecarter (`docs/mvps_led_exclusions.json`), tous objets et objet courant."""
    path = Path(dataset_root) / "docs" / "mvps_led_exclusions.json"
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    excluded: set[tuple[int, int]] = set()
    sources = [data.get("all_objects", {}).get("leds", {}), data.get("per_object", {}).get("objects", {}).get(objet, {})]
    for source in sources:
        for led, poses in source.items():
            for pose in poses:
                excluded.add((int(pose), int(led)))
    return excluded


def _read_exr(path: Path) -> np.ndarray:
    import OpenEXR

    _assert_not_verite(path)
    return np.asarray(OpenEXR.File(str(path)).channels()["RGB"].pixels, dtype=np.float32)


def _read_mask(path: Path) -> np.ndarray:
    from PIL import Image

    _assert_not_verite(path)
    with Image.open(path) as im:
        return np.asarray(im.convert("L")) > 127


def _load_cameras(object_dir: Path, tier: str) -> dict:
    path = object_dir / "mvps" / tier / "sfm.json"
    _assert_not_verite(path)
    sfm = json.loads(path.read_text(encoding="utf-8"))
    transforms = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    views = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
    n = len(views)
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == views[0]["intrinsicId"])
    width, height = int(intr["width"]), int(intr["height"])
    r_gt = np.stack([W_MARTINE @ np.array(transforms[views[k]["poseId"]]["rotation"], float).reshape(3, 3) for k in range(n)])
    c_gt = np.stack([W_MARTINE @ np.array(transforms[views[k]["poseId"]]["center"], float) for k in range(n)])
    return {
        "R": r_gt,
        "C": c_gt,
        "f": float(intr["focalLength"]) * width / float(intr["sensorWidth"]),
        "cx": width / 2 + float(intr["principalPoint"][0]),
        "cy": height / 2 + float(intr["principalPoint"][1]),
        "width": width,
        "height": height,
    }


def _select_window(mask: np.ndarray, patch_size: int, center_yx: tuple[int, int] | None) -> tuple[int, int]:
    """Coin haut gauche `(y0, x0)` de la fenetre `patch_size`, la mieux couverte par le masque si `center_yx` manque."""
    h, w = mask.shape
    if patch_size > min(h, w):
        raise ValueError(f"fenetre {patch_size} plus grande que l'image {h}x{w}")
    if center_yx is not None:
        y0 = int(np.clip(center_yx[0] - patch_size // 2, 0, h - patch_size))
        x0 = int(np.clip(center_yx[1] - patch_size // 2, 0, w - patch_size))
        return y0, x0
    integral = np.pad(mask.astype(np.float64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    p = patch_size
    cover = (integral[p:, p:] - integral[:-p, p:] - integral[p:, :-p] + integral[:-p, :-p]) / (p * p)
    best = cover >= cover.max() - 1e-9
    ys, xs = np.nonzero(best)
    if mask.any():
        cy, cx = (np.argwhere(mask).mean(axis=0))
    else:
        cy, cx = h / 2, w / 2
    dist = (ys + p / 2 - cy) ** 2 + (xs + p / 2 - cx) ** 2
    i = int(np.argmin(dist))
    return int(ys[i]), int(xs[i])


@functools.lru_cache(maxsize=2)
def _load_mesh(path: str):
    import trimesh

    mesh = trimesh.load(path, process=False)
    verts = np.ascontiguousarray(mesh.vertices, dtype=np.float32)
    faces = np.ascontiguousarray(mesh.faces, dtype=np.int32)
    return verts, faces


def _moller_trumbore_batch(
    v0: np.ndarray,
    v1: np.ndarray,
    v2: np.ndarray,
    rx: np.ndarray,
    ry: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Intersection rayon-triangle exacte (origine = (0,0,0), rayon r = (rx, ry, 1)).

    Rend `(hit_mask, z_hit)` en float64 pour les paires `(triangle, pixel)` passees en entree.
    """
    e1 = v1 - v0
    e2 = v2 - v0
    # pvec = r x e2 avec r = (rx, ry, 1)
    px = ry * e2[:, 2] - e2[:, 1]
    py = e2[:, 0] - rx * e2[:, 2]
    pz = rx * e2[:, 1] - ry * e2[:, 0]

    det = e1[:, 0] * px + e1[:, 1] * py + e1[:, 2] * pz
    ok = np.abs(det) > 1e-12
    inv_det = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)

    # tvec = -v0
    u_b = -(v0[:, 0] * px + v0[:, 1] * py + v0[:, 2] * pz) * inv_det
    ok &= (u_b >= -1e-6) & (u_b <= 1.0 + 1e-6)
    if not ok.any():
        return ok, np.empty(0, dtype=np.float64)

    # qvec = (-v0) x e1
    qx = -v0[:, 1] * e1[:, 2] + v0[:, 2] * e1[:, 1]
    qy = -v0[:, 2] * e1[:, 0] + v0[:, 0] * e1[:, 2]
    qz = -v0[:, 0] * e1[:, 1] + v0[:, 1] * e1[:, 0]

    v_b = (rx * qx + ry * qy + qz) * inv_det
    ok &= (v_b >= -1e-6) & (u_b + v_b <= 1.0 + 1e-6)
    z_hit = (e2[:, 0] * qx + e2[:, 1] * qy + e2[:, 2] * qz) * inv_det
    ok &= z_hit > 1e-4
    return ok, z_hit


def _cast_pinhole_roi(
    mesh_path: Path,
    rot: np.ndarray,
    cen: np.ndarray,
    f: float,
    cx: float,
    cy: float,
    y0: int,
    x0: int,
    h: int,
    w: int,
    mask_roi: np.ndarray | None = None,
    face_chunk: int = 400_000,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Lancer de rayons exact par camera stenope sur la fenetre `[y0:y0+h, x0:x0+w]`.

    Sans `rtree` ni `embreex`, en memoire bornee (< 500 Mo meme sur 16M de faces) : projette les boites englobantes
    des triangles dans l'image puis teste l'intersection 3D exacte de Moller-Trumbore sur chaque pixel couvert.
    Rend `(points [h, w, 3], normals [h, w, 3], hit [h, w], best_z [h, w])`.
    """
    _assert_not_verite(mesh_path)
    verts, faces = _load_mesh(str(mesh_path))
    rot32 = np.asarray(rot, dtype=np.float32)
    cen32 = np.asarray(cen, dtype=np.float32)
    p_cam = (verts - cen32[None, :]) @ rot32  # [V, 3] float32

    best_z = np.full((h, w), np.inf, dtype=np.float64)
    best_tri = np.full((h, w), -1, dtype=np.int32)
    x1_max = x0 + w - 1
    y1_max = y0 + h - 1
    inv_f = 1.0 / float(f)
    mask_bool = np.asarray(mask_roi, dtype=bool) if mask_roi is not None else None

    def _apply_hits(tri_g: np.ndarray, py: np.ndarray, px: np.ndarray, z_vals: np.ndarray) -> None:
        if z_vals.size == 0:
            return
        ly = py - y0
        lx = px - x0
        # Ne conserve que les impacts qui ameliorent strictement best_z
        better = z_vals < best_z[ly, lx]
        if not better.any():
            return
        ly, lx, z_vals, tri_g = ly[better], lx[better], z_vals[better], tri_g[better]
        # Tri decroissant : le plus petit z ecrit en dernier (Z-buffer exact)
        order = np.argsort(z_vals)[::-1]
        ly, lx, z_vals, tri_g = ly[order], lx[order], z_vals[order], tri_g[order]
        best_z[ly, lx] = z_vals
        best_tri[ly, lx] = tri_g

    n_faces = len(faces)
    for f0 in range(0, n_faces, face_chunk):
        f1 = min(n_faces, f0 + face_chunk)
        fc = faces[f0:f1]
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

        umin = np.minimum(np.minimum(u0, u1), u2)
        umax = np.maximum(np.maximum(u0, u1), u2)
        vmin = np.minimum(np.minimum(v0p, v1p), v2p)
        vmax = np.maximum(np.maximum(v0p, v1p), v2p)

        ix0 = np.maximum(x0, np.ceil(umin - 1e-5).astype(np.int64))
        ix1 = np.minimum(x1_max, np.floor(umax + 1e-5).astype(np.int64))
        iy0 = np.maximum(y0, np.ceil(vmin - 1e-5).astype(np.int64))
        iy1 = np.minimum(y1_max, np.floor(vmax + 1e-5).astype(np.int64))

        valid = (ix0 <= ix1) & (iy0 <= iy1)
        if not valid.any():
            continue

        sel = np.flatnonzero(valid)
        tri_global = (f0 + idx_f[sel]).astype(np.int32)
        t0, t1, t2 = t0[sel].astype(np.float64), t1[sel].astype(np.float64), t2[sel].astype(np.float64)
        ix0, ix1, iy0, iy1 = ix0[sel], ix1[sel], iy0[sel], iy1[sel]

        nx_box = ix1 - ix0 + 1
        ny_box = iy1 - iy0 + 1
        area = nx_box * ny_box

        # Cas rapide 1 : triangles couvrant exactement 1 centre de pixel (majorite sur maillages denses)
        one = area == 1
        if one.any():
            py1 = iy0[one]
            px1 = ix0[one]
            tg1 = tri_global[one]
            s1 = np.flatnonzero(one)
            if mask_bool is not None:
                m_ok = mask_bool[py1 - y0, px1 - x0]
                py1, px1, tg1, s1 = py1[m_ok], px1[m_ok], tg1[m_ok], s1[m_ok]
            if py1.size > 0:
                rx1 = (px1 - cx) * inv_f
                ry1 = (py1 - cy) * inv_f
                ok1, zh1 = _moller_trumbore_batch(t0[s1], t1[s1], t2[s1], rx1, ry1)
                if ok1.any():
                    _apply_hits(tg1[ok1], py1[ok1], px1[ok1], zh1[ok1])

        # Cas 2 : petits triangles (2 a 64 pixels), expansion vectorisee par paquets bornes
        small = (area >= 2) & (area <= 64)
        if small.any():
            s_idx = np.flatnonzero(small)
            pair_cap = 400_000
            start_s = 0
            while start_s < s_idx.size:
                # Avance jusqu'a environ pair_cap paires
                cs = np.cumsum(area[s_idx[start_s:]])
                end_rel = int(np.searchsorted(cs, pair_cap, side="right"))
                end_rel = max(end_rel, 1)
                cur = s_idx[start_s : start_s + end_rel]
                start_s += end_rel

                a_cur = area[cur]
                nx_cur = nx_box[cur]
                rep_tri = np.repeat(cur, a_cur)
                # Offset local 0..area-1 dans chaque boite
                offsets = np.arange(rep_tri.size, dtype=np.int64) - np.repeat(
                    np.cumsum(a_cur) - a_cur, a_cur
                )
                nx_rep = np.repeat(nx_cur, a_cur)
                py_s = np.repeat(iy0[cur], a_cur) + (offsets // nx_rep)
                px_s = np.repeat(ix0[cur], a_cur) + (offsets % nx_rep)
                if mask_bool is not None:
                    m_ok = mask_bool[py_s - y0, px_s - x0]
                    rep_tri, py_s, px_s = rep_tri[m_ok], py_s[m_ok], px_s[m_ok]
                if py_s.size > 0:
                    rx_s = (px_s - cx) * inv_f
                    ry_s = (py_s - cy) * inv_f
                    ok_s, zh_s = _moller_trumbore_batch(t0[rep_tri], t1[rep_tri], t2[rep_tri], rx_s, ry_s)
                    if ok_s.any():
                        _apply_hits(tri_global[rep_tri[ok_s]], py_s[ok_s], px_s[ok_s], zh_s[ok_s])

        # Cas 3 : grands triangles (> 64 pixels, ex. plans synthetiques basse resolution)
        large = area > 64
        if large.any():
            for li in np.flatnonzero(large):
                yy_l, xx_l = np.mgrid[iy0[li] : iy1[li] + 1, ix0[li] : ix1[li] + 1]
                py_l = yy_l.ravel()
                px_l = xx_l.ravel()
                if mask_bool is not None:
                    m_ok = mask_bool[py_l - y0, px_l - x0]
                    py_l, px_l = py_l[m_ok], px_l[m_ok]
                if py_l.size == 0:
                    continue
                rx_l = (px_l - cx) * inv_f
                ry_l = (py_l - cy) * inv_f
                v0_l = np.broadcast_to(t0[li], (py_l.size, 3))
                v1_l = np.broadcast_to(t1[li], (py_l.size, 3))
                v2_l = np.broadcast_to(t2[li], (py_l.size, 3))
                ok_l, zh_l = _moller_trumbore_batch(v0_l, v1_l, v2_l, rx_l, ry_l)
                if ok_l.any():
                    tg_l = np.full(int(ok_l.sum()), tri_global[li], dtype=np.int32)
                    _apply_hits(tg_l, py_l[ok_l], px_l[ok_l], zh_l[ok_l])

    hit = best_tri >= 0
    points = np.full((h, w, 3), np.nan, dtype=np.float64)
    normals = np.full((h, w, 3), np.nan, dtype=np.float64)
    if hit.any():
        hy, hx = np.nonzero(hit)
        zh = best_z[hy, hx]
        p_hit_cam = np.stack([((hx + x0) - cx) * inv_f * zh, ((hy + y0) - cy) * inv_f * zh, zh], axis=-1)
        points[hy, hx] = np.asarray(cen, dtype=np.float64)[None, :] + p_hit_cam @ np.asarray(rot, dtype=np.float64).T
        tri_hit = faces[best_tri[hy, hx]]
        v0w = verts[tri_hit[:, 0]].astype(np.float64)
        v1w = verts[tri_hit[:, 1]].astype(np.float64)
        v2w = verts[tri_hit[:, 2]].astype(np.float64)
        nrm = np.cross(v1w - v0w, v2w - v0w)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-30)
        normals[hy, hx] = nrm
    return points, normals, hit, best_z


def _unit(a: np.ndarray) -> np.ndarray:
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-30)


def load_view_patch(
    jeu: str,
    objet: str,
    pose_idx: int = 0,
    tier: str = "d8",
    patch_size: int = 64,
    center_yx: tuple[int, int] | None = None,
    max_leds: int | None = None,
    auto_download: bool = False,
    use_mesh_normals: bool = True,
    led_model: str = "anisotropic",
) -> ChartBatch:
    """Charte `patch_size x patch_size` d'une pose sous toutes ses LED, pour l'inference ou l'entrainement reel.

    Ne lit jamais `verite/`. Rend un `ChartBatch` de `B = 1`, `K` = nombre de LED retenues (exclusions retirees),
    sans cibles (`site_material_ids`, `edge_labels` a `None`).
    """
    dataset_root, object_dir = resolve_dataset_dir(jeu, objet, tier, auto_download)
    cams = _load_cameras(object_dir, tier)
    n_poses = len(cams["R"])
    if not 0 <= pose_idx < n_poses:
        raise IndexError(f"pose {pose_idx} hors de [0, {n_poses})")
    rot, cen = cams["R"][pose_idx], cams["C"][pose_idx]
    f, cx, cy = cams["f"], cams["cx"], cams["cy"]

    mvps = object_dir / "mvps" / tier
    mask_full = _read_mask(mvps / "masks" / f"pose_{pose_idx:02d}.png")
    y0, x0 = _select_window(mask_full, patch_size, center_yx)
    sl = (slice(y0, y0 + patch_size), slice(x0, x0 + patch_size))
    mask = mask_full[sl]

    vv, uu = np.mgrid[y0:y0 + patch_size, x0:x0 + patch_size]
    local = np.stack([(uu - cx) / f, (vv - cy) / f, np.ones_like(uu, dtype=np.float64)], axis=-1).reshape(-1, 3)
    dirs = _unit(local @ rot.T)

    if use_mesh_normals:
        pts_2d, nrm_2d, hit_2d, _ = _cast_pinhole_roi(
            object_dir / "gt" / "gt.ply", rot, cen, f, cx, cy, y0, x0, patch_size, patch_size
        )
        pts = pts_2d.reshape(-1, 3)
        nrm = nrm_2d.reshape(-1, 3)
        hit = hit_2d.reshape(-1)
        if not hit.any():
            raise RuntimeError("aucun rayon ne touche le maillage dans la fenetre choisie")
        median_dist = np.median(np.linalg.norm(pts[hit] - cen, axis=1))
        pts[~hit] = cen + dirs[~hit] * median_dist
        nrm[~hit] = -dirs[~hit]
    else:
        mean_dist = float(np.linalg.norm(cen))
        pts = cen + dirs * mean_dist
        nrm = np.broadcast_to(-rot[:, 2], dirs.shape).copy()
        hit = np.ones(len(dirs), dtype=bool)
    to_cam = cen - pts
    flip = (nrm * to_cam).sum(axis=1) < 0
    nrm[flip] *= -1.0
    pts = pts.reshape(patch_size, patch_size, 3)
    nrm = nrm.reshape(patch_size, patch_size, 3)
    hit = hit.reshape(patch_size, patch_size)

    view = _unit(cen - pts)
    dist_cam = np.linalg.norm(cen - pts, axis=-1)
    pixel_size_mm = float(np.median(dist_cam) / f)

    leds = load_led_calibration(dataset_root, led_model)
    n_leds = len(leds["I0"])
    excluded = load_led_exclusions(dataset_root, objet)
    kept = [m for m in range(n_leds) if (pose_idx, m) not in excluded]
    if max_leds is not None and len(kept) > max_leds:
        kept = [kept[i] for i in np.unique(np.linspace(0, len(kept) - 1, max_leds).round().astype(int))]
    if not kept:
        raise RuntimeError(f"aucune LED utilisable a la pose {pose_idx}")

    x_led = cen + (rot @ leds["position"][kept].T).T
    a_led = (rot @ leds["axis"][kept].T).T
    a_led = _unit(a_led)
    delta = x_led[:, None, None, :] - pts[None]
    dist = np.linalg.norm(delta, axis=-1)
    l_o = delta / np.maximum(dist, 1e-30)[..., None]
    cos_axis = np.maximum(0.0, (a_led[:, None, None, :] * (-l_o)).sum(axis=-1))
    energy = leds["I0"][kept][:, None, None] * cos_axis ** leds["mu"][kept][:, None, None] / dist**2

    dark = _read_exr(mvps / "dark" / f"pose_{pose_idx:02d}.exr")[sl]
    radiance = np.stack(
        [(_read_exr(mvps / "images" / f"pose_{pose_idx:02d}" / f"lighting_{m:02d}.exr")[sl] - dark).transpose(2, 0, 1)
         for m in kept]
    )

    lit = (nrm[None] * l_o).sum(axis=-1) > 0.0
    valid = lit & mask[None] & hit[None]

    def t(a: np.ndarray) -> torch.Tensor:
        return torch.from_numpy(np.ascontiguousarray(a)).to(torch.float32)

    k = len(kept)
    light_dirs = t(l_o.transpose(0, 3, 1, 2))[None]
    view_dirs = t(np.broadcast_to(view.transpose(2, 0, 1), (k, 3, patch_size, patch_size)))[None]
    normals = t(nrm.transpose(2, 0, 1))[None]
    irradiance = t(energy)[None]
    kappa = torch.ones(1, dtype=torch.float32)
    tan_u = _unit(np.gradient(pts, axis=1))
    tan_v = _unit(np.gradient(pts, axis=0))

    return ChartBatch(
        radiance=t(radiance)[None],
        irradiance=irradiance,
        light_dirs=light_dirs,
        view_dirs=view_dirs,
        normals_mesh=normals,
        valid_mask=torch.from_numpy(valid)[None],
        led_ids=torch.tensor([kept], dtype=torch.int64),
        view_ids=torch.zeros(1, k, dtype=torch.int64),
        geom_film=compute_geom_film(light_dirs, view_dirs, normals, irradiance, 1.0, kappa),
        kappa=kappa,
        pixel_size_mm=pixel_size_mm,
        tangent_u=t(tan_u.transpose(2, 0, 1))[None],
        tangent_v=t(tan_v.transpose(2, 0, 1))[None],
        noise_a=torch.tensor([NOISE_A_DEFAULT], dtype=torch.float32),
        noise_b=torch.tensor([NOISE_B_DEFAULT], dtype=torch.float32),
        meta={
            "jeu": jeu,
            "objet": objet,
            "tier": tier,
            "pose_idx": pose_idx,
            "window_yx": (y0, x0),
            "led_indices": list(kept),
            "num_leds_calibrated": n_leds,
            "mask_coverage": float(mask.mean()),
            "mesh_hit_fraction": float(hit.mean()),
            "dataset_root": str(dataset_root),
            "use_mesh_normals": use_mesh_normals,
        },
    )


def _select_neighbor_poses(cams: dict, pose_idx: int, n_views: int) -> list[int]:
    """Choisit `pose_idx` suivi de `n_views - 1` poses reparties a 360 deg autour de `pose_idx` (12..62 deg).

    Un echantillonnage angulaire par point le plus eloigne (farthest-point) evite d'empiler toutes les vues d'un
    seul cote et maximise la couverture speculaire de l'hemisphere visible sur les objets courbes.
    """
    n_poses = len(cams["C"])
    if n_views <= 1 or n_poses <= 1:
        return [pose_idx]
    dirs = _unit(cams["C"])
    cos_to_anchor = np.clip(dirs @ dirs[pose_idx], -1.0, 1.0)
    ang_anchor = np.degrees(np.arccos(cos_to_anchor))
    cos_all = np.clip(dirs @ dirs.T, -1.0, 1.0)
    ang_all = np.degrees(np.arccos(cos_all))

    preferred = [i for i in range(n_poses) if i != pose_idx and 12.0 <= ang_anchor[i] <= 62.0]
    fallback = [i for i in range(n_poses) if i != pose_idx and i not in preferred and ang_anchor[i] <= 78.0]
    rest = [i for i in range(n_poses) if i != pose_idx and i not in preferred and i not in fallback]

    chosen = [pose_idx]
    for pool in (preferred, fallback, rest):
        rem = list(pool)
        while len(chosen) < n_views and rem:
            # Choisit le candidat maximisant la distance angulaire minimale aux poses deja retenues
            best_i = max(rem, key=lambda idx: (min(float(ang_all[idx, c]) for c in chosen), -abs(float(ang_anchor[idx]) - 35.0)))
            chosen.append(best_i)
            rem.remove(best_i)
    return chosen


def _sample_view_at_points(
    object_dir: Path,
    tier: str,
    pose_idx: int,
    cams: dict,
    leds: dict[str, np.ndarray],
    excluded: set[tuple[int, int]],
    pts: np.ndarray,
    nrm: np.ndarray,
    anchor_hit: np.ndarray,
    max_leds: int | None,
    pixel_size_mm: float,
    check_occlusion: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[int]] | None:
    """Reprojette les points 3D `pts [H, W, 3]` dans `pose_idx` et echantillonne ses LED valides."""
    rot, cen = cams["R"][pose_idx], cams["C"][pose_idx]
    f, cx, cy = cams["f"], cams["cx"], cams["cy"]
    w_img, h_img = cams["width"], cams["height"]
    h, w, _ = pts.shape

    p_cam = (pts - cen[None, None, :]) @ rot
    z = p_cam[..., 2]
    u = f * (p_cam[..., 0] / np.where(np.abs(z) > 1e-6, z, 1e-6)) + cx
    v = f * (p_cam[..., 1] / np.where(np.abs(z) > 1e-6, z, 1e-6)) + cy
    in_bounds = (z > 1e-3) & (u >= 0.0) & (u <= w_img - 1.0) & (v >= 0.0) & (v <= h_img - 1.0)

    view = _unit(cen[None, None, :] - pts)
    front = (nrm * view).sum(axis=-1) > 0.15

    mvps = object_dir / "mvps" / tier
    mask_full = _read_mask(mvps / "masks" / f"pose_{pose_idx:02d}.png")
    ui = np.clip(np.round(u).astype(np.int64), 0, w_img - 1)
    vi = np.clip(np.round(v).astype(np.int64), 0, h_img - 1)
    in_mask = mask_full[vi, ui]
    vis_cam = anchor_hit & in_bounds & front & in_mask

    if check_occlusion and vis_cam.any():
        mesh_path = object_dir / "gt" / "gt.ply"
        ys_c = vi[vis_cam]
        xs_c = ui[vis_cam]
        oy0, oy1 = max(0, int(ys_c.min()) - 1), min(h_img, int(ys_c.max()) + 2)
        ox0, ox1 = max(0, int(xs_c.min()) - 1), min(w_img, int(xs_c.max()) + 2)
        _, _, hit_nb, z_nb = _cast_pinhole_roi(
            mesh_path, rot, cen, f, cx, cy, oy0, ox0, oy1 - oy0, ox1 - ox0, mask_roi=mask_full[oy0:oy1, ox0:ox1]
        )
        ly_c = np.clip(vi - oy0, 0, oy1 - oy0 - 1)
        lx_c = np.clip(ui - ox0, 0, ox1 - ox0 - 1)
        z_tol = max(3.0 * pixel_size_mm, 1.5)
        unocc = hit_nb[ly_c, lx_c] & (z <= z_nb[ly_c, lx_c] + z_tol)
        vis_cam = vis_cam & unocc

    if not vis_cam.any():
        return None

    n_leds = len(leds["I0"])
    kept = [m for m in range(n_leds) if (pose_idx, m) not in excluded]
    if max_leds is not None and len(kept) > max_leds:
        kept = [kept[i] for i in np.unique(np.linspace(0, len(kept) - 1, max_leds).round().astype(int))]
    if not kept:
        return None

    x_led = cen + (rot @ leds["position"][kept].T).T
    a_led = _unit((rot @ leds["axis"][kept].T).T)
    delta = x_led[:, None, None, :] - pts[None]
    dist = np.linalg.norm(delta, axis=-1)
    l_o = delta / np.maximum(dist, 1e-30)[..., None]
    cos_axis = np.maximum(0.0, (a_led[:, None, None, :] * (-l_o)).sum(axis=-1))
    energy = leds["I0"][kept][:, None, None] * cos_axis ** leds["mu"][kept][:, None, None] / dist**2

    # Recadrage a la boite englobante des projections pour economiser la memoire lors de grid_sample
    ys_v = vi[vis_cam]
    xs_v = ui[vis_cam]
    by0, by1 = max(0, int(ys_v.min()) - 2), min(h_img, int(ys_v.max()) + 3)
    bx0, bx1 = max(0, int(xs_v.min()) - 2), min(w_img, int(xs_v.max()) + 3)
    sl_b = (slice(by0, by1), slice(bx0, bx1))
    bh, bw = by1 - by0, bx1 - bx0

    dark = _read_exr(mvps / "dark" / f"pose_{pose_idx:02d}.exr")[sl_b]
    imgs = np.stack(
        [(_read_exr(mvps / "images" / f"pose_{pose_idx:02d}" / f"lighting_{m:02d}.exr")[sl_b] - dark).transpose(2, 0, 1)
         for m in kept],
        axis=0,
    )  # [K_p, 3, bh, bw]

    # Echantillonnage bilineaire vectorise via torch.nn.functional.grid_sample
    gx = 2.0 * ((u - bx0) / max(bw - 1, 1)) - 1.0
    gy = 2.0 * ((v - by0) / max(bh - 1, 1)) - 1.0
    grid = torch.from_numpy(np.stack([gx, gy], axis=-1).astype(np.float32))[None]  # [1, H, W, 2]
    imgs_t = torch.from_numpy(np.ascontiguousarray(imgs)).to(torch.float32)  # [K_p, 3, bh, bw]
    sampled = torch.nn.functional.grid_sample(
        imgs_t,
        grid.expand(len(kept), -1, -1, -1),
        mode="bilinear",
        padding_mode="border",
        align_corners=True,
    ).numpy()  # [K_p, 3, H, W]

    lit = (nrm[None] * l_o).sum(axis=-1) > 0.0
    valid = lit & vis_cam[None]
    sampled = np.where(valid[:, None, :, :], sampled, 0.0)
    view_k = np.broadcast_to(view.transpose(2, 0, 1), (len(kept), 3, h, w)).copy()
    return sampled, energy, l_o.transpose(0, 3, 1, 2), view_k, valid, kept


def load_view_roi(
    jeu: str,
    objet: str,
    pose_idx: int = 0,
    tier: str = "d8",
    n_views: int = 1,
    max_leds_per_view: int | None = None,
    auto_download: bool = False,
    use_mesh_normals: bool = True,
    led_model: str = "anisotropic",
    pad_multiple: int = 4,
    margin_px: int = 4,
) -> tuple[ChartBatch, dict]:
    """Charge toute la boite englobante avant-plan de `pose_idx` (en vue unique ou multi-vues `n_views >= 2`).

    Ne lit jamais `verite/`. Retourne `(ChartBatch, roi_meta)` ou `roi_meta` contient la position `(y0, x0, h, w)`
    dans l'image complete, `fg_mask [h, w]` et `mean_rgb [h, w, 3]` pour la visualisation.
    """
    dataset_root, object_dir = resolve_dataset_dir(jeu, objet, tier, auto_download)
    cams = _load_cameras(object_dir, tier)
    n_poses = len(cams["R"])
    if not 0 <= pose_idx < n_poses:
        raise IndexError(f"pose {pose_idx} hors de [0, {n_poses})")

    mvps = object_dir / "mvps" / tier
    mask_full = _read_mask(mvps / "masks" / f"pose_{pose_idx:02d}.png")
    h_img, w_img = mask_full.shape
    ys, xs = np.nonzero(mask_full)
    if ys.size == 0:
        raise RuntimeError(f"masque vide pour {objet} pose {pose_idx}")

    y0 = max(0, int(ys.min()) - margin_px)
    x0 = max(0, int(xs.min()) - margin_px)
    y1 = min(h_img, int(ys.max()) + 1 + margin_px)
    x1 = min(w_img, int(xs.max()) + 1 + margin_px)
    # Aligne les dimensions sur un multiple de pad_multiple (pyramide 3 niveaux)
    h = int(np.ceil((y1 - y0) / pad_multiple) * pad_multiple)
    w = int(np.ceil((x1 - x0) / pad_multiple) * pad_multiple)
    if y0 + h > h_img:
        y0 = max(0, h_img - h)
        h = ((h_img - y0) // pad_multiple) * pad_multiple
    if x0 + w > w_img:
        x0 = max(0, w_img - w)
        w = ((w_img - x0) // pad_multiple) * pad_multiple
    sl = (slice(y0, y0 + h), slice(x0, x0 + w))
    mask = mask_full[sl]

    rot, cen = cams["R"][pose_idx], cams["C"][pose_idx]
    f, cx, cy = cams["f"], cams["cx"], cams["cy"]
    vv, uu = np.mgrid[y0:y0 + h, x0:x0 + w]
    local = np.stack([(uu - cx) / f, (vv - cy) / f, np.ones_like(uu, dtype=np.float64)], axis=-1).reshape(-1, 3)
    dirs = _unit(local @ rot.T)

    mesh_path = object_dir / "gt" / "gt.ply"
    check_occ = False
    if use_mesh_normals:
        pts_2d, nrm_2d, hit_2d, _ = _cast_pinhole_roi(
            mesh_path, rot, cen, f, cx, cy, y0, x0, h, w, mask_roi=mask
        )
        pts = pts_2d.reshape(-1, 3)
        nrm = nrm_2d.reshape(-1, 3)
        hit = hit_2d.reshape(-1)
        if not hit.any():
            raise RuntimeError("aucun rayon ne touche le maillage sur la ROI")
        median_dist = float(np.median(np.linalg.norm(pts[hit] - cen, axis=1)))
        pts[~hit] = cen + dirs[~hit] * median_dist
        nrm[~hit] = -dirs[~hit]
        # Z-buffer pinhole exact rapide et borne en memoire meme sur 16M de faces
        check_occ = True
    else:
        mean_dist = float(np.linalg.norm(cen))
        pts = cen + dirs * mean_dist
        nrm = np.broadcast_to(-rot[:, 2], dirs.shape).copy()
        hit = mask.ravel().copy()

    to_cam = cen - pts
    flip = (nrm * to_cam).sum(axis=1) < 0
    nrm[flip] *= -1.0
    pts = pts.reshape(h, w, 3)
    nrm = nrm.reshape(h, w, 3)
    hit = hit.reshape(h, w)

    view0 = _unit(cen - pts)
    dist_cam = np.linalg.norm(cen - pts, axis=-1)
    pixel_size_mm = float(np.median(dist_cam[mask & hit]) / f)

    leds = load_led_calibration(dataset_root, led_model)
    n_leds = len(leds["I0"])
    excluded = load_led_exclusions(dataset_root, objet)

    # Vue ancre (pose_idx) : lecture directe sans re-echantillonnage
    kept0 = [m for m in range(n_leds) if (pose_idx, m) not in excluded]
    if max_leds_per_view is not None and len(kept0) > max_leds_per_view:
        kept0 = [kept0[i] for i in np.unique(np.linspace(0, len(kept0) - 1, max_leds_per_view).round().astype(int))]
    if not kept0:
        raise RuntimeError(f"aucune LED utilisable a la pose {pose_idx}")

    x_led0 = cen + (rot @ leds["position"][kept0].T).T
    a_led0 = _unit((rot @ leds["axis"][kept0].T).T)
    delta0 = x_led0[:, None, None, :] - pts[None]
    dist0 = np.linalg.norm(delta0, axis=-1)
    l_o0 = delta0 / np.maximum(dist0, 1e-30)[..., None]
    cos_a0 = np.maximum(0.0, (a_led0[:, None, None, :] * (-l_o0)).sum(axis=-1))
    energy0 = leds["I0"][kept0][:, None, None] * cos_a0 ** leds["mu"][kept0][:, None, None] / dist0**2

    dark0 = _read_exr(mvps / "dark" / f"pose_{pose_idx:02d}.exr")[sl]
    rad0 = np.stack(
        [(_read_exr(mvps / "images" / f"pose_{pose_idx:02d}" / f"lighting_{m:02d}.exr")[sl] - dark0).transpose(2, 0, 1)
         for m in kept0],
        axis=0,
    )
    lit0 = (nrm[None] * l_o0).sum(axis=-1) > 0.0
    valid0 = lit0 & mask[None] & hit[None]
    view0_k = np.broadcast_to(view0.transpose(2, 0, 1), (len(kept0), 3, h, w)).copy()

    rad_list = [rad0]
    irr_list = [energy0]
    l_list = [l_o0.transpose(0, 3, 1, 2)]
    v_list = [view0_k]
    val_list = [valid0]
    led_ids_list = list(kept0)
    view_ids_list = [0] * len(kept0)
    poses_used = [pose_idx]

    if n_views > 1:
        neighbors = _select_neighbor_poses(cams, pose_idx, n_views)[1:]
        for v_slot, p_nb in enumerate(neighbors, start=1):
            res_nb = _sample_view_at_points(
                object_dir=object_dir,
                tier=tier,
                pose_idx=p_nb,
                cams=cams,
                leds=leds,
                excluded=excluded,
                pts=pts,
                nrm=nrm,
                anchor_hit=mask & hit,
                max_leds=max_leds_per_view,
                pixel_size_mm=pixel_size_mm,
                check_occlusion=check_occ,
            )
            if res_nb is None:
                continue
            r_nb, e_nb, l_nb, v_nb, val_nb, k_nb = res_nb
            rad_list.append(r_nb)
            irr_list.append(e_nb)
            l_list.append(l_nb)
            v_list.append(v_nb)
            val_list.append(val_nb)
            led_ids_list.extend(k_nb)
            view_ids_list.extend([v_slot] * len(k_nb))
            poses_used.append(p_nb)

    rad_all = np.concatenate(rad_list, axis=0)
    irr_all = np.concatenate(irr_list, axis=0)
    l_all = np.concatenate(l_list, axis=0)
    v_all = np.concatenate(v_list, axis=0)
    val_all = np.concatenate(val_list, axis=0)

    def t(a: np.ndarray) -> torch.Tensor:
        return torch.from_numpy(np.ascontiguousarray(a)).to(torch.float32)

    light_dirs = t(l_all)[None]
    view_dirs = t(v_all)[None]
    normals = t(nrm.transpose(2, 0, 1))[None]
    irradiance = t(irr_all)[None]
    kappa = torch.ones(1, dtype=torch.float32)
    tan_u = _unit(np.gradient(pts, axis=1))
    tan_v = _unit(np.gradient(pts, axis=0))
    is_single = 1.0 if len(poses_used) == 1 else 0.0

    # Image moyenne sur la vue ancre pour visualisation uniquement
    mean_rgb = np.clip(rad0.mean(axis=0).transpose(1, 2, 0), 0.0, None)

    batch = ChartBatch(
        radiance=t(rad_all)[None],
        irradiance=irradiance,
        light_dirs=light_dirs,
        view_dirs=view_dirs,
        normals_mesh=normals,
        valid_mask=torch.from_numpy(val_all)[None],
        led_ids=torch.tensor([led_ids_list], dtype=torch.int64),
        view_ids=torch.tensor([view_ids_list], dtype=torch.int64),
        geom_film=compute_geom_film(light_dirs, view_dirs, normals, irradiance, is_single, kappa),
        kappa=kappa,
        pixel_size_mm=pixel_size_mm,
        tangent_u=t(tan_u.transpose(2, 0, 1))[None],
        tangent_v=t(tan_v.transpose(2, 0, 1))[None],
        noise_a=torch.tensor([NOISE_A_DEFAULT], dtype=torch.float32),
        noise_b=torch.tensor([NOISE_B_DEFAULT], dtype=torch.float32),
        meta={
            "jeu": jeu,
            "objet": objet,
            "tier": tier,
            "pose_idx": pose_idx,
            "poses_used": poses_used,
            "roi_yxhw": (y0, x0, h, w),
            "num_leds_calibrated": n_leds,
            "self_occlusion_checked": check_occ,
            "dataset_root": str(dataset_root),
            "use_mesh_normals": use_mesh_normals,
        },
    )
    roi_meta = {
        "y0": y0,
        "x0": x0,
        "h": h,
        "w": w,
        "img_shape": (h_img, w_img),
        "fg_mask": mask & hit,
        "mean_rgb": mean_rgb,
        "poses_used": poses_used,
    }
    return batch, roi_meta


def load_eval_ground_truth_view(
    jeu: str, objet: str, pose_idx: int = 0, tier: str = "d8"
) -> tuple[np.ndarray, np.ndarray]:
    """Verite terrain d'une vue `(materiau, pur)`, strictement reservee a l'evaluation.

    MARTINE range ses cartes dans `verite/<tier>/pose_KK/`, le banc dans `verite/pose_KK/`.
    """
    from PIL import Image

    if _TRAINING_GUARD.get():
        raise TrainingDataLeakError("la verite terrain n'est pas lisible dans un contexte d'entrainement")
    _, object_dir = resolve_dataset_dir(jeu, objet, tier)
    candidates = [object_dir / "verite" / tier / f"pose_{pose_idx:02d}", object_dir / "verite" / f"pose_{pose_idx:02d}"]
    folder = next((c for c in candidates if (c / "materiau.png").exists()), None)
    if folder is None:
        raise FileNotFoundError(f"pas de verite pour {objet} pose {pose_idx} dans {object_dir / 'verite'}")
    with Image.open(folder / "materiau.png") as im:
        material = np.asarray(im).copy()
    with Image.open(folder / "purete.png") as im:
        pure = np.asarray(im) > 0
    return material, pure

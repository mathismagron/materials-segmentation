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
    try:
        from trimesh.ray.ray_pyembree import RayMeshIntersector
    except ImportError:
        from trimesh.ray.ray_triangle import RayMeshIntersector
    return mesh, RayMeshIntersector(mesh)


def _cast_rays(mesh_path: Path, origin: np.ndarray, dirs: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Premier impact de chaque rayon : `(points [N, 3], normales [N, 3], touche [N])`."""
    _assert_not_verite(mesh_path)
    mesh, inter = _load_mesh(str(mesh_path))
    n = len(dirs)
    origins = np.broadcast_to(origin, dirs.shape)
    locs, idx_ray, idx_tri = inter.intersects_location(origins, dirs, multiple_hits=False)
    points = np.full((n, 3), np.nan)
    normals = np.full((n, 3), np.nan)
    hit = np.zeros(n, dtype=bool)
    points[idx_ray] = locs
    tri = np.asarray(mesh.vertices)[np.asarray(mesh.faces)[idx_tri]]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-30)
    normals[idx_ray] = nrm
    hit[idx_ray] = True
    return points, normals, hit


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
        pts, nrm, hit = _cast_rays(object_dir / "gt" / "gt.ply", cen, dirs)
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

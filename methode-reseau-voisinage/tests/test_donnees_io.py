"""Tests du lecteur de donnees reelles : repere W, eclairement des LED, image noire, exclusions, zero fuite `verite/`."""

from __future__ import annotations

import builtins
import json
import os
from pathlib import Path

import numpy as np
import OpenEXR
import pytest
import torch
import trimesh
from PIL import Image

from reseau_voisinage import donnees_io
from reseau_voisinage.donnees_io import (
    TrainingDataLeakError,
    assert_no_benchmark_path,
    get_data_root,
    load_eval_ground_truth_view,
    load_led_calibration,
    load_led_exclusions,
    load_view_patch,
    load_view_roi,
    resolve_dataset_dir,
    training_path_guard,
)

W = np.diag([1.0, -1.0, -1.0])
WIDTH, HEIGHT = 128, 96
FOCAL_MM, SENSOR_MM = 40.0, 36.0
F_PX = FOCAL_MM * WIDTH / SENSOR_MM
PP = (3.5, -2.0)
CX, CY = WIDTH / 2 + PP[0], HEIGHT / 2 + PP[1]
PATCH = 16


def rot_y(angle: float) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


R_GT = rot_y(0.2) @ W
C_GT = np.array([50.0, 30.0, 700.0])
R_SFM = W @ R_GT
C_SFM = W @ C_GT


def led_set(num: int, seed: int = 0) -> list[dict]:
    rng = np.random.default_rng(seed)
    leds = []
    for i in range(num):
        ang = 2 * np.pi * i / num
        pos = [300.0 * np.cos(ang), 280.0 * np.sin(ang), rng.uniform(0.0, 60.0)]
        axis = np.array([-0.2 * np.cos(ang), -0.2 * np.sin(ang), 1.0])
        axis /= np.linalg.norm(axis)
        leds.append({"index": i, "position": pos, "axis": axis.tolist(), "mu": float(rng.choice([0.0, 1.0, 2.5])),
                     "I0": float(rng.uniform(2e4, 4e4))})
    return leds


def write_exr(path: Path, array: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    OpenEXR.File({"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage}, {"RGB": array.astype(np.float32)}).write(str(path))


def build_scene(root: Path, num_leds: int, objet: str = "plaque", jeu: str = "martine", poses: int = 2) -> dict:
    """Mini-scene au format MARTINE : plan z = 0, camera inclinee hors axe, `num_leds` LED, image noire constante."""
    obj = root / jeu / objet
    mvps = obj / "mvps" / "d8"
    leds = led_set(num_leds)
    lights = root / jeu / "calibration" / "lights"
    lights.mkdir(parents=True, exist_ok=True)
    (lights / "anisotropic.json").write_text(json.dumps({"model": "anisotropic", "leds": leds}))

    view_entries, pose_entries = [], []
    for k in range(poses):
        pid = str(1000 + k)
        pose_entries.append({"poseId": pid, "pose": {"transform": {
            "rotation": [str(x) for x in R_SFM.reshape(-1)], "center": [str(x) for x in (C_SFM + [0.0, 0.0, 0.0])]}}})
        view_entries.append({"path": f"/x/images/pose_{k:02d}/lighting_00.exr", "poseId": pid, "intrinsicId": "1"})
    sfm = {"poses": pose_entries, "views": view_entries, "intrinsics": [{
        "intrinsicId": "1", "width": str(WIDTH), "height": str(HEIGHT), "focalLength": str(FOCAL_MM),
        "sensorWidth": str(SENSOR_MM), "principalPoint": [str(PP[0]), str(PP[1])]}]}
    mvps.mkdir(parents=True, exist_ok=True)
    (mvps / "sfm.json").write_text(json.dumps(sfm))

    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH]
    mask = ((xx - 70) ** 2 + (yy - 40) ** 2) < 30**2
    mask_dir = mvps / "masks"
    mask_dir.mkdir(parents=True, exist_ok=True)
    dark = np.full((HEIGHT, WIDTH, 3), 0.01, dtype=np.float32)
    dark[..., 1] = 0.02
    base = {}
    for k in range(poses):
        Image.fromarray((mask * 255).astype(np.uint8)).save(mask_dir / f"pose_{k:02d}.png")
        write_exr(mvps / "dark" / f"pose_{k:02d}.exr", dark)
        for m in range(num_leds):
            img = (0.05 * (m + 1) + 0.001 * xx + 0.002 * yy)[..., None] * np.array([1.0, 0.8, 0.6])
            base[(k, m)] = img.astype(np.float32)
            write_exr(mvps / "images" / f"pose_{k:02d}" / f"lighting_{m:02d}.exr", img.astype(np.float32) + dark)
    half = 600.0
    verts = np.array([[-half, -half, 0.0], [half, -half, 0.0], [half, half, 0.0], [-half, half, 0.0]])
    faces = np.array([[0, 1, 2], [0, 2, 3]])
    (obj / "gt").mkdir(parents=True, exist_ok=True)
    trimesh.Trimesh(verts, faces, process=False).export(obj / "gt" / "gt.ply")
    return {"leds": leds, "base": base, "mask": mask, "dark": dark}


def expected_geometry(window_yx: tuple[int, int], leds: list[dict], kept: list[int], r_gt: np.ndarray, c_gt: np.ndarray):
    """Valeurs attendues, calculees ici de facon independante (plan z = 0, rayon camera -> plan)."""
    y0, x0 = window_yx
    vv, uu = np.mgrid[y0:y0 + PATCH, x0:x0 + PATCH]
    local = np.stack([(uu - CX) / F_PX, (vv - CY) / F_PX, np.ones_like(uu, dtype=float)], axis=-1)
    d = local @ r_gt.T
    d /= np.linalg.norm(d, axis=-1, keepdims=True)
    t = -c_gt[2] / d[..., 2]
    p = c_gt + d * t[..., None]
    out_l, out_e = [], []
    for m in kept:
        led = leds[m]
        x_led = c_gt + r_gt @ np.array(led["position"])
        a = r_gt @ np.array(led["axis"])
        delta = x_led - p
        dist = np.linalg.norm(delta, axis=-1)
        l = delta / dist[..., None]
        cos_a = np.maximum(0.0, (a * (-l)).sum(-1))
        out_l.append(l.transpose(2, 0, 1))
        out_e.append(led["I0"] * cos_a ** led["mu"] / dist**2)
    return p, np.stack(out_l), np.stack(out_e)


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("num_leds", [12, 45])
def test_world_frame_led_illumination_and_dark_subtraction(data_root: Path, num_leds: int) -> None:
    scene = build_scene(data_root, num_leds)
    batch = load_view_patch("martine", "plaque", pose_idx=0, tier="d8", patch_size=PATCH)
    kept = batch.meta["led_indices"]
    assert kept == list(range(num_leds))
    assert batch.meta["num_leds_calibrated"] == num_leds
    k = len(kept)
    assert batch.radiance.shape == (1, k, 3, PATCH, PATCH) and batch.geom_film.shape == (1, k, 10)
    assert batch.led_ids.tolist() == [kept] and batch.view_ids.sum() == 0
    assert batch.site_material_ids is None and batch.edge_labels is None and batch.radiance_recol is None
    assert batch.meta["mesh_hit_fraction"] == pytest.approx(1.0)

    y0, x0 = batch.meta["window_yx"]
    p, l_exp, e_exp = expected_geometry((y0, x0), scene["leds"], kept, R_GT, C_GT)
    np.testing.assert_allclose(batch.light_dirs[0].numpy(), l_exp, atol=2e-6)
    np.testing.assert_allclose(batch.irradiance[0].numpy(), e_exp, rtol=2e-5, atol=1e-12)
    view = C_GT - p
    view /= np.linalg.norm(view, axis=-1, keepdims=True)
    np.testing.assert_allclose(batch.view_dirs[0, 0].numpy(), view.transpose(2, 0, 1), atol=2e-6)
    np.testing.assert_allclose(batch.normals_mesh[0].numpy(), np.broadcast_to([[[0.0]], [[0.0]], [[1.0]]], (3, PATCH, PATCH)), atol=1e-6)
    assert batch.pixel_size_mm == pytest.approx(np.median(np.linalg.norm(C_GT - p, axis=-1)) / F_PX, rel=1e-6)

    # sans le retournement W, la geometrie attendue serait bien differente : le test est sensible a la convention
    _, l_wrong, e_wrong = expected_geometry((y0, x0), scene["leds"], kept, R_SFM, C_SFM)
    assert np.abs(l_wrong - l_exp).max() > 0.05 or np.abs(e_wrong - e_exp).max() > 0.05 * np.abs(e_exp).max()

    base = np.stack([scene["base"][(0, m)][y0:y0 + PATCH, x0:x0 + PATCH].transpose(2, 0, 1) for m in kept])
    np.testing.assert_allclose(batch.radiance[0].numpy(), base, atol=1e-6)
    assert float(batch.geom_film[0, :, 8].min()) == 1.0 and float(batch.geom_film[0, :, 9].abs().max()) == 0.0
    assert bool(batch.valid_mask.all())


def test_window_is_chosen_inside_the_mask_and_center_is_honoured(data_root: Path) -> None:
    scene = build_scene(data_root, 12)
    auto = load_view_patch("martine", "plaque", patch_size=PATCH)
    y0, x0 = auto.meta["window_yx"]
    assert scene["mask"][y0:y0 + PATCH, x0:x0 + PATCH].all()
    manual = load_view_patch("martine", "plaque", patch_size=PATCH, center_yx=(50, 80))
    assert manual.meta["window_yx"] == (50 - PATCH // 2, 80 - PATCH // 2)
    clamped = load_view_patch("martine", "plaque", patch_size=PATCH, center_yx=(0, 0))
    assert clamped.meta["window_yx"] == (0, 0)


def test_led_exclusions_are_removed_and_max_leds_subsamples(data_root: Path) -> None:
    build_scene(data_root, 12)
    docs = data_root / "martine" / "docs"
    docs.mkdir(parents=True)
    (docs / "mvps_led_exclusions.json").write_text(json.dumps({
        "all_objects": {"leds": {"3": [0, 1]}},
        "per_object": {"objects": {"plaque": {"5": [0]}, "autre": {"7": [0]}}},
    }))
    assert load_led_exclusions(data_root / "martine", "plaque") == {(0, 3), (1, 3), (0, 5)}
    assert load_led_exclusions(data_root / "martine", "autre") == {(0, 3), (1, 3), (0, 7)}
    assert load_led_exclusions(data_root / "inconnu", "plaque") == set()
    b0 = load_view_patch("martine", "plaque", pose_idx=0, patch_size=PATCH)
    assert b0.meta["led_indices"] == [m for m in range(12) if m not in (3, 5)]
    b1 = load_view_patch("martine", "plaque", pose_idx=1, patch_size=PATCH)
    assert b1.meta["led_indices"] == [m for m in range(12) if m != 3]
    sub = load_view_patch("martine", "plaque", pose_idx=0, patch_size=PATCH, max_leds=4)
    assert len(sub.meta["led_indices"]) == 4 and set(sub.meta["led_indices"]) <= set(b0.meta["led_indices"])


@pytest.mark.parametrize("num_leds", [12, 45])
def test_led_calibration_size_is_dynamic(data_root: Path, num_leds: int) -> None:
    build_scene(data_root, num_leds, poses=1)
    calib = load_led_calibration(data_root / "martine")
    assert calib["position"].shape == (num_leds, 3) and calib["axis"].shape == (num_leds, 3)
    assert calib["mu"].shape == (num_leds,) and calib["I0"].shape == (num_leds,)
    assert calib["position"].dtype == np.float64


def test_mesh_normals_off_uses_frontal_normal(data_root: Path) -> None:
    build_scene(data_root, 12, poses=1)
    batch = load_view_patch("martine", "plaque", patch_size=PATCH, use_mesh_normals=False)
    front = -(R_GT[:, 2])
    np.testing.assert_allclose(batch.normals_mesh[0, :, 0, 0].numpy(), front, atol=1e-6)
    assert batch.meta["use_mesh_normals"] is False


def test_get_data_root_requires_environment(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("MATERIALS_SEG_DATA", raising=False)
    with pytest.raises(RuntimeError, match="MATERIALS_SEG_DATA"):
        get_data_root()
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    assert get_data_root() == tmp_path


def test_resolve_dataset_dir_synthetic_fallback(data_root: Path) -> None:
    (data_root / "synthetic-cluster" / "s00").mkdir(parents=True)
    root, obj = resolve_dataset_dir("synthetic", "s00")
    assert root == data_root / "synthetic-cluster" and obj == data_root / "synthetic-cluster" / "s00"
    (data_root / "synthetic" / "s00").mkdir(parents=True)
    root, obj = resolve_dataset_dir("synthetic", "s00")
    assert root == data_root / "synthetic"
    root, obj = resolve_dataset_dir("synthetic-cluster", "s00")
    assert root == data_root / "synthetic-cluster"
    root, obj = resolve_dataset_dir("martine", "rock")
    assert (root, obj) == (data_root / "martine", data_root / "martine" / "rock")


def test_resolve_dataset_dir_auto_download_never_asks_for_truth(data_root: Path, monkeypatch) -> None:
    import donnees

    calls = []
    monkeypatch.setattr(donnees, "assurer", lambda *args, **kwargs: calls.append((args, kwargs)))
    resolve_dataset_dir("martine", "rock", "d8", auto_download=True)
    assert calls == [(("martine", "rock", "d8"), {"verite": False})]
    calls.clear()
    resolve_dataset_dir("martine", "rock", "d8", auto_download=False)
    assert calls == []


def test_assert_no_benchmark_path_and_training_guard(data_root: Path) -> None:
    for bad in ("D:/x/banc-synthese/banc/a.py", "/data/synthetic/s00", Path("synthetic-cluster") / "s00", "a/Synthetic/b"):
        with pytest.raises(TrainingDataLeakError):
            assert_no_benchmark_path(bad)
    for good in ("D:/materials-seg-data/martine/rock", "synth/rock", Path("martine") / "lego"):
        assert_no_benchmark_path(good)
    (data_root / "synthetic" / "s00").mkdir(parents=True)
    resolve_dataset_dir("synthetic", "s00")
    with training_path_guard():
        with pytest.raises(TrainingDataLeakError):
            resolve_dataset_dir("synthetic", "s00")
        with pytest.raises(TrainingDataLeakError):
            load_view_patch("synthetic-cluster", "s00", patch_size=PATCH)
        with pytest.raises(TrainingDataLeakError):
            load_eval_ground_truth_view("martine", "rock")
        resolve_dataset_dir("martine", "rock")
    resolve_dataset_dir("synthetic", "s00")


def test_load_view_patch_never_opens_verite(data_root: Path, monkeypatch) -> None:
    build_scene(data_root, 12, poses=1)
    verite = data_root / "martine" / "plaque" / "verite"
    (verite / "d8" / "pose_00").mkdir(parents=True)
    (verite / "d8" / "pose_00" / "materiau.png").write_bytes(b"corrompu")
    (verite / "d8" / "pose_00" / "purete.png").write_bytes(b"corrompu")
    (verite / "materiaux.json").write_text("{pas du json")
    np.save(verite / "materiau_faces.npy", np.zeros(3))

    opened: list[str] = []

    def spy(func, index: int = 0):
        def wrapper(*args, **kwargs):
            if len(args) > index:
                opened.append(str(args[index]))
            return func(*args, **kwargs)
        return wrapper

    monkeypatch.setattr(builtins, "open", spy(builtins.open))
    monkeypatch.setattr(Path, "open", spy(Path.open))
    monkeypatch.setattr(Image, "open", spy(Image.open))
    monkeypatch.setattr(OpenEXR, "File", spy(OpenEXR.File))
    monkeypatch.setattr(trimesh, "load", spy(trimesh.load))
    monkeypatch.setattr(os, "scandir", spy(os.scandir))
    monkeypatch.setattr(os, "listdir", spy(os.listdir))
    donnees_io._load_mesh.cache_clear()

    batch = load_view_patch("martine", "plaque", pose_idx=0, patch_size=PATCH)
    assert batch.radiance.shape[0] == 1
    assert opened, "le test n'a rien observe"
    relative = [Path(p).relative_to(data_root).parts if Path(p).is_absolute() and str(data_root) in p else Path(p).parts
                for p in opened]
    assert not any("verite" in parts for parts in relative), opened
    assert any(p.endswith("gt.ply") for p in opened) and any(p.endswith("sfm.json") for p in opened)
    assert not any(p.endswith(("materiau.png", "purete.png", "materiaux.json", "materiau_faces.npy")) for p in opened)


def test_verite_guard_refuses_direct_reads(data_root: Path) -> None:
    with pytest.raises(TrainingDataLeakError):
        donnees_io._assert_not_verite(data_root / "martine" / "rock" / "verite" / "d8" / "pose_00" / "materiau.png")
    donnees_io._assert_not_verite(data_root / "martine" / "rock" / "mvps" / "d8" / "sfm.json")


@pytest.mark.parametrize(
    ("jeu", "layout"),
    [("martine", Path("verite") / "d8" / "pose_00"), ("synthetic-cluster", Path("verite") / "pose_00")],
)
def test_eval_ground_truth_view_reads_both_layouts(data_root: Path, jeu: str, layout: Path) -> None:
    folder = data_root / jeu / "obj" / layout
    folder.mkdir(parents=True)
    mat = np.array([[0, 1, 255], [2, 2, 1]], dtype=np.uint8)
    Image.fromarray(mat).save(folder / "materiau.png")
    Image.fromarray(np.array([[0, 1, 0], [1, 1, 1]], dtype=np.uint8) * 255).save(folder / "purete.png")
    material, pure = load_eval_ground_truth_view(jeu, "obj", pose_idx=0, tier="d8")
    assert np.array_equal(material, mat)
    assert pure.dtype == bool and pure.tolist() == [[False, True, False], [True, True, True]]
    with pytest.raises(FileNotFoundError):
        load_eval_ground_truth_view(jeu, "obj", pose_idx=5)


def test_chartbatch_is_compatible_with_device_move(data_root: Path) -> None:
    build_scene(data_root, 12, poses=1)
    batch = load_view_patch("martine", "plaque", patch_size=PATCH)
    moved = batch.to("cpu")
    assert torch.equal(moved.radiance, batch.radiance)
    assert moved.noise_a.shape == (1, 3) and moved.kappa.tolist() == [1.0]


def test_load_view_roi_single_and_multiview_no_verite(data_root: Path) -> None:
    build_scene(data_root, 12, poses=3)
    verite = data_root / "martine" / "plaque" / "verite"
    (verite / "d8" / "pose_00").mkdir(parents=True)
    (verite / "d8" / "pose_00" / "materiau.png").write_bytes(b"interdit")

    batch1, meta1 = load_view_roi("martine", "plaque", pose_idx=0, n_views=1)
    assert batch1.radiance.shape[0] == 1 and batch1.radiance.shape[1] == 12
    assert meta1["h"] % 4 == 0 and meta1["w"] % 4 == 0
    assert meta1["fg_mask"].shape == (meta1["h"], meta1["w"]) and meta1["fg_mask"].any()
    assert len(meta1["poses_used"]) == 1

    batch3, meta3 = load_view_roi("martine", "plaque", pose_idx=0, n_views=3)
    assert len(meta3["poses_used"]) >= 2
    assert batch3.radiance.shape[1] == 12 * len(meta3["poses_used"])
    assert torch.unique(batch3.view_ids).numel() == len(meta3["poses_used"])
    assert torch.isfinite(batch3.radiance).all()
    assert torch.isfinite(batch3.geom_film).all()


@pytest.mark.skipif(
    os.environ.get("RESEAU_REAL_DATA_TESTS") != "1" or not Path(os.environ.get("MATERIALS_SEG_DATA", "/absent"), "martine", "rock", "gt", "gt.ply").exists(),
    reason="donnees reelles MARTINE absentes (definir RESEAU_REAL_DATA_TESTS=1 et MATERIALS_SEG_DATA)",
)
def test_real_rock_patch_smoke() -> None:
    batch = load_view_patch("martine", "rock", pose_idx=0, tier="d8", patch_size=64)
    assert batch.radiance.shape[0] == 1 and batch.radiance.shape[-1] == 64
    assert batch.meta["mesh_hit_fraction"] == pytest.approx(1.0)
    assert 0.2 < batch.pixel_size_mm < 1.0

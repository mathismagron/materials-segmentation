"""Tests du micro-simulateur F2, du chargeur MERL et de la conversion de Rusinkiewicz."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import torch

from reseau_voisinage.merl import (
    BLUE_SCALE,
    GREEN_SCALE,
    MERL_DIMS,
    RED_SCALE,
    MERLBank,
    directions_to_rusinkiewicz,
    load_merl_binary,
    split_files,
    verify_neutral_gray_scale,
)
from reseau_voisinage.simulator import SCENARIOS, GPUMicroSimulator, MicroSimulatorConfig, assign_labels
from reseau_voisinage.types import LABEL_C, LABEL_IGNORE, LABEL_J, LABEL_U, NUM_GROUPS, ChartBatch

H = 64
K = 32


@pytest.fixture(scope="module")
def no_merl_cfg() -> MicroSimulatorConfig:
    return MicroSimulatorConfig(use_merl=False)


def make_sim(cfg: MicroSimulatorConfig, seed: int = 0) -> GPUMicroSimulator:
    return GPUMicroSimulator(cfg, device="cpu", seed=seed)


def check_batch_contract(batch: ChartBatch, b: int, k: int) -> None:
    assert batch.radiance.shape == (b, k, 3, H, H) and batch.radiance.dtype == torch.float32
    assert batch.irradiance.shape == (b, k, H, H)
    assert batch.light_dirs.shape == (b, k, 3, H, H)
    assert batch.view_dirs.shape == (b, k, 3, H, H)
    assert batch.normals_mesh.shape == (b, 3, H, H)
    assert batch.valid_mask.shape == (b, k, H, H) and batch.valid_mask.dtype == torch.bool
    assert batch.led_ids.shape == (b, k) and batch.led_ids.dtype == torch.int64
    assert batch.view_ids.shape == (b, k) and batch.view_ids.dtype == torch.int64
    assert batch.geom_film.shape == (b, k, 10)
    assert batch.kappa.shape == (b,) and bool((batch.kappa >= 1.0).all())
    assert batch.edge_coords.shape[0] == b and batch.edge_coords.shape[2] == 4
    e = batch.edge_coords.shape[1]
    for name in ("edge_labels", "edge_d2_ref", "edge_jump_target", "edge_slope_target"):
        assert getattr(batch, name).shape == (b, e)
    assert batch.site_material_ids.shape == (b, H, H)
    assert batch.group_ids.shape == (b,)
    assert batch.is_recolor_positive.shape == (b,)
    assert batch.radiance_recol.shape == batch.radiance.shape
    assert batch.pixel_size_mm == pytest.approx(0.25)
    for name in ("radiance", "radiance_recol", "irradiance", "light_dirs", "view_dirs", "normals_mesh", "geom_film"):
        assert torch.isfinite(getattr(batch, name)).all(), name
    lights = batch.light_dirs.norm(dim=2)
    valid_obs = (batch.led_ids >= 0)[..., None, None]
    assert torch.allclose(lights[valid_obs.expand_as(lights)], torch.ones(()), atol=1e-4)
    assert set(batch.edge_labels.unique().tolist()) <= {LABEL_IGNORE, LABEL_J, LABEL_C, LABEL_U}


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_chartbatch_shapes_for_every_scenario(no_merl_cfg: MicroSimulatorConfig, scenario: str) -> None:
    sim = make_sim(no_merl_cfg)
    batch = sim.sample_batch(4, scenario=scenario)
    check_batch_contract(batch, 4, K)
    assert batch.meta["scenario"] == scenario


def test_unknown_scenario_raises(no_merl_cfg: MicroSimulatorConfig) -> None:
    with pytest.raises(ValueError):
        make_sim(no_merl_cfg).sample_batch(2, scenario="inconnu")


@pytest.mark.parametrize("num_leds", [12, 45])
def test_p8_variable_number_of_leds(num_leds: int) -> None:
    cfg = MicroSimulatorConfig(use_merl=False, min_leds=num_leds, max_leds=num_leds, k_obs=24)
    batch = make_sim(cfg).sample_batch(6, k_obs=24)
    check_batch_contract(batch, 6, 24)
    assert (batch.meta["num_leds"] == num_leds).all()
    assert int(batch.led_ids.max()) < num_leds
    assert int(batch.led_ids.max()) != 29 or num_leds > 29
    single = batch.meta["num_views"] == 1
    n_obs = (batch.led_ids >= 0).sum(dim=1)
    assert bool((n_obs[single] <= num_leds).all())
    if num_leds == 12 and bool(single.any()):
        assert bool((n_obs[single] >= 6).all())


def test_k_obs_argument_overrides_config(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg).sample_batch(3, k_obs=10)
    assert batch.radiance.shape[1] == 10 and batch.geom_film.shape == (3, 10, 10)


def test_determinism_and_seed_argument(no_merl_cfg: MicroSimulatorConfig) -> None:
    a = make_sim(no_merl_cfg, seed=5).sample_batch(3, seed=11)
    b = make_sim(no_merl_cfg, seed=99).sample_batch(3, seed=11)
    assert torch.equal(a.radiance, b.radiance) and torch.equal(a.edge_labels, b.edge_labels)
    c = make_sim(no_merl_cfg, seed=5).sample_batch(3, seed=12)
    assert not torch.equal(a.radiance, c.radiance)


def test_assign_labels_is_mutually_exclusive() -> None:
    d2 = torch.tensor([0.0, 8.99, 9.0, 15.99, 16.0, 16.0, 16.0, 16.0, 16.0, 100.0, 100.0, 100.0])
    s = torch.tensor([2.0, 2.0, 2.0, 2.0, 2.0, 0.2, 2.0, 0.5, 1.0, 1.0, 0.3, 0.31])
    w = torch.tensor([0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 8.0, 0.5, 6.0, 1.0, 0.5, 5.9])
    labels = assign_labels(d2, s, w).tolist()
    assert labels == [LABEL_U, LABEL_U, LABEL_IGNORE, LABEL_IGNORE, LABEL_J, LABEL_C, LABEL_C, LABEL_IGNORE, LABEL_C,
                      LABEL_J, LABEL_C, LABEL_IGNORE]
    grid_d2 = torch.tensor([1.0, 12.0, 20.0, 500.0]).repeat_interleave(25)
    grid_s = torch.tensor([0.0, 0.3, 0.5, 1.0, 3.0]).repeat(20)
    grid_w = torch.tensor([0.1, 1.0, 3.0, 6.0, 20.0]).repeat_interleave(5).repeat(4)
    lab = assign_labels(grid_d2, grid_s, grid_w)
    obs = grid_d2 >= 16
    is_j = obs & (grid_s >= 1.0) & (grid_w <= 1.0)
    is_c = obs & ((grid_s <= 0.3) | (grid_w >= 6.0))
    assert not bool((is_j & is_c).any())
    assert bool((lab[is_j] == LABEL_J).all()) and bool((lab[is_c] == LABEL_C).all())
    assert bool((lab[grid_d2 < 9] == LABEL_U).all())


def test_oracle_on_mixed_batch(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=2).sample_batch(40)
    check_batch_contract(batch, 40, K)
    d2, labels = batch.edge_d2_ref, batch.edge_labels
    assert bool((labels[d2 < 9.0] == LABEL_U).all())
    mid = (d2 >= 9.0) & (d2 < 16.0)
    assert bool((labels[mid] == LABEL_IGNORE).all())
    amp, wid = batch.meta["edge_amp_us"], batch.meta["edge_width_mm"]
    jump = (d2 >= 16.0) & (amp >= 1.0) & (wid <= 1.0)
    smooth = (d2 >= 16.0) & ((amp <= 0.3) | (wid >= 6.0))
    assert not bool((jump & smooth).any())
    assert bool((labels[jump] == LABEL_J).all()) and bool((labels[smooth] == LABEL_C).all())
    assert bool((labels[~(jump | smooth | (d2 < 16.0))] == LABEL_IGNORE).all())
    present = {int(v) for v in labels.unique().tolist()}
    assert {LABEL_J, LABEL_C, LABEL_U} <= present
    kappa1 = batch.meta["edge_d2_kappa1"]
    assert torch.allclose(d2 * batch.kappa[:, None], kappa1, rtol=1e-4)


def test_mixed_covers_all_groupdro_groups_and_device_diversity(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=4).sample_batch(64)
    assert set(batch.group_ids.unique().tolist()) == set(range(NUM_GROUPS))
    views = batch.meta["num_views"]
    assert bool((views == 1).any()) and bool((views > 1).any())
    assert len(set(batch.meta["num_leds"].tolist())) > 5
    cells = torch.stack([batch.meta["has_color_edge"], batch.meta["has_material_edge"]], dim=1)
    counts = [int(((cells[:, 0] == a) & (cells[:, 1] == b)).sum()) for a in (False, True) for b in (False, True)]
    assert min(counts) >= 6, counts
    conductors = batch.meta["conductor"]
    assert bool(conductors.any())
    assert bool((~batch.is_recolor_positive).any())
    assert bool(batch.is_recolor_positive.any())


def test_recolor_twin_shares_geometry_and_noise(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=7).sample_batch(12)
    diel = ~batch.meta["conductor"]
    diff = (batch.radiance - batch.radiance_recol).abs().mean(dim=(1, 2, 3, 4))
    assert bool((diff[diel] > 1e-6).any())
    if bool(batch.meta["conductor"].any()):
        metal_diff = diff[batch.meta["conductor"]]
        assert bool((metal_diff < 1e-6).all())


def test_t1_veins_vs_step(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=1).sample_batch(8, scenario="t1_veins_vs_step")
    check_batch_contract(batch, 8, K)
    assert bool((batch.edge_d2_ref >= 16.0).all())
    amp, wid = batch.meta["edge_amp_us"], batch.meta["edge_width_mm"]
    assert bool(((amp - 1.2).abs() < 0.05).all())
    step = wid <= 1.0
    vein = wid >= 6.0
    assert bool((step | vein).all())
    assert int(step.any(dim=1).sum()) == 4 and int(vein.any(dim=1).sum()) == 4
    assert bool((batch.edge_labels[step] == LABEL_J).all())
    assert bool((batch.edge_labels[vein] == LABEL_C).all())
    assert bool((batch.meta["num_views"] >= 3).all())


def test_t2_glossy_prints_and_bw_weave(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=1).sample_batch(8, scenario="t2_glossy_prints_and_bw_weave")
    check_batch_contract(batch, 8, K)
    assert bool((batch.edge_labels == LABEL_C).all())
    assert bool((batch.edge_d2_ref >= 16.0).all())
    assert bool(batch.meta["has_color_edge"].all()) and not bool(batch.meta["has_material_edge"].any())
    assert bool((batch.meta["edge_amp_us"] == 0).all())


def test_t3_blind_band_single_view(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=1).sample_batch(8, scenario="t3_blind_band_single_view")
    check_batch_contract(batch, 8, K)
    assert bool((batch.edge_labels == LABEL_U).all())
    assert bool((batch.edge_d2_ref < 9.0).all())
    assert bool((batch.meta["num_views"] == 1).all())
    theta = torch.rad2deg(batch.meta["theta_v"][:, 0])
    assert bool(((theta >= 25.0 - 1e-3) & (theta <= 46.0 + 1e-3)).all())
    assert bool((batch.geom_film[..., 8][batch.led_ids >= 0] == 1.0).all())
    assert bool((batch.kappa >= 8.0).all())


def test_t0_glossy_print_vs_weave_is_noise_free_with_shared_lights(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=0).sample_batch(2, scenario="t0_glossy_print_vs_weave")
    check_batch_contract(batch, 2, K)
    assert bool((batch.kappa == 1.0).all())
    assert torch.equal(batch.led_ids[0], batch.led_ids[1]) and torch.equal(batch.view_ids[0], batch.view_ids[1])
    assert torch.allclose(batch.light_dirs[0], batch.light_dirs[1], atol=1e-3)
    assert batch.meta["has_color_edge"].tolist() == [True, False]
    again = make_sim(no_merl_cfg, seed=0).sample_batch(2, scenario="t0_glossy_print_vs_weave")
    assert torch.equal(batch.radiance, again.radiance)
    valid = (batch.led_ids[0] >= 0)
    flat = batch.radiance[1][valid][:, 1].flatten(1)
    assert float(flat.std(dim=1).mean()) > 0.0


def test_t0_gain_calibration_exposes_true_gains(no_merl_cfg: MicroSimulatorConfig) -> None:
    batch = make_sim(no_merl_cfg, seed=3).sample_batch(4, scenario="t0_gain_calibration")
    gains = batch.meta["true_gains"]
    n_leds = batch.meta["num_leds"]
    assert gains.shape[0] == 4 and bool((batch.kappa == 1.0).all())
    for b in range(4):
        g = gains[b, : int(n_leds[b])]
        assert float(torch.log(g).mean().abs()) < 1e-5
        assert 0.75 < float(g.min()) and float(g.max()) < 1.25
        assert float(g.std()) > 0.03


def test_t0_multibounce_bw_reduces_relative_contrast(no_merl_cfg: MicroSimulatorConfig) -> None:
    for seed in range(4):
        batch = make_sim(no_merl_cfg, seed=seed).sample_batch(2, scenario="t0_multibounce_bw")
        valid = batch.led_ids >= 0
        assert torch.equal(batch.led_ids[0], batch.led_ids[1])
        contrast = []
        for i in range(2):
            green = batch.radiance[i][valid[i]][:, 1].flatten(1)
            contrast.append(float((green.std(dim=1) / green.mean(dim=1)).mean()))
        ratio = contrast[0] / contrast[1]
        assert 1.15 <= ratio <= 2.5, (seed, ratio)


def test_simulator_writes_no_file_and_never_opens_exr(no_merl_cfg: MicroSimulatorConfig, tmp_path: Path, monkeypatch) -> None:
    import OpenEXR

    def boom(*args, **kwargs):
        raise AssertionError("ecriture EXR interdite")

    monkeypatch.setattr(OpenEXR, "File", boom)
    monkeypatch.chdir(tmp_path)
    before = sorted(p.name for p in tmp_path.rglob("*"))
    make_sim(no_merl_cfg).sample_batch(4)
    make_sim(no_merl_cfg).sample_batch(2, scenario="t0_multibounce_bw")
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


# ---------------------------------------------------------------------------------------------------------------------
# Rusinkiewicz
# ---------------------------------------------------------------------------------------------------------------------


def _reference_rusinkiewicz(l: np.ndarray, v: np.ndarray, n: np.ndarray, rng: np.random.Generator):
    """Reference : repere tangent aleatoire puis `std_coords_to_half_diff_coords` de MERL (BRDFRead.cpp)."""
    t = rng.normal(size=n.shape)
    t = t - (t * n).sum(-1, keepdims=True) * n
    t /= np.linalg.norm(t, axis=-1, keepdims=True)
    b = np.cross(n, t)
    to_local = lambda x: np.stack([(x * t).sum(-1), (x * b).sum(-1), (x * n).sum(-1)], axis=-1)  # noqa: E731
    li, vi = to_local(l), to_local(v)
    half = (li + vi) / np.linalg.norm(li + vi, axis=-1, keepdims=True)
    theta_h = np.arccos(np.clip(half[..., 2], -1, 1))
    phi_h = np.arctan2(half[..., 1], half[..., 0])

    def rot(x: np.ndarray, axis: tuple[float, float, float], ang: np.ndarray) -> np.ndarray:
        a = np.asarray(axis)
        c, s = np.cos(ang)[..., None], np.sin(ang)[..., None]
        return x * c + np.cross(a, x) * s + a * (x @ a)[..., None] * (1 - c)

    tmp = rot(li, (0.0, 0.0, 1.0), -phi_h)
    diff = rot(tmp, (0.0, 1.0, 0.0), -theta_h)
    theta_d = np.arccos(np.clip(diff[..., 2], -1, 1))
    phi_d = np.arctan2(diff[..., 1], diff[..., 0])
    return theta_h, theta_d, np.mod(phi_d, np.pi)


def _random_frame_directions(rng: np.random.Generator, shape: tuple[int, ...]):
    def cone(max_deg: float) -> np.ndarray:
        cos_t = rng.uniform(np.cos(np.radians(max_deg)), 1.0, size=shape)
        phi = rng.uniform(0, 2 * np.pi, size=shape)
        s = np.sqrt(1 - cos_t**2)
        return np.stack([s * np.cos(phi), s * np.sin(phi), cos_t], axis=-1)

    n = cone(180.0)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    t = np.cross(n, rng.normal(size=n.shape))
    t /= np.linalg.norm(t, axis=-1, keepdims=True)
    b = np.cross(n, t)

    def lift(d: np.ndarray) -> np.ndarray:
        return d[..., 0:1] * t + d[..., 1:2] * b + d[..., 2:3] * n

    return lift(cone(75.0)), lift(cone(75.0)), n


def test_rusinkiewicz_matches_tangent_frame_reference_in_float64() -> None:
    rng = np.random.default_rng(0)
    l, v, n = _random_frame_directions(rng, (2, 500))
    ref_h, ref_d, ref_p = _reference_rusinkiewicz(l, v, n, rng)
    th, td, ph = directions_to_rusinkiewicz(torch.from_numpy(l), torch.from_numpy(v), torch.from_numpy(n))
    assert th.dtype == torch.float64 and th.shape == (2, 500)
    keep = (ref_h > 0.02) & (ref_d > 0.02)
    assert np.abs(th.numpy() - ref_h)[keep].max() < 1e-9
    assert np.abs(td.numpy() - ref_d)[keep].max() < 1e-9
    dphi = np.abs(ph.numpy() - ref_p)[keep]
    assert np.minimum(dphi, np.pi - dphi).max() < 1e-9
    assert bool(((ph >= 0) & (ph < math.pi)).all())


def test_rusinkiewicz_reciprocity_and_closed_form_precision() -> None:
    rng = np.random.default_rng(1)
    l, v, n = _random_frame_directions(rng, (3, 4, 100))
    lt, vt, nt = (torch.from_numpy(x) for x in (l, v, n))
    a = directions_to_rusinkiewicz(lt, vt, nt)
    b = directions_to_rusinkiewicz(vt, lt, nt)
    assert (a[0] - b[0]).abs().max() < 1e-12
    assert (a[1] - b[1]).abs().max() < 1e-12
    dphi = (a[2] - b[2]).abs()
    assert torch.minimum(dphi, math.pi - dphi).max() < 1e-10
    h = (lt + vt) / (lt + vt).norm(dim=-1, keepdim=True)
    assert abs(float(a[0].min()) - float(torch.acos((h * nt).sum(-1).clamp(-1, 1)).min())) < 1e-6
    # direction miroir : h = n, theta_h = 0, phi_d replie a 0 sans NaN
    nn = torch.tensor([[0.0, 0.0, 1.0]], dtype=torch.float64)
    ll = torch.tensor([[math.sin(0.5), 0.0, math.cos(0.5)]], dtype=torch.float64)
    vv = torch.tensor([[-math.sin(0.5), 0.0, math.cos(0.5)]], dtype=torch.float64)
    th, td, ph = directions_to_rusinkiewicz(ll, vv, nn)
    assert float(th) < 1e-9 and abs(float(td) - 0.5) < 1e-12 and float(ph) == 0.0


# ---------------------------------------------------------------------------------------------------------------------
# MERL
# ---------------------------------------------------------------------------------------------------------------------


def _write_merl(path: Path, value: float = 0.25, red_scale_only: bool = False) -> None:
    n = int(np.prod(MERL_DIMS))
    with open(path, "wb") as fh:
        np.array(MERL_DIMS, dtype=np.int32).tofile(fh)
        np.full(n, value / RED_SCALE, dtype=np.float64).tofile(fh)
        np.full(n, value / (RED_SCALE if red_scale_only else GREEN_SCALE), dtype=np.float64).tofile(fh)
        np.full(n, value / (RED_SCALE if red_scale_only else BLUE_SCALE), dtype=np.float64).tofile(fh)


def test_merl_bank_falls_back_cleanly_when_directory_is_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MATERIALS_SEG_DATA", raising=False)
    for directory in (None, tmp_path / "absent", tmp_path):
        bank = MERLBank(merl_dir=directory)
        assert bank.available is False and bank.num_materials == 0 and bank.table is None
        with pytest.raises(RuntimeError):
            bank.eval_brdf(torch.zeros(1, dtype=torch.long), torch.zeros(1, 3), torch.zeros(1, 3), torch.zeros(1, 3))
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    assert MERLBank().available is False


def test_merl_bank_reads_environment_directory(tmp_path: Path, monkeypatch) -> None:
    merl_dir = tmp_path / "materials" / "merl"
    merl_dir.mkdir(parents=True)
    _write_merl(merl_dir / "gray.binary", 0.25)
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    bank = MERLBank()
    assert bank.available and bank.num_materials == 1


def test_load_merl_binary_scales_and_gray_check(tmp_path: Path) -> None:
    path = tmp_path / "gray.binary"
    _write_merl(path, 0.25)
    table = load_merl_binary(path)
    assert table.shape == (90, 90, 180, 3) and table.dtype == np.float16
    assert np.allclose(table.astype(np.float64), 0.25, atol=1e-3)
    ratios = verify_neutral_gray_scale(table)
    assert ratios["g_over_r"] == pytest.approx(1.0, abs=2e-3) and ratios["b_over_r"] == pytest.approx(1.0, abs=2e-3)
    wrong = tmp_path / "wrong.binary"
    _write_merl(wrong, 0.25, red_scale_only=True)
    bad = verify_neutral_gray_scale(load_merl_binary(wrong))
    assert bad["g_over_r"] == pytest.approx(GREEN_SCALE / RED_SCALE, rel=5e-3)
    assert bad["b_over_r"] == pytest.approx(BLUE_SCALE / RED_SCALE, rel=5e-3)


def test_load_merl_binary_rejects_bad_header(tmp_path: Path) -> None:
    path = tmp_path / "bad.binary"
    np.array([10, 10, 10], dtype=np.int32).tofile(path)
    with pytest.raises(ValueError):
        load_merl_binary(path)


def test_merl_split_is_alphabetical_and_80_10_10() -> None:
    names = [Path(f"m{i:02d}.binary") for i in range(10)]
    shuffled = names[5:] + names[:5]
    train, val, test = (split_files(shuffled, s) for s in ("train", "val", "test"))
    assert [p.name for p in train] == [f"m{i:02d}.binary" for i in range(8)]
    assert [p.name for p in val] == ["m08.binary"] and [p.name for p in test] == ["m09.binary"]
    assert len(split_files([Path(f"x{i:03d}.binary") for i in range(100)], "train")) == 80
    with pytest.raises(ValueError):
        split_files(names, "autre")


def test_merl_bank_eval_returns_table_value_and_runs_in_simulator(tmp_path: Path) -> None:
    _write_merl(tmp_path / "a.binary", 0.25)
    bank = MERLBank(tmp_path, split="train")
    assert bank.available and bank.table.shape == (1, 90, 90, 180, 3) and bank.table.dtype == torch.float16
    rng = np.random.default_rng(0)
    l, v, n = (torch.from_numpy(x).float() for x in _random_frame_directions(rng, (50,)))
    out = bank.eval_brdf(torch.zeros(50, dtype=torch.long), l, v, n)
    assert out.shape == (50, 3) and out.dtype == torch.float32
    assert torch.allclose(out, torch.full_like(out, 0.25), atol=2e-3)
    cfg = MicroSimulatorConfig(use_merl=True)
    sim = GPUMicroSimulator(cfg, device="cpu", seed=0, merl_bank=bank)
    batch = sim.sample_batch(40)
    check_batch_contract(batch, 40, K)

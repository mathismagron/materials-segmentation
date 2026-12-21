"""Tests unitaires des statistiques d'ondelettes orientees WPHC (invariance en rotation et discrimination de trames)."""

from __future__ import annotations

import math
import numpy as np

from dino_relief.wphc import extract_wphc_descriptors


def _make_relief_fields(kind: str, h: int = 80, w: int = 80, pas_mm: float = 0.22, angle_deg: float = 0.0):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64) * pas_mm
    th = math.radians(angle_deg)
    u = xx * math.cos(th) + yy * math.sin(th)
    v = -xx * math.sin(th) + yy * math.cos(th)
    k = 2.0 * math.pi / 1.4
    if kind == "weave":
        z = 0.08 * (np.sin(k * u) + np.sin(k * v))
    elif kind == "rib":
        z = 0.11 * np.sin(k * u)
    elif kind == "flat":
        z = np.zeros_like(u)
    else:
        raise ValueError(kind)
    gy, gx = np.gradient(z, pas_mm)
    sh = np.hypot(gx, gy) * 0.25
    return gx.astype(np.float32), gy.astype(np.float32), sh.astype(np.float32), np.ones((h, w), dtype=bool)


def test_wphc_rotation_invariance_and_separation() -> None:
    g1_w0, g2_w0, sh_w0, m = _make_relief_fields("weave", angle_deg=0.0)
    g1_w37, g2_w37, sh_w37, _ = _make_relief_fields("weave", angle_deg=37.0)
    g1_r0, g2_r0, sh_r0, _ = _make_relief_fields("rib", angle_deg=0.0)
    g1_f, g2_f, sh_f, _ = _make_relief_fields("flat")

    sl = (slice(16, -16), slice(16, -16))
    f_w0 = extract_wphc_descriptors(g1_w0, g2_w0, sh_w0, m, 0.22)[sl].mean(axis=(0, 1))
    f_w37 = extract_wphc_descriptors(g1_w37, g2_w37, sh_w37, m, 0.22)[sl].mean(axis=(0, 1))
    f_r0 = extract_wphc_descriptors(g1_r0, g2_r0, sh_r0, m, 0.22)[sl].mean(axis=(0, 1))
    f_flat = extract_wphc_descriptors(g1_f, g2_f, sh_f, m, 0.22)[sl].mean(axis=(0, 1))

    def cos_dist(a: np.ndarray, b: np.ndarray) -> float:
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na < 1e-8 or nb < 1e-8:
            return 1.0 if abs(na - nb) > 1e-6 else 0.0
        return float(1.0 - np.dot(a, b) / (na * nb))

    d_rot = cos_dist(f_w0, f_w37)
    d_weave_rib = cos_dist(f_w0, f_r0)
    d_weave_flat = cos_dist(f_w0, f_flat)
    print(f"[wphc] d_rot={d_rot:.4f} d_weave_rib={d_weave_rib:.4f} d_weave_flat={d_weave_flat:.4f}")
    assert d_rot < 0.05, f"Manque d'invariance en rotation : {d_rot}"
    assert d_weave_rib > 3.0 * d_rot, f"Separation weave vs rib trop faible : {d_weave_rib} vs {d_rot}"
    assert d_weave_flat > 0.5

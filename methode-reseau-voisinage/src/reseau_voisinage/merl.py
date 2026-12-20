"""Chargeur MERL en `float16`, conversion de Rusinkiewicz sans repere tangent et features geometriques.

La conversion `(l, v, n) -> (theta_h, theta_d, phi_d)` est fermee (atan2) : aucun repere tangent n'est necessaire, elle
marche sur des formes arbitraires `[..., 3]`, sur CPU comme sur CUDA, et atteint environ 1e-13 en `float64`.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import torch

MERL_DIMS: tuple[int, int, int] = (90, 90, 180)
RED_SCALE: float = 1.0 / 1500.0
GREEN_SCALE: float = 1.15 / 1500.0
BLUE_SCALE: float = 1.66 / 1500.0

_EPS = 1e-12


def _dot(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    return (a * b).sum(dim=-1)


def _normalize(a: torch.Tensor) -> torch.Tensor:
    return a / a.norm(dim=-1, keepdim=True).clamp_min(_EPS)


def directions_to_rusinkiewicz(
    light_dirs: torch.Tensor, view_dirs: torch.Tensor, normals: torch.Tensor
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Convertit `(l, v, n)` en `(theta_h, theta_d, phi_d)` par formules fermees.

    `phi_d` est replie sur `[0, pi)` (symetrie reciproque de MERL). Les trois entrees ont la meme forme `[..., 3]` (ou
    sont diffusables entre elles). Cas degenere `h // n` : `phi_d = 0`.
    """
    l, v, n = torch.broadcast_tensors(light_dirs, view_dirs, normals)
    l = _normalize(l)
    v = _normalize(v)
    n = _normalize(n)
    h = _normalize(l + v)

    nh = _dot(n, h)
    theta_h = torch.atan2(torch.linalg.norm(torch.cross(h, n, dim=-1), dim=-1), nh).clamp(0.0, math.pi / 2)

    lh = _dot(l, h)
    theta_d = torch.atan2(torch.linalg.norm(torch.cross(l, h, dim=-1), dim=-1), lh).clamp(0.0, math.pi / 2)

    e1_raw = n - nh.unsqueeze(-1) * h
    e1_norm = e1_raw.norm(dim=-1)
    degenerate = e1_norm < 1e-9
    e1 = e1_raw / e1_norm.clamp_min(1e-9).unsqueeze(-1)
    e2 = torch.cross(h, e1, dim=-1)
    phi_d = torch.atan2(_dot(l, e2), _dot(l, e1))
    phi_d = torch.remainder(phi_d, math.pi)
    phi_d = torch.where(degenerate, torch.zeros_like(phi_d), phi_d)
    return theta_h, theta_d, phi_d


def compute_geom_film(
    light_dirs: torch.Tensor,
    view_dirs: torch.Tensor,
    normals: torch.Tensor,
    irradiance: torch.Tensor,
    is_single_view: torch.Tensor | float,
    kappa: torch.Tensor,
    obs_valid: torch.Tensor | None = None,
) -> torch.Tensor:
    """Les 10 features geometriques `geom_film [B, K, 10]` d'une charte.

    `light_dirs`, `view_dirs` : `[B, K, 3, H, W]`. `normals` : `[B, 3, H, W]`. `irradiance` : `[B, K, H, W]`. Les
    directions et la normale sont moyennees sur la charte (quelques degres de variation au plus), l'ordre est
    `[cos_ti, sin_ti, cos_tv, sin_tv, cos_th, cos_td, cos_phid, log1p(E), is_single_view, log(kappa)]`.
    """
    b, k = light_dirs.shape[:2]
    l = _normalize(light_dirs.mean(dim=(-2, -1)))
    v = _normalize(view_dirs.mean(dim=(-2, -1)))
    n = _normalize(normals.mean(dim=(-2, -1))).unsqueeze(1).expand(b, k, 3)
    cos_ti = _dot(l, n).clamp(-1.0, 1.0)
    cos_tv = _dot(v, n).clamp(-1.0, 1.0)
    sin_ti = torch.sqrt((1.0 - cos_ti**2).clamp_min(0.0))
    sin_tv = torch.sqrt((1.0 - cos_tv**2).clamp_min(0.0))
    theta_h, theta_d, phi_d = directions_to_rusinkiewicz(l, v, n)
    energy = irradiance.mean(dim=(-2, -1)).clamp_min(0.0)
    single = torch.as_tensor(is_single_view, dtype=torch.float32, device=light_dirs.device)
    single = single.reshape(-1, 1).expand(b, k) if single.ndim > 0 else single.expand(b, k)
    log_kappa = torch.log(kappa.to(light_dirs.dtype)).reshape(b, 1).expand(b, k)
    film = torch.stack(
        [cos_ti, sin_ti, cos_tv, sin_tv, torch.cos(theta_h), torch.cos(theta_d), torch.cos(phi_d),
         torch.log1p(energy), single, log_kappa],
        dim=-1,
    ).to(torch.float32)
    if obs_valid is not None:
        film = film * obs_valid.unsqueeze(-1).to(film.dtype)
    return film


def load_merl_binary(path: Path) -> np.ndarray:
    """Lit un `.binary` MERL, applique les facteurs d'echelle et rend `float16 (90, 90, 180, 3)` (valeurs >= 0)."""
    path = Path(path)
    with open(path, "rb") as fh:
        dims = np.fromfile(fh, dtype=np.int32, count=3)
        if tuple(int(d) for d in dims) != MERL_DIMS:
            raise ValueError(f"dimensions MERL inattendues {tuple(dims)} dans {path}")
        n = int(np.prod(dims))
        data = np.fromfile(fh, dtype=np.float64, count=3 * n)
    if data.size != 3 * n:
        raise ValueError(f"fichier MERL tronque : {path}")
    table = data.reshape(3, *MERL_DIMS)
    table[0] *= RED_SCALE
    table[1] *= GREEN_SCALE
    table[2] *= BLUE_SCALE
    table = np.moveaxis(table, 0, -1)
    return np.clip(table, 0.0, None).astype(np.float16)


def verify_neutral_gray_scale(brdf_table: np.ndarray) -> dict[str, float]:
    """Ratios moyens `G/R` et `B/R` sur les angles frontaux (`theta_h < 10 deg`, `theta_d < 30 deg`).

    Un materiau gris neutre doit donner des ratios proches de 1 si les facteurs d'echelle (`1.15/1500` pour le vert)
    sont corrects.
    """
    table = np.asarray(brdf_table, dtype=np.float64)
    idx_h = np.arange(MERL_DIMS[0])
    theta_h = (idx_h / MERL_DIMS[0]) ** 2 * (math.pi / 2)
    theta_d = np.arange(MERL_DIMS[1]) / MERL_DIMS[1] * (math.pi / 2)
    sel_h = np.nonzero(theta_h < math.radians(10.0))[0]
    sel_d = np.nonzero(theta_d < math.radians(30.0))[0]
    block = table[np.ix_(sel_h, sel_d)]
    mean_rgb = block.reshape(-1, 3).mean(axis=0)
    red = max(float(mean_rgb[0]), 1e-12)
    return {"g_over_r": float(mean_rgb[1] / red), "b_over_r": float(mean_rgb[2] / red)}


def split_files(files: list[Path], split: str) -> list[Path]:
    """Decoupage reproductible 80/10/10 par tri alphabetique des noms de fichiers."""
    if split not in ("train", "val", "test"):
        raise ValueError(f"split inconnu : {split}")
    ordered = sorted(files, key=lambda p: p.name)
    n = len(ordered)
    n_val = int(round(0.1 * n))
    n_test = int(round(0.1 * n))
    if n >= 3:
        n_val = max(n_val, 1)
        n_test = max(n_test, 1)
    n_train = n - n_val - n_test
    if split == "train":
        return ordered[:n_train]
    if split == "val":
        return ordered[n_train:n_train + n_val]
    return ordered[n_train + n_val:]


class MERLBank:
    """Banque de BRDF MERL en `float16 (N_mat, 90, 90, 180, 3)`, avec repli analytique si elle est absente."""

    def __init__(self, merl_dir: Path | None = None, device: str | torch.device = "cpu", split: str = "train"):
        self.device = torch.device(device)
        self.split = split
        self.names: list[str] = []
        self.table: torch.Tensor | None = None
        self.available = False
        self.num_materials = 0

        if merl_dir is None:
            root = os.environ.get("MATERIALS_SEG_DATA")
            if root:
                merl_dir = Path(root) / "materials" / "merl"
        self.merl_dir = Path(merl_dir) if merl_dir is not None else None
        if self.merl_dir is None or not self.merl_dir.is_dir():
            return
        files = split_files(list(self.merl_dir.glob("*.binary")), split)
        if not files:
            return
        tables = [torch.from_numpy(load_merl_binary(f)) for f in files]
        self.table = torch.stack(tables, dim=0).to(device=self.device, dtype=torch.float16)
        self.names = [f.stem for f in files]
        self.num_materials = len(files)
        self.available = True

    def eval_brdf(
        self,
        mat_ids: torch.Tensor,
        light_dirs: torch.Tensor,
        view_dirs: torch.Tensor,
        normals: torch.Tensor,
    ) -> torch.Tensor:
        """BRDF MERL `[..., 3]` (float32), interpolee trilineairement. `mat_ids` diffuse vers la forme `[...]`."""
        if not self.available or self.table is None:
            raise RuntimeError("banque MERL indisponible (repli analytique requis)")
        theta_h, theta_d, phi_d = directions_to_rusinkiewicz(light_dirs, view_dirs, normals)
        shape = theta_h.shape
        mat = torch.broadcast_to(mat_ids, shape).reshape(-1).to(self.device).long()
        mat = mat.clamp(0, self.num_materials - 1)
        fh = (torch.sqrt((theta_h / (math.pi / 2)).clamp(0.0, 1.0)) * MERL_DIMS[0]).reshape(-1)
        fd = (theta_d / (math.pi / 2) * MERL_DIMS[1]).reshape(-1)
        fp = (phi_d / math.pi * MERL_DIMS[2]).reshape(-1)
        fh = fh.clamp(0.0, MERL_DIMS[0] - 1.0)
        fd = fd.clamp(0.0, MERL_DIMS[1] - 1.0)
        fp = torch.remainder(fp, float(MERL_DIMS[2]))

        h0 = fh.floor().long()
        d0 = fd.floor().long()
        p0 = fp.floor().long()
        wh = (fh - h0).unsqueeze(-1)
        wd = (fd - d0).unsqueeze(-1)
        wp = (fp - p0).unsqueeze(-1)
        h1 = (h0 + 1).clamp_max(MERL_DIMS[0] - 1)
        d1 = (d0 + 1).clamp_max(MERL_DIMS[1] - 1)
        p1 = (p0 + 1) % MERL_DIMS[2]

        flat = self.table.reshape(self.num_materials, -1, 3)

        def tap(hi: torch.Tensor, di: torch.Tensor, pi_: torch.Tensor) -> torch.Tensor:
            idx = (hi * MERL_DIMS[1] + di) * MERL_DIMS[2] + pi_
            return flat[mat, idx].to(torch.float32)

        out = (
            tap(h0, d0, p0) * (1 - wh) * (1 - wd) * (1 - wp)
            + tap(h0, d0, p1) * (1 - wh) * (1 - wd) * wp
            + tap(h0, d1, p0) * (1 - wh) * wd * (1 - wp)
            + tap(h0, d1, p1) * (1 - wh) * wd * wp
            + tap(h1, d0, p0) * wh * (1 - wd) * (1 - wp)
            + tap(h1, d0, p1) * wh * (1 - wd) * wp
            + tap(h1, d1, p0) * wh * wd * (1 - wp)
            + tap(h1, d1, p1) * wh * wd * wp
        )
        return out.reshape(*shape, 3)

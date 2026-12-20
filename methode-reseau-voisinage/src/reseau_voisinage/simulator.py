"""Micro-simulateur GPU a la volee F2 (Blueprint 1 V1) : chartes 64 x 64, 0 Go d'EXR sur disque.

Tout est vectorise en PyTorch (CPU et CUDA). Chaque charte est un morceau de surface plane de 16 mm x 16 mm porteur
d'un champ de hauteur 2,5D (plat, tissage, grain), d'un champ de materiau et d'un champ d'albedo independants, eclaire
et vu par un dispositif aleatoire (nombre de lumieres `M` et de vues `V` variables, P8).

Unites et conventions :
- repere de la charte : `x` colonnes, `y` lignes, `z` normale macro, en mm, origine au centre.
- BRDF de Lambert `f = rho` (le `pi` est absorbe dans l'eclairement), MERL multiplie par `pi`.
- "US" : unite de saut materiau. Un materiau est le vecteur `q = (F0_r, F0_v, F0_b) / 0.04, log2(rugosite),
  brillance_textile / 0.25`. Un saut de 1 US est un deplacement de norme 1 dans cet espace.
- `D^2_ref` : detectabilite d'un saut de reference de 1 US, dans la geometrie et le bruit `kappa (a + b I)` de l'arete,
  apres projection orthogonale sur la base diffuse (3 colonnes `E_k l_k`). Il est independant de l'amplitude `s_e` de
  l'arete. L'oracle neglige le flou PSF et les rebonds, qui ne font que baisser la detectabilite.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import torch
import torch.nn.functional as F

from .merl import MERLBank, compute_geom_film, directions_to_rusinkiewicz  # noqa: F401
from .types import (
    ChartBatch,
    LABEL_C,
    LABEL_IGNORE,
    LABEL_J,
    LABEL_U,
    NOISE_A_DEFAULT,
    NOISE_B_DEFAULT,
    NUM_GROUPS,
)

SCENARIOS: tuple[str, ...] = (
    "mixed",
    "t1_veins_vs_step",
    "t2_glossy_prints_and_bw_weave",
    "t3_blind_band_single_view",
    "t0_glossy_print_vs_weave",
    "t0_gain_calibration",
    "t0_multibounce_bw",
)

US_F0 = 0.04
US_SHEEN = 0.25
D2_U = 9.0
D2_OBS = 16.0
CAVITY_GAIN = 16.0
CAVITY_DIRECT = 0.9
_DEG = math.pi / 180.0
_TWO_PI = 2.0 * math.pi

_METALS = (
    (1.00, 0.71, 0.29),
    (0.95, 0.64, 0.54),
    (0.56, 0.57, 0.58),
    (0.91, 0.92, 0.92),
    (0.97, 0.96, 0.91),
)

ARCH_BLIND, ARCH_METAL, ARCH_PRINT, ARCH_BW, ARCH_S08, ARCH_GENERAL = range(NUM_GROUPS)
_ARCH_PATTERN = [ARCH_BLIND] * 2 + [ARCH_METAL] * 3 + [ARCH_PRINT] * 4 + [ARCH_BW] * 3 + [ARCH_S08] * 2 + [ARCH_GENERAL] * 8


@dataclass
class MicroSimulatorConfig:
    chart_size: int = 64
    pixel_size_mm: float = 0.25
    k_obs: int = 32
    min_leds: int = 12
    max_leds: int = 150
    min_views: int = 1
    max_views: int = 8
    single_view_prob: float = 0.30
    cavity_prob: float = 0.15
    uncalibrated_prob: float = 0.10
    gain_std_uncal: float = 0.12
    gain_std_resid: float = 0.02
    shadow_steps: int = 12
    parallax_steps: int = 16
    edges_per_chart: int = 32
    use_merl: bool = True
    noise_a: tuple[float, float, float] = NOISE_A_DEFAULT
    noise_b: tuple[float, float, float] = NOISE_B_DEFAULT
    kappa_min: float = 1.0
    kappa_max: float = 16.0
    make_recolor: bool = True
    chunk: int = 16


# ---------------------------------------------------------------------------------------------------------------------
# BRDF analytiques (vectorisees, dimension vectorielle `vdim`)
# ---------------------------------------------------------------------------------------------------------------------


def _dot(a: torch.Tensor, b: torch.Tensor, dim: int) -> torch.Tensor:
    return (a * b).sum(dim=dim)


def _unit(a: torch.Tensor, dim: int) -> torch.Tensor:
    return a / a.norm(dim=dim, keepdim=True).clamp_min(1e-9)


def _brdf_parts(
    l: torch.Tensor,
    v: torch.Tensor,
    n: torch.Tensor,
    rough: torch.Tensor,
    f0: torch.Tensor,
    sigma: torch.Tensor,
    sheen: torch.Tensor,
    vdim: int,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Parts de la BRDF.

    Rend `(diff_w, spec_cos)` : `diff_w` = Oren-Nayar x (1 - E_spec(cos_tv)) (forme scalaire), `spec_cos` = (GGX +
    Charlie) x cos_ti (forme vectorielle, `f0`). `rough`, `sigma`, `sheen` ont la forme scalaire, `f0` la forme vectorielle.
    """
    nl = _dot(n, l, vdim).clamp(1e-4, 1.0)
    nv = _dot(n, v, vdim).clamp(1e-4, 1.0)
    h = _unit(l + v, vdim)
    nh = _dot(n, h, vdim).clamp(0.0, 1.0)
    vh = _dot(v, h, vdim).clamp(0.0, 1.0)

    # Oren-Nayar
    s2 = sigma * sigma
    a_on = 1.0 - 0.5 * s2 / (s2 + 0.33)
    b_on = 0.45 * s2 / (s2 + 0.09)
    l_perp = l - n * nl.unsqueeze(vdim)
    v_perp = v - n * nv.unsqueeze(vdim)
    cphi = (_dot(l_perp, v_perp, vdim) / (l_perp.norm(dim=vdim) * v_perp.norm(dim=vdim) + 1e-6)).clamp_min(0.0)
    cmin = torch.minimum(nl, nv)
    cmax = torch.maximum(nl, nv)
    sin_a = torch.sqrt((1.0 - cmin * cmin).clamp_min(0.0))
    tan_b = torch.sqrt((1.0 - cmax * cmax).clamp_min(0.0)) / cmax
    oren = a_on + b_on * cphi * sin_a * tan_b

    f0m = f0.mean(dim=vdim)
    e_spec = f0m + (1.0 - f0m) * (1.0 - nv) ** 5
    diff_w = oren * (1.0 - e_spec).clamp_min(0.0)

    # GGX
    alpha = (rough * rough).clamp_min(1e-3)
    a2 = alpha * alpha
    dd = nh * nh * (a2 - 1.0) + 1.0
    d_ggx = a2 / (math.pi * dd * dd + 1e-12)

    def g1(x: torch.Tensor) -> torch.Tensor:
        return 2.0 * x / (x + torch.sqrt(a2 + (1.0 - a2) * x * x))

    geo = g1(nl) * g1(nv)
    fres_w = (1.0 - vh) ** 5
    spec_scalar = d_ggx * geo / (4.0 * nv)
    fresnel = f0 + (1.0 - f0) * fres_w.unsqueeze(vdim)
    spec = fresnel * spec_scalar.unsqueeze(vdim)

    # Charlie (textile)
    alpha_s = 0.35
    sin_h = torch.sqrt((1.0 - nh * nh).clamp_min(1e-8))
    d_ch = (2.0 + 1.0 / alpha_s) * sin_h ** (1.0 / alpha_s) / _TWO_PI
    v_ch = 1.0 / (4.0 * (nl + nv - nl * nv))
    sheen_cos = sheen * d_ch * v_ch * nl
    return diff_w, spec + sheen_cos.unsqueeze(vdim)


def _gram_schmidt_residual(y: torch.Tensor, cols: torch.Tensor) -> torch.Tensor:
    """Residu de `y [..., K]` apres projection sur les colonnes `cols [..., K, 3]` (Gram-Schmidt double passe)."""
    resid = y
    basis: list[torch.Tensor] = []
    for j in range(cols.shape[-1]):
        q = cols[..., j]
        n0 = q.norm(dim=-1, keepdim=True)
        for _ in range(2):
            for b in basis:
                q = q - (b * q).sum(dim=-1, keepdim=True) * b
        nq = q.norm(dim=-1, keepdim=True)
        q = torch.where(nq > 1e-5 * n0.clamp_min(1e-30), q / nq.clamp_min(1e-30), torch.zeros_like(q))
        basis.append(q)
        resid = resid - (q * resid).sum(dim=-1, keepdim=True) * q
    return resid


def _q_of(f0: torch.Tensor, rough: torch.Tensor, sheen: torch.Tensor) -> torch.Tensor:
    return torch.cat([f0 / US_F0, torch.log2(rough).unsqueeze(-1), (sheen / US_SHEEN).unsqueeze(-1)], dim=-1)


def _soft_clip(x: torch.Tensor, ceiling: float = 2.0) -> torch.Tensor:
    """Compression douce des reflets de sources ponctuelles (un pixel reel integre le pic et ne sature pas)."""
    return ceiling * torch.tanh(x / ceiling)


def assign_labels(d2: torch.Tensor, s_e: torch.Tensor, w_e: torch.Tensor) -> torch.Tensor:
    """Oracle d'etiquetage strictement disjoint a partir de `D^2_ref`, de l'amplitude (US) et de la largeur (mm)."""
    obs = d2 >= D2_OBS
    is_u = d2 < D2_U
    is_j = obs & (s_e >= 1.0) & (w_e <= 1.0)
    is_c = obs & ((s_e <= 0.3) | (w_e >= 6.0))
    labels = torch.full(d2.shape, LABEL_IGNORE, dtype=torch.int64, device=d2.device)
    labels = torch.where(is_c, torch.full_like(labels, LABEL_C), labels)
    labels = torch.where(is_j, torch.full_like(labels, LABEL_J), labels)
    labels = torch.where(is_u, torch.full_like(labels, LABEL_U), labels)
    return labels


class GPUMicroSimulator:
    """Generateur de chartes a la volee. `sample_batch` rend un `ChartBatch` complet (entrees et cibles)."""

    def __init__(
        self,
        cfg: MicroSimulatorConfig | None = None,
        device: str | torch.device = "cpu",
        seed: int = 0,
        merl_bank: MERLBank | None = None,
    ):
        self.cfg = cfg or MicroSimulatorConfig()
        self.device = torch.device(device)
        self._gen = torch.Generator(device=self.device)
        self._gen.manual_seed(int(seed))
        self._g = self._gen
        if merl_bank is not None:
            self.merl = merl_bank
        elif self.cfg.use_merl:
            self.merl = MERLBank(device=self.device, split="train")
        else:
            self.merl = None
        self._metals = torch.tensor(_METALS, dtype=torch.float32, device=self.device)

    # ------------------------------------------------------------------------------------------------------------------
    # aleatoire
    # ------------------------------------------------------------------------------------------------------------------

    def _u(self, *shape: int, lo: float = 0.0, hi: float = 1.0) -> torch.Tensor:
        return lo + (hi - lo) * torch.rand(shape, generator=self._g, device=self.device)

    def _logu(self, *shape: int, lo: float, hi: float) -> torch.Tensor:
        return torch.exp(self._u(*shape, lo=math.log(lo), hi=math.log(hi)))

    def _n(self, *shape: int) -> torch.Tensor:
        return torch.randn(shape, generator=self._g, device=self.device)

    def _i(self, shape: tuple[int, ...], lo: int, hi: int) -> torch.Tensor:
        return torch.randint(lo, hi, shape, generator=self._g, device=self.device)

    # ------------------------------------------------------------------------------------------------------------------
    # API publique
    # ------------------------------------------------------------------------------------------------------------------

    @torch.no_grad()
    def sample_batch(
        self, batch_size: int, k_obs: int | None = None, scenario: str = "mixed", seed: int | None = None
    ) -> ChartBatch:
        if scenario not in SCENARIOS:
            raise ValueError(f"scenario inconnu : {scenario} (attendu parmi {SCENARIOS})")
        if seed is None:
            self._g = self._gen
        else:
            self._g = torch.Generator(device=self.device)
            self._g.manual_seed(int(seed))
        k = int(k_obs if k_obs is not None else self.cfg.k_obs)
        spec = self._scenario_spec(scenario)
        if spec["accept"] is None:
            out = self._make(batch_size, k, spec)
        else:
            out = self._make_accepted(batch_size, k, spec)
        return self._finalize(out, spec, scenario)

    # ------------------------------------------------------------------------------------------------------------------
    # scenarios
    # ------------------------------------------------------------------------------------------------------------------

    def _scenario_spec(self, name: str) -> dict:
        spec: dict = {
            "name": name, "noise": True, "psf": True, "v_range": None, "m_range": None, "force_single": False,
            "blind": False, "dev_type": None, "geom": None, "slope": None, "exposure": None, "rough_a": None,
            "accept": None, "all_primary": False, "pair": None, "gains": False, "cells": "balanced", "f0_a": None,
        }
        if name == "t1_veins_vs_step":
            spec.update(v_range=(3, self.cfg.max_views), m_range=(max(self.cfg.min_leds, 24), self.cfg.max_leds),
                        exposure=(0.3, 0.8), accept="observable", all_primary=True, cells="t1", rough_a=(0.25, 0.4),
                        f0_a=(0.045, 0.06))
        elif name == "t2_glossy_prints_and_bw_weave":
            spec.update(v_range=(2, self.cfg.max_views), m_range=(max(self.cfg.min_leds, 24), self.cfg.max_leds),
                        exposure=(0.3, 0.8), accept="observable", all_primary=True, cells="t2")
        elif name == "t3_blind_band_single_view":
            spec.update(force_single=True, blind=True, dev_type=0, exposure=(0.04, 0.15), accept="blind", cells="t3")
        elif name == "t0_glossy_print_vs_weave":
            spec.update(noise=False, psf=False, pair="print_weave", cells="t0", v_range=(2, self.cfg.max_views))
        elif name == "t0_gain_calibration":
            spec.update(noise=False, psf=False, gains=True, cells="t0", dev_type=0, m_range=(12, 15), v_range=(3, 3))
        elif name == "t0_multibounce_bw":
            spec.update(noise=False, psf=False, pair="bw", cells="t0", v_range=(2, self.cfg.max_views))
        return spec

    # ------------------------------------------------------------------------------------------------------------------
    # boucle de generation (par paquets) et rejet
    # ------------------------------------------------------------------------------------------------------------------

    def _make(self, n: int, k: int, spec: dict) -> dict[str, torch.Tensor]:
        arch, col, mat = self._assign_archetypes(n, spec)
        step = max(2, self.cfg.chunk - (self.cfg.chunk % 2))
        parts = []
        for s in range(0, n, step):
            e = min(n, s + step)
            parts.append(self._make_chunk(e - s, k, spec, arch[s:e], col[s:e], mat[s:e]))
        return _cat(parts)

    def _make_accepted(self, n: int, k: int, spec: dict) -> dict[str, torch.Tensor]:
        """Tirage avec rejet : ne garde que les chartes dont l'observabilite voulue est atteinte (strates equilibrees)."""
        stratified = spec["name"] == "t1_veins_vs_step"
        need = [n - n // 2, n // 2] if stratified else [n]
        kept: list[list[dict[str, torch.Tensor]]] = [[] for _ in need]
        best: list[dict[str, torch.Tensor] | None] = [None for _ in need]
        for _ in range(10):
            m = max(2 * sum(need), 8)
            out = self._make(m, k, spec)
            ok, score = self._accept(out, spec)
            strata = (out["prof"] == 3).long() if stratified else torch.zeros(m, dtype=torch.long, device=self.device)
            for si in range(len(need)):
                if need[si] <= 0:
                    continue
                in_s = strata == si
                idx = torch.nonzero(ok & in_s).flatten()[: need[si]]
                if idx.numel() > 0:
                    kept[si].append(_take(out, idx))
                    need[si] -= idx.numel()
                if need[si] > 0 and in_s.any():
                    cand = torch.nonzero(in_s).flatten()
                    top = cand[torch.argsort(score[cand], descending=True)[: need[si]]]
                    best[si] = _take(out, top)
            if all(x <= 0 for x in need):
                break
        for si in range(len(need)):
            if need[si] > 0 and best[si] is not None:
                kept[si].append(_take(best[si], torch.arange(min(need[si], best[si]["radiance"].shape[0]), device=self.device)))
        merged = _cat([p for stratum in kept for p in stratum])
        order = torch.randperm(merged["radiance"].shape[0], generator=self._g, device=self.device)[:n]
        return _take(merged, order)

    def _accept(self, out: dict[str, torch.Tensor], spec: dict) -> tuple[torch.Tensor, torch.Tensor]:
        d2 = out["d2_1"]
        if spec["accept"] == "observable":
            score = d2.min(dim=1).values
            return score >= D2_OBS * 1.1 * self.cfg.kappa_min, score
        score = -d2.max(dim=1).values
        return 1.1 * d2.max(dim=1).values / D2_U <= self.cfg.kappa_max, score

    # ------------------------------------------------------------------------------------------------------------------
    # archetypes et plan factoriel 2 x 2 equilibre
    # ------------------------------------------------------------------------------------------------------------------

    def _assign_archetypes(self, n: int, spec: dict) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Archetype (groupe GroupDRO), arete de couleur et arete de materiau de chaque charte."""
        name = spec["name"]
        if name == "mixed":
            pattern = torch.tensor(_ARCH_PATTERN, device=self.device)
            reps = (n + len(pattern) - 1) // len(pattern)
            perm = torch.randperm(len(pattern) * reps, generator=self._g, device=self.device)
            arch = pattern.repeat(reps)[perm][:n]
        elif name == "t3_blind_band_single_view":
            arch = torch.full((n,), ARCH_BLIND, device=self.device)
        elif name == "t2_glossy_prints_and_bw_weave":
            arch = torch.where(torch.arange(n, device=self.device) % 2 == 0, ARCH_PRINT, ARCH_BW)
        elif name == "t0_multibounce_bw":
            arch = torch.full((n,), ARCH_BW, device=self.device)
        elif name == "t0_glossy_print_vs_weave":
            arch = torch.where(torch.arange(n, device=self.device) % 2 == 0, ARCH_PRINT, ARCH_BW)
        else:
            arch = torch.full((n,), ARCH_GENERAL, device=self.device)

        if spec["cells"] == "t1":
            return arch, self._u(n) < 0.5, torch.ones(n, dtype=torch.bool, device=self.device)
        if spec["cells"] == "t2":
            return arch, torch.ones(n, dtype=torch.bool, device=self.device), torch.zeros(n, dtype=torch.bool, device=self.device)
        if spec["cells"] == "t0":
            zeros = torch.zeros(n, dtype=torch.bool, device=self.device)
            return arch, zeros, zeros.clone()

        # plan 2 x 2 equilibre : les archetypes figes comptent d'abord, les autres comblent les cases en deficit
        arch_l = arch.cpu().tolist()
        noise = self._u(n, 4).cpu().tolist()
        counts = [[0, 0], [0, 0]]
        col_l = [0] * n
        mat_l = [0] * n
        flexible = []
        for i, a in enumerate(arch_l):
            if a in (ARCH_PRINT, ARCH_BW):
                col_l[i], mat_l[i] = 1, 0
                counts[1][0] += 1
            else:
                flexible.append(i)
        target = n / 4.0
        for i in flexible:
            cells = [(0, 0), (0, 1)] if arch_l[i] == ARCH_METAL else [(0, 0), (0, 1), (1, 0), (1, 1)]
            best = max(cells, key=lambda cm: target - counts[cm[0]][cm[1]] + 1e-3 * noise[i][cm[0] * 2 + cm[1]])
            col_l[i], mat_l[i] = best
            counts[best[0]][best[1]] += 1
        col = torch.tensor(col_l, dtype=torch.bool, device=self.device)
        mat = torch.tensor(mat_l, dtype=torch.bool, device=self.device)
        return arch, col, mat

    # ------------------------------------------------------------------------------------------------------------------
    # une charte : parametres du chunk
    # ------------------------------------------------------------------------------------------------------------------

    def _grid(self) -> tuple[torch.Tensor, torch.Tensor]:
        h = self.cfg.chart_size
        ax = (torch.arange(h, device=self.device, dtype=torch.float32) - (h - 1) / 2.0) * self.cfg.pixel_size_mm
        yy, xx = torch.meshgrid(ax, ax, indexing="ij")
        return xx, yy

    def _random_albedo(self, m: int) -> torch.Tensor:
        lum = self._u(m, 1, lo=0.05, hi=0.9)
        tint = self._u(m, 3)
        tint = tint / tint.max(dim=-1, keepdim=True).values.clamp_min(1e-3)
        sat = self._u(m, 1)
        return (lum * ((1.0 - sat) + sat * tint)).clamp(0.02, 0.95)

    def _contrast_albedo(self, rho: torch.Tensor) -> torch.Tensor:
        lum = rho.mean(dim=-1, keepdim=True)
        sign = torch.where(lum > 0.5, -1.0, 1.0)
        lum2 = (lum + sign * self._u(rho.shape[0], 1, lo=0.3, hi=0.7)).clamp(0.04, 0.95)
        tint = self._u(rho.shape[0], 3)
        tint = tint / tint.max(dim=-1, keepdim=True).values.clamp_min(1e-3)
        sat = self._u(rho.shape[0], 1)
        return (lum2 * ((1.0 - sat) + sat * tint)).clamp(0.02, 0.95)

    def _draw_chart(self, m: int, spec: dict, arch: torch.Tensor, col: torch.Tensor, mat: torch.Tensor) -> dict:
        cfg = self.cfg
        dev = self.device
        c: dict[str, torch.Tensor] = {"arch": arch, "has_col": col, "has_mat": mat}
        is_metal = arch == ARCH_METAL
        c["conductor"] = is_metal

        # geometrie
        r = self._u(m)
        gk = torch.where(r < 0.35, 0, torch.where(r < 0.70, 1, 2))
        gk = torch.where(arch == ARCH_PRINT, 0, gk)
        gk = torch.where(arch == ARCH_BW, 1, gk)
        if spec["geom"] is not None:
            gk = torch.full_like(gk, spec["geom"])
        c["gk"] = gk
        c["slope_deg"] = self._u(m, lo=5.0, hi=18.0)
        c["period"] = self._u(m, lo=0.5, hi=1.5)
        c["period"] = torch.where(arch == ARCH_BW, self._u(m, lo=0.8, hi=1.5), c["period"])
        c["wangle"] = self._u(m, lo=-0.3, hi=0.3)
        c["grain_f0"] = self._u(m, lo=0.7, hi=1.6)
        c["ph"] = self._u(m, 2, lo=0.0, hi=_TWO_PI)

        # materiau A
        rough_a = self._logu(m, lo=0.1, hi=0.8)
        var = self._i((m,), 0, 3)
        rough_print = torch.where(var == 0, self._u(m, lo=0.6, hi=0.85),
                                  torch.where(var == 1, self._u(m, lo=0.3, hi=0.5), self._u(m, lo=0.05, hi=0.2)))
        rough_a = torch.where(arch == ARCH_PRINT, rough_print, rough_a)
        rough_a = torch.where(arch == ARCH_BW, self._u(m, lo=0.5, hi=0.85), rough_a)
        if spec["rough_a"] is not None:
            rough_a = self._u(m, lo=spec["rough_a"][0], hi=spec["rough_a"][1])
        metal_idx = self._i((m,), 0, len(_METALS))
        metal_idx_b = torch.where(self._u(m) < 0.7, (metal_idx + 1 + self._i((m,), 0, len(_METALS) - 1)) % len(_METALS),
                                  metal_idx)
        f0_lo, f0_hi = spec["f0_a"] or (0.03, 0.06)
        f0_diel = self._u(m, 1, lo=f0_lo, hi=f0_hi).expand(m, 3)
        f0_a = torch.where(is_metal[:, None], (self._metals[metal_idx] * (1.0 + 0.03 * self._n(m, 3))).clamp(0.05, 1.0),
                           f0_diel)
        rough_a = torch.where(is_metal, self._logu(m, lo=0.08, hi=0.45), rough_a)
        textile = (gk == 1) & ~is_metal
        sheen_a = torch.where(textile & (self._u(m) < 0.5), self._u(m, lo=0.1, hi=0.6), torch.zeros(m, device=dev))
        sigma = torch.where(is_metal, torch.zeros(m, device=dev), self._u(m, lo=0.0, hi=0.4))
        c["rough_a"], c["f0_a"], c["sheen_a"], c["sigma"] = rough_a, f0_a, sheen_a, sigma

        # profil d'interface materiau (equilibre marches / veines / rampes pour T1)
        pr = self._u(m)
        prof = torch.where(pr < 0.60, 1, torch.where(pr < 0.72, 2, 3))
        if spec["name"] == "t1_veins_vs_step":
            prof = torch.where(torch.arange(m, device=dev) % 2 == 0, 1, 3)
        prof = torch.where(mat, prof, torch.zeros_like(prof))
        c["prof"] = prof
        weak = self._u(m) < 0.08
        s_step = torch.where(weak, self._u(m, lo=0.35, hi=0.95), self._logu(m, lo=0.7, hi=6.0))
        s_target = torch.where(prof == 1, s_step, self._logu(m, lo=0.8, hi=4.0))
        period_v = self._u(m, lo=12.0, hi=25.0)
        w_m = torch.where(prof == 1, self._u(m, lo=0.1, hi=0.9),
                          torch.where(prof == 2, self._u(m, lo=6.0, hi=10.0), period_v / 2.0))
        c["w_m"], c["P_m"] = w_m, period_v
        c["psi_m"] = self._u(m, lo=0.0, hi=_TWO_PI)
        c["k_m"] = self._u(m, lo=-0.03, hi=0.03)
        c["c_m"] = torch.where(prof == 3, self._u(m, lo=-3.0, hi=3.0), self._u(m, lo=-2.0, hi=2.0))

        # materiau B
        raw = self._n(m, 3) * torch.tensor([0.5, 1.0, 0.6], device=dev)
        raw = raw * torch.stack([torch.ones(m, device=dev), torch.ones(m, device=dev), textile.float()], dim=-1)
        u_dir = raw / raw.norm(dim=-1, keepdim=True).clamp_min(1e-6)
        if spec["name"] == "t1_veins_vs_step":
            sign = torch.where(self._u(m) < 0.5, -1.0, 1.0)
            u_dir = torch.stack([torch.full((m,), 0.5, device=dev) * sign, torch.full((m,), 0.866, device=dev) * sign,
                                 torch.zeros(m, device=dev)], dim=-1)
            s_target = torch.full((m,), 1.2, device=dev)
        f0_b_d = (f0_a + US_F0 * (u_dir[:, 0] * s_target / math.sqrt(3.0))[:, None]).clamp(0.02, 0.08)
        rough_b_d = (rough_a * torch.exp2(u_dir[:, 1] * s_target)).clamp(0.04, 0.9)
        sheen_b_d = (sheen_a + US_SHEEN * u_dir[:, 2] * s_target).clamp(0.0, 1.0)
        rough_b_m = (rough_a * torch.exp2(torch.where(metal_idx_b == metal_idx, torch.sign(self._n(m)) * s_target.clamp(1.0, 3.0),
                                                      self._n(m).clamp(-1, 1)))).clamp(0.04, 0.9)
        f0_b_m = self._metals[metal_idx_b]
        f0_b = torch.where(is_metal[:, None], f0_b_m, f0_b_d)
        rough_b = torch.where(is_metal, rough_b_m, rough_b_d)
        sheen_b = torch.where(is_metal, torch.zeros_like(sheen_a), sheen_b_d)
        c["f0_b"] = torch.where(mat[:, None], f0_b, f0_a)
        c["rough_b"] = torch.where(mat, rough_b, rough_a)
        c["sheen_b"] = torch.where(mat, sheen_b, sheen_a)

        # albedo
        rho_a, rho_c = self._random_albedo(m), None
        rho_c = self._contrast_albedo(rho_a)
        bw = arch == ARCH_BW
        dark = 0.1 + self._u(m, 1, lo=-0.01, hi=0.01)
        light = 0.9 + self._u(m, 1, lo=-0.01, hi=0.01)
        swap = (self._u(m) < 0.5)[:, None]
        rho_a = torch.where(bw[:, None], torch.where(swap, dark, light).expand(m, 3), rho_a)
        rho_c = torch.where(bw[:, None], torch.where(swap, light, dark).expand(m, 3), rho_c)
        rho2_a, rho2_c = self._random_albedo(m), None
        rho2_c = self._contrast_albedo(rho2_a)
        zero3 = torch.zeros(m, 3, device=dev)
        c["rho_a"] = torch.where(is_metal[:, None], zero3, rho_a)
        c["rho_c"] = torch.where(is_metal[:, None], zero3, rho_c)
        c["rho2_a"] = torch.where(is_metal[:, None], zero3, rho2_a)
        c["rho2_c"] = torch.where(is_metal[:, None], zero3, rho2_c)

        # interface de couleur
        coloc = col & mat & (self._u(m) < 0.4)
        sep = col & mat & ~coloc
        c["colocated"] = coloc
        sign_c = torch.where(self._u(m) < 0.5, -1.0, 1.0)
        c["psi_c"] = torch.where(col & mat, c["psi_m"], self._u(m, lo=0.0, hi=_TWO_PI))
        c["c_c"] = torch.where(coloc, c["c_m"] + self._u(m, lo=-0.1, hi=0.1),
                               torch.where(sep, c["c_m"] + sign_c * self._u(m, lo=3.0, hi=5.5), self._u(m, lo=-3.0, hi=3.0)))
        c["k_c"] = torch.where(col & mat, c["k_m"], self._u(m, lo=-0.03, hi=0.03))
        pc = self._u(m)
        pat_gen = torch.where(pc < 0.70, 0, torch.where(pc < 0.85, 1, torch.where(pc < 0.90, 2, torch.where(pc < 0.95, 3, 4))))
        pat_print = self._i((m,), 0, 5)
        pat_bw = torch.where(self._u(m) < 0.5, 0, 1)
        pat = torch.where(arch == ARCH_PRINT, pat_print, torch.where(bw, pat_bw, pat_gen))
        pat = torch.where(col & mat, torch.where(pat > 1, torch.zeros_like(pat), pat), pat)
        c["pat"] = pat
        c["P_c"] = self._u(m, lo=2.5, hi=6.0)

        # lumiere et divers (centre sur l'eclairement reel MARTINE/banc ~0.084 jusqu'aux objets brillants)
        lo, hi = spec["exposure"] or (0.05, 0.45)
        exp_gen = self._logu(m, lo=lo, hi=hi)
        exp_blind = self._logu(m, lo=0.015, hi=0.06)
        c["exposure"] = torch.where(arch == ARCH_BLIND, exp_blind, exp_gen) if spec["exposure"] is None else exp_gen
        s08_amp = torch.where(arch == ARCH_S08, self._u(m, lo=4.0, hi=10.0), self._u(m, lo=0.0, hi=1.5))
        c["s08_deg"] = s08_amp
        c["bowl"] = (self._u(m) < cfg.cavity_prob) & ~is_metal
        c["k_dd"] = self._u(m, lo=0.1, hi=0.35)
        c["k_ds"] = self._u(m, lo=0.05, hi=0.2)
        merl_id = torch.full((m,), -1, dtype=torch.int64, device=dev)
        if self.merl is not None and self.merl.available:
            use = (arch == ARCH_GENERAL) & ~col & ~mat & (self._u(m) < 0.5)
            merl_id = torch.where(use, self._i((m,), 0, self.merl.num_materials), merl_id)
        c["merl_id"] = merl_id
        c["u_ref_rand"] = self._n(m, 3) * torch.tensor([0.6, 1.0, 0.5], device=dev) * torch.stack(
            [torch.ones(m, device=dev), torch.ones(m, device=dev), textile.float()], dim=-1)
        c["u_ref_rand"] = c["u_ref_rand"] / c["u_ref_rand"].norm(dim=-1, keepdim=True).clamp_min(1e-6)

        self._override_t0(c, spec, m)
        self._finalize_contrast(c)
        return c

    def _override_t0(self, c: dict, spec: dict, m: int) -> None:
        dev = self.device
        if spec["pair"] == "print_weave":
            even = (torch.arange(m, device=dev) % 2 == 0)
            c["gk"] = torch.where(even, 0, 1)
            c["slope_deg"] = torch.full((m,), 10.0, device=dev)
            c["has_col"] = even.clone()
            c["has_mat"] = torch.zeros_like(even)
            c["prof"] = torch.zeros_like(c["prof"])
            c["pat"] = torch.where(self._u(m) < 0.5, 1, 2)
            gray = lambda a: torch.full((m, 3), a, device=dev)  # noqa: E731
            c["rho_a"] = torch.where(even[:, None], gray(0.05), gray(0.4))
            c["rho_c"] = torch.where(even[:, None], gray(0.90), gray(0.4))
            c["rho2_a"], c["rho2_c"] = c["rho_a"], c["rho_c"]
            c["rough_a"] = torch.full((m,), 0.10, device=dev)
            c["f0_a"] = gray(0.04)
            c["sheen_a"] = torch.zeros(m, device=dev)
            c["sigma"] = torch.full((m,), 0.1, device=dev)
            c["conductor"] = torch.zeros_like(even)
            c["colocated"] = torch.zeros_like(even)
            c["bowl"] = torch.zeros_like(even)
            c["merl_id"] = torch.full((m,), -1, dtype=torch.int64, device=dev)
            c["s08_deg"] = torch.zeros(m, device=dev)
            c["exposure"] = torch.full((m,), 0.3, device=dev)
        elif spec["pair"] == "bw":
            odd = (torch.arange(m, device=dev) % 2 == 1)
            c["gk"] = torch.ones_like(c["gk"])
            c["period"] = torch.full((m,), 1.0, device=dev)
            c["slope_deg"] = torch.full((m,), 18.0, device=dev)
            c["wangle"] = torch.zeros(m, device=dev)
            c["has_col"] = torch.zeros_like(odd)
            c["has_mat"] = torch.zeros_like(odd)
            c["prof"] = torch.zeros_like(c["prof"])
            c["rough_a"] = torch.full((m,), 0.8, device=dev)
            c["f0_a"] = torch.full((m, 3), 0.04, device=dev)
            c["sheen_a"] = torch.zeros(m, device=dev)
            c["sigma"] = torch.full((m,), 0.2, device=dev)
            c["conductor"] = torch.zeros_like(odd)
            c["colocated"] = torch.zeros_like(odd)
            c["bowl"] = torch.zeros_like(odd)
            c["merl_id"] = torch.full((m,), -1, dtype=torch.int64, device=dev)
            c["s08_deg"] = torch.zeros(m, device=dev)
            c["exposure"] = torch.full((m,), 0.3, device=dev)
            for key in ("gk", "period", "slope_deg", "wangle", "ph", "grain_f0"):
                c[key][1::2] = c[key][0::2][: c[key][1::2].shape[0]]
            rho = torch.where(odd[:, None], torch.full((m, 3), 0.9, device=dev), torch.full((m, 3), 0.1, device=dev))
            c["rho_a"], c["rho_c"], c["rho2_a"], c["rho2_c"] = rho, rho, rho, rho
        elif spec["gains"]:
            c["gk"] = torch.zeros_like(c["gk"])
            c["has_col"] = torch.zeros(m, dtype=torch.bool, device=dev)
            c["has_mat"] = torch.zeros(m, dtype=torch.bool, device=dev)
            c["prof"] = torch.zeros_like(c["prof"])
            c["rho_a"] = self._u(m, 3, lo=0.25, hi=0.75)
            c["rho_c"] = c["rho_a"]
            c["rho2_a"], c["rho2_c"] = c["rho_a"], c["rho_a"]
            c["rough_a"] = self._u(m, lo=0.75, hi=0.90)
            c["f0_a"] = torch.full((m, 3), 0.04, device=dev)
            c["sheen_a"] = torch.zeros(m, device=dev)
            c["sigma"] = torch.zeros(m, device=dev)
            c["conductor"] = torch.zeros(m, dtype=torch.bool, device=dev)
            c["colocated"] = torch.zeros(m, dtype=torch.bool, device=dev)
            c["bowl"] = torch.zeros(m, dtype=torch.bool, device=dev)
            c["merl_id"] = torch.full((m,), -1, dtype=torch.int64, device=dev)
            c["s08_deg"] = torch.zeros(m, device=dev)
            c["exposure"] = torch.full((m,), 0.3, device=dev)
        if spec["pair"] is not None:
            c["ph"][1::2] = c["ph"][0::2][: c["ph"][1::2].shape[0]]

    def _finalize_contrast(self, c: dict) -> None:
        """Amplitude `s_e` (US) et direction `u_e` reelles, derivees des parametres A et B apres clamp."""
        mat = c["has_mat"] & (c["prof"] > 0)
        c["f0_b"] = torch.where(mat[:, None], c["f0_b"], c["f0_a"])
        c["rough_b"] = torch.where(mat, c["rough_b"], c["rough_a"])
        c["sheen_b"] = torch.where(mat, c["sheen_b"], c["sheen_a"])
        qa = _q_of(c["f0_a"], c["rough_a"], c["sheen_a"])
        qb = _q_of(c["f0_b"], c["rough_b"], c["sheen_b"])
        dq = qb - qa
        s_e = dq.norm(dim=-1)
        u_real = dq / s_e.clamp_min(1e-9).unsqueeze(-1)
        ur = c["u_ref_rand"]
        u_ref = torch.stack([ur[:, 0] / math.sqrt(3.0)] * 3 + [ur[:, 1], ur[:, 2]], dim=-1)
        c["s_e"] = torch.where(mat, s_e, torch.zeros_like(s_e))
        c["u_e"] = torch.where((mat & (s_e > 1e-6))[:, None], u_real, u_ref)
        f0n = c["f0_b"] / c["f0_b"].mean(dim=-1, keepdim=True).clamp_min(1e-6)
        f0an = c["f0_a"] / c["f0_a"].mean(dim=-1, keepdim=True).clamp_min(1e-6)
        tint_jump = (f0n - f0an).norm(dim=-1) > 0.05
        c["recolor_pos"] = ~(c["conductor"] & mat & tint_jump)

    # ------------------------------------------------------------------------------------------------------------------
    # champs : hauteur, materiau, albedo
    # ------------------------------------------------------------------------------------------------------------------

    def _heights(self, c: dict, xx: torch.Tensor, yy: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Champ de hauteur `[m, H, W]` (mm) et ses pentes `(dh/dx, dh/dy)`. Pentes analytiques pour le tissage."""
        m = c["gk"].shape[0]
        ps = self.cfg.pixel_size_mm
        h_size = self.cfg.chart_size
        slope = torch.tan(c["slope_deg"] * _DEG)
        # tissage plan : h = A sin(k u + p1) sin(k v + p2), pente RMS = A k / sqrt(2) par axe combine
        ang = c["wangle"][:, None, None]
        ca, sa = torch.cos(ang), torch.sin(ang)
        u = xx * ca + yy * sa
        v = -xx * sa + yy * ca
        k = (_TWO_PI / c["period"])[:, None, None]
        amp = (math.sqrt(2.0) * slope)[:, None, None] / k
        su, cu = torch.sin(k * u + c["ph"][:, 0, None, None]), torch.cos(k * u + c["ph"][:, 0, None, None])
        sv, cv = torch.sin(k * v + c["ph"][:, 1, None, None]), torch.cos(k * v + c["ph"][:, 1, None, None])
        weave = amp * su * sv
        hu, hv = amp * k * cu * sv, amp * k * su * cv
        w_gx, w_gy = hu * ca - hv * sa, hu * sa + hv * ca
        # grain : bruit blanc filtre en bande, normalise a la meme pente RMS
        noise = torch.randn((m, h_size, h_size), generator=self._g, device=self.device)
        spec_ = torch.fft.rfft2(noise)
        fy = torch.fft.fftfreq(h_size, d=ps, device=self.device)[:, None]
        fx = torch.fft.rfftfreq(h_size, d=ps, device=self.device)[None, :]
        fr = torch.sqrt(fx * fx + fy * fy).clamp_min(1e-3)
        f0 = c["grain_f0"][:, None, None]
        band = torch.exp(-0.5 * (torch.log2(fr[None] / f0) / 0.5) ** 2)
        grain = torch.fft.irfft2(spec_ * band, s=(h_size, h_size))
        g_gx, g_gy = self._gradient(grain)
        rms = torch.sqrt((g_gx * g_gx + g_gy * g_gy).mean(dim=(-2, -1), keepdim=True)).clamp_min(1e-9)
        scale = slope[:, None, None] / rms
        grain, g_gx, g_gy = grain * scale, g_gx * scale, g_gy * scale
        gk = c["gk"][:, None, None]
        zero = torch.zeros_like(weave)
        height = torch.where(gk == 1, weave, torch.where(gk == 2, grain, zero))
        gx = torch.where(gk == 1, w_gx, torch.where(gk == 2, g_gx, zero))
        gy = torch.where(gk == 1, w_gy, torch.where(gk == 2, g_gy, zero))
        return height, gx, gy

    def _gradient(self, h: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        ps = self.cfg.pixel_size_mm
        hp = F.pad(h.unsqueeze(1), (1, 1, 1, 1), mode="replicate").squeeze(1)
        gx = (hp[:, 1:-1, 2:] - hp[:, 1:-1, :-2]) / (2.0 * ps)
        gy = (hp[:, 2:, 1:-1] - hp[:, :-2, 1:-1]) / (2.0 * ps)
        return gx, gy

    @staticmethod
    def _dist(psi: torch.Tensor, k: torch.Tensor, xx: torch.Tensor, yy: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        nx, ny = torch.cos(psi)[:, None, None], torch.sin(psi)[:, None, None]
        along = xx * (-ny) + yy * nx
        return xx * nx + yy * ny + k[:, None, None] * along * along, along

    def _fields(self, c: dict, xx: torch.Tensor, yy: torch.Tensor) -> dict[str, torch.Tensor]:
        m = c["gk"].shape[0]
        d_m, _ = self._dist(c["psi_m"], c["k_m"], xx, yy)
        x = d_m - c["c_m"][:, None, None]
        delta = (c["w_m"] / 2.197).clamp_min(0.03)[:, None, None]
        prof = c["prof"][:, None, None]
        s_tanh = 0.5 * (1.0 + torch.tanh(x / delta))
        s_vein = 0.5 * (1.0 + torch.sin(_TWO_PI * x / c["P_m"][:, None, None]))
        sm = torch.where(prof == 3, s_vein, torch.where(prof > 0, s_tanh, torch.zeros_like(s_tanh)))

        d_c, along = self._dist(c["psi_c"], c["k_c"], xx, yy)
        xc = d_c - c["c_c"][:, None, None]
        pc = c["P_c"][:, None, None]
        edge = 0.1
        step = 0.5 * (1.0 + torch.tanh(xc / edge))
        g = pc / (_TWO_PI * edge)
        stripes = 0.5 * (1.0 + torch.tanh(g * torch.sin(_TWO_PI * xc / pc)))
        checker = 0.5 * (1.0 + torch.tanh(g * g * torch.sin(_TWO_PI * xc / pc) * torch.sin(_TWO_PI * along / pc) / 4.0))
        nx, ny = torch.cos(c["psi_c"])[:, None, None], torch.sin(c["psi_c"])[:, None, None]
        px = xx - c["c_c"][:, None, None] * nx
        py = yy - c["c_c"][:, None, None] * ny
        pd = (1.4 * pc)
        cx_ = px - pd * torch.round(px / pd)
        cy_ = py - pd * torch.round(py / pd)
        dots = 0.5 * (1.0 + torch.tanh((0.3 * pd - torch.sqrt(cx_ * cx_ + cy_ * cy_)) / edge))
        pat = c["pat"][:, None, None]
        sc = torch.where(pat == 1, stripes, torch.where(pat == 2, checker, torch.where(pat == 3, dots, step)))
        sc = torch.where(c["has_col"][:, None, None], sc, torch.zeros_like(sc))

        # trompe-l'oeil : relief cuit dans l'albedo (modulation de luminance, sans relief reel)
        fake_h = self._fake_height(m)
        fgx, fgy = self._gradient(fake_h)
        frms = torch.sqrt((fgx * fgx + fgy * fgy).mean(dim=(-2, -1), keepdim=True)).clamp_min(1e-9)
        fake = (0.5 + 0.5 * (fgx + fgy) / (math.sqrt(2.0) * 2.0 * frms)).clamp(0.0, 1.0)
        trompe = torch.where(pat == 4, 0.45 + 0.55 * fake, torch.ones_like(fake))

        def mix(a: torch.Tensor, b: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
            return a[:, :, None, None] + (b - a)[:, :, None, None] * s[:, None]

        rho = mix(c["rho_a"], c["rho_c"], sc) * trompe[:, None]
        rho2 = mix(c["rho2_a"], c["rho2_c"], sc) * trompe[:, None]
        f0 = mix(c["f0_a"], c["f0_b"], sm)
        rough = torch.exp(torch.log(c["rough_a"])[:, None, None] + (torch.log(c["rough_b"]) - torch.log(c["rough_a"]))[:, None, None] * sm)
        sheen = c["sheen_a"][:, None, None] + (c["sheen_b"] - c["sheen_a"])[:, None, None] * sm
        return {"sm": sm, "sc": sc, "d_m": d_m, "rho": rho, "rho2": rho2, "f0": f0, "rough": rough.unsqueeze(1),
                "sheen": sheen.unsqueeze(1)}

    def _fake_height(self, m: int) -> torch.Tensor:
        h_size = self.cfg.chart_size
        noise = torch.randn((m, h_size, h_size), generator=self._g, device=self.device)
        spec_ = torch.fft.rfft2(noise)
        fy = torch.fft.fftfreq(h_size, d=self.cfg.pixel_size_mm, device=self.device)[:, None]
        fx = torch.fft.rfftfreq(h_size, d=self.cfg.pixel_size_mm, device=self.device)[None, :]
        fr = torch.sqrt(fx * fx + fy * fy).clamp_min(1e-3)
        band = torch.exp(-0.5 * (torch.log2(fr / 1.0) / 0.6) ** 2)
        return torch.fft.irfft2(spec_ * band[None], s=(h_size, h_size))

    # ------------------------------------------------------------------------------------------------------------------
    # dispositifs (P8) : M lumieres, V vues variables
    # ------------------------------------------------------------------------------------------------------------------

    def _draw_devices(self, m: int, k: int, spec: dict, c: dict) -> dict[str, torch.Tensor]:
        cfg = self.cfg
        dev = self.device
        mmax, vmax = cfg.max_leds, cfg.max_views
        lo, hi = spec["m_range"] or (cfg.min_leds, cfg.max_leds)
        lo, hi = max(1, min(lo, mmax)), max(1, min(hi, mmax))
        n_leds = torch.floor(torch.exp(self._u(m, lo=math.log(lo), hi=math.log(hi + 1)))).long().clamp(lo, hi)

        arch = c["arch"]
        single = (self._u(m) < cfg.single_view_prob) | (arch == ARCH_BLIND)
        if spec["force_single"]:
            single = torch.ones_like(single)
        elif spec["v_range"] is not None and spec["v_range"][0] >= 2:
            single = torch.zeros_like(single)
        vlo, vhi = spec["v_range"] or (max(2, cfg.min_views), cfg.max_views)
        vlo, vhi = max(1, vlo), max(1, min(vhi, vmax))
        multi = self._i((m,), vlo, vhi + 1) if vhi >= vlo else torch.ones(m, dtype=torch.int64, device=dev)
        n_views = torch.where(single, torch.ones_like(multi), multi)
        if vmax == 1:
            n_views = torch.ones_like(n_views)

        # vues
        theta_v = self._u(m, vmax, lo=0.0, hi=65.0 * _DEG)
        if spec["blind"]:
            theta_v = self._u(m, vmax, lo=25.0 * _DEG, hi=46.0 * _DEG)
        blind_c = (arch == ARCH_BLIND)[:, None]
        theta_v = torch.where(blind_c, self._u(m, vmax, lo=25.0 * _DEG, hi=46.0 * _DEG), theta_v)
        phi_v = self._u(m, vmax, lo=0.0, hi=_TWO_PI)
        vdir = torch.stack([torch.sin(theta_v) * torch.cos(phi_v), torch.sin(theta_v) * torch.sin(phi_v), torch.cos(theta_v)], dim=-1)
        d_cam = self._u(m, lo=600.0, hi=900.0)
        cam_pos = vdir * d_cam[:, None, None]

        # types de dispositifs
        probs = torch.tensor([0.30, 0.20, 0.10, 0.10, 0.10, 0.10, 0.10], device=dev)
        r = self._u(m)
        dtype = torch.searchsorted(torch.cumsum(probs, 0), r).clamp(0, 6)
        if spec["dev_type"] is not None:
            dtype = torch.full_like(dtype, spec["dev_type"])
        dtype = torch.where(blind_c.squeeze(1), torch.zeros_like(dtype), dtype)

        idx = torch.arange(mmax, device=dev)[None, :]
        mf = n_leds.float()[:, None]
        ones_v = torch.ones(m, vmax, mmax, device=dev)

        # 0 : dome fixe a la camera (anneaux a 18, 32 et 44 degres de l'axe de visee)
        ring = idx % 3
        ring_ang = torch.tensor([18.0, 32.0, 44.0], device=dev)[ring] * _DEG
        ring_ang = ring_ang * self._u(m, 3, lo=0.85, hi=1.15).gather(1, ring.expand(m, mmax))
        ncol = torch.ceil(mf / 3.0)
        psi0 = _TWO_PI * (idx // 3).float() / ncol + self._u(m, 3, lo=0.0, hi=_TWO_PI).gather(1, ring.expand(m, mmax))
        dcx, dcy, dcz = torch.sin(ring_ang) * torch.cos(psi0), torch.sin(ring_ang) * torch.sin(psi0), torch.cos(ring_ang)
        refz = torch.tensor([0.0, 0.0, 1.0], device=dev)
        refx = torch.tensor([1.0, 0.0, 0.0], device=dev)
        refv = torch.where((vdir[..., 2].abs() > 0.99)[..., None], refx, refz)
        xc = _unit(torch.cross(refv.expand_as(vdir), vdir, dim=-1), -1)
        yc = torch.cross(vdir, xc, dim=-1)
        dir0 = (dcx[:, None, :, None] * xc[:, :, None, :] + dcy[:, None, :, None] * yc[:, :, None, :]
                + dcz[:, None, :, None] * vdir[:, :, None, :])
        pos0 = dir0 * self._u(m, lo=650.0, hi=850.0)[:, None, None, None]

        def sphere_dirs(theta: torch.Tensor, phi: torch.Tensor) -> torch.Tensor:
            return torch.stack([torch.sin(theta) * torch.cos(phi), torch.sin(theta) * torch.sin(phi), torch.cos(theta)], dim=-1)

        def fibonacci(theta_max: torch.Tensor) -> torch.Tensor:
            cos_t = 1.0 - (idx.float() + 0.5) / mf * (1.0 - torch.cos(theta_max))[:, None]
            phi = idx.float() * 2.39996323 + self._u(m, 1, lo=0.0, hi=_TWO_PI)
            return sphere_dirs(torch.acos(cos_t.clamp(-1, 1)), phi)

        def lift(d: torch.Tensor, radius: torch.Tensor) -> torch.Tensor:
            return (d * radius[:, None, None]).unsqueeze(1).expand(m, vmax, mmax, 3)

        pos1 = lift(fibonacci(self._u(m, lo=60.0 * _DEG, hi=85.0 * _DEG)), self._u(m, lo=500.0, hi=900.0))
        n_rings = self._i((m,), 1, 5)
        rr = idx % n_rings[:, None]
        th_ring = self._u(m, 4, lo=10.0 * _DEG, hi=75.0 * _DEG).gather(1, rr)
        ncol2 = torch.ceil(mf / n_rings.float()[:, None])
        phi2 = _TWO_PI * (idx // n_rings[:, None]).float() / ncol2 + self._u(m, 1, lo=0.0, hi=_TWO_PI)
        pos2 = lift(sphere_dirs(th_ring, phi2), self._u(m, lo=450.0, hi=800.0))
        half_len = self._u(m, lo=150.0, hi=450.0)[:, None]
        s_bar = (idx.float() / (mf - 1.0).clamp_min(1.0) - 0.5) * 2.0 * half_len
        psi_b = self._u(m, 1, lo=0.0, hi=_TWO_PI)
        lat = self._u(m, 1, lo=-100.0, hi=100.0)
        pos3 = torch.stack([s_bar * torch.cos(psi_b) - lat * torch.sin(psi_b), s_bar * torch.sin(psi_b) + lat * torch.cos(psi_b),
                            self._u(m, 1, lo=150.0, hi=500.0).expand(m, mmax)], dim=-1).unsqueeze(1).expand(m, vmax, mmax, 3)
        cos_r = 1.0 - self._u(m, mmax) * (1.0 - math.cos(75.0 * _DEG))
        pos4 = lift(sphere_dirs(torch.acos(cos_r), self._u(m, mmax, lo=0.0, hi=_TWO_PI)), self._u(m, lo=400.0, hi=900.0))
        pos5 = lift(fibonacci(torch.full((m,), 70.0 * _DEG, device=dev)), self._u(m, lo=100.0, hi=250.0))
        pos6 = lift(fibonacci(torch.full((m,), 75.0 * _DEG, device=dev)), self._u(m, lo=3000.0, hi=6000.0))
        pos = pos6
        for t, p in ((5, pos5), (4, pos4), (3, pos3), (2, pos2), (1, pos1), (0, pos0)):
            pos = torch.where((dtype == t)[:, None, None, None], p, pos)

        pos_n = pos.norm(dim=-1).clamp_min(1e-6)
        light_ok = (pos[..., 2] / pos_n) > 0.05

        # attributs des LED
        mu = torch.where(self._u(m, mmax) < 0.6, self._u(m, mmax, lo=0.5, hi=4.0), torch.zeros(m, mmax, device=dev))
        i0 = torch.exp(0.1 * self._n(m, mmax))
        uncal = self._u(m) < cfg.uncalibrated_prob
        std = torch.where(uncal, torch.full((m,), cfg.gain_std_uncal, device=dev), torch.full((m,), cfg.gain_std_resid, device=dev))
        gains = torch.exp(std[:, None] * self._n(m, mmax))
        valid_led = idx < n_leds[:, None]
        if spec["gains"]:
            raw = self._u(m, mmax, lo=0.83, hi=1.18).log()
            mean_log = (raw * valid_led).sum(1, keepdim=True) / valid_led.sum(1, keepdim=True)
            gains = torch.exp(raw - mean_log)
        axis = _unit(-pos / pos_n[..., None] + 0.03 * self._n(m, vmax, mmax, 3), -1)

        # selection des K observations (v, m)
        vv = torch.arange(vmax, device=dev)[None, :, None]
        ok = (vv < n_views[:, None, None]) & valid_led[:, None, :] & light_ok
        score = torch.where(ok, torch.rand((m, vmax, mmax), generator=self._g, device=dev), torch.full((m, vmax, mmax), 2.0, device=dev))
        kk = min(k, vmax * mmax)
        top = torch.topk(score.reshape(m, -1), kk, dim=1, largest=False)
        sel_v = top.indices // mmax
        sel_m = top.indices % mmax
        obs_valid = top.values < 1.5
        if kk < k:
            pad = k - kk
            sel_v = F.pad(sel_v, (0, pad))
            sel_m = F.pad(sel_m, (0, pad))
            obs_valid = F.pad(obs_valid, (0, pad), value=False)
        bi = torch.arange(m, device=dev)[:, None]
        return {
            "n_leds": n_leds, "n_views": n_views, "dtype": dtype, "sel_v": sel_v, "sel_m": sel_m, "obs_valid": obs_valid,
            "pos_sel": pos[bi, sel_v, sel_m], "axis_sel": axis[bi, sel_v, sel_m], "mu_sel": mu[bi, sel_m],
            "i0_sel": i0[bi, sel_m], "gain_sel": gains[bi, sel_m], "cam_sel": cam_pos[bi, sel_v],
            "gains_all": gains, "theta_v": theta_v,
        }

    # ------------------------------------------------------------------------------------------------------------------
    # ombres portees, cavite, PSF
    # ------------------------------------------------------------------------------------------------------------------

    def _norm_grid(self) -> torch.Tensor:
        h = self.cfg.chart_size
        ax = torch.linspace(-1.0, 1.0, h, device=self.device)
        yy, xx = torch.meshgrid(ax, ax, indexing="ij")
        return torch.stack([xx, yy], dim=-1)

    def _cast_shadows(self, height: torch.Tensor, l_c: torch.Tensor) -> torch.Tensor:
        """Ombre portee douce `[m, K, H, W]` par marche de rayon (`shadow_steps` pas), direction au centre de charte."""
        m, k = l_c.shape[:2]
        hs = self.cfg.chart_size
        ps = self.cfg.pixel_size_mm
        steps = self.cfg.shadow_steps
        if float(height.abs().max()) < 1e-9:
            return torch.ones(m, k, hs, hs, device=self.device)
        h4 = height.unsqueeze(1)
        lxy = l_c[..., :2]
        nxy = lxy.norm(dim=-1).clamp_min(1e-4)
        sdir = lxy / nxy.unsqueeze(-1)
        tan_e = (l_c[..., 2] / nxy).clamp(0.0, 50.0)
        t = 0.12 * torch.pow(torch.tensor(24.0, device=self.device), torch.arange(1, steps + 1, device=self.device) / steps)
        base = self._norm_grid()
        res = []
        kc = 8
        for k0 in range(0, k, kc):
            k1 = min(k, k0 + kc)
            sd = sdir[:, k0:k1]
            off = sd[:, :, None, :] * t[None, None, :, None] / ps * (2.0 / (hs - 1))
            grid = base[None, None, None] + off[:, :, :, None, None, :]
            grid = grid.reshape(m, (k1 - k0) * steps * hs, hs, 2)
            hsamp = F.grid_sample(h4, grid, mode="bilinear", padding_mode="border", align_corners=True)
            hsamp = hsamp.reshape(m, k1 - k0, steps, hs, hs)
            ray = h4[:, None] + t[None, None, :, None, None] * tan_e[:, k0:k1, None, None, None]
            occ = ((hsamp - ray) / 0.02).clamp(0.0, 1.0)
            res.append(1.0 - occ.max(dim=2).values)
        return torch.cat(res, dim=1)

    def _cavity(self, height: torch.Tensor) -> torch.Tensor:
        """Occlusion de cavite `Omega_cav [m, 1, H, W]` : 8 azimuts x 2 pas (`parallax_steps` = 16)."""
        m = height.shape[0]
        hs = self.cfg.chart_size
        ps = self.cfg.pixel_size_mm
        n_az = max(1, self.cfg.parallax_steps // 2)
        if float(height.abs().max()) < 1e-9:
            return torch.zeros(m, 1, hs, hs, device=self.device)
        dists = torch.tensor([0.4, 1.0], device=self.device)
        ang = torch.arange(n_az, device=self.device) * (_TWO_PI / n_az)
        off = torch.stack([torch.cos(ang)[:, None] * dists[None] , torch.sin(ang)[:, None] * dists[None]], dim=-1) / ps * (2.0 / (hs - 1))
        base = self._norm_grid()
        grid = base[None, None] + off[:, :, None, None, :]
        grid = grid.reshape(1, n_az * 2 * hs, hs, 2).expand(m, -1, -1, -1)
        h4 = height.unsqueeze(1)
        hsamp = F.grid_sample(h4, grid, mode="bilinear", padding_mode="border", align_corners=True).reshape(m, n_az, 2, hs, hs)
        tan_a = ((hsamp - h4[:, None]) / dists[None, None, :, None, None]).clamp_min(0.0).max(dim=2).values
        omega = (tan_a * tan_a / (1.0 + tan_a * tan_a)).mean(dim=1, keepdim=True)
        return (CAVITY_GAIN * omega).clamp(0.0, 0.85)

    def _psf_kernels(self, m: int) -> torch.Tensor:
        fwhm = self._u(m, lo=0.8, hi=2.0)[:, None, None]
        radius = 4
        ax = torch.arange(-radius, radius + 1, device=self.device, dtype=torch.float32)
        yy, xx = torch.meshgrid(ax, ax, indexing="ij")
        r = torch.sqrt(xx * xx + yy * yy)[None]
        sigma = fwhm / 2.355
        gauss = torch.exp(-0.5 * (r / sigma) ** 2)
        x = (3.232 / fwhm * r).clamp_min(1e-4)
        airy = (2.0 * torch.special.bessel_j1(x) / x) ** 2
        use_airy = (self._u(m) < 0.5)[:, None, None]
        ker = torch.where(use_airy, airy, gauss)
        return (ker / ker.sum(dim=(-2, -1), keepdim=True)).unsqueeze(1)

    @staticmethod
    def _apply_psf(x: torch.Tensor, ker: torch.Tensor) -> torch.Tensor:
        m, k, ch, h, w = x.shape
        radius = ker.shape[-1] // 2
        xp = F.pad(x.reshape(m, k * ch, h, w), (radius,) * 4, mode="replicate")
        weight = ker.repeat_interleave(k * ch, dim=0)
        out = F.conv2d(xp.reshape(1, m * k * ch, h + 2 * radius, w + 2 * radius), weight, groups=m * k * ch)
        return out.reshape(m, k, ch, h, w)

    # ------------------------------------------------------------------------------------------------------------------
    # rendu d'un paquet de chartes
    # ------------------------------------------------------------------------------------------------------------------

    def _make_chunk(self, m: int, k: int, spec: dict, arch: torch.Tensor, col: torch.Tensor, mat: torch.Tensor) -> dict[str, torch.Tensor]:
        cfg = self.cfg
        dev = self.device
        hs = cfg.chart_size
        xx, yy = self._grid()

        c = self._draw_chart(m, spec, arch, col, mat)
        height, gx, gy = self._heights(c, xx, yy)
        h_mac = torch.zeros_like(height)
        gx_mac = torch.zeros_like(gx)
        gy_mac = torch.zeros_like(gy)
        if spec["gains"]:
            # Coupon-objet macroscopiquement bombe (+/- 40 deg de normale, height micro = 0)
            curv = 0.10
            height = torch.zeros_like(height)
            gx = (-curv * xx)[None].expand(m, hs, hs)
            gy = (-curv * yy)[None].expand(m, hs, hs)
        elif spec["name"] == "mixed":
            # Courbure 3D lisse sur 60 % des chartes (spheres, bosses, bols, chaussures) pour eviter de
            # confondre un balayage de reflet sur surface courbe avec une frontiere de materiau
            curved = (self._u(m) < 0.60).float()[:, None, None]
            cxx = self._u(m, lo=-0.055, hi=0.055)[:, None, None] * curved
            cxy = self._u(m, lo=-0.035, hi=0.035)[:, None, None] * curved
            cyy = self._u(m, lo=-0.055, hi=0.055)[:, None, None] * curved
            tx = self._u(m, lo=-0.30, hi=0.30)[:, None, None] * curved
            ty = self._u(m, lo=-0.30, hi=0.30)[:, None, None] * curved
            h_mac = 0.5 * (cxx * xx * xx + 2.0 * cxy * xx * yy + cyy * yy * yy) + tx * xx + ty * yy
            gx_mac = (cxx * xx + cxy * yy + tx).clamp(-0.85, 0.85)
            gy_mac = (cxy * xx + cyy * yy + ty).clamp(-0.85, 0.85)

        n_mic = F.normalize(torch.stack([-(gx + gx_mac), -(gy + gy_mac), torch.ones_like(gx)], dim=1), dim=1)

        # normale de maillage (s08) : courbure macroscopique + champ lisse d'erreur de normale
        tilt = F.interpolate(torch.tanh(self._n(m, 2, 4, 4)), size=(hs, hs), mode="bilinear", align_corners=True)
        tilt = tilt * torch.tan(c["s08_deg"] * _DEG)[:, None, None, None]
        if spec["gains"]:
            n_mesh = n_mic.clone()
        else:
            n_mesh = F.normalize(
                torch.stack([-(tilt[:, 0] + gx_mac), -(tilt[:, 1] + gy_mac), torch.ones_like(tilt[:, 0])], dim=1),
                dim=1,
            )

        fields = self._fields(c, xx, yy)
        dv = self._draw_devices(m, k, spec, c)
        if spec["pair"] is not None:
            for key, val in dv.items():
                if isinstance(val, torch.Tensor) and val.shape[0] == m:
                    val[1::2] = val[0::2][: val[1::2].shape[0]]

        # geometrie par pixel (inclut la courbure macroscopique 3D)
        pix = torch.stack([xx.expand(m, hs, hs), yy.expand(m, hs, hs), height + h_mac], dim=1)
        vec_l = dv["pos_sel"][..., None, None] - pix[:, None]
        d_l = vec_l.norm(dim=2).clamp_min(1e-6)
        l = vec_l / d_l.unsqueeze(2)
        vec_v = dv["cam_sel"][..., None, None] - pix[:, None]
        v = vec_v / vec_v.norm(dim=2, keepdim=True).clamp_min(1e-6)

        cos_a = (dv["axis_sel"][..., None, None] * (-l)).sum(dim=2).clamp_min(0.0)
        e_raw = dv["i0_sel"][..., None, None] * cos_a.pow(dv["mu_sel"][..., None, None]) / (d_l * 1e-3) ** 2
        ov = dv["obs_valid"]
        ovf = ov[..., None, None].float()
        e_mean = (e_raw * ovf).sum(dim=(1, 2, 3)) / (ovf.sum(dim=(1, 2, 3)) * hs * hs).clamp_min(1.0)
        e_scale = c["exposure"] / e_mean.clamp_min(1e-12)
        e_irr = e_raw * e_scale[:, None, None, None] * ovf
        e_gain = e_irr * dv["gain_sel"][..., None, None]

        l_c = F.normalize(dv["pos_sel"], dim=-1)
        sh = self._cast_shadows(height, l_c)
        omega = self._cavity(height)

        n_b = n_mic.unsqueeze(1)
        nl = (n_b * l).sum(dim=2)
        lit = (l[:, :, 2] > 0.03) & (nl > 1e-3)
        vis = lit.float() * sh * ovf
        rough = fields["rough"]
        sheen = fields["sheen"]
        f0 = fields["f0"].unsqueeze(1)
        sigma = c["sigma"][:, None, None, None]
        diff_w, spec_t = _brdf_parts(l, v, n_b, rough, f0, sigma, sheen, vdim=2)
        vis = vis * (1.0 - CAVITY_DIRECT * omega)
        ed = diff_w * e_gain * nl.clamp_min(0.0) * vis
        spec_rad = spec_t * (e_gain * vis).unsqueeze(2)

        if self.merl is not None and self.merl.available and bool((c["merl_id"] >= 0).any()):
            mid = c["merl_id"][:, None, None, None].expand(m, k, hs, hs)
            fm = self.merl.eval_brdf(mid, l.permute(0, 1, 3, 4, 2), v.permute(0, 1, 3, 4, 2), n_b.permute(0, 1, 3, 4, 2).expand(m, k, hs, hs, 3))
            merl_rad = (math.pi * fm).permute(0, 1, 4, 2, 3) * (e_gain * nl.clamp_min(0.0) * vis).unsqueeze(2)
        else:
            merl_rad = None

        # bol (rebonds D->D et D->S), spectre a la direction de miroir au centre
        wall = F.normalize(torch.stack([self._u(m, lo=-0.8, hi=0.8), self._u(m, lo=-0.8, hi=0.8), torch.full((m,), 0.6, device=dev)], dim=-1), dim=-1)
        v_c = F.normalize(dv["cam_sel"], dim=-1)
        z_axis = torch.tensor([0.0, 0.0, 1.0], device=dev).expand(m, k, 3)
        _, spec_wall = _brdf_parts(wall[:, None, :].expand(m, k, 3), v_c, z_axis,
                                   c["rough_a"][:, None], c["f0_a"][:, None, :], c["sigma"][:, None], c["sheen_a"][:, None], vdim=-1)
        bowl_mask = c["bowl"][:, None, None, None, None].float()

        def compose(rho_field: torch.Tensor) -> torch.Tensor:
            rho = rho_field[:, None]
            mean_ed = ed.mean(dim=(-2, -1))[:, :, None, None, None]
            rho_bar = rho_field.mean(dim=(-2, -1))[:, None, :, None, None]
            om = omega[:, None]
            om_bar = omega.mean(dim=(-2, -1))[:, None, :, None, None]
            multi = rho * om * (rho_bar * mean_ed) / (1.0 - rho_bar * om_bar + 1e-3)
            bowl_dd = rho * c["k_dd"][:, None, None, None, None] * rho_bar * mean_ed
            bowl_ds = (c["k_ds"][:, None, None, None, None] * rho_bar * mean_ed * spec_wall[..., None, None])
            out = rho * ed.unsqueeze(2) + multi + spec_rad + bowl_mask * (bowl_dd + bowl_ds)
            if merl_rad is not None:
                use = (c["merl_id"] >= 0)[:, None, None, None, None]
                out = torch.where(use, merl_rad, out)
            return out

        rad = compose(fields["rho"])
        rad2 = compose(fields["rho2"]) if cfg.make_recolor else rad
        if spec["psf"]:
            ker = self._psf_kernels(m)
            rad = self._apply_psf(rad, ker)
            if cfg.make_recolor:
                rad2 = self._apply_psf(rad2, ker)
            else:
                rad2 = rad
        rad = _soft_clip(rad) * ovf.unsqueeze(2)
        rad2 = _soft_clip(rad2) * ovf.unsqueeze(2)

        valid_px = (lit & (sh > 0.5) & (nl > 0.02)) & ov[..., None, None]

        probes = self._probes(c, spec, m)
        d2_1 = self._oracle_d2(c, probes, fields, n_mic, l, v, e_gain, vis, ov, hs)

        geom_film = compute_geom_film(l, v, n_mesh, e_irr, (dv["n_views"] == 1).float(), torch.ones(m, device=dev), ov)

        site_ids = (fields["sm"] > 0.5).long()
        out = {
            "radiance": rad, "radiance_recol": rad2, "irradiance": e_irr, "light_dirs": l, "view_dirs": v,
            "normals_mesh": n_mesh, "valid_mask": valid_px,
            "led_ids": torch.where(ov, dv["sel_m"], torch.full_like(dv["sel_m"], -1)),
            "view_ids": torch.where(ov, dv["sel_v"], torch.full_like(dv["sel_v"], -1)),
            "geom_film": geom_film, "edge_coords": probes["coords"], "edge_s": probes["s"], "edge_w": probes["w"],
            "d2_1": d2_1, "site_material_ids": site_ids, "group_ids": c["arch"].long(),
            "recolor_pos": c["recolor_pos"], "exposure": c["exposure"], "n_leds": dv["n_leds"], "n_views": dv["n_views"],
            "dev_type": dv["dtype"], "gains_all": dv["gains_all"], "has_col": c["has_col"], "has_mat": c["has_mat"],
            "prof": c["prof"], "conductor": c["conductor"], "height_max": height.abs().amax(dim=(-2, -1)),
            "s_e_chart": c["s_e"], "theta_v": dv["theta_v"],
        }
        return out

    # ------------------------------------------------------------------------------------------------------------------
    # aretes et oracle D^2
    # ------------------------------------------------------------------------------------------------------------------

    def _pick_first(self, ok: torch.Tensor, *values: torch.Tensor) -> list[torch.Tensor]:
        first = ok.int().argmax(dim=-1)
        return [torch.gather(v, 2, first[..., None, None].expand(*first.shape, 1, v.shape[-1])).squeeze(2) for v in values]

    def _line_probes(self, psi: torch.Tensor, cc: torch.Tensor, kk: torch.Tensor, count: int, bound: float = 7.0) -> tuple[torch.Tensor, torch.Tensor]:
        m = psi.shape[0]
        t = self._u(m, count, 8, lo=-5.5, hi=5.5)
        nvec = torch.stack([torch.cos(psi), torch.sin(psi)], dim=-1)[:, None, None]
        tvec = torch.stack([-torch.sin(psi), torch.cos(psi)], dim=-1)[:, None, None]
        pos = (cc[:, None, None] - kk[:, None, None] * t * t)[..., None] * nvec + t[..., None] * tvec
        nrm = F.normalize(nvec + (2.0 * kk[:, None, None] * t)[..., None] * tvec, dim=-1)
        ok = pos.abs().amax(dim=-1) <= bound
        pos_s, nrm_s = self._pick_first(ok, pos, nrm)
        return pos_s.clamp(-bound, bound), nrm_s

    def _circle_probes(self, c: dict, count: int) -> tuple[torch.Tensor, torch.Tensor]:
        m = c["psi_c"].shape[0]
        centre = c["c_c"][:, None] * torch.stack([torch.cos(c["psi_c"]), torch.sin(c["psi_c"])], dim=-1)
        ang = self._u(m, count, lo=0.0, hi=_TWO_PI)
        nrm = torch.stack([torch.cos(ang), torch.sin(ang)], dim=-1)
        radius = 0.3 * 1.4 * c["P_c"]
        return centre[:, None, :] + radius[:, None, None] * nrm, nrm

    def _random_probes(self, c: dict, count: int) -> tuple[torch.Tensor, torch.Tensor]:
        m = c["psi_m"].shape[0]
        pos = self._u(m, count, 8, 2, lo=-6.5, hi=6.5)
        nvec = torch.stack([torch.cos(c["psi_m"]), torch.sin(c["psi_m"])], dim=-1)
        tvec = torch.stack([-torch.sin(c["psi_m"]), torch.cos(c["psi_m"])], dim=-1)
        d = (pos * nvec[:, None, None]).sum(-1) + c["k_m"][:, None, None] * ((pos * tvec[:, None, None]).sum(-1)) ** 2
        far = (d - c["c_m"][:, None, None]).abs() >= 2.0
        ok = torch.where(((c["prof"] == 1) & c["has_mat"])[:, None, None], far, torch.ones_like(far))
        pos_s, = self._pick_first(ok, pos)
        ang = self._u(m, count, lo=0.0, hi=_TWO_PI)
        return pos_s, torch.stack([torch.cos(ang), torch.sin(ang)], dim=-1)

    def _probes(self, c: dict, spec: dict, m: int) -> dict[str, torch.Tensor]:
        e = self.cfg.edges_per_chart
        e1 = e if spec["all_primary"] else int(round(0.625 * e))
        e2 = e - e1
        has_mat, has_col = c["has_mat"] & (c["prof"] > 0), c["has_col"]
        prim_col = ~has_mat & has_col
        dots = (c["pat"] == 3) & prim_col

        def build(count: int, primary: bool) -> tuple[torch.Tensor, torch.Tensor]:
            mat_p, mat_n = self._line_probes(c["psi_m"], c["c_m"], c["k_m"], count)
            col_p, col_n = self._line_probes(c["psi_c"], c["c_c"], c["k_c"], count)
            cir_p, cir_n = self._circle_probes(c, count)
            rnd_p, rnd_n = self._random_probes(c, count)
            if primary:
                pos = torch.where(has_mat[:, None, None], mat_p, torch.where(dots[:, None, None], cir_p, torch.where(prim_col[:, None, None], col_p, rnd_p)))
                nrm = torch.where(has_mat[:, None, None], mat_n, torch.where(dots[:, None, None], cir_n, torch.where(prim_col[:, None, None], col_n, rnd_n)))
            else:
                sep = (has_col & has_mat & ~c["colocated"])[:, None, None]
                pos = torch.where(sep, col_p, rnd_p)
                nrm = torch.where(sep, col_n, rnd_n)
            return pos, nrm

        pos1, nrm1 = build(e1, True)
        if e2 > 0:
            pos2, nrm2 = build(e2, False)
            pos, nrm = torch.cat([pos1, pos2], dim=1), torch.cat([nrm1, nrm2], dim=1)
        else:
            pos, nrm = pos1, nrm1

        ps = self.cfg.pixel_size_mm
        half = (self.cfg.chart_size - 1) / 2.0
        coords = torch.stack([pos[..., 1] / ps + half, pos[..., 0] / ps + half, nrm[..., 1], nrm[..., 0]], dim=-1)

        nvec = torch.stack([torch.cos(c["psi_m"]), torch.sin(c["psi_m"])], dim=-1)[:, None]
        tvec = torch.stack([-torch.sin(c["psi_m"]), torch.cos(c["psi_m"])], dim=-1)[:, None]
        d_m = (pos * nvec).sum(-1) + c["k_m"][:, None] * ((pos * tvec).sum(-1)) ** 2
        dist = (d_m - c["c_m"][:, None]).abs()
        s_c = c["s_e"][:, None].expand(m, e)
        w_c = c["w_m"][:, None].expand(m, e)
        step_s = torch.where(dist <= 0.75, s_c, torch.where(dist >= 2.0, torch.zeros_like(s_c), torch.full_like(s_c, 0.5)))
        step_w = torch.where(dist >= 2.0, torch.full_like(w_c, 10.0), w_c)
        prof = c["prof"][:, None]
        s = torch.where(prof == 1, step_s, torch.where(prof >= 2, s_c, torch.zeros_like(s_c)))
        w = torch.where(prof == 1, step_w, torch.where(prof >= 2, w_c, torch.full_like(w_c, 10.0)))
        return {"coords": coords, "s": s, "w": w}

    def _gather_px(self, x: torch.Tensor, idx: torch.Tensor) -> torch.Tensor:
        """`x [m, *C, H, W]`, `idx [m, E]` -> `[m, E, *C]`."""
        m, e = idx.shape
        hs = x.shape[-1]
        flat = x.reshape(m, -1, hs * hs)
        ch = flat.shape[1]
        g = torch.gather(flat, 2, idx[:, None, :].expand(m, ch, e))
        return g.permute(0, 2, 1).reshape(m, e, *x.shape[1:-2])

    def _oracle_d2(self, c: dict, probes: dict, fields: dict, n_mic: torch.Tensor, l: torch.Tensor, v: torch.Tensor,
                   e_gain: torch.Tensor, vis: torch.Tensor, ov: torch.Tensor, hs: int) -> torch.Tensor:
        """`D^2_ref` a kappa = 1 de chaque arete : saut de 1 US dans le materiau A, dans le bruit, hors base diffuse."""
        m, k = ov.shape
        coords = probes["coords"]
        e = coords.shape[1]
        yi = coords[..., 0].round().long().clamp(0, hs - 1)
        xi = coords[..., 1].round().long().clamp(0, hs - 1)
        idx = yi * hs + xi
        lp = self._gather_px(l, idx)
        vp = self._gather_px(v, idx)
        np_ = self._gather_px(n_mic, idx).unsqueeze(2)
        ep = self._gather_px(e_gain, idx)
        visp = self._gather_px(vis, idx)
        rho = self._gather_px(fields["rho"], idx).unsqueeze(2)

        f0 = c["f0_a"][:, None, None, :].expand(m, e, 1, 3)
        rough = c["rough_a"][:, None, None].expand(m, e, 1)
        sigma = c["sigma"][:, None, None].expand(m, e, 1)
        sheen = c["sheen_a"][:, None, None].expand(m, e, 1)
        u = c["u_e"][:, None, :].expand(m, e, 5)
        f0_alt = (f0 + US_F0 * u[:, :, None, :3]).clamp(0.0, 1.0)
        rough_alt = (rough * torch.exp2(u[:, :, 3:4])).clamp(0.03, 0.95)
        sheen_alt = (sheen + US_SHEEN * u[:, :, 4:5]).clamp(0.0, 1.0)

        def shade(f0_: torch.Tensor, r_: torch.Tensor, sh_: torch.Tensor) -> torch.Tensor:
            dw, sp = _brdf_parts(lp, vp, np_, r_, f0_, sigma, sh_, vdim=-1)
            nl = (np_ * lp).sum(-1).clamp_min(0.0)
            return rho * (dw * ep * nl * visp).unsqueeze(-1) + sp * (ep * visp).unsqueeze(-1)

        l0 = shade(f0, rough, sheen)
        l1 = shade(f0_alt, rough_alt, sheen_alt)
        delta = l1 - l0
        valid = (ov[:, None, :] & (visp > 0.5) & ((np_ * lp).sum(-1) > 0.02)).float()
        n_valid = valid.sum(-1)
        a = torch.tensor(self.cfg.noise_a, device=self.device)
        b = torch.tensor(self.cfg.noise_b, device=self.device)
        var = a + b * l0.clamp_min(0.0)
        cols = ep.unsqueeze(-1) * lp
        d2 = torch.zeros(m, e, device=self.device)
        for ch in range(3):
            w = valid / torch.sqrt(var[..., ch])
            y = delta[..., ch] * w
            resid = _gram_schmidt_residual(y, cols * w.unsqueeze(-1))
            d2 = d2 + (resid * resid).sum(-1)
        return torch.where(n_valid >= 4, d2, torch.zeros_like(d2))

    # ------------------------------------------------------------------------------------------------------------------
    # bruit capteur, etiquettes, ChartBatch
    # ------------------------------------------------------------------------------------------------------------------

    def _finalize(self, out: dict[str, torch.Tensor], spec: dict, scenario: str) -> ChartBatch:
        cfg = self.cfg
        dev = self.device
        n = out["radiance"].shape[0]
        d2_1 = out["d2_1"]
        if spec["accept"] == "observable":
            hi = torch.clamp(d2_1.min(dim=1).values / (D2_OBS * 1.1), cfg.kappa_min, cfg.kappa_max)
            kappa = torch.exp(self._u(n, lo=0.0, hi=1.0) * torch.log(hi / cfg.kappa_min)) * cfg.kappa_min
        elif spec["accept"] == "blind":
            need = 1.1 * d2_1.max(dim=1).values / D2_U
            base = self._logu(n, lo=cfg.kappa_max / 2.0, hi=cfg.kappa_max)
            kappa = torch.maximum(base, need)
        elif not spec["noise"]:
            kappa = torch.ones(n, device=dev)
        else:
            # Maintient la plage complete [1, 16] tout en assurant une part equilibree de J/C observables a E~0.08
            high_noise = (out["group_ids"] == ARCH_BLIND) | (self._u(n) < 0.20)
            k_hi = self._logu(n, lo=cfg.kappa_min, hi=cfg.kappa_max)
            k_lo = self._logu(n, lo=cfg.kappa_min, hi=min(2.5, cfg.kappa_max))
            kappa = torch.where(high_noise, k_hi, k_lo)

        a = torch.tensor(cfg.noise_a, device=dev).reshape(1, 1, 3, 1, 1)
        b = torch.tensor(cfg.noise_b, device=dev).reshape(1, 1, 3, 1, 1)
        radiance = out["radiance"]
        radiance_recol = out["radiance_recol"]
        if spec["noise"]:
            eps = torch.randn(radiance.shape, generator=self._g, device=dev)
            kb = kappa.reshape(n, 1, 1, 1, 1)
            ovf = (out["led_ids"] >= 0).reshape(n, -1, 1, 1, 1).float()
            radiance = radiance + torch.sqrt(kb * (a + b * radiance.clamp_min(0.0))) * eps * ovf
            radiance_recol = radiance_recol + torch.sqrt(kb * (a + b * radiance_recol.clamp_min(0.0))) * eps * ovf

        geom = out["geom_film"].clone()
        geom[..., 9] = torch.log(kappa)[:, None] * (out["led_ids"] >= 0).float()

        d2 = d2_1 / kappa[:, None]
        labels = assign_labels(d2, out["edge_s"], out["edge_w"])
        hs = cfg.chart_size
        tan_u = torch.zeros(n, 3, hs, hs, device=dev)
        tan_u[:, 0] = 1.0
        tan_v = torch.zeros(n, 3, hs, hs, device=dev)
        tan_v[:, 1] = 1.0
        slope = torch.where(out["edge_s"] > 0, out["edge_s"] / out["edge_w"].clamp_min(0.05), torch.zeros_like(out["edge_s"]))

        meta: dict = {
            "scenario": scenario, "num_leds": out["n_leds"], "num_views": out["n_views"], "device_type": out["dev_type"],
            "exposure": out["exposure"], "edge_amp_us": out["edge_s"], "edge_width_mm": out["edge_w"],
            "edge_d2_kappa1": d2_1, "has_color_edge": out["has_col"], "has_material_edge": out["has_mat"],
            "profile": out["prof"], "conductor": out["conductor"], "theta_v": out["theta_v"],
            "chart_amp_us": out["s_e_chart"],
        }
        if spec["gains"]:
            meta["true_gains"] = out["gains_all"]
        return ChartBatch(
            radiance=radiance,
            irradiance=out["irradiance"],
            light_dirs=out["light_dirs"],
            view_dirs=out["view_dirs"],
            normals_mesh=out["normals_mesh"],
            valid_mask=out["valid_mask"],
            led_ids=out["led_ids"],
            view_ids=out["view_ids"],
            geom_film=geom,
            kappa=kappa.to(torch.float32),
            pixel_size_mm=cfg.pixel_size_mm,
            radiance_recol=radiance_recol if cfg.make_recolor else None,
            tangent_u=tan_u,
            tangent_v=tan_v,
            edge_coords=out["edge_coords"],
            edge_labels=labels,
            edge_d2_ref=d2,
            edge_jump_target=out["edge_s"],
            edge_slope_target=slope,
            site_material_ids=out["site_material_ids"],
            group_ids=out["group_ids"],
            is_recolor_positive=out["recolor_pos"],
            noise_a=torch.tensor(cfg.noise_a, device=dev).expand(n, 3).contiguous(),
            noise_b=torch.tensor(cfg.noise_b, device=dev).expand(n, 3).contiguous(),
            meta=meta,
        )


def _cat(parts: list[dict[str, torch.Tensor]]) -> dict[str, torch.Tensor]:
    if len(parts) == 1:
        return parts[0]
    return {key: torch.cat([p[key] for p in parts], dim=0) for key in parts[0]}


def _take(d: dict[str, torch.Tensor], idx: torch.Tensor) -> dict[str, torch.Tensor]:
    return {key: val[idx] for key, val in d.items()}

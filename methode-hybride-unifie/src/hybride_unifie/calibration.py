"""Calibration strictement hors banc pour `hybride_unifie` (`rock`, `sphere_lambertian`, `sphere_specular`).

Zero acces a `verite/` (`GARDE_VERITE` actif) et zero reglage sur les 6 scenes d'evaluation.
Calibre :
- `c_illum_rig [3]` : echelle Spectralon + teinte LED directement depuis les 2 spheres (100 % P8, P1).
- `tau_merge` : seuil de fusion du RAG angulaire calibre exclusivement depuis la pire fusion nulle
  `d_null = max(rock, sphere_lambertian, sphere_specular)` et la divergence exacte `sep_spheres`
  entre les deux spheres de calibration (`tau_merge = max(1,45 * d_null, 0,16 * sep_spheres)`).
"""

from __future__ import annotations

import math
import time
from typing import Any

import numpy as np

from hybride_unifie.diffusion import (
    ConfigDiffusion,
    distance_regions_shift,
    resoudre_diffusion_certifiee,
)
from hybride_unifie.garde import GARDE_VERITE


def calibrer_illuminant_spheres(
    cache_rock: dict[str, Any],
    cache_sphere_lamb: dict[str, Any] | None = None,
    cache_sphere_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Estime `c_illum_rig [3]` sans aucune constante MARTINE codee en dur (100 % P8, symetrique RVB)."""

    def _med_rho(cache: dict[str, Any]) -> np.ndarray:
        I = np.asarray(cache["I_cal"], dtype=np.float64)
        E = np.maximum(np.asarray(cache["E"], dtype=np.float64), 1e-6)
        nl = np.asarray(cache["nl"], dtype=np.float64)
        ct = np.asarray(cache["cos_th"], dtype=np.float64)
        ok = (
            np.asarray(cache["valid"], dtype=bool)
            & np.asarray(cache["fit_mask"], dtype=bool)
            & (np.asarray(cache["sat_frac"], dtype=np.float64) < 0.05)
            & (ct <= math.cos(math.radians(25.0)))
            & (nl > 0.25)
        )
        out = []
        for c in range(3):
            vals = I[:, :, c][ok] / np.maximum(E[ok] * nl[ok], 1e-12)
            out.append(float(np.median(vals)) if len(vals) else 0.5)
        return np.asarray(out, dtype=np.float64)

    # Sphere Lambertienne blanche (Spectralon ~0,92) : moyenne RVB pour exacte symetrie P1!
    if cache_sphere_lamb is not None:
        rho_l = _med_rho(cache_sphere_lamb)
        echelle = float(math.pi * rho_l.mean() / 0.92)
    else:
        rho_r = _med_rho(cache_rock)
        echelle = float(math.pi * rho_r.mean() / 0.30)

    teinte = np.ones(3, dtype=np.float64)
    if cache_sphere_spec is not None:
        I = np.asarray(cache_sphere_spec["I_cal"], dtype=np.float64)
        E = np.maximum(np.asarray(cache_sphere_spec["E"], dtype=np.float64), 1e-6)
        nl = np.asarray(cache_sphere_spec["nl"], dtype=np.float64)
        ct = np.asarray(cache_sphere_spec["cos_th"], dtype=np.float64)
        ok_f = (
            np.asarray(cache_sphere_spec["valid"], dtype=bool)
            & np.asarray(cache_sphere_spec["fit_mask"], dtype=bool)
            & (np.asarray(cache_sphere_spec["sat_frac"], dtype=np.float64) < 0.05)
        )
        y = np.where(ok_f[:, :, None], I / E[:, :, None], 0.0)
        off = ok_f & (ct <= math.cos(math.radians(25.0))) & (nl >= 0.22)
        has_off = off.sum(axis=1) >= 2
        den = np.maximum((off * nl * nl).sum(axis=1), 1e-6)
        rho0 = np.maximum(((off * nl)[:, :, None] * y).sum(axis=1) / den[:, None], 0.0)
        exc = y - rho0[:, None, :] * nl[:, :, None]
        # Ne garder que les surfels ayant un vrai hors-reflet `has_off` (evite tout biais au pole avant en V=1!)
        sp = ok_f & (ct >= math.cos(math.radians(12.0))) & has_off[:, None]
        lum = np.where(sp, exc.mean(axis=-1), -1e9)
        if int((lum > 0.15).sum()) >= 20:
            q75 = float(np.quantile(lum[lum > 0.15], 0.75))
            cols = np.maximum(exc[lum >= q75], 1e-5)
            cn = cols / np.maximum(cols.max(axis=-1, keepdims=True), 1e-5)
            t_med = np.median(cn, axis=0)
            t_cand = t_med / max(float(t_med.mean()), 1e-6)
            if float(t_cand.min()) >= 0.60 and float(t_cand.max()) <= 1.50:
                teinte = t_cand

    c_illum = teinte * echelle
    return {
        "c_illum_rig": [float(x) for x in c_illum.tolist()],
        "echelle_scal": float(echelle),
        "teinte_led": [float(x) for x in teinte.tolist()],
    }


def calibrer_hors_banc(
    cache_rock: dict[str, Any],
    cache_sphere_lamb: dict[str, Any] | None = None,
    cache_sphere_spec: dict[str, Any] | None = None,
    cfg_base: ConfigDiffusion | None = None,
) -> dict[str, Any]:
    """Calibre `(c_illum_rig, tau_merge)` STRICTEMENT sur `{rock, sphere_lambertian, sphere_specular}`."""
    t0 = time.perf_counter()
    cfg0 = cfg_base or ConfigDiffusion()
    edges = np.asarray(cfg0.edges_deg, dtype=np.float64)
    centers_deg = 0.5 * (edges[:-1] + edges[1:])
    bin_w = np.asarray(cfg0.bin_weights, dtype=np.float64)

    with GARDE_VERITE:
        cal_lum = calibrer_illuminant_spheres(cache_rock, cache_sphere_lamb, cache_sphere_spec)
        c_rig = np.asarray(cal_lum["c_illum_rig"], dtype=np.float32)

        controles: list[tuple[str, dict[str, Any]]] = [("rock", cache_rock)]
        if cache_sphere_lamb is not None:
            controles.append(("sphere_lambertian", cache_sphere_lamb))
        if cache_sphere_spec is not None:
            controles.append(("sphere_specular", cache_sphere_spec))

        # 1. Sonder la pire distance de fusion nulle `d_null` sur chaque objet de controle homogene
        rapport_nuls: dict[str, Any] = {}
        stats_sp: dict[str, dict[str, Any]] = {}
        d_nuls: list[float] = []
        for nom, c_data in controles:
            sonde = resoudre_diffusion_certifiee(c_data, cfg=cfg0, c_illum_prior=c_rig, mode_sonde_nul=True)
            dm = float(sonde["max_merge_nul"])
            d_nuls.append(dm)
            rapport_nuls[nom] = {
                "max_merge_nul": dm,
                "n_obs": int(sonde["stats_globales"]["n"]),
                "duree_s": float(sonde["duree_s"]),
            }
            if nom in ("sphere_lambertian", "sphere_specular"):
                stats_sp[nom] = sonde["stats_globales"]

        d_null = float(max(d_nuls)) if d_nuls else 0.30

        # 2. Divergence exacte du solveur entre les 2 spheres de calibration (`distance_regions_shift`)
        sep_sp = 0.0
        if "sphere_lambertian" in stats_sp and "sphere_specular" in stats_sp:
            sl = stats_sp["sphere_lambertian"]
            ss = stats_sp["sphere_specular"]
            sep_sp, _, _ = distance_regions_shift(
                sl["s1"], sl["s2"], sl["cnt"], sl["cs1"], sl["cs2"], float(sl["ccnt"]),
                ss["s1"], ss["s2"], ss["cnt"], ss["cs1"], ss["cs2"], float(ss["ccnt"]),
                int(sl["n"]), int(ss["n"]), cfg0.min_core_abs, cfg0, bin_w, centers_deg,
            )

        tau_merge = float(max(1.45 * d_null, 0.16 * sep_sp, 0.25))

        # 3. Verification finale K = 1 sur les 3 objets nuls au seuil `tau_merge`
        cfg_final = ConfigDiffusion(**{**cfg0.__dict__, "tau_merge": tau_merge})
        verif_k1: dict[str, Any] = {}
        for nom, c_data in controles:
            rv = resoudre_diffusion_certifiee(c_data, cfg=cfg_final, c_illum_prior=c_rig)
            verif_k1[nom] = {"k_pred": int(rv["k_pred"]), "duree_s": float(rv["diagnostics"]["duree_s"])}

        spheres_sep = None
        if "sphere_lambertian" in stats_sp and "sphere_specular" in stats_sp:
            spheres_sep = {
                "sep_spheres": float(sep_sp),
                "tau_merge": float(tau_merge),
                "ratio_sep_tau": float(sep_sp / max(tau_merge, 1e-6)),
                "separees": bool(sep_sp > 1.5 * tau_merge),
            }
        verite_count = GARDE_VERITE.verite_open_count

    return {
        "c_illum_rig": cal_lum["c_illum_rig"],
        "echelle_scal": cal_lum["echelle_scal"],
        "teinte_led": cal_lum["teinte_led"],
        "d_null_max": d_null,
        "tau_merge": tau_merge,
        "rapport_nuls": rapport_nuls,
        "verif_k1": verif_k1,
        "spheres_separees": spheres_sep,
        "verite_open_count": int(verite_count),
        "duree_s": float(time.perf_counter() - t0),
    }


def seuil_ajout(calibration: dict[str, Any]) -> float:
    """Mi-chemin entre le seuil d'identité et la distance entre les deux sphères, sans autre scène."""
    sep = (calibration.get("spheres_separees") or {}).get("sep_spheres")
    if sep is None or sep <= calibration["tau_merge"]:
        return 0.0
    return 0.5 * (float(calibration["tau_merge"]) + float(sep))

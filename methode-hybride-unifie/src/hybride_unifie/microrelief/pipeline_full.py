# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Pipeline multi-materiaux complet Phase 3 (E003) et interface d'export micro-relief reutilisable.

Enchaine sous `AUDIT_GUARD` (`verite_open_count == 0` sur calibration et inference) :
1. Calibration dynamique P8 sur les spheres MARTINE (`lambertian` et `specular` : `scale_rgb`, `led_color`).
2. Calibration stricte des seuils RAG multi-materiaux sur temoins homogenes UNIQUEMENT (`rock`, spheres, temoins nuls).
3. Evaluation complete (exacte via `donnees.evaluation`, `gt_annote = (gt > 0) & (gt < 255)`, sans `purete`, 100 % Q16) :
   - 6 scenes multi-materiaux d8 a `V = 8` et `V = 1` : `s01_sphere_coupee`, `s02c_bande`, `s03_croisement`,
     `s06a_reflets`, `s07_bol`, `moka_pot`.
   - Homogenes (`K = 1`) : `rock`, `sphere_lambertian`, `sphere_specular`, `s04_facettes`, `s06b_rugosite_variable`.
   - Recoloration diffuse authentique sur `s03_croisement` (`|Delta ARI| <= 0,02`, `K = 3/3`).
   - `sneakers` d4 a `V = 8` et `V = 1` (hors label `255`), fusionnant photometrie 2 plis + `SpecFreeDINOv2DoRA` (+ WPHC).
"""

from __future__ import annotations

import argparse
import gc
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix

from hybride_unifie.microrelief.clustering import (
    apply_null_subspace_whitener,
    fit_null_subspace_whitener,
    l2_normalize_rows,
    measure_null_macro_separation,
)
from hybride_unifie.microrelief.eval_metrics import load_ground_truth_pose, score_segmentation
from hybride_unifie.microrelief.guard import AUDIT_GUARD, assert_scene_allowed
from hybride_unifie.microrelief.photometry import (
    PhotometricRegions,
    build_photometric_regions_from_obs,
    calibrate_device_scale_from_spheres,
    extract_scene_photometric_regions,
)
from hybride_unifie.microrelief.rag_multimaterial import (
    MultiMaterialCalibConfig,
    calibrate_multimaterial_from_nulls,
    segment_multimaterial_rag,
)

SCENES_D8_MULTI: tuple[tuple[str, str], ...] = (
    ("synthetic-cluster", "s01_sphere_coupee"),
    ("synthetic-cluster", "s02c_bande"),
    ("synthetic-cluster", "s03_croisement"),
    ("synthetic-cluster", "s06a_reflets"),
    ("synthetic-cluster", "s07_bol"),
    ("martine", "moka_pot"),
)

SCENES_D8_HOMOG: tuple[tuple[str, str], ...] = (
    ("martine", "rock"),
    ("synthetic-cluster", "s04_facettes"),
    ("synthetic-cluster", "s06b_rugosite_variable"),
)


def export_microrelief_region_features(
    pack_npz: Path,
    dora_npz: Path | None,
    *,
    wphc_npz: Path | None = None,
    wphc_cal_stats: tuple[np.ndarray, np.ndarray] | None = None,
    zs_dino_npz: Path | None = None,
    zs_whitener: tuple[np.ndarray, np.ndarray] | None = None,
    zs_weight: float = 0.0,
    zs_kind: str = "multi",
    v_tag: str = "v8",
    reg_mode: str = "geomicro",
    wphc_weight: float = 0.0,
) -> dict[str, Any]:
    """Interface publique reutilisable pour exporter les descripteurs micro-relief aveugles a la couleur [R, D].

    Combine `SpecFreeDINOv2DoRA` avec (optionnellement) DINOv2 multi-echelles blanchi sur sous-espace nul
    (estime strictement sur temoins synthetiques externes, zero fuite) et/ou WPHC.
    Permet a une autre methode (ex. `hybride-unifie`, `phys-dense`, `neural-regions`) de consommer directement
    la carte `reg_map [Hb, Wb]` + les descripteurs L2-normalises `[R, D]` sans re-executer le modele GPU.
    """
    with np.load(pack_npz) as pk:
        parts = []
        if dora_npz is not None:
            with np.load(dora_npz) as fd:
                key_d = f"{v_tag}_{reg_mode}_dora_dino"
                if key_d not in fd:
                    key_d = f"v1_{reg_mode}_dora_dino"
                parts.append(l2_normalize_rows(fd[key_d].astype(np.float64)))
        elif zs_dino_npz is None or zs_weight <= 0:
            raise ValueError("L'ablation sans DoRA requiert DINOv2")
        if zs_dino_npz is not None and zs_weight > 0.0:
            with np.load(zs_dino_npz) as fz:
                key_z = f"{v_tag}_{reg_mode}_{zs_kind}"
                if key_z not in fz:
                    key_z = f"v1_{reg_mode}_{zs_kind}"
                f_z = l2_normalize_rows(fz[key_z].astype(np.float64))
            if zs_whitener is not None:
                f_z = apply_null_subspace_whitener(f_z, zs_whitener[0], zs_whitener[1])
            parts.append(float(zs_weight) * f_z)
        if wphc_npz is not None and wphc_weight > 0.0:
            with np.load(wphc_npz) as fw:
                key_w = f"{v_tag}_{reg_mode}_wphc"
                if key_w not in fw:
                    key_w = f"v1_{reg_mode}_wphc"
                fw_arr = fw[key_w].astype(np.float64)
                if wphc_cal_stats is not None:
                    mu, sd = wphc_cal_stats
                    z = (fw_arr - mu) / sd
                    f_w = l2_normalize_rows(np.hstack([z, np.full((len(z), 1), 3.0)]))
                else:
                    f_w = l2_normalize_rows(fw_arr)
                parts.append(float(wphc_weight) * f_w)
        feat = l2_normalize_rows(np.hstack(parts)).astype(np.float32)
        return {
            "features": feat,
            "reg_map": pk[f"reg_{reg_mode}_map"].astype(np.int32),
            "bbox": tuple(int(v) for v in pk["bbox_0"]),
            "shape_full": tuple(int(v) for v in pk["shape_full"]),
            "areas": pk[f"reg_{reg_mode}_areas"].astype(np.float64),
            "edges": pk[f"reg_{reg_mode}_edges"].astype(np.int32),
            "edge_lengths": pk[f"reg_{reg_mode}_edge_len"].astype(np.float64),
        }


def attach_micro_features_from_pack(
    reg: PhotometricRegions,
    micro_export: dict[str, Any],
) -> PhotometricRegions:
    """Projette les descripteurs micro-relief d'un pack F1-4 sur les super-regions de `reg` (meme pose 0)."""
    src_map = micro_export["reg_map"]
    src_feat = micro_export["features"].astype(np.float64)
    sy0, sy1, sx0, sx1 = micro_export["bbox"]
    ty0, ty1, tx0, tx1 = reg.bbox

    # Aligner les deux crops dans le repere image complet
    full_src = np.full(reg.shape_full, -1, dtype=np.int32)
    full_src[sy0:sy1, sx0:sx1] = src_map
    aligned_src = full_src[ty0:ty1, tx0:tx1]

    tmap = reg.region_map
    valid = (tmap >= 0) & (aligned_src >= 0)
    n_r = reg.n_regions
    d = src_feat.shape[1]
    out = np.zeros((n_r, d), dtype=np.float64)
    cnt = np.zeros(n_r, dtype=np.float64)
    if valid.any():
        ti = tmap[valid]
        si = aligned_src[valid]
        # Accumulation creuse O(R) au lieu d'allouer [N_px, D] (evite un pic RAM de 9 Go sur sneakers d4!)
        S_ov = csr_matrix(
            (np.ones(len(ti), dtype=np.float64), (ti, si)),
            shape=(n_r, len(src_feat)),
        )
        out = np.asarray(S_ov @ src_feat, dtype=np.float64)
        cnt = np.asarray(S_ov.sum(axis=1)).ravel().astype(np.float64)
    has = cnt > 0
    if has.any():
        out[has] = l2_normalize_rows(out[has] / cnt[has, None])
    # Remplir les tres rares regions sans recouvrement par leur voisin RAG le plus proche
    if (~has).any() and len(reg.edges) > 0:
        for _ in range(5):
            if has.all():
                break
            u, v = reg.edges[:, 0], reg.edges[:, 1]
            for a, b in ((u, v), (v, u)):
                fill = (~has[a]) & has[b]
                if fill.any():
                    out[a[fill]] = out[b[fill]]
                    has[a[fill]] = True
    reg.micro_feat = l2_normalize_rows(out).astype(np.float32)
    return reg


def _predict_full_mask(reg: PhotometricRegions, reg_labels: np.ndarray) -> np.ndarray:
    y0, y1, x0, x1 = reg.bbox
    pred_crop = np.where(reg.region_map >= 0, reg_labels[np.maximum(reg.region_map, 0)], -1).astype(np.int32)
    pred_full = np.full(reg.shape_full, -1, dtype=np.int32)
    pred_full[y0:y1, x0:x1] = pred_crop
    return pred_full


def _calibrate_micro_tau_from_nulls(
    packs_dir: Path,
    dora_dir: Path | None,
    wphc_dir: Path | None,
    *,
    zs_dir: Path | None = None,
    zs_weight: float = 0.0,
    null_whiten_lam: float = 1.0e-2,
    rock_pack_name: str = "rock_d8",
    v_tag: str = "v8",
    wphc_weight: float = 0.0,
    safety_factor: float = 1.25,
) -> tuple[float, tuple[np.ndarray, np.ndarray] | None, tuple[np.ndarray, np.ndarray] | None, dict[str, Any]]:
    """Calibre `tau_micro` (et le blanchisseur nul) EXCLUSIVEMENT sur temoins homogenes hors banc.

    Lorsque `zs_dir` et `zs_weight > 0` sont actives :
    - Le blanchisseur `W = sqrt(lam) * (Sigma_null + lam I)^{-1/2}` est estime STRICTEMENT sur les temoins
      synthetiques externes (`null_flat_glossy_print`, `null_uniform_weave`, `null_bicolor_curved_weave`), en
      sans utiliser les descripteurs de rock. Sa dérive participe toutefois au maximum qui fixe tau_micro.
    - La derive sur les temoins synthetiques est mesuree en validation croisee laisse-un-temoin-dehors (LONO).
    """
    ext_nulls = [
        nm
        for nm in ("null_flat_glossy_print", "null_uniform_weave", "null_bicolor_curved_weave")
        if (packs_dir / f"{nm}.npz").exists() and (dora_dir is None or (dora_dir / f"{nm}_dora_dino.npz").exists())
    ]
    all_null_specs = [(rock_pack_name, v_tag)] + [(nm, "v1") for nm in ext_nulls]

    w_stats = None
    if wphc_dir is not None and wphc_weight > 0.0:
        rows = []
        for pname, pv in all_null_specs:
            wp = wphc_dir / f"{pname}_wphc.npz"
            if wp.exists():
                with np.load(wp) as fw:
                    kw = f"{pv}_geomicro_wphc" if f"{pv}_geomicro_wphc" in fw else "v1_geomicro_wphc"
                    rows.append(fw[kw].astype(np.float64))
        wall = np.vstack(rows)
        w_stats = (wall.mean(axis=0), np.maximum(wall.std(axis=0), 0.15))

    zs_whitener: tuple[np.ndarray, np.ndarray] | None = None
    zs_ext_mats: dict[str, np.ndarray] = {}
    if zs_dir is not None and zs_weight > 0.0 and ext_nulls:
        for nm in ext_nulls:
            zp = zs_dir / f"{nm}_dino.npz"
            if zp.exists():
                with np.load(zp) as fz:
                    zs_ext_mats[nm] = l2_normalize_rows(fz["v1_geomicro_multi"].astype(np.float64))
        if zs_ext_mats:
            zs_whitener = fit_null_subspace_whitener(list(zs_ext_mats.values()), lam=null_whiten_lam)

    max_m = 0.0
    details: dict[str, float] = {}
    for pname, pv in all_null_specs:
        # Pour les temoins synthetiques, utiliser LONO afin de mesurer la vraie derive hors-echantillon !
        use_w = zs_whitener
        if zs_whitener is not None and pname in zs_ext_mats and len(zs_ext_mats) >= 2:
            others = [mat for k, mat in zs_ext_mats.items() if k != pname]
            use_w = fit_null_subspace_whitener(others, lam=null_whiten_lam)
        exp = export_microrelief_region_features(
            packs_dir / f"{pname}.npz",
            dora_dir / f"{pname}_dora_dino.npz" if dora_dir is not None else None,
            wphc_npz=(wphc_dir / f"{pname}_wphc.npz") if (wphc_dir is not None and wphc_weight > 0.0) else None,
            wphc_cal_stats=w_stats,
            zs_dino_npz=(zs_dir / f"{pname}_dino.npz") if (zs_dir is not None and zs_weight > 0.0) else None,
            zs_whitener=use_w,
            zs_weight=zs_weight,
            v_tag=pv,
            reg_mode="geomicro",
            wphc_weight=wphc_weight,
        )
        m = measure_null_macro_separation(exp["features"], exp["areas"], exp["edges"], exp["edge_lengths"])
        val = float(m["max_macro_cos_dist"])
        details[pname] = round(val, 5)
        max_m = max(max_m, val)
    return max(safety_factor * max_m, 0.01), w_stats, zs_whitener, details


def _load_or_extract_scene_phot(
    cache_dir: Path | None,
    dataset: str,
    name: str,
    tier: str,
    *,
    n_views: int,
    scale_rgb: np.ndarray,
    modes: tuple[str, ...],
    recolor_diffuse: bool = False,
) -> dict[str, PhotometricRegions]:
    """Extrait sous `AUDIT_GUARD` (avec cache disque optionnel conservant `verite_open_count == 0`)."""
    import pickle

    tag = f"{name}_recol" if recolor_diffuse else name
    cpath = (cache_dir / f"{tag}_{tier}_v{n_views}.pkl") if cache_dir is not None else None
    if cpath is not None and cpath.exists():
        with open(cpath, "rb") as fh:
            regs = pickle.load(fh)
        if all(m in regs for m in modes) and all(regs[m].meta.get("verite_open_count", -1) == 0 for m in modes):
            return {m: regs[m] for m in modes}
    regs = extract_scene_photometric_regions(
        dataset, name, tier, n_views=n_views, scale_rgb=scale_rgb, modes=modes, recolor_diffuse=recolor_diffuse
    )
    if cpath is not None:
        cpath.parent.mkdir(parents=True, exist_ok=True)
        with open(cpath, "wb") as fh:
            pickle.dump(regs, fh)
    return regs


def run_phase3_full_benchmark(
    out_dir: Path,
    *,
    packs_dir: Path = Path("runs/phase1/packs"),
    dora_dir: Path = Path("runs/phase2/duel_v2/feats"),
    wphc_dir: Path = Path("runs/phase1/feats/zeroshot_feats"),
    zs_dir: Path | None = None,
    zs_weight: float = 0.0,
    null_whiten_lam: float = 1.0e-2,
    micro_v_tag_multi: str = "v8",
    phot_cache_dir: Path | None = Path("runs/phase3/phot_cache"),
    modes: tuple[str, ...] = ("geo_albedo", "geo"),
    views_list: tuple[int, ...] = (8, 1),
    include_sneakers: bool = True,
    safety_factor: float = 1.35,
    wphc_weight_v1: float = 0.55,
    wphc_weight_v8: float = 0.0,
) -> dict[str, Any]:
    """Execute la calibration P8 + evaluation complete Phase 3 sur toutes les scenes d8 et `sneakers` d4."""
    out_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()

    # Etape 1 : Calibration dynamique P8 sur les 2 spheres MARTINE (avec cache disque sous AUDIT_GUARD)
    import pickle
    cache_sph = out_dir.parent / "calib_spheres_cache.pkl"
    if cache_sph.exists():
        print(f"[phase3] Etape 1 : chargement du cache spheres P8 ({cache_sph})...", flush=True)
        with open(cache_sph, "rb") as fh:
            cached = pickle.load(fh)
        cal_sph = cached["cal_sph"]
        scale_rgb = np.array(cal_sph["scale_rgb"], dtype=np.float64)
        reg_sph_lam = cached["reg_sph_lam"]
        reg_sph_spec = cached["reg_sph_spec"]
        reg_sph_lam_v1 = cached["reg_sph_lam_v1"]
        reg_sph_spec_v1 = cached["reg_sph_spec_v1"]
    else:
        print("[phase3] Etape 1 : calibration dynamique P8 sur spheres MARTINE (2 vues, crop boite englobante)...", flush=True)
        cal_sph = calibrate_device_scale_from_spheres(n_views=2)
        scale_rgb = np.array(cal_sph["scale_rgb"], dtype=np.float64)
        g_lam, obs_lam, n_leds_sph = cal_sph["lam_data"]
        g_spec, obs_spec, _ = cal_sph["spec_data"]
        reg_sph_lam = build_photometric_regions_from_obs(
            "sphere_lambertian", g_lam, obs_lam, n_leds_sph, scale_rgb=scale_rgb, mode_decoupage="geo"
        )
        reg_sph_spec = build_photometric_regions_from_obs(
            "sphere_specular", g_spec, obs_spec, n_leds_sph, scale_rgb=scale_rgb, mode_decoupage="geo"
        )
        reg_sph_lam_v1 = build_photometric_regions_from_obs(
            "sphere_lambertian", g_lam, obs_lam[:1], n_leds_sph, scale_rgb=scale_rgb, mode_decoupage="geo"
        )
        reg_sph_spec_v1 = build_photometric_regions_from_obs(
            "sphere_specular", g_spec, obs_spec[:1], n_leds_sph, scale_rgb=scale_rgb, mode_decoupage="geo"
        )
        del cal_sph["lam_data"], cal_sph["spec_data"], g_lam, obs_lam, g_spec, obs_spec
        gc.collect()
        cache_sph.parent.mkdir(parents=True, exist_ok=True)
        with open(cache_sph, "wb") as fh:
            pickle.dump({
                "cal_sph": cal_sph,
                "reg_sph_lam": reg_sph_lam,
                "reg_sph_spec": reg_sph_spec,
                "reg_sph_lam_v1": reg_sph_lam_v1,
                "reg_sph_spec_v1": reg_sph_spec_v1,
            }, fh)
    print(f"[phase3] scale_rgb={cal_sph['scale_rgb']}, led_color={cal_sph['led_color']}, peaks={cal_sph['n_peaks_specular_sphere']}", flush=True)

    report: dict[str, Any] = {
        "device_calibration": cal_sph,
        "safety_factor": safety_factor,
        "modes": list(modes),
        "runs": {},
    }

    for n_views in views_list:
        v_tag = f"v{n_views}"
        micro_vtag = micro_v_tag_multi if n_views > 1 else "v1"
        rk_pack = "rock_d8_v16" if (packs_dir / "rock_d8_v16.npz").exists() else "rock_d8"
        sn_pack = "sneakers_d4_v16" if (packs_dir / "sneakers_d4_v16.npz").exists() else "sneakers_d4"
        print(f"\n[phase3] === Traitement V = {n_views} (micro={micro_vtag}, zs_w={zs_weight}) ===", flush=True)
        w_wphc = (0.0 if (zs_dir is not None and zs_weight > 0.0) else wphc_weight_v1) if n_views == 1 else wphc_weight_v8
        tau_micro, w_stats, zs_whitener, micro_null_details = _calibrate_micro_tau_from_nulls(
            packs_dir,
            dora_dir,
            wphc_dir,
            zs_dir=zs_dir,
            zs_weight=zs_weight,
            null_whiten_lam=null_whiten_lam,
            rock_pack_name=rk_pack,
            v_tag=micro_vtag,
            wphc_weight=w_wphc,
            safety_factor=safety_factor,
        )

        # Extraire `rock` d8 pour calibration nulle + controle
        rock_regs = _load_or_extract_scene_phot(
            phot_cache_dir, "martine", "rock", "d8", n_views=n_views, scale_rgb=scale_rgb, modes=modes
        )
        # Attacher micro-relief sur rock si pack disponible
        rock_micro_exp = export_microrelief_region_features(
            packs_dir / f"{rk_pack}.npz",
            dora_dir / f"{rk_pack}_dora_dino.npz",
            wphc_npz=(wphc_dir / f"{rk_pack}_wphc.npz") if w_wphc > 0.0 else None,
            wphc_cal_stats=w_stats,
            zs_dino_npz=(zs_dir / f"{rk_pack}_dino.npz") if (zs_dir is not None and zs_weight > 0.0) else None,
            zs_whitener=zs_whitener,
            zs_weight=zs_weight,
            v_tag=micro_vtag,
            reg_mode="geomicro",
            wphc_weight=w_wphc,
        )
        for m_name in modes:
            attach_micro_features_from_pack(rock_regs[m_name], rock_micro_exp)

        sph_l = reg_sph_lam if n_views > 1 else reg_sph_lam_v1
        sph_s = reg_sph_spec if n_views > 1 else reg_sph_spec_v1

        # Calibrer les seuils RAG strictement sur {rock, sphere_lambertian, sphere_specular} sous AUDIT_GUARD
        v_out: dict[str, Any] = {"micro_null_details": micro_null_details, "by_mode": {}}
        preds_to_score: list[tuple[str, str, str, str, Path, dict[str, Any]]] = []

        with AUDIT_GUARD:
            cfgs_by_mode: dict[str, MultiMaterialCalibConfig] = {}
            for m_name in modes:
                cfg, cal_rep = calibrate_multimaterial_from_nulls(
                    [rock_regs[m_name], sph_l, sph_s],
                    tau_micro_override=tau_micro,
                    safety_factor=safety_factor,
                )
                cfgs_by_mode[m_name] = cfg
                # Verifier K=1 sur les 2 spheres
                _, d_sl = segment_multimaterial_rag(sph_l, cfg, use_micro=False)
                _, d_ss = segment_multimaterial_rag(sph_s, cfg, use_micro=False)
                cal_rep["k_sphere_lambertian"] = d_sl["k_pred"]
                cal_rep["k_sphere_specular"] = d_ss["k_pred"]
                v_out["by_mode"][m_name] = {"calibration": cal_rep, "scenes": {}}
                print(
                    f"[phase3][V={n_views}][{m_name}] calib: tau_spec={cfg.tau_spec:.2f} tau_sat={cfg.tau_sat:.2f} "
                    f"tau_chi={cfg.tau_chi:.2f} tau_micro={cfg.tau_micro:.4f} | "
                    f"spheres K=({d_sl['k_pred']},{d_ss['k_pred']}) sep={cal_rep['sphere_lambertian_vs_specular']}",
                    flush=True,
                )

            # Predire `rock` d8
            for m_name in modes:
                reg = rock_regs[m_name]
                lab, diag = segment_multimaterial_rag(reg, cfgs_by_mode[m_name], use_micro=True)
                p_npz = out_dir / f"pred_rock_d8_{v_tag}_{m_name}.npz"
                np.savez_compressed(p_npz, pred_full=_predict_full_mask(reg, lab), mask_full=reg.mask_full.astype(np.uint8))
                preds_to_score.append((m_name, "rock", "martine", "d8", p_npz, diag))
            del rock_regs
            gc.collect()

            # Predire toutes les scenes d8 (6 multi + 2 homogenes s04, s06b)
            all_d8 = list(SCENES_D8_MULTI) + [s for s in SCENES_D8_HOMOG if s[1] != "rock"]
            for ds, sname in all_d8:
                # Les scenes synthetiques ont une exposition physique deja normalisee (scale=[1,1,1]) ;
                # seul MARTINE recoit `scale_rgb` calibre sur les spheres MARTINE !
                sc_scale = scale_rgb if ds == "martine" else np.ones(3, dtype=np.float64)
                regs = _load_or_extract_scene_phot(
                    phot_cache_dir, ds, sname, "d8", n_views=n_views, scale_rgb=sc_scale, modes=modes
                )
                for m_name in modes:
                    reg = regs[m_name]
                    lab, diag = segment_multimaterial_rag(reg, cfgs_by_mode[m_name], use_micro=False)
                    p_npz = out_dir / f"pred_{sname}_d8_{v_tag}_{m_name}.npz"
                    np.savez_compressed(p_npz, pred_full=_predict_full_mask(reg, lab), mask_full=reg.mask_full.astype(np.uint8))
                    preds_to_score.append((m_name, sname, ds, "d8", p_npz, diag))
                del regs
                gc.collect()

                # Test authentique de recoloration diffuse sur `s03_croisement` (en V=8 et V=1)
                if sname == "s03_croisement":
                    regs_rc = _load_or_extract_scene_phot(
                        phot_cache_dir, ds, sname, "d8", n_views=n_views, scale_rgb=sc_scale, modes=modes, recolor_diffuse=True
                    )
                    for m_name in modes:
                        reg = regs_rc[m_name]
                        lab, diag = segment_multimaterial_rag(reg, cfgs_by_mode[m_name], use_micro=False)
                        p_npz = out_dir / f"pred_s03_recolored_d8_{v_tag}_{m_name}.npz"
                        np.savez_compressed(p_npz, pred_full=_predict_full_mask(reg, lab), mask_full=reg.mask_full.astype(np.uint8))
                        preds_to_score.append((m_name, "s03_croisement_recolored", ds, "d8", p_npz, diag))
                    del regs_rc
                    gc.collect()

            # Predire `sneakers` d4 (photometrie 2 plis + SpecFreeDINOv2DoRA [+ WPHC en V=1])
            if include_sneakers:
                print(f"[phase3][V={n_views}] Extraction photometrique streaming `sneakers` d4...", flush=True)
                sn_regs = _load_or_extract_scene_phot(
                    phot_cache_dir, "martine", "sneakers", "d4", n_views=n_views, scale_rgb=scale_rgb, modes=modes
                )
                sn_micro_exp = export_microrelief_region_features(
                    packs_dir / f"{sn_pack}.npz",
                    dora_dir / f"{sn_pack}_dora_dino.npz",
                    wphc_npz=(wphc_dir / f"{sn_pack}_wphc.npz") if w_wphc > 0.0 else None,
                    wphc_cal_stats=w_stats,
                    zs_dino_npz=(zs_dir / f"{sn_pack}_dino.npz") if (zs_dir is not None and zs_weight > 0.0) else None,
                    zs_whitener=zs_whitener,
                    zs_weight=zs_weight,
                    v_tag=micro_vtag,
                    reg_mode="geomicro",
                    wphc_weight=w_wphc,
                )
                for m_name in modes:
                    reg = attach_micro_features_from_pack(sn_regs[m_name], sn_micro_exp)
                    lab, diag = segment_multimaterial_rag(reg, cfgs_by_mode[m_name], use_micro=True)
                    p_npz = out_dir / f"pred_sneakers_d4_{v_tag}_{m_name}.npz"
                    np.savez_compressed(p_npz, pred_full=_predict_full_mask(reg, lab), mask_full=reg.mask_full.astype(np.uint8))
                    preds_to_score.append((m_name, "sneakers", "martine", "d4", p_npz, diag))
                del sn_regs
                gc.collect()

            verite_open_v = AUDIT_GUARD.verite_open_count

        v_out["verite_open_count_calib_pred"] = int(verite_open_v)

        # Etape 2 (hors AUDIT_GUARD) : Notation exacte via `donnees.evaluation`
        for m_name, key_name, ds, tier, p_npz, diag in preds_to_score:
            real_scene = "s03_croisement" if key_name == "s03_croisement_recolored" else key_name
            with np.load(p_npz) as zp:
                pred_full = zp["pred_full"]
                mask_full = zp["mask_full"].astype(bool)
            gt_full, gt_meta = load_ground_truth_pose(ds, real_scene, tier=tier, pose=0)
            metrics = score_segmentation(pred_full, gt_full, mask_full)
            v_out["by_mode"][m_name]["scenes"][key_name] = {
                "diag": diag,
                "metrics": metrics,
                "gt_meta": gt_meta,
            }
            f1 = metrics["f1_b1"]["f1"]
            print(
                f"  [{v_tag}][{m_name:10s}] {key_name:24s}: K={metrics['k_pred_total']:2d}/{metrics['k_gt']:2d} "
                f"ARI={metrics['ari']:.3f} mIoU={metrics['miou']:.3f} mSym={metrics['miou_sym']:.3f} "
                f"F1b1={f1 if f1 is not None else -1:.3f}",
                flush=True,
            )

        # Calculer les agregats North Star par mode
        for m_name in modes:
            sc_map = v_out["by_mode"][m_name]["scenes"]
            multi_names = [s for _, s in SCENES_D8_MULTI if s in sc_map]
            if multi_names:
                v_out["by_mode"][m_name]["summary_d8_6scenes"] = {
                    "ari_mean": round(float(np.mean([sc_map[s]["metrics"]["ari"] for s in multi_names])), 4),
                    "miou_mean": round(float(np.mean([sc_map[s]["metrics"]["miou"] for s in multi_names])), 4),
                    "msym_mean": round(float(np.mean([sc_map[s]["metrics"]["miou_sym"] for s in multi_names])), 4),
                    "f1b1_mean": round(float(np.mean([sc_map[s]["metrics"]["f1_b1"]["f1"] or 0.0 for s in multi_names])), 4),
                    "exact_k_count": sum(1 for s in multi_names if sc_map[s]["metrics"]["k_pred_total"] == sc_map[s]["metrics"]["k_gt"]),
                }
            if "s03_croisement" in sc_map and "s03_croisement_recolored" in sc_map:
                a0 = sc_map["s03_croisement"]["metrics"]["ari"]
                a1 = sc_map["s03_croisement_recolored"]["metrics"]["ari"]
                v_out["by_mode"][m_name]["s03_recoloration_check"] = {
                    "ari_orig": round(a0, 4),
                    "ari_recolored": round(a1, 4),
                    "abs_delta_ari": round(abs(a0 - a1), 4),
                    "k_orig": sc_map["s03_croisement"]["metrics"]["k_pred_total"],
                    "k_recolored": sc_map["s03_croisement_recolored"]["metrics"]["k_pred_total"],
                }

        report["runs"][v_tag] = v_out

    report["total_duration_s"] = round(time.perf_counter() - t_start, 2)
    out_json = out_dir / "phase3_benchmark.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\n[phase3] Termine en {report['total_duration_s']} s -> {out_json}", flush=True)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Execution complete Phase 3 (d8 V=8/V=1 + homogenes + s03 recolore + sneakers d4)")
    ap.add_argument("--out-dir", type=Path, default=Path("runs/phase3/eval_v1"))
    ap.add_argument("--packs-dir", type=Path, default=Path("runs/phase1/packs"))
    ap.add_argument("--dora-dir", type=Path, default=Path("runs/phase2/duel_v2/feats"))
    ap.add_argument("--wphc-dir", type=Path, default=Path("runs/phase1/feats/zeroshot_feats"))
    ap.add_argument("--zs-dir", type=Path, default=None)
    ap.add_argument("--zs-weight", type=float, default=0.0)
    ap.add_argument("--null-whiten-lam", type=float, default=1.0e-2)
    ap.add_argument("--micro-vtag", default="v8")
    ap.add_argument("--modes", default="geo_albedo,geo")
    ap.add_argument("--views", default="8,1")
    ap.add_argument("--skip-sneakers", action="store_true")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--safety-factor", type=float, default=1.35)
    args = ap.parse_args()

    modes = tuple(m.strip() for m in args.modes.split(",") if m.strip())
    views = tuple(int(v.strip()) for v in args.views.split(",") if v.strip())
    run_phase3_full_benchmark(
        args.out_dir,
        packs_dir=args.packs_dir,
        dora_dir=args.dora_dir,
        wphc_dir=args.wphc_dir,
        zs_dir=args.zs_dir,
        zs_weight=args.zs_weight,
        null_whiten_lam=args.null_whiten_lam,
        micro_v_tag_multi=args.micro_vtag,
        phot_cache_dir=None if args.no_cache else Path("runs/phase3/phot_cache"),
        modes=modes,
        views_list=views,
        include_sneakers=not args.skip_sneakers,
        safety_factor=args.safety_factor,
    )


if __name__ == "__main__":
    main()

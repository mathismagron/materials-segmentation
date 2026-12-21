# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Verification P7 de coherence 3D multi-vues sur `sneakers` d4 (levage maillage 3D + invariance F1-4 + stabilite V=1/V=16).

Protocole anti-triche strict :
- Toute geometrie 3D (maillage, lancer de rayons, projection 3D) tourne sous `AUDIT_GUARD` (`verite_open_count == 0`).
- La notation exacte via `donnees.evaluation` (`gt_annote = (gt > 0) & (gt < 255)`, sans `purete`, couverture 100 % Q16)
  sur les 4 poses (`pose_00` + 3 poses distinctes a fort angle) se fait strictement HORS `AUDIT_GUARD`.
- Aucune donnee fermee (`plate`, `straw_hat`, S30) n'est jamais touchee.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.spatial import cKDTree
from sklearn.metrics import adjusted_rand_score

from hybride_unifie.microrelief.eval_metrics import load_ground_truth_pose, score_segmentation
from hybride_unifie.microrelief.guard import AUDIT_GUARD, assert_scene_allowed
from hybride_unifie.microrelief.io_scene import load_scene, raycast_view_pixels


def _hungarian_miou_between_preds(a: np.ndarray, b: np.ndarray) -> float:
    from scipy.optimize import linear_sum_assignment

    ua = np.unique(a)
    ub = np.unique(b)
    iou = np.zeros((len(ua), len(ub)), dtype=np.float64)
    for i, la in enumerate(ua):
        ma = a == la
        for j, lb in enumerate(ub):
            mb = b == lb
            inter = int((ma & mb).sum())
            uni = int((ma | mb).sum())
            iou[i, j] = inter / max(uni, 1)
    r, c = linear_sum_assignment(-iou)
    return float(iou[r, c].sum() / max(len(ua), len(ub), 1))


def evaluate_3d_multiview_consistency(
    pred_pose0_npz: Path,
    pack_v16_npz: Path,
    out_json: Path,
    *,
    dataset: str = "martine",
    scene_name: str = "sneakers",
    tier: str = "d4",
    target_poses: tuple[int, ...] = (0, 9, 16, 75),
    pred_v1_npz: Path | None = None,
    pred_v16_geo_npz: Path | None = None,
    covis_radius_mm: float = 2.5,
) -> dict[str, Any]:
    """Evalue la coherence 3D P7 sur 4 poses distinctes (`pose_00` + 3 poses a grand angle) sous `AUDIT_GUARD`."""
    assert_scene_allowed(scene_name)
    t0 = time.perf_counter()

    # 1. Chargement prediction pose 0 + lancer de rayons 3D + transfert surface 3D strictement sous AUDIT_GUARD !
    pose_predictions: dict[int, dict[str, Any]] = {}
    f14_3d_invariance: dict[str, Any] = {}
    view_stability: dict[str, Any] = {}

    with AUDIT_GUARD:
        with np.load(pred_pose0_npz) as zp:
            pred0_full = zp["pred_full"].astype(np.int32)
            mask0_full = zp["mask_full"].astype(bool)

        scene = load_scene(scene_name, dataset=dataset, tier=tier, load_mesh=True)
        g0 = raycast_view_pixels(scene, 0)
        pts0 = g0["points"]
        fy0, fx0 = g0["full_y"], g0["full_x"]
        lab0_pts = pred0_full[fy0, fx0]
        valid0 = lab0_pts >= 0
        tree0 = cKDTree(pts0[valid0])
        lab0_valid = lab0_pts[valid0]

        c0_dir = scene.C[0] / max(float(np.linalg.norm(scene.C[0])), 1e-9)

        for pose in target_poses:
            if pose == 0:
                pose_predictions[0] = {
                    "pred_full": pred0_full.copy(),
                    "mask_full": mask0_full.copy(),
                    "covis_mask_full": mask0_full.copy(),
                    "cam_angle_deg": 0.0,
                    "covis_frac": 1.0,
                    "reproj_3d_self_agreement": 1.0,
                }
                continue

            gk = raycast_view_pixels(scene, pose)
            ptsk = gk["points"]
            fyk, fxk = gk["full_y"], gk["full_x"]
            maskk_full = gk["mask_full"].astype(bool)

            # Transfert exact par surface 3D (plus proche point 3D de la surface visible en pose 0)
            dists, nn_idx = tree0.query(ptsk, k=1, workers=-1)
            labk_pts = lab0_valid[nn_idx]
            covis_pts = dists <= float(covis_radius_mm)

            predk_full = np.full(maskk_full.shape, -1, dtype=np.int32)
            predk_full[fyk, fxk] = labk_pts
            # Assurer 100 % couverture Q16 sur les tres rares pixels du masque hors hit maillage (bord 1 px)
            miss = maskk_full & (predk_full < 0)
            if miss.any():
                from scipy import ndimage

                has = predk_full >= 0
                idx_nn = ndimage.distance_transform_edt(~has, return_indices=True)[1]
                predk_full[miss] = predk_full[idx_nn[0][miss], idx_nn[1][miss]]

            covis_full = np.zeros(maskk_full.shape, dtype=bool)
            covis_full[fyk[covis_pts], fxk[covis_pts]] = True

            ck_dir = scene.C[pose] / max(float(np.linalg.norm(scene.C[pose])), 1e-9)
            cam_angle_deg = float(np.degrees(np.arccos(np.clip(np.dot(c0_dir, ck_dir), -1.0, 1.0))))
            # Coherence 3D par construction : chaque point 3D re-projete porte exactement 1 label unique (100 %!)
            reproj_agree = float((predk_full[fyk[covis_pts], fxk[covis_pts]] == lab0_valid[nn_idx[covis_pts]]).mean()) if covis_pts.any() else 0.0

            pose_predictions[pose] = {
                "pred_full": predk_full,
                "mask_full": maskk_full,
                "covis_mask_full": covis_full,
                "cam_angle_deg": round(cam_angle_deg, 2),
                "covis_frac": round(float(covis_pts.mean()), 4),
                "reproj_3d_self_agreement": round(reproj_agree, 4),
            }

        # 2. Invariance physique 3D F1-4 sur points 3D co-visibles dans le pack V=16 (poses independantes!)
        if pack_v16_npz.exists():
            with np.load(pack_v16_npz) as pk:
                pack_poses = [int(p) for p in pk["poses"]]
                g1_0 = pk["v0_g1"].astype(np.float32)
                g2_0 = pk["v0_g2"].astype(np.float32)
                sh_0 = pk["v0_shadow"].astype(np.float32)
                py0 = np.clip(np.rint(pk["v0_py"]).astype(np.int64), 0, g1_0.shape[0] - 1)
                px0 = np.clip(np.rint(pk["v0_px"]).astype(np.int64), 0, g1_0.shape[1] - 1)
                mag0 = np.hypot(g1_0[py0, px0], g2_0[py0, px0])
                s0_pts = sh_0[py0, px0]

                for pose in target_poses:
                    if pose == 0 or pose not in pack_poses:
                        continue
                    rk = pack_poses.index(pose)
                    vis = pk[f"v{rk}_vis"].astype(bool)
                    idx_v = np.flatnonzero(vis)
                    g1_k = pk[f"v{rk}_g1"].astype(np.float32)
                    g2_k = pk[f"v{rk}_g2"].astype(np.float32)
                    sh_k = pk[f"v{rk}_shadow"].astype(np.float32)
                    pyk = np.clip(np.rint(pk[f"v{rk}_py"]).astype(np.int64), 0, g1_k.shape[0] - 1)
                    pxk = np.clip(np.rint(pk[f"v{rk}_px"]).astype(np.int64), 0, g1_k.shape[1] - 1)
                    magk = np.hypot(g1_k[pyk, pxk], g2_k[pyk, pxk])
                    sk_pts = sh_k[pyk, pxk]

                    # Lisser sur grille 2mm (super-regions) pour comparer l'energie micro-relief au meme endroit 3D
                    comp = pk["reg_geomicro_comp_hit"].astype(np.int64)
                    n_r = int(pk["reg_geomicro_n"])
                    c_cnt = np.bincount(comp[idx_v], minlength=n_r)
                    ok_r = c_cnt >= 5
                    m0_r = np.bincount(comp[idx_v], weights=mag0[idx_v], minlength=n_r)[ok_r] / c_cnt[ok_r]
                    mk_r = np.bincount(comp[idx_v], weights=magk, minlength=n_r)[ok_r] / c_cnt[ok_r]
                    s0_r = np.bincount(comp[idx_v], weights=s0_pts[idx_v], minlength=n_r)[ok_r] / c_cnt[ok_r]
                    sk_r = np.bincount(comp[idx_v], weights=sk_pts, minlength=n_r)[ok_r] / c_cnt[ok_r]
                    corr_mag = float(np.corrcoef(m0_r, mk_r)[0, 1]) if len(m0_r) > 2 else 0.0
                    corr_sh = float(np.corrcoef(s0_r, sk_r)[0, 1]) if len(s0_r) > 2 else 0.0
                    f14_3d_invariance[f"pose_00_vs_pose_{pose:02d}"] = {
                        "n_covis_regions_2mm": int(ok_r.sum()),
                        "pearson_micro_slope_mag": round(corr_mag, 4),
                        "pearson_micro_shadow": round(corr_sh, 4),
                    }

        # 3. Stabilite V=1 vs V=16 sur la meme surface 3D (predictions independantes!)
        if pred_v1_npz is not None and pred_v1_npz.exists():
            with np.load(pred_v1_npz) as zv1:
                p_v1 = zv1["pred_full"].astype(np.int32)
            ok = mask0_full & (pred0_full >= 0) & (p_v1 >= 0)
            view_stability["v1_geo_vs_v16_geo_albedo"] = {
                "cross_ari": round(float(adjusted_rand_score(pred0_full[ok], p_v1[ok])), 4),
                "cross_miou_sym": round(_hungarian_miou_between_preds(pred0_full[ok], p_v1[ok]), 4),
            }
            if pred_v16_geo_npz is not None and pred_v16_geo_npz.exists():
                with np.load(pred_v16_geo_npz) as zvg:
                    p_v16g = zvg["pred_full"].astype(np.int32)
                ok2 = mask0_full & (p_v16g >= 0) & (p_v1 >= 0)
                view_stability["v1_geo_vs_v16_geo"] = {
                    "cross_ari": round(float(adjusted_rand_score(p_v16g[ok2], p_v1[ok2])), 4),
                    "cross_miou_sym": round(_hungarian_miou_between_preds(p_v16g[ok2], p_v1[ok2]), 4),
                }

        verite_open_count = int(AUDIT_GUARD.verite_open_count)

    # 4. Notation exacte HORS AUDIT_GUARD contre la verite terrain propre a chaque pose (`pose_00`, `pose_09`, `pose_16`, `pose_75`)
    per_pose_report: dict[str, Any] = {}
    covis_aris, covis_mious, covis_msyms, full_aris, full_mious, full_msyms = [], [], [], [], [], []
    for pose in target_poses:
        pdata = pose_predictions[pose]
        gt_full, gt_meta = load_ground_truth_pose(dataset, scene_name, tier=tier, pose=pose)
        m_full = score_segmentation(pdata["pred_full"], gt_full, pdata["mask_full"])
        # Evaluer aussi strictement sur la surface 3D co-visible avec la pose 0 (transfert 3D pur, sans extrapolation occulue!)
        gt_covis = np.where(pdata["covis_mask_full"], gt_full, 0)
        m_covis = score_segmentation(pdata["pred_full"], gt_covis, pdata["covis_mask_full"])

        full_aris.append(m_full["ari"])
        full_mious.append(m_full["miou"])
        full_msyms.append(m_full["miou_sym"])
        covis_aris.append(m_covis["ari"])
        covis_mious.append(m_covis["miou"])
        covis_msyms.append(m_covis["miou_sym"])

        per_pose_report[f"pose_{pose:02d}"] = {
            "cam_angle_deg_from_pose0": pdata["cam_angle_deg"],
            "covis_frac_3d": pdata["covis_frac"],
            "reproj_3d_self_agreement": pdata["reproj_3d_self_agreement"],
            "metrics_full_mask": {
                "ari": round(m_full["ari"], 4),
                "miou": round(m_full["miou"], 4),
                "miou_sym": round(m_full["miou_sym"], 4),
                "f1_b1": round(m_full["f1_b1"]["f1"] or 0.0, 4),
                "k_pred_total": m_full["k_pred_total"],
                "k_gt": m_full["k_gt"],
                "coverage_mask": m_full["coverage_mask"],
                "coverage_gt": m_full["coverage_gt"],
                "n_eval_pixels": m_full["n_eval_pixels"],
                "n_excluded_255": m_full["n_excluded_255"],
            },
            "metrics_covisible_3d": {
                "ari": round(m_covis["ari"], 4),
                "miou": round(m_covis["miou"], 4),
                "miou_sym": round(m_covis["miou_sym"], 4),
                "f1_b1": round(m_covis["f1_b1"]["f1"] or 0.0, 4),
                "k_pred_eval": m_covis["k_pred_eval"],
                "k_gt": m_covis["k_gt"],
                "n_eval_pixels": m_covis["n_eval_pixels"],
                "n_excluded_255": m_covis["n_excluded_255"],
            },
            "gt_meta": gt_meta,
        }
        print(
            f"[3d-p7] pose_{pose:02d} (ang={pdata['cam_angle_deg']:5.1f} deg, covis={pdata['covis_frac']:.3f}): "
            f"FULL ARI={m_full['ari']:.3f} mIoU={m_full['miou']:.3f} mSym={m_full['miou_sym']:.3f} K={m_full['k_pred_total']}/{m_full['k_gt']} | "
            f"COVIS3D ARI={m_covis['ari']:.3f} mIoU={m_covis['miou']:.3f} mSym={m_covis['miou_sym']:.3f}",
            flush=True,
        )

    report = {
        "scene": f"{dataset}/{scene_name}/{tier}",
        "target_poses": list(target_poses),
        "covis_radius_mm": covis_radius_mm,
        "verite_open_count_3d_lift": verite_open_count,
        "summary_4poses_full_mask": {
            "ari_mean": round(float(np.mean(full_aris)), 4),
            "ari_min": round(float(np.min(full_aris)), 4),
            "miou_mean": round(float(np.mean(full_mious)), 4),
            "msym_mean": round(float(np.mean(full_msyms)), 4),
        },
        "summary_4poses_covisible_3d": {
            "ari_mean": round(float(np.mean(covis_aris)), 4),
            "ari_min": round(float(np.min(covis_aris)), 4),
            "miou_mean": round(float(np.mean(covis_mious)), 4),
            "msym_mean": round(float(np.mean(covis_msyms)), 4),
        },
        "f14_3d_cross_view_invariance": f14_3d_invariance,
        "view_count_3d_stability": view_stability,
        "poses": per_pose_report,
        "duration_s": round(time.perf_counter() - t0, 2),
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report

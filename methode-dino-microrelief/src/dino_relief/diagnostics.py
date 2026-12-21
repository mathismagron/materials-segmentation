"""Sonde diagnostique reproductible de separabilite des descripteurs (oracle-K / kNN, NON evaluatif).

Strictement distinct de la chaine de calibration/prediction (`verite_open_count == 0`). Sert uniquement a mesurer
la richesse intrinseque d'un espace de descripteurs sur les super-regions d'une scene (ex. `sneakers` d4).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.cluster import MiniBatchKMeans
from sklearn.neighbors import KNeighborsClassifier
from sklearn.preprocessing import StandardScaler

from dino_relief.clustering import l2_normalize_rows
from dino_relief.eval_metrics import load_ground_truth_pose, score_segmentation
from dino_relief.guard import assert_scene_allowed


def probe_feature_representations(
    packs_dir: Path,
    feats_dir: Path,
    *,
    scene_pack: str = "sneakers_d4",
    dataset: str = "martine",
    scene_name: str = "sneakers",
    tier: str = "d4",
    reg_mode: str = "geomicro",
    extra_feats_dir: Path | None = None,
) -> dict[str, Any]:
    """Diagnostic oracle-K (K = K_gt) et sonde kNN 80/20 sur les super-regions (a titre diagnostique uniquement)."""
    assert_scene_allowed(scene_name)
    pk = np.load(packs_dir / f"{scene_pack}.npz")
    gt, _ = load_ground_truth_pose(dataset, scene_name, tier=tier, pose=0)
    y0, y1, x0, x1 = (int(v) for v in pk["bbox_0"])
    gt_crop = gt[y0:y1, x0:x1]
    rmap = pk[f"reg_{reg_mode}_map"].astype(np.int32)
    mask_full = pk["mask_full_0"].astype(bool)
    n_r = int(pk[f"reg_{reg_mode}_n"])

    valid_px = (gt_crop > 0) & (gt_crop < 255) & (rmap >= 0)
    r_ids = rmap[valid_px]
    g_ids = gt_crop[valid_px]
    counts = np.zeros((n_r, int(g_ids.max()) + 1), dtype=np.int64)
    np.add.at(counts, (r_ids, g_ids), 1)
    gt_reg = counts.argmax(axis=1)
    has_gt = counts.sum(axis=1) > 0
    k_gt = int(len(np.unique(gt_reg[has_gt])))
    purity = float(counts.max(axis=1)[has_gt].sum() / max(counts[has_gt].sum(), 1))

    reps: dict[str, np.ndarray] = {}
    if f"reg_{reg_mode}_micro_stats" in pk:
        reps["micro_stats"] = StandardScaler().fit_transform(pk[f"reg_{reg_mode}_micro_stats"].astype(np.float32))
    if "spec_spec_mean" in pk and "spec_sat_rate" in pk:
        spec = np.nan_to_num(pk["spec_spec_mean"].reshape(n_r, -1), nan=0.0)
        reps["spec_only"] = StandardScaler().fit_transform(np.hstack([spec, pk["spec_sat_rate"]]))
    if "spec_rho_reg" in pk:
        reps["rho_color_ref"] = StandardScaler().fit_transform(pk["spec_rho_reg"].astype(np.float32))

    dino_p = feats_dir / f"{scene_pack}_dino.npz"
    if dino_p.exists():
        fd = np.load(dino_p)
        for vtag in ("v1", "v8"):
            for suf in ("multi", "last"):
                key = f"{vtag}_{reg_mode}_{suf}"
                if key in fd:
                    reps[f"zs_dino_{vtag}_{suf}"] = l2_normalize_rows(fd[key].astype(np.float32))

    wphc_p = feats_dir / f"{scene_pack}_wphc.npz"
    if wphc_p.exists():
        fw = np.load(wphc_p)
        for vtag in ("v1", "v8"):
            key = f"{vtag}_{reg_mode}_wphc"
            if key in fw:
                reps[f"wphc_{vtag}"] = StandardScaler().fit_transform(fw[key].astype(np.float32))

    if extra_feats_dir is not None and extra_feats_dir.exists():
        for tag in ("dora_dino", "scratch_cnn"):
            p_m = extra_feats_dir / f"{scene_pack}_{tag}.npz"
            if p_m.exists():
                fm = np.load(p_m)
                for vtag in ("v1", "v8"):
                    key = f"{vtag}_{reg_mode}_{tag}"
                    if key in fm:
                        reps[f"{tag}_{vtag}"] = l2_normalize_rows(fm[key].astype(np.float32))

    report: dict[str, Any] = {
        "note": "DIAGNOSTIC ORACLE-K ET kNN UNIQUEMENT (non evaluatif pour la selection de K).",
        "scene": scene_pack,
        "reg_mode": reg_mode,
        "n_regions": n_r,
        "superpixel_purity": round(purity, 5),
        "k_gt_pose0": k_gt,
        "representations": {},
    }

    rng = np.random.default_rng(0)
    idx = rng.permutation(int(has_gt.sum()))
    sp = int(0.8 * len(idx))
    yg = gt_reg[has_gt]

    for name, X in reps.items():
        X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
        Xg = X[has_gt]
        knn = KNeighborsClassifier(n_neighbors=15, metric="cosine")
        knn.fit(Xg[idx[:sp]], yg[idx[:sp]])
        acc = float((knn.predict(Xg[idx[sp:]]) == yg[idx[sp:]]).mean())

        km = MiniBatchKMeans(n_clusters=k_gt, random_state=0, n_init=5).fit(X)
        pred_crop = np.where(rmap >= 0, km.labels_[np.maximum(rmap, 0)], -1).astype(np.int32)
        pred_full = np.full(gt.shape, -1, dtype=np.int32)
        pred_full[y0:y1, x0:x1] = pred_crop
        sc = score_segmentation(pred_full, gt, mask_full)
        report["representations"][name] = {
            "knn_acc_80_20": round(acc, 4),
            "oracle_km_ari": round(sc["ari"], 4),
            "oracle_km_miou": round(sc["miou"], 4),
            "oracle_km_msym": round(sc["miou_sym"], 4),
        }
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Sonde diagnostique oracle-K / kNN")
    ap.add_argument("--packs-dir", type=Path, default=Path("runs/phase1/packs"))
    ap.add_argument("--feats-dir", type=Path, default=Path("runs/phase1/feats/zeroshot_feats"))
    ap.add_argument("--extra-feats-dir", type=Path, default=None)
    ap.add_argument("--out-json", type=Path, default=None)
    args = ap.parse_args()
    rep = probe_feature_representations(args.packs_dir, args.feats_dir, extra_feats_dir=args.extra_feats_dir)
    text = json.dumps(rep, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()

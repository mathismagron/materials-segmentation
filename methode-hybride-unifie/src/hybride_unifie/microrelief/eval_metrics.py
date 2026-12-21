# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Evaluation exacte via `donnees.evaluation` sur `gt_annote = (gt > 0) & (gt < 255)` (SANS filtre purete).

Regles respectees :
- `assert_scene_allowed(objet)` interdit toujours `plate`, `straw_hat` et les graines S30 `30001..30999`.
- `gt_annote = (gt > 0) & (gt < 255)` : exclut strictement le fond (0) et le label hors-maillage (255, notamment
  sur `sneakers` d4 qui comporte 16 classes annotees).
- `donnees.evaluation.f1_frontieres` appele sur `gt_annote` SANS `purete`.
- Verifie la couverture Q16 a 100 % sur le masque objet et rapporte `k_pred_total`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from donnees import evaluation as eval_socle
from hybride_unifie.microrelief.guard import assert_scene_allowed
from hybride_unifie.microrelief.io_scene import data_root


def load_ground_truth_pose(
    dataset: str,
    name: str,
    tier: str = "d8",
    pose: int = 0,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Lit `materiau.png` de `verite/` pour la notation uniquement (hors `AUDIT_GUARD`)."""
    assert_scene_allowed(name)
    base = data_root() / dataset / name / "verite"
    candidates = [base / tier / f"pose_{pose:02d}", base / f"pose_{pose:02d}"]
    folder = next((c for c in candidates if (c / "materiau.png").exists()), None)
    if folder is None:
        raise FileNotFoundError(f"Verite introuvable pour {dataset}/{name} ({tier}) pose {pose} dans {base}")
    gt = np.asarray(Image.open(folder / "materiau.png"))
    meta: dict[str, Any] = {"verite_dir": str(folder), "version": None}
    mat_json = base / "materiaux.json"
    if mat_json.is_file():
        info = json.loads(mat_json.read_text(encoding="utf-8"))
        meta["version"] = info.get("version")
    return gt, meta


def _sanitize_f1(res: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in res.items():
        if isinstance(v, float) and math.isnan(v):
            out[k] = None
        else:
            out[k] = v
    return out


def score_segmentation(
    pred_full: np.ndarray,
    gt_full: np.ndarray,
    mask_full: np.ndarray,
) -> dict[str, Any]:
    """Calcule ARI, mIoU hongrois, mIoU symetrique, F1 frontieres (tol 1 et 2), K et couverture Q16."""
    mask = np.asarray(mask_full, dtype=bool)
    pred = np.asarray(pred_full, dtype=np.int32)
    gt = np.asarray(gt_full, dtype=np.int32)

    if pred.shape != gt.shape or pred.shape != mask.shape:
        raise ValueError(f"Formes incompatibles : pred={pred.shape}, gt={gt.shape}, mask={mask.shape}")

    gt_annote = (gt > 0) & (gt < 255)
    cov_mask = float((pred[mask] >= 0).mean()) if mask.any() else 1.0
    cov_gt = float((pred[gt_annote] >= 0).mean()) if gt_annote.any() else 1.0

    p_sel = pred[gt_annote]
    g_sel = gt[gt_annote]
    if p_sel.size > 0:
        miou_h, per_cls, mapping = eval_socle.miou_hongrois(p_sel, g_sel)
        miou_s = float(eval_socle.miou_symetrique(p_sel, g_sel))
        ari_v = float(eval_socle.ari(p_sel, g_sel))
    else:
        miou_h, per_cls, mapping, miou_s, ari_v = 0.0, {}, {}, 0.0, 0.0

    f1_tol1 = _sanitize_f1(eval_socle.f1_frontieres(pred, gt, garder=gt_annote, tolerance=1))
    f1_tol2 = _sanitize_f1(eval_socle.f1_frontieres(pred, gt, garder=gt_annote, tolerance=2))

    k_pred_total = int(len(np.unique(pred[mask & (pred >= 0)]))) if mask.any() else 0
    k_pred_eval = int(len(np.unique(p_sel))) if p_sel.size else 0
    k_gt = int(len(np.unique(g_sel))) if g_sel.size else 0

    return {
        "ari": ari_v,
        "miou": float(miou_h),
        "miou_sym": miou_s,
        "k_pred_total": k_pred_total,
        "k_pred_eval": k_pred_eval,
        "k_gt": k_gt,
        "coverage_mask": cov_mask,
        "coverage_gt": cov_gt,
        "n_eval_pixels": int(p_sel.size),
        "n_excluded_255": int((gt == 255).sum()),
        "iou_per_class": {str(int(k)): float(v) for k, v in per_cls.items()},
        "hungarian_map": {str(int(k)): int(v) for k, v in mapping.items()},
        "f1_b1": f1_tol1,
        "f1_b2": f1_tol2,
    }

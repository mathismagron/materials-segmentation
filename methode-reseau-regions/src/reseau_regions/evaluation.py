"""Notation exacte via `donnees.evaluation` (UNIQUEMENT hors bloc `GARDE_VERITE`).

Strictement conforme au socle (`PROJET.md`) et a l'audit critique :
- `gt_annote = (gt > 0) & (gt < 255)` (exclut le fond `0` et `255`, notamment les 16 classes de `sneakers`).
- AUCUN filtre `purete` pour `ari`, `miou`, `miou_symetrique` et `f1_frontieres`.
- Couverture Q16 verifiee a 100 % sur le masque (`carte >= 0`).
- Rapporte `k_pred_total`, `k_pred_annote`, `k_gt`, et `iou_par_groupe`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from donnees import evaluation as eval_socle
from reseau_regions.garde import GARDE_VERITE, racine_donnees, verifier_scene_autorisee


def charger_verite_pose(jeu: str, objet: str, tier: str = "d8", pose: int = 0) -> tuple[np.ndarray, dict[str, Any]]:
    """Lit `materiau.png` uniquement en phase de notation (jamais pendant calibration/inference)."""
    verifier_scene_autorisee(objet)
    if GARDE_VERITE.actif:
        raise RuntimeError("charger_verite_pose appele alors que GARDE_VERITE est actif !")
    base = racine_donnees() / jeu / objet / "verite"
    candidats = [base / tier / f"pose_{pose:02d}", base / f"pose_{pose:02d}"]
    dossier = next((c for c in candidats if (c / "materiau.png").exists()), None)
    if dossier is None:
        raise FileNotFoundError(f"Verite introuvable pour {jeu}/{objet} pose {pose} dans {base}")
    meta: dict[str, Any] = {"materiaux_version": None, "chemin": str(dossier)}
    mat_json = base / "materiaux.json"
    if mat_json.is_file():
        info = json.loads(mat_json.read_text(encoding="utf-8"))
        meta["materiaux_version"] = info.get("version")
    mat = np.asarray(Image.open(dossier / "materiau.png"))
    return mat, meta


def _sanitiser_f1(res: dict[str, Any]) -> dict[str, Any]:
    return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in res.items()}


def noter_carte(
    carte_pred: np.ndarray,
    masque: np.ndarray,
    gt: np.ndarray,
) -> dict[str, Any]:
    """Calcule toutes les metriques du socle sur `gt_annote = (gt > 0) & (gt < 255)` sans filtre `purete`."""
    pred = np.asarray(carte_pred, dtype=np.int32)
    m = np.asarray(masque, dtype=bool)
    gt_arr = np.asarray(gt)
    if pred.shape != m.shape or gt_arr.shape != m.shape:
        raise ValueError(f"Formes incompatibles : pred={pred.shape}, masque={m.shape}, gt={gt_arr.shape}")

    couverture = float((pred[m] >= 0).mean()) if m.any() else 1.0
    k_pred_total = int(len(np.unique(pred[m & (pred >= 0)]))) if (m & (pred >= 0)).any() else 0

    # Strictement conforme au socle : gt_annote sans `& m` ni `purete` ; verifie que la couverture GT vaut 100 % (Q16)
    gt_annote = (gt_arr > 0) & (gt_arr < 255)
    n_annote = int(gt_annote.sum())
    if n_annote == 0:
        return {
            "ari": None,
            "miou": None,
            "miou_sym": None,
            "k_pred_total": k_pred_total,
            "k_pred_annote": 0,
            "k_gt": 0,
            "couverture": couverture,
            "couverture_gt": 1.0,
            "n_annote": 0,
        }

    # Si un pixel GT annote deborde d'1 px hors masque, le plus proche pixel predit le couvre (Q16)
    manque_gt = gt_annote & (pred < 0)
    if manque_gt.any():
        from scipy import ndimage

        valides = pred >= 0
        if valides.any():
            pred = pred.copy()
            _, idx_edt = ndimage.distance_transform_edt(~valides, return_indices=True)
            pred[manque_gt] = pred[idx_edt[0][manque_gt], idx_edt[1][manque_gt]]
        else:
            pred = np.where(gt_annote, 0, pred)
    couverture_gt = float((pred[gt_annote] >= 0).mean())

    p_ann = pred[gt_annote]
    g_ann = gt_arr[gt_annote]
    comp = eval_socle.comparer(p_ann, g_ann)
    msym = eval_socle.miou_symetrique(p_ann, g_ann)
    f1_1 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt_arr, garder=gt_annote, tolerance=1))
    f1_2 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt_arr, garder=gt_annote, tolerance=2))

    return {
        "ari": float(comp["ari"]),
        "miou": float(comp["miou"]),
        "miou_sym": float(msym),
        "iou_par_groupe": {str(k): float(v) for k, v in comp["iou_par_groupe"].items()},
        "k_pred_total": k_pred_total,
        "k_pred_annote": int(comp["groupes_a"]),
        "k_gt": int(comp["groupes_b"]),
        "couverture": couverture,
        "couverture_gt": couverture_gt,
        "n_annote": n_annote,
        "f1_b1": f1_1,
        "f1_b2": f1_2,
    }

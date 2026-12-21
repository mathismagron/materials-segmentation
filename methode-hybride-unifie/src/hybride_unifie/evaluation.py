"""Evaluation stricte via `donnees.evaluation` (protocole gelé du socle, sans filtre `purete`).

Regles appliquees :
- Toutes les metriques (`ari`, `miou`, `miou_symetrique`, `nmi`, `f1_frontieres` tol 1 et 2)
  sont calculees sur `gt_annote = (gt > 0) & (gt < 255)` (SANS filtrer par `purete.png`).
- Exclut strictement `255` (hors maillage) sur `sneakers` d4 (16 classes) et tous les objets.
- Couverture Q16 (`== 1.000`) et `k_pred_total` (sur 100 % du masque) toujours rapportes.
- `plate`, `straw_hat` et lot S30 strictement bloques par `verifier_scene_autorisee`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from donnees import evaluation as eval_socle
from hybride_unifie.cache import racine_donnees
from hybride_unifie.garde import verifier_scene_autorisee

CLASSES_CLES: dict[str, dict[str, str]] = {
    "s02c_bande": {"2": "bande"},
    "s06a_reflets": {"4": "acier", "5": "or"},
    "moka_pot": {"1": "alu", "2": "plastique", "3": "laiton"},
}


def nmi_score(a: np.ndarray, b: np.ndarray) -> float:
    table, _, _ = eval_socle.contingence(a, b)
    n = float(table.sum())
    if n <= 0:
        return 0.0
    p_ij = table / n
    p_i = p_ij.sum(axis=1)
    p_j = p_ij.sum(axis=0)
    h_i = float(-np.sum(p_i[p_i > 0] * np.log(p_i[p_i > 0])))
    h_j = float(-np.sum(p_j[p_j > 0] * np.log(p_j[p_j > 0])))
    if h_i <= 1e-12 and h_j <= 1e-12:
        return 1.0
    if h_i <= 1e-12 or h_j <= 1e-12:
        return 0.0
    nz = p_ij > 0
    exp = np.outer(p_i, p_j)
    mi = float(np.sum(p_ij[nz] * np.log(p_ij[nz] / np.maximum(exp[nz], 1e-30))))
    return float(np.clip(2.0 * mi / (h_i + h_j), 0.0, 1.0))


def _sanitiser_f1(res: dict[str, Any]) -> dict[str, Any]:
    return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in res.items()}


def charger_gt_pose(jeu: str, objet: str, tier: str = "d8", pose: int = 0) -> tuple[np.ndarray, dict[str, Any]]:
    """Charge `materiau.png` (notation uniquement, HORS `GARDE_VERITE`)."""
    verifier_scene_autorisee(objet)
    if objet in ("sphere_lambertian", "sphere_specular"):
        # Les spheres de calibration sont homogenes (1 seule classe sur tout le masque)
        cas = objet.split("_", 1)[1]
        z = np.load(racine_donnees() / "derived" / "spheres" / f"{cas}_d4" / f"vue_{pose:02d}.npz")
        sfm = json.loads(
            (racine_donnees() / "martine" / "calibration" / "spheres" / cas / "d1" / "sfm.json").read_text(encoding="utf-8")
        )
        intr = sfm["intrinsics"][0]
        h, w = int(intr["height"]) // 4, int(intr["width"]) // 4
        gt = np.zeros((h, w), dtype=np.uint8)
        x0, y0 = int(z["origine"][0]), int(z["origine"][1])
        m = z["masque"].astype(bool)
        gt[y0 : y0 + m.shape[0], x0 : x0 + m.shape[1]] = m.astype(np.uint8)
        return gt, {"materiaux_version": "sphere_homogene"}

    base = racine_donnees() / jeu / objet / "verite"
    candidats = [base / tier / f"pose_{pose:02d}", base / f"pose_{pose:02d}"]
    dossier = next((c for c in candidats if (c / "materiau.png").exists()), None)
    if dossier is None:
        raise FileNotFoundError(f"Verite introuvable pour {jeu}/{objet} ({tier}) pose {pose} dans {base}")
    meta: dict[str, Any] = {"materiaux_version": None}
    mat_json = base / "materiaux.json"
    if mat_json.is_file():
        meta["materiaux_version"] = json.loads(mat_json.read_text(encoding="utf-8")).get("version")
    gt = np.asarray(Image.open(dossier / "materiau.png"))
    return gt, meta


def evaluer_carte(
    carte_pred: np.ndarray,
    masque: np.ndarray,
    gt: np.ndarray,
    objet: str = "",
) -> dict[str, Any]:
    """Calcule toutes les metriques du socle sur `gt_annote = (gt > 0) & (gt < 255)` (SANS `purete`)."""
    pred = np.asarray(carte_pred, dtype=np.int32)
    m = np.asarray(masque, dtype=bool)
    gt_arr = np.asarray(gt)
    gt_annote = (gt_arr > 0) & (gt_arr < 255)
    n_annote = int(gt_annote.sum())

    # Verification couverture Q16 sur 100 % du masque et des pixels annotes
    couv_masque = float((pred[m] >= 0).mean()) if m.any() else 1.0
    couv_gt = float((pred[gt_annote] >= 0).mean()) if n_annote > 0 else 1.0
    k_pred_total = int(len(np.unique(pred[m & (pred >= 0)]))) if m.any() else 0

    eval_mask = gt_annote & (pred >= 0)
    a = pred[eval_mask]
    b = gt_arr[eval_mask]
    k_gt = int(len(np.unique(b))) if b.size else 0
    k_pred_gt = int(len(np.unique(a))) if a.size else 0

    miou, iou_par_groupe, appariement = eval_socle.miou_hongrois(a, b)
    msym = eval_socle.miou_symetrique(a, b)
    score_ari = eval_socle.ari(a, b)
    score_nmi = nmi_score(a, b)
    f1_1 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt_arr, garder=gt_annote, tolerance=1))
    f1_2 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt_arr, garder=gt_annote, tolerance=2))

    # IoU des classes cles nommees
    cles_iou: dict[str, float] = {}
    if objet in CLASSES_CLES:
        for cid_str, nom_cls in CLASSES_CLES[objet].items():
            cles_iou[nom_cls] = float(iou_par_groupe.get(int(cid_str), 0.0))

    return {
        "objet": objet,
        "ari": float(score_ari),
        "miou": float(miou),
        "msym": float(msym),
        "nmi": float(score_nmi),
        "f1_b1": f1_1["f1"],
        "f1_b2": f1_2["f1"],
        "densite_fausses_b1": f1_1["densite_fausses"],
        "k_pred_total": k_pred_total,
        "k_pred_gt": k_pred_gt,
        "k_gt": k_gt,
        "couverture_masque": couv_masque,
        "couverture_gt": couv_gt,
        "n_gt_hors_masque": int((gt_annote & (pred < 0)).sum()),
        "n_pixels_annote": n_annote,
        "n_exclus_255": int((gt_arr == 255).sum()),
        "iou_par_groupe": {str(k): float(v) for k, v in iou_par_groupe.items()},
        "classes_cles": cles_iou,
    }

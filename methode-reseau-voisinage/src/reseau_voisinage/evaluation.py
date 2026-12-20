"""Harnais d'evaluation et metriques scientifiques (PROJET.md et Blueprint 1).

Reutilise `donnees.evaluation` pour les metriques du socle (mIoU hongrois, ARI)
afin de garantir une coherence exacte entre methodes, avec repli autonome lorsque
le paquet `donnees` n'est pas installe (conteneur GPU distant).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import ndimage
from scipy.optimize import linear_sum_assignment
from scipy.stats import rankdata

from .types import GuardConfig, LABEL_C, LABEL_IGNORE, LABEL_J, LABEL_U

try:
    from donnees import evaluation as _donnees_eval
except ImportError:
    _donnees_eval = None


def compute_contingency(
    pred: np.ndarray,
    target: np.ndarray,
    weights: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Table de contingence (optionnellement ponderee par l'aire pour le 3D)."""
    pred_flat = np.asarray(pred).ravel()
    target_flat = np.asarray(target).ravel()
    if pred_flat.shape != target_flat.shape:
        raise ValueError(f"Formes incompatibles: {pred_flat.shape} vs {target_flat.shape}")
    if pred_flat.size == 0:
        return np.zeros((0, 0), dtype=np.float64), np.array([], dtype=np.int64), np.array([], dtype=np.int64)
    ia, inv_a = np.unique(pred_flat, return_inverse=True)
    ib, inv_b = np.unique(target_flat, return_inverse=True)
    if weights is None:
        table = np.zeros((len(ia), len(ib)), dtype=np.int64)
        np.add.at(table, (inv_a, inv_b), 1)
    else:
        w_flat = np.asarray(weights, dtype=np.float64).ravel()
        if w_flat.shape != pred_flat.shape:
            raise ValueError(f"Forme weights incompatible: {w_flat.shape} vs {pred_flat.shape}")
        table = np.zeros((len(ia), len(ib)), dtype=np.float64)
        np.add.at(table, (inv_a, inv_b), w_flat)
    return table, ia, ib


def hungarian_miou(
    pred: np.ndarray,
    target: np.ndarray,
    weights: np.ndarray | None = None,
) -> tuple[float, dict[int, float], dict[int, int]]:
    """mIoU apres appariement hongrois des groupes predits sur les groupes cibles."""
    if weights is None and _donnees_eval is not None and np.asarray(pred).size > 0:
        miou, per_group, mapping = _donnees_eval.miou_hongrois(np.asarray(pred).ravel(), np.asarray(target).ravel())
        return float(miou), {int(k): float(v) for k, v in per_group.items()}, {int(k): int(v) for k, v in mapping.items()}

    table, ia, ib = compute_contingency(pred, target, weights=weights)
    if table.size == 0:
        return 0.0, {}, {}
    union = table.sum(axis=1, keepdims=True) + table.sum(axis=0, keepdims=True) - table
    iou = table / np.maximum(union, 1e-12)
    rows, cols = linear_sum_assignment(-iou)
    per_target = np.zeros(len(ib), dtype=np.float64)
    per_target[cols] = iou[rows, cols]
    mapping = {int(ia[r]): int(ib[c]) for r, c in zip(rows, cols)}
    per_class = {int(ib[i]): float(per_target[i]) for i in range(len(ib))}
    return float(per_target.mean()), per_class, mapping


def adjusted_rand_index(pred: np.ndarray, target: np.ndarray) -> float:
    """Adjusted Rand Index (ARI), aligne sur `donnees.evaluation.ari`."""
    if _donnees_eval is not None and np.asarray(pred).size > 1:
        return float(_donnees_eval.ari(np.asarray(pred).ravel(), np.asarray(target).ravel()))

    table, _, _ = compute_contingency(pred, target)
    n = int(table.sum())
    if n <= 1:
        return 1.0
    comb2 = lambda x: float(np.sum(x * (x - 1) / 2.0))
    sum_comb = comb2(table)
    sum_a = comb2(table.sum(axis=1))
    sum_b = comb2(table.sum(axis=0))
    total_pairs = n * (n - 1) / 2.0
    expected = sum_a * sum_b / max(total_pairs, 1.0)
    max_idx = 0.5 * (sum_a + sum_b)
    denom = max_idx - expected
    if abs(denom) < 1e-12:
        return 1.0 if abs(sum_comb - expected) < 1e-12 else 0.0
    return float((sum_comb - expected) / denom)


def normalized_mutual_info(
    pred: np.ndarray,
    target: np.ndarray,
    weights: np.ndarray | None = None,
) -> float:
    """Normalized Mutual Information (NMI, moyenne arithmetique des entropies)."""
    table, _, _ = compute_contingency(pred, target, weights=weights)
    n = float(table.sum())
    if n <= 0:
        return 0.0
    p_ij = table / n
    p_i = p_ij.sum(axis=1)
    p_j = p_ij.sum(axis=0)

    nz_i = p_i > 0
    nz_j = p_j > 0
    h_i = float(-np.sum(p_i[nz_i] * np.log(p_i[nz_i])))
    h_j = float(-np.sum(p_j[nz_j] * np.log(p_j[nz_j])))

    if h_i <= 1e-12 and h_j <= 1e-12:
        return 1.0
    if h_i <= 1e-12 or h_j <= 1e-12:
        return 0.0

    nz = p_ij > 0
    expected = np.outer(p_i, p_j)
    mi = float(np.sum(p_ij[nz] * np.log(p_ij[nz] / np.maximum(expected[nz], 1e-30))))
    return float(np.clip(2.0 * mi / (h_i + h_j), 0.0, 1.0))


def _extract_boundary_mask(labels_2d: np.ndarray, valid_mask: np.ndarray | None = None) -> np.ndarray:
    """Pixels situes sur une transition 4-voisine (epaisseur 1 pixel, cote haut/gauche)."""
    arr = np.asarray(labels_2d)
    if arr.ndim != 2:
        raise ValueError(f"Attendu un tableau 2D pour boundary_f1, recu {arr.shape}")
    h, w = arr.shape
    bmask = np.zeros((h, w), dtype=bool)
    vmask = np.ones((h, w), dtype=bool) if valid_mask is None else np.asarray(valid_mask, dtype=bool)

    if h > 1:
        diff_v = (arr[1:, :] != arr[:-1, :]) & vmask[1:, :] & vmask[:-1, :]
        bmask[:-1, :] |= diff_v
    if w > 1:
        diff_h = (arr[:, 1:] != arr[:, :-1]) & vmask[:, 1:] & vmask[:, :-1]
        bmask[:, :-1] |= diff_h
    return bmask


def boundary_f1(
    pred_2d: np.ndarray,
    target_2d: np.ndarray,
    valid_mask: np.ndarray | None = None,
    tolerance_px: int = 1,
) -> dict[str, float]:
    """F-score sur les frontieres 2D (epaisseur 1 px) avec tolerance de `tolerance_px` pixels."""
    b_pred = _extract_boundary_mask(pred_2d, valid_mask)
    b_true = _extract_boundary_mask(target_2d, valid_mask)
    n_pred = int(b_pred.sum())
    n_true = int(b_true.sum())
    if n_pred == 0 and n_true == 0:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "n_pred": 0, "n_true": 0}
    if n_pred == 0 or n_true == 0:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0, "n_pred": n_pred, "n_true": n_true}

    if tolerance_px > 0:
        struct = ndimage.generate_binary_structure(2, 2)
        dil_true = ndimage.binary_dilation(b_true, structure=struct, iterations=tolerance_px)
        dil_pred = ndimage.binary_dilation(b_pred, structure=struct, iterations=tolerance_px)
    else:
        dil_true = b_true
        dil_pred = b_pred

    prec = float((b_pred & dil_true).sum() / n_pred)
    rec = float((b_true & dil_pred).sum() / n_true)
    f1 = 2.0 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
    return {"precision": prec, "recall": rec, "f1": float(f1), "n_pred": n_pred, "n_true": n_true}


def evaluate_segmentation(
    pred: np.ndarray,
    target: np.ndarray,
    valid_mask: np.ndarray | None = None,
    weights: np.ndarray | None = None,
    boundary_tol_px: int = 1,
) -> dict[str, Any]:
    """Ensemble complet des metriques du socle (mIoU hongrois, ARI, NMI, boundary F1, K)."""
    pred_arr = np.asarray(pred)
    target_arr = np.asarray(target)
    if valid_mask is not None:
        vmask = np.asarray(valid_mask, dtype=bool)
        p_sel = pred_arr[vmask]
        t_sel = target_arr[vmask]
        w_sel = np.asarray(weights, dtype=np.float64)[vmask] if weights is not None else None
    else:
        vmask = None
        p_sel = pred_arr.ravel()
        t_sel = target_arr.ravel()
        w_sel = np.asarray(weights, dtype=np.float64).ravel() if weights is not None else None

    miou, per_class, mapping = hungarian_miou(p_sel, t_sel, weights=w_sel)
    ari = adjusted_rand_index(p_sel, t_sel)
    nmi = normalized_mutual_info(p_sel, t_sel, weights=w_sel)
    k_pred = int(len(np.unique(p_sel))) if p_sel.size > 0 else 0
    k_true = int(len(np.unique(t_sel))) if t_sel.size > 0 else 0

    out: dict[str, Any] = {
        "miou": miou,
        "ari": ari,
        "nmi": nmi,
        "k_pred": k_pred,
        "k_true": k_true,
        "k_diff": int(k_pred - k_true),
        "k_abs_err": int(abs(k_pred - k_true)),
        "iou_per_class": per_class,
        "mapping": mapping,
        "n_valid": int(p_sel.size),
    }
    if pred_arr.ndim == 2 and target_arr.ndim == 2:
        out["boundary"] = boundary_f1(pred_arr, target_arr, valid_mask=vmask, tolerance_px=boundary_tol_px)
    return out


def evaluate_recoloration_stability(
    labels_orig: np.ndarray,
    labels_recol: np.ndarray,
    valid_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compare deux segmentations de jumeaux recolories (robustesse a l'albedo)."""
    res = evaluate_segmentation(labels_recol, labels_orig, valid_mask=valid_mask)
    return {
        "k_orig": res["k_true"],
        "k_recol": res["k_pred"],
        "k_identical": bool(res["k_pred"] == res["k_true"]),
        "ari_twins": res["ari"],
        "miou_twins": res["miou"],
        "nmi_twins": res["nmi"],
    }


def binary_roc_auc(scores: np.ndarray, y_true: np.ndarray) -> float:
    """ROC-AUC exacte par rangs moyens (leve si des scores non finis sont presents)."""
    s = np.asarray(scores, dtype=np.float64).ravel()
    y = np.asarray(y_true, dtype=bool).ravel()
    if s.shape != y.shape:
        raise ValueError(f"Formes incompatibles: {s.shape} vs {y.shape}")
    non_finite = int((~np.isfinite(s)).sum())
    if non_finite > 0:
        return float("nan")
    n_pos = int(y.sum())
    n_neg = int((~y).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ranks = rankdata(s)
    sum_pos_ranks = float(ranks[y].sum())
    auc = (sum_pos_ranks - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return float(np.clip(auc, 0.0, 1.0))


def expected_calibration_error(
    probs: np.ndarray, labels: np.ndarray, n_bins: int = 10
) -> float:
    """Expected Calibration Error (ECE) multi-classes sur etiquettes non ignorees."""
    p = np.asarray(probs, dtype=np.float64)
    y = np.asarray(labels, dtype=np.int64).ravel()
    if p.ndim != 2 or p.shape[0] != y.shape[0]:
        raise ValueError(f"Formes attendues (N, C) et (N,), recu {p.shape} et {y.shape}")
    keep = y != LABEL_IGNORE
    p, y = p[keep], y[keep]
    if y.size == 0 or not np.isfinite(p).all():
        return float("nan")
    conf = p.max(axis=1)
    pred = p.argmax(axis=1)
    acc = (pred == y).astype(np.float64)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = float(y.size)
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        in_bin = (conf >= lo) & (conf <= hi if i == n_bins - 1 else conf < hi)
        cnt = int(in_bin.sum())
        if cnt > 0:
            ece += (cnt / n) * abs(float(acc[in_bin].mean()) - float(conf[in_bin].mean()))
    return float(ece)


def evaluate_jcu_metrics(
    probs_jcu: np.ndarray,
    labels: np.ndarray,
    guard_cfg: GuardConfig | None = None,
) -> dict[str, Any]:
    """Resume les performances de la tete d'arete (J, C, U), aligne sur les seuils de certification."""
    cfg = guard_cfg or GuardConfig()
    p = np.asarray(probs_jcu, dtype=np.float64).reshape(-1, 3)
    y = np.asarray(labels, dtype=np.int64).ravel()
    keep = y != LABEL_IGNORE
    p_k, y_k = p[keep], y[keep]
    n_non_finite = int((~np.isfinite(p_k)).any(axis=1).sum())
    if y_k.size == 0:
        return {"n_eval": 0, "n_non_finite": n_non_finite, "accuracy": float("nan"), "ece": float("nan")}

    pred = p_k.argmax(axis=1)
    acc = float((pred == y_k).mean())
    ece = expected_calibration_error(p_k, y_k)

    per_class: dict[str, dict[str, float]] = {}
    for cls_id, name in ((LABEL_J, "J"), (LABEL_C, "C"), (LABEL_U, "U")):
        gt_c = y_k == cls_id
        pr_c = pred == cls_id
        tp = int((gt_c & pr_c).sum())
        prec = float(tp / max(int(pr_c.sum()), 1))
        rec = float(tp / max(int(gt_c.sum()), 1))
        f1 = 2.0 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
        per_class[name] = {
            "count": int(gt_c.sum()),
            "precision": prec,
            "recall": rec,
            "f1": float(f1),
        }

    # AUC J vs C sur les aretes J ou C
    jc_mask = (y_k == LABEL_J) | (y_k == LABEL_C)
    if jc_mask.any():
        p_jc = p_k[jc_mask]
        score_j = p_jc[:, LABEL_J] / np.maximum(p_jc[:, LABEL_J] + p_jc[:, LABEL_C], 1e-8)
        auc_j_vs_c = binary_roc_auc(score_j, y_k[jc_mask] == LABEL_J)
    else:
        auc_j_vs_c = float("nan")

    # Condition de certification de la garde : p_J >= tau_j et p_U <= tau_u
    certifiable = (p_k[:, LABEL_J] >= cfg.tau_j) & (p_k[:, LABEL_U] <= cfg.tau_u)

    # Test T3 (bande aveugle U) : taux de faux J/C haute confiance ET taux de fausses certifications
    u_mask = y_k == LABEL_U
    if u_mask.any():
        p_u_gt = p_k[u_mask]
        false_jc_high_conf = float(
            ((p_u_gt[:, LABEL_J] > 0.90) | (p_u_gt[:, LABEL_C] > 0.90)).mean()
        )
        false_cert_on_u = float(certifiable[u_mask].mean())
    else:
        false_jc_high_conf = float("nan")
        false_cert_on_u = float("nan")

    # Test T2 (imprimes vernis / trame noir-blanc C) : faux J argmax ET fausses certifications
    c_mask = y_k == LABEL_C
    if c_mask.any():
        false_j_on_c = float((pred[c_mask] == LABEL_J).mean())
        false_cert_on_c = float(certifiable[c_mask].mean())
    else:
        false_j_on_c = float("nan")
        false_cert_on_c = float("nan")

    return {
        "n_eval": int(y_k.size),
        "n_non_finite": n_non_finite,
        "accuracy": acc,
        "ece": ece,
        "auc_j_vs_c": auc_j_vs_c,
        "false_j_on_c": false_j_on_c,
        "false_cert_on_c": false_cert_on_c,
        "false_jc_high_conf_on_u": false_jc_high_conf,
        "false_cert_on_u": false_cert_on_u,
        "mean_p_u": float(p_k[:, LABEL_U].mean()),
        "per_class": per_class,
    }

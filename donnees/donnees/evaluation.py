"""Comparaison de deux segmentations dont les étiquettes sont arbitraires (`PROJET.md`, « Évaluation »).

Les deux entrées sont des tableaux d'étiquettes de même forme. On ne compte que les positions de `garder`.
La seconde entrée est la vérité : ses positions à 255 (non couvertes par le maillage, ou de matière incertaine) ne
comptent jamais, même si l'appelant a oublié de les écarter.
"""

import numpy as np
from scipy import ndimage
from scipy.optimize import linear_sum_assignment

from .labels import NON_COUVERT


def contingence(a, b):
    a, b = np.ravel(a), np.ravel(b)
    note = b != NON_COUVERT
    if not note.all():
        a, b = a[note], b[note]
    ia, a = np.unique(a, return_inverse=True)
    ib, b = np.unique(b, return_inverse=True)
    table = np.zeros((len(ia), len(ib)), np.int64)
    np.add.at(table, (a, b), 1)
    return table, ia, ib


def miou_hongrois(a, b):
    """mIoU après appariement hongrois des groupes de `a` sur ceux de `b`, moyenné sur les groupes de `b`.

    Un groupe de `b` sans partenaire compte pour 0. Rend aussi l'IoU de chaque groupe de `b` et l'appariement.
    """
    table, ia, ib = contingence(a, b)
    union = table.sum(1, keepdims=True) + table.sum(0, keepdims=True) - table
    iou = table / np.maximum(union, 1)
    lignes, colonnes = linear_sum_assignment(-iou)
    par_groupe = np.zeros(len(ib))
    par_groupe[colonnes] = iou[lignes, colonnes]
    return float(par_groupe.mean()), dict(zip(ib.tolist(), par_groupe.tolist())), dict(zip(ia[lignes].tolist(), ib[colonnes].tolist()))


def miou_symetrique(a, b):
    """Somme des IoU appariées divisée par le plus grand des deux nombres de groupes (`max(K_a, K_b)`)."""
    table, ia, ib = contingence(a, b)
    if table.size == 0:
        return 0.0
    union = table.sum(1, keepdims=True) + table.sum(0, keepdims=True) - table
    iou = table / np.maximum(union, 1)
    lignes, colonnes = linear_sum_assignment(-iou)
    return float(iou[lignes, colonnes].sum() / max(len(ia), len(ib), 1))


def ari(a, b):
    table, _, _ = contingence(a, b)
    paires = lambda x: (x * (x - 1) / 2).sum()
    n = table.sum()
    somme, sa, sb = paires(table), paires(table.sum(1)), paires(table.sum(0))
    attendu = sa * sb / max(n * (n - 1) / 2, 1)
    maximum = (sa + sb) / 2
    return float((somme - attendu) / (maximum - attendu)) if maximum != attendu else 1.0


def _transitions_4(etiquettes, garder):
    """Masque des pixels portant une transition 4-voisine à l'intérieur de `garder`, et nombre d'arêtes valides."""
    arr = np.asarray(etiquettes)
    if arr.ndim != 2:
        raise ValueError(f"Attendu un tableau 2D pour f1_frontieres, reçu {arr.shape}")
    h, w = arr.shape
    m = np.ones((h, w), dtype=bool) if garder is None else np.asarray(garder, dtype=bool)
    if m.shape != (h, w):
        raise ValueError(f"Formes incompatibles entre étiquettes {arr.shape} et masque {m.shape}")
    b = np.zeros((h, w), dtype=bool)
    n_aretes = 0
    if h > 1:
        ok_v = m[1:, :] & m[:-1, :]
        n_aretes += int(ok_v.sum())
        b[:-1, :] |= (arr[1:, :] != arr[:-1, :]) & ok_v
    if w > 1:
        ok_h = m[:, 1:] & m[:, :-1]
        n_aretes += int(ok_h.sum())
        b[:, :-1] |= (arr[:, 1:] != arr[:, :-1]) & ok_h
    return b, n_aretes


def f1_frontieres(a, b, garder=None, tolerance=1):
    """F-score sur les frontières 2D entre matériaux avec tolérance de `tolerance` pixels (voisins 8-connexes).

    `garder` doit couvrir les pixels annotés (hors fond et hors 255) sans appliquer le masque de pureté 3 × 3, qui
    efface les transitions adjacentes. Si la vérité `b` ne comporte aucune frontière interne (`n_vrai == 0`), les
    scores `precision`, `rappel` et `f1` valent `NaN` (non applicables) et `densite_fausses` mesure les fausses
    frontières prédites par arête valide.
    """
    note = np.asarray(b) != NON_COUVERT
    if not note.all():
        garder = note if garder is None else np.asarray(garder, dtype=bool) & note
    b_pred, n_aretes = _transitions_4(a, garder)
    b_vrai, _ = _transitions_4(b, garder)
    n_pred = int(b_pred.sum())
    n_vrai = int(b_vrai.sum())
    if n_vrai == 0:
        densite = float(n_pred / n_aretes) if n_aretes > 0 else float("nan")
        return {
            "precision": float("nan"),
            "rappel": float("nan"),
            "f1": float("nan"),
            "n_pred": n_pred,
            "n_vrai": 0,
            "densite_fausses": densite,
        }
    if n_pred == 0:
        return {
            "precision": 0.0,
            "rappel": 0.0,
            "f1": 0.0,
            "n_pred": 0,
            "n_vrai": n_vrai,
            "densite_fausses": 0.0,
        }
    if tolerance > 0:
        struct = ndimage.generate_binary_structure(2, 2)
        dil_vrai = ndimage.binary_dilation(b_vrai, structure=struct, iterations=int(tolerance))
        dil_pred = ndimage.binary_dilation(b_pred, structure=struct, iterations=int(tolerance))
    else:
        dil_vrai = b_vrai
        dil_pred = b_pred
    prec = float((b_pred & dil_vrai).sum() / n_pred)
    rec = float((b_vrai & dil_pred).sum() / n_vrai)
    f1 = float(2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    fausses = int((b_pred & ~dil_vrai).sum())
    return {
        "precision": prec,
        "rappel": rec,
        "f1": f1,
        "n_pred": n_pred,
        "n_vrai": n_vrai,
        "densite_fausses": float(fausses / n_aretes) if n_aretes > 0 else 0.0,
    }


def comparer(a, b, garder=None):
    if garder is not None:
        a, b = a[garder], b[garder]
    a, b = np.ravel(a), np.ravel(b)
    note = b != NON_COUVERT
    a, b = a[note], b[note]
    miou, par_groupe, appariement = miou_hongrois(a, b)
    return {"miou": miou, "ari": ari(a, b), "iou_par_groupe": par_groupe, "appariement": appariement,
            "n": int(a.size), "groupes_a": int(len(np.unique(a))), "groupes_b": int(len(np.unique(b)))}

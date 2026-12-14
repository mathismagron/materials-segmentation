"""Comparaison de deux segmentations dont les étiquettes sont arbitraires (`PROJET.md`, « Évaluation »).

Les deux entrées sont des tableaux d'étiquettes de même forme. On ne compte que les positions de `garder`.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment


def contingence(a, b):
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


def ari(a, b):
    table, _, _ = contingence(a, b)
    paires = lambda x: (x * (x - 1) / 2).sum()
    n = table.sum()
    somme, sa, sb = paires(table), paires(table.sum(1)), paires(table.sum(0))
    attendu = sa * sb / max(n * (n - 1) / 2, 1)
    maximum = (sa + sb) / 2
    return float((somme - attendu) / (maximum - attendu)) if maximum != attendu else 1.0


def comparer(a, b, garder=None):
    if garder is not None:
        a, b = a[garder], b[garder]
    a, b = np.ravel(a), np.ravel(b)
    miou, par_groupe, appariement = miou_hongrois(a, b)
    return {"miou": miou, "ari": ari(a, b), "iou_par_groupe": par_groupe, "appariement": appariement,
            "n": int(a.size), "groupes_a": int(len(np.unique(a))), "groupes_b": int(len(np.unique(b)))}

"""Operateur biharmonique plaque mince a noyau affine exact sur graphe de surfels 3D.

Implemente la penalite plaque mince :
    E_biharm(u | pi) = 0.5 * lambda_biharm * sum_i (1 / m_i) * ((L_aff(pi) u)_i)^2

Proprietes mathematiques :
- `L_aff` soustrait a chaque surfel `i` le gradient tangent local ajuste aux moindres carres
  ponderes sur le voisinage de `i` (resolution 2x2 fermee analytique, ZERO `eigvalsh` cuSOLVER).
- Sur toute rampe affine `u(x) = a + g . x` (jusqu'aux bords du maillage ou d'une region),
  `L_aff u == 0` a la precision machine (~1e-6 en fp32, ~1e-15 en fp64).
- Sur des veines lisses de rugosite (`s06b`, echelle 12-25 mm), l'energie est faible,
  tandis que sur une marche franche (`s03`, `s01`) ou une bande etroite (`s02c`), la courbure
  explose, favorisant la coupure de frontiere.
"""

from __future__ import annotations

import numpy as np
import torch


def construire_repere_tangent(normales: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Construit une base orthonormee tangente `(t1, t2)` pour chaque normale `[R, 3]`."""
    n = np.asarray(normales, dtype=np.float64)
    n = n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)
    ref = np.where(np.abs(n[:, :1]) < 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    t1 = ref - (ref * n).sum(axis=1, keepdims=True) * n
    t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1e-12)
    t2 = np.cross(n, t1)
    return t1, t2


def construire_voisinage_biharmonique(
    centres_3d: np.ndarray,
    normales: np.ndarray,
    aretes: np.ndarray,
    longueurs_aretes: np.ndarray,
    max_voisins: int = 12,
    inclure_anneau_2: bool = True,
) -> dict[str, np.ndarray]:
    """Precalcule les tables fixes de voisinage tangent `[R, K_max]` pour `L_aff` vectorise GPU.

    En stockant jusqu'a `max_voisins` voisins par surfel (1-anneau + 2-anneau le plus proche),
    le calcul dynamique de `L_aff(pi) u` avec ponderation de frontiere `omega_ij(pi)` se fait
    en PyTorch pur par formules 2x2 fermees (zero boucle Python, zero `eigvalsh`).
    """
    pts = np.asarray(centres_3d, dtype=np.float64)
    nrm = np.asarray(normales, dtype=np.float64)
    edges = np.asarray(aretes, dtype=np.int64).reshape(-1, 2)
    lens = np.asarray(longueurs_aretes, dtype=np.float64).reshape(-1)
    r = len(pts)

    adj1: list[dict[int, float]] = [dict() for _ in range(r)]
    for (u, v), w_l in zip(edges, lens):
        ui, vi = int(u), int(v)
        if ui == vi:
            continue
        dist = float(np.linalg.norm(pts[ui] - pts[vi]))
        # Poids cotangent-like : longueur de frontiere / distance 3D
        w = float(max(w_l, 1.0)) / max(dist, 0.25)
        adj1[ui][vi] = max(adj1[ui].get(vi, 0.0), w)
        adj1[vi][ui] = max(adj1[vi].get(ui, 0.0), w)

    t1, t2 = construire_repere_tangent(nrm)

    nbr_idx = np.zeros((r, max_voisins), dtype=np.int64)
    nbr_w = np.zeros((r, max_voisins), dtype=np.float32)
    nbr_dx = np.zeros((r, max_voisins, 2), dtype=np.float32)
    nbr_valid = np.zeros((r, max_voisins), dtype=bool)
    nbr_ring1 = np.zeros((r, max_voisins), dtype=bool)

    for i in range(r):
        cand: dict[int, tuple[float, bool]] = {}
        for j, w1 in adj1[i].items():
            cand[j] = (w1, True)
        if inclure_anneau_2 and len(cand) < max_voisins:
            for j in list(adj1[i].keys()):
                for k in adj1[j].keys():
                    if k == i or k in cand:
                        continue
                    dist = float(np.linalg.norm(pts[i] - pts[k]))
                    cand[k] = (0.35 / max(dist, 0.5), False)
        if not cand:
            continue
        # Garder d'abord les voisins 1-anneau, puis les 2-anneau les plus proches
        items = sorted(
            cand.items(),
            key=lambda kv: (0 if kv[1][1] else 1, float(np.linalg.norm(pts[i] - pts[kv[0]]))),
        )[:max_voisins]
        for slot, (j, (w_ij, is_r1)) in enumerate(items):
            diff = pts[j] - pts[i]
            p_x = float(np.dot(diff, t1[i]))
            p_y = float(np.dot(diff, t2[i]))
            nbr_idx[i, slot] = j
            nbr_w[i, slot] = w_ij
            nbr_dx[i, slot, 0] = p_x
            nbr_dx[i, slot, 1] = p_y
            nbr_valid[i, slot] = True
            nbr_ring1[i, slot] = is_r1

    return {
        "nbr_idx": nbr_idx,
        "nbr_w": nbr_w,
        "nbr_dx": nbr_dx,
        "nbr_valid": nbr_valid,
        "nbr_ring1": nbr_ring1,
    }


def appliquer_laplacien_affine(
    u: torch.Tensor,
    nbr_idx: torch.Tensor,
    nbr_w: torch.Tensor,
    nbr_dx: torch.Tensor,
    nbr_valid: torch.Tensor,
    omega_edge: torch.Tensor | None = None,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Calcule `(L_aff u)_i` et le masque `rang2_i` par formule 2x2 fermee (sans `eigvalsh`).

    Parametres
    ----------
    u : [R]
    nbr_idx : [R, K] long
    nbr_w : [R, K] float
    nbr_dx : [R, K, 2] float (deplacements tangents en mm)
    nbr_valid : [R, K] bool
    omega_edge : [R, K] float optionnel in [0, 1] (attenuation aux frontieres de classes)

    Renvoie
    -------
    lu : [R] laplacien affine normalise (en unites de courbure mm^-2 si poids divises par sum_w_r2)
    rang2 : [R] bool (vrai si le voisinage tangent couvre 2 directions independantes)
    """
    w = nbr_w * nbr_valid.to(nbr_w.dtype)
    if omega_edge is not None:
        w = w * omega_edge

    u_nbr = u[nbr_idx]  # [R, K]
    du = u_nbr - u.unsqueeze(1)  # [R, K]

    px = nbr_dx[:, :, 0]  # [R, K]
    py = nbr_dx[:, :, 1]  # [R, K]

    # Systeme normal 2x2 symetrique : A = sum_j w_j dx_j dx_j^T, b = sum_j w_j dx_j du_j
    a00 = (w * px * px).sum(dim=1)
    a01 = (w * px * py).sum(dim=1)
    a11 = (w * py * py).sum(dim=1)
    b0 = (w * px * du).sum(dim=1)
    b1 = (w * py * du).sum(dim=1)

    det = a00 * a11 - a01 * a01
    trace = a00 + a11
    rang2 = det > (1e-6 * trace * trace + 1e-12)
    inv_det = torch.where(rang2, 1.0 / torch.where(rang2, det, torch.ones_like(det)), torch.zeros_like(det))

    g0 = (a11 * b0 - a01 * b1) * inv_det
    g1 = (-a01 * b0 + a00 * b1) * inv_det

    # Residu apres retrait du plan tangent local : exactement 0 sur toute rampe affine !
    res = du - (g0.unsqueeze(1) * px + g1.unsqueeze(1) * py)

    # Normalisation par moment d'ordre 2 (donne directement une estimation de 0.5 * Laplacien en mm^-2)
    denom = (w * (px * px + py * py)).sum(dim=1).clamp_min(1e-6)
    lu = torch.where(rang2, 2.0 * (w * res).sum(dim=1) / denom, torch.zeros_like(u))
    return lu, rang2


def energie_biharmonique(
    u: torch.Tensor,
    areas_mm2: torch.Tensor,
    nbr_idx: torch.Tensor,
    nbr_w: torch.Tensor,
    nbr_dx: torch.Tensor,
    nbr_valid: torch.Tensor,
    pi: torch.Tensor | None = None,
    labels_durs: torch.Tensor | None = None,
    sigma_pi: float = 0.25,
    ell_u_mm: float = 3.0,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Calcule l'energie biharmonique plaque mince adimensionnelle et la courbure `|lu|`.

    - Si `labels_durs [R]` est donne, coupe exactement les aretes entre classes distinctes (`omega = 0`).
    - Sinon, si `pi [R, K]` est donne, pondere doucement par `exp(-||pi_i - pi_j||_1^2 / (4 sigma_pi^2))`.
    - `kappa_i = (ell_u_mm^2) * (L_aff u)_i` est une courbure adimensionnelle : ~0 sur toute rampe
      affine, faible sur veines lisses (`s06b`, 12-25 mm), elevee sur marches franches (`s03`, `s02c`).
    - Renvoie `(energie_moyenne_par_aire, lu_abs)` : `0.5 * sum_i (area_i / area_tot) * kappa_i^2`,
      d'ordre O(1) et strictement independant du nombre de surfels.
    """
    omega: torch.Tensor | None = None
    if labels_durs is not None:
        omega = (labels_durs[nbr_idx] == labels_durs.unsqueeze(1)).to(u.dtype)
    elif pi is not None:
        diff_l1 = (pi[nbr_idx] - pi.unsqueeze(1)).abs().sum(dim=-1)  # [R, K_nbr]
        omega = torch.exp(-(diff_l1 * diff_l1) / (4.0 * sigma_pi * sigma_pi))

    lu, _ = appliquer_laplacien_affine(u, nbr_idx, nbr_w, nbr_dx, nbr_valid, omega_edge=omega)
    kappa = (ell_u_mm * ell_u_mm) * lu
    area_tot = areas_mm2.sum().clamp_min(1e-6)
    energie = 0.5 * ((areas_mm2 / area_tot) * (kappa * kappa)).sum()
    return energie, lu

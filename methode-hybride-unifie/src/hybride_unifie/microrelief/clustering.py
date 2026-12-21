# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Clustering hierarchique RAG + aglomeratif non local et calibration de K sur temoins homogenes (P4, Q16).

Principe scientifique (ZERO reglage sur sneakers ni sur les 6 scenes d'eval) :
1. Lissage local doux sur le graphe RAG 3D (ou fusion locale des super-regions quasi-identiques).
2. Regroupement aglomeratif pondere par l'aire (Ward / moyenne ponderee en distance cosinus/euclidienne sur
   descripteurs normalises L2 sans re-centrage ni blanchiment par objet).
3. Calibration de `tau_glob` EXCLUSIVEMENT sur les objets homogenes hors banc (`rock`, spheres de calibration,
   coupons synthetiques plats vernis et tissage uniforme) via la hauteur maximale de fusion macro `h_2` entre les
   deux plus grands sous-groupes de chaque objet homogene, multipliee par une marge de securite `safety_factor`.
4. Couverture 100 % sur le masque objet (Q16) et absorption des micro-fragments (< min_area_frac).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import pdist


def l2_normalize_rows(x: np.ndarray, eps: float = 1e-8) -> np.ndarray:
    arr = np.asarray(x, dtype=np.float64)
    nrm = np.linalg.norm(arr, axis=-1, keepdims=True)
    return arr / np.maximum(nrm, eps)


def fit_null_subspace_whitener(
    null_mats: list[np.ndarray],
    *,
    lam: float = 1.0e-2,
) -> tuple[np.ndarray, np.ndarray]:
    """Estime le blanchisseur de sous-espace nul `W = sqrt(lam) * (Sigma_null + lam I)^{-1/2}`.

    STRICTEMENT sans fuite : estime uniquement sur les deviations intra-objet `(X_o - mu_o)` de temoins homogenes
    externes (hors scenes d'evaluation et hors `rock` pour laisser `rock` 100 % hors-echantillon lors de la calibration!).
    Amortit uniquement les axes de derive macro-geometrique/courbure/imprime, avec un gain egal a 1,0 sur les axes
    orthogonaux de micro-relief.
    """
    if not null_mats:
        raise ValueError("Au moins un temoin homogene est requis pour estimer le blanchisseur nul.")
    centered = [np.asarray(x, dtype=np.float64) - np.asarray(x, dtype=np.float64).mean(axis=0, keepdims=True) for x in null_mats]
    xc = np.vstack(centered)
    n = max(len(xc), 1)
    _, s, vt = np.linalg.svd(xc / np.sqrt(float(n)), full_matrices=False)
    eig = s * s
    gain = np.sqrt(float(lam) / (eig + float(lam)))
    return vt.astype(np.float64), gain.astype(np.float64)


def apply_null_subspace_whitener(
    x: np.ndarray,
    vt: np.ndarray,
    gain: np.ndarray,
) -> np.ndarray:
    """Applique `x -> L2Norm(x + (x @ V) @ diag(gain - 1) @ V^T)` en complexite O(N * r * D)."""
    x64 = np.asarray(x, dtype=np.float64)
    proj = x64 @ vt.T
    out = x64 + (proj * (gain - 1.0)[None, :]) @ vt
    return l2_normalize_rows(out)


def rag_feature_smooth(
    feats: np.ndarray,
    areas: np.ndarray,
    edges: np.ndarray,
    edge_lengths: np.ndarray,
    *,
    n_steps: int = 2,
    edge_temp: float = 0.25,
) -> np.ndarray:
    """Diffusion bilaterale legere sur le graphe RAG pour reduire le bruit de patch sans franchir les sauts nets."""
    f = l2_normalize_rows(feats)
    n = len(f)
    if n == 0 or len(edges) == 0 or n_steps <= 0:
        return f
    u = edges[:, 0].astype(np.int64)
    v = edges[:, 1].astype(np.int64)
    elen = np.asarray(edge_lengths, dtype=np.float64)
    area_w = np.sqrt(np.maximum(np.asarray(areas, dtype=np.float64), 1.0))

    for _ in range(n_steps):
        cos_sim = np.clip((f[u] * f[v]).sum(axis=1), -1.0, 1.0)
        dist = 1.0 - cos_sim
        w = elen * np.exp(-((dist / max(edge_temp, 1e-4)) ** 2))
        num = f * area_w[:, None]
        den = area_w.copy()
        np.add.at(num, u, (w * area_w[v])[:, None] * f[v])
        np.add.at(den, u, w * area_w[v])
        np.add.at(num, v, (w * area_w[u])[:, None] * f[u])
        np.add.at(den, v, w * area_w[u])
        f = l2_normalize_rows(num / np.maximum(den[:, None], 1e-12))
    return f


def rag_local_premerge(
    feats: np.ndarray,
    areas: np.ndarray,
    edges: np.ndarray,
    edge_lengths: np.ndarray,
    *,
    target_clusters: int = 250,
    max_local_dist: float = 0.15,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fusion locale vectorisee par passes de Boruvka sur le RAG (< 0.1 s meme sur 20 000 regions)."""
    from scipy.sparse import csr_matrix

    del edge_lengths
    n = len(feats)
    if n <= 1:
        return np.zeros(n, dtype=np.int32), l2_normalize_rows(feats), areas.copy(), np.zeros((0, 2), dtype=np.int32)

    cur_feats = l2_normalize_rows(feats)
    cur_areas = np.maximum(np.asarray(areas, dtype=np.float64), 1.0).copy()
    cur_edges = np.asarray(edges, dtype=np.int32).reshape(-1, 2)
    orig_to_cur = np.arange(n, dtype=np.int32)

    for _ in range(20):
        m = len(cur_feats)
        if m <= target_clusters or len(cur_edges) == 0:
            break
        u = cur_edges[:, 0]
        v = cur_edges[:, 1]
        d = 1.0 - np.clip((cur_feats[u] * cur_feats[v]).sum(axis=1), -1.0, 1.0)
        ok = d <= max_local_dist
        if not ok.any():
            break

        # Fusion gloutonne par lots sur les aretes les plus proches (sans fusionner plus que m - target_clusters)
        cand = np.flatnonzero(ok)
        order = cand[np.argsort(d[cand])]
        max_merges = max(1, min(m - target_clusters, m // 2))

        parent = np.arange(m, dtype=np.int32)
        touched = np.zeros(m, dtype=bool)
        merges = 0
        for idx in order.tolist():
            ui = int(u[idx])
            vi = int(v[idx])
            # Eviter les chaines longues en 1 passe : fusionner des paires disjointes (matching glouton)
            if touched[ui] or touched[vi]:
                continue
            touched[ui] = True
            touched[vi] = True
            if cur_areas[vi] > cur_areas[ui]:
                parent[ui] = vi
            else:
                parent[vi] = ui
            merges += 1
            if merges >= max_merges:
                break

        if merges == 0:
            break

        _, inv = np.unique(parent, return_inverse=True)
        inv = inv.astype(np.int32)
        new_m = int(inv.max()) + 1

        S = csr_matrix((np.ones(m, dtype=np.float64), (inv, np.arange(m))), shape=(new_m, m))
        weighted_f = cur_feats * cur_areas[:, None]
        cur_areas = np.asarray(S @ cur_areas).ravel()
        cur_feats = l2_normalize_rows(np.asarray(S @ weighted_f))
        orig_to_cur = inv[orig_to_cur]

        nu, nv = inv[u], inv[v]
        diff = nu != nv
        if diff.any():
            p = np.column_stack((np.minimum(nu[diff], nv[diff]), np.maximum(nu[diff], nv[diff])))
            cur_edges = np.unique(p, axis=0).astype(np.int32)
        else:
            cur_edges = np.zeros((0, 2), dtype=np.int32)

    return orig_to_cur.astype(np.int32), cur_feats, cur_areas, cur_edges


def _weighted_average_linkage_dendrogram(
    feats: np.ndarray,
    areas: np.ndarray,
) -> tuple[np.ndarray, list[tuple[float, float, float]]]:
    """Fusion hierarchique non locale ponderee par l'aire en distance cosinus (mise a jour O(M) par pas).

    Retourne `(Z, step_stats)` ou chaque fusion enregistre `(cos_dist, min_frac_area, ward_score)`.
    Exact et ultra-rapide (< 0.1 s jusqu'a M = 1500 patchs).
    """
    m = len(feats)
    f_unit = l2_normalize_rows(feats)
    a = np.maximum(np.asarray(areas, dtype=np.float64), 1.0).copy()
    tot_a = float(a.sum())

    Z = np.zeros((max(m - 1, 0), 4), dtype=np.float64)
    stats: list[tuple[float, float, float]] = []
    if m <= 1:
        return Z, stats

    # Tableaux de travail de taille fixe m (chaque fusion re-ecrit slot i et desactive slot j)
    sums = (f_unit * a[:, None]).copy()
    cents = f_unit.copy()
    weights = a.copy()
    slot_id = np.arange(m, dtype=np.int32)
    alive = np.ones(m, dtype=bool)

    dist = 1.0 - np.clip(cents @ cents.T, -1.0, 1.0)
    np.fill_diagonal(dist, np.inf)

    for step in range(m - 1):
        flat = int(np.argmin(dist))
        si, sj = divmod(flat, m)
        d_ij = float(dist[si, sj])
        ci, cj = int(slot_id[si]), int(slot_id[sj])
        wi, wj = float(weights[si]), float(weights[sj])
        min_frac = min(wi, wj) / max(tot_a, 1.0)
        ward_d = float(np.sqrt((2.0 * wi * wj / max(wi + wj, 1e-12)) * max(d_ij, 0.0)) / np.sqrt(max(tot_a, 1.0)))

        new_id = m + step
        Z[step] = [ci, cj, d_ij, wi + wj]
        stats.append((d_ij, min_frac, ward_d))

        # Fusionner sj dans si
        sums[si] = sums[si] + sums[sj]
        weights[si] = wi + wj
        nrm = float(np.linalg.norm(sums[si]))
        cents[si] = sums[si] / max(nrm, 1e-12)
        slot_id[si] = new_id
        alive[sj] = False

        # Desactiver sj et mettre a jour uniquement la ligne/colonne si en O(M) !
        dist[sj, :] = np.inf
        dist[:, sj] = np.inf
        new_d = 1.0 - np.clip(cents @ cents[si], -1.0, 1.0)
        new_d[~alive] = np.inf
        new_d[si] = np.inf
        dist[si, :] = new_d
        dist[:, si] = new_d

    return Z, stats


def _ward_order_cosine_merge(
    feats: np.ndarray,
    areas: np.ndarray,
    *,
    tau_global: float = 2.0,
    min_macro_frac: float = 0.0020,
    max_k: int | None = None,
) -> tuple[np.ndarray, float, float]:
    """Fusion hierarchique en ordre de Ward avec arret strict en distance cosinus (`cos_dist <= tau_global`).

    Evite le chainage de la liaison moyenne tout en garantissant que chaque fusion executee respecte
    `1 - cos(mu_i, mu_j) <= tau_global`. Si `max_k` est depasse, poursuit les fusions Ward jusqu'a `max_k`.
    Retourne `(patch_labels, max_macro_cos_dist, last_merge_cos_dist)`.
    """
    m = len(feats)
    if m <= 1:
        return np.zeros(m, dtype=np.int32), 0.0, 0.0

    f_unit = l2_normalize_rows(feats)
    weights = np.maximum(np.asarray(areas, dtype=np.float64), 1.0).copy()
    tot_a = float(weights.sum())
    sums = (f_unit * weights[:, None]).copy()
    cents = f_unit.copy()
    alive = np.ones(m, dtype=bool)
    members = [[i] for i in range(m)]

    cos_d = 1.0 - np.clip(cents @ cents.T, -1.0, 1.0)
    np.fill_diagonal(cos_d, np.inf)
    ww = (weights[:, None] * weights[None, :]) / np.maximum(weights[:, None] + weights[None, :], 1e-12)
    ward_m = ww * cos_d
    np.fill_diagonal(ward_m, np.inf)

    max_macro_cos = 0.0
    last_cos = 0.0
    n_alive = m

    for _ in range(m - 1):
        valid = cos_d <= tau_global
        if valid.any():
            w_cand = np.where(valid, ward_m, np.inf)
        elif max_k is not None and n_alive > max_k:
            w_cand = ward_m
        else:
            break

        flat = int(np.argmin(w_cand))
        si, sj = divmod(flat, m)
        if not np.isfinite(w_cand[si, sj]):
            break

        d_ij = float(cos_d[si, sj])
        wi, wj = float(weights[si]), float(weights[sj])
        last_cos = d_ij
        if min(wi, wj) / max(tot_a, 1.0) >= min_macro_frac:
            max_macro_cos = max(max_macro_cos, d_ij)

        sums[si] = sums[si] + sums[sj]
        weights[si] = wi + wj
        nrm = float(np.linalg.norm(sums[si]))
        cents[si] = sums[si] / max(nrm, 1e-12)
        members[si].extend(members[sj])
        members[sj] = []
        alive[sj] = False
        n_alive -= 1

        cos_d[sj, :] = np.inf
        cos_d[:, sj] = np.inf
        ward_m[sj, :] = np.inf
        ward_m[:, sj] = np.inf

        nd = 1.0 - np.clip(cents @ cents[si], -1.0, 1.0)
        nd[~alive] = np.inf
        nd[si] = np.inf
        cos_d[si, :] = nd
        cos_d[:, si] = nd
        nww = (weights * weights[si]) / np.maximum(weights + weights[si], 1e-12)
        nw = nww * nd
        nw[~alive] = np.inf
        nw[si] = np.inf
        ward_m[si, :] = nw
        ward_m[:, si] = nw

    p_lab = np.zeros(m, dtype=np.int32)
    cid = 0
    for si in range(m):
        if alive[si]:
            for idx in members[si]:
                p_lab[idx] = cid
            cid += 1
    return p_lab, max_macro_cos, last_cos


@dataclass(frozen=True)
class CalibratedClusterConfig:
    tau_local: float
    tau_global: float
    smooth_steps: int = 2
    local_target: int = 220
    min_cluster_frac: float = 0.0020  # 0.20 % de l'aire objet (protege petites pieces/oeillets/soupape/bande)
    max_k: int = 24
    potts_iters: int = 3
    potts_beta: float = 0.12
    linkage_mode: str = "average"  # "average" (defaut) ou "ward_cos"


def _potts_mrf_refine(
    labels: np.ndarray,
    feats: np.ndarray,
    areas: np.ndarray,
    edges: np.ndarray,
    edge_lengths: np.ndarray,
    *,
    n_iters: int = 3,
    beta: float = 0.12,
) -> np.ndarray:
    """Affinage spatial Potts MRF sur le graphe RAG 3D (dissout les zones floues de transition 14 px aux frontieres)."""
    lab = labels.astype(np.int32).copy()
    k = int(lab.max()) + 1 if len(lab) else 0
    if k <= 1 or len(edges) == 0 or n_iters <= 0 or beta <= 0.0:
        return lab

    f = l2_normalize_rows(feats)
    a = np.maximum(np.asarray(areas, dtype=np.float64), 1.0)
    u = edges[:, 0].astype(np.int64)
    v = edges[:, 1].astype(np.int64)
    w = np.asarray(edge_lengths, dtype=np.float64)
    deg = np.zeros(len(lab), dtype=np.float64)
    np.add.at(deg, u, w)
    np.add.at(deg, v, w)
    deg = np.maximum(deg, 1e-9)

    for _ in range(n_iters):
        # Centroides des K classes courantes
        protos = np.zeros((k, f.shape[1]), dtype=np.float64)
        for cid in range(k):
            sel = lab == cid
            if sel.any():
                protos[cid] = (f[sel] * a[sel, None]).sum(axis=0)
        protos = l2_normalize_rows(protos)

        # Terme d'attache aux donnees : distance cosinus [N, K]
        data_cost = 1.0 - np.clip(f @ protos.T, -1.0, 1.0)

        # Terme de lissage Potts : fraction du perimetre RAG portant une etiquette != c
        same_w = np.zeros((len(lab), k), dtype=np.float64)
        np.add.at(same_w, (u, lab[v]), w)
        np.add.at(same_w, (v, lab[u]), w)
        potts_cost = 1.0 - (same_w / deg[:, None])

        new_lab = np.argmin(data_cost + beta * potts_cost, axis=1).astype(np.int32)
        if np.array_equal(new_lab, lab):
            break
        lab = new_lab

    _, lab = np.unique(lab, return_inverse=True)
    return lab.astype(np.int32)


def measure_null_macro_separation(
    feats: np.ndarray,
    areas: np.ndarray,
    edges: np.ndarray,
    edge_lengths: np.ndarray,
    *,
    smooth_steps: int = 2,
    local_target: int = 220,
    min_macro_frac: float = 0.0020,
    linkage_mode: str = "average",
) -> dict[str, float]:
    """Mesure la separation macro maximale sur un objet homogene (calibration stricte hors banc)."""
    f_sm = rag_feature_smooth(feats, areas, edges, edge_lengths, n_steps=smooth_steps)
    if len(edges) > 0:
        d_edges = 1.0 - np.clip((f_sm[edges[:, 0]] * f_sm[edges[:, 1]]).sum(axis=1), -1.0, 1.0)
        q50 = float(np.quantile(d_edges, 0.50))
        q95 = float(np.quantile(d_edges, 0.95))
        q99 = float(np.quantile(d_edges, 0.99))
    else:
        q50 = q95 = q99 = 0.0

    # Utiliser la MEME limite locale que `cluster_regions_calibrated` pour coherence exacte !
    _, p_feats, p_areas, _ = rag_local_premerge(
        f_sm, areas, edges, edge_lengths, target_clusters=local_target, max_local_dist=max(q95, 0.02)
    )
    if linkage_mode == "ward_cos":
        _, max_macro, last_cos = _ward_order_cosine_merge(
            p_feats, p_areas, tau_global=2.0, min_macro_frac=min_macro_frac
        )
        return {
            "max_macro_cos_dist": float(max_macro),
            "last_merge_cos_dist": float(last_cos),
            "max_ward_score": float(max_macro),
            "edge_q50": q50,
            "edge_q95": q95,
            "edge_q99": q99,
        }

    _, stats = _weighted_average_linkage_dendrogram(p_feats, p_areas)
    if not stats:
        return {
            "max_macro_cos_dist": 0.0,
            "last_merge_cos_dist": 0.0,
            "max_ward_score": 0.0,
            "edge_q50": q50,
            "edge_q95": q95,
            "edge_q99": q99,
        }

    macro_dists = [d for d, mf, _ in stats if mf >= min_macro_frac]
    ward_scores = [ws for _, mf, ws in stats if mf >= min_macro_frac]
    return {
        "max_macro_cos_dist": float(max(macro_dists)) if macro_dists else float(stats[-1][0]),
        "last_merge_cos_dist": float(stats[-1][0]),
        "max_ward_score": float(max(ward_scores)) if ward_scores else float(stats[-1][2]),
        "edge_q50": q50,
        "edge_q95": q95,
        "edge_q99": q99,
    }


def calibrate_clustering_from_nulls(
    null_measurements: list[dict[str, float]],
    *,
    safety_factor: float = 1.25,
    min_tau_global: float = 0.005,
    null_datasets: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] | None = None,
    linkage_mode: str = "average",
) -> CalibratedClusterConfig:
    """Deduit `(tau_local, tau_global)` uniquement des temoins homogenes et verifie strictement `K == 1` sur chacun."""
    if not null_measurements:
        raise ValueError("Au moins un objet temoin homogene est requis pour calibrer les seuils.")
    tau_loc = max(float(max(m["edge_q95"] for m in null_measurements)), 0.02)
    max_macro = float(max(m["max_macro_cos_dist"] for m in null_measurements))
    tau_glob = max(float(safety_factor) * max_macro, float(min_tau_global))

    cfg = CalibratedClusterConfig(tau_local=tau_loc, tau_global=tau_glob, linkage_mode=linkage_mode)
    # Controle strict : relever tau_global par paliers de 5 % si un temoin de calibration depasse K = 1
    if null_datasets:
        for _ in range(12):
            all_one = True
            for f_n, a_n, e_n, el_n in null_datasets:
                _, diag = cluster_regions_calibrated(f_n, a_n, e_n, el_n, cfg)
                if diag["k_pred"] > 1:
                    all_one = False
                    break
            if all_one:
                break
            tau_glob *= 1.05
            cfg = CalibratedClusterConfig(tau_local=tau_loc, tau_global=tau_glob, linkage_mode=linkage_mode)
    return cfg


def cluster_regions_calibrated(
    feats: np.ndarray,
    areas: np.ndarray,
    edges: np.ndarray,
    edge_lengths: np.ndarray,
    cfg: CalibratedClusterConfig,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Segmente les super-regions avec `cfg` calibre hors banc. Couverture 100 % (Q16), K estime (P4)."""
    n = len(feats)
    if n == 0:
        return np.zeros(0, dtype=np.int32), {"k_pred": 0}

    f_sm = rag_feature_smooth(feats, areas, edges, edge_lengths, n_steps=cfg.smooth_steps)
    reg_to_patch, p_feats, p_areas, p_edges = rag_local_premerge(
        f_sm,
        areas,
        edges,
        edge_lengths,
        target_clusters=cfg.local_target,
        max_local_dist=min(cfg.tau_local, 0.5 * cfg.tau_global),
    )
    m = len(p_feats)
    if m <= 1:
        return np.zeros(n, dtype=np.int32), {"k_pred": 1, "n_patches": m}

    if cfg.linkage_mode == "ward_cos":
        patch_labels, _, last_d = _ward_order_cosine_merge(
            p_feats,
            p_areas,
            tau_global=cfg.tau_global,
            min_macro_frac=cfg.min_cluster_frac,
            max_k=cfg.max_k,
        )
    else:
        Z, stats = _weighted_average_linkage_dendrogram(p_feats, p_areas)
        last_d = float(stats[-1][0]) if stats else 0.0

        # Coupure du dendrogramme au seuil calibre `tau_global` (toutes les fusions <= tau_global sont executees)
        parent = np.arange(2 * m, dtype=np.int32)

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = int(parent[x])
            return x

        for step in range(m - 1):
            ci, cj, d_ij, _ = Z[step]
            if d_ij <= cfg.tau_global:
                new_id = m + step
                parent[int(ci)] = new_id
                parent[int(cj)] = new_id
            else:
                break

        patch_labels = np.array([find(i) for i in range(m)], dtype=np.int32)
        _, patch_labels = np.unique(patch_labels, return_inverse=True)
        patch_labels = patch_labels.astype(np.int32)

        # Si K depasse max_k, poursuivre les fusions jusqu'a max_k
        k_cur = int(patch_labels.max()) + 1
        if k_cur > cfg.max_k:
            for step in range(m - 1):
                ci, cj, _, _ = Z[step]
                ri, rj = find(int(ci)), find(int(cj))
                if ri != rj:
                    new_id = m + step
                    parent[ri] = new_id
                    parent[rj] = new_id
                    k_cur -= 1
                    if k_cur <= cfg.max_k:
                        break
            patch_labels = np.array([find(i) for i in range(m)], dtype=np.int32)
            _, patch_labels = np.unique(patch_labels, return_inverse=True)
            patch_labels = patch_labels.astype(np.int32)

    # Absorption des micro-fragments (< min_cluster_frac de l'aire totale) dans le cluster le plus proche en descripteur
    tot_a = float(p_areas.sum())
    min_a = cfg.min_cluster_frac * tot_a
    while True:
        k_now = int(patch_labels.max()) + 1
        if k_now <= 1:
            break
        c_areas = np.bincount(patch_labels, weights=p_areas, minlength=k_now)
        small = np.flatnonzero(c_areas < min_a)
        if len(small) == 0:
            break
        big = np.flatnonzero(c_areas >= min_a)
        if len(big) == 0:
            patch_labels[:] = 0
            break
        # Centroides des grands clusters
        c_feats = np.zeros((k_now, p_feats.shape[1]), dtype=np.float64)
        for cid in range(k_now):
            sel = patch_labels == cid
            c_feats[cid] = (p_feats[sel] * p_areas[sel, None]).sum(axis=0)
        c_feats = l2_normalize_rows(c_feats)
        for sc in small:
            sims = c_feats[big] @ c_feats[sc]
            target_c = int(big[int(np.argmax(sims))])
            patch_labels[patch_labels == sc] = target_c
        _, patch_labels = np.unique(patch_labels, return_inverse=True)
        patch_labels = patch_labels.astype(np.int32)

    reg_labels = patch_labels[reg_to_patch].astype(np.int32)
    if cfg.potts_iters > 0 and int(reg_labels.max()) >= 1:
        reg_labels = _potts_mrf_refine(
            reg_labels, f_sm, areas, edges, edge_lengths, n_iters=cfg.potts_iters, beta=cfg.potts_beta
        )
    _, reg_labels = np.unique(reg_labels, return_inverse=True)
    reg_labels = reg_labels.astype(np.int32)

    return reg_labels, {
        "k_pred": int(reg_labels.max()) + 1,
        "n_patches": m,
        "last_merge_cos_dist": last_d,
        "tau_local": cfg.tau_local,
        "tau_global": cfg.tau_global,
        "linkage_mode": cfg.linkage_mode,
    }

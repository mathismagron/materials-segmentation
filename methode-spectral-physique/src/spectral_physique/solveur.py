"""Solveur spectral sur graphe geodesique tolerant a l'usure spatiale (Q15), selection P4 et V=1 (Q16).

100 % CPU, 0 reseau neuronal, 0 VFM, zero routeur par nom de scene.
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np
from scipy import ndimage, sparse
from scipy.sparse import linalg as spla

from spectral_physique.types import (
    ConfigSolveur,
    DescripteursRegions,
    ResultatDecoupage,
    ResultatSegmentation,
)


def _extraire_composantes_spec(desc: DescripteursRegions) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Separe (lobe_norm, log_f0, r2_spec, sheen, log_alpha) depuis `DescripteursRegions`."""
    prof = np.asarray(desc.profil_speculaire, dtype=np.float64)
    M = max(prof.shape[1] - 3, 1)
    lobe = np.maximum(prof[:, :M], 0.0)
    lsum = np.sum(lobe, axis=1, keepdims=True)
    lobe = np.divide(lobe, np.maximum(lsum, 1e-12), out=np.zeros_like(lobe), where=lsum > 1e-12)
    f0 = np.maximum(np.asarray(desc.energie_speculaire, dtype=np.float64), 0.0)
    log_f0 = np.log1p(f0 / 0.05)
    r2 = np.clip(prof[:, M + 1], 0.0, 1.0) if prof.shape[1] > M + 1 else np.ones(desc.n_regions)
    sheen = np.clip(prof[:, M + 2], 0.0, 1.0) if prof.shape[1] > M + 2 else np.zeros(desc.n_regions)
    log_alpha = np.log(np.clip(np.asarray(desc.rugosite_effective, dtype=np.float64), 1e-3, 2.0))
    return lobe, log_f0, r2, sheen, log_alpha


def distances_paires_regions(
    desc: DescripteursRegions,
    paires: np.ndarray,
    config: ConfigSolveur | None = None,
) -> np.ndarray:
    """Calcule la distance physique combinee (BRDF + Q14 + micro-relief 2,5D) sur des paires (P, 2)."""
    cfg = config if config is not None else ConfigSolveur()
    p = np.asarray(paires, dtype=np.int32)
    if p.size == 0:
        return np.zeros((0,), dtype=np.float64)
    i = p[:, 0]
    j = p[:, 1]

    lobe, log_f0, r2, sheen, log_alpha = _extraire_composantes_spec(desc)
    f0 = np.maximum(np.asarray(desc.energie_speculaire, dtype=np.float64), 0.0)
    chroma = np.asarray(desc.chroma_speculaire, dtype=np.float64)
    metal = np.clip(np.asarray(desc.score_metallique, dtype=np.float64), 0.0, 1.0)
    rel_sp = np.asarray(desc.relief_spectral, dtype=np.float64)
    rel_e = np.maximum(np.asarray(desc.energie_relief, dtype=np.float64), 0.0)

    chroma_conf_raw = desc.diagnostics.get("chroma_conf")
    if isinstance(chroma_conf_raw, np.ndarray) and chroma_conf_raw.size == desc.n_regions:
        chroma_conf = np.clip(chroma_conf_raw.astype(np.float64), 0.0, 1.0)
    else:
        chroma_conf = np.clip(r2 * np.minimum(f0 / 0.05, 1.0), 0.0, 1.0)

    # 1) Distance speculaire BRDF (force F0 + forme de lobe + rugosite effective)
    d_f0 = np.abs(log_f0[i] - log_f0[j]) / 1.5
    # Le lobe et la rugosite ne comptent que lorsque les deux regions montrent de la specularite
    gate_spec = np.sqrt(np.clip(f0[i] / (f0[i] + 0.025), 0.0, 1.0) * np.clip(f0[j] / (f0[j] + 0.025), 0.0, 1.0))
    # Distance de Hellinger sur les profils GGX normalises (invariante a l'intensite globale)
    d_lobe = np.sqrt(0.5 * np.sum((np.sqrt(lobe[i]) - np.sqrt(lobe[j])) ** 2, axis=1))
    d_alpha = np.abs(log_alpha[i] - log_alpha[j]) / np.log(6.0)
    d_sheen = np.abs(sheen[i] - sheen[j])
    d_spec = np.sqrt(
        (0.95 * d_f0) ** 2
        + (gate_spec * (0.75 * d_lobe + 0.85 * d_alpha + 0.30 * d_sheen)) ** 2
    )

    # 2) Distance chromaticite speculaire & metallicite Q14
    #    - Dielectriques : metal ~ 0 -> gate_chr ~ 0 -> invariance stricte exr_v1
    #    - Metaux (or/laiton vs acier/alu) : metal eleve -> forte separation chromatique
    d_metal = np.abs(metal[i] - metal[j])
    gate_chr = np.minimum(metal[i], metal[j]) * np.minimum(chroma_conf[i], chroma_conf[j])
    d_chr_vec = np.linalg.norm(chroma[i] - chroma[j], axis=1) * np.sqrt(1.5)
    d_chroma = np.sqrt((0.85 * d_metal) ** 2 + (1.85 * gate_chr * d_chr_vec) ** 2)

    # 3) Distance micro-relief 2,5D (O(2)-invariante, sans albedo, echelle physique 0.10 rad ~ 6 deg)
    d_re = np.abs(np.log1p(rel_e[i] / 0.10) - np.log1p(rel_e[j] / 0.10))
    max_re = np.maximum(rel_e[i], rel_e[j])
    gate_rel = max_re / (max_re + 0.05)
    d_rsp = np.linalg.norm(rel_sp[i] - rel_sp[j], axis=1) / np.sqrt(max(rel_sp.shape[1], 1))
    d_rel = np.sqrt((1.20 * d_re) ** 2 + (0.80 * gate_rel * d_rsp) ** 2)

    d_tot = np.sqrt(
        (cfg.poids_speculaire * d_spec) ** 2
        + (cfg.poids_chroma_metal * d_chroma) ** 2
        + (cfg.poids_relief * d_rel) ** 2
    )
    return np.nan_to_num(d_tot, nan=0.0, posinf=5.0, neginf=0.0)


def _distance_vecteurs_region(
    desc: DescripteursRegions,
    idx_a: np.ndarray,
    idx_b: np.ndarray,
    config: ConfigSolveur,
) -> float:
    """Distance entre deux clusters representes par leurs statistiques suffisantes agregees."""
    p_a = _agreger_cluster_virtuel(desc, idx_a)
    p_b = _agreger_cluster_virtuel(desc, idx_b)
    comb = DescripteursRegions(
        n_regions=2,
        profil_speculaire=np.stack([p_a["profil"], p_b["profil"]], axis=0),
        energie_speculaire=np.array([p_a["f0"], p_b["f0"]], dtype=np.float32),
        rugosite_effective=np.array([p_a["alpha"], p_b["alpha"]], dtype=np.float32),
        chroma_speculaire=np.stack([p_a["chroma"], p_b["chroma"]], axis=0),
        score_metallique=np.array([p_a["metal"], p_b["metal"]], dtype=np.float32),
        relief_spectral=np.stack([p_a["relief"], p_b["relief"]], axis=0),
        energie_relief=np.array([p_a["rel_e"], p_b["rel_e"]], dtype=np.float32),
        observabilite=np.array([p_a["obs"], p_b["obs"]], dtype=np.float32),
        score_cavite=np.array([p_a["cav"], p_b["cav"]], dtype=np.float32),
        diagnostics={"chroma_conf": np.array([p_a["cconf"], p_b["cconf"]], dtype=np.float32)},
    )
    return float(distances_paires_regions(comb, np.array([[0, 1]], dtype=np.int32), config)[0])


def _agreger_cluster_virtuel(desc: DescripteursRegions, idxs: np.ndarray, poids: np.ndarray | None = None) -> dict[str, Any]:
    if poids is None:
        w = np.maximum(desc.observabilite[idxs].astype(np.float64), 1e-3)
    else:
        w = np.maximum(poids.astype(np.float64), 1e-3)
    w = w / float(w.sum())

    cconf_arr = desc.diagnostics.get("chroma_conf")
    if isinstance(cconf_arr, np.ndarray) and cconf_arr.size == desc.n_regions:
        cconf = float(np.sum(w * cconf_arr[idxs]))
        wc = w * np.maximum(cconf_arr[idxs].astype(np.float64), 1e-3)
        wc /= float(wc.sum())
    else:
        cconf = 0.5
        wc = w

    prof = np.sum(w[:, None] * desc.profil_speculaire[idxs].astype(np.float64), axis=0)
    f0 = float(np.sum(w * desc.energie_speculaire[idxs].astype(np.float64)))
    alpha = float(np.exp(np.sum(w * np.log(np.clip(desc.rugosite_effective[idxs].astype(np.float64), 1e-3, 2.0)))))
    chroma = np.sum(wc[:, None] * desc.chroma_speculaire[idxs].astype(np.float64), axis=0)
    metal = float(np.sum(w * desc.score_metallique[idxs].astype(np.float64)))
    relief = np.sum(w[:, None] * desc.relief_spectral[idxs].astype(np.float64), axis=0)
    rel_e = float(np.sum(w * desc.energie_relief[idxs].astype(np.float64)))
    obs = float(np.sum(w * desc.observabilite[idxs].astype(np.float64)))
    cav = float(np.sum(w * desc.score_cavite[idxs].astype(np.float64)))
    return {
        "profil": prof.astype(np.float32),
        "f0": f0,
        "alpha": alpha,
        "chroma": chroma.astype(np.float32),
        "metal": metal,
        "relief": relief.astype(np.float32),
        "rel_e": rel_e,
        "obs": obs,
        "cav": cav,
        "cconf": cconf,
    }


def _construire_matrice_distances_complete(desc: DescripteursRegions, config: ConfigSolveur) -> np.ndarray:
    """Matrice de distances physiques (R, R) vectorisee (utilisee pour k-NN mutuels et test K=1)."""
    R = desc.n_regions
    if R <= 1:
        return np.zeros((R, R), dtype=np.float64)
    ii, jj = np.triu_indices(R, k=1)
    paires = np.stack([ii, jj], axis=1).astype(np.int32)
    vals = distances_paires_regions(desc, paires, config)
    D = np.zeros((R, R), dtype=np.float64)
    D[ii, jj] = vals
    D[jj, ii] = vals
    return D


def _construire_graphe_deux_echelles(
    dec: ResultatDecoupage,
    desc: DescripteursRegions,
    d_edges: np.ndarray,
    config: ConfigSolveur,
    sigma_floor: float,
) -> tuple[sparse.csr_matrix, np.ndarray, np.ndarray]:
    """Graphe d'affinite a deux echelles (RAG local self-tuning + k-NN mutuels non locaux).

    Returns:
        W: matrice d'affinite symetrique creuse (R, R).
        sigma_loc: dispersion locale par region (R,) utilisee pour detecter les sauts vs derives lisses Q15.
        barrier_edges: contraste normalise le long de chaque arete RAG (E,).
    """
    R = desc.n_regions
    aretes = np.asarray(dec.aretes, dtype=np.int32)
    longueurs = np.asarray(dec.longueurs_frontiere, dtype=np.float64)
    front_scores = np.asarray(dec.scores_frontiere, dtype=np.float64)
    obs = np.clip(np.asarray(desc.observabilite, dtype=np.float64), 0.0, 1.0)
    cav = np.clip(np.asarray(desc.score_cavite, dtype=np.float64), 0.0, 1.0)

    # Dispersion locale par region (mediane des distances vers ses voisins RAG)
    vois_d: list[list[float]] = [[] for _ in range(R)]
    for e_idx in range(aretes.shape[0]):
        a, b = int(aretes[e_idx, 0]), int(aretes[e_idx, 1])
        dv = float(d_edges[e_idx])
        vois_d[a].append(dv)
        vois_d[b].append(dv)

    sigma_loc = np.full(R, sigma_floor, dtype=np.float64)
    for r in range(R):
        if vois_d[r]:
            sigma_loc[r] = max(float(np.median(vois_d[r])), sigma_floor)

    # Contraste de marche normalise par la dispersion locale (tolere les derives continues Q15)
    barrier_edges = np.zeros(aretes.shape[0], dtype=np.float64)
    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    existantes: set[tuple[int, int]] = set()

    if front_scores.size == aretes.shape[0] and aretes.shape[0] > 0:
        f_scale = max(float(np.percentile(front_scores, 90.0)), 1e-6)
        f_norm = np.clip(front_scores / f_scale, 0.0, 1.5)
    else:
        f_norm = np.zeros(aretes.shape[0], dtype=np.float64)

    for e_idx in range(aretes.shape[0]):
        a, b = int(aretes[e_idx, 0]), int(aretes[e_idx, 1])
        if a == b:
            continue
        key = (min(a, b), max(a, b))
        existantes.add(key)
        d_e = float(d_edges[e_idx])
        sig_ab = float(np.sqrt(sigma_loc[a] * sigma_loc[b]))
        # Barriere combines : distance physique brute + saut relatif (score frontiere en renfort leger)
        rel_jump = d_e / max(sig_ab, sigma_floor)
        barrier_edges[e_idx] = 0.85 * d_e + 0.15 * (0.25 * float(f_norm[e_idx]) * d_e)
        # Affinite self-tuning (Zelnik-Manor & Perona 2004) ponderee par la longueur de frontiere
        l_w = float(np.sqrt(max(longueurs[e_idx], 1.0))) if e_idx < longueurs.size else 1.0
        fiab = float(np.sqrt(max(obs[a], 0.1) * max(obs[b], 0.1)) * (1.0 - 0.35 * max(cav[a], cav[b])))
        w_ab = l_w * fiab * float(np.exp(-(d_e * d_e) / (2.0 * sig_ab * sig_ab)))
        # Si pas de saut brutal (derive continue), on preserve la continuite du graphe
        if rel_jump <= 1.35:
            w_ab = max(w_ab, 0.55 * l_w * fiab)
        w_ab = max(w_ab, 1e-6)
        rows.extend([a, b])
        cols.extend([b, a])
        vals.extend([w_ab, w_ab])

    # Aretes non locales : k-NN mutuels en espace physique pour reunir les morceaux disjoints
    k_nl = int(config.k_non_local)
    if k_nl > 0 and R >= 3 and R <= 1200:
        D_full = _construire_matrice_distances_complete(desc, config)
        np.fill_diagonal(D_full, np.inf)
        k_eff = min(k_nl, R - 1)
        nn_sets = [set(np.argsort(D_full[r])[:k_eff].tolist()) for r in range(R)]
        sig_nl = max(float(config.tau_fusion) * 0.55, sigma_floor)
        for a in range(R):
            if obs[a] < 0.25:
                continue
            for b in nn_sets[a]:
                if b <= a or obs[b] < 0.25:
                    continue
                if a not in nn_sets[b]:
                    continue
                if (a, b) in existantes:
                    continue
                d_ab = float(D_full[a, b])
                if d_ab > config.tau_fusion * 0.9:
                    continue
                w_nl = 0.35 * float(np.exp(-(d_ab * d_ab) / (2.0 * sig_nl * sig_nl)))
                if w_nl > 1e-5:
                    rows.extend([a, b])
                    cols.extend([b, a])
                    vals.extend([w_nl, w_nl])

    W = sparse.csr_matrix((vals, (rows, cols)), shape=(R, R), dtype=np.float64)
    return W, sigma_loc, barrier_edges


def _test_homogeneite_k1(
    dec: ResultatDecoupage,
    desc: DescripteursRegions,
    d_edges: np.ndarray,
    config: ConfigSolveur,
    sigma_floor: float,
) -> tuple[bool, dict[str, Any]]:
    """Test d'homogeneite K=1 calibre hors banc (rock, spheres, s04 et gradient lisse s06b).

    Un objet est homogene s'il verifie l'une de ces deux conditions physiques :
    1) Faible dispersion globale par rapport au medoid (< tau_homogeneite).
    2) Derive spatiale lisse sans barriere (Q15) : meme si la dispersion globale est large,
       chaque pas entre regions voisines est faible et regulier (aucun saut net >= tau_barriere).
    """
    R = desc.n_regions
    if R <= 1:
        return True, {"raison": "r_le_1"}

    obs = np.clip(np.asarray(desc.observabilite, dtype=np.float64), 0.0, 1.0)
    fiables = obs >= 0.2
    if fiables.sum() < 2:
        return True, {"raison": "peu_de_regions_fiables"}

    idxs = np.nonzero(fiables)[0]
    if idxs.size <= 400:
        D_sub = _construire_matrice_distances_complete(
            DescripteursRegions(
                n_regions=int(idxs.size),
                profil_speculaire=desc.profil_speculaire[idxs],
                energie_speculaire=desc.energie_speculaire[idxs],
                rugosite_effective=desc.rugosite_effective[idxs],
                chroma_speculaire=desc.chroma_speculaire[idxs],
                score_metallique=desc.score_metallique[idxs],
                relief_spectral=desc.relief_spectral[idxs],
                energie_relief=desc.energie_relief[idxs],
                observabilite=desc.observabilite[idxs],
                score_cavite=desc.score_cavite[idxs],
                diagnostics={
                    "chroma_conf": (
                        desc.diagnostics["chroma_conf"][idxs]
                        if isinstance(desc.diagnostics.get("chroma_conf"), np.ndarray)
                        and desc.diagnostics["chroma_conf"].size == R
                        else np.ones(idxs.size, dtype=np.float32)
                    )
                },
            ),
            config,
        )
        medoid_local = int(np.argmin(np.median(D_sub, axis=1)))
        d_to_medoid = D_sub[medoid_local]
        q90_global = float(np.percentile(d_to_medoid, 90.0))
        d_max_global = float(np.max(d_to_medoid))
    else:
        q90_global = float(np.percentile(d_edges, 95.0)) if d_edges.size else 0.0
        d_max_global = float(np.max(d_edges)) if d_edges.size else 0.0

    # Condition 1 : faible dispersion globale
    if q90_global < config.tau_homogeneite and d_max_global < config.tau_barriere:
        return True, {
            "raison": "faible_dispersion_globale",
            "q90_global": q90_global,
            "d_max_global": d_max_global,
        }

    # Condition 2 : derive continue Q15 sans barriere de saut sur les frontieres RAG
    if dec.aretes.shape[0] > 0 and d_edges.size > 0:
        # Filtre les aretes impliquant deux regions fiables
        ok_e = fiables[dec.aretes[:, 0]] & fiables[dec.aretes[:, 1]]
        de_ok = d_edges[ok_e] if ok_e.any() else d_edges
        max_step = float(np.max(de_ok))
        q95_step = float(np.percentile(de_ok, 95.0))
        med_step = float(np.median(de_ok))
        # Rapport de saut entre la plus forte frontiere et le pas typique
        jump_ratio = max_step / max(med_step, sigma_floor)
        if q95_step < config.tau_barriere * 0.85 and max_step < config.tau_barriere * 1.15 and jump_ratio < 3.2:
            # Verifie en plus que le graphe fiable est connexe
            if _est_connexe_aretes(R, dec.aretes, fiables):
                return True, {
                    "raison": "derive_continue_sans_barriere",
                    "q90_global": q90_global,
                    "q95_step": q95_step,
                    "max_step": max_step,
                    "med_step": med_step,
                    "jump_ratio": jump_ratio,
                }

    return False, {
        "raison": "heterogene",
        "q90_global": q90_global,
        "d_max_global": d_max_global,
        "max_step": float(np.max(d_edges)) if d_edges.size else 0.0,
    }


def _est_connexe_aretes(R: int, aretes: np.ndarray, masque_noeuds: np.ndarray) -> bool:
    noeuds = np.nonzero(masque_noeuds)[0]
    if noeuds.size <= 1:
        return True
    adj: dict[int, list[int]] = {int(n): [] for n in noeuds}
    for a, b in aretes:
        ai, bi = int(a), int(b)
        if masque_noeuds[ai] and masque_noeuds[bi]:
            adj[ai].append(bi)
            adj[bi].append(ai)
    depart = int(noeuds[0])
    vus = {depart}
    q = deque([depart])
    while q:
        u = q.popleft()
        for v in adj[u]:
            if v not in vus:
                vus.add(v)
                q.append(v)
    return len(vus) == noeuds.size


def _plongement_spectral_diffusion(W: sparse.csr_matrix, n_dim: int, t_diff: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Calcule les cartes de diffusion (Coifman & Lafon 2006) sur le Laplacien symetrique normalise."""
    R = W.shape[0]
    if R <= 2:
        return np.zeros((R, 1), dtype=np.float64), np.zeros((1,), dtype=np.float64)
    deg = np.asarray(W.sum(axis=1)).ravel()
    inv_sqrt = np.where(deg > 1e-12, 1.0 / np.sqrt(np.maximum(deg, 1e-12)), 0.0)
    D_inv = sparse.diags(inv_sqrt)
    L_sym = sparse.eye(R, format="csr") - D_inv @ W @ D_inv

    m = min(max(n_dim + 1, 3), R)
    if R <= 300:
        L_dense = L_sym.toarray()
        L_dense = 0.5 * (L_dense + L_dense.T)
        evals, evecs = np.linalg.eigh(L_dense)
        evals = evals[:m]
        evecs = evecs[:, :m]
    else:
        try:
            evals, evecs = spla.eigsh(L_sym, k=min(m, R - 1), which="SM")
            order = np.argsort(evals)
            evals = evals[order]
            evecs = evecs[:, order]
        except Exception:
            L_dense = L_sym.toarray()
            L_dense = 0.5 * (L_dense + L_dense.T)
            evals, evecs = np.linalg.eigh(L_dense)
            evals = evals[:m]
            evecs = evecs[:, :m]

    evals = np.clip(evals, 0.0, 2.0)
    mu = np.clip(1.0 - evals, 0.0, 1.0)
    # Ignore le mode trivial k=0
    start = 1 if evecs.shape[1] > 1 else 0
    emb = evecs[:, start:] * (mu[None, start:] ** t_diff)
    return emb, evals


def _fusion_hierarchique_ucm_p4(
    dec: ResultatDecoupage,
    desc: DescripteursRegions,
    d_edges: np.ndarray,
    config: ConfigSolveur,
    sigma_floor: float,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Fusion hierarchique locale RAG guidee par barriere geodesique (Q15) + fusion non locale + MDL/BIC (P4)."""
    R = desc.n_regions
    aires = np.maximum(np.asarray(dec.aires_px, dtype=np.float64), 1.0)
    obs = np.clip(np.asarray(desc.observabilite, dtype=np.float64), 0.0, 1.0)

    # Etat des super-clusters (union-find explicite avec listes d'indices)
    parent = list(range(R))
    membres: dict[int, list[int]] = {r: [r] for r in range(R)}
    # Dispersion interne par cluster (mesure la texture / derive continue locale)
    disp_int: dict[int, float] = {r: sigma_floor for r in range(R)}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    # Accumule les barrieres par paire de clusters adjacents : (longueur_tot, somme_l_d, max_d)
    aretes = np.asarray(dec.aretes, dtype=np.int32)
    longueurs = np.maximum(np.asarray(dec.longueurs_frontiere, dtype=np.float64), 1.0)

    def construire_stats_frontieres() -> dict[tuple[int, int], list[float]]:
        front: dict[tuple[int, int], list[float]] = {}
        for e_idx in range(aretes.shape[0]):
            ra = find(int(aretes[e_idx, 0]))
            rb = find(int(aretes[e_idx, 1]))
            if ra == rb:
                continue
            key = (ra, rb) if ra < rb else (rb, ra)
            le = float(longueurs[e_idx]) if e_idx < longueurs.size else 1.0
            de = float(d_edges[e_idx])
            if key not in front:
                front[key] = [le, le * de, de]
            else:
                st = front[key]
                st[0] += le
                st[1] += le * de
                if de > st[2]:
                    st[2] = de
        return front

    # Cache des statistiques agregees par racine pour accelerer les fusions sur R grand (d4)
    cache_agg: dict[int, dict[str, Any]] = {}

    def _agg_racine(ra: int) -> dict[str, Any]:
        if ra not in cache_agg:
            cache_agg[ra] = _agreger_cluster_virtuel(desc, np.array(membres[ra], dtype=np.int32))
        return cache_agg[ra]

    def _dist_racines(ra: int, rb: int) -> float:
        p_a = _agg_racine(ra)
        p_b = _agg_racine(rb)
        comb = DescripteursRegions(
            n_regions=2,
            profil_speculaire=np.stack([p_a["profil"], p_b["profil"]], axis=0),
            energie_speculaire=np.array([p_a["f0"], p_b["f0"]], dtype=np.float32),
            rugosite_effective=np.array([p_a["alpha"], p_b["alpha"]], dtype=np.float32),
            chroma_speculaire=np.stack([p_a["chroma"], p_b["chroma"]], axis=0),
            score_metallique=np.array([p_a["metal"], p_b["metal"]], dtype=np.float32),
            relief_spectral=np.stack([p_a["relief"], p_b["relief"]], axis=0),
            energie_relief=np.array([p_a["rel_e"], p_b["rel_e"]], dtype=np.float32),
            observabilite=np.array([p_a["obs"], p_b["obs"]], dtype=np.float32),
            score_cavite=np.array([p_a["cav"], p_b["cav"]], dtype=np.float32),
            diagnostics={"chroma_conf": np.array([p_a["cconf"], p_b["cconf"]], dtype=np.float32)},
        )
        return float(distances_paires_regions(comb, np.array([[0, 1]], dtype=np.int32), config)[0])

    # Passe 1 : fusion locale RAG guidee par barriere geodesique (protege les derives continues Q15)
    # Mise a jour incrementale des frontieres fusionnees pour rester rapide meme sur R > 1000
    stats_f = construire_stats_frontieres()
    historique_couts: list[float] = []
    while stats_f:
        meilleur_key: tuple[int, int] | None = None
        meilleur_cout = float("inf")
        meilleur_b_mean = float("inf")
        for key, (lt, lsum, bmax) in stats_f.items():
            ra, rb = key
            b_mean = lsum / max(lt, 1e-12)
            # Seuil de saut local : si b_mean est proche de la dispersion interne des deux clusters,
            # c'est une derive continue Q15 -> cout reduit.
            sig_ab = max(0.5 * (disp_int[ra] + disp_int[rb]), sigma_floor)
            jump_ratio = b_mean / sig_ab
            # Terme global borne par 2 * b_mean pour ne jamais casser un gradient continu (s06b, s11..s13)
            d_glob = _dist_racines(ra, rb)
            # Ne penalise le global que s'il existe deja une barriere locale significative
            w_glob = float(np.clip((b_mean - 0.55 * config.tau_fusion) / max(0.45 * config.tau_fusion, 1e-6), 0.0, 0.5))
            cout = (1.0 - w_glob) * b_mean + w_glob * min(d_glob, 2.0 * max(b_mean, sig_ab))
            # Bonus de continuite si le pas de frontiere ne saute pas au-dessus du pas typique interne
            if jump_ratio <= 1.45 and b_mean < config.tau_barriere * 0.90:
                cout *= 0.80
            if cout < meilleur_cout:
                meilleur_cout = cout
                meilleur_key = key
                meilleur_b_mean = b_mean

        if meilleur_key is None or meilleur_cout >= config.tau_fusion:
            break
        ra, rb = meilleur_key
        # Fusion rb -> ra (incrementale sur stats_f)
        parent[rb] = ra
        membres[ra].extend(membres[rb])
        del membres[rb]
        cache_agg.pop(ra, None)
        cache_agg.pop(rb, None)
        disp_int[ra] = max(min(disp_int[ra], disp_int[rb]), 0.5 * disp_int[ra] + 0.5 * max(meilleur_b_mean, sigma_floor))
        del disp_int[rb]
        historique_couts.append(float(meilleur_cout))

        del stats_f[meilleur_key]
        a_deplacer = [k for k in stats_f if rb in k]
        for k in a_deplacer:
            st = stats_f.pop(k)
            autre = k[1] if k[0] == rb else k[0]
            if autre == ra:
                continue
            nk = (ra, autre) if ra < autre else (autre, ra)
            if nk not in stats_f:
                stats_f[nk] = st
            else:
                cur = stats_f[nk]
                cur[0] += st[0]
                cur[1] += st[1]
                if st[2] > cur[2]:
                    cur[2] = st[2]

    # Passe 2 : fusion non locale entre super-regions disjointes de meme materiau (moka_pot, s03, s15, lego)
    racines = sorted(membres.keys())
    changed = True
    while changed and len(racines) > 1:
        changed = False
        best_pair: tuple[int, int] | None = None
        best_d = float("inf")
        for idx_a in range(len(racines)):
            ra = racines[idx_a]
            for idx_b in range(idx_a + 1, len(racines)):
                rb = racines[idx_b]
                d_ab = _dist_racines(ra, rb)
                if d_ab < best_d:
                    best_d = d_ab
                    best_pair = (ra, rb)
        if best_pair is not None and best_d < config.tau_fusion * 0.88:
            ra, rb = best_pair
            parent[rb] = ra
            membres[ra].extend(membres[rb])
            del membres[rb]
            cache_agg.pop(ra, None)
            cache_agg.pop(rb, None)
            racines = sorted(membres.keys())
            historique_couts.append(float(best_d))
            changed = True

    # Passe 3 : absorption bornee des micro-eclats non distinctifs (protege les petits metaux Q14)
    aire_tot = float(aires.sum())
    seuil_micro = 0.008 * aire_tot
    racines = sorted(membres.keys())
    if len(racines) > 1:
        stats_f = construire_stats_frontieres()
        for r in list(racines):
            if r not in membres:
                continue
            a_r = float(aires[membres[r]].sum())
            if a_r >= seuil_micro:
                continue
            # Cherche le voisin le plus proche
            vois: list[tuple[float, int]] = []
            for (ra, rb), (lt, lsum, _) in stats_f.items():
                if ra == r or rb == r:
                    other = rb if ra == r else ra
                    if other in membres:
                        b_m = lsum / max(lt, 1e-12)
                        vois.append((b_m, other))
            if not vois:
                continue
            vois.sort(key=lambda t: t[0])
            b_best, target = vois[0]
            # Veto chromatique/physique : protege un petit bouton de laiton ou une bande bien contrastee
            if b_best < config.tau_barriere * 1.45:
                parent[r] = target
                membres[target].extend(membres[r])
                del membres[r]
                stats_f = construire_stats_frontieres()

    # Passe 4 : garde MDL/BIC et plafond k_max (P4)
    racines = sorted(membres.keys())
    n_eff = max(float(np.sum(obs >= 0.25)), 2.0)
    pen_mdl = config.penalite_mdl * np.log(n_eff) * (sigma_floor ** 2) * 1.8
    while len(racines) > max(1, int(config.k_max)):
        best_pair = None
        best_d = float("inf")
        for idx_a in range(len(racines)):
            ra = racines[idx_a]
            ia = np.array(membres[ra], dtype=np.int32)
            for idx_b in range(idx_a + 1, len(racines)):
                rb = racines[idx_b]
                ib = np.array(membres[rb], dtype=np.int32)
                d_ab = _distance_vecteurs_region(desc, ia, ib, config)
                if d_ab < best_d:
                    best_d = d_ab
                    best_pair = (ra, rb)
        if best_pair is None:
            break
        ra, rb = best_pair
        parent[rb] = ra
        membres[ra].extend(membres[rb])
        del membres[rb]
        racines = sorted(membres.keys())

    # Reduction finale MDL sur les paires tres faibles restantes
    while len(racines) > 1:
        best_pair = None
        best_gain = 0.0
        for idx_a in range(len(racines)):
            ra = racines[idx_a]
            ia = np.array(membres[ra], dtype=np.int32)
            wa = float(aires[ia].sum())
            for idx_b in range(idx_a + 1, len(racines)):
                rb = racines[idx_b]
                ib = np.array(membres[rb], dtype=np.int32)
                wb = float(aires[ib].sum())
                d_ab = _distance_vecteurs_region(desc, ia, ib, config)
                # Penalite de fusion = augmentation de somme des carres ponderee (Ward normalise)
                sse_inc = (wa * wb / max(wa + wb, 1.0)) / max(aire_tot, 1.0) * (d_ab ** 2) * n_eff
                gain = pen_mdl - sse_inc
                if gain > best_gain and d_ab < config.tau_barriere * 1.1:
                    best_gain = gain
                    best_pair = (ra, rb)
        if best_pair is None:
            break
        ra, rb = best_pair
        parent[rb] = ra
        membres[ra].extend(membres[rb])
        del membres[rb]
        racines = sorted(membres.keys())

    # Re-numerotation compacte 1..K
    racines = sorted(membres.keys())
    carte_rac = {r: idx + 1 for idx, r in enumerate(racines)}
    labels_reg = np.empty(R, dtype=np.int32)
    for r in range(R):
        labels_reg[r] = carte_rac[find(r)]

    return labels_reg, {
        "k_pred": len(racines),
        "n_fusions": len(historique_couts),
        "dernier_cout_fusion": historique_couts[-1] if historique_couts else 0.0,
    }


def _diffusion_harmonique_dirichlet(
    W: sparse.csr_matrix,
    labels_seeds: np.ndarray,
    masque_seeds: np.ndarray,
    k_pred: int,
    centroides_3d: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Random Walker / diffusion harmonique de Dirichlet (Grady 2006) pour etiqueter 100 % des regions V=1."""
    R = W.shape[0]
    labels_out = labels_seeds.copy().astype(np.int32)
    conf_out = np.where(masque_seeds, 1.0, 0.0).astype(np.float32)

    idx_s = np.nonzero(masque_seeds)[0]
    idx_u = np.nonzero(~masque_seeds)[0]
    if idx_u.size == 0 or idx_s.size == 0:
        if idx_u.size > 0:
            labels_out[idx_u] = 1
        return labels_out, conf_out
    if k_pred <= 1:
        labels_out[idx_u] = 1
        conf_out[idx_u] = 1.0
        return labels_out, conf_out

    # Laplacien combinatoire symetrique semi-defini positif L = D - W
    deg = np.asarray(W.sum(axis=1)).ravel()
    L = (sparse.diags(deg) - W).tocsc()
    L_uu = L[idx_u, :][:, idx_u] + sparse.eye(idx_u.size, format="csc") * 1e-8
    L_us = L[idx_u, :][:, idx_s]

    # One-hot des graines (|S|, K)
    Y_s = np.zeros((idx_s.size, k_pred), dtype=np.float64)
    for loc, g_idx in enumerate(idx_s):
        lab = int(labels_seeds[g_idx]) - 1
        if 0 <= lab < k_pred:
            Y_s[loc, lab] = 1.0

    rhs = -(L_us @ Y_s)
    try:
        P_u = spla.spsolve(L_uu, rhs)
        if P_u.ndim == 1:
            P_u = P_u[:, None]
    except Exception:
        P_u = np.zeros((idx_u.size, k_pred), dtype=np.float64)

    P_u = np.nan_to_num(P_u, nan=0.0, posinf=0.0, neginf=0.0)
    P_u = np.clip(P_u, 0.0, 1.0)
    row_sum = P_u.sum(axis=1)

    for loc, g_idx in enumerate(idx_u):
        if row_sum[loc] > 1e-6:
            p_row = P_u[loc] / row_sum[loc]
            labels_out[g_idx] = int(np.argmax(p_row)) + 1
            conf_out[g_idx] = float(np.max(p_row))
        elif centroides_3d is not None:
            # Secours pour une composante completement isolee : graine la plus proche en 3D
            dists = np.linalg.norm(centroides_3d[idx_s] - centroides_3d[g_idx][None, :], axis=1)
            nearest = int(idx_s[int(np.argmin(dists))])
            labels_out[g_idx] = int(labels_seeds[nearest])
            conf_out[g_idx] = 0.25
        else:
            labels_out[g_idx] = int(labels_seeds[idx_s[0]])
            conf_out[g_idx] = 0.25

    return labels_out, conf_out


def _projeter_labels_pixels_q16(
    dec: ResultatDecoupage,
    labels_regions: np.ndarray,
    conf_regions: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Projette les etiquettes de regions sur le masque pixel avec couverture Q16 == 100 %."""
    masque = np.asarray(dec.masque, dtype=bool)
    reg_map = np.asarray(dec.labels_regions, dtype=np.int32)
    carte = np.zeros(masque.shape, dtype=np.int32)
    conf = np.zeros(masque.shape, dtype=np.float32)

    if not masque.any():
        return carte, conf, 1.0

    R = len(labels_regions)
    ok = masque & (reg_map >= 0) & (reg_map < R)
    if ok.any():
        carte[ok] = labels_regions[reg_map[ok]].astype(np.int32)
        if conf_regions is not None:
            conf[ok] = np.clip(conf_regions[reg_map[ok]], 0.0, 1.0).astype(np.float32)
        else:
            conf[ok] = 1.0

    # Q16 strict : tout pixel du masque non couvert recoit le label du pixel couvert le plus proche
    manque = masque & (carte <= 0)
    if manque.any():
        valides = masque & (carte > 0)
        if valides.any():
            _, idx = ndimage.distance_transform_edt(~valides, return_indices=True)
            carte[manque] = carte[idx[0][manque], idx[1][manque]]
            conf[manque] = np.minimum(conf[idx[0][manque], idx[1][manque]], 0.25)
        else:
            carte[masque] = 1
            conf[masque] = 0.1

    couv = float(np.mean(carte[masque] > 0))
    return carte, conf, couv


def resoudre_segmentation(
    dec: ResultatDecoupage,
    desc: DescripteursRegions,
    config: ConfigSolveur | None = None,
) -> ResultatSegmentation:
    """Execute la Percee 3 : test K=1, graphe 2 echelles, diffusion spectrale, UCM/MDL P4 et V=1 Q16."""
    cfg = config if config is not None else ConfigSolveur()
    R = int(desc.n_regions)
    if R != dec.n_regions:
        raise ValueError(f"Incoherence n_regions : decoupage={dec.n_regions}, descripteurs={R}")

    sigma_floor = float(cfg.extra.get("sigma_floor", max(cfg.tau_homogeneite * 0.25, 0.04)))

    if R == 0 or not np.asarray(dec.masque, dtype=bool).any():
        masque = np.asarray(dec.masque, dtype=bool)
        return ResultatSegmentation(
            carte_labels=np.zeros(masque.shape, dtype=np.int32),
            masque=masque,
            k_pred=0,
            couverture_masque=1.0,
            labels_regions=np.zeros((R,), dtype=np.int32),
            confiance=np.zeros(masque.shape, dtype=np.float32),
            diagnostics={"raison": "masque_vide"},
        )

    if R == 1:
        labels_r = np.array([1], dtype=np.int32)
        conf_r = np.array([1.0], dtype=np.float32)
        carte, conf, couv = _projeter_labels_pixels_q16(dec, labels_r, conf_r)
        return ResultatSegmentation(
            carte_labels=carte,
            masque=np.asarray(dec.masque, dtype=bool),
            k_pred=1,
            couverture_masque=couv,
            labels_regions=labels_r,
            confiance=conf,
            diagnostics={"raison": "region_unique"},
        )

    d_edges = distances_paires_regions(desc, dec.aretes, cfg)
    W, sigma_loc, barrier_edges = _construire_graphe_deux_echelles(dec, desc, d_edges, cfg, sigma_floor)
    emb, evals = _plongement_spectral_diffusion(W, n_dim=min(cfg.k_max, max(R - 1, 2)), t_diff=2)

    if cfg.regime_v1:
        # Regime V=1 : prototypes sur les regions a forte observabilite + diffusion harmonique de Dirichlet
        obs = np.clip(np.asarray(desc.observabilite, dtype=np.float64), 0.0, 1.0)
        seuil_seed = max(float(np.percentile(obs, 55.0)), 0.30)
        masque_seeds = obs >= seuil_seed
        min_seeds = min(R, max(2, int(np.ceil(0.20 * R))))
        if int(masque_seeds.sum()) < min_seeds:
            top_idx = np.argsort(-obs)[:min_seeds]
            masque_seeds = np.zeros(R, dtype=bool)
            masque_seeds[top_idx] = True

        # Sous-graphe sur les graines uniquement pour estimer K (P4) et les prototypes
        idx_s = np.nonzero(masque_seeds)[0]
        carte_s = {int(g): loc for loc, g in enumerate(idx_s)}
        aretes_s_list: list[tuple[int, int]] = []
        len_s_list: list[float] = []
        score_s_list: list[float] = []
        for e_idx in range(dec.aretes.shape[0]):
            a, b = int(dec.aretes[e_idx, 0]), int(dec.aretes[e_idx, 1])
            if a in carte_s and b in carte_s:
                aretes_s_list.append((carte_s[a], carte_s[b]))
                len_s_list.append(float(dec.longueurs_frontiere[e_idx]))
                score_s_list.append(float(dec.scores_frontiere[e_idx]))

        # Si les graines ne sont pas adjacentes, ajoute leurs arêtes k-NN pour permettre la fusion
        aretes_s = np.array(aretes_s_list, dtype=np.int32) if aretes_s_list else np.zeros((0, 2), dtype=np.int32)
        dec_s = ResultatDecoupage(
            labels_regions=np.full((1, 1), -1, dtype=np.int32),
            masque=np.ones((1, 1), dtype=bool),
            n_regions=int(idx_s.size),
            aires_px=dec.aires_px[idx_s],
            centroides_3d=dec.centroides_3d[idx_s],
            normales_3d=dec.normales_3d[idx_s],
            aretes=aretes_s,
            longueurs_frontiere=np.array(len_s_list, dtype=np.float32),
            scores_frontiere=np.array(score_s_list, dtype=np.float32),
        )
        cconf_arr = desc.diagnostics.get("chroma_conf")
        desc_s = DescripteursRegions(
            n_regions=int(idx_s.size),
            profil_speculaire=desc.profil_speculaire[idx_s],
            energie_speculaire=desc.energie_speculaire[idx_s],
            rugosite_effective=desc.rugosite_effective[idx_s],
            chroma_speculaire=desc.chroma_speculaire[idx_s],
            score_metallique=desc.score_metallique[idx_s],
            relief_spectral=desc.relief_spectral[idx_s],
            energie_relief=desc.energie_relief[idx_s],
            observabilite=desc.observabilite[idx_s],
            score_cavite=desc.score_cavite[idx_s],
            diagnostics={
                "chroma_conf": (
                    cconf_arr[idx_s]
                    if isinstance(cconf_arr, np.ndarray) and cconf_arr.size == R
                    else np.ones(idx_s.size, dtype=np.float32)
                )
            },
        )
        d_edges_s = distances_paires_regions(desc_s, aretes_s, cfg)
        est_homog_s, diag_h = _test_homogeneite_k1(dec_s, desc_s, d_edges_s, cfg, sigma_floor)
        if est_homog_s:
            labels_s = np.ones(idx_s.size, dtype=np.int32)
            k_pred = 1
            diag_merge = {"k_pred": 1, "regime_v1_homog": True}
        else:
            labels_s, diag_merge = _fusion_hierarchique_ucm_p4(dec_s, desc_s, d_edges_s, cfg, sigma_floor)
            k_pred = int(labels_s.max())

        labels_seeds = np.zeros(R, dtype=np.int32)
        labels_seeds[idx_s] = labels_s
        labels_reg, conf_reg = _diffusion_harmonique_dirichlet(
            W=W,
            labels_seeds=labels_seeds,
            masque_seeds=masque_seeds,
            k_pred=k_pred,
            centroides_3d=dec.centroides_3d,
        )
        carte, conf, couv = _projeter_labels_pixels_q16(dec, labels_reg, conf_reg)
        return ResultatSegmentation(
            carte_labels=carte,
            masque=np.asarray(dec.masque, dtype=bool),
            k_pred=int(k_pred),
            couverture_masque=couv,
            labels_regions=labels_reg,
            confiance=conf,
            diagnostics={
                "regime_v1": True,
                "n_seeds": int(idx_s.size),
                "homogeneite": diag_h,
                "fusion": diag_merge,
                "evals_laplacien": evals[: min(8, len(evals))].tolist(),
                "diffusion_dim": int(emb.shape[1]),
                "sigma_floor": sigma_floor,
            },
        )

    # Regime multi-vues / standard
    est_homog, diag_h = _test_homogeneite_k1(dec, desc, d_edges, cfg, sigma_floor)
    if est_homog:
        labels_reg = np.ones(R, dtype=np.int32)
        conf_reg = np.ones(R, dtype=np.float32)
        carte, conf, couv = _projeter_labels_pixels_q16(dec, labels_reg, conf_reg)
        return ResultatSegmentation(
            carte_labels=carte,
            masque=np.asarray(dec.masque, dtype=bool),
            k_pred=1,
            couverture_masque=couv,
            labels_regions=labels_reg,
            confiance=conf,
            diagnostics={
                "regime_v1": False,
                "homogeneite": diag_h,
                "evals_laplacien": evals[: min(8, len(evals))].tolist(),
                "sigma_floor": sigma_floor,
            },
        )

    labels_reg, diag_merge = _fusion_hierarchique_ucm_p4(dec, desc, d_edges, cfg, sigma_floor)
    k_pred = int(labels_reg.max())
    conf_reg = np.clip(0.5 + 0.5 * np.asarray(desc.observabilite, dtype=np.float32), 0.1, 1.0)
    carte, conf, couv = _projeter_labels_pixels_q16(dec, labels_reg, conf_reg)

    return ResultatSegmentation(
        carte_labels=carte,
        masque=np.asarray(dec.masque, dtype=bool),
        k_pred=k_pred,
        couverture_masque=couv,
        labels_regions=labels_reg,
        confiance=conf,
        diagnostics={
            "regime_v1": False,
            "homogeneite": diag_h,
            "fusion": diag_merge,
            "evals_laplacien": evals[: min(8, len(evals))].tolist(),
            "diffusion_dim": int(emb.shape[1]),
            "barrier_q90": float(np.percentile(barrier_edges, 90.0)) if barrier_edges.size else 0.0,
            "sigma_loc_med": float(np.median(sigma_loc)),
            "sigma_floor": sigma_floor,
        },
    )

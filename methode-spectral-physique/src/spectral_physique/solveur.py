"""Solveur spectral sur graphe geodesique tolerant a l'usure spatiale (Q15), selection P4 et V=1 (Q16).

100 % CPU, 0 reseau neuronal, 0 VFM, zero routeur par nom de scene.
"""

from __future__ import annotations

from collections import deque
import heapq
import math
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
    if R <= 2 or R > 1200:
        return np.zeros((R, 0), dtype=np.float64), np.zeros((0,), dtype=np.float64)
    deg = np.asarray(W.sum(axis=1)).ravel()
    inv_sqrt = np.where(deg > 1e-12, 1.0 / np.sqrt(np.maximum(deg, 1e-12)), 0.0)
    D_inv = sparse.diags(inv_sqrt)
    L_sym = sparse.eye(R, format="csr") - D_inv @ W @ D_inv

    m = min(max(n_dim + 1, 3), 7, R)
    if R <= 250:
        L_dense = L_sym.toarray()
        L_dense = 0.5 * (L_dense + L_dense.T)
        evals, evecs = np.linalg.eigh(L_dense)
        evals = evals[:m]
        evecs = evecs[:, :m]
    else:
        try:
            evals, evecs = spla.eigsh(L_sym, k=min(m, R - 1), which="SM", tol=1e-2, maxiter=150)
            order = np.argsort(evals)
            evals = evals[order]
            evecs = evecs[:, order]
        except Exception:
            return np.zeros((R, 0), dtype=np.float64), np.zeros((0,), dtype=np.float64)

    evals = np.clip(evals, 0.0, 2.0)
    mu = np.clip(1.0 - evals, 0.0, 1.0)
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
    """Fusion hierarchique O(E log E) guidee par barriere geodesique (Q15) + fusion non locale + MDL/BIC (P4).

    Utilise un tas binaire (`heapq`), des statistiques suffisantes additives O(1) et une matrice de
    distances vectorisee (K, K) mise a jour uniquement pour la ligne/colonne fusionnee (< 1 s sur R=5000).
    """
    R = desc.n_regions
    aires = np.maximum(np.asarray(dec.aires_px, dtype=np.float64), 1.0)
    obs = np.clip(np.asarray(desc.observabilite, dtype=np.float64), 0.0, 1.0)
    cav = np.clip(np.asarray(desc.score_cavite, dtype=np.float64), 0.0, 1.0)

    # Pre-extraction des statistiques suffisantes additives par region (O(1) par fusion)
    prof_all = np.asarray(desc.profil_speculaire, dtype=np.float64)
    M_spec = max(prof_all.shape[1] - 3, 1)
    f0_all = np.maximum(np.asarray(desc.energie_speculaire, dtype=np.float64), 0.0)
    log_alpha_all = np.log(np.clip(np.asarray(desc.rugosite_effective, dtype=np.float64), 1e-3, 2.0))
    chroma_all = np.asarray(desc.chroma_speculaire, dtype=np.float64)
    metal_all = np.clip(np.asarray(desc.score_metallique, dtype=np.float64), 0.0, 1.0)
    rel_sp_all = np.asarray(desc.relief_spectral, dtype=np.float64)
    rel_e_all = np.maximum(np.asarray(desc.energie_relief, dtype=np.float64), 0.0)
    D_rel = max(rel_sp_all.shape[1], 1)

    cconf_raw = desc.diagnostics.get("chroma_conf")
    if isinstance(cconf_raw, np.ndarray) and cconf_raw.size == R:
        cconf_all = np.clip(cconf_raw.astype(np.float64), 0.0, 1.0)
    else:
        cconf_all = np.full(R, 0.5, dtype=np.float64)

    w_sum = np.maximum(obs, 1e-3).copy()
    wc_sum = (w_sum * np.maximum(cconf_all, 1e-3)).copy()
    prof_sum = prof_all * w_sum[:, None]
    f0_sum = f0_all * w_sum
    log_a_sum = log_alpha_all * w_sum
    chr_sum = chroma_all * wc_sum[:, None]
    metal_sum = metal_all * w_sum
    rel_sp_sum = rel_sp_all * w_sum[:, None]
    rel_e_sum = rel_e_all * w_sum
    obs_sum = obs * w_sum
    cav_sum = cav * w_sum
    cconf_sum = cconf_all * w_sum
    aire_c = aires.copy()

    w_spec_cfg = float(config.poids_speculaire)
    w_chr_cfg = float(config.poids_chroma_metal)
    w_rel_cfg = float(config.poids_relief)
    inv_log6 = 1.0 / float(np.log(6.0))
    sqrt_15 = float(np.sqrt(1.5))
    inv_sqrt_drel = 1.0 / float(np.sqrt(D_rel))
    tau_f = float(config.tau_fusion)
    tau_b = float(config.tau_barriere)
    seuil_glob = 0.55 * tau_f
    inv_denom_glob = 1.0 / max(0.45 * tau_f, 1e-6)
    has_sheen = prof_all.shape[1] > M_spec + 2

    # Copie en listes Python de flottants pour eviter l'overhead NumPy (100x plus rapide dans le tas)
    w_l = w_sum.tolist()
    wc_l = wc_sum.tolist()
    f0_l = f0_sum.tolist()
    la_l = log_a_sum.tolist()
    mt_l = metal_sum.tolist()
    cc_l = cconf_sum.tolist()
    re_l = rel_e_sum.tolist()
    sh_l = prof_sum[:, M_spec + 2].tolist() if has_sheen else [0.0] * R
    prof_l = prof_sum[:, :M_spec].tolist()
    chr_l = chr_sum.tolist()
    rsp_l = rel_sp_sum.tolist()
    aire_l = aire_c.tolist()

    def _dist_deux_racines(ra: int, rb: int) -> float:
        iwa = 1.0 / w_l[ra]
        iwb = 1.0 / w_l[rb]
        # Speculaire (math pur scalaire)
        f0a = f0_l[ra] * iwa
        if f0a < 0.0:
            f0a = 0.0
        f0b = f0_l[rb] * iwb
        if f0b < 0.0:
            f0b = 0.0
        d_f0 = abs(math.log1p(f0a * 20.0) - math.log1p(f0b * 20.0)) * (1.0 / 1.5)
        gate_s = math.sqrt((f0a / (f0a + 0.025)) * (f0b / (f0b + 0.025)))
        d_spec_sq = (0.95 * d_f0) ** 2
        if gate_s > 1e-4:
            pa = prof_l[ra]
            pb = prof_l[rb]
            sa = 0.0
            sb = 0.0
            for k in range(M_spec):
                va = pa[k] * iwa
                vb = pb[k] * iwb
                if va > 0.0:
                    sa += va
                if vb > 0.0:
                    sb += vb
            hell = 0.0
            isa = (1.0 / sa) if sa > 1e-12 else 0.0
            isb = (1.0 / sb) if sb > 1e-12 else 0.0
            for k in range(M_spec):
                va = pa[k] * iwa * isa
                vb = pb[k] * iwb * isb
                sqa = math.sqrt(va) if va > 0.0 else 0.0
                sqb = math.sqrt(vb) if vb > 0.0 else 0.0
                diff = sqa - sqb
                hell += diff * diff
            d_lobe = math.sqrt(0.5 * hell)
            d_alpha = abs(la_l[ra] * iwa - la_l[rb] * iwb) * inv_log6
            if has_sheen:
                sha = sh_l[ra] * iwa
                sha = 0.0 if sha < 0.0 else (1.0 if sha > 1.0 else sha)
                shb = sh_l[rb] * iwb
                shb = 0.0 if shb < 0.0 else (1.0 if shb > 1.0 else shb)
                d_sh = abs(sha - shb)
            else:
                d_sh = 0.0
            t_s = gate_s * (0.75 * d_lobe + 0.85 * d_alpha + 0.30 * d_sh)
            d_spec_sq += t_s * t_s

        # Chromaticite & metallicite Q14
        ma = mt_l[ra] * iwa
        ma = 0.0 if ma < 0.0 else (1.0 if ma > 1.0 else ma)
        mb = mt_l[rb] * iwb
        mb = 0.0 if mb < 0.0 else (1.0 if mb > 1.0 else mb)
        d_m = abs(ma - mb)
        cca = cc_l[ra] * iwa
        ccb = cc_l[rb] * iwb
        gate_c = (ma if ma < mb else mb) * (cca if cca < ccb else ccb)
        d_chr_sq = (0.85 * d_m) ** 2
        if gate_c > 1e-4:
            iwca = 1.0 / wc_l[ra]
            iwcb = 1.0 / wc_l[rb]
            ca = chr_l[ra]
            cb = chr_l[rb]
            dc0 = ca[0] * iwca - cb[0] * iwcb
            dc1 = ca[1] * iwca - cb[1] * iwcb
            dc2 = ca[2] * iwca - cb[2] * iwcb
            t_c = 1.85 * gate_c * math.sqrt(dc0 * dc0 + dc1 * dc1 + dc2 * dc2) * sqrt_15
            d_chr_sq += t_c * t_c

        # Micro-relief 2,5D (echelle physique 0.10 rad)
        rea = re_l[ra] * iwa
        if rea < 0.0:
            rea = 0.0
        reb = re_l[rb] * iwb
        if reb < 0.0:
            reb = 0.0
        d_re = abs(math.log1p(rea * 10.0) - math.log1p(reb * 10.0))
        d_rel_sq = (1.20 * d_re) ** 2
        mre = rea if rea > reb else reb
        if mre > 1e-5:
            gate_r = mre / (mre + 0.05)
            rpa = rsp_l[ra]
            rpb = rsp_l[rb]
            s_rp = 0.0
            for k in range(D_rel):
                drk = rpa[k] * iwa - rpb[k] * iwb
                s_rp += drk * drk
            t_r = 0.80 * gate_r * math.sqrt(s_rp) * inv_sqrt_drel
            d_rel_sq += t_r * t_r

        return math.sqrt(w_spec_cfg * w_spec_cfg * d_spec_sq + w_chr_cfg * w_chr_cfg * d_chr_sq + w_rel_cfg * w_rel_cfg * d_rel_sq)

    def _cout_paire_locale(ra: int, rb: int, lt: float, lsum: float) -> tuple[float, float]:
        b_mean = lsum / (lt if lt > 1e-12 else 1e-12)
        da = disp_int[ra]
        db = disp_int[rb]
        sig_ab = 0.5 * (da + db)
        if sig_ab < sigma_floor:
            sig_ab = sigma_floor
        # Evite tout calcul de distance globale quand w_glob == 0 (majorite des fusions internes)
        if b_mean <= seuil_glob:
            cout = b_mean
        else:
            w_glob = (b_mean - seuil_glob) * inv_denom_glob
            if w_glob > 0.5:
                w_glob = 0.5
            d_glob = _dist_deux_racines(ra, rb)
            cap = 2.0 * (b_mean if b_mean > sig_ab else sig_ab)
            cout = (1.0 - w_glob) * b_mean + w_glob * (d_glob if d_glob < cap else cap)
        if b_mean <= 1.45 * sig_ab and b_mean < tau_b * 0.90:
            cout *= 0.80
        return cout, b_mean

    def _fusionner_stats(ra: int, rb: int) -> None:
        w_l[ra] += w_l[rb]
        wc_l[ra] += wc_l[rb]
        f0_l[ra] += f0_l[rb]
        la_l[ra] += la_l[rb]
        mt_l[ra] += mt_l[rb]
        cc_l[ra] += cc_l[rb]
        re_l[ra] += re_l[rb]
        if has_sheen:
            sh_l[ra] += sh_l[rb]
        pa = prof_l[ra]
        pb = prof_l[rb]
        for k in range(M_spec):
            pa[k] += pb[k]
        ca = chr_l[ra]
        cb = chr_l[rb]
        ca[0] += cb[0]
        ca[1] += cb[1]
        ca[2] += cb[2]
        rpa = rsp_l[ra]
        rpb = rsp_l[rb]
        for k in range(D_rel):
            rpa[k] += rpb[k]
        obs_sum[ra] += obs_sum[rb]
        cav_sum[ra] += cav_sum[rb]
        aire_l[ra] += aire_l[rb]

    # Union-find + adjacence incrementale + tas binaire O(E log E)
    parent = list(range(R))
    alive = [True] * R
    version = [0] * R
    disp_int = [sigma_floor] * R
    adj: list[dict[int, list[float]]] = [{} for _ in range(R)]

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    aretes = np.asarray(dec.aretes, dtype=np.int32)
    longueurs = np.maximum(np.asarray(dec.longueurs_frontiere, dtype=np.float64), 1.0)
    for e_idx in range(aretes.shape[0]):
        a = int(aretes[e_idx, 0])
        b = int(aretes[e_idx, 1])
        if a == b:
            continue
        le = float(longueurs[e_idx]) if e_idx < longueurs.size else 1.0
        de = float(d_edges[e_idx])
        da = adj[a]
        if b in da:
            st = da[b]
            st[0] += le
            st[1] += le * de
            if de > st[2]:
                st[2] = de
        else:
            st = [le, le * de, de]
            da[b] = st
            adj[b][a] = st

    # Passe 1 : fusion locale RAG via heapq (O(E log E))
    heap: list[tuple[float, float, int, int, int, int]] = []
    for a in range(R):
        for b, st in adj[a].items():
            if b > a:
                cout, b_mean = _cout_paire_locale(a, b, st[0], st[1])
                if cout < tau_f:
                    heapq.heappush(heap, (cout, b_mean, a, b, 0, 0))

    historique_couts: list[float] = []
    while heap:
        cout, b_mean, ra, rb, va, vb = heapq.heappop(heap)
        if cout >= tau_f:
            break
        if not (alive[ra] and alive[rb]) or version[ra] != va or version[rb] != vb:
            continue
        # Toujours fusionner la plus petite liste d'adjacence dans la plus grande
        if len(adj[rb]) > len(adj[ra]):
            ra, rb = rb, ra
        parent[rb] = ra
        alive[rb] = False
        version[ra] += 1
        _fusionner_stats(ra, rb)
        disp_int[ra] = max(min(disp_int[ra], disp_int[rb]), 0.5 * disp_int[ra] + 0.5 * max(b_mean, sigma_floor))
        historique_couts.append(float(cout))

        # Mise a jour incrementale des aretes incidentes a rb -> ra
        adj_ra = adj[ra]
        adj_rb = adj[rb]
        adj_ra.pop(rb, None)
        adj_rb.pop(ra, None)
        for nb, st_rb in adj_rb.items():
            if not alive[nb] or nb == ra:
                continue
            adj[nb].pop(rb, None)
            if nb in adj_ra:
                st = adj_ra[nb]
                st[0] += st_rb[0]
                st[1] += st_rb[1]
                if st_rb[2] > st[2]:
                    st[2] = st_rb[2]
            else:
                st = [st_rb[0], st_rb[1], st_rb[2]]
                adj_ra[nb] = st
                adj[nb][ra] = st
        adj_rb.clear()

        # Re-empile uniquement les voisins de ra (O(deg(ra)))
        v_ra = version[ra]
        for nb, st in adj_ra.items():
            if not alive[nb]:
                continue
            c_new, b_new = _cout_paire_locale(ra, nb, st[0], st[1])
            if c_new < tau_f:
                heapq.heappush(heap, (c_new, b_new, ra, nb, v_ra, version[nb]))

    # Passe 3 avant Passes 2/4 : absorption incrementale des micro-eclats non distinctifs
    # (reduit K tres vite sur les grands graphes d4 tout en protegeant les petits metaux Q14)
    aire_tot = float(aires.sum())
    seuil_micro = 0.008 * aire_tot
    micro_cands = [r for r in range(R) if alive[r] and aire_l[r] < seuil_micro]
    micro_cands.sort(key=lambda r: aire_l[r])
    for r in micro_cands:
        if not alive[r] or aire_l[r] >= seuil_micro:
            continue
        adj_r = adj[r]
        if not adj_r:
            continue
        b_best = float("inf")
        target = -1
        for nb, st in adj_r.items():
            if not alive[nb]:
                continue
            b_m = st[1] / max(st[0], 1e-12)
            if b_m < b_best:
                b_best = b_m
                target = nb
        if target >= 0 and b_best < tau_b * 1.45:
            parent[r] = target
            alive[r] = False
            _fusionner_stats(target, r)
            adj_t = adj[target]
            adj_t.pop(r, None)
            adj_r.pop(target, None)
            for nb, st_r in adj_r.items():
                if not alive[nb] or nb == target:
                    continue
                adj[nb].pop(r, None)
                if nb in adj_t:
                    st = adj_t[nb]
                    st[0] += st_r[0]
                    st[1] += st_r[1]
                    if st_r[2] > st[2]:
                        st[2] = st_r[2]
                else:
                    st = [st_r[0], st_r[1], st_r[2]]
                    adj_t[nb] = st
                    adj[nb][target] = st
            adj_r.clear()

    # Passes 2 & 4 : fusion non locale + garde k_max + reduction MDL/BIC
    # Utilise une matrice vectorisee (K, K) mise a jour sur la seule ligne/colonne fusionnee
    racines = [r for r in range(R) if alive[r]]
    K_cur = len(racines)

    def _construire_desc_racines(r_list: list[int]) -> DescripteursRegions:
        rr = np.array(r_list, dtype=np.int32)
        iw = 1.0 / np.array([w_l[i] for i in r_list], dtype=np.float64)
        iwc = 1.0 / np.array([wc_l[i] for i in r_list], dtype=np.float64)
        prof_k = np.zeros((len(r_list), prof_all.shape[1]), dtype=np.float32)
        for loc, ri in enumerate(r_list):
            prof_k[loc, :M_spec] = np.array(prof_l[ri], dtype=np.float64) * iw[loc]
            if has_sheen:
                prof_k[loc, M_spec + 2] = sh_l[ri] * iw[loc]
        return DescripteursRegions(
            n_regions=len(r_list),
            profil_speculaire=prof_k,
            energie_speculaire=(np.array([f0_l[i] for i in r_list], dtype=np.float64) * iw).astype(np.float32),
            rugosite_effective=np.exp(np.array([la_l[i] for i in r_list], dtype=np.float64) * iw).astype(np.float32),
            chroma_speculaire=(np.array([chr_l[i] for i in r_list], dtype=np.float64) * iwc[:, None]).astype(np.float32),
            score_metallique=(np.array([mt_l[i] for i in r_list], dtype=np.float64) * iw).astype(np.float32),
            relief_spectral=(np.array([rsp_l[i] for i in r_list], dtype=np.float64) * iw[:, None]).astype(np.float32),
            energie_relief=(np.array([re_l[i] for i in r_list], dtype=np.float64) * iw).astype(np.float32),
            observabilite=(np.array([obs_sum[i] for i in r_list], dtype=np.float64) * iw).astype(np.float32),
            score_cavite=(np.array([cav_sum[i] for i in r_list], dtype=np.float64) * iw).astype(np.float32),
            diagnostics={"chroma_conf": (np.array([cc_l[i] for i in r_list], dtype=np.float64) * iw).astype(np.float32)},
        )

    if K_cur > 1:
        # Si K_cur reste tres eleve (> 400), pre-fusion rapide sur le plus proche voisin global
        if K_cur > 400:
            racines.sort(key=lambda r: -aire_l[r])
            kept = racines[:400]
            rest = racines[400:]
            d_kept = _construire_desc_racines(kept)
            d_rest = _construire_desc_racines(rest)
            for idx_r, r_small in enumerate(rest):
                p_pairs = np.column_stack([np.zeros(len(kept), dtype=np.int32), np.arange(1, len(kept) + 1, dtype=np.int32)])
                comb = DescripteursRegions(
                    n_regions=len(kept) + 1,
                    profil_speculaire=np.vstack([d_rest.profil_speculaire[idx_r : idx_r + 1], d_kept.profil_speculaire]),
                    energie_speculaire=np.concatenate([d_rest.energie_speculaire[idx_r : idx_r + 1], d_kept.energie_speculaire]),
                    rugosite_effective=np.concatenate([d_rest.rugosite_effective[idx_r : idx_r + 1], d_kept.rugosite_effective]),
                    chroma_speculaire=np.vstack([d_rest.chroma_speculaire[idx_r : idx_r + 1], d_kept.chroma_speculaire]),
                    score_metallique=np.concatenate([d_rest.score_metallique[idx_r : idx_r + 1], d_kept.score_metallique]),
                    relief_spectral=np.vstack([d_rest.relief_spectral[idx_r : idx_r + 1], d_kept.relief_spectral]),
                    energie_relief=np.concatenate([d_rest.energie_relief[idx_r : idx_r + 1], d_kept.energie_relief]),
                    observabilite=np.concatenate([d_rest.observabilite[idx_r : idx_r + 1], d_kept.observabilite]),
                    score_cavite=np.concatenate([d_rest.score_cavite[idx_r : idx_r + 1], d_kept.score_cavite]),
                    diagnostics={
                        "chroma_conf": np.concatenate(
                            [d_rest.diagnostics["chroma_conf"][idx_r : idx_r + 1], d_kept.diagnostics["chroma_conf"]]
                        )
                    },
                )
                d_to_k = distances_paires_regions(comb, p_pairs, config)
                tgt = kept[int(np.argmin(d_to_k))]
                parent[r_small] = tgt
                alive[r_small] = False
                _fusionner_stats(tgt, r_small)
            racines = kept
            K_cur = len(racines)

        desc_k = _construire_desc_racines(racines)
        D_mat = _construire_matrice_distances_complete(desc_k, config)
        np.fill_diagonal(D_mat, np.inf)
        W_vec = np.array([aire_l[r] for r in racines], dtype=np.float64)
        actif_k = np.ones(K_cur, dtype=bool)
        k_live = K_cur

        def _maj_ligne_col(ia: int, ib: int) -> None:
            ra, rb = racines[ia], racines[ib]
            parent[rb] = ra
            alive[rb] = False
            _fusionner_stats(ra, rb)
            W_vec[ia] += W_vec[ib]
            actif_k[ib] = False
            D_mat[ib, :] = np.inf
            D_mat[:, ib] = np.inf
            # Met a jour uniquement la ligne/colonne ia
            autres = np.nonzero(actif_k & (np.arange(K_cur) != ia))[0]
            if autres.size == 0:
                return
            for jb in autres:
                dv = _dist_deux_racines(ra, racines[int(jb)])
                D_mat[ia, jb] = dv
                D_mat[jb, ia] = dv

        # Passe 2 : fusion non locale des super-regions disjointes de meme materiau
        seuil_nl = tau_f * 0.88
        while k_live > 1:
            flat_idx = int(np.argmin(D_mat))
            ia, ib = divmod(flat_idx, K_cur)
            best_d = float(D_mat[ia, ib])
            if best_d >= seuil_nl:
                break
            historique_couts.append(best_d)
            _maj_ligne_col(ia, ib)
            k_live -= 1

        # Passe 4a : plafond k_max
        k_cap = max(1, int(config.k_max))
        while k_live > k_cap:
            flat_idx = int(np.argmin(D_mat))
            ia, ib = divmod(flat_idx, K_cur)
            if not np.isfinite(D_mat[ia, ib]):
                break
            _maj_ligne_col(ia, ib)
            k_live -= 1

        # Passe 4b : reduction finale MDL/BIC sur les paires faibles restantes
        n_eff = max(float(np.sum(obs >= 0.25)), 2.0)
        pen_mdl = config.penalite_mdl * np.log(n_eff) * (sigma_floor ** 2) * 1.8
        seuil_mdl = tau_b * 1.1
        while k_live > 1:
            w_pair = (W_vec[:, None] * W_vec[None, :]) / np.maximum(W_vec[:, None] + W_vec[None, :], 1.0)
            sse_inc = (w_pair / max(aire_tot, 1.0)) * (D_mat ** 2) * n_eff
            gain = np.where((D_mat < seuil_mdl) & np.isfinite(D_mat), pen_mdl - sse_inc, -np.inf)
            flat_idx = int(np.argmax(gain))
            ia, ib = divmod(flat_idx, K_cur)
            if gain[ia, ib] <= 0.0:
                break
            _maj_ligne_col(ia, ib)
            k_live -= 1

        racines = [racines[i] for i in range(K_cur) if actif_k[i]]

    # Re-numerotation compacte 1..K
    racines_sorted = sorted(racines)
    carte_rac = {r: idx + 1 for idx, r in enumerate(racines_sorted)}
    labels_reg = np.empty(R, dtype=np.int32)
    for r in range(R):
        labels_reg[r] = carte_rac[find(r)]

    return labels_reg, {
        "k_pred": len(racines_sorted),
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

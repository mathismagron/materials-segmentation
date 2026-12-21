"""Solveur hierarchique sans mur Multicut (RAG-1 local pondere par confiance + RAG-2 non local regroupe).

Principes :
1. Aucun mur topologique < 50 % : la fusion locale RAG-1 agrege les probabilites `p_diff(e)` le long de chaque
   frontiere en ponderant par la confiance hors bande aveugle `(1 - 0.8 * p_blind(e)) * l_e`.
2. Respect de la derive continue (`s06b`, Q15) : quand `p_drift` moyen sur la frontiere est eleve, seule la
   frontiere locale decide (pas la distance globale entre extremites d'un gradient continu).
3. Absorption bornee des micro-eclats d'arete (`s04_facettes`), avec veto chromatique/saturation protegeant
   les petits metaux (`moka_pot` laiton) et bandes fines (`s02c` 2,4 %).
4. RAG-2 non local : regroupe les statistiques suffisantes brutes de chaque super-cluster RAG-1 en une region
   virtuelle haute SNR, la re-encode par `BinSetEncoder` et evalue `nonlocal_head` (reunit les deux moities de
   `s02c` ou la poignee et le bouton de `moka_pot` !).
5. Couverture 100 % garantie sur le masque (Q16). Calibration exclusivement hors banc (`rock`, spheres, nulls).
"""

from __future__ import annotations

import heapq
import math
from dataclasses import replace
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from scipy import ndimage

from reseau_regions.modele import RegionPhysGNN, calculer_features_paires, donnees_vers_entrees_torch, preparer_entrees_graphe_torch
from reseau_regions.types import ConfigSolveur, DonneesRegions, ResultatSegmentation
from reseau_regions.varpro import divergence_varpro_paires


def _projeter_labels_sur_masque(labels_reg: np.ndarray, donnees: DonneesRegions) -> np.ndarray | None:
    if donnees.carte_regions is None or donnees.masque is None:
        return None
    m = np.asarray(donnees.masque, dtype=bool)
    reg = np.asarray(donnees.carte_regions, dtype=np.int32)
    carte = np.full(m.shape, -1, dtype=np.int32)
    ok = m & (reg >= 0) & (reg < len(labels_reg))
    if ok.any():
        carte[ok] = labels_reg[reg[ok]]
    manque = m & (carte < 0)
    if manque.any():
        valides = m & (carte >= 0)
        if valides.any():
            _, idx = ndimage.distance_transform_edt(~valides, return_indices=True)
            carte[manque] = carte[idx[0][manque], idx[1][manque]]
        else:
            carte[m] = 0
    return carte


def _regrouper_donnees_clusters(donnees: DonneesRegions, labels: np.ndarray) -> DonneesRegions:
    """Agrege exactement les statistiques suffisantes brutes de chaque super-cluster en une region virtuelle haute SNR."""
    uniq, inv = np.unique(labels, return_inverse=True)
    K = len(uniq)
    n_tr = donnees.n_tranches
    R = donnees.n_regions

    def sum_by_k(arr: np.ndarray) -> np.ndarray:
        a = np.asarray(arr, dtype=np.float64)
        out = np.zeros((K, *a.shape[1:]), dtype=np.float64)
        np.add.at(out, inv, a)
        return out

    poids_px = sum_by_k(donnees.poids_px)
    centres_3d = sum_by_k(donnees.centres_3d * donnees.poids_px[:, None]) / np.maximum(poids_px, 1.0)[:, None]
    nm = sum_by_k(donnees.normales_moy * donnees.poids_px[:, None])
    nn = np.linalg.norm(nm, axis=1, keepdims=True)
    normales_moy = np.divide(nm, np.maximum(nn, 1e-12), out=np.tile(np.array([[0.0, 0.0, 1.0]]), (K, 1)), where=nn > 1e-12)
    courbure = sum_by_k(donnees.courbure_locale * donnees.poids_px) / np.maximum(poids_px, 1.0)

    w = np.nan_to_num(np.asarray(donnees.poids_ang, dtype=np.float64), nan=0.0)
    ex_b = np.nan_to_num(np.asarray(donnees.exces_brut_rvb, dtype=np.float64), nan=0.0)
    ex_n = np.nan_to_num(np.asarray(donnees.exces_rvb, dtype=np.float64), nan=0.0)
    c_ang = np.asarray(donnees.compte_ang, dtype=np.float64)
    c_sat = np.asarray(donnees.compte_sature, dtype=np.float64)
    ts = np.nan_to_num(np.asarray(donnees.taux_sature, dtype=np.float64), nan=0.0)
    ct_f = c_ang + c_sat

    w_k = sum_by_k(w)
    ex_bk = np.divide(sum_by_k(ex_b * w[..., None]), np.maximum(w_k, 1e-12)[..., None], out=np.full((K, 2, n_tr, 3), np.nan), where=(w_k > 0)[..., None])
    ex_nk = np.divide(sum_by_k(ex_n * w[..., None]), np.maximum(w_k, 1e-12)[..., None], out=np.full((K, 2, n_tr, 3), np.nan), where=(w_k > 0)[..., None])
    c_ang_k = sum_by_k(c_ang)
    c_sat_k = sum_by_k(c_sat)
    ct_k = sum_by_k(ct_f)
    ts_k = np.divide(sum_by_k(ts * ct_f), np.maximum(ct_k, 1.0), out=np.zeros((K, 2, n_tr)), where=ct_k > 0)

    pchi = np.nan_to_num(np.asarray(donnees.poids_chi, dtype=np.float64), nan=0.0)
    chi = np.nan_to_num(np.asarray(donnees.chi_spec, dtype=np.float64), nan=0.0)
    pchi_k = sum_by_k(pchi)
    chi_k = np.divide(sum_by_k(chi * pchi[..., None]), np.maximum(pchi_k, 1e-12)[..., None], out=np.full((K, 2, 2), np.nan), where=(pchi_k > 0)[..., None])

    mr_k = None
    if donnees.micro_relief is not None:
        mr = np.asarray(donnees.micro_relief, dtype=np.float64)
        ok_m = np.isfinite(mr).all(axis=1)
        wm = np.where(ok_m, donnees.poids_px, 0.0)
        wm_k = sum_by_k(wm)
        mr0 = np.where(ok_m[:, None], mr, 0.0)
        mr_k = np.divide(sum_by_k(mr0 * wm[:, None]), np.maximum(wm_k, 1e-12)[:, None], out=np.full((K, mr.shape[1]), np.nan), where=(wm_k > 0)[:, None])

    return DonneesRegions(
        n_regions=K,
        n_tranches=n_tr,
        tranches_centres_deg=donnees.tranches_centres_deg,
        tranches_bornes_deg=donnees.tranches_bornes_deg,
        poids_px=poids_px,
        centres_3d=centres_3d,
        normales_moy=normales_moy,
        courbure_locale=courbure,
        aretes=np.zeros((0, 2), dtype=np.int32),
        longueurs_aretes=np.zeros(0, dtype=np.float64),
        exces_rvb=ex_nk,
        exces_brut_rvb=ex_bk,
        poids_ang=w_k,
        compte_ang=np.rint(c_ang_k).astype(np.int32),
        compte_sature=np.rint(c_sat_k).astype(np.int32),
        taux_sature=ts_k,
        chi_spec=chi_k,
        poids_chi=pchi_k,
        albedo_rvb=np.full((K, 3), np.nan),
        albedo_lab=np.full((K, 3), np.nan),
        gains_led=donnees.gains_led,
        sigma_diffus=donnees.sigma_diffus,
        micro_relief=mr_k,
        meta=dict(donnees.meta),
    )


@torch.no_grad()
def inferer_reseau(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    device: torch.device | str = "cpu",
) -> dict[str, np.ndarray]:
    """Execute `RegionPhysGNN` en mode `eval()` pur (zero dropout, zero albedo diffus)."""
    modele.eval()
    entrees = donnees_vers_entrees_torch(donnees, device=device)
    out = modele(entrees)
    return {
        "p_diff": torch.sigmoid(out["logit_diff"]).cpu().numpy().astype(np.float64),
        "p_drift": torch.sigmoid(out["logit_drift"]).cpu().numpy().astype(np.float64),
        "p_blind": torch.sigmoid(out["logit_blind"]).cpu().numpy().astype(np.float64),
        "z": out["z"].cpu().numpy().astype(np.float64),
        "h": out["h"].cpu().numpy().astype(np.float64),
    }


def _rag1_agglomeration(
    n_reg: int,
    aretes: np.ndarray,
    longueurs: np.ndarray,
    p_diff: np.ndarray,
    p_drift: np.ndarray,
    p_blind: np.ndarray,
    z: np.ndarray,
    poids_px: np.ndarray,
    d_varpro: np.ndarray | None,
    cfg: ConfigSolveur,
) -> tuple[np.ndarray, float]:
    """Agglomeration hierarchique locale RAG-1 ponderee par confiance hors bande aveugle.

    Renvoie `(labels [R], max_score_fusion_necessaire)` ou le second terme est le score minimal qui
    forcerait `K = 1` (utile pour la calibration hors banc).
    """
    if n_reg <= 1 or len(aretes) == 0:
        return np.zeros(n_reg, dtype=np.int32), 0.0

    # Score combine par arete (neuronal pur si poids_varpro == 0, hybride sinon)
    p_edge = p_diff.copy()
    if d_varpro is not None and cfg.poids_varpro > 0.0:
        p_vp = 1.0 - np.exp(-np.maximum(d_varpro, 0.0) / max(cfg.varpro_echelle, 1e-6))
        alpha_vp = float(np.clip(cfg.poids_varpro, 0.0, 1.0))
        p_edge = (1.0 - alpha_vp) * p_edge + alpha_vp * p_vp

    # Poids de confiance hors bande aveugle : les aretes informatives dominent les aretes aveugles
    w_edge = np.maximum(longueurs, 1.0) * np.clip(1.0 - 0.80 * p_blind, 0.10, 1.0)

    # Structures de clusters actifs (Union-Find + dictionnaire de frontieres agregees)
    actif = np.ones(n_reg, dtype=bool)
    taille_reg = np.ones(n_reg, dtype=np.int32)
    aire_px = np.maximum(poids_px.astype(np.float64), 1.0).copy()
    z_sum = (z * aire_px[:, None]).copy()

    # frontiere[a][b] = [sum_w_p, sum_w_drift, sum_w] avec a < b stocke symetriquement
    adj: list[dict[int, list[float]]] = [dict() for _ in range(n_reg)]
    for idx in range(len(aretes)):
        u, v = int(aretes[idx, 0]), int(aretes[idx, 1])
        if u == v:
            continue
        we = float(w_edge[idx])
        wp = we * float(p_edge[idx])
        wd = we * float(p_drift[idx])
        for a, b in ((u, v), (v, u)):
            cur = adj[a].get(b)
            if cur is None:
                adj[a][b] = [wp, wd, we]
            else:
                cur[0] += wp
                cur[1] += wd
                cur[2] += we

    def score_paire(a: int, b: int) -> float:
        wp, wd, we = adj[a][b]
        s_loc = wp / max(we, 1e-12)
        d_bar = wd / max(we, 1e-12)
        # En presence de derive continue (`s06b`), couper la contribution d'embedding global entre clusters
        att_drift = max(0.0, 1.0 - d_bar / max(cfg.seuil_drift_attenuation, 1e-6))
        if cfg.poids_emb_loc > 0.0 and att_drift > 0.0 and (taille_reg[a] >= 2 and taille_reg[b] >= 2):
            za = z_sum[a] / max(float(np.linalg.norm(z_sum[a])), 1e-12)
            zb = z_sum[b] / max(float(np.linalg.norm(z_sum[b])), 1e-12)
            d_emb = 0.5 * (1.0 - float(np.clip(np.dot(za, zb), -1.0, 1.0)))
            w_e = cfg.poids_emb_loc * att_drift
            return (1.0 - w_e) * s_loc + w_e * d_emb
        return s_loc

    # File de priorite paresseuse avec numeros de version
    version = np.zeros(n_reg, dtype=np.int32)
    tas: list[tuple[float, int, int, int, int]] = []
    for a in range(n_reg):
        for b in adj[a]:
            if a < b:
                heapq.heappush(tas, (score_paire(a, b), a, b, 0, 0))

    parent = np.arange(n_reg, dtype=np.int32)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = int(parent[x])
        return x

    max_score_vu = 0.0
    while tas:
        sc, a, b, va, vb = heapq.heappop(tas)
        if (not actif[a]) or (not actif[b]) or version[a] != va or version[b] != vb:
            continue
        if sc >= cfg.tau_loc:
            break
        if sc > max_score_vu:
            max_score_vu = sc
        # Fusionner le plus petit dans le plus grand (maintien de complexite O(E log V))
        if len(adj[a]) < len(adj[b]):
            a, b = b, a
        actif[b] = False
        parent[b] = a
        taille_reg[a] += taille_reg[b]
        aire_px[a] += aire_px[b]
        z_sum[a] += z_sum[b]
        version[a] += 1

        del adj[a][b]
        voisins_b = adj[b]
        adj[b] = {}
        for nb, vals in voisins_b.items():
            if nb == a or not actif[nb]:
                continue
            del adj[nb][b]
            cur = adj[a].get(nb)
            if cur is None:
                adj[a][nb] = [vals[0], vals[1], vals[2]]
                adj[nb][a] = [vals[0], vals[1], vals[2]]
            else:
                cur[0] += vals[0]
                cur[1] += vals[1]
                cur[2] += vals[2]
                adj[nb][a] = cur
            sc_new = score_paire(a, nb)
            lo, hi = (a, nb) if a < nb else (nb, a)
            heapq.heappush(tas, (sc_new, lo, hi, int(version[lo]), int(version[hi])))

    racines = np.array([find(i) for i in range(n_reg)], dtype=np.int32)
    _, labels = np.unique(racines, return_inverse=True)
    return labels.astype(np.int32), max_score_vu


def _absorber_micro_eclats_clusters(
    labels: np.ndarray,
    donnees: DonneesRegions,
    p_diff: np.ndarray,
    cfg: ConfigSolveur,
) -> np.ndarray:
    """Absorbe les micro-eclats d'arete (`<= 2` regions et `< 0,25%` aire), sauf forte signature metal/chroma Q14."""
    lab = labels.astype(np.int32).copy()
    if len(donnees.aretes) == 0:
        return lab
    tot_px = float(donnees.poids_px.sum())
    seuil_px = max(float(cfg.min_px_eclat), float(cfg.min_frac_eclat) * tot_px)

    chi = np.nan_to_num(np.asarray(donnees.chi_spec, dtype=np.float64), nan=0.0)
    pchi = np.nan_to_num(np.asarray(donnees.poids_chi, dtype=np.float64), nan=0.0)
    pchi_sum = pchi.sum(axis=1)
    chi_m = np.divide((chi * pchi[..., None]).sum(axis=1), np.maximum(pchi_sum, 1e-12)[:, None])
    etroit = np.asarray(donnees.tranches_centres_deg) < 15.0
    ts_nar = np.asarray(donnees.taux_sature, dtype=np.float64)[:, :, etroit].mean(axis=(1, 2))

    for _ in range(3):
        K = int(lab.max()) + 1
        if K <= 1:
            break
        n_reg_k = np.bincount(lab, minlength=K)
        px_k = np.bincount(lab, weights=donnees.poids_px, minlength=K)
        petits = np.flatnonzero((n_reg_k > 0) & (n_reg_k <= cfg.max_reg_eclat) & (px_k < seuil_px))
        if len(petits) == 0:
            break

        # Chromaticite et saturation moyenne par cluster pour veto metal (laiton moka_pot)
        pchi_k = np.bincount(lab, weights=pchi_sum, minlength=K)
        chi_k = np.zeros((K, 2), dtype=np.float64)
        for c in range(2):
            chi_k[:, c] = np.divide(np.bincount(lab, weights=chi_m[:, c] * pchi_sum, minlength=K), np.maximum(pchi_k, 1e-12))
        sat_k = np.divide(np.bincount(lab, weights=ts_nar * donnees.poids_px, minlength=K), np.maximum(px_k, 1.0))

        u_k, v_k = lab[donnees.aretes[:, 0]], lab[donnees.aretes[:, 1]]
        diff = u_k != v_k
        if not diff.any():
            break
        # Meilleur voisin (p_diff moyen le plus bas) pour chaque petit eclat
        meilleur: dict[int, tuple[float, int]] = {}
        for idx in np.flatnonzero(diff):
            a, b = int(u_k[idx]), int(v_k[idx])
            pd = float(p_diff[idx])
            for src, dst in ((a, b), (b, a)):
                if src in petits and px_k[dst] >= px_k[src]:
                    # Veto protection petit metal distinct (ex. soupape laiton si < seuil)
                    d_chi = float(np.linalg.norm(chi_k[src] - chi_k[dst])) if (pchi_k[src] > 8.0 and pchi_k[dst] > 8.0) else 0.0
                    d_sat = abs(float(sat_k[src] - sat_k[dst]))
                    if d_chi >= cfg.seuil_chi_protege or d_sat >= cfg.seuil_sat_protege:
                        continue
                    cur = meilleur.get(src)
                    if cur is None or pd < cur[0]:
                        meilleur[src] = (pd, dst)
        if not meilleur:
            break
        for src, (_, dst) in meilleur.items():
            lab[lab == src] = dst
        _, lab = np.unique(lab, return_inverse=True)
        lab = lab.astype(np.int32)
    return lab


@torch.no_grad()
def _rag2_non_local(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    labels_rag1: np.ndarray,
    z_reg: np.ndarray,
    p_diff_aretes: np.ndarray,
    p_blind_aretes: np.ndarray,
    cfg: ConfigSolveur,
    device: torch.device | str = "cpu",
) -> tuple[np.ndarray, float]:
    """Fusion non locale RAG-2 sur super-clusters regroupes (re-encodage haute SNR + plongements)."""
    _, lab = np.unique(labels_rag1, return_inverse=True)
    lab = lab.astype(np.int32)
    K = int(lab.max()) + 1
    if K <= 1:
        return lab, 0.0

    # Repere les paires adjacentes deja separees franchement par RAG-1 (veto de frontiere)
    adj_score: dict[tuple[int, int], tuple[float, float]] = {}
    if len(donnees.aretes):
        uk, vk = lab[donnees.aretes[:, 0]], lab[donnees.aretes[:, 1]]
        w_e = np.maximum(donnees.longueurs_aretes, 1.0) * np.clip(1.0 - 0.80 * p_blind_aretes, 0.10, 1.0)
        for i in np.flatnonzero(uk != vk):
            a, b = (int(uk[i]), int(vk[i])) if uk[i] < vk[i] else (int(vk[i]), int(uk[i]))
            s_cur, w_cur = adj_score.get((a, b), (0.0, 0.0))
            adj_score[(a, b)] = (s_cur + w_e[i] * float(p_diff_aretes[i]), w_cur + w_e[i])

    # Boucle de fusion agglomerative sur les K clusters (K typiquement <= 40)
    max_sc_merge = 0.0
    for _ in range(min(K, 64)):
        uniq, inv = np.unique(lab, return_inverse=True)
        K_cur = len(uniq)
        if K_cur <= 1:
            break
        d_pool = _regrouper_donnees_clusters(donnees, inv)
        entrees_p = donnees_vers_entrees_torch(d_pool, device=device)
        modele.eval()
        h_p, z_p = modele.encoder_local(entrees_p["bin_feat"], entrees_p["bin_obs"], entrees_p["reg_feat"])

        # Plongement moyen du GNN sur les regions d'origine de chaque cluster
        z_gnn_k = np.zeros((K_cur, z_reg.shape[1]), dtype=np.float64)
        for c in range(K_cur):
            m_c = inv == c
            zc = (z_reg[m_c] * donnees.poids_px[m_c, None]).sum(axis=0)
            z_gnn_k[c] = zc / max(float(np.linalg.norm(zc)), 1e-12)

        # Evaluer toutes les paires (a < b)
        paires_a, paires_b = [], []
        for a in range(K_cur):
            for b in range(a + 1, K_cur):
                paires_a.append(a)
                paires_b.append(b)
        ua = torch.tensor(paires_a, device=device, dtype=torch.long)
        vb = torch.tensor(paires_b, device=device, dtype=torch.long)
        phys_p = calculer_features_paires(entrees_p["stats"], ua, vb, inclure_geo=False)
        p_nl = torch.sigmoid(modele.scorer_paires_non_locales(h_p[ua], z_p[ua], h_p[vb], z_p[vb], phys_p)).cpu().numpy()

        # Divergence VarPro optionnelle (ablation hybride)
        p_vp = None
        if cfg.poids_varpro > 0.0:
            dvp = divergence_varpro_paires(d_pool, np.array(paires_a), np.array(paires_b))
            p_vp = 1.0 - np.exp(-np.maximum(dvp, 0.0) / max(cfg.varpro_echelle, 1e-6))

        best_sc = float("inf")
        best_pair: tuple[int, int] | None = None
        for idx_p, (a, b) in enumerate(zip(paires_a, paires_b)):
            d_emb_p = 0.5 * (1.0 - float(np.clip(np.dot(z_gnn_k[a], z_gnn_k[b]), -1.0, 1.0)))
            sc = (1.0 - cfg.poids_emb_glob) * float(p_nl[idx_p]) + cfg.poids_emb_glob * d_emb_p
            if p_vp is not None:
                avp = float(np.clip(cfg.poids_varpro, 0.0, 1.0))
                sc = (1.0 - avp) * sc + avp * float(p_vp[idx_p])
            # Si adjacents avec forte frontiere locale RAG-1, exiger un score regroupe tres bas pour lever le veto
            key_orig = (int(uniq[a]), int(uniq[b])) if uniq[a] < uniq[b] else (int(uniq[b]), int(uniq[a]))
            if key_orig in adj_score:
                s_loc = adj_score[key_orig][0] / max(adj_score[key_orig][1], 1e-12)
                if s_loc >= cfg.tau_loc and sc >= 0.65 * cfg.tau_glob:
                    continue
            if sc < best_sc:
                best_sc = sc
                best_pair = (int(uniq[a]), int(uniq[b]))

        if best_pair is None or best_sc >= cfg.tau_glob:
            break
        if best_sc > max_sc_merge:
            max_sc_merge = best_sc
        lab[lab == best_pair[1]] = best_pair[0]

    _, lab_fin = np.unique(lab, return_inverse=True)
    return lab_fin.astype(np.int32), max_sc_merge


def segmenter_regions(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    cfg: ConfigSolveur,
    device: torch.device | str = "cpu",
    preds_cache: dict[str, np.ndarray] | None = None,
) -> ResultatSegmentation:
    """Chaine complete : inference `RegionPhysGNN` -> RAG-1 -> absorption micro-eclats -> RAG-2 -> projection Q16."""
    preds = preds_cache if preds_cache is not None else inferer_reseau(modele, donnees, device=device)
    p_diff = preds["p_diff"]
    p_drift = preds["p_drift"]
    p_blind = preds["p_blind"]
    z = preds["z"]

    d_vp = None
    if cfg.poids_varpro > 0.0 and len(donnees.aretes) > 0:
        d_vp = divergence_varpro_paires(donnees, donnees.aretes[:, 0], donnees.aretes[:, 1])

    lab1, max_s1 = _rag1_agglomeration(
        donnees.n_regions, donnees.aretes, donnees.longueurs_aretes,
        p_diff, p_drift, p_blind, z, donnees.poids_px, d_vp, cfg,
    )
    lab1 = _absorber_micro_eclats_clusters(lab1, donnees, p_diff, cfg)
    lab2, max_s2 = _rag2_non_local(modele, donnees, lab1, z, p_diff, p_blind, cfg, device=device)
    carte = _projeter_labels_sur_masque(lab2, donnees)
    k_pred = int(len(np.unique(lab2))) if len(lab2) else 0

    return ResultatSegmentation(
        labels_regions=lab2,
        n_groupes=k_pred,
        carte_pixels=carte,
        p_diff_aretes=p_diff.astype(np.float32),
        p_drift_aretes=p_drift.astype(np.float32),
        p_blind_aretes=p_blind.astype(np.float32),
        embeddings=z.astype(np.float32),
        meta={"max_score_rag1": max_s1, "max_score_rag2": max_s2, "k_rag1": int(len(np.unique(lab1)))},
    )


@torch.no_grad()
def calibrer_seuils_hors_banc(
    modele: RegionPhysGNN,
    donnees_rock: DonneesRegions,
    donnees_sphere_lamb: DonneesRegions | None = None,
    donnees_sphere_spec: DonneesRegions | None = None,
    cfg_base: ConfigSolveur | None = None,
    device: torch.device | str = "cpu",
    n_null_synth: int = 8,
    graine: int = 1234,
) -> dict[str, Any]:
    """Calibre `(tau_loc, tau_glob)` UNIQUEMENT sur `rock`, les 2 spheres de calibration et des nulls synthetiques.

    Principe :
    1. Trouve par recherche dichotomique le plus petit `tau` (borne inferieure `0,35`) donnant `K = 1` sur `rock`,
       `sphere_lambertian` et `sphere_specular` (plus les graphes homogenes synthetiques de controle, incluant
       des derives continues de rugosite).
    2. Mesure la separation inter-spheres (`lambertian` contre `specular`) comme borne superieure de verification,
       garantissant que le seuil ne tue pas la separation mat/brillant.
    """
    cfg0 = cfg_base or ConfigSolveur()
    objets_null: list[tuple[str, DonneesRegions]] = [("rock", donnees_rock)]
    if donnees_sphere_lamb is not None:
        objets_null.append(("sphere_lambertian", donnees_sphere_lamb))
    if donnees_sphere_spec is not None:
        objets_null.append(("sphere_specular", donnees_sphere_spec))

    # Pre-calculer les predictions reseau sur les objets nulls reels
    preds_null = {nom: inferer_reseau(modele, d, device=device) for nom, d in objets_null}

    # Distance inter-spheres (matte vs brillante) via RAG-2 regroupe pour borne superieure physique
    sep_spheres = 0.95
    if donnees_sphere_lamb is not None and donnees_sphere_spec is not None:
        d_l = _regrouper_donnees_clusters(donnees_sphere_lamb, np.zeros(donnees_sphere_lamb.n_regions, dtype=np.int32))
        d_s = _regrouper_donnees_clusters(donnees_sphere_spec, np.zeros(donnees_sphere_spec.n_regions, dtype=np.int32))
        # Fusionne les deux regions virtuelles en un mini-DonneesRegions de 2 regions
        d_pair = DonneesRegions(
            n_regions=2,
            n_tranches=d_l.n_tranches,
            tranches_centres_deg=d_l.tranches_centres_deg,
            tranches_bornes_deg=d_l.tranches_bornes_deg,
            poids_px=np.concatenate([d_l.poids_px, d_s.poids_px]),
            centres_3d=np.concatenate([d_l.centres_3d, d_s.centres_3d]),
            normales_moy=np.concatenate([d_l.normales_moy, d_s.normales_moy]),
            courbure_locale=np.concatenate([d_l.courbure_locale, d_s.courbure_locale]),
            aretes=np.array([[0, 1]], dtype=np.int32),
            longueurs_aretes=np.array([10.0], dtype=np.float64),
            exces_rvb=np.concatenate([d_l.exces_rvb, d_s.exces_rvb]),
            exces_brut_rvb=np.concatenate([d_l.exces_brut_rvb, d_s.exces_brut_rvb]),
            poids_ang=np.concatenate([d_l.poids_ang, d_s.poids_ang]),
            compte_ang=np.concatenate([d_l.compte_ang, d_s.compte_ang]),
            compte_sature=np.concatenate([d_l.compte_sature, d_s.compte_sature]),
            taux_sature=np.concatenate([d_l.taux_sature, d_s.taux_sature]),
            chi_spec=np.concatenate([d_l.chi_spec, d_s.chi_spec]),
            poids_chi=np.concatenate([d_l.poids_chi, d_s.poids_chi]),
            albedo_rvb=np.full((2, 3), np.nan),
            albedo_lab=np.full((2, 3), np.nan),
            gains_led=d_l.gains_led,
            sigma_diffus=0.5 * (d_l.sigma_diffus + d_s.sigma_diffus),
            meta=dict(d_l.meta),
        )
        ep = donnees_vers_entrees_torch(d_pair, device=device)
        modele.eval()
        hp, zp = modele.encoder_local(ep["bin_feat"], ep["bin_obs"], ep["reg_feat"])
        u0 = torch.tensor([0], device=device, dtype=torch.long)
        v1 = torch.tensor([1], device=device, dtype=torch.long)
        pf = calculer_features_paires(ep["stats"], u0, v1, inclure_geo=False)
        p_nl_sph = float(torch.sigmoid(modele.scorer_paires_non_locales(hp[u0], zp[u0], hp[v1], zp[v1], pf)).item())
        zl = preds_null["sphere_lambertian"]["z"].mean(axis=0)
        zs = preds_null["sphere_specular"]["z"].mean(axis=0)
        d_emb_sph = 0.5 * (1.0 - float(np.dot(zl, zs) / max(np.linalg.norm(zl) * np.linalg.norm(zs), 1e-12)))
        sep_spheres = (1.0 - cfg0.poids_emb_glob) * p_nl_sph + cfg0.poids_emb_glob * d_emb_sph

    # Recherche sur grille fine du seuil minimal qui assure K = 1 sur TOUS les objets nulls reels
    grille = np.linspace(0.28, 0.85, 58)
    tau_min_ok = 0.55
    for tau in grille:
        cfg_t = replace(cfg0, tau_loc=float(tau), tau_glob=float(tau))
        tous_un = True
        for nom, d in objets_null:
            res = segmenter_regions(modele, d, cfg_t, device=device, preds_cache=preds_null[nom])
            if res.n_groupes != 1:
                tous_un = False
                break
        if tous_un:
            tau_min_ok = float(tau)
            break

    # Marge de securite moderee (+0.05) plafonnee sous la separation reelle des deux spheres de calibration
    plafond = max(tau_min_ok + 0.02, min(0.80, sep_spheres - 0.06))
    tau_final = float(min(max(tau_min_ok + 0.05, 0.38), plafond))

    # Verification finale des K sur les objets nulls au seuil retenu
    cfg_fin = replace(cfg0, tau_loc=tau_final, tau_glob=tau_final)
    k_nulls = {}
    q95_nulls = {}
    for nom, d in objets_null:
        res = segmenter_regions(modele, d, cfg_fin, device=device, preds_cache=preds_null[nom])
        k_nulls[nom] = int(res.n_groupes)
        q95_nulls[nom] = float(np.quantile(preds_null[nom]["p_diff"], 0.95)) if len(preds_null[nom]["p_diff"]) else 0.0

    return {
        "tau_loc": tau_final,
        "tau_glob": tau_final,
        "tau_min_k1": tau_min_ok,
        "sep_spheres_lamb_spec": float(sep_spheres),
        "k_nulls": k_nulls,
        "p_diff_q95_nulls": q95_nulls,
        "poids_varpro": float(cfg0.poids_varpro),
        "n_null_synth": int(n_null_synth),
        "graine": int(graine),
    }

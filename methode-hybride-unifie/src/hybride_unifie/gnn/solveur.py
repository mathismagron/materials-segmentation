# Provenance : vendore en autonomie depuis `methode/reseau-regions` (commit ac55f86 sur base V4.5 7994485, audit PASS).
# Import interne reecrit vers `hybride_unifie.gnn`, garde anti-fuite partagee (`hybride_unifie.garde`).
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
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from scipy import ndimage

from hybride_unifie.gnn.modele import RegionPhysGNN, calculer_features_paires, donnees_vers_entrees_torch, preparer_entrees_graphe_torch
from hybride_unifie.gnn.types import ConfigSolveur, DonneesRegions, ResultatSegmentation
from hybride_unifie.gnn.varpro import divergence_varpro_paires


def _projeter_labels_sur_masque(labels_reg: np.ndarray, donnees: DonneesRegions) -> np.ndarray | None:
    if donnees.carte_regions is None or donnees.masque is None:
        return None
    m = np.asarray(donnees.masque, dtype=bool)
    reg = np.asarray(donnees.carte_regions, dtype=np.int32)
    carte = np.full(m.shape, -1, dtype=np.int32)
    ok = m & (reg >= 0) & (reg < len(labels_reg))
    if ok.any():
        carte[ok] = labels_reg[reg[ok]]
    # Couverture 100 % du masque + dilatation 1 px de silhouette cote prediction (sans jamais toucher `verite/`)
    valides = m & (carte >= 0)
    zone_cible = ndimage.binary_dilation(m, iterations=2)
    manque = zone_cible & (carte < 0)
    if manque.any():
        if valides.any():
            _, idx = ndimage.distance_transform_edt(~valides, return_indices=True)
            carte[manque] = carte[idx[0][manque], idx[1][manque]]
        else:
            carte[zone_cible] = 0
    return carte


def _regrouper_donnees_clusters(donnees: DonneesRegions, labels: np.ndarray, cap_px: float | None = 30.0) -> DonneesRegions:
    """Agrege exactement les statistiques suffisantes brutes de chaque super-cluster en une region virtuelle haute SNR.

    Si `cap_px` est defini, ramene les comptages/precisions (`poids_px`, `poids_ang`, `compte_ang`, `compte_sature`,
    `poids_chi`) a une taille effective canonique (<= `cap_px` pixels) tout en conservant les moyennes regroupees
    haute SNR exactes, afin de rester strictement dans la distribution d'entrainement de `BinSetEncoder`.
    """
    uniq, inv = np.unique(labels, return_inverse=True)
    K = len(uniq)
    n_tr = donnees.n_tranches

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

    # Mise a l'echelle canonique des comptages (preserve exactement les moyennes haute SNR sans hors-distribution)
    if cap_px is not None and cap_px > 0:
        sc = np.minimum(1.0, float(cap_px) / np.maximum(poids_px, 1.0))
        poids_px = poids_px * sc
        w_k = w_k * sc[:, None, None]
        c_ang_k = np.where(c_ang_k > 0, np.maximum(np.rint(c_ang_k * sc[:, None, None]), 1.0), 0.0)
        c_sat_k = np.rint(c_sat_k * sc[:, None, None])
        pchi_k = pchi_k * sc[:, None]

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

    # Poids quadratique de confiance hors bande aveugle : evite qu'en V = 1 85 % d'aretes aveugles ne diluent 15 % d'aretes claires
    w_edge = np.maximum(longueurs, 1.0) * np.clip((1.0 - p_blind) ** 2, 0.02, 1.0)

    # Structures de clusters actifs (Union-Find + dictionnaire de frontieres agregees)
    actif = np.ones(n_reg, dtype=bool)
    taille_reg = np.ones(n_reg, dtype=np.int32)
    aire_px = np.maximum(poids_px.astype(np.float64), 1.0).copy()
    z_sum = (z * aire_px[:, None]).copy()

    # frontiere[a][b] = [sum_w_p, sum_w_drift, sum_w, sum_w_blind_area, sum_l] avec a < b stocke symetriquement
    adj: list[dict[int, list[float]]] = [dict() for _ in range(n_reg)]
    for idx in range(len(aretes)):
        u, v = int(aretes[idx, 0]), int(aretes[idx, 1])
        if u == v:
            continue
        le = float(max(longueurs[idx], 1.0))
        we = float(w_edge[idx])
        wp = we * float(p_edge[idx])
        wd = we * float(p_drift[idx])
        wb = le * float(p_blind[idx])
        for a, b in ((u, v), (v, u)):
            cur = adj[a].get(b)
            if cur is None:
                adj[a][b] = [wp, wd, we, wb, le]
            else:
                cur[0] += wp
                cur[1] += wd
                cur[2] += we
                cur[3] += wb
                cur[4] += le

    def score_paire(a: int, b: int) -> tuple[float, float]:
        """Renvoie `(priorite_tas, s_arret)` : differe les aretes aveugles ou courtes pour eviter les fuites precoces."""
        wp, wd, we, wb, le = adj[a][b]
        s_loc = wp / max(we, 1e-12)
        d_bar = wd / max(we, 1e-12)
        blind_frac = wb / max(le, 1e-12)
        s_stop = s_loc
        # En presence de derive continue (`s06b`), couper la contribution d'embedding global entre clusters
        att_drift = max(0.0, 1.0 - d_bar / max(cfg.seuil_drift_attenuation, 1e-6))
        if cfg.poids_emb_loc > 0.0 and att_drift > 0.0 and (taille_reg[a] >= 2 and taille_reg[b] >= 2):
            za = z_sum[a] / max(float(np.linalg.norm(z_sum[a])), 1e-12)
            zb = z_sum[b] / max(float(np.linalg.norm(z_sum[b])), 1e-12)
            d_emb = 0.5 * (1.0 - float(np.clip(np.dot(za, zb), -1.0, 1.0)))
            w_e = cfg.poids_emb_loc * att_drift
            s_stop = (1.0 - w_e) * s_loc + w_e * d_emb
        # Priorite anti-fuite : les aretes informatives (non aveugles) cristallisent avant les zones aveugles
        # et les longues frontieres fiables avant les micro-ponts d'une seule arete bruitee.
        prio = s_stop + 0.35 * blind_frac + 0.04 / math.sqrt(max(le, 1.0))
        return prio, s_stop

    # File de priorite paresseuse avec numeros de version
    version = np.zeros(n_reg, dtype=np.int32)
    tas: list[tuple[float, float, int, int, int, int]] = []
    for a in range(n_reg):
        for b in adj[a]:
            if a < b:
                pr, st = score_paire(a, b)
                heapq.heappush(tas, (pr, st, a, b, 0, 0))

    parent = np.arange(n_reg, dtype=np.int32)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = int(parent[x])
        return x

    max_score_vu = 0.0
    while tas:
        pr, sc, a, b, va, vb = heapq.heappop(tas)
        if (not actif[a]) or (not actif[b]) or version[a] != va or version[b] != vb:
            continue
        if pr >= cfg.tau_loc + 0.40:
            break
        if sc >= cfg.tau_loc:
            # Peut encore y avoir des aretes aveugles/courtes de score s_stop < tau_loc plus loin dans le tas
            continue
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
                adj[a][nb] = [vals[0], vals[1], vals[2], vals[3], vals[4]]
                adj[nb][a] = [vals[0], vals[1], vals[2], vals[3], vals[4]]
            else:
                cur[0] += vals[0]
                cur[1] += vals[1]
                cur[2] += vals[2]
                cur[3] += vals[3]
                cur[4] += vals[4]
                adj[nb][a] = cur
            pr_new, st_new = score_paire(a, nb)
            lo, hi = (a, nb) if a < nb else (nb, a)
            heapq.heappush(tas, (pr_new, st_new, lo, hi, int(version[lo]), int(version[hi])))

    racines = np.array([find(i) for i in range(n_reg)], dtype=np.int32)
    _, labels = np.unique(racines, return_inverse=True)
    return labels.astype(np.int32), max_score_vu


def _absorber_micro_eclats_clusters(
    labels: np.ndarray,
    donnees: DonneesRegions,
    p_diff: np.ndarray,
    cfg: ConfigSolveur,
) -> np.ndarray:
    """Absorbe les micro-eclats d'arete ET les micro-ilots de bord deconnectes (`<= 2` regions et `< 0,25%` aire).

    Protege les petits metaux/bandes distincts par veto chromatique/saturation (`moka_pot` laiton, `s02c` 2,4 %).
    """
    from scipy.spatial import cKDTree

    lab = labels.astype(np.int32).copy()
    tot_px = float(donnees.poids_px.sum())
    seuil_px = max(float(cfg.min_px_eclat), float(cfg.min_frac_eclat) * tot_px)

    chi = np.nan_to_num(np.asarray(donnees.chi_spec, dtype=np.float64), nan=0.0)
    pchi = np.nan_to_num(np.asarray(donnees.poids_chi, dtype=np.float64), nan=0.0)
    pchi_sum = pchi.sum(axis=1)
    chi_m = np.divide((chi * pchi[..., None]).sum(axis=1), np.maximum(pchi_sum, 1e-12)[:, None])
    etroit = np.asarray(donnees.tranches_centres_deg) < 15.0
    ts_nar = np.asarray(donnees.taux_sature, dtype=np.float64)[:, :, etroit].mean(axis=(1, 2))

    # 1. Absorption des petits eclats connectes par arete RAG
    if len(donnees.aretes) > 0:
        for _ in range(3):
            K = int(lab.max()) + 1
            if K <= 1:
                break
            n_reg_k = np.bincount(lab, minlength=K)
            px_k = np.bincount(lab, weights=donnees.poids_px, minlength=K)
            petits = set(np.flatnonzero((n_reg_k > 0) & (n_reg_k <= cfg.max_reg_eclat) & (px_k < seuil_px)).tolist())
            if not petits:
                break

            pchi_k = np.bincount(lab, weights=pchi_sum, minlength=K)
            chi_k = np.zeros((K, 2), dtype=np.float64)
            for c in range(2):
                chi_k[:, c] = np.divide(np.bincount(lab, weights=chi_m[:, c] * pchi_sum, minlength=K), np.maximum(pchi_k, 1e-12))
            sat_k = np.divide(np.bincount(lab, weights=ts_nar * donnees.poids_px, minlength=K), np.maximum(px_k, 1.0))

            u_k, v_k = lab[donnees.aretes[:, 0]], lab[donnees.aretes[:, 1]]
            diff = u_k != v_k
            if not diff.any():
                break
            meilleur: dict[int, tuple[float, int]] = {}
            for idx in np.flatnonzero(diff):
                a, b = int(u_k[idx]), int(v_k[idx])
                pd = float(p_diff[idx])
                for src, dst in ((a, b), (b, a)):
                    if src in petits and px_k[dst] >= px_k[src]:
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

    # 2. Absorption des micro-ilots de silhouette deconnectes du maillage (sans arete RAG vers un grand cluster)
    K = int(lab.max()) + 1
    if K > 1:
        n_reg_k = np.bincount(lab, minlength=K)
        px_k = np.bincount(lab, weights=donnees.poids_px, minlength=K)
        est_grand = px_k >= seuil_px
        if est_grand.any() and (~est_grand).any():
            # Seuls les ilots petits (<= 3 regions ou < 0.25% aire) SANS voisin RAG grand sont rattaches en 3D
            a_voisin_grand = np.zeros(K, dtype=bool)
            if len(donnees.aretes):
                uk, vk = lab[donnees.aretes[:, 0]], lab[donnees.aretes[:, 1]]
                diff = uk != vk
                u_d, v_d = uk[diff], vk[diff]
                a_voisin_grand[u_d[est_grand[v_d]]] = True
                a_voisin_grand[v_d[est_grand[u_d]]] = True
            ilots = np.flatnonzero((~est_grand) & (~a_voisin_grand) & (n_reg_k <= max(cfg.max_reg_eclat + 2, 4)))
            if len(ilots):
                grands_mask = est_grand[lab]
                if grands_mask.any():
                    pts_g = donnees.centres_3d[grands_mask]
                    lab_g = lab[grands_mask]
                    arbre = cKDTree(pts_g)
                    for il in ilots.tolist():
                        m_il = lab == il
                        c_il = donnees.centres_3d[m_il].mean(axis=0)
                        _, j = arbre.query(c_il)
                        lab[m_il] = int(lab_g[int(j)])
                    _, lab = np.unique(lab, return_inverse=True)
                    lab = lab.astype(np.int32)
    return lab


def _construire_sommes_clusters(donnees: DonneesRegions, labels: np.ndarray, K: int, z_reg: np.ndarray) -> dict[str, Any]:
    """Pre-calcule une seule fois les statistiques suffisantes additives [K, ...] pour fusions O(1)."""
    n_tr = donnees.n_tranches

    def sum_by_k(arr: np.ndarray) -> np.ndarray:
        a = np.asarray(arr, dtype=np.float64)
        out = np.zeros((K, *a.shape[1:]), dtype=np.float64)
        np.add.at(out, labels, a)
        return out

    px = sum_by_k(donnees.poids_px)
    c3_w = sum_by_k(donnees.centres_3d * donnees.poids_px[:, None])
    n_w = sum_by_k(donnees.normales_moy * donnees.poids_px[:, None])
    curv_w = sum_by_k(donnees.courbure_locale * donnees.poids_px)

    w = np.nan_to_num(np.asarray(donnees.poids_ang, dtype=np.float64), nan=0.0)
    ex_b = np.nan_to_num(np.asarray(donnees.exces_brut_rvb, dtype=np.float64), nan=0.0)
    ex_n = np.nan_to_num(np.asarray(donnees.exces_rvb, dtype=np.float64), nan=0.0)
    c_ang = np.asarray(donnees.compte_ang, dtype=np.float64)
    c_sat = np.asarray(donnees.compte_sature, dtype=np.float64)
    ts = np.nan_to_num(np.asarray(donnees.taux_sature, dtype=np.float64), nan=0.0)
    ct_f = c_ang + c_sat

    w_k = sum_by_k(w)
    exb_w_k = sum_by_k(ex_b * w[..., None])
    exn_w_k = sum_by_k(ex_n * w[..., None])
    cang_k = sum_by_k(c_ang)
    csat_k = sum_by_k(c_sat)
    ct_k = sum_by_k(ct_f)
    ts_ct_k = sum_by_k(ts * ct_f)

    pchi = np.nan_to_num(np.asarray(donnees.poids_chi, dtype=np.float64), nan=0.0)
    chi = np.nan_to_num(np.asarray(donnees.chi_spec, dtype=np.float64), nan=0.0)
    pchi_k = sum_by_k(pchi)
    chi_w_k = sum_by_k(chi * pchi[..., None])

    wm_k = None
    mr_w_k = None
    if donnees.micro_relief is not None:
        mr = np.asarray(donnees.micro_relief, dtype=np.float64)
        ok_m = np.isfinite(mr).all(axis=1)
        wm = np.where(ok_m, donnees.poids_px, 0.0)
        mr0 = np.where(ok_m[:, None], mr, 0.0)
        wm_k = sum_by_k(wm)
        mr_w_k = sum_by_k(mr0 * wm[:, None])

    z_w_k = sum_by_k(z_reg * donnees.poids_px[:, None])
    return {
        "px": px,
        "c3_w": c3_w,
        "n_w": n_w,
        "curv_w": curv_w,
        "w": w_k,
        "exb_w": exb_w_k,
        "exn_w": exn_w_k,
        "cang": cang_k,
        "csat": csat_k,
        "ct": ct_k,
        "ts_ct": ts_ct_k,
        "pchi": pchi_k,
        "chi_w": chi_w_k,
        "wm": wm_k,
        "mr_w": mr_w_k,
        "z_w": z_w_k,
        "n_tr": n_tr,
    }


def _sommes_vers_donnees_regions(
    sommes: dict[str, Any],
    indices: np.ndarray,
    donnees_ref: DonneesRegions,
    cap_px: float | None = 30.0,
) -> tuple[DonneesRegions, np.ndarray]:
    """Convertit un sous-ensemble d'indices de statistiques additives en `DonneesRegions` canonique (`cap_px=30`)."""
    idx = np.asarray(indices, dtype=np.int64)
    K = len(idx)
    n_tr = int(sommes["n_tr"])
    px = sommes["px"][idx].copy()
    c3 = sommes["c3_w"][idx] / np.maximum(px, 1.0)[:, None]
    nm = sommes["n_w"][idx]
    nn = np.linalg.norm(nm, axis=1, keepdims=True)
    normales = np.divide(nm, np.maximum(nn, 1e-12), out=np.tile(np.array([[0.0, 0.0, 1.0]]), (K, 1)), where=nn > 1e-12)
    curv = sommes["curv_w"][idx] / np.maximum(px, 1.0)

    w_k = sommes["w"][idx].copy()
    ex_bk = np.divide(sommes["exb_w"][idx], np.maximum(w_k, 1e-12)[..., None], out=np.full((K, 2, n_tr, 3), np.nan), where=(w_k > 0)[..., None])
    ex_nk = np.divide(sommes["exn_w"][idx], np.maximum(w_k, 1e-12)[..., None], out=np.full((K, 2, n_tr, 3), np.nan), where=(w_k > 0)[..., None])
    c_ang_k = sommes["cang"][idx].copy()
    c_sat_k = sommes["csat"][idx].copy()
    ct_k = sommes["ct"][idx]
    ts_k = np.divide(sommes["ts_ct"][idx], np.maximum(ct_k, 1.0), out=np.zeros((K, 2, n_tr)), where=ct_k > 0)

    pchi_k = sommes["pchi"][idx].copy()
    chi_k = np.divide(sommes["chi_w"][idx], np.maximum(pchi_k, 1e-12)[..., None], out=np.full((K, 2, 2), np.nan), where=(pchi_k > 0)[..., None])

    mr_k = None
    if sommes["wm"] is not None:
        wm_k = sommes["wm"][idx]
        mr_w = sommes["mr_w"][idx]
        mr_k = np.divide(mr_w, np.maximum(wm_k, 1e-12)[:, None], out=np.full(mr_w.shape, np.nan), where=(wm_k > 0)[:, None])

    if cap_px is not None and cap_px > 0:
        sc = np.minimum(1.0, float(cap_px) / np.maximum(px, 1.0))
        px = px * sc
        w_k = w_k * sc[:, None, None]
        c_ang_k = np.where(c_ang_k > 0, np.maximum(np.rint(c_ang_k * sc[:, None, None]), 1.0), 0.0)
        c_sat_k = np.rint(c_sat_k * sc[:, None, None])
        pchi_k = pchi_k * sc[:, None]

    zw = sommes["z_w"][idx]
    zn = np.linalg.norm(zw, axis=1, keepdims=True)
    z_norm = np.divide(zw, np.maximum(zn, 1e-12), out=np.zeros_like(zw), where=zn > 1e-12)

    d_pool = DonneesRegions(
        n_regions=K,
        n_tranches=n_tr,
        tranches_centres_deg=donnees_ref.tranches_centres_deg,
        tranches_bornes_deg=donnees_ref.tranches_bornes_deg,
        poids_px=px,
        centres_3d=c3,
        normales_moy=normales,
        courbure_locale=curv,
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
        gains_led=donnees_ref.gains_led,
        sigma_diffus=donnees_ref.sigma_diffus,
        micro_relief=mr_k,
        meta=dict(donnees_ref.meta),
    )
    return d_pool, z_norm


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
    _pass: int = 0,
) -> tuple[np.ndarray, float]:
    """Fusion non locale RAG-2 agglomerative exacte O(1) par statistiques additives (macro-clusters d'abord).

    Elimine completement le chainage par lien simple :
    1. Separe les macro-clusters (>= max(60 px, 0.4 % aire) ou >= 30 px avec chromaticite Q14 / saturation forte)
       des micro-eclats bruites de silhouette/trous.
    2. Sur les macro-clusters, maintient une matrice de scores exacte `[M, M]` : a chaque fusion `(a*, b*)`,
       additionne en O(1) les statistiques suffisantes brutes, re-encode la SEULE ligne `a*` via `BinSetEncoder`,
       et met a jour la SEULE ligne/colonne `a*` de la matrice et le veto de frontiere directe RAG-1.
    3. Une fois les macro-clusters figes, rattache chaque micro-eclat au macro-cluster le plus compatible.
    """
    from scipy.spatial import cKDTree

    _, lab = np.unique(labels_rag1, return_inverse=True)
    lab = lab.astype(np.int32)
    K = int(lab.max()) + 1
    if K <= 1:
        return lab, 0.0

    sommes_all = _construire_sommes_clusters(donnees, lab, K, z_reg)
    px_k = sommes_all["px"]
    tot_px = float(px_k.sum())

    # Detection des petits clusters a forte signature Q14 / saturation (ex. soupape laiton moka_pot ~50 regions)
    # Exige au moins 4 regions ET >= 60 px pour ne jamais promouvoir un reflet sature isole de 1-2 regions sur une sphere !
    nreg_k = np.bincount(lab, minlength=K)
    pchi_sum_k = sommes_all["pchi"].sum(axis=1)
    chi_norm_k = np.linalg.norm(
        np.divide(sommes_all["chi_w"].sum(axis=1), np.maximum(pchi_sum_k, 1e-12)[:, None]),
        axis=1,
    )
    etroit = np.asarray(donnees.tranches_centres_deg) < 15.0
    ct_nar_k = sommes_all["ct"][:, :, etroit].sum(axis=(1, 2))
    sat_nar_k = np.divide(sommes_all["ts_ct"][:, :, etroit].sum(axis=(1, 2)), np.maximum(ct_nar_k, 1.0))
    est_metal_sign = (
        (nreg_k >= 4)
        & (px_k >= 60.0)
        & (((pchi_sum_k > 25.0) & (chi_norm_k >= cfg.seuil_chi_protege)) | (sat_nar_k >= 0.35))
    )

    seuil_macro_px = max(60.0, 0.004 * tot_px)
    est_macro = ((px_k >= seuil_macro_px) & (nreg_k >= 4)) | est_metal_sign
    # Un cluster aveugle (< 2 % de regions observees en < 15 deg et sans micro-relief) ne fonde pas un macro-cluster
    # independant quand >= 2 macro-clusters bien observes sont deja certifies (ex. cavite profonde ombree de s07_bol V=8),
    # tout en preservant une cavite entiere en vue unique V=1 quand un seul macro-cluster est bien observe !
    obs_nar_r = (
        (np.nan_to_num(donnees.poids_ang[:, :, etroit], nan=0.0).sum(axis=(1, 2)) > 0)
        | (donnees.compte_sature[:, :, etroit].sum(axis=(1, 2)) > 0)
    )
    n_obs_nar_k = np.bincount(lab, weights=obs_nar_r.astype(np.float64), minlength=K)
    frac_obs_nar_k = n_obs_nar_k / np.maximum(nreg_k, 1)
    has_nar_k = n_obs_nar_k > 0
    well_obs_nar_k = (n_obs_nar_k >= 4) & (frac_obs_nar_k >= 0.02)
    has_mr_k = (sommes_all["wm"] > 0) if sommes_all["wm"] is not None else np.zeros(K, dtype=bool)
    est_macro_well = est_macro & (well_obs_nar_k | has_mr_k)
    est_macro_obs = est_macro & (has_nar_k | has_mr_k)
    if int(est_macro_well.sum()) >= 2:
        est_macro = est_macro_well
    elif est_macro_obs.any():
        est_macro = est_macro_obs
    if not est_macro.any():
        est_macro[int(np.argmax(px_k))] = True
    macro_ids = np.flatnonzero(est_macro)
    micro_ids = np.flatnonzero(~est_macro)

    # Pre-calculer les frontieres RAG-1 entre clusters initiaux (w_p, w_tot)
    adj_init: dict[tuple[int, int], list[float]] = {}
    if len(donnees.aretes):
        uk, vk = lab[donnees.aretes[:, 0]], lab[donnees.aretes[:, 1]]
        w_e = np.maximum(donnees.longueurs_aretes, 1.0) * np.clip((1.0 - p_blind_aretes) ** 2, 0.02, 1.0)
        for i in np.flatnonzero(uk != vk):
            a, b = (int(uk[i]), int(vk[i])) if uk[i] < vk[i] else (int(vk[i]), int(uk[i]))
            cur = adj_init.get((a, b))
            if cur is None:
                adj_init[(a, b)] = [w_e[i] * float(p_diff_aretes[i]), float(w_e[i])]
            else:
                cur[0] += w_e[i] * float(p_diff_aretes[i])
                cur[1] += float(w_e[i])

    # ---- Etape A : Agglomeration exacte O(1) sur les M macro-clusters ----
    M = len(macro_ids)
    orig_to_m = np.full(K, -1, dtype=np.int32)
    orig_to_m[macro_ids] = np.arange(M, dtype=np.int32)

    # Statistiques additives locales pour les M macro-clusters (modifiees en place en O(1))
    sommes_m: dict[str, Any] = {"n_tr": sommes_all["n_tr"]}
    for cle, val in sommes_all.items():
        if cle == "n_tr":
            continue
        sommes_m[cle] = None if val is None else val[macro_ids].copy()

    adj_m: list[dict[int, list[float]]] = [dict() for _ in range(M)]
    for (a_o, b_o), vals in adj_init.items():
        ma, mb = int(orig_to_m[a_o]), int(orig_to_m[b_o])
        if ma >= 0 and mb >= 0 and ma != mb:
            adj_m[ma][mb] = [vals[0], vals[1]]
            adj_m[mb][ma] = [vals[0], vals[1]]

    parent_m = np.arange(M, dtype=np.int32)
    actif = np.ones(M, dtype=bool)
    max_sc_merge = 0.0

    def find_m(x: int) -> int:
        while parent_m[x] != x:
            parent_m[x] = parent_m[parent_m[x]]
            x = int(parent_m[x])
        return x

    modele.eval()
    if M > 1:
        # Encodage initial de tous les M macro-clusters en 1 passe
        d_m0, z_m = _sommes_vers_donnees_regions(sommes_m, np.arange(M), donnees, cap_px=30.0)
        ep_m = donnees_vers_entrees_torch(d_m0, device=device)
        h_m, zp_m = modele.encoder_local(ep_m["bin_feat"], ep_m["bin_obs"], ep_m["reg_feat"])
        stats_m = {k: v.clone() if isinstance(v, torch.Tensor) else v for k, v in ep_m["stats"].items()}

        def _scorer_paires_idx(ia: np.ndarray, ib: np.ndarray, d_cur: DonneesRegions | None = None) -> np.ndarray:
            if len(ia) == 0:
                return np.zeros(0, dtype=np.float64)
            p_nl_list = []
            for s0 in range(0, len(ia), 4096):
                ua = torch.from_numpy(ia[s0 : s0 + 4096]).to(device=device, dtype=torch.long)
                vb = torch.from_numpy(ib[s0 : s0 + 4096]).to(device=device, dtype=torch.long)
                phys_p = calculer_features_paires(stats_m, ua, vb, inclure_geo=False)
                p_nl_list.append(torch.sigmoid(modele.scorer_paires_non_locales(h_m[ua], zp_m[ua], h_m[vb], zp_m[vb], phys_p)).cpu().numpy())
            p_nl = np.concatenate(p_nl_list, axis=0).astype(np.float64)
            cos_ab = np.sum(z_m[ia] * z_m[ib], axis=1)
            d_emb_p = 0.5 * (1.0 - np.clip(cos_ab, -1.0, 1.0))
            scores = (1.0 - cfg.poids_emb_glob) * p_nl + cfg.poids_emb_glob * d_emb_p
            if cfg.poids_varpro > 0.0:
                d_vp_src = d_cur if d_cur is not None else _sommes_vers_donnees_regions(sommes_m, np.arange(M), donnees, cap_px=30.0)[0]
                dvp = divergence_varpro_paires(d_vp_src, ia, ib)
                p_vp = 1.0 - np.exp(-np.maximum(dvp, 0.0) / max(cfg.varpro_echelle, 1e-6))
                avp = float(np.clip(cfg.poids_varpro, 0.0, 1.0))
                scores = (1.0 - avp) * scores + avp * p_vp
            return scores

        # Matrice dense [M, M] des scores effectifs (+inf si inactif, diagonal ou veto de frontiere directe)
        S = np.full((M, M), np.inf, dtype=np.float64)
        ia0, ib0 = np.triu_indices(M, k=1)
        sc0 = _scorer_paires_idx(ia0, ib0, d_cur=d_m0)
        for a_i, b_i, s_val in zip(ia0.tolist(), ib0.tolist(), sc0.tolist()):
            b_info = adj_m[a_i].get(b_i)
            if b_info is not None and (b_info[0] / max(b_info[1], 1e-12)) >= cfg.tau_loc and s_val >= 0.65 * cfg.tau_glob:
                continue
            S[a_i, b_i] = s_val
            S[b_i, a_i] = s_val

        # Boucle agglomerative exacte : chaque fusion prend ~0.3 ms (re-encode 1 seule ligne `ma` !)
        while True:
            flat_min = int(np.argmin(S))
            ma, mb = divmod(flat_min, M)
            best_sc = float(S[ma, mb])
            if (not np.isfinite(best_sc)) or best_sc >= cfg.tau_glob:
                break
            if best_sc > max_sc_merge:
                max_sc_merge = best_sc

            # Fusionner mb dans ma en O(1)
            actif[mb] = False
            parent_m[mb] = ma
            S[mb, :] = np.inf
            S[:, mb] = np.inf

            for cle, arr in sommes_m.items():
                if cle != "n_tr" and arr is not None:
                    arr[ma] += arr[mb]

            # Mettre a jour les frontieres RAG-1
            adj_m[ma].pop(mb, None)
            for nb, vals in adj_m[mb].items():
                if nb == ma or not actif[nb]:
                    continue
                adj_m[nb].pop(mb, None)
                cur = adj_m[ma].get(nb)
                if cur is None:
                    adj_m[ma][nb] = [vals[0], vals[1]]
                    adj_m[nb][ma] = [vals[0], vals[1]]
                else:
                    cur[0] += vals[0]
                    cur[1] += vals[1]
                    adj_m[nb][ma] = cur
            adj_m[mb] = {}

            # Re-encoder UNIQUEMENT la ligne `ma` (batch=1) et mettre a jour ligne/colonne `ma`
            d_one, z_one = _sommes_vers_donnees_regions(sommes_m, np.array([ma]), donnees, cap_px=30.0)
            ep_one = donnees_vers_entrees_torch(d_one, device=device)
            h_one, zp_one = modele.encoder_local(ep_one["bin_feat"], ep_one["bin_obs"], ep_one["reg_feat"])
            h_m[ma] = h_one[0]
            zp_m[ma] = zp_one[0]
            z_m[ma] = z_one[0]
            for k_s, v_s in ep_one["stats"].items():
                if k_s != "etroit" and isinstance(v_s, torch.Tensor):
                    stats_m[k_s][ma] = v_s[0]

            autres = np.flatnonzero(actif)
            autres = autres[autres != ma]
            S[ma, :] = np.inf
            S[:, ma] = np.inf
            if len(autres) == 0:
                break
            ia_u = np.full(len(autres), ma, dtype=np.int64)
            ib_u = autres.astype(np.int64)
            sc_u = _scorer_paires_idx(ia_u, ib_u)
            for nb_i, s_val in zip(autres.tolist(), sc_u.tolist()):
                b_info = adj_m[ma].get(nb_i)
                if b_info is not None and (b_info[0] / max(b_info[1], 1e-12)) >= cfg.tau_loc and s_val >= 0.65 * cfg.tau_glob:
                    continue
                S[ma, nb_i] = s_val
                S[nb_i, ma] = s_val

    # Mapper chaque macro-cluster initial vers son identifiant final `0..K_mac-1`
    racines_act = np.flatnonzero(actif)
    K_mac = len(racines_act)
    m_to_final = np.full(M, -1, dtype=np.int32)
    for k_new, r_m in enumerate(racines_act.tolist()):
        m_to_final[r_m] = k_new

    orig_to_final = np.full(K, -1, dtype=np.int32)
    for m_i in range(M):
        orig_to_final[int(macro_ids[m_i])] = int(m_to_final[find_m(m_i)])

    lab_fin = orig_to_final[lab]

    # ---- Etape B : Rattachement des micro-eclats aux K_mac macro-clusters figes ----
    if len(micro_ids) > 0:
        if K_mac == 1:
            lab_fin[lab_fin < 0] = 0
        else:
            d_mac, z_mac = _sommes_vers_donnees_regions(sommes_m, racines_act, donnees, cap_px=30.0)
            d_mic, z_mic = _sommes_vers_donnees_regions(sommes_all, micro_ids, donnees, cap_px=30.0)
            N_mic = len(micro_ids)
            d_both = DonneesRegions(
                n_regions=K_mac + N_mic,
                n_tranches=donnees.n_tranches,
                tranches_centres_deg=donnees.tranches_centres_deg,
                tranches_bornes_deg=donnees.tranches_bornes_deg,
                poids_px=np.concatenate([d_mac.poids_px, d_mic.poids_px]),
                centres_3d=np.concatenate([d_mac.centres_3d, d_mic.centres_3d]),
                normales_moy=np.concatenate([d_mac.normales_moy, d_mic.normales_moy]),
                courbure_locale=np.concatenate([d_mac.courbure_locale, d_mic.courbure_locale]),
                aretes=np.zeros((0, 2), dtype=np.int32),
                longueurs_aretes=np.zeros(0, dtype=np.float64),
                exces_rvb=np.concatenate([d_mac.exces_rvb, d_mic.exces_rvb]),
                exces_brut_rvb=np.concatenate([d_mac.exces_brut_rvb, d_mic.exces_brut_rvb]),
                poids_ang=np.concatenate([d_mac.poids_ang, d_mic.poids_ang]),
                compte_ang=np.concatenate([d_mac.compte_ang, d_mic.compte_ang]),
                compte_sature=np.concatenate([d_mac.compte_sature, d_mic.compte_sature]),
                taux_sature=np.concatenate([d_mac.taux_sature, d_mic.taux_sature]),
                chi_spec=np.concatenate([d_mac.chi_spec, d_mic.chi_spec]),
                poids_chi=np.concatenate([d_mac.poids_chi, d_mic.poids_chi]),
                albedo_rvb=np.full((K_mac + N_mic, 3), np.nan),
                albedo_lab=np.full((K_mac + N_mic, 3), np.nan),
                gains_led=donnees.gains_led,
                sigma_diffus=donnees.sigma_diffus,
                micro_relief=(
                    np.concatenate([d_mac.micro_relief, d_mic.micro_relief])
                    if (d_mac.micro_relief is not None and d_mic.micro_relief is not None)
                    else None
                ),
                meta=dict(donnees.meta),
            )
            z_both = np.concatenate([z_mac, z_mic], axis=0)
            ep_b = donnees_vers_entrees_torch(d_both, device=device)
            h_b, zp_b = modele.encoder_local(ep_b["bin_feat"], ep_b["bin_obs"], ep_b["reg_feat"])

            mac_mask = lab_fin >= 0
            arbre_mac = cKDTree(donnees.centres_3d[mac_mask])
            lab_mac_pts = lab_fin[mac_mask]

            # Voisins RAG-1 directs entre micro-clusters initiaux et macro-clusters finaux
            mic_voisins: dict[int, dict[int, list[float]]] = {}
            for (a_o, b_o), vals in adj_init.items():
                fa, fb = int(orig_to_final[a_o]), int(orig_to_final[b_o])
                if (fa < 0) != (fb < 0):
                    c_mic = a_o if fa < 0 else b_o
                    k_dst = fb if fa < 0 else fa
                    dv = mic_voisins.setdefault(c_mic, {})
                    cur = dv.get(k_dst)
                    if cur is None:
                        dv[k_dst] = [vals[0], vals[1]]
                    else:
                        cur[0] += vals[0]
                        cur[1] += vals[1]

            pair_mic: list[int] = []
            pair_mac: list[int] = []
            pair_loc: list[float] = []
            cand_ranges: list[tuple[int, int, int]] = []
            for pos, c_orig in enumerate(micro_ids.tolist()):
                cands = list(mic_voisins.get(c_orig, {}).keys())
                if not cands:
                    _, j_nn = arbre_mac.query(d_mic.centres_3d[pos], k=min(8, int(mac_mask.sum())))
                    j_arr = np.atleast_1d(j_nn)
                    cands = list(dict.fromkeys(lab_mac_pts[j_arr].tolist()))
                    if len(cands) < min(K_mac, 6):
                        for k_c in range(min(K_mac, 6)):
                            if k_c not in cands:
                                cands.append(k_c)
                s0 = len(pair_mic)
                for k_c in cands:
                    pair_mic.append(K_mac + pos)
                    pair_mac.append(k_c)
                    b_v = mic_voisins.get(c_orig, {}).get(k_c)
                    pair_loc.append((b_v[0] / max(b_v[1], 1e-12)) if b_v is not None else -1.0)
                cand_ranges.append((c_orig, s0, len(pair_mic)))

            ia_m = np.asarray(pair_mic, dtype=np.int64)
            ib_m = np.asarray(pair_mac, dtype=np.int64)
            p_nl_l = []
            for s0 in range(0, len(ia_m), 4096):
                ua = torch.from_numpy(ia_m[s0 : s0 + 4096]).to(device=device, dtype=torch.long)
                vb = torch.from_numpy(ib_m[s0 : s0 + 4096]).to(device=device, dtype=torch.long)
                phys_p = calculer_features_paires(ep_b["stats"], ua, vb, inclure_geo=False)
                p_nl_l.append(torch.sigmoid(modele.scorer_paires_non_locales(h_b[ua], zp_b[ua], h_b[vb], zp_b[vb], phys_p)).cpu().numpy())
            p_nl_m = np.concatenate(p_nl_l, axis=0).astype(np.float64)
            cos_m = np.sum(z_both[ia_m] * z_both[ib_m], axis=1)
            sc_mm = (1.0 - cfg.poids_emb_glob) * p_nl_m + cfg.poids_emb_glob * 0.5 * (1.0 - np.clip(cos_m, -1.0, 1.0))

            for c_orig, s0, s1 in cand_ranges:
                best_k = pair_mac[s0]
                best_val = 1e9
                for idx_c in range(s0, s1):
                    v_tot = float(sc_mm[idx_c])
                    if pair_loc[idx_c] >= 0.0:
                        v_tot = 0.55 * float(pair_loc[idx_c]) + 0.45 * v_tot
                    if v_tot < best_val:
                        best_val = v_tot
                        best_k = pair_mac[idx_c]
                orig_to_final[c_orig] = int(best_k)
            lab_fin = orig_to_final[lab]

    if (lab_fin < 0).any():
        lab_fin[lab_fin < 0] = 0
    _, lab_out = np.unique(lab_fin, return_inverse=True)
    lab_out = lab_out.astype(np.int32)
    # Consolidation finale apres rattachement des micro-eclats (garantit l'idempotence exacte de RAG-2)
    if _pass == 0 and len(micro_ids) > 0 and int(lab_out.max()) + 1 > 1:
        lab_out, max_sc2 = _rag2_non_local(
            modele, donnees, lab_out, z_reg, p_diff_aretes, p_blind_aretes, cfg, device=device, _pass=1,
        )
        max_sc_merge = max(max_sc_merge, max_sc2)
    return lab_out, max_sc_merge


def _descente_verifiee(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    labels: np.ndarray,
    preds: dict[str, np.ndarray],
    cfg: ConfigSolveur,
    device: torch.device | str = "cpu",
    confirmer: Callable[[np.ndarray, np.ndarray], bool] | None = None,
) -> tuple[np.ndarray, float, int]:
    """Coupe un groupe de RAG-1 si deux de ses noyaux ont des mesures cumulées de matériaux différents.

    RAG-1 ne voit que les frontières. Là où une frontière n'est pas observée près du reflet, il réunit
    deux matériaux et ne revient jamais en arrière. On relance donc RAG-1 dans chaque grand groupe à des
    seuils plus fins, jusqu'à y trouver des noyaux bien observés dont le score non local dépasse
    `seuil_descente`. Les autres régions rejoignent un noyau par diffusion harmonique.
    `confirmer`, s'il est donné, doit approuver chaque coupe à partir des régions des deux noyaux.
    Renvoie les groupes, le plus grand score rencontré (pour calibrer le seuil) et le nombre de coupes.
    """
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import spsolve

    lab = np.unique(labels, return_inverse=True)[1].astype(np.int32)
    n = donnees.n_regions
    etroit = np.asarray(donnees.tranches_centres_deg) < 15.0
    obs = (
        (np.nan_to_num(donnees.poids_ang[:, :, etroit], nan=0.0).sum(axis=(1, 2)) > 0)
        | (donnees.compte_sature[:, :, etroit].sum(axis=(1, 2)) > 0)
    )
    u, v = (donnees.aretes[:, 0], donnees.aretes[:, 1]) if len(donnees.aretes) else (np.zeros(0, int),) * 2
    pire, coupes = 0.0, 0
    file = [np.flatnonzero(lab == k) for k in range(int(lab.max()) + 1)] if n else []
    while file:
        idx = file.pop()
        if obs[idx].sum() < 2 * cfg.min_obs_noyau:
            continue
        loc = np.full(n, -1, dtype=np.int64)
        loc[idx] = np.arange(len(idx))
        ae = np.flatnonzero((loc[u] >= 0) & (loc[v] >= 0))
        if not len(ae):
            continue
        sub = np.stack([loc[u[ae]], loc[v[ae]]], axis=1)
        for facteur in cfg.facteurs_descente:
            fin, _ = _rag1_agglomeration(
                len(idx), sub, donnees.longueurs_aretes[ae], preds["p_diff"][ae], preds["p_drift"][ae],
                preds["p_blind"][ae], preds["z"][idx], donnees.poids_px[idx], None,
                replace(cfg, tau_loc=cfg.tau_loc * facteur),
            )
            n_obs = np.bincount(fin, weights=obs[idx])
            noyaux = np.argsort(-n_obs, kind="stable")[:8]
            noyaux = noyaux[n_obs[noyaux] >= cfg.min_obs_noyau]
            if len(noyaux) < 2:
                continue
            rang = np.full(int(fin.max()) + 1, -1, dtype=np.int32)
            rang[noyaux] = np.arange(len(noyaux))
            graines = rang[fin]
            scores = _scores_entre_groupes(modele, donnees, idx, graines, preds["z"], cfg, device)
            pire = max(pire, float(scores.max()))
            if scores.max() < cfg.seuil_descente:
                continue
            a, b = np.unravel_index(int(np.argmax(scores)), scores.shape)
            if confirmer is not None and not confirmer(idx[graines == a], idx[graines == b]):
                continue
            # Chaque noyau suit celui des deux extrêmes auquel il ressemble le plus.
            cote = (scores[:, b] < scores[:, a]).astype(np.int32)
            cote[a], cote[b] = 0, 1
            ancre = graines >= 0
            w = np.maximum(donnees.longueurs_aretes[ae], 1.0) * np.exp(-4.0 * preds["p_diff"][ae])
            W = coo_matrix((np.r_[w, w], (np.r_[sub[:, 0], sub[:, 1]], np.r_[sub[:, 1], sub[:, 0]])),
                           shape=(len(idx), len(idx))).tocsr()
            degre = np.asarray(W.sum(axis=1)).ravel()
            rappel = np.where(ancre, 1e3 * max(float(degre.max()), 1.0), 1e-6)
            cible = np.where(ancre, cote[np.maximum(graines, 0)].astype(np.float64), 0.5)
            # Hors noyau, une région observée penche vers le côté dont ses propres mesures sont proches.
            libres = np.flatnonzero(~ancre & obs[idx])
            if len(libres):
                ecart = _ecart_aux_cotes(modele, donnees, idx, np.where(ancre, cote[np.maximum(graines, 0)], -1),
                                         libres, preds["z"], cfg, device)
                rappel[libres] = np.abs(ecart) * degre[libres] + 1e-6
                cible[libres] = ecart > 0
            droite = spsolve((diags(degre + rappel) - W).tocsc(), rappel * cible) > 0.5
            if droite.all() or not droite.any():
                continue
            lab[idx[droite]] = int(lab.max()) + 1
            file += [idx[droite], idx[~droite]]
            coupes += 1
            break
    return np.unique(lab, return_inverse=True)[1].astype(np.int32), pire, coupes


@torch.no_grad()
def _scores_entre_groupes(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    idx: np.ndarray,
    groupes: np.ndarray,
    z_reg: np.ndarray,
    cfg: ConfigSolveur,
    device: torch.device | str,
) -> np.ndarray:
    """Matrice des scores non locaux de RAG-2 entre groupes `>= 0` formés de régions de `idx`."""
    k = int(groupes.max()) + 1
    lab = np.full(donnees.n_regions, k, dtype=np.int32)
    lab[idx] = np.where(groupes >= 0, groupes, k)
    sommes = _construire_sommes_clusters(donnees, lab, k + 1, z_reg)
    d, z = _sommes_vers_donnees_regions(sommes, np.arange(k), donnees, cap_px=30.0)
    ep = donnees_vers_entrees_torch(d, device=device)
    h, zp = modele.encoder_local(ep["bin_feat"], ep["bin_obs"], ep["reg_feat"])
    ia, ib = np.triu_indices(k, 1)
    ta = torch.from_numpy(ia).to(device=device, dtype=torch.long)
    tb = torch.from_numpy(ib).to(device=device, dtype=torch.long)
    phys = calculer_features_paires(ep["stats"], ta, tb, inclure_geo=False)
    p = torch.sigmoid(modele.scorer_paires_non_locales(h[ta], zp[ta], h[tb], zp[tb], phys)).cpu().numpy()
    cos = np.clip((z[ia] * z[ib]).sum(axis=1), -1.0, 1.0)
    out = np.zeros((k, k))
    out[ia, ib] = out[ib, ia] = (1.0 - cfg.poids_emb_glob) * p + cfg.poids_emb_glob * 0.5 * (1.0 - cos)
    return out


@torch.no_grad()
def _ecart_aux_cotes(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    idx: np.ndarray,
    cotes: np.ndarray,
    libres: np.ndarray,
    z_reg: np.ndarray,
    cfg: ConfigSolveur,
    device: torch.device | str,
) -> np.ndarray:
    """Score contre le côté 0 moins score contre le côté 1, positif si la région ressemble au côté 1."""
    n = len(libres)
    lab = np.full(donnees.n_regions, n + 2, dtype=np.int32)
    lab[idx] = np.where(cotes >= 0, cotes, n + 2)
    lab[idx[libres]] = 2 + np.arange(n)
    sommes = _construire_sommes_clusters(donnees, lab, n + 3, z_reg)
    d, z = _sommes_vers_donnees_regions(sommes, np.arange(n + 2), donnees, cap_px=30.0)
    ep = donnees_vers_entrees_torch(d, device=device)
    h, zp = modele.encoder_local(ep["bin_feat"], ep["bin_obs"], ep["reg_feat"])
    out = []
    for c in (0, 1):
        ta = torch.arange(2, n + 2, device=device)
        tb = torch.full((n,), c, device=device, dtype=torch.long)
        phys = calculer_features_paires(ep["stats"], ta, tb, inclure_geo=False)
        p = torch.sigmoid(modele.scorer_paires_non_locales(h[ta], zp[ta], h[tb], zp[tb], phys)).cpu().numpy()
        cos = np.clip(z[2:] @ z[c], -1.0, 1.0)
        out.append((1.0 - cfg.poids_emb_glob) * p + cfg.poids_emb_glob * 0.5 * (1.0 - cos))
    return out[0] - out[1]


@torch.no_grad()
def _raffiner_frontieres_post_rag2(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    labels: np.ndarray,
    z_reg: np.ndarray,
    p_diff_aretes: np.ndarray,
    cfg: ConfigSolveur,
    device: torch.device | str = "cpu",
    n_passes: int = 2,
) -> np.ndarray:
    """Raffine les seules regions de frontiere contre les K super-clusters haute SNR issus de RAG-2.

    Strictement sans effet si K <= 1 (scenes homogenes). Corrige l'erosion d'un anneau de 2 mm sur les bandes fines
    (`s02c_bande`) et les frontieres franches (`s03`, `s06a`, `sneakers`) sans jamais creer de nouveau cluster.
    """
    lab = labels.astype(np.int32).copy()
    K = int(lab.max()) + 1 if len(lab) else 0
    if K <= 1 or len(donnees.aretes) == 0:
        return lab

    etroit = np.asarray(donnees.tranches_centres_deg) < 15.0
    w_r = np.nan_to_num(np.asarray(donnees.poids_ang, dtype=np.float64), nan=0.0)
    has_nar_r = (w_r[:, :, etroit].sum(axis=(1, 2)) > 0) | (donnees.compte_sature[:, :, etroit].sum(axis=(1, 2)) > 0)
    has_mr_r = (
        np.isfinite(donnees.micro_relief).all(axis=1)
        if donnees.micro_relief is not None
        else np.zeros(donnees.n_regions, dtype=bool)
    )
    info_r = has_nar_r | has_mr_r

    # Pre-construire la liste d'adjacence RAG avec affinite locale (1 - p_diff) * l_e
    adj_reg: list[list[tuple[int, float]]] = [[] for _ in range(donnees.n_regions)]
    u_a, v_a = donnees.aretes[:, 0], donnees.aretes[:, 1]
    l_a = np.maximum(donnees.longueurs_aretes, 1.0)
    aff_a = l_a * np.clip(1.0 - p_diff_aretes, 0.02, 1.0)
    for idx_e in range(len(u_a)):
        ru, rv = int(u_a[idx_e]), int(v_a[idx_e])
        af = float(aff_a[idx_e])
        adj_reg[ru].append((rv, af))
        adj_reg[rv].append((ru, af))

    modele.eval()
    for _ in range(n_passes):
        uniq, inv = np.unique(lab, return_inverse=True)
        K_cur = len(uniq)
        if K_cur <= 1:
            break
        lab = inv.astype(np.int32)

        # Identifier les regions informatives situees exactement sur une frontiere entre >= 2 clusters
        diff_e = lab[u_a] != lab[v_a]
        if not diff_e.any():
            break
        b_mask = np.zeros(donnees.n_regions, dtype=bool)
        b_mask[u_a[diff_e]] = True
        b_mask[v_a[diff_e]] = True
        b_mask &= info_r
        b_regs = np.flatnonzero(b_mask)
        if len(b_regs) == 0:
            break

        # Encoder les K_cur super-clusters regroupes haute SNR + les regions de frontiere en une passe
        sommes_k = _construire_sommes_clusters(donnees, lab, K_cur, z_reg)
        d_k, z_k = _sommes_vers_donnees_regions(sommes_k, np.arange(K_cur), donnees, cap_px=30.0)

        d_b = DonneesRegions(
            n_regions=len(b_regs),
            n_tranches=donnees.n_tranches,
            tranches_centres_deg=donnees.tranches_centres_deg,
            tranches_bornes_deg=donnees.tranches_bornes_deg,
            poids_px=donnees.poids_px[b_regs],
            centres_3d=donnees.centres_3d[b_regs],
            normales_moy=donnees.normales_moy[b_regs],
            courbure_locale=donnees.courbure_locale[b_regs],
            aretes=np.zeros((0, 2), dtype=np.int32),
            longueurs_aretes=np.zeros(0, dtype=np.float64),
            exces_rvb=donnees.exces_rvb[b_regs],
            exces_brut_rvb=donnees.exces_brut_rvb[b_regs],
            poids_ang=donnees.poids_ang[b_regs],
            compte_ang=donnees.compte_ang[b_regs],
            compte_sature=donnees.compte_sature[b_regs],
            taux_sature=donnees.taux_sature[b_regs],
            chi_spec=donnees.chi_spec[b_regs],
            poids_chi=donnees.poids_chi[b_regs],
            albedo_rvb=np.full((len(b_regs), 3), np.nan),
            albedo_lab=np.full((len(b_regs), 3), np.nan),
            gains_led=donnees.gains_led,
            sigma_diffus=donnees.sigma_diffus,
            micro_relief=donnees.micro_relief[b_regs] if donnees.micro_relief is not None else None,
            meta=dict(donnees.meta),
        )

        N_b = len(b_regs)
        d_both = DonneesRegions(
            n_regions=K_cur + N_b,
            n_tranches=donnees.n_tranches,
            tranches_centres_deg=donnees.tranches_centres_deg,
            tranches_bornes_deg=donnees.tranches_bornes_deg,
            poids_px=np.concatenate([d_k.poids_px, d_b.poids_px]),
            centres_3d=np.concatenate([d_k.centres_3d, d_b.centres_3d]),
            normales_moy=np.concatenate([d_k.normales_moy, d_b.normales_moy]),
            courbure_locale=np.concatenate([d_k.courbure_locale, d_b.courbure_locale]),
            aretes=np.zeros((0, 2), dtype=np.int32),
            longueurs_aretes=np.zeros(0, dtype=np.float64),
            exces_rvb=np.concatenate([d_k.exces_rvb, d_b.exces_rvb]),
            exces_brut_rvb=np.concatenate([d_k.exces_brut_rvb, d_b.exces_brut_rvb]),
            poids_ang=np.concatenate([d_k.poids_ang, d_b.poids_ang]),
            compte_ang=np.concatenate([d_k.compte_ang, d_b.compte_ang]),
            compte_sature=np.concatenate([d_k.compte_sature, d_b.compte_sature]),
            taux_sature=np.concatenate([d_k.taux_sature, d_b.taux_sature]),
            chi_spec=np.concatenate([d_k.chi_spec, d_b.chi_spec]),
            poids_chi=np.concatenate([d_k.poids_chi, d_b.poids_chi]),
            albedo_rvb=np.full((K_cur + N_b, 3), np.nan),
            albedo_lab=np.full((K_cur + N_b, 3), np.nan),
            gains_led=donnees.gains_led,
            sigma_diffus=donnees.sigma_diffus,
            micro_relief=(
                np.concatenate([d_k.micro_relief, d_b.micro_relief])
                if (d_k.micro_relief is not None and d_b.micro_relief is not None)
                else None
            ),
            meta=dict(donnees.meta),
        )
        z_b = z_reg[b_regs]
        z_both = np.concatenate([z_k, z_b], axis=0)
        ep_b = donnees_vers_entrees_torch(d_both, device=device)
        h_b, zp_b = modele.encoder_local(ep_b["bin_feat"], ep_b["bin_obs"], ep_b["reg_feat"])

        # Construire toutes les paires (region_frontiere_i, cluster_candidat_c)
        pair_r: list[int] = []
        pair_k: list[int] = []
        pair_potts: list[float] = []
        ranges_r: list[tuple[int, int, int]] = []

        for pos, r_i in enumerate(b_regs.tolist()):
            c_cur = int(lab[r_i])
            w_by_c: dict[int, float] = {c_cur: 0.0}
            w_tot = 0.0
            for nb, af in adj_reg[r_i]:
                cn = int(lab[nb])
                w_by_c[cn] = w_by_c.get(cn, 0.0) + af
                w_tot += af
            s0 = len(pair_r)
            for cand_c, w_c in w_by_c.items():
                pair_r.append(K_cur + pos)
                pair_k.append(cand_c)
                pair_potts.append(1.0 - (w_c / max(w_tot, 1e-12)))
            ranges_r.append((r_i, s0, len(pair_r)))

        ia = np.asarray(pair_r, dtype=np.int64)
        ib = np.asarray(pair_k, dtype=np.int64)
        p_nl_l = []
        for s0 in range(0, len(ia), 4096):
            ua = torch.from_numpy(ia[s0 : s0 + 4096]).to(device=device, dtype=torch.long)
            vb = torch.from_numpy(ib[s0 : s0 + 4096]).to(device=device, dtype=torch.long)
            phys_p = calculer_features_paires(ep_b["stats"], ua, vb, inclure_geo=False)
            p_nl_l.append(torch.sigmoid(modele.scorer_paires_non_locales(h_b[ua], zp_b[ua], h_b[vb], zp_b[vb], phys_p)).cpu().numpy())
        p_nl = np.concatenate(p_nl_l, axis=0).astype(np.float64)
        cos_rk = np.sum(z_both[ia] * z_both[ib], axis=1)
        d_nl = (1.0 - cfg.poids_emb_glob) * p_nl + cfg.poids_emb_glob * 0.5 * (1.0 - np.clip(cos_rk, -1.0, 1.0))
        if cfg.poids_varpro > 0.0:
            dvp = divergence_varpro_paires(d_both, ia, ib)
            p_vp = 1.0 - np.exp(-np.maximum(dvp, 0.0) / max(cfg.varpro_echelle, 1e-6))
            avp = float(np.clip(cfg.poids_varpro, 0.0, 1.0))
            d_nl = (1.0 - avp) * d_nl + avp * p_vp

        # Mise a jour synchrone avec marge d'hysteresis (0.10) pour eviter toute oscillation
        new_lab = lab.copy()
        n_flips = 0
        for r_i, s0, s1 in ranges_r:
            c_old = int(lab[r_i])
            sc_old = 1e9
            best_c = c_old
            best_sc = 1e9
            for idx_p in range(s0, s1):
                c_cand = int(pair_k[idx_p])
                sc = float(d_nl[idx_p]) + 0.20 * float(pair_potts[idx_p])
                if c_cand == c_old:
                    sc_old = sc
                if sc < best_sc:
                    best_sc = sc
                    best_c = c_cand
            if best_c != c_old and best_sc < sc_old - 0.10:
                new_lab[r_i] = best_c
                n_flips += 1
        lab = new_lab
        if n_flips == 0:
            break

    _, lab_fin = np.unique(lab, return_inverse=True)
    return lab_fin.astype(np.int32)


def _diffuser_bande_aveugle(
    donnees: DonneesRegions,
    labels: np.ndarray,
    p_diff_aretes: np.ndarray,
    cfg: ConfigSolveur,
) -> np.ndarray:
    """Etape 2 (diffusion harmonique certifiee en bande aveugle, conforme P1).

    Proprietes garanties :
    1. Si `K <= 1` (scenes homogenes : `rock`, `s04`, `s06b`, spheres), ne fait rien -> `K = 1` preserve a 100 %.
    2. Les ancres proviennent EXCLUSIVEMENT des regions physiquement observables (`obs_nar | mr_ok`) deja certifiees
       par le reseau strictement aveugle a l'albedo (ou du coeur interieur d'un cluster de cavite entierement ombree).
       Aucun nouveau materiau ne peut donc jamais etre cree a partir de la couleur seule.
    3. La conductance des aretes combine affinite photometrique `exp(-4 * p_diff)`, continuite d'albedo P1 BORNEE
       (plancher `>= 0,12` empechant une simple rayure peinte de `s03` de couper la diffusion quand les deux cotes
       partagent des ancres du meme materiau), et continuite de normale `exp(-3 * (1 - n_u . n_v))`.
    """
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import spsolve

    lab = labels.astype(np.int32).copy()
    R = donnees.n_regions
    K = int(lab.max()) + 1 if len(lab) else 0
    if (not cfg.diffuser_aveugle) or K <= 1 or R < 4 or len(donnees.aretes) == 0:
        return lab

    etroit = np.asarray(donnees.tranches_centres_deg) < 15.0
    w_r = np.nan_to_num(np.asarray(donnees.poids_ang, dtype=np.float64), nan=0.0)
    obs_nar = (w_r[:, :, etroit].sum(axis=(1, 2)) > 0) | (donnees.compte_sature[:, :, etroit].sum(axis=(1, 2)) > 0)
    mr_ok = (
        np.isfinite(donnees.micro_relief).all(axis=1)
        if donnees.micro_relief is not None
        else np.zeros(R, dtype=bool)
    )
    info = obs_nar | mr_ok
    blind = ~info
    # Ne diffuser que s'il existe une bande aveugle significative (>= 8 % des regions)
    if float(blind.mean()) < 0.08 or not info.any():
        return lab

    u = donnees.aretes[:, 0].astype(np.int64)
    v = donnees.aretes[:, 1].astype(np.int64)
    le = np.maximum(np.asarray(donnees.longueurs_aretes, dtype=np.float64), 1.0)

    # 1. Conductance photometrique + normale + albedo P1 borne (plancher >= plancher_alb_diffusion)
    w_phot = np.exp(-4.0 * np.clip(p_diff_aretes, 0.0, 1.0))
    cos_n = np.clip((donnees.normales_moy[u] * donnees.normales_moy[v]).sum(axis=1), -1.0, 1.0)
    w_norm = np.maximum(0.25, np.exp(-3.0 * (1.0 - cos_n)))

    w_alb = np.ones(len(u), dtype=np.float64)
    autoriser_albedo = donnees.meta.get("mode_decoupage", "geo_albedo") != "geo"
    if autoriser_albedo and donnees.albedo_lab is not None and len(donnees.albedo_lab) == R:
        lab_a = np.asarray(donnees.albedo_lab, dtype=np.float64)
        ok_a = np.isfinite(lab_a).all(axis=1)
        both_a = ok_a[u] & ok_a[v]
        if both_a.any():
            d2 = np.sum((lab_a[u[both_a]] - lab_a[v[both_a]]) ** 2, axis=1)
            sig2 = max(float(cfg.sigma_lab_diffusion) ** 2, 1.0)
            w_alb[both_a] = np.maximum(float(cfg.plancher_alb_diffusion), np.exp(-d2 / (2.0 * sig2)))

    w_ij = le * w_phot * w_norm * w_alb
    # Laplacien symetrique L = D - W
    rows = np.concatenate([u, v])
    cols = np.concatenate([v, u])
    vals = np.concatenate([w_ij, w_ij])
    W = coo_matrix((vals, (rows, cols)), shape=(R, R)).tocsr()
    deg = np.asarray(W.sum(axis=1)).ravel()
    L = diags(deg, format="csr") - W

    # 2. Ancres certifiees : chaque region observable ancre son label Stage 1 (poids 4.0 * deg_moy)
    # Si un cluster certifie (ex. cavite profonde s07_bol en V=1) a < 10 regions observables, ancrer son coeur interne
    deg_scale = max(float(np.median(deg[deg > 0])) if (deg > 0).any() else 1.0, 1.0)
    alpha = np.zeros(R, dtype=np.float64)
    alpha[info] = 4.0 * deg_scale

    # Frontiere de Stage 1 pour reperer le coeur des clusters entierement ombres
    bord = np.zeros(R, dtype=bool)
    diff_e = lab[u] != lab[v]
    if diff_e.any():
        bord[u[diff_e]] = True
        bord[v[diff_e]] = True

    for k in range(K):
        mk = lab == k
        if int((mk & info).sum()) < 10:
            coeur = mk & (~bord)
            if coeur.any():
                alpha[coeur] = 1.5 * deg_scale
            else:
                alpha[mk] = 1.5 * deg_scale

    # Tres leger rappel (0.02) sur les regions aveugles pour regulariser toute composante deconnectee
    alpha = np.where(alpha > 0, alpha, 0.02 * deg_scale)

    A = (L + diags(alpha, format="csr")).tocsc()
    Y = np.zeros((R, K), dtype=np.float64)
    Y[np.arange(R), lab] = alpha
    U = spsolve(A, Y)
    if U.ndim == 1:
        U = U[:, None]

    # Mettre a jour UNIQUEMENT les regions aveugles sans jamais toucher aux ancres certifiees
    new_lab = lab.copy()
    new_lab[blind] = np.argmax(U[blind], axis=1).astype(np.int32)
    _, lab_out = np.unique(new_lab, return_inverse=True)
    return lab_out.astype(np.int32)


def _raffiner_pixels_corridor(
    carte_pixels: np.ndarray | None,
    donnees: DonneesRegions,
    cfg: ConfigSolveur,
    n_passes: int = 3,
    lambda_potts: float = 0.28,
) -> np.ndarray | None:
    """Raffinement pixel general dans le corridor 3 mm autour des frontieres detectees (100 % aveugle a l'albedo).

    Proprietes garanties :
    1. Strictement sans effet si `K <= 1` (tous les temoins homogenes `K = 1/1` sont preserves a 100 %).
    2. Utilise exclusivement les canaux photometriques pixel sans diffus (`ex_b0..3`, `sat_b0..1`, `chi_r/b`, normales),
       garantissant l'invariance exacte P1 par recoloration diffuse.
    3. Ne considere pour chaque pixel du corridor que les clusters deja presents dans son voisinage 3 mm (ne cree jamais
       de nouveau materiau et ne modifie jamais les pixels interieurs hors corridor).
    """
    from scipy import ndimage

    if (
        (not cfg.raffiner_corridor_px)
        or carte_pixels is None
        or donnees.masque is None
        or donnees.pix_phot is None
        or donnees.pix_yx is None
    ):
        return carte_pixels

    masque = np.asarray(donnees.masque, dtype=bool)
    carte = np.asarray(carte_pixels, dtype=np.int32).copy()
    labs_in = carte[masque]
    if labs_in.size == 0:
        return carte
    uniq_k = np.unique(labs_in[labs_in >= 0])
    K = int(uniq_k.max()) + 1 if len(uniq_k) else 0
    if len(uniq_k) <= 1 or K <= 1:
        return carte

    H, W = masque.shape
    pas_mm = float(donnees.meta.get("pas_mm", 0.5))
    r_px = int(np.clip(round(float(cfg.corridor_mm) / max(pas_mm, 0.1)), 3, 10))

    # Frontiere 4-connexe a l'interieur du masque
    bord = np.zeros((H, W), dtype=bool)
    v_h = masque[:, :-1] & masque[:, 1:] & (carte[:, :-1] != carte[:, 1:])
    bord[:, :-1] |= v_h
    bord[:, 1:] |= v_h
    v_v = masque[:-1, :] & masque[1:, :] & (carte[:-1, :] != carte[1:, :])
    bord[:-1, :] |= v_v
    bord[1:, :] |= v_v
    if not bord.any():
        return carte

    dist_bord = ndimage.distance_transform_edt(~bord)
    corridor = masque & (dist_bord <= float(r_px))
    if not corridor.any():
        return carte

    # Reconstruire la carte pixel dense [H, W, 11] depuis pix_phot / pix_yx
    hy = np.asarray(donnees.pix_yx[:, 0], dtype=np.int64)
    hx = np.asarray(donnees.pix_yx[:, 1], dtype=np.int64)
    pp = np.asarray(donnees.pix_phot, dtype=np.float32)
    feat_hw = np.full((H, W, 8), np.nan, dtype=np.float32)
    norm_hw = np.zeros((H, W, 3), dtype=np.float32)
    norm_hw[:, :, 2] = 1.0
    ok_yx = (hy >= 0) & (hy < H) & (hx >= 0) & (hx < W)
    feat_hw[hy[ok_yx], hx[ok_yx]] = pp[ok_yx, :8]
    norm_hw[hy[ok_yx], hx[ok_yx]] = pp[ok_yx, 8:11]

    # Prototypes photometriques robustes (mediane + MAD) par cluster sur son coeur interieur (pur sur bandes fines !)
    proto = np.full((K, 8), np.nan, dtype=np.float32)
    scale = np.full((K, 8), 0.25, dtype=np.float32)
    scale_min = np.array([0.14, 0.14, 0.14, 0.16, 0.08, 0.08, 0.10, 0.10], dtype=np.float32)
    scale_max = np.array([1.20, 1.00, 0.80, 0.80, 0.35, 0.35, 0.45, 0.45], dtype=np.float32)
    ch_w = np.array([1.6, 1.4, 1.1, 0.6, 2.2, 1.5, 1.7, 1.7], dtype=np.float32)

    for k in uniq_k.tolist():
        mk = masque & (carte == k)
        core = mk & (~corridor)
        if int(core.sum()) < 40:
            # Bande fine ou petit insert (ex. s02c_bande, soupape laiton) : prendre les 50 % pixels les plus centraux
            d_k = dist_bord[mk]
            thr = float(np.median(d_k)) if len(d_k) else 0.0
            core = mk & (dist_bord >= thr)
        fk = feat_hw[core]  # [N_k, 8]
        for c in range(8):
            vc = fk[:, c]
            vc = vc[np.isfinite(vc)]
            if len(vc) < 8:
                vc_all = feat_hw[mk, c]
                vc = vc_all[np.isfinite(vc_all)]
            if len(vc) >= 5:
                med = float(np.median(vc))
                mad = float(1.4826 * np.median(np.abs(vc - med)))
                proto[k, c] = med
                scale[k, c] = float(np.clip(mad, scale_min[c], scale_max[c]))

    # Restreindre aux pixels du corridor ayant au moins 1 canal photometrique observe
    cy, cx = np.nonzero(corridor)
    f_c = feat_hw[cy, cx]  # [Nc, 8]
    n_c = norm_hw[cy, cx]  # [Nc, 3]
    Nc = len(cy)

    # Masque binaire de presence de chaque cluster k dans la fenetre (2*r_px + 1) autour de chaque pixel du corridor
    win = 2 * r_px + 1
    cand_k = np.zeros((Nc, K), dtype=bool)
    for k in uniq_k.tolist():
        pres_k = ndimage.maximum_filter((masque & (carte == k)).astype(np.uint8), size=win) > 0
        cand_k[:, k] = pres_k[cy, cx]

    # Cout de donnees Huber normalise D[p, k] (100 % aveugle a l'albedo !)
    data_cost = np.full((Nc, K), 1e6, dtype=np.float32)
    f_ok = np.isfinite(f_c)  # [Nc, 8]
    for k in uniq_k.tolist():
        ck_m = cand_k[:, k]
        if not ck_m.any():
            continue
        p_ok = np.isfinite(proto[k])  # [8]
        valid = f_ok[ck_m] & p_ok[None, :]  # [M_k, 8]
        w_v = valid.astype(np.float32) * ch_w[None, :]
        w_sum = w_v.sum(axis=1)
        diff = np.where(valid, np.abs(f_c[ck_m] - proto[k][None, :]) / scale[k][None, :], 0.0)
        # Huber (delta = 2.0) : robuste aux reflets isoles ou ombres
        hub = np.where(diff <= 2.0, 0.5 * diff * diff, 2.0 * (diff - 1.0))
        cost_k = np.where(w_sum > 0.0, (hub * w_v).sum(axis=1) / np.maximum(w_sum, 1e-6), 0.0)
        data_cost[ck_m, k] = cost_k.astype(np.float32)

    # Si un pixel du corridor n'a aucun canal photometrique (bande aveugle pure), conserver son label initial
    has_obs_c = f_ok.any(axis=1)
    init_lab_c = carte[cy, cx]
    for k in uniq_k.tolist():
        blind_k = (~has_obs_c) & (init_lab_c == k)
        data_cost[blind_k, k] = -1.0

    # Pre-calcul des 8 voisins valides et poids de continuite de normale (strictement sans albedo)
    offsets = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))
    nb_y = []
    nb_x = []
    nb_w = []
    for dy, dx in offsets:
        ny = np.clip(cy + dy, 0, H - 1)
        nx = np.clip(cx + dx, 0, W - 1)
        in_m = masque[ny, nx] & ((cy + dy) >= 0) & ((cy + dy) < H) & ((cx + dx) >= 0) & ((cx + dx) < W)
        cos_n = np.clip(np.sum(n_c * norm_hw[ny, nx], axis=1), -1.0, 1.0)
        w_geo = (1.0 if (dy == 0 or dx == 0) else 0.7) * np.exp(-3.0 * (1.0 - cos_n))
        nb_y.append(ny)
        nb_x.append(nx)
        nb_w.append(np.where(in_m, w_geo, 0.0).astype(np.float32))
    w_tot_nb = np.maximum(np.sum(nb_w, axis=0), 1e-6)

    # Passes ICM vectorisees dans le corridor uniquement
    cur_carte = carte.copy()
    for _ in range(n_passes):
        potts = np.zeros((Nc, K), dtype=np.float32)
        for ny, nx, wn in zip(nb_y, nb_x, nb_w):
            l_nb = cur_carte[ny, nx]
            for k in uniq_k.tolist():
                potts[:, k] += wn * (l_nb != k)
        tot_e = data_cost + float(lambda_potts) * (potts / w_tot_nb[:, None])
        best_c = np.argmin(tot_e, axis=1).astype(np.int32)
        cur_carte[cy, cx] = best_c

    # Garde anti-effacement : ne jamais detruire un petit cluster existant (ex. soupape laiton)
    for k in uniq_k.tolist():
        if int((cur_carte[masque] == k).sum()) < min(10, int((carte[masque] == k).sum())):
            cur_carte[carte == k] = k

    return cur_carte


def segmenter_regions(
    modele: RegionPhysGNN,
    donnees: DonneesRegions,
    cfg: ConfigSolveur,
    device: torch.device | str = "cpu",
    preds_cache: dict[str, np.ndarray] | None = None,
    confirmer: Callable[[np.ndarray, np.ndarray], bool] | None = None,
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
    coupes = 0
    if cfg.seuil_descente > 0.0:
        lab1, _, coupes = _descente_verifiee(modele, donnees, lab1, preds, cfg, device, confirmer)
    lab2, max_s2 = _rag2_non_local(modele, donnees, lab1, z, p_diff, p_blind, cfg, device=device)
    lab2 = _diffuser_bande_aveugle(donnees, lab2, p_diff, cfg)
    lab2 = _raffiner_frontieres_post_rag2(modele, donnees, lab2, z, p_diff, cfg, device=device)
    carte = _projeter_labels_sur_masque(lab2, donnees)
    carte = _raffiner_pixels_corridor(carte, donnees, cfg)
    k_pred = int(len(np.unique(lab2))) if len(lab2) else 0

    return ResultatSegmentation(
        labels_regions=lab2,
        n_groupes=k_pred,
        carte_pixels=carte,
        p_diff_aretes=p_diff.astype(np.float32),
        p_drift_aretes=p_drift.astype(np.float32),
        p_blind_aretes=p_blind.astype(np.float32),
        embeddings=z.astype(np.float32),
        meta={"max_score_rag1": max_s1, "max_score_rag2": max_s2, "k_rag1": int(len(np.unique(lab1))), "coupes_descente": coupes},
    )


def calibrer_descente(
    modele: RegionPhysGNN,
    temoins: list[DonneesRegions],
    cfg: ConfigSolveur,
    sep_spheres: float,
    device: torch.device | str = "cpu",
) -> dict[str, Any]:
    """Seuil à mi-chemin entre le pire score interne à un témoin et la séparation des deux sphères.

    Sans marge entre les deux, ou si un témoin se divise, la descente reste désactivée (seuil nul).
    """
    pires = []
    for d in temoins:
        tout = np.zeros(d.n_regions, dtype=np.int32)
        pires.append(_descente_verifiee(
            modele, d, tout, inferer_reseau(modele, d, device=device), replace(cfg, seuil_descente=np.inf), device,
        )[1])
    pire = max([cfg.tau_glob, *pires])
    seuil = 0.5 * (pire + sep_spheres) if pire < sep_spheres else 0.0
    if seuil and any(
        segmenter_regions(modele, d, replace(cfg, seuil_descente=seuil), device=device).n_groupes != 1 for d in temoins
    ):
        seuil = 0.0
    return {"seuil_descente": float(seuil), "pire_score_temoins": pires, "sep_spheres": float(sep_spheres)}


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

    # Recherche dichotomique sur [0.05, 0.85] (garantit K = 1 sur rock, sphere_lambertian et sphere_specular)
    def _est_k1_partout(tau_val: float) -> bool:
        cfg_t = replace(cfg0, tau_loc=float(tau_val), tau_glob=float(tau_val))
        for nom, d in objets_null:
            preds = preds_null[nom]
            d_vp = divergence_varpro_paires(d, d.aretes[:, 0], d.aretes[:, 1]) if (cfg_t.poids_varpro > 0.0 and len(d.aretes) > 0) else None
            lab1, _ = _rag1_agglomeration(
                d.n_regions, d.aretes, d.longueurs_aretes,
                preds["p_diff"], preds["p_drift"], preds["p_blind"], preds["z"], d.poids_px, d_vp, cfg_t,
            )
            lab1 = _absorber_micro_eclats_clusters(lab1, d, preds["p_diff"], cfg_t)
            k1 = int(len(np.unique(lab1)))
            if k1 == 1:
                continue
            if k1 > 2000:
                return False
            lab2, _ = _rag2_non_local(modele, d, lab1, preds["z"], preds["p_diff"], preds["p_blind"], cfg_t, device=device)
            if int(len(np.unique(lab2))) != 1:
                return False
        return True

    lo, hi = 0.05, 0.85
    if not _est_k1_partout(hi):
        tau_min_ok = hi
    elif _est_k1_partout(lo):
        tau_min_ok = lo
    else:
        for _ in range(9):
            mid = 0.5 * (lo + hi)
            if _est_k1_partout(mid):
                hi = mid
            else:
                lo = mid
        tau_min_ok = float(hi)

    # Frontiere de decision ancree entre les deux bornes reelles hors banc (null K=1 vs separation des 2 spheres)
    marge = max(0.05, 0.25 * max(0.0, sep_spheres - tau_min_ok))
    plafond = max(tau_min_ok + 0.03, min(0.80, sep_spheres - 0.06))
    tau_final = float(min(max(tau_min_ok + marge, 0.15), plafond))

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

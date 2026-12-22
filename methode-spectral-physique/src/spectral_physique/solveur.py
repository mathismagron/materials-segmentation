"""Solveur E002 : tranches theta_h appariees (Weber-Fechner + decalage rigide +-1.9 deg),
Q14 metallique, continuite de bande Q15 et diffusion harmonique de Dirichlet exacte (V=8 et V=1).

100 % CPU, 0 reseau neuronal, 0 VFM, 100 % P8, zero routeur par nom de scene, O(E log E) via heapq.
"""

from __future__ import annotations

import heapq
import math
from typing import Any

import numpy as np
from scipy import ndimage, sparse
from scipy.sparse import linalg as spla

from spectral_physique.descripteurs import (
    BIN_W,
    CENTRES_THETA_H_DEG,
    CHROMA_DEADZONE,
    DG_SMOOTH_EDGE,
)
from spectral_physique.types import (
    ConfigSolveur,
    DescripteursRegions,
    ResultatDecoupage,
    ResultatSegmentation,
)

# Parametres physiques E005
VAR_FLOOR_E005: float = 0.55
VAR_OBS_W_E005: float = 0.30
WEBER_SLOPE_E005: float = 0.35
SE_PRIOR_E005: float = 0.03
N_HARM_CAP_E005: float = 35.0
Z_SIG_REF_E005: float = 3.0
N_CONF_REF_E005: float = 10.0
REL_SCALE_E005: float = 1.45
REL_COV_REF_E005: float = 0.40
VAR_FLOOR_E002: float = VAR_FLOOR_E005
WEBER_SLOPE_E002: float = WEBER_SLOPE_E005
CHROMA_SCALE_E002: float = 3.20
SHIFT_DEG_E002: float = 1.9
MIN_CORE_ABS_E002: int = 6
MIN_CORE_FRAC_E002: float = 0.015
MIN_CORE_PX_FRAC_E002: float = 0.008
MIN_CORE_Q14_E002: int = 6
MIN_CORE_Q14_PUR_E002: int = 3
MIN_CCNT_Q14_PUR_E002: float = 15.0
PURITY_Q14_SMALL: float = 0.50
PURITY_Q14_HIGH: float = 0.70
Q15_SMOOTH_CUT_MIN: int = 6
Q15_SMOOTH_FRAC_MIN: float = 0.35
Q15_SPEC_CUT_FACTOR: float = 0.65
Q15_SPEC_RATIO_MAX: float = 1.80
Q15_REL_CUT_FACTOR: float = 0.65
Q15_REL_RATIO_MAX: float = 1.65
Q15_BSTAR_JUMP_FACTOR: float = 0.85
GAMMA_CORE_E002: float = 40.0
BETA_GEOM_E002: float = 14.0
BETA_SPEC_E002: float = 1.5
BETA_REL_E002: float = 1.5


def _construire_matrice_decalage(centres: np.ndarray, shift_deg: float) -> np.ndarray:
    """Matrice d'interpolation lineaire (B, B) pour decaler un profil theta_h de `shift_deg`."""
    B = len(centres)
    M = np.zeros((B, B), dtype=np.float64)
    for b in range(B):
        target = centres[b] + shift_deg
        if target <= centres[0]:
            M[b, 0] = 1.0
        elif target >= centres[-1]:
            M[b, B - 1] = 1.0
        else:
            hi = int(np.searchsorted(centres, target))
            lo = hi - 1
            t = (target - centres[lo]) / max(centres[hi] - centres[lo], 1e-12)
            M[b, lo] = 1.0 - t
            M[b, hi] = t
    return M


_CENTRES_ARR = np.asarray(CENTRES_THETA_H_DEG, dtype=np.float64)
_SHIFT_MATS: tuple[np.ndarray, ...] = (
    np.eye(len(_CENTRES_ARR), dtype=np.float64),
    _construire_matrice_decalage(_CENTRES_ARR, -SHIFT_DEG_E002),
    _construire_matrice_decalage(_CENTRES_ARR, +SHIFT_DEG_E002),
)
# Sparse row-entry tuples for ultra-fast pure-Python shift (zero NumPy dispatch inside heap loop)
_SHIFT_ROWS: tuple[tuple[tuple[tuple[int, float], ...], ...], ...] = tuple(
    tuple(
        tuple((int(c), float(M[r, c])) for c in range(M.shape[1]) if M[r, c] > 0.0)
        for r in range(M.shape[0])
    )
    for M in _SHIFT_MATS
)


def _extraire_stats_e002(desc: DescripteursRegions) -> dict[str, np.ndarray]:
    """Extrait les statistiques suffisantes `(s1, s2, cnt, cs1, cs2, ccnt, ...)` avec repli propre."""
    R = int(desc.n_regions)
    d = desc.diagnostics
    if "s1" in d and "s2" in d and "cnt" in d:
        s1 = np.asarray(d["s1"], dtype=np.float64)
        s2 = np.asarray(d["s2"], dtype=np.float64)
        cnt = np.asarray(d["cnt"], dtype=np.float64)
        bin_w = np.asarray(d.get("bin_w", BIN_W), dtype=np.float64)
    else:
        # Compatibilite ascendante si un test construit un DescripteursRegions minimal
        prof = np.asarray(desc.profil_speculaire, dtype=np.float64)
        B = prof.shape[1]
        s1 = prof.copy()
        s2 = prof * prof
        cnt = np.ones((R, B), dtype=np.float64)
        bin_w = np.ones(B, dtype=np.float64)

    B = s1.shape[1]
    if "cs1" in d and "ccnt" in d:
        cs1 = np.asarray(d["cs1"], dtype=np.float64)
        ccnt = np.asarray(d["ccnt"], dtype=np.float64)
        if "c_tint_scene" in d and not bool(d.get("cs1_centered", False)):
            tint = np.maximum(np.asarray(d["c_tint_scene"], dtype=np.float64), 1e-6)
            log_tint = np.log(tint)
            log_tint = log_tint - float(np.mean(log_tint))
            cs1 = np.where(
                (ccnt > 0.0)[:, None],
                cs1 - ccnt[:, None] * log_tint[None, :],
                0.0,
            )
    else:
        cs1 = np.asarray(desc.chroma_speculaire, dtype=np.float64)
        ccnt = np.where(np.asarray(desc.score_metallique) > 0.5, 1.0, 0.0)

    if "chroma_valid_q14" in d:
        q14_val = np.asarray(d["chroma_valid_q14"], dtype=bool)
    else:
        q14_val = (np.asarray(desc.score_metallique) > 0.5) & (ccnt >= 1.0)

    if "is_crease" in d:
        is_crease = np.asarray(d["is_crease"], dtype=bool)
    else:
        is_crease = np.zeros(R, dtype=bool)

    if "is_obs" in d:
        is_obs = np.asarray(d["is_obs"], dtype=bool)
    else:
        obs_f = np.asarray(desc.observabilite, dtype=np.float64)
        is_obs = (obs_f > 0.05) & (~is_crease)

    if "has_relief_obs" in d:
        has_rel = np.asarray(d["has_relief_obs"], dtype=bool)
    else:
        has_rel = np.ones(R, dtype=bool)

    if "surf_comp" in d:
        surf_comp = np.asarray(d["surf_comp"], dtype=np.int32)
    else:
        surf_comp = np.zeros(R, dtype=np.int32)

    if "dg_edges" in d:
        dg_edges = np.asarray(d["dg_edges"], dtype=np.float64)
    else:
        dg_edges = np.zeros(0, dtype=np.float64)

    return {
        "s1": s1,
        "s2": s2,
        "cnt": cnt,
        "bin_w": bin_w,
        "B": np.array([B], dtype=np.int32),
        "cs1": cs1,
        "ccnt": ccnt,
        "q14_val": q14_val,
        "is_crease": is_crease,
        "is_obs": is_obs,
        "has_rel": has_rel,
        "surf_comp": surf_comp,
        "dg_edges": dg_edges,
        "rel_sp": np.asarray(desc.relief_spectral, dtype=np.float64),
        "rel_e": np.maximum(np.asarray(desc.energie_relief, dtype=np.float64), 0.0),
        "obs": np.maximum(np.asarray(desc.observabilite, dtype=np.float64), 1e-3),
    }


def _d_spec_detail(
    s1a: list[float],
    s2a: list[float],
    ca: list[float],
    s1b: list[float],
    s2b: list[float],
    cb: list[float],
    bin_w: list[float],
    var_floor: float = VAR_FLOOR_E005,
    weber_slope: float = WEBER_SLOPE_E005,
    n_a: int = 1,
    n_b: int = 1,
    min_core: int = MIN_CORE_ABS_E002,
) -> tuple[float, float, int]:
    """Distance Weber-Fechner E005 (significativite se_b + pic b* + decalage rigide +-1.9 deg)."""
    B = len(s1a)
    b6 = 6 if B >= 6 else B
    has_b6_a = False
    for b in range(b6):
        if ca[b] > 0.0:
            has_b6_a = True
            break
    if not has_b6_a:
        return 0.0, 0.0, -1

    ma = [0.0] * B
    va = [0.0] * B
    mb0 = [0.0] * B
    vb0 = [0.0] * B
    for b in range(B):
        cab = ca[b]
        if cab > 0.0:
            m = s1a[b] / cab
            ma[b] = m
            v = s2a[b] / cab - m * m
            va[b] = v if v > 0.0 else 0.0
        cbb = cb[b]
        if cbb > 0.0:
            m = s1b[b] / cbb
            mb0[b] = m
            v = s2b[b] / cbb - m * m
            vb0[b] = v if v > 0.0 else 0.0

    n_min = n_a if n_a < n_b else n_b
    min_r = 2.0 if n_min >= min_core else 1.0
    conf_n = 1.0 if n_min >= N_CONF_REF_E005 else math.sqrt(max(n_min, 1) / N_CONF_REF_E005)
    shift_rows = _SHIFT_ROWS if B == len(_CENTRES_ARR) else (_SHIFT_ROWS[0][:B],)

    best_d = 1e30
    best_dmax = 0.0
    best_bstar = -1

    for s_idx, rows in enumerate(shift_rows):
        for thr in (min_r, 1.0) if min_r > 1.0 else (1.0,):
            has_sh_b6 = False
            ws_sum = 0.0
            w_d2 = 0.0
            dmax = 0.0
            b_star = -1
            if s_idx == 0:
                for b in range(B):
                    cab = ca[b]
                    cbb = cb[b]
                    if cab >= thr and cbb >= thr:
                        if b < b6:
                            has_sh_b6 = True
                        mm = ma[b]
                        mb = mb0[b]
                        vab = va[b]
                        vbb = vb0[b]
                        diff = abs(mm - mb)
                        m_lo = mm if mm < mb else mb
                        scale_b = math.sqrt(VAR_OBS_W_E005 * (vab + vbb) + var_floor) * (1.0 + weber_slope * m_lo)
                        delta_b = diff / (scale_b if scale_b > 1e-6 else 1e-6)
                        se_b = math.sqrt(vab / cab + vbb / cbb + SE_PRIOR_E005 * (1.0 / cab + 1.0 / cbb))
                        z_b = diff / (se_b if se_b > 1e-4 else 1e-4)
                        sig = 1.0 if z_b >= Z_SIG_REF_E005 else (z_b / Z_SIG_REF_E005)
                        d_b = delta_b * sig
                        if b < b6 and d_b > dmax:
                            dmax = d_b
                            b_star = b
                        n_harm = (cab * cbb) / (cab + cbb)
                        wb = bin_w[b] * (N_HARM_CAP_E005 if n_harm >= N_HARM_CAP_E005 else n_harm)
                        ws_sum += wb
                        w_d2 += wb * d_b * d_b
            else:
                for b in range(B):
                    cab = ca[b]
                    if cab < thr:
                        continue
                    row = rows[b]
                    cw_sum = 0.0
                    mb_num = 0.0
                    vb_num = 0.0
                    for c_idx, wt in row:
                        cbc = cb[c_idx]
                        if cbc > 0.0:
                            cw = wt * cbc
                            cw_sum += cw
                            mb_num += cw * mb0[c_idx]
                            vb_num += cw * vb0[c_idx]
                    if cw_sum < thr:
                        continue
                    if b < b6:
                        has_sh_b6 = True
                    mm = ma[b]
                    mb = mb_num / cw_sum
                    vab = va[b]
                    vbb = vb_num / cw_sum
                    diff = abs(mm - mb)
                    m_lo = mm if mm < mb else mb
                    scale_b = math.sqrt(VAR_OBS_W_E005 * (vab + vbb) + var_floor) * (1.0 + weber_slope * m_lo)
                    delta_b = diff / (scale_b if scale_b > 1e-6 else 1e-6)
                    se_b = math.sqrt(vab / cab + vbb / cw_sum + SE_PRIOR_E005 * (1.0 / cab + 1.0 / cw_sum))
                    z_b = diff / (se_b if se_b > 1e-4 else 1e-4)
                    sig = 1.0 if z_b >= Z_SIG_REF_E005 else (z_b / Z_SIG_REF_E005)
                    d_b = delta_b * sig
                    if b < b6 and d_b > dmax:
                        dmax = d_b
                        b_star = b
                    n_harm = (cab * cw_sum) / (cab + cw_sum)
                    wb = bin_w[b] * (N_HARM_CAP_E005 if n_harm >= N_HARM_CAP_E005 else n_harm)
                    ws_sum += wb
                    w_d2 += wb * d_b * d_b
            if has_sh_b6 and ws_sum > 1e-12:
                d_rms = math.sqrt(w_d2 / ws_sum)
                d_cur = (0.50 * d_rms + 0.50 * dmax) * conf_n
                if d_cur < best_d:
                    best_d = d_cur
                    best_dmax = dmax * conf_n
                    best_bstar = b_star
                break
        if s_idx == 0 and best_d < 1e29 and best_d > 2.20:
            break

    if best_d >= 1e29:
        return 0.0, 0.0, -1
    return best_d, best_dmax, best_bstar


def _d_spec_fast(
    s1a: list[float],
    s2a: list[float],
    ca: list[float],
    s1b: list[float],
    s2b: list[float],
    cb: list[float],
    bin_w: list[float],
    var_floor: float = VAR_FLOOR_E005,
    weber_slope: float = WEBER_SLOPE_E005,
    n_a: int = 1,
    n_b: int = 1,
    min_core: int = MIN_CORE_ABS_E002,
) -> tuple[float, float]:
    """Wrapper (d_lum, d_max) sur `_d_spec_detail`."""
    d_lum, d_max, _ = _d_spec_detail(
        s1a, s2a, ca, s1b, s2b, cb, bin_w, var_floor, weber_slope, n_a=n_a, n_b=n_b, min_core=min_core
    )
    return d_lum, d_max


def _d_spec_scalaire(
    s1a: np.ndarray,
    s2a: np.ndarray,
    ca: np.ndarray,
    s1b: np.ndarray,
    s2b: np.ndarray,
    cb: np.ndarray,
    bin_w: np.ndarray,
    var_floor: float = VAR_FLOOR_E005,
    weber_slope: float = WEBER_SLOPE_E005,
    n_a: int = 1,
    n_b: int = 1,
) -> tuple[float, float]:
    """Distance Weber-Fechner E005 sur tranches theta_h partagees avec decalage rigide +-1.9 deg."""
    return _d_spec_fast(
        s1a.tolist(), s2a.tolist(), ca.tolist(),
        s1b.tolist(), s2b.tolist(), cb.tolist(),
        bin_w.tolist(), var_floor, weber_slope, n_a=n_a, n_b=n_b,
    )


def _d_q14_scalaire(
    cs1a: np.ndarray,
    ccnta: float,
    val_a: bool,
    cs1b: np.ndarray,
    ccntb: float,
    val_b: bool,
    deadzone: float = CHROMA_DEADZONE,
    chroma_scale: float = CHROMA_SCALE_E002,
) -> float:
    """Distance Q14 metallique active uniquement si au moins un coeur chromatique valide depasse la zone morte."""
    if ccnta <= 0.0 or ccntb <= 0.0:
        return 0.0
    ca = cs1a / ccnta
    cb = cs1b / ccntb
    na = math.sqrt(float(ca[0] * ca[0] + ca[1] * ca[1] + ca[2] * ca[2]))
    nb = math.sqrt(float(cb[0] * cb[0] + cb[1] * cb[1] + cb[2] * cb[2]))
    act_a = val_a and (na > deadzone)
    act_b = val_b and (nb > deadzone)
    if not (act_a or act_b):
        return 0.0
    d0 = float(ca[0] - cb[0])
    d1 = float(ca[1] - cb[1])
    d2 = float(ca[2] - cb[2])
    return min(4.0, chroma_scale * math.sqrt(d0 * d0 + d1 * d1 + d2 * d2))


def _d_rel_scalaire(
    rsa: np.ndarray,
    rea: float,
    rsb: np.ndarray,
    reb: float,
    has_a: bool = True,
    has_b: bool = True,
) -> float:
    """Distance micro-relief 2,5D O(2) (echelle physique 0.10 rad ~ 6 deg; 0 si relief non observe)."""
    if not (has_a and has_b):
        return 0.0
    ea = rea if rea > 0.0 else 0.0
    eb = reb if reb > 0.0 else 0.0
    d_re = abs(math.log1p(ea * 10.0) - math.log1p(eb * 10.0))
    mre = ea if ea > eb else eb
    d_sq = (REL_SCALE_E005 * 1.20 * d_re) ** 2
    if mre > 1e-5:
        gate = mre / (mre + 0.05)
        diff = rsa - rsb
        d_rsp = math.sqrt(float(np.dot(diff, diff))) / math.sqrt(max(rsa.shape[0], 1))
        t_r = REL_SCALE_E005 * 0.80 * gate * d_rsp
        d_sq += t_r * t_r
    return math.sqrt(d_sq)


def _distance_totale_vecteurs(
    s1a: np.ndarray,
    s2a: np.ndarray,
    ca: np.ndarray,
    cs1a: np.ndarray,
    ccnta: float,
    qva: bool,
    rsa: np.ndarray,
    rea: float,
    s1b: np.ndarray,
    s2b: np.ndarray,
    cb: np.ndarray,
    cs1b: np.ndarray,
    ccntb: float,
    qvb: bool,
    rsb: np.ndarray,
    reb: float,
    bin_w: np.ndarray,
    w_spec: float = 1.0,
    w_chr: float = 1.0,
    w_rel: float = 1.0,
    deadzone: float = CHROMA_DEADZONE,
    chroma_scale: float = CHROMA_SCALE_E002,
    has_rel_a: bool = True,
    has_rel_b: bool = True,
) -> tuple[float, float, float, float, float]:
    """Retourne `(d_tot, d_spec, zmax_bstar, d_q14, d_rel)`."""
    ds, zmax = _d_spec_scalaire(s1a, s2a, ca, s1b, s2b, cb, bin_w)
    dq = _d_q14_scalaire(cs1a, ccnta, qva, cs1b, ccntb, qvb, deadzone=deadzone, chroma_scale=chroma_scale)
    dr = _d_rel_scalaire(rsa, rea, rsb, reb, has_rel_a, has_rel_b)
    d_brdf = max(w_spec * ds, w_chr * dq)
    dt = math.sqrt(d_brdf * d_brdf + (w_rel * dr) ** 2)
    return dt, ds, zmax, dq, dr


def distances_paires_regions(
    desc: DescripteursRegions,
    paires: np.ndarray,
    config: ConfigSolveur | None = None,
) -> np.ndarray:
    """Calcule la distance physique E002 (tranches theta_h + Q14 + relief) sur des paires (P, 2)."""
    cfg = config if config is not None else ConfigSolveur()
    p = np.asarray(paires, dtype=np.int32)
    if p.size == 0:
        return np.zeros((0,), dtype=np.float64)

    st = _extraire_stats_e002(desc)
    s1, s2, cnt, bin_w = st["s1"], st["s2"], st["cnt"], st["bin_w"]
    cs1, ccnt, q14_val = st["cs1"], st["ccnt"], st["q14_val"]
    rel_sp, rel_e, has_rel = st["rel_sp"], st["rel_e"], st["has_rel"]
    w_s = float(cfg.poids_speculaire)
    w_c = float(cfg.poids_chroma_metal)
    w_r = float(cfg.poids_relief)
    activer_relief = bool(cfg.extra.get("activer_relief", True))
    activer_q15_1b = bool(cfg.extra.get("activer_q15_1b", True))
    activer_dirichlet = bool(cfg.extra.get("activer_dirichlet", True))
    if not activer_relief:
        w_r = 0.0
        beta_rel = 0.0
    deadzone = float(cfg.extra.get("chroma_deadzone", CHROMA_DEADZONE))
    chroma_scale = float(cfg.extra.get("chroma_scale", CHROMA_SCALE_E002))

    # Fast vectorized path pour les grands lots (0 decalage pour d_edges massif ou exact sur <= 20k paires)
    P = p.shape[0]
    if P <= 20_000:
        out = np.empty(P, dtype=np.float64)
        for k in range(P):
            a = int(p[k, 0])
            b = int(p[k, 1])
            dt, _, _, _, _ = _distance_totale_vecteurs(
                s1[a], s2[a], cnt[a], cs1[a], float(ccnt[a]), bool(q14_val[a]), rel_sp[a], float(rel_e[a]),
                s1[b], s2[b], cnt[b], cs1[b], float(ccnt[b]), bool(q14_val[b]), rel_sp[b], float(rel_e[b]),
                bin_w, w_s, w_c, w_r, deadzone, chroma_scale,
                has_rel_a=bool(has_rel[a]), has_rel_b=bool(has_rel[b]),
            )
            out[k] = dt
        return out

    # Version vectorisee pure (sans decalage) si P > 20k
    ii = p[:, 0]
    jj = p[:, 1]
    B = s1.shape[1]
    b6 = min(6, B)
    ma = np.divide(s1[ii], np.maximum(cnt[ii], 1.0), out=np.zeros((P, B)), where=cnt[ii] > 0.0)
    va = np.maximum(0.0, np.divide(s2[ii], np.maximum(cnt[ii], 1.0), out=np.zeros((P, B)), where=cnt[ii] > 0.0) - ma * ma)
    mb = np.divide(s1[jj], np.maximum(cnt[jj], 1.0), out=np.zeros((P, B)), where=cnt[jj] > 0.0)
    vb = np.maximum(0.0, np.divide(s2[jj], np.maximum(cnt[jj], 1.0), out=np.zeros((P, B)), where=cnt[jj] > 0.0) - mb * mb)
    shared = (cnt[ii] > 0.0) & (cnt[jj] > 0.0)
    has_b6 = np.any(shared[:, :b6], axis=1)
    denom = np.sqrt(va + vb + VAR_FLOOR_E002 + WEBER_SLOPE_E002 * (ma + mb) ** 2)
    z = np.abs(ma - mb) / np.maximum(denom, 1e-6)
    ws = bin_w[None, :] * shared
    d_spec = np.where(has_b6, np.sqrt(np.sum(ws * z * z, axis=1) / np.maximum(ws.sum(axis=1), 1e-12)), 0.0)

    d_re = np.abs(np.log1p(rel_e[ii] * 10.0) - np.log1p(rel_e[jj] * 10.0))
    mre = np.maximum(rel_e[ii], rel_e[jj])
    gate_r = mre / (mre + 0.05)
    d_rsp = np.linalg.norm(rel_sp[ii] - rel_sp[jj], axis=1) / math.sqrt(max(rel_sp.shape[1], 1))
    d_rel = np.sqrt((1.20 * d_re) ** 2 + (0.80 * gate_r * d_rsp) ** 2)

    return np.sqrt((w_s * d_spec) ** 2 + (w_r * d_rel) ** 2)


def _diffusion_harmonique_exacte(
    W: sparse.csr_matrix,
    gamma: np.ndarray,
    labels_core: np.ndarray,
    k_pred: int,
    centroides_3d: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Resout `(L_W + diag(gamma + 1e-7)) U = diag(gamma + 1e-7) P_anc` (Grady 2006 / E002)."""
    R = W.shape[0]
    if R == 0 or k_pred <= 1:
        return np.ones(R, dtype=np.int32), np.ones(R, dtype=np.float32)

    deg = np.asarray(W.sum(axis=1)).ravel()
    L_w = sparse.diags(deg) - W
    g_eff = np.asarray(gamma, dtype=np.float64) + 1e-7
    A = (L_w + sparse.diags(g_eff)).tocsc()

    P_anc = np.zeros((R, k_pred), dtype=np.float64)
    anc_idx = np.nonzero((gamma > 0.0) & (labels_core >= 1) & (labels_core <= k_pred))[0]
    if anc_idx.size == 0:
        return np.ones(R, dtype=np.int32), np.ones(R, dtype=np.float32)
    P_anc[anc_idx, labels_core[anc_idx] - 1] = 1.0
    rhs = g_eff[:, None] * P_anc

    try:
        U = spla.spsolve(A, rhs)
        if U.ndim == 1:
            U = U[:, None]
    except Exception:
        U = P_anc.copy()

    U = np.nan_to_num(U, nan=0.0, posinf=0.0, neginf=0.0)
    U = np.clip(U, 0.0, 1.0)
    rs = U.sum(axis=1)

    labels_out = np.empty(R, dtype=np.int32)
    conf_out = np.empty(R, dtype=np.float32)
    ok = rs > 1e-5
    if ok.any():
        probs = U[ok] / rs[ok, None]
        labels_out[ok] = np.argmax(probs, axis=1).astype(np.int32) + 1
        conf_out[ok] = np.max(probs, axis=1).astype(np.float32)

    bad = ~ok
    if bad.any():
        if centroides_3d is not None:
            pts_a = np.asarray(centroides_3d[anc_idx], dtype=np.float64)
            for g in np.nonzero(bad)[0]:
                d2 = np.sum((pts_a - centroides_3d[g][None, :]) ** 2, axis=1)
                labels_out[g] = int(labels_core[anc_idx[int(np.argmin(d2))]])
                conf_out[g] = 0.25
        else:
            labels_out[bad] = int(labels_core[anc_idx[0]])
            conf_out[bad] = 0.25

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
        conf[ok] = np.clip(conf_regions[reg_map[ok]], 0.0, 1.0).astype(np.float32) if conf_regions is not None else 1.0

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
    """Execute le solveur E002 (coeurs certifies 1A-1D + diffusion harmonique de Dirichlet exacte)."""
    cfg = config if config is not None else ConfigSolveur()
    R = int(desc.n_regions)
    if R != dec.n_regions:
        raise ValueError(f"Incoherence n_regions : decoupage={dec.n_regions}, descripteurs={R}")

    masque = np.asarray(dec.masque, dtype=bool)
    if R == 0 or not masque.any():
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
        lr = np.array([1], dtype=np.int32)
        cr = np.array([1.0], dtype=np.float32)
        carte, conf, couv = _projeter_labels_pixels_q16(dec, lr, cr)
        return ResultatSegmentation(carte, masque, 1, couv, lr, conf, {"raison": "region_unique"})

    tau_merge = float(cfg.extra.get("tau_merge", max(cfg.tau_fusion, 0.42)))
    deadzone = float(cfg.extra.get("chroma_deadzone", CHROMA_DEADZONE))
    chroma_scale = float(cfg.extra.get("chroma_scale", CHROMA_SCALE_E002))
    min_core_abs = int(cfg.extra.get("min_core_abs", MIN_CORE_ABS_E002))
    min_core_frac = float(cfg.extra.get("min_core_frac", MIN_CORE_FRAC_E002))
    gamma_core = float(cfg.extra.get("gamma_core", GAMMA_CORE_E002))
    beta_geom = float(cfg.extra.get("beta_geom", BETA_GEOM_E002))
    beta_spec = float(cfg.extra.get("beta_spec", BETA_SPEC_E002))
    beta_rel = float(cfg.extra.get("beta_rel", BETA_REL_E002))
    w_s = float(cfg.poids_speculaire)
    w_c = float(cfg.poids_chroma_metal)
    w_r = float(cfg.poids_relief)
    activer_relief = bool(cfg.extra.get("activer_relief", True))
    activer_q15_1b = bool(cfg.extra.get("activer_q15_1b", True))
    activer_dirichlet = bool(cfg.extra.get("activer_dirichlet", True))
    if not activer_relief:
        w_r = 0.0
        beta_rel = 0.0

    st = _extraire_stats_e002(desc)
    s1_0, s2_0, cnt_0, bin_w = st["s1"], st["s2"], st["cnt"], st["bin_w"]
    cs1_0, ccnt_0, q14_0 = st["cs1"], st["ccnt"], st["q14_val"]
    rel_sp_0, rel_e_0, obs_w0 = st["rel_sp"], st["rel_e"], st["obs"]
    has_rel_0 = st["has_rel"]
    is_crease, is_obs = st["is_crease"], st["is_obs"]

    aretes = np.asarray(dec.aretes, dtype=np.int32)
    E = aretes.shape[0]
    norm_r = np.asarray(dec.normales_3d, dtype=np.float64)
    n_len = np.maximum(np.linalg.norm(norm_r, axis=1, keepdims=True), 1e-12)
    norm_r = norm_r / n_len
    if st["dg_edges"].size == E and E > 0:
        dg_edges = st["dg_edges"]
    elif E > 0:
        dots = np.clip(np.sum(norm_r[aretes[:, 0]] * norm_r[aretes[:, 1]], axis=-1), -1.0, 1.0)
        dg_edges = np.clip(1.0 - dots, 0.0, 2.0)
    else:
        dg_edges = np.zeros(0, dtype=np.float64)

    # Indices des regions certifiees observables (`is_obs & ~is_crease`)
    obs_idx = np.nonzero(is_obs)[0]
    if obs_idx.size <= 1:
        lr = np.ones(R, dtype=np.int32)
        cr = np.ones(R, dtype=np.float32)
        carte, conf, couv = _projeter_labels_pixels_q16(dec, lr, cr)
        return ResultatSegmentation(carte, masque, 1, couv, lr, conf, {"raison": "peu_de_regions_obs"})

    # Statistiques additives en listes Python pour O(E log E) ultra-rapide dans heapq
    s1_l = s1_0.tolist()
    s2_l = s2_0.tolist()
    cnt_l = cnt_0.tolist()
    bin_w_l = bin_w.tolist()
    cs1_l = cs1_0.tolist()
    ccnt_l = ccnt_0.tolist()
    q14_l = [bool(x) for x in q14_0]
    w_rel_l = [float(obs_w0[r]) if has_rel_0[r] else 0.0 for r in range(R)]
    n_rel_mem = [1 if has_rel_0[r] else 0 for r in range(R)]
    rsp_sum_l = (rel_sp_0 * np.asarray(w_rel_l, dtype=np.float64)[:, None]).tolist()
    re_sum_l = (rel_e_0 * np.asarray(w_rel_l, dtype=np.float64)).tolist()
    re_log_0 = np.log1p(np.maximum(rel_e_0, 0.0) * 10.0)
    re_log_sum_l = (re_log_0 * np.asarray(w_rel_l, dtype=np.float64)).tolist()
    re2_sum_l = ((re_log_0 * re_log_0) * np.asarray(w_rel_l, dtype=np.float64)).tolist()
    n_mem = [1] * R
    lr_m = np.asarray(dec.labels_regions, dtype=np.int32)[masque]
    lr_m = lr_m[(lr_m >= 0) & (lr_m < R)]
    px_count_r = np.maximum(np.bincount(lr_m, minlength=R)[:R], 1).astype(np.int64)
    px_mem = px_count_r.tolist()
    B_n = s1_0.shape[1]
    D_rel_n = rel_sp_0.shape[1]
    inv_sqrt_drel = 1.0 / math.sqrt(max(D_rel_n, 1))

    parent = list(range(R))
    alive = [bool(is_obs[r]) for r in range(R)]
    version = [0] * R

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _dist_roots(ra: int, rb: int) -> tuple[float, float, float, float, float]:
        ds, dmax = _d_spec_fast(
            s1_l[ra], s2_l[ra], cnt_l[ra],
            s1_l[rb], s2_l[rb], cnt_l[rb],
            bin_w_l,
            n_a=n_mem[ra], n_b=n_mem[rb], min_core=min_core_abs,
        )
        cca = ccnt_l[ra]
        ccb = ccnt_l[rb]
        dq = 0.0
        if cca > 0.0 and ccb > 0.0:
            cva = cs1_l[ra]
            cvb = cs1_l[rb]
            ca0, ca1, ca2 = cva[0] / cca, cva[1] / cca, cva[2] / cca
            cb0, cb1, cb2 = cvb[0] / ccb, cvb[1] / ccb, cvb[2] / ccb
            act_a = q14_l[ra] and (ca0 * ca0 + ca1 * ca1 + ca2 * ca2 > deadzone * deadzone)
            act_b = q14_l[rb] and (cb0 * cb0 + cb1 * cb1 + cb2 * cb2 > deadzone * deadzone)
            if act_a or act_b:
                d0, d1, d2 = ca0 - cb0, ca1 - cb1, ca2 - cb2
                dq = chroma_scale * math.sqrt(d0 * d0 + d1 * d1 + d2 * d2)
                if dq > 4.0:
                    dq = 4.0
        dr_sq = 0.0
        dr = 0.0
        wra = w_rel_l[ra]
        wrb = w_rel_l[rb]
        if wra > 0.0 and wrb > 0.0:
            iwa = 1.0 / wra
            iwb = 1.0 / wrb
            ea = re_sum_l[ra] * iwa
            if ea < 0.0:
                ea = 0.0
            eb = re_sum_l[rb] * iwb
            if eb < 0.0:
                eb = 0.0
            fa = n_rel_mem[ra] / float(max(n_mem[ra], 1))
            fb = n_rel_mem[rb] / float(max(n_mem[rb], 1))
            f_min = fa if fa < fb else fb
            cov_w = 1.0 if f_min >= REL_COV_REF_E005 else (f_min / REL_COV_REF_E005)
            mla = re_log_sum_l[ra] * iwa
            mlb = re_log_sum_l[rb] * iwb
            vla = re2_sum_l[ra] * iwa - mla * mla
            if vla < 0.0:
                vla = 0.0
            vlb = re2_sum_l[rb] * iwb - mlb * mlb
            if vlb < 0.0:
                vlb = 0.0
            d_re = abs(mla - mlb) / math.sqrt(1.0 + 0.5 * (vla + vlb))
            dr_sq = (REL_SCALE_E005 * 1.20 * d_re) ** 2
            mre = ea if ea > eb else eb
            if mre > 1e-5:
                gate = mre / (mre + 0.05)
                rpa = rsp_sum_l[ra]
                rpb = rsp_sum_l[rb]
                srp = 0.0
                for k in range(D_rel_n):
                    dk = rpa[k] * iwa - rpb[k] * iwb
                    srp += dk * dk
                t_r = REL_SCALE_E005 * 0.80 * gate * math.sqrt(srp) * inv_sqrt_drel
                dr_sq += t_r * t_r
            dr = cov_w * math.sqrt(dr_sq)
        d_brdf = w_s * ds if (w_s * ds >= w_c * dq) else (w_c * dq)
        dt = math.sqrt(d_brdf * d_brdf + (w_r * dr) ** 2)
        return dt, ds, dmax, dq, dr

    def _merge_roots(ra: int, rb: int) -> None:
        parent[rb] = ra
        alive[rb] = False
        version[ra] += 1
        a1, b1 = s1_l[ra], s1_l[rb]
        a2, b2 = s2_l[ra], s2_l[rb]
        ac, bc = cnt_l[ra], cnt_l[rb]
        for k in range(B_n):
            a1[k] += b1[k]
            a2[k] += b2[k]
            ac[k] += bc[k]
        csa, csb = cs1_l[ra], cs1_l[rb]
        csa[0] += csb[0]
        csa[1] += csb[1]
        csa[2] += csb[2]
        ccnt_l[ra] += ccnt_l[rb]
        if q14_l[rb]:
            q14_l[ra] = True
        w_rel_l[ra] += w_rel_l[rb]
        n_rel_mem[ra] += n_rel_mem[rb]
        rpa, rpb = rsp_sum_l[ra], rsp_sum_l[rb]
        for k in range(D_rel_n):
            rpa[k] += rpb[k]
        re_sum_l[ra] += re_sum_l[rb]
        re_log_sum_l[ra] += re_log_sum_l[rb]
        re2_sum_l[ra] += re2_sum_l[rb]
        n_mem[ra] += n_mem[rb]
        px_mem[ra] += px_mem[rb]

    # Pre-construction de l'adjacence RAG totale (pour lissage relief 1-anneau, 1B et 2)
    adj_all: list[list[int]] = [[] for _ in range(R)]
    adj_smooth: list[set[int]] = [set() for _ in range(R)]
    adj_dg_smooth: list[list[tuple[int, float]]] = [[] for _ in range(R)]
    for e_idx in range(E):
        a = int(aretes[e_idx, 0])
        b = int(aretes[e_idx, 1])
        if a == b:
            continue
        dg_e = float(dg_edges[e_idx])
        adj_all[a].append(b)
        adj_all[b].append(a)
        if dg_e < DG_SMOOTH_EDGE:
            adj_dg_smooth[a].append((b, dg_e))
            adj_dg_smooth[b].append((a, dg_e))
        if alive[a] and alive[b] and dg_e < DG_SMOOTH_EDGE:
            adj_smooth[a].add(b)
            adj_smooth[b].add(a)

    # --- Lissage spatial 1-anneau du micro-relief sur aretes lisses (dg < 0.073) ---
    # Supprime les micro-points sur `rock` et stabilise les hachures `s09_relief` / `s12`.
    rel_sp_eff = rel_sp_0.copy()
    rel_e_eff = rel_e_0.copy()
    if E > 0 and np.any(has_rel_0):
        s1_tmp = s1_0.tolist()
        s2_tmp = s2_0.tolist()
        cnt_tmp = cnt_0.tolist()
        for r in range(R):
            if not has_rel_0[r] or not adj_dg_smooth[r]:
                continue
            w_acc = 1.0
            e_acc = float(rel_e_0[r])
            sp_acc = rel_sp_0[r].copy()
            for nb, dg_e in adj_dg_smooth[r]:
                if not has_rel_0[nb]:
                    continue
                ds_nb, _ = _d_spec_fast(s1_tmp[r], s2_tmp[r], cnt_tmp[r], s1_tmp[nb], s2_tmp[nb], cnt_tmp[nb], bin_w_l)
                if ds_nb >= 0.65:
                    continue
                wt = math.exp(-dg_e / 0.03)
                w_acc += wt
                e_acc += wt * float(rel_e_0[nb])
                sp_acc += wt * rel_sp_0[nb]
            if w_acc > 1.0:
                rel_e_eff[r] = e_acc / w_acc
                rel_sp_eff[r] = sp_acc / w_acc
        rsp_sum_l = (rel_sp_eff * np.asarray(w_rel_l, dtype=np.float64)[:, None]).tolist()
        re_sum_l = (rel_e_eff * np.asarray(w_rel_l, dtype=np.float64)).tolist()
        re_log_eff = np.log1p(np.maximum(rel_e_eff, 0.0) * 10.0)
        re_log_sum_l = (re_log_eff * np.asarray(w_rel_l, dtype=np.float64)).tolist()
        re2_sum_l = ((re_log_eff * re_log_eff) * np.asarray(w_rel_l, dtype=np.float64)).tolist()

    # --- ETAPE 1A : Fusion RAG spatiale sur surfaces lisses (O(E log E) heapq) ---
    heap: list[tuple[float, int, int, int, int]] = []
    for a in obs_idx:
        ai = int(a)
        for bi in adj_smooth[ai]:
            if bi > ai:
                dt, _, _, _, _ = _dist_roots(ai, bi)
                if dt < tau_merge:
                    heapq.heappush(heap, (dt, ai, bi, 0, 0))

    # Garde de re-empilage paresseux : `heap_ver` n'est incremente que lorsqu'on re-empile `s_ra`,
    # ce qui evite de jeter les aretes encore valides des grands continents fusionnes.
    heap_ver = [0] * R
    last_push_n = [1] * R
    n_merges_1a = 0
    while heap:
        dt, ra, rb, va, vb = heapq.heappop(heap)
        if dt >= tau_merge:
            break
        if not (alive[ra] and alive[rb]) or heap_ver[ra] != va or heap_ver[rb] != vb:
            continue
        if len(adj_smooth[rb]) > len(adj_smooth[ra]):
            ra, rb = rb, ra
        _merge_roots(ra, rb)
        n_merges_1a += 1

        s_ra = adj_smooth[ra]
        s_rb = adj_smooth[rb]
        s_ra.discard(rb)
        s_rb.discard(ra)
        ajoutes: list[int] = []
        for nb in s_rb:
            if not alive[nb] or nb == ra:
                continue
            adj_smooth[nb].discard(rb)
            if nb not in s_ra:
                s_ra.add(nb)
                ajoutes.append(nb)
            adj_smooth[nb].add(ra)
        s_rb.clear()

        if len(s_ra) <= 16 or n_mem[ra] >= int(1.20 * last_push_n[ra]) + 1:
            last_push_n[ra] = n_mem[ra]
            heap_ver[ra] += 1
            cands = s_ra
        else:
            cands = ajoutes
        v_ra = heap_ver[ra]
        for nb in cands:
            if not alive[nb]:
                continue
            dn, _, _, _, _ = _dist_roots(ra, nb)
            if dn < tau_merge:
                heapq.heappush(heap, (dn, ra, nb, v_ra, heap_ver[nb]))

    # --- ETAPE 1B : Test de continuite de rampe Q15 (saut sur arete frontiere lisse vs dispersion interne) ---
    n_merges_1b = 0
    s1_0_l_b = s1_0.tolist()
    s2_0_l_b = s2_0.tolist()
    cnt_0_l_b = cnt_0.tolist()

    def _collecter_aretes_inter_et_intra() -> tuple[
        dict[tuple[int, int], tuple[list[tuple[int, int]], int]],
        dict[int, list[tuple[int, int]]],
    ]:
        inter: dict[tuple[int, int], tuple[list[tuple[int, int]], int]] = {}
        intra: dict[int, list[tuple[int, int]]] = {}
        for e_idx in range(E):
            a = int(aretes[e_idx, 0])
            b = int(aretes[e_idx, 1])
            if a == b or not (is_obs[a] and is_obs[b]):
                continue
            ra = find(a)
            rb = find(b)
            est_lisse = float(dg_edges[e_idx]) < DG_SMOOTH_EDGE
            if ra == rb:
                if est_lisse:
                    lst = intra.setdefault(ra, [])
                    if len(lst) < 240:
                        lst.append((a, b))
            else:
                k = (ra, rb) if ra < rb else (rb, ra)
                if k not in inter:
                    inter[k] = ([], 0)
                l_s, n_tot = inter[k]
                if est_lisse:
                    l_s.append((a, b))
                inter[k] = (l_s, n_tot + 1)
        return inter, intra

    def _mediane_d_spec_aretes(edges_list: list[tuple[int, int]], max_eval: int = 160) -> float:
        if not edges_list:
            return 0.0
        step = max(1, len(edges_list) // max_eval)
        vals: list[float] = []
        for u, v in edges_list[::step]:
            ds_e, _ = _d_spec_fast(
                s1_0_l_b[u], s2_0_l_b[u], cnt_0_l_b[u],
                s1_0_l_b[v], s2_0_l_b[v], cnt_0_l_b[v],
                bin_w_l,
            )
            vals.append(ds_e)
        vals.sort()
        return vals[len(vals) // 2]

    def _mediane_d_rel_aretes(edges_list: list[tuple[int, int]], max_eval: int = 160) -> float:
        if not edges_list:
            return 0.0
        step = max(1, len(edges_list) // max_eval)
        vals: list[float] = []
        for u, v in edges_list[::step]:
            if has_rel_0[u] and has_rel_0[v]:
                vals.append(
                    _d_rel_scalaire(
                        rel_sp_eff[u], float(rel_e_eff[u]),
                        rel_sp_eff[v], float(rel_e_eff[v]),
                        True, True,
                    )
                )
        if not vals:
            return 0.0
        vals.sort()
        return vals[len(vals) // 2]

    ds_cut_max = Q15_SPEC_CUT_FACTOR * tau_merge
    dr_cut_max = Q15_REL_CUT_FACTOR * tau_merge
    bstar_jump_max = Q15_BSTAR_JUMP_FACTOR * tau_merge
    min_smooth_cut = min(Q15_SMOOTH_CUT_MIN, max(2, int(0.05 * R)))
    for _ in (range(3) if activer_q15_1b else ()):
        inter_b, intra_b = _collecter_aretes_inter_et_intra()
        med_in_cache: dict[int, float] = {}
        med_rel_in_cache: dict[int, float] = {}
        merged_any = False
        for (ra, rb), (smooth_cut, n_tot_cut) in inter_b.items():
            if len(smooth_cut) < min_smooth_cut:
                continue
            if float(len(smooth_cut)) < Q15_SMOOTH_FRAC_MIN * float(max(n_tot_cut, 1)):
                continue
            ra_c = find(ra)
            rb_c = find(rb)
            if ra_c == rb_c or not (alive[ra_c] and alive[rb_c]):
                continue
            # Garde Q14 + garde relief symetrique + garde b* (auto-calibrees sur tau_merge)
            _, _, _, dq_ab, dr_ab = _dist_roots(ra_c, rb_c)
            if dq_ab >= tau_merge:
                continue
            if activer_relief:
                dr_cut = _mediane_d_rel_aretes(smooth_cut)
                if dr_ab >= tau_merge:
                    if ra not in med_rel_in_cache:
                        med_rel_in_cache[ra] = _mediane_d_rel_aretes(intra_b.get(ra, []))
                    if rb not in med_rel_in_cache:
                        med_rel_in_cache[rb] = _mediane_d_rel_aretes(intra_b.get(rb, []))
                    dr_in = max(med_rel_in_cache[ra], med_rel_in_cache[rb], 0.03)
                    if dr_cut >= dr_cut_max or dr_cut > Q15_REL_RATIO_MAX * dr_in:
                        continue
                elif dr_cut >= tau_merge:
                    continue
            ds_cut = _mediane_d_spec_aretes(smooth_cut)
            if ds_cut >= ds_cut_max:
                continue
            if ra not in med_in_cache:
                med_in_cache[ra] = _mediane_d_spec_aretes(intra_b.get(ra, []))
            if rb not in med_in_cache:
                med_in_cache[rb] = _mediane_d_spec_aretes(intra_b.get(rb, []))
            ds_in = max(med_in_cache[ra], med_in_cache[rb], 0.03)
            if ds_cut > Q15_SPEC_RATIO_MAX * ds_in:
                continue
            # Garde b* : refuse de fusionner si la tranche de pic globale b* saute nettement sur la frontiere
            _, _, b_star = _d_spec_detail(
                s1_l[ra_c], s2_l[ra_c], cnt_l[ra_c],
                s1_l[rb_c], s2_l[rb_c], cnt_l[rb_c],
                bin_w_l,
                n_a=n_mem[ra_c], n_b=n_mem[rb_c], min_core=min_core_abs,
            )
            if 0 <= b_star < B_n:
                c1_b = s1_b = s2a_b = 0.0
                c2_b = s1b_b = s2b_b = 0.0
                for u, v in smooth_cut:
                    ua, vb = (u, v) if find(u) == ra_c else (v, u)
                    c1_b += cnt_0_l_b[ua][b_star]
                    s1_b += s1_0_l_b[ua][b_star]
                    s2a_b += s2_0_l_b[ua][b_star]
                    c2_b += cnt_0_l_b[vb][b_star]
                    s1b_b += s1_0_l_b[vb][b_star]
                    s2b_b += s2_0_l_b[vb][b_star]
                if c1_b >= 2.0 and c2_b >= 2.0:
                    ma_b = s1_b / c1_b
                    va_b = max(0.0, s2a_b / c1_b - ma_b * ma_b)
                    mb_b = s1b_b / c2_b
                    vb_b = max(0.0, s2b_b / c2_b - mb_b * mb_b)
                    diff_b = abs(ma_b - mb_b)
                    m_lo = ma_b if ma_b < mb_b else mb_b
                    sc_b = math.sqrt(VAR_OBS_W_E005 * (va_b + vb_b) + VAR_FLOOR_E005) * (1.0 + WEBER_SLOPE_E005 * m_lo)
                    se_b = math.sqrt(va_b / c1_b + vb_b / c2_b + SE_PRIOR_E005 * (1.0 / c1_b + 1.0 / c2_b))
                    z_b = diff_b / max(se_b, 1e-4)
                    d_bstar = (diff_b / max(sc_b, 1e-6)) * (1.0 if z_b >= Z_SIG_REF_E005 else z_b / Z_SIG_REF_E005)
                    if d_bstar >= bstar_jump_max and ds_cut > ds_in:
                        continue
            _merge_roots(ra_c, rb_c)
            n_merges_1b += 1
            merged_any = True
        if not merged_any:
            break

    # --- ETAPE 1C : Consolidation globale non locale (avec decalage rigide +-1.9 deg) ---
    racines = [r for r in range(R) if alive[r]]
    # Trie par taille decroissante et plafonne la matrice O(K^2) si besoin
    racines.sort(key=lambda r: -int(n_mem[r]))
    if len(racines) > 250:
        kept = racines[:250]
        rest = racines[250:]
        for r_s in rest:
            best_t = -1
            best_d = float("inf")
            for t in kept:
                dt, _, _, _, _ = _dist_roots(r_s, t)
                if dt < best_d:
                    best_d = dt
                    best_t = t
            if best_t >= 0 and best_d < tau_merge:
                _merge_roots(best_t, r_s)
        racines = [r for r in kept if alive[r]]

    n_merges_1c = 0
    K_cur = len(racines)
    if K_cur > 1:
        D_mat = np.full((K_cur, K_cur), np.inf, dtype=np.float64)
        for ia in range(K_cur):
            ra = racines[ia]
            for ib in range(ia + 1, K_cur):
                dt, _, _, _, _ = _dist_roots(ra, racines[ib])
                D_mat[ia, ib] = dt
                D_mat[ib, ia] = dt
        act = np.ones(K_cur, dtype=bool)
        while int(act.sum()) > 1:
            flat = int(np.argmin(D_mat))
            ia, ib = divmod(flat, K_cur)
            bd = float(D_mat[ia, ib])
            if bd >= tau_merge:
                break
            ra, rb = racines[ia], racines[ib]
            _merge_roots(ra, rb)
            n_merges_1c += 1
            act[ib] = False
            D_mat[ib, :] = np.inf
            D_mat[:, ib] = np.inf
            for jb in np.nonzero(act)[0]:
                if jb == ia:
                    continue
                dn, _, _, _, _ = _dist_roots(ra, racines[int(jb)])
                D_mat[ia, jb] = dn
                D_mat[jb, ia] = dn
        racines = [racines[i] for i in range(K_cur) if act[i]]

    # --- ETAPE 1D : Filtre de support des coeurs (regions + aire pixel + coherence Q14) ---
    min_support = max(min_core_abs, int(math.ceil(min_core_frac * float(obs_idx.size))))
    total_obs_px = int(np.sum(px_count_r[obs_idx]))
    min_px_support = int(math.ceil(MIN_CORE_PX_FRAC_E002 * float(max(total_obs_px, 1))))
    membres_par_racine: dict[int, list[int]] = {}
    for r_o in obs_idx:
        ri = int(r_o)
        membres_par_racine.setdefault(find(ri), []).append(ri)

    def _plus_grande_composante(nodes: list[int]) -> int:
        if len(nodes) <= 1:
            return len(nodes)
        s_nodes = set(nodes)
        vus: set[int] = set()
        best = 0
        for start in nodes:
            if start in vus:
                continue
            pile = [start]
            vus.add(start)
            sz = 0
            while pile:
                u = pile.pop()
                sz += 1
                for v in adj_all[u]:
                    if v in s_nodes and v not in vus:
                        vus.add(v)
                        pile.append(v)
            if sz > best:
                best = sz
        return best

    cores: list[int] = []
    for r in racines:
        nr = int(n_mem[r])
        est_q14_fort = False
        if bool(q14_l[r]) and float(ccnt_l[r]) > 0.0:
            cvr = cs1_l[r]
            ccr = float(ccnt_l[r])
            cnorm = math.sqrt((cvr[0] / ccr) ** 2 + (cvr[1] / ccr) ** 2 + (cvr[2] / ccr) ** 2)
            q14_mems = [m for m in membres_par_racine.get(r, []) if bool(q14_0[m])]
            n_q14 = len(q14_mems)
            if cnorm > PURITY_Q14_HIGH and ccr >= MIN_CCNT_Q14_PUR_E002 and nr >= MIN_CORE_Q14_PUR_E002:
                est_q14_fort = True
            elif cnorm > PURITY_Q14_SMALL and n_q14 >= MIN_CORE_Q14_PUR_E002 and ccr >= MIN_CCNT_Q14_PUR_E002:
                est_q14_fort = True
            elif cnorm > deadzone and n_q14 >= MIN_CORE_Q14_E002 and ccr >= MIN_CCNT_Q14_PUR_E002:
                if _plus_grande_composante(q14_mems) >= 4:
                    est_q14_fort = True
        if (nr >= min_support and px_mem[r] >= min_px_support) or est_q14_fort:
            cores.append(r)

    if len(cores) <= 1:
        lr = np.ones(R, dtype=np.int32)
        cr = np.ones(R, dtype=np.float32)
        carte, conf, couv = _projeter_labels_pixels_q16(dec, lr, cr)
        return ResultatSegmentation(
            carte_labels=carte,
            masque=masque,
            k_pred=1,
            couverture_masque=couv,
            labels_regions=lr,
            confiance=conf,
            diagnostics={
                "mode": "e002_homogene",
                "n_obs": int(obs_idx.size),
                "n_cores_avant_filtre": len(racines),
                "n_cores": len(cores),
                "tau_merge": tau_merge,
                "n_merges": [n_merges_1a, n_merges_1b, n_merges_1c],
            },
        )

    # Consolidation finale par k_max (si besoin)
    cores.sort(key=lambda r: -int(n_mem[r]))
    k_cap = max(2, int(cfg.k_max))
    while len(cores) > k_cap:
        best_p = (0, 1)
        best_d = float("inf")
        for ia in range(len(cores)):
            for ib in range(ia + 1, len(cores)):
                dt, _, _, _, _ = _dist_roots(cores[ia], cores[ib])
                if dt < best_d:
                    best_d = dt
                    best_p = (ia, ib)
        ra, rb = cores[best_p[0]], cores[best_p[1]]
        _merge_roots(ra, rb)
        cores.pop(best_p[1])

    core_map = {r: idx + 1 for idx, r in enumerate(cores)}
    k_pred = len(cores)

    # Ancres gamma = 40.0 sur coeurs certifies, 0.0 sur plis / cavites / zones aveugles
    labels_core = np.zeros(R, dtype=np.int32)
    gamma = np.zeros(R, dtype=np.float64)
    for r in obs_idx:
        rt = find(int(r))
        if rt in core_map:
            labels_core[int(r)] = core_map[rt]
            gamma[int(r)] = gamma_core

    # --- ETAPE 2 : Diffusion harmonique de Dirichlet exacte (ou plus proche ancre 3D en ablation) ---
    if activer_dirichlet:
        s1_0_l = s1_0.tolist()
        s2_0_l = s2_0.tolist()
        cnt_0_l = cnt_0.tolist()
        rows: list[int] = []
        cols: list[int] = []
        vals: list[float] = []
        if E > 0:
            for e_idx in range(E):
                a = int(aretes[e_idx, 0])
                b = int(aretes[e_idx, 1])
                if a == b:
                    continue
                dg = float(dg_edges[e_idx])
                if is_obs[a] and is_obs[b]:
                    ds, _ = _d_spec_fast(s1_0_l[a], s2_0_l[a], cnt_0_l[a], s1_0_l[b], s2_0_l[b], cnt_0_l[b], bin_w_l)
                    dr = (
                        _d_rel_scalaire(rel_sp_eff[a], float(rel_e_eff[a]), rel_sp_eff[b], float(rel_e_eff[b]), bool(has_rel_0[a]), bool(has_rel_0[b]))
                        if activer_relief
                        else 0.0
                    )
                else:
                    ds = 0.0
                    dr = 0.0
                # Poids purement geometriques + photometriques invariants (ZERO albedo diffus!)
                w_ab = math.exp(-beta_geom * dg - beta_spec * ds - beta_rel * dr)
                if w_ab < 1e-6:
                    w_ab = 1e-6
                rows.extend((a, b))
                cols.extend((b, a))
                vals.extend((w_ab, w_ab))

        W_graph = sparse.csr_matrix((vals, (rows, cols)), shape=(R, R), dtype=np.float64)
        labels_reg, conf_reg = _diffusion_harmonique_exacte(
            W=W_graph,
            gamma=gamma,
            labels_core=labels_core,
            k_pred=k_pred,
            centroides_3d=dec.centroides_3d,
        )
        mode_str = "e002_dirichlet"
    else:
        # Ablation sans diffusion harmonique : plus proche region ancre en distance 3D euclidienne.
        labels_reg = labels_core.copy()
        conf_reg = np.where(gamma > 0.0, 1.0, 0.25).astype(np.float32)
        anc_idx = np.nonzero((gamma > 0.0) & (labels_core >= 1) & (labels_core <= k_pred))[0]
        un_idx = np.nonzero(labels_reg <= 0)[0]
        if anc_idx.size > 0 and un_idx.size > 0:
            pts_a = np.asarray(dec.centroides_3d[anc_idx], dtype=np.float64)
            pts_u = np.asarray(dec.centroides_3d[un_idx], dtype=np.float64)
            d2 = np.sum((pts_u[:, None, :] - pts_a[None, :, :]) ** 2, axis=-1)
            nn = np.argmin(d2, axis=1)
            labels_reg[un_idx] = labels_core[anc_idx[nn]]
        elif un_idx.size > 0:
            labels_reg[un_idx] = 1
        mode_str = "e005_ablation_nn3d"
    carte, conf, couv = _projeter_labels_pixels_q16(dec, labels_reg, conf_reg)

    return ResultatSegmentation(
        carte_labels=carte,
        masque=masque,
        k_pred=k_pred,
        couverture_masque=couv,
        labels_regions=labels_reg,
        confiance=conf,
        diagnostics={
            "mode": mode_str,
            "regime_v1": bool(cfg.regime_v1),
            "n_obs": int(obs_idx.size),
            "n_cores": k_pred,
            "n_anchors": int(np.count_nonzero(gamma > 0.0)),
            "tau_merge": tau_merge,
            "n_merges": [n_merges_1a, n_merges_1b, n_merges_1c],
            "min_support": min_support,
        },
    )

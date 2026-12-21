"""E080 : fusion des petites regions denses par graphe d'adjacence, RAG-1 local puis RAG-2 non local.

Deux regions, ou deux groupes de regions, sont comparees par une divergence qui ne grandit pas avec leur aire :

- terme angulaire croise entre les plis 0 et 1 : perte de Student hors echantillon du modele conjoint moins celle du
  modele disjoint, sur les tranches de theta_h observees des deux cotes
- terme de saturation dans les tranches etroites (aluminium miroir contre plastique noir mat)
- terme conducteur et chromaticite du reflet (Q14)
- terme de micro-relief (Q15), seulement si `micro_relief` est fourni
- terme d'albedo borne, seulement en variantes C et D (P1). En variantes A et B, l'albedo n'est jamais lu

RAG-1 fusionne des voisins en comparant les bandes de regions de part et d'autre de chaque frontiere. Une derive
continue (veines du bois, `s06b`) est reconnue en comparant le saut a la frontiere au gradient des bandes suivantes.
RAG-2 reunit ensuite des composantes voisines ou disjointes, sauf si leur frontiere commune est en veto. Avant et
apres RAG-2, une redecoupe bornee rend chaque region de bord a la classe voisine qui l'explique nettement mieux, ce
qui corrige les fusions gloutonnes precoces d'une region bruitee.
Aucun nombre de LED ni de tranches n'est fixe dans le code (P8). Tout point du masque recoit un materiau (Q16).
"""

from __future__ import annotations

import heapq
import itertools
import math
import warnings
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from scipy.optimize import nnls
from scipy.sparse import csr_matrix

from matseg.types_regions import ConfigFusion, DonneesRegions, ResultatFusion

VARIANTES = ("A", "B", "C", "D")
ALPHA_MIN = 0.005
ALPHA_MAX = 0.80
SEUIL_ETROIT_DEG = 15.0
SEUIL_TRES_ETROIT_DEG = 8.0
PLANCHER_ABS = 0.25
PLANCHER_REL = 0.05
PLANCHER_REL_MAX = 0.35
PLANCHER_REL_MAX_ETROIT = 0.60
FACTEUR_DIFFUS_SPATIAL = 0.50
PLANCHER_SATURE = 0.03
PLANCHER_CHI = 0.08
SIGMA_CHI_DEFAUT = 0.05
SEUIL_F0_CONDUCTEUR = 0.2
SEUIL_F0_CHROMA = 0.12
SEUIL_CHROMA = 0.15
SEUIL_R2_LOBE = 0.3
ECHELLE_LAB = 25.0
COS_CONTINUATION = 0.5
SOUTIEN_DERIVE = 0.4
N_RELIEF_MAX = 25.0
PLANCHER_RELIEF_ABS = 0.06
PLANCHER_RELIEF_REL = 0.15
FACTEUR_RELIEF_SYS = 0.50
ENERGIE_PORTE_DIR = 0.15
DOF_RELIEF_MULTI = 5.0
MEDIANE_KHI2_1 = 0.454936423119572
SOUS_ECHANTILLONS = 16
MARGE_CALIBRATION = 1.15
FACTEUR_Q99_CALIBRATION = 1.40
PAS_CALIBRATION = 1.25
TAU_MIN_CALIBRATION = 1.5
ITERATIONS_CALIBRATION = 15
PENALITE_CENSURE = 10.0
MARGE_AFFINAGE = 0.25
PASSES_AFFINAGE = 8
TOURS_RAG2 = 4
TAILLE_MIN_COIN = 3
FRACTION_COIN = 0.5
BATCH_RAG2 = 4096

_CACHE_ATOMES: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}


@dataclass
class _Contexte:
    cfg: ConfigFusion
    etroit: np.ndarray
    tres_etroit: np.ndarray
    lam: np.ndarray  # [B], surdispersion additive par tranche de theta_h
    rel_tranche: np.ndarray  # [B], tolerance relative par tranche (estimee empiriquement inter-plis)
    k_diff_scene: float  # plancher spatial global proportionnel a sigma_diffus (Oren-Nayar / scan)
    s2_chi: float
    seuil_sature_brut: float
    echelle_relief: np.ndarray | None
    utilise_albedo: bool
    pas: float


def _bornes_tranches(centres: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    c = np.asarray(centres, dtype=np.float64).ravel()
    if c.size == 1:
        return np.array([0.0]), np.array([min(2.0 * c[0], 89.0) if c[0] > 0 else 1.0])
    mil = 0.5 * (c[1:] + c[:-1])
    bas = np.concatenate([[max(0.0, c[0] - (mil[0] - c[0]))], mil])
    haut = np.concatenate([mil, [min(c[-1] + (c[-1] - mil[-1]), 89.0)]])
    return bas, np.maximum(haut, bas + 1e-3)


def _ggx_d(theta_rad: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    a2 = alpha * alpha
    c2 = np.cos(theta_rad) ** 2
    return a2 / (math.pi * (c2 * (a2 - 1.0) + 1.0) ** 2)


def _atomes(centres: np.ndarray, n_atomes: int, bornes: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Lobes GGX moyennes sur chaque tranche (angle solide), en reflectance apparente pour F0 = 1."""
    c_arr = np.asarray(centres, dtype=np.float64).ravel()
    if bornes is not None:
        b_arr = np.asarray(bornes, dtype=np.float64).reshape(-1, 2)
        if b_arr.shape[0] == c_arr.size:
            bas, haut = b_arr[:, 0], np.maximum(b_arr[:, 1], b_arr[:, 0] + 1e-3)
            cle = (tuple(np.round(bas, 6)), tuple(np.round(haut, 6)), int(n_atomes))
        else:
            bas, haut = _bornes_tranches(c_arr)
            cle = (tuple(np.round(c_arr, 6)), int(n_atomes))
    else:
        bas, haut = _bornes_tranches(c_arr)
        cle = (tuple(np.round(c_arr, 6)), int(n_atomes))
    if cle in _CACHE_ATOMES:
        return _CACHE_ATOMES[cle]
    alphas = np.geomspace(ALPHA_MIN, ALPHA_MAX, max(int(n_atomes), 1))
    frac = (np.arange(SOUS_ECHANTILLONS) + 0.5) / SOUS_ECHANTILLONS
    theta = np.radians(bas[:, None] + (haut - bas)[:, None] * frac[None, :])
    poids = np.sin(theta) + 1e-6
    d = _ggx_d(theta[:, :, None], alphas[None, None, :])
    a = (d * poids[:, :, None]).sum(1) / poids.sum(1)[:, None] / 4.0
    _CACHE_ATOMES[cle] = (a, alphas)
    return a, alphas


def _sigmoide(x: float) -> float:
    return float(1.0 / (1.0 + math.exp(-max(min(x, 50.0), -50.0))))


def _varpro_vide(alphas: np.ndarray) -> dict[str, Any]:
    return {
        "valide": False,
        "poids": np.zeros(alphas.size),
        "alphas": alphas,
        "offset": np.zeros(3),
        "erreur": float("nan"),
        "erreur_dielectrique": float("nan"),
        "erreur_conducteur": float("nan"),
        "log_alpha_eff": float("nan"),
        "f0_rvb": np.zeros(3),
        "f0_eff": 0.0,
        "teinte_spec": np.ones(3),
        "chroma": 0.0,
        "r2": 0.0,
        "est_conducteur": False,
        "p_conducteur": 0.0,
        "prediction": np.zeros((0, 3)),
        "n_tranches_utiles": 0,
        "poids_total": 0.0,
    }


def _resoudre(x: np.ndarray, y: np.ndarray, sw: np.ndarray) -> tuple[np.ndarray, float]:
    sol, _ = nnls(x * sw[:, None], y * sw, maxiter=50 * x.shape[1])
    res = (x @ sol - y) * sw
    return sol, float(res @ res)


def ajuster_varpro_region(
    exces_brut_rvb: np.ndarray,
    poids_ang: np.ndarray,
    taux_sature: np.ndarray,
    chi_spec: np.ndarray,
    poids_chi: np.ndarray,
    tranches_centres_deg: np.ndarray,
    cfg: ConfigFusion,
    *,
    compte_tot: np.ndarray | None = None,
    plancher_sat: float = 0.0,
    chi_led_ref: np.ndarray | None = None,
    tranches_bornes: np.ndarray | None = None,
) -> dict[str, Any]:
    """Ajuste un dictionnaire de lobes GGX et un decalage diffus sur les tranches de theta_h d'une region.

    Les entrees sont celles d'une region, avec ou sans l'axe des plis : `exces_brut_rvb` [2, B, 3] ou [B, 3],
    `poids_ang` et `taux_sature` [2, B] ou [B], `chi_spec` [2, 2] ou [2], `poids_chi` [2] ou scalaire.
    Les plis sont reunis par leurs poids. Les poids des lobes sont positifs (NNLS).

    Deux hypotheses sont comparees. Dielectrique : reflet achromatique, memes poids sur R, V et B. Conducteur (Q14) :
    teinte du reflet F0 en RVB, tiree de `chi_spec` si mesure, sinon du rapport RVB des tranches les plus fortes.
    Une tranche saturee (`taux_sature` > 0) donne une borne basse unilaterale : les pixels satures, retires de la
    moyenne, etaient les plus brillants. La borne vaut le maximum entre le plus grand exces observe majore de
    `taux_sature` et `plancher_sat` (seuil physique de saturation pour les metaux miroirs). Elle n'agit que si le
    lobe ajuste passe en dessous. Une tranche saturee a plus de 50 % n'est plus prise comme mesure.
    """
    a_tranches, alphas = _atomes(np.asarray(tranches_centres_deg), cfg.n_atomes_ggx, bornes=tranches_bornes)
    e = np.asarray(exces_brut_rvb, dtype=np.float64)
    w = np.asarray(poids_ang, dtype=np.float64)
    t = np.asarray(taux_sature, dtype=np.float64)
    if e.ndim == 2:
        e, w, t = e[None], w[None], t[None]
    chi = np.asarray(chi_spec, dtype=np.float64).reshape(-1, 2)
    pc = np.atleast_1d(np.asarray(poids_chi, dtype=np.float64)).ravel()
    if pc.size == 1:
        pc = np.repeat(pc, chi.shape[0])
    n_b = e.shape[1]
    if a_tranches.shape[0] != n_b:
        raise ValueError("tranches_centres_deg et exces_brut_rvb n'ont pas le meme nombre de tranches")

    ok = np.isfinite(e).all(-1) & np.isfinite(w) & (w > 0)
    wv = np.where(ok, w, 0.0)
    w_b = wv.sum(0)
    with np.errstate(invalid="ignore", divide="ignore"):
        y = (np.where(ok[..., None], e, 0.0) * wv[..., None]).sum(0) / w_b[:, None]
    y = np.where(w_b[:, None] > 0, y, np.nan)
    t = np.where(np.isfinite(t), np.clip(t, 0.0, 1.0), np.nan)
    if compte_tot is not None:
        ct = np.asarray(compte_tot, dtype=np.float64)
        if ct.ndim == 1:
            ct = ct[None]
        ct = np.where(np.isfinite(ct) & (ct > 0) & np.isfinite(t), ct, 0.0)
        ct_b = ct.sum(0)
        taux = np.divide((np.nan_to_num(t, nan=0.0) * ct).sum(0), ct_b, out=np.zeros(n_b), where=ct_b > 0)
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            taux = np.nan_to_num(np.nanmean(t, axis=0), nan=0.0)

    observe = w_b > 0
    y_max = np.maximum(np.nanmax(np.where(observe[:, None], y, np.nan), axis=0), 0.0) if observe.any() else np.zeros(3)
    w_ref = float(np.median(w_b[observe])) if observe.any() else 1.0
    plancher = max(float(plancher_sat), 0.0)
    censure = (taux > 0) & (observe.any() or (plancher > 0.0))
    borne = np.zeros((n_b, 3))
    for b in np.where(censure)[0]:
        base = np.maximum(y[b], y_max) if observe[b] else y_max
        b_rel = base * (1.0 + taux[b])
        if plancher > 0.0:
            y_obs_b = np.maximum(y[b], 0.0) if observe[b] else np.zeros(3)
            b_phys = (1.0 - taux[b]) * y_obs_b + taux[b] * plancher
            borne[b] = np.maximum(b_rel, b_phys)
        else:
            borne[b] = b_rel
    garde = observe & ~(taux >= 0.5)
    idx = np.where(garde & np.isfinite(y).all(-1))[0]
    idx_c = np.where(censure & (borne.max(1) > 0))[0]
    if idx.size == 0:
        if idx_c.size > 0 and plancher > 0.0:
            f0_sat = float(np.max(borne[idx_c].max(axis=1) / np.maximum(a_tranches[idx_c].max(axis=1), 1e-6)))
            out_sat = _varpro_vide(alphas)
            out_sat.update({
                "valide": True,
                "f0_rvb": np.full(3, f0_sat),
                "f0_eff": f0_sat,
                "r2": 1.0,
                "est_conducteur": bool(f0_sat >= SEUIL_F0_CONDUCTEUR),
                "p_conducteur": _sigmoide((f0_sat - SEUIL_F0_CONDUCTEUR) / 0.05),
                "n_tranches_utiles": int(idx_c.size),
            })
            return out_sat
        return _varpro_vide(alphas)
    n_k = alphas.size
    nb = idx.size
    w_moy = w_b[idx].mean()
    wn = w_b[idx] / w_moy
    sw = np.sqrt(np.tile(wn, 3))
    sw_c = np.sqrt(PENALITE_CENSURE * np.tile(np.maximum(w_b[idx_c], w_ref) / w_moy, 3))
    yv = y[idx].T.reshape(-1)
    bv = borne[idx_c].T.reshape(-1)

    def plan(lignes: np.ndarray) -> np.ndarray:
        n = lignes.size
        x = np.zeros((3 * n, n_k + 6))
        for c in range(3):
            x[c * n:(c + 1) * n, :n_k] = a_tranches[lignes]
            x[c * n:(c + 1) * n, n_k + 2 * c] = 1.0
            x[c * n:(c + 1) * n, n_k + 2 * c + 1] = -1.0
        return x

    plans = (plan(idx), plan(idx_c), plan(np.arange(n_b)))

    def teinter(x: np.ndarray, teinte: np.ndarray | None) -> np.ndarray:
        if teinte is None:
            return x
        n = x.shape[0] // 3
        x = x.copy()
        for c in range(3):
            x[c * n:(c + 1) * n, :n_k] *= teinte[c]
        return x

    def ajuster(teinte: np.ndarray | None) -> tuple[np.ndarray, float, np.ndarray]:
        x, xc, xt = (teinter(m, teinte) for m in plans)
        sol, sse = _resoudre(x, yv, sw)
        if idx_c.size:
            actif = xc @ sol < bv
            if actif.any():
                sol, _ = _resoudre(np.vstack([x, xc[actif]]), np.concatenate([yv, bv[actif]]),
                                   np.concatenate([sw, sw_c[actif]]))
                res = (x @ sol - yv) * sw
                manque = np.maximum(bv - xc @ sol, 0.0) * sw_c
                sse = float(res @ res + manque @ manque)
        return sol, sse, xt @ sol

    y_moy = (wn[:, None] * y[idx]).sum(0) / wn.sum()
    sse_nul = float((wn[:, None] * (y[idx] - y_moy) ** 2).sum())
    if idx_c.size:
        manque = np.maximum(borne[idx_c] - y_moy, 0.0)
        sse_nul += float((PENALITE_CENSURE * np.maximum(w_b[idx_c], w_ref)[:, None] / w_moy * manque**2).sum())
    sol_d, sse_d, pred_d = ajuster(None)

    chi_ok = np.isfinite(chi).all(-1) & (pc[: chi.shape[0]] > 0) if pc.size >= chi.shape[0] else np.zeros(0, bool)
    if chi_ok.any():
        chi_m = (chi[chi_ok] * pc[: chi.shape[0]][chi_ok, None]).sum(0) / pc[: chi.shape[0]][chi_ok].sum()
        if chi_led_ref is not None:
            chi_m = chi_m - np.asarray(chi_led_ref, dtype=np.float64).ravel()[:2]
        chi_c0 = max(min(float(chi_m[0]), 3.0), -3.0)
        chi_c1 = max(min(float(chi_m[1]), 3.0), -3.0)
        teinte = np.array([math.exp(chi_c0), 1.0, math.exp(chi_c1)])
        params_teinte = 1
    else:
        pos = np.maximum(y[idx], 0.0)
        force = pos.mean(1)
        haut = force >= 0.5 * force.max() if force.max() > 0 else np.ones(nb, bool)
        num = (wn[haut, None] * pos[haut]).sum(0)
        teinte = num / num[1] if num[1] > 0 else np.ones(3)
        if chi_led_ref is not None:
            ref = np.asarray(chi_led_ref, dtype=np.float64).ravel()[:2]
            t_ref = np.array([math.exp(max(min(float(ref[0]), 3.0), -3.0)), 1.0, math.exp(max(min(float(ref[1]), 3.0), -3.0))])
            teinte = teinte / t_ref
        params_teinte = 2
    teinte = np.clip(teinte, 0.05, 20.0)
    teinte = teinte / teinte.mean()
    sol_c, sse_c, pred_c = ajuster(teinte)

    n_l = 3 * nb
    ic_d = n_l * math.log(sse_d / n_l + 1e-12) + (np.count_nonzero(sol_d[:n_k]) + 1) * math.log(n_l + 1)
    ic_c = n_l * math.log(sse_c / n_l + 1e-12) + (np.count_nonzero(sol_c[:n_k]) + 1 + params_teinte) * math.log(
        n_l + 1
    )
    cond_mieux = ic_c < ic_d
    if cond_mieux:
        sol, sse, f0, pred = sol_c, sse_c, sol_c[:n_k].sum() * teinte, pred_c
    else:
        sol, sse, f0, pred = sol_d, sse_d, np.full(3, sol_d[:n_k].sum()), pred_d
    r2 = float(max(0.0, 1.0 - sse / sse_nul)) if sse_nul > 0 else 0.0
    log_t = np.log(teinte)
    chroma = float(np.linalg.norm(log_t - log_t.mean()))
    f0_eff = float(f0.mean())
    poids = sol[:n_k]
    log_alpha = float((poids * np.log(alphas)).sum() / poids.sum()) if poids.sum() > 0 else float("nan")
    lobe_ok = r2 >= SEUIL_R2_LOBE and f0_eff > 0
    par_amplitude = lobe_ok and f0_eff >= SEUIL_F0_CONDUCTEUR
    par_teinte = lobe_ok and cond_mieux and (f0_eff >= SEUIL_F0_CHROMA) and (chroma >= SEUIL_CHROMA)
    est = bool(par_amplitude or par_teinte)
    p_amp = _sigmoide((f0_eff - SEUIL_F0_CONDUCTEUR) / 0.05)
    p_tei_gate = _sigmoide((f0_eff - SEUIL_F0_CHROMA) / 0.03)
    p_tei = (_sigmoide((chroma - SEUIL_CHROMA) / 0.04) * p_tei_gate) if cond_mieux else 0.0
    p = max(p_amp, p_tei) * min(1.0, r2 / SEUIL_R2_LOBE)
    somme_w = float(wn.sum() * 3)
    return {
        "valide": True,
        "poids": poids,
        "alphas": alphas,
        "offset": sol[n_k::2] - sol[n_k + 1::2],
        "erreur": sse / somme_w,
        "erreur_dielectrique": sse_d / somme_w,
        "erreur_conducteur": sse_c / somme_w,
        "log_alpha_eff": log_alpha,
        "f0_rvb": f0,
        "f0_eff": f0_eff,
        "teinte_spec": teinte,
        "chroma": chroma,
        "r2": r2,
        "est_conducteur": est,
        "p_conducteur": float(p),
        "prediction": pred.reshape(3, n_b).T,
        "n_tranches_utiles": int(nb),
        "poids_total": float(w_b.sum()),
    }


def _verifier(d: DonneesRegions, cfg: ConfigFusion) -> None:
    if cfg.variante_albedo not in VARIANTES:
        raise ValueError(f"variante_albedo doit etre dans {VARIANTES}, recu {cfg.variante_albedo!r}")
    r, b = int(d.n_regions), int(d.n_tranches)
    formes = {
        "exces_rvb": (r, 2, b, 3),
        "exces_brut_rvb": (r, 2, b, 3),
        "poids_ang": (r, 2, b),
        "compte_ang": (r, 2, b),
        "compte_sature": (r, 2, b),
        "taux_sature": (r, 2, b),
        "chi_spec": (r, 2, 2),
        "poids_chi": (r, 2),
        "poids_px": (r,),
        "centres_3d": (r, 3),
        "tranches_centres_deg": (b,),
    }
    for nom, forme in formes.items():
        if np.shape(getattr(d, nom)) != forme:
            raise ValueError(f"{nom} : forme {np.shape(getattr(d, nom))} attendue {forme}")
    if cfg.variante_albedo in ("C", "D") and np.shape(d.albedo_lab) != (r, 3):
        raise ValueError("albedo_lab doit avoir la forme [R, 3] en variantes C et D")
    if d.micro_relief is not None and np.shape(d.micro_relief)[0] != r:
        raise ValueError("micro_relief doit avoir R lignes")


def _aretes_propres(d: DonneesRegions) -> tuple[np.ndarray, np.ndarray]:
    r = int(d.n_regions)
    ar = np.asarray(d.aretes, dtype=np.int64).reshape(-1, 2)
    lg = np.asarray(d.longueurs_aretes, dtype=np.float64).ravel()
    if lg.size != ar.shape[0]:
        raise ValueError("longueurs_aretes doit avoir une valeur par arete")
    u, v = np.minimum(ar[:, 0], ar[:, 1]), np.maximum(ar[:, 0], ar[:, 1])
    garde = (u != v) & (u >= 0) & (v < r) & np.isfinite(lg)
    u, v, lg = u[garde], v[garde], np.maximum(lg[garde], 0.0)
    if u.size == 0:
        return np.zeros((0, 2), np.int64), np.zeros(0)
    cle, inv = np.unique(u * r + v, return_inverse=True)
    return np.stack([cle // r, cle % r], 1), np.bincount(inv, weights=lg, minlength=cle.size)


def _stats_regions(d: DonneesRegions, utilise_albedo: bool, p_cond: np.ndarray, w_brut: np.ndarray) -> dict:
    r = int(d.n_regions)
    pa = np.asarray(d.poids_ang, dtype=np.float64)
    ex = np.asarray(d.exces_rvb, dtype=np.float64)
    ok = np.isfinite(ex).all(-1) & np.isfinite(pa) & (pa > 0)
    w = np.where(ok, pa, 0.0)
    exb = np.asarray(d.exces_brut_rvb, dtype=np.float64)
    okb = np.isfinite(exb).all(-1) & np.isfinite(pa) & (pa > 0)
    wb = np.where(okb, pa, 0.0)
    ca = np.nan_to_num(np.asarray(d.compte_ang, dtype=np.float64)).clip(0)
    cs = np.nan_to_num(np.asarray(d.compte_sature, dtype=np.float64)).clip(0)
    taux = np.nan_to_num(np.asarray(d.taux_sature, dtype=np.float64), nan=0.0).clip(0.0, 1.0)
    nt_est = np.where((cs > 0) & (taux > 1e-6), np.rint(cs / np.maximum(taux, 1e-6)), ca + cs)
    nt = np.maximum(ca + cs, nt_est)
    chi = np.asarray(d.chi_spec, dtype=np.float64)
    pchi = np.nan_to_num(np.asarray(d.poids_chi, dtype=np.float64)).clip(0)
    cw = np.where(np.isfinite(chi).all(-1), pchi, 0.0)
    px = np.nan_to_num(np.asarray(d.poids_px, dtype=np.float64)).clip(0)
    st = {
        "S": np.where(ok[..., None], ex, 0.0) * w[..., None],
        "W": w,
        "Sb": np.where(okb[..., None], exb, 0.0) * wb[..., None],
        "Wb": wb,
        "ca": np.where(ok, ca, 0.0),
        "ns": cs,
        "nt": nt,
        "cs": np.where(cw[..., None] > 0, chi, 0.0) * cw[..., None],
        "cw": cw,
        "ps": p_cond * w_brut,
        "pw": w_brut,
        "nobs": nt.sum((1, 2)),
        "px": px,
        "nreg": np.ones(r),
    }
    if utilise_albedo:
        lab = np.asarray(d.albedo_lab, dtype=np.float64)
        lw = np.where(np.isfinite(lab).all(-1), np.maximum(px, 1e-9), 0.0)
        st["ls"] = np.where(lw[:, None] > 0, lab, 0.0) * lw[:, None]
        st["lw"] = lw
    if d.micro_relief is not None:
        rel = np.asarray(d.micro_relief, dtype=np.float64)
        rw = np.isfinite(rel).all(-1).astype(np.float64)
        st["rs"] = np.where(rw[:, None] > 0, rel, 0.0)
        st["rw"] = rw
    return st


def _prendre(st: dict, idx: np.ndarray) -> dict:
    return {k: v[idx] for k, v in st.items()}


def _somme_groupes(st: dict, groupes: list[np.ndarray]) -> dict:
    tailles = np.array([len(g) for g in groupes], dtype=np.int64)
    idx = np.concatenate([np.asarray(g, dtype=np.int64) for g in groupes])
    return _somme_segments(st, idx, np.concatenate([[0], np.cumsum(tailles)[:-1]]))


def _somme_segments(st: dict, idx: np.ndarray, debuts: np.ndarray) -> dict:
    return {k: np.add.reduceat(v[idx], debuts, axis=0) for k, v in st.items()}


def _segments(groupe: np.ndarray, region: np.ndarray, r: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Couples (groupe, region) sans doublon, tries par groupe : indices de regions et debut de chaque groupe."""
    cles = np.unique(groupe * r + region)
    g = cles // r
    debuts = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    return cles % r, debuts, g[debuts]


def _voisins_de(indptr: np.ndarray, indices: np.ndarray, ens: np.ndarray) -> np.ndarray:
    deb = indptr[ens]
    n = indptr[ens + 1] - deb
    tot = int(n.sum())
    if tot == 0:
        return np.zeros(0, dtype=indices.dtype)
    decal = np.repeat(deb - np.cumsum(n) + n, n) + np.arange(tot)
    return np.unique(indices[decal])


def _somme_par_label(st: dict, labels: np.ndarray, k: int) -> dict:
    out = {}
    for cle, v in st.items():
        acc = np.zeros((k,) + v.shape[1:])
        np.add.at(acc, labels, v)
        out[cle] = acc
    return out


def _estimer_contexte(st: dict, d: DonneesRegions, aretes: np.ndarray, cfg: ConfigFusion, utilise: bool) -> _Contexte:
    w = st["W"]
    n_b = w.shape[2]
    centres_b = np.asarray(d.tranches_centres_deg, dtype=np.float64)
    etroit = centres_b < SEUIL_ETROIT_DEG
    tres_etroit = centres_b < SEUIL_TRES_ETROIT_DEG
    rel_tranche = np.full(n_b, PLANCHER_REL, dtype=np.float64)

    # Plancher spatial global proportionnel a sigma_diffus (Oren-Nayar / bruit de maillage, 0 si absent en test)
    k_diff_scene = 0.0
    if isinstance(d.meta, dict) and d.meta.get("sigma_scene") and d.meta.get("echelle_albedo_lab"):
        sig_sc = float(d.meta["sigma_scene"])
        ech_lab = float(d.meta["echelle_albedo_lab"])
        ech_rvb = d.meta.get("echelle_rvb")
        e_moy = float(np.mean(ech_rvb)) if ech_rvb is not None else 1.0
        if sig_sc > 0.0 and e_moy > 0.0 and d.sigma_diffus > 0.0:
            k_diff_scene = FACTEUR_DIFFUS_SPATIAL * float(d.sigma_diffus) * (ech_lab / e_moy) / sig_sc

    with np.errstate(invalid="ignore", divide="ignore"):
        m = st["S"] / w[..., None]
        deux = (w[:, 0] > 0) & (w[:, 1] > 0)
        var = 1.0 / w[:, 0] + 1.0 / w[:, 1]
        r2_all = (m[:, 0] - m[:, 1]) ** 2 / var[..., None]
    r2_glob = r2_all[deux].ravel()
    r2_glob = r2_glob[np.isfinite(r2_glob)]
    lam_glob = max(1e-2, float(np.median(r2_glob)) / MEDIANE_KHI2_1) if r2_glob.size >= 10 else 1.0
    lam = np.full(n_b, lam_glob, dtype=np.float64)
    for b in range(n_b):
        ok_b = deux[:, b]
        if int(ok_b.sum()) < 10:
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            diff2 = (m[ok_b, 0, b] - m[ok_b, 1, b]) ** 2
            v_b = np.broadcast_to(var[ok_b, b, None], diff2.shape)
            ma_b = 0.5 * (np.abs(m[ok_b, 0, b]) + np.abs(m[ok_b, 1, b]))
        fini = np.isfinite(diff2) & np.isfinite(v_b) & (v_b > 0) & np.isfinite(ma_b)
        if int(fini.sum()) < 10:
            continue
        # 1. Constante additive lam[b] estimee sur la moitie calme (insensible aux pics brillants)
        seuil_calme = float(np.median(ma_b[fini]))
        calme = fini & (ma_b <= seuil_calme + 1e-12)
        rb = (diff2[calme] / v_b[calme])
        if rb.size >= 10:
            lam[b] = max(1e-2, float(np.median(rb)) / MEDIANE_KHI2_1)
    # Borne lam[b] sur les tranches etroites par le fond diffus : sur une sphere miroir, 100 % des pixels de [0, 4 deg]
    # sont brillants, le jitter speculaire appartient au terme multiplicatif rel_tranche[b], pas au bruit additif.
    large = ~etroit
    lam_diffus = float(np.median(lam[large])) if large.any() else float(np.median(lam))
    lam = np.where(etroit, np.minimum(lam, 2.5 * max(lam_diffus, 1.0)), lam)
    for b in range(n_b):
        ok_b = deux[:, b]
        if int(ok_b.sum()) < 10:
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            diff2 = (m[ok_b, 0, b] - m[ok_b, 1, b]) ** 2
            v_b = np.broadcast_to(var[ok_b, b, None], diff2.shape)
            ma_b = 0.5 * (np.abs(m[ok_b, 0, b]) + np.abs(m[ok_b, 1, b]))
        fini = np.isfinite(diff2) & np.isfinite(v_b) & (v_b > 0) & np.isfinite(ma_b)
        # 2. Jitter multiplicatif empirique gamma[b] sur toute tranche portant un signal brillant (metaux brosses inclus)
        brill = fini & (ma_b > 2.0 * np.sqrt(lam[b] * v_b))
        if int(brill.sum()) >= 10:
            exces_g = np.maximum(diff2[brill] - lam[b] * v_b[brill], 0.0) / (2.0 * np.maximum(ma_b[brill] ** 2, 1e-12))
            gamma_b = math.sqrt(float(np.median(exces_g)) / MEDIANE_KHI2_1)
            plafond = PLANCHER_REL_MAX_ETROIT if tres_etroit[b] else PLANCHER_REL_MAX
            rel_tranche[b] = max(PLANCHER_REL, min(gamma_b, plafond))

    cw = st["cw"]
    with np.errstate(invalid="ignore", divide="ignore"):
        chi = st["cs"] / cw[..., None]
        deux_c = (cw[:, 0] > 0) & (cw[:, 1] > 0)
        rc = ((chi[:, 0] - chi[:, 1]) ** 2 / (1.0 / cw[:, 0] + 1.0 / cw[:, 1])[:, None])[deux_c].ravel()
    rc = rc[np.isfinite(rc)]
    s2_chi = float(np.median(rc)) / MEDIANE_KHI2_1 if rc.size >= 10 else SIGMA_CHI_DEFAUT**2

    echelle = None
    if "rs" in st:
        rel = st["rs"]
        valide = st["rw"] > 0
        if aretes.shape[0] and valide.any():
            ok = valide[aretes[:, 0]] & valide[aretes[:, 1]]
            diff = np.abs(rel[aretes[ok, 0]] - rel[aretes[ok, 1]])
            e = 1.4826 * np.median(diff, axis=0) / math.sqrt(2.0) if diff.shape[0] else np.zeros(rel.shape[1])
        else:
            e = np.zeros(rel.shape[1])
        niveau = np.median(np.abs(rel[valide]), axis=0) if valide.any() else np.zeros(rel.shape[1])
        echelle = np.maximum(e, np.maximum(0.01 * niveau, 1e-9))
        if rel.shape[1] >= 12:
            # Plancher physique de bruit capteur sur les 12 descripteurs F1-4 adimensionnes (evite echelle=0.0008 sur sphere lisse)
            echelle = np.maximum(echelle, 0.04)

    centres = np.asarray(d.centres_3d, dtype=np.float64)
    if aretes.shape[0]:
        pas = float(np.median(np.linalg.norm(centres[aretes[:, 1]] - centres[aretes[:, 0]], axis=1)))
    else:
        pas = 1.0
    seuil_sat = float(d.meta.get("seuil_sature_brut", 0.0)) if isinstance(d.meta, dict) else 0.0
    return _Contexte(cfg, etroit, tres_etroit, lam, rel_tranche, k_diff_scene, s2_chi, seuil_sat, echelle, utilise, max(pas, 1e-9))


def _phi(z: np.ndarray, nu: float) -> np.ndarray:
    return 0.5 * (nu + 1.0) * np.log1p(z * z / nu)


def _nll(r: np.ndarray, s2: np.ndarray, nu: float) -> np.ndarray:
    return 0.5 * (nu + 1.0) * np.log1p(r * r / (nu * s2)) + 0.5 * np.log(s2)


def _croise(z0: np.ndarray, z1: np.ndarray) -> np.ndarray:
    """Accord des deux plis : meme signe, on garde le plus petit ecart. Un seul pli : moitie de son ecart."""
    f0, f1 = np.isfinite(z0), np.isfinite(z1)
    a0, a1 = np.where(f0, z0, 0.0), np.where(f1, z1, 0.0)
    m = np.where(a0 * a1 > 0, np.sign(a0) * np.minimum(np.abs(a0), np.abs(a1)), 0.0)
    return np.where(f0 & f1, m, np.where(f0, 0.5 * a0, np.where(f1, 0.5 * a1, np.nan)))


def _z(x: np.ndarray) -> np.ndarray:
    return np.where(np.isnan(x), 0.0, x)


def _divergence(a: dict, b: dict, ctx: _Contexte) -> dict[str, np.ndarray]:
    """Divergence entre les groupes a[i] et b[i], vectorisee sur i. Ne depend pas de la taille des groupes."""
    cfg = ctx.cfg
    nu = float(cfg.nu_student)
    n = a["W"].shape[0]
    w0 = max(float(cfg.min_obs_region), 1.0)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        w = np.stack([a["W"], b["W"]])
        s = np.stack([a["S"], b["S"]])
        ca = np.stack([a["ca"], b["ca"]])
        m_brut = s / w[..., None]
        mut = (w[:, :, 0] > 0).all(0) & (w[:, :, 1] > 0).all(0)
        lam = ctx.lam[None, :]  # [1, B]
        rel_b = ctx.rel_tranche[None, :, None]  # [1, B, 1]
        k2_base = (PLANCHER_ABS ** 2) * lam[..., None] + (ctx.k_diff_scene ** 2)  # [1, B, 1]
        s0 = np.sqrt(np.maximum(k2_base, 1e-12))
        # Physique BRDF passive : f_spec >= 0. Borne les queues negatives extremes (crevasses/ombres) sans toucher au bruit normal (+/- 2 sigma).
        m_plancher = -np.maximum(
            1.5 * s0[None, :, None, :, :],
            2.0 * np.sqrt(lam[None, :, None, :, None] / np.maximum(w[..., None], 1e-6)),
        )
        m = np.maximum(m_brut, m_plancher)
        s_eff = np.where(w[..., None] > 0, m * w[..., None], 0.0)
        m_grp = _z(s_eff.sum(2) / np.maximum(w.sum(2), 1e-300)[..., None])  # [2, N, B, 3]
        k2_disj = k2_base[None, ...] + (rel_b[None, ...] * m_grp) ** 2  # [2, N, B, 3]
        # Modele conjoint symetrique : m_sym et precision bornee par k2_joint garantissent l'invariance exacte
        # vis-a-vis du rapport de tailles W0/W1 tout en preservant le point milieu lineaire BRDF sur les bords mixtes.
        m_sym = 0.5 * (np.abs(m_grp[0]) + np.abs(m_grp[1]))
        k2_joint = k2_base + (rel_b * m_sym) ** 2  # [N, B, 3]
        v_obs = lam[None, :, None, :, None] / np.maximum(w[..., None], 1e-300)  # [2, N, 2, B, 3]
        prec = np.where(w[..., None] > 0, 1.0 / (v_obs + k2_disj[:, :, None, :, :]), 0.0)
        prec_sum = np.maximum(prec[0] + prec[1], 1e-300)
        mp = (prec[0] * _z(m[0]) + prec[1] * _z(m[1])) / prec_sum
        v_eff_p = (prec[0] ** 2 * _z(v_obs[0]) + prec[1] ** 2 * _z(v_obs[1])) / (prec_sum ** 2)
        acc = np.zeros((2, n))
        for ftr, fte in ((0, 1), (1, 0)):
            y = m[:, :, fte]
            s2d = v_obs[:, :, fte] + v_obs[:, :, ftr] + k2_disj
            s2j = v_obs[:, :, fte] + v_eff_p[None, :, ftr] + k2_joint[None, ...]
            dl = _nll(y - mp[None, :, ftr], s2j, nu) - _nll(y - m[:, :, ftr], s2d, nu)
            acc += np.where(mut[None, ..., None], dl, 0.0).sum((2, 3))
        # Repli mono-pli sur les tranches etroites (< 15 deg), et sur toutes les tranches si aucun bin 2-plis (V=1).
        # Quand mut est deja non vide, exige ca >= 2 de chaque cote pour eviter qu'un unique pixel rasant (ca=1) domine.
        mono_acc = np.zeros(n)
        mono_any = np.zeros_like(mut)
        sans_mut = ~mut.any(axis=1)  # [N]
        elig_mono = ctx.etroit[None, :] | sans_mut[:, None]
        min_ca_m = np.where(sans_mut[:, None], 1.0, 2.0)
        if elig_mono.any():
            for f in (0, 1):
                mf = (~mut) & elig_mono & (w[0, :, f] > 0) & (w[1, :, f] > 0) & (ca[0, :, f] >= min_ca_m) & (ca[1, :, f] >= min_ca_m)
                if mf.any():
                    s2m = v_obs[0, :, f] + v_obs[1, :, f] + k2_joint
                    zm = np.abs(m[0, :, f] - m[1, :, f]) / np.sqrt(s2m)
                    dm = 0.5 * _phi(np.maximum(zm - 1.0, 0.0), nu)
                    mono_acc += np.where(mf[..., None], dm, 0.0).sum((1, 2))
                    mono_any |= mf
            # Repli croise (pli 0 sur A et pli 1 sur B, ou inversement) a V=1 quand aucun meme pli n'existe
            for fa, fb in ((0, 1), (1, 0)):
                mc = (~mut) & (~mono_any) & elig_mono & (w[0, :, fa] > 0) & (w[1, :, fb] > 0) & (ca[0, :, fa] >= min_ca_m) & (ca[1, :, fb] >= min_ca_m)
                if mc.any():
                    s2c = v_obs[0, :, fa] + v_obs[1, :, fb] + k2_joint
                    zc_m = np.abs(m[0, :, fa] - m[1, :, fb]) / np.sqrt(s2c)
                    dm_c = 0.5 * _phi(np.maximum(zc_m - 1.0, 0.0), nu)
                    mono_acc += np.where(mc[..., None], dm_c, 0.0).sum((1, 2))
                    mono_any |= mc
        # Normalisation symetrique : 2 groupes * 6 cellules = 12 par tranche 2-plis, 3 par tranche mono-pli
        ncel = mut.sum(1) * 12.0 + mono_any.sum(1) * 3.0
        d_ang = np.where(ncel > 0, (acc.sum(0) + mono_acc) / np.sqrt(np.maximum(ncel, 1.0)), np.nan)
        ca_sum = ca.sum(2)
        vu_ang = mut | mono_any
        ev_ang = np.minimum((ca_sum[0] * vu_ang).sum(1), (ca_sum[1] * vu_ang).sum(1))

        if ctx.etroit.any():
            et_idx = np.flatnonzero(ctx.etroit)
            nta_b = a["nt"][:, :, et_idx]
            ntb_b = b["nt"][:, :, et_idx]
            ev_sat = np.minimum(nta_b.sum((1, 2)), ntb_b.sum((1, 2)))
            nsa_b = a["ns"][:, :, et_idx]
            nsb_b = b["ns"][:, :, et_idx]
            if nsa_b.any() or nsb_b.any():
                # Comparaison vectorisee par tranche etroite avec porte de censure physique :
                # deux surfaces toutes deux saturees (ou proches du plafond sur facettes plates s04) ne sont pas separees
                pbar_b = (nsa_b + nsb_b) / (nta_b + ntb_b)
                var_b = pbar_b * (1.0 - pbar_b) * (1.0 / nta_b + 1.0 / ntb_b) + PLANCHER_SATURE**2
                pa_f = np.where(nta_b > 0, nsa_b / np.maximum(nta_b, 1.0), 0.0)
                pb_f = np.where(ntb_b > 0, nsb_b / np.maximum(ntb_b, 1.0), 0.0)
                g_both = np.exp(-np.minimum(pa_f, pb_f) / 0.05)
                if ctx.seuil_sature_brut > 0.0:
                    wba = a["Wb"][:, :, et_idx]
                    wbb = b["Wb"][:, :, et_idx]
                    eb_a = np.where(wba > 0, (a["Sb"][:, :, et_idx] / np.maximum(wba, 1e-300)[..., None]).mean(axis=-1), 0.0)
                    eb_b = np.where(wbb > 0, (b["Sb"][:, :, et_idx] / np.maximum(wbb, 1e-300)[..., None]).mean(axis=-1), 0.0)
                    eb_low = np.where(pa_f >= pb_f, eb_b, eb_a)
                    g_ceil = np.clip(1.0 - np.maximum(eb_low, 0.0) / (0.30 * ctx.seuil_sature_brut), 0.0, 1.0)
                else:
                    g_ceil = 1.0
                zf_b = np.where((nta_b > 0) & (ntb_b > 0), (pa_f - pb_f) / np.sqrt(var_b) * (g_both * g_ceil), np.nan)
                zs_all = _croise(zf_b[:, 0, :], zf_b[:, 1, :])
                any_sat = np.isfinite(zs_all).any(axis=1)
                zs_max = np.where(any_sat, np.max(np.where(np.isfinite(zs_all), np.abs(zs_all), -1.0), axis=1), np.nan)
                d_sat = np.where(any_sat, _phi(np.maximum(zs_max - 1.0, 0.0), nu), np.nan)
            else:
                any_sat = ((nta_b > 0) & (ntb_b > 0)).any(axis=(1, 2))
                d_sat = np.where(any_sat, 0.0, np.nan)
        else:
            ev_sat = np.zeros(n)
            d_sat = np.full(n, np.nan)
        cwa, cwb = a["cw"], b["cw"]
        varc = ctx.s2_chi * (1.0 / cwa + 1.0 / cwb) + PLANCHER_CHI**2
        zc = np.where(((cwa > 0) & (cwb > 0))[..., None], (a["cs"] / cwa[..., None] - b["cs"] / cwb[..., None])
                      / np.sqrt(varc)[..., None], np.nan)
        zk = _croise(zc[:, 0, :], zc[:, 1, :])
        aucun = ~np.isfinite(zk).any(-1)
        zn = np.sqrt((_z(zk) ** 2).sum(-1))
        d_chi_brut = np.where(aucun, np.nan, _phi(np.maximum(zn - 1.0, 0.0), nu))
        pwa, pwb = a["pw"], b["pw"]
        pa_cond = np.where(pwa > 0, np.clip(a["ps"] / np.maximum(pwa, 1e-300), 0.0, 1.0), 0.0)
        pb_cond = np.where(pwb > 0, np.clip(b["ps"] / np.maximum(pwb, 1e-300), 0.0, 1.0), 0.0)
        # Q14 : la chromaticite speculaire ne distingue que lorsqu'au moins un cote est conducteur (jamais entre deux dielectriques)
        g_cond = np.clip(2.0 * np.maximum(pa_cond, pb_cond), 0.0, 1.0)
        d_chi = np.where(np.isfinite(d_chi_brut) & (g_cond > 0.0), g_cond * d_chi_brut, np.nan)
        dp = np.abs(pa_cond - pb_cond) * (1.0 - np.exp(-np.minimum(pwa, pwb) / w0))
        dp = np.where((pwa > 0) & (pwb > 0), dp, np.nan)
        d_metal = np.where(np.isfinite(d_chi) | np.isfinite(dp), cfg.poids_metal * (_z(d_chi) + _z(dp)), np.nan)

        if ctx.echelle_relief is not None and "rs" in a:
            rwa, rwb = a["rw"], b["rw"]
            ra = a["rs"] / rwa[:, None]
            rb = b["rs"] / rwb[:, None]
            na, nb_ = np.minimum(rwa, N_RELIEF_MAX), np.minimum(rwb, N_RELIEF_MAX)
            if ra.shape[1] >= 12:
                rmoy = 0.5 * (np.abs(ra) + np.abs(rb))
                # Plancher systematique non decroissant (raccourcissement au limbe, ombrage macro) + porte d'energie
                # sur les rapports directionnels/harmoniques [2, 5, 8, 9] qui mesurent 0/0 de bruit sur surface lisse.
                varr = (
                    ctx.echelle_relief[None, :] ** 2 * ((1.0 / na + 1.0 / nb_)[:, None] + FACTEUR_RELIEF_SYS**2)
                    + PLANCHER_RELIEF_ABS**2
                    + (PLANCHER_RELIEF_REL * rmoy) ** 2
                )
                porte = np.ones_like(ra)
                for di, ei in ((2, 0), (5, 3), (8, 6), (9, 0)):
                    es = np.maximum(0.5 * (ra[:, ei] + rb[:, ei]), 0.0)
                    porte[:, di] = es / (es + ENERGIE_PORTE_DIR)
                zr_d = porte * np.abs(ra - rb) / np.sqrt(varr)
                # 12 descripteurs correles sur 3 bandes : ~4 degres de liberte independants (DOF_RELIEF_MULTI)
                d_rel_raw = _phi(np.maximum(zr_d - 1.0, 0.0), nu).sum(axis=-1) / math.sqrt(DOF_RELIEF_MULTI)
            else:
                varr = ctx.echelle_relief[None, :] ** 2 * (1.0 / na + 1.0 / nb_)[:, None]
                varr = varr + (PLANCHER_REL * 0.5 * (np.abs(ra) + np.abs(rb))) ** 2
                zr_d = np.abs(ra - rb) / np.sqrt(varr)
                d_rel_raw = _phi(np.maximum(zr_d - 1.0, 0.0), nu).sum(axis=-1) / math.sqrt(max(ra.shape[1], 1))
            d_rel = np.where((rwa > 0) & (rwb > 0), cfg.poids_relief * d_rel_raw, np.nan)
            ev_rel = np.minimum(rwa, rwb)
        else:
            d_rel = np.full(n, np.nan)
            ev_rel = np.zeros(n)

        rupture = np.zeros(n, dtype=bool)
        if ctx.utilise_albedo:
            lwa, lwb = a["lw"], b["lw"]
            dlab = np.linalg.norm(a["ls"] / lwa[:, None] - b["ls"] / lwb[:, None], axis=-1)
            t = np.tanh(dlab / ECHELLE_LAB)
            q = (vu_ang.sum(1) / max(mut.shape[1], 1)) * (1.0 - np.exp(-ev_ang / w0))
            lab_ok = (lwa > 0) & (lwb > 0)
            d_alb = np.where(lab_ok, cfg.poids_albedo * t * (1.0 - q), np.nan)
            rupture = lab_ok & (_z(t) >= 0.5)
        else:
            d_alb = np.full(n, np.nan)

        ang_p = np.maximum(d_ang, 0.0)
        sat_p = cfg.poids_sature * d_sat
        parts_phys = np.stack([ang_p, sat_p, d_metal, d_rel], 1)
        dispo = np.isfinite(parts_phys).any(1)
        parts = np.stack([ang_p, sat_p, d_metal, d_rel, d_alb], 1)
        total = np.where(dispo, _z(parts).sum(1), np.nan)
        cle = total - _z(ang_p) + _z(d_ang)
        lisse = _z(ang_p) + _z(d_rel)
        fort = (_z(sat_p) >= 0.5 * cfg.tau_loc) | (_z(d_metal) >= 0.5 * cfg.tau_loc) | rupture
        evidence = _z(ev_ang) + _z(ev_sat) + _z(ev_rel)
    return {
        "total": total,
        "cle": cle,
        "ang": d_ang,
        "sat": sat_p,
        "metal": d_metal,
        "relief": d_rel,
        "albedo": d_alb,
        "lisse": lisse,
        "fort": fort,
        "evidence": evidence,
    }


def _est_derive(lisse_front: float, cont: float, facteur: float) -> bool:
    """Le saut a la frontiere, en amplitude (racine de la divergence), reste dans le gradient local voisin."""
    if not cont > 0:
        return False
    return math.sqrt(max(lisse_front, 0.0)) <= facteur * cont


def _gradient_prolonge(a1: float, a2: float) -> float:
    """Saut attendu a la frontiere d'apres les deux bandes suivantes (a1 la plus proche), prolonge lineairement.

    Le gradient doit etre soutenu sur les deux bandes : sinon (bord flou d'une seule region, marche isolee) il vaut 0.
    """
    if not a2 >= SOUTIEN_DERIVE * a1:
        return 0.0
    return max(a1, 2.0 * a1 - a2)


def _adjacence(r: int, aretes: np.ndarray) -> tuple[csr_matrix, list[list[tuple[int, int]]]]:
    e = aretes.shape[0]
    if e:
        lig = np.concatenate([aretes[:, 0], aretes[:, 1]])
        col = np.concatenate([aretes[:, 1], aretes[:, 0]])
        mat = csr_matrix((np.ones(2 * e), (lig, col)), shape=(r, r))
    else:
        mat = csr_matrix((r, r))
    inc: list[list[tuple[int, int]]] = [[] for _ in range(r)]
    for k, (u, v) in enumerate(aretes):
        inc[int(u)].append((int(v), k))
        inc[int(v)].append((int(u), k))
    return mat, inc


def _classer_aretes(
    d0: dict, aretes: np.ndarray, centres: np.ndarray, inc: list, ctx: _Contexte
) -> tuple[np.ndarray, np.ndarray]:
    """Classe chaque arete : derive continue (veines s06b) ou veto (marche franche entre deux plateaux)."""
    cfg = ctx.cfg
    e = aretes.shape[0]
    derive = np.zeros(e, dtype=bool)
    if e == 0:
        return derive, np.zeros(0, dtype=bool)
    tot = d0["total"]
    haut = np.isfinite(tot) & (tot >= cfg.tau_loc)
    amp = np.sqrt(np.maximum(d0["lisse"], 0.0))

    def continuation(s: int, prec: int, direction: np.ndarray) -> float:
        e1, suivants = [], []
        for x, k in inc[s]:
            if x == prec:
                continue
            vec = centres[x] - centres[s]
            nv = np.linalg.norm(vec)
            if nv > 0 and vec @ direction >= COS_CONTINUATION * nv:
                e1.append(k)
                suivants.append(x)
        e2 = []
        for x in suivants:
            for y, k in inc[x]:
                if y == s:
                    continue
                vec = centres[y] - centres[x]
                nv = np.linalg.norm(vec)
                if nv > 0 and vec @ direction >= COS_CONTINUATION * nv:
                    e2.append(k)
        if not e1 or not e2:
            return 0.0
        return _gradient_prolonge(float(np.median(amp[e1])), float(np.median(amp[e2])))

    for k in np.where(haut & ~d0["fort"])[0]:
        u, v = int(aretes[k, 0]), int(aretes[k, 1])
        dirv = centres[v] - centres[u]
        nd = np.linalg.norm(dirv)
        if nd <= 0:
            continue
        dirv = dirv / nd
        cont = max(continuation(v, u, dirv), continuation(u, v, -dirv))
        derive[k] = _est_derive(d0["lisse"][k], cont, cfg.facteur_derive_locale)
    veto = haut & ~derive & (d0["evidence"] >= cfg.min_poids_veto)
    return derive, veto


class _Rag1:
    """Fusion locale gloutonne par file de priorite, sur les bandes de part et d'autre des frontieres.

    Contacts en coin : quand la frontiere ne touche qu'une petite part du plus petit noeud, la fusion reste decidee
    par la frontiere, mais elle passe apres les autres si les deux noeuds entiers divergent. Un contact bruite d'une
    seule arete attend ainsi que la bande voisine soit formee, et ne l'entraine plus dans son voisin. Les rampes
    continues, qui se touchent sur toute leur longueur, ne sont pas retardees.
    """

    def __init__(self, st, ctx, aretes, longueurs, veto, mat, centres):
        self.st, self.ctx, self.cfg = st, ctx, ctx.cfg
        self.aretes, self.longueurs, self.veto = aretes, longueurs, veto
        self.indptr, self.indices, self.centres = mat.indptr, mat.indices, centres
        r = st["px"].shape[0]
        self.racine = np.arange(r)
        self.membres: dict[int, list[int]] = {i: [i] for i in range(r)}
        self.vpaire: dict[tuple[int, int], int] = {}
        self.voisins: list[dict[int, list[int]]] = [dict() for _ in range(r)]
        for k, (u, v) in enumerate(aretes):
            lst = self.voisins[u].get(v)
            if lst is None:
                lst = []
                self.voisins[u][v] = lst
                self.voisins[v][u] = lst
            lst.append(k)
        self.noeuds = {k: v.copy() for k, v in st.items()}
        self.tas: list = []
        self.compteur = itertools.count()
        self.n_fusions = 0
        self.n_derives = 0

    def pousser(self, cle: float, u: int, v: int, derive: bool = False) -> None:
        ver = self.vpaire.get((min(u, v), max(u, v)), 0)
        heapq.heappush(self.tas, (float(cle), next(self.compteur), u, v, ver, derive))

    def bandes(self, f: np.ndarray, f_autre: np.ndarray, autre: int) -> tuple[np.ndarray, np.ndarray]:
        """Bandes G puis H en s'eloignant de la frontiere, sans entrer dans le noeud d'en face."""
        cu = self.centres[f].mean(0)
        direction = cu - self.centres[f_autre].mean(0)
        orienter = np.linalg.norm(direction) > 0.5 * self.ctx.pas

        def garder(ens: np.ndarray, exclus: np.ndarray, ref: np.ndarray) -> np.ndarray:
            ens = ens[(self.racine[ens] != autre) & ~np.isin(ens, exclus, assume_unique=True)]
            if orienter and ens.size:
                ens = ens[(self.centres[ens] - ref) @ direction > 0]
            return ens

        g = garder(_voisins_de(self.indptr, self.indices, f), f, cu)
        if g.size == 0:
            return g, g
        h = garder(_voisins_de(self.indptr, self.indices, g), np.concatenate([f, g]), self.centres[g].mean(0))
        return g, h

    def continuations(self, paires: list[tuple[np.ndarray, np.ndarray, float, float, int, int]]) -> list[float]:
        demandes_a, demandes_b, ou = [], [], []
        for i, (fu, fx, _, _, u, x) in enumerate(paires):
            for f, fa, autre in ((fu, fx, x), (fx, fu, u)):
                g, h = self.bandes(f, fa, autre)
                if g.size and h.size:
                    demandes_a += [f, g]
                    demandes_b += [g, h]
                    ou.append(i)
        conts = [0.0] * len(paires)
        if not ou:
            return conts
        dv = _divergence(_somme_groupes(self.st, demandes_a), _somme_groupes(self.st, demandes_b), self.ctx)
        amp = np.sqrt(np.maximum(dv["lisse"], 0.0))
        for j, i in enumerate(ou):
            conts[i] = max(conts[i], _gradient_prolonge(float(amp[2 * j]), float(amp[2 * j + 1])))
        return conts

    def evaluer(self, u: int, xs: list[int]) -> None:
        """Recalcule en un seul lot les divergences de frontiere entre le noeud u et les voisins xs."""
        xs = [x for x in xs if x in self.voisins[u]]
        if not xs:
            return
        for x in xs:
            cle_p = (min(u, x), max(u, x))
            self.vpaire[cle_p] = self.vpaire.get(cle_p, 0) + 1
        listes = [self.voisins[u][x] for x in xs]
        tailles = np.fromiter((len(lst) for lst in listes), dtype=np.int64, count=len(xs))
        el = np.fromiter(itertools.chain.from_iterable(listes), dtype=np.int64, count=int(tailles.sum()))
        grp = np.repeat(np.arange(len(xs)), tailles)
        bouts = self.aretes[el]
        dans_u = self.racine[bouts[:, 0]] == u
        cote_u = np.where(dans_u, bouts[:, 0], bouts[:, 1])
        cote_x = np.where(dans_u, bouts[:, 1], bouts[:, 0])
        r = self.racine.size
        iu, du, _ = _segments(grp, cote_u, r)
        ix, dx, _ = _segments(grp, cote_x, r)
        lg = self.longueurs[el]
        l_tot = np.bincount(grp, weights=lg, minlength=len(xs))
        l_veto = np.bincount(grp, weights=lg * self.veto[el], minlength=len(xs))
        n_veto = np.bincount(grp, weights=self.veto[el].astype(np.float64), minlength=len(xs))
        fracs = np.where(l_tot > 0, l_veto / np.where(l_tot > 0, l_tot, 1.0), n_veto / tailles)
        tau = self.cfg.tau_loc
        tau_g = self.cfg.tau_glob
        n_front_u = np.diff(np.r_[du, iu.size])
        n_front_x = np.diff(np.r_[dx, ix.size])
        taille_u = len(self.membres[u])
        xs_arr = np.asarray(xs, dtype=np.int64)
        taille_x = np.array([len(self.membres[x]) for x in xs])
        petit_u = taille_u <= taille_x
        taille_p = np.where(petit_u, taille_u, taille_x)
        front_p = np.where(petit_u, n_front_u, n_front_x)
        fa = _somme_segments(self.st, iu, du)
        fb = _somme_segments(self.st, ix, dx)
        # Garde anti-fuite RAG-1 : si la bande frontiere manque une tranche etroite que les deux noeuds observent,
        # ou si les noeuds divergent en saturation, on verifie aussi la divergence des noeuds entiers.
        et = self.ctx.etroit
        multi = (taille_u >= 2) | (taille_x >= 2)
        if et.any() and multi.any():
            cov_front = (fa["nt"][:, :, et].sum(1) > 0) & (fb["nt"][:, :, et].sum(1) > 0)
            nt_u_et = self.noeuds["nt"][u][:, et].sum(0) > 0
            nt_x_et = self.noeuds["nt"][xs_arr][:, :, et].sum(1) > 0
            cov_node = nt_u_et[None, :] & nt_x_et
            manque_spec = multi & (cov_node & ~cov_front).any(axis=1)
            sans_etroit_front = multi & (~cov_front.any(axis=1)) & cov_node.any(axis=1)
            nt_u_sum = float(self.noeuds["nt"][u][:, et].sum())
            nt_x_sum = self.noeuds["nt"][xs_arr][:, :, et].sum((1, 2))
            taux_u = float(self.noeuds["ns"][u][:, et].sum()) / max(nt_u_sum, 1.0)
            taux_x = self.noeuds["ns"][xs_arr][:, :, et].sum((1, 2)) / np.maximum(nt_x_sum, 1.0)
            contraste_sat = (taille_p >= TAILLE_MIN_COIN) & (
                ((taux_u >= 0.08) & (taux_x < 0.005)) | ((taux_x >= 0.08) & (taux_u < 0.005))
            )
        else:
            manque_spec = np.zeros(len(xs), dtype=bool)
            sans_etroit_front = np.zeros(len(xs), dtype=bool)
            contraste_sat = np.zeros(len(xs), dtype=bool)
        coin = (taille_p >= TAILLE_MIN_COIN) & (front_p < FRACTION_COIN * taille_p)
        sel = np.flatnonzero(coin | manque_spec | contraste_sat)
        if sel.size:
            na = _prendre(self.noeuds, np.full(sel.size, u))
            nb = _prendre(self.noeuds, xs_arr[sel])
            fa = {k: np.concatenate([v, na[k]]) for k, v in fa.items()}
            fb = {k: np.concatenate([v, nb[k]]) for k, v in fb.items()}
        dv = _divergence(fa, fb, self.ctx)
        entier_cle = np.full(len(xs), -np.inf)
        entier_tot = np.full(len(xs), np.nan)
        entier_fort = np.zeros(len(xs), dtype=bool)
        if sel.size:
            entier_cle[sel] = dv["cle"][len(xs):]
            entier_tot[sel] = dv["total"][len(xs):]
            entier_fort[sel] = dv["fort"][len(xs):]
        coeur_m = self.ctx.tres_etroit if self.ctx.tres_etroit.any() else et
        coeur_u = bool(self.noeuds["nt"][u][:, coeur_m].sum() > 0) if coeur_m.any() else True
        coeur_x = (self.noeuds["nt"][xs_arr][:, :, coeur_m].sum((1, 2)) > 0) if coeur_m.any() else np.ones(len(xs), bool)
        candidats = []
        for i, x in enumerate(xs):
            t = dv["total"][i]
            if not np.isfinite(t) or fracs[i] >= self.cfg.seuil_veto_fraction:
                continue
            et_i = entier_tot[i]
            if np.isfinite(et_i):
                # Bloque les ponts aveugles sans bloquer une derive continue observee (s06b)
                if sans_etroit_front[i] and et_i >= tau:
                    continue
                if manque_spec[i] and entier_fort[i] and et_i >= tau_g:
                    continue
                if contraste_sat[i] and entier_fort[i] and et_i >= tau_g:
                    continue
            if t < tau:
                cle_i = dv["cle"][i]
                prio = max(cle_i, entier_cle[i]) if np.isfinite(entier_cle[i]) else cle_i
                if not (coeur_u and bool(coeur_x[i])):
                    prio += 0.5 * tau
                self.pousser(prio, u, x)
            elif not dv["fort"][i]:
                fin_u = du[i + 1] if i + 1 < du.size else iu.size
                fin_x = dx[i + 1] if i + 1 < dx.size else ix.size
                candidats.append((iu[du[i]:fin_u], ix[dx[i]:fin_x], float(dv["lisse"][i]), float(t), u, x))
        if candidats:
            conts = self.continuations(candidats)
            for (_, _, lisse, t, a, b), cont in zip(candidats, conts, strict=True):
                if _est_derive(lisse, cont, self.cfg.facteur_derive_locale):
                    self.pousser(tau + t, a, b, derive=True)

    def fusionner(self, u: int, v: int) -> tuple[int, list[int]]:
        if len(self.membres[u]) < len(self.membres[v]):
            u, v = v, u
        for val in self.noeuds.values():
            val[u] += val[v]
        touches = [x for x in self.voisins[v] if x != u]
        mv = self.membres.pop(v)
        self.racine[np.asarray(mv)] = u
        self.membres[u].extend(mv)
        self.voisins[u].pop(v, None)
        self.voisins[v].pop(u, None)
        for x, el in self.voisins[v].items():
            self.voisins[x].pop(v, None)
            cur = self.voisins[u].get(x)
            if cur is None:
                self.voisins[u][x] = el
                self.voisins[x][u] = el
            else:
                cur.extend(el)
        self.voisins[v] = {}
        self.n_fusions += 1
        return u, touches

    def lancer(self, d0: dict, derive0: np.ndarray) -> None:
        tau = self.cfg.tau_loc
        coeur_m = self.ctx.tres_etroit if self.ctx.tres_etroit.any() else self.ctx.etroit
        coeur = (self.noeuds["nt"][:, :, coeur_m].sum((1, 2)) > 0) if coeur_m.any() else np.ones(self.racine.size, bool)
        for k, (u, v) in enumerate(self.aretes):
            t = d0["total"][k]
            if not np.isfinite(t) or self.veto[k]:
                continue
            if t < tau:
                prio = float(d0["cle"][k]) + (0.0 if (coeur[u] and coeur[v]) else 0.5 * tau)
                self.pousser(prio, int(u), int(v))
            elif derive0[k]:
                self.pousser(tau + t, int(u), int(v), derive=True)
        while self.tas:
            _, _, u, v, ver, derive = heapq.heappop(self.tas)
            if self.racine[u] != u or self.racine[v] != v or v not in self.voisins[u]:
                continue
            if self.vpaire.get((min(u, v), max(u, v)), 0) != ver:
                continue
            if derive:
                self.n_derives += 1
            w, touches = self.fusionner(u, v)
            self.evaluer(w, touches)


class _Composantes:
    """Composantes apres RAG-1, avec statistiques agregees et frontieres (longueur, longueur en veto)."""

    def __init__(self, st: dict, labels: np.ndarray, k: int, aretes: np.ndarray, longueurs: np.ndarray,
                 veto: np.ndarray):
        self.stats = _somme_par_label(st, labels, k)
        self.membres = [list(np.where(labels == i)[0]) for i in range(k)]
        self.actif = np.ones(k, dtype=bool)
        self.version = np.zeros(k, dtype=np.int64)
        self.adj: list[dict[int, list[float]]] = [dict() for _ in range(k)]
        self.aretes_paire: dict[tuple[int, int], list[int]] = {}
        if aretes.shape[0]:
            lu, lv = labels[aretes[:, 0]], labels[aretes[:, 1]]
            for e in np.where(lu != lv)[0]:
                p, q = int(min(lu[e], lv[e])), int(max(lu[e], lv[e]))
                lst = self.adj[p].get(q)
                if lst is None:
                    lst = [0.0, 0.0]
                    self.adj[p][q] = lst
                    self.adj[q][p] = lst
                lst[0] += float(longueurs[e])
                lst[1] += float(longueurs[e]) * float(veto[e])
                self.aretes_paire.setdefault((p, q), []).append(int(e))

    def fraction_veto(self, i: int, j: int) -> float:
        lst = self.adj[i].get(j)
        if lst is None:
            return 0.0
        return lst[1] / lst[0] if lst[0] > 0 else (1.0 if lst[1] > 0 else 0.0)

    def fusionner(self, i: int, j: int) -> None:
        for cle in self.stats:
            self.stats[cle][i] += self.stats[cle][j]
        self.membres[i].extend(self.membres[j])
        self.membres[j] = []
        self.actif[j] = False
        self.adj[i].pop(j, None)
        self.adj[j].pop(i, None)
        for x, lst in self.adj[j].items():
            self.adj[x].pop(j, None)
            cur = self.adj[i].get(x)
            if cur is None:
                self.adj[i][x] = lst
                self.adj[x][i] = lst
            else:
                cur[0] += lst[0]
                cur[1] += lst[1]
        self.adj[j] = {}
        self.version[i] += 1
        self.version[j] += 1

    def labels(self, r: int) -> np.ndarray:
        out = np.full(r, -1, dtype=np.int64)
        for i in np.where(self.actif)[0]:
            out[np.asarray(self.membres[i], dtype=np.int64)] = i
        return out


def _marquer_frontieres_fortes(comp: _Composantes, st: dict, aretes: np.ndarray, labels: np.ndarray,
                               ctx: _Contexte) -> int:
    """Une frontiere entre composantes dont les bandes divergent au-dela de tau_glob passe entierement en veto."""
    paires = list(comp.aretes_paire.keys())
    if not paires:
        return 0
    fa, fb = [], []
    for p, q in paires:
        bouts = aretes[np.asarray(comp.aretes_paire[(p, q)])]
        dans_p = labels[bouts[:, 0]] == p
        fa.append(np.unique(np.where(dans_p, bouts[:, 0], bouts[:, 1])))
        fb.append(np.unique(np.where(dans_p, bouts[:, 1], bouts[:, 0])))
    dv = _divergence(_somme_groupes(st, fa), _somme_groupes(st, fb), ctx)
    n = 0
    for i, (p, q) in enumerate(paires):
        t = dv["total"][i]
        if np.isfinite(t) and t >= ctx.cfg.tau_glob and dv["evidence"][i] >= ctx.cfg.min_poids_veto:
            lst = comp.adj[p][q]
            lst[1] = lst[0] if lst[0] > 0 else 1.0
            n += 1
    return n


def _lab_moyen(comp: _Composantes, i: int) -> np.ndarray | None:
    if "lw" not in comp.stats or comp.stats["lw"][i] <= 0:
        return None
    return comp.stats["ls"][i] / comp.stats["lw"][i]


def _absorber_aveugles(comp: _Composantes, ctx: _Contexte) -> int:
    """Rattache les composantes aveugles ou minuscules sans veto fort au voisin le plus compatible (O(K log K))."""
    cfg = ctx.cfg
    k = comp.actif.size
    n_actifs = int(comp.actif.sum())
    if n_actifs <= 1:
        return 0

    def est_fort(c: int) -> bool:
        vois = [x for x in comp.adj[c] if comp.actif[x]]
        return bool(vois) and all(comp.fraction_veto(c, x) >= cfg.seuil_veto_fraction for x in vois)

    def est_aveugle_fn(c: int) -> bool:
        if not comp.actif[c]:
            return False
        if comp.stats["nobs"][c] < cfg.min_obs_region:
            return True
        if (comp.stats["px"][c] < cfg.min_pixels_composante) and not est_fort(c):
            return True
        # Un ilot de silhouette purement rasant (< 0.8 % de l'aire sur maillage dense, non sature, non conducteur,
        # < 0.5 % d'observations dans le coeur speculaire < 8 deg) ne porte aucune signature speculaire propre :
        # typiquement un lambeau de bord coupe par cos_discontinuite ou attache par quelques aretes d'ombre rasant.
        if comp.stats["px"][c] < 0.005 * total_px and not comp.adj[c]:
            if comp.stats["nt"][c, :, ctx.etroit].sum() < cfg.min_obs_region:
                return True
        if total_px >= 5000.0 and ctx.tres_etroit.any() and comp.stats["px"][c] < 0.008 * total_px:
            nt_tot_c = float(comp.stats["nt"][c].sum())
            if nt_tot_c >= 100.0:
                nt_coeur_c = float(comp.stats["nt"][c, :, ctx.tres_etroit].sum())
                ns_etr_c = float(comp.stats["ns"][c, :, ctx.etroit].sum()) if ctx.etroit.any() else 0.0
                p_cond_c = float(comp.stats["ps"][c] / max(comp.stats["pw"][c], 1e-300)) if comp.stats["pw"][c] > 0 else 0.0
                if ns_etr_c <= 0.0 and p_cond_c < 0.5 and (nt_coeur_c / nt_tot_c) < 0.005:
                    return True
        return False

    total_px = float(comp.stats["px"][comp.actif].sum())
    aveugle = np.array([est_aveugle_fn(c) for c in range(k)], dtype=bool)
    tas: list[tuple[float, int, int]] = []
    for c in np.flatnonzero(aveugle):
        heapq.heappush(tas, (float(comp.stats["px"][c]), int(c), int(comp.version[c])))

    n = 0
    while tas and n_actifs > 1:
        _, c, ver = heapq.heappop(tas)
        if not comp.actif[c] or comp.version[c] != ver or not aveugle[c]:
            continue
        voisins = [x for x in comp.adj[c] if comp.actif[x]]
        sans_veto = [x for x in voisins if comp.fraction_veto(c, x) < cfg.seuil_veto_fraction]
        pool_v = sans_veto or voisins
        preferes = [x for x in pool_v if not aveugle[x]] or pool_v
        lab_c = _lab_moyen(comp, c) if ctx.utilise_albedo else None
        if preferes:
            scores = []
            for x in preferes:
                sc = comp.adj[c][x][0]
                lab_x = _lab_moyen(comp, x) if lab_c is not None else None
                if lab_x is not None:
                    sc *= math.exp(-float(np.linalg.norm(lab_c - lab_x)) / ECHELLE_LAB)
                scores.append((sc, -x))
            cible = preferes[max(range(len(preferes)), key=scores.__getitem__)]
        else:
            act = np.flatnonzero(comp.actif)
            autres = [int(x) for x in act if x != c]
            non_av = [x for x in autres if not aveugle[x]]
            autres = non_av or autres
            cible = None
            if comp.stats["nobs"][c] > 0:
                meilleur_d = float("inf")
                meilleur_x = None
                for b0 in range(0, len(autres), BATCH_RAG2):
                    lot = np.asarray(autres[b0 : b0 + BATCH_RAG2], dtype=np.int64)
                    dv = _divergence(_prendre(comp.stats, np.full(lot.size, c)), _prendre(comp.stats, lot), ctx)["total"]
                    if np.isfinite(dv).any():
                        idx_min = int(np.nanargmin(dv))
                        if float(dv[idx_min]) < meilleur_d:
                            meilleur_d = float(dv[idx_min])
                            meilleur_x = int(lot[idx_min])
                cible = meilleur_x
            if cible is None and lab_c is not None:
                labs = [_lab_moyen(comp, x) for x in autres]
                dist = [np.inf if lx is None else float(np.linalg.norm(lab_c - lx)) for lx in labs]
                if np.isfinite(dist).any():
                    cible = autres[int(np.argmin(dist))]
            if cible is None:
                cible = max(autres, key=lambda x: (comp.stats["px"][x], -x))
        comp.fusionner(int(cible), c)
        aveugle[c] = False
        n_actifs -= 1
        n += 1
        # Mise a jour locale de cible et de ses voisins directs
        touches = [int(cible)] + [x for x in comp.adj[int(cible)] if comp.actif[x]]
        for u in touches:
            nouv = est_aveugle_fn(u)
            aveugle[u] = nouv
            if nouv:
                heapq.heappush(tas, (float(comp.stats["px"][u]), u, int(comp.version[u])))

    # Passe finale : absorber toute composante physiquement incomparable (divergence NaN avec toutes les autres, ex. V=1)
    if n_actifs > 1:
        act_fin = np.flatnonzero(comp.actif)
        ordre_px = sorted(act_fin.tolist(), key=lambda c_i: (float(comp.stats["px"][c_i]), c_i))
        for c_i in ordre_px:
            if n_actifs <= 1 or not comp.actif[c_i] or est_fort(c_i):
                continue
            autres_a = np.array([int(x) for x in np.flatnonzero(comp.actif) if int(x) != c_i], dtype=np.int64)
            if autres_a.size == 0:
                continue
            has_finite = False
            for b0 in range(0, autres_a.size, BATCH_RAG2):
                lot = autres_a[b0 : b0 + BATCH_RAG2]
                dv_t = _divergence(_prendre(comp.stats, np.full(lot.size, c_i)), _prendre(comp.stats, lot), ctx)["total"]
                if np.isfinite(dv_t).any():
                    has_finite = True
                    break
            if has_finite:
                continue
            voisins = [x for x in comp.adj[c_i] if comp.actif[x]]
            sans_veto = [x for x in voisins if comp.fraction_veto(c_i, x) < cfg.seuil_veto_fraction]
            pool_v = sans_veto or voisins
            lab_c = _lab_moyen(comp, c_i) if ctx.utilise_albedo else None
            if pool_v:
                scores = []
                for x in pool_v:
                    sc = comp.adj[c_i][x][0]
                    lab_x = _lab_moyen(comp, x) if lab_c is not None else None
                    if lab_x is not None:
                        sc *= math.exp(-float(np.linalg.norm(lab_c - lab_x)) / ECHELLE_LAB)
                    scores.append((sc, -x))
                cible = pool_v[max(range(len(pool_v)), key=scores.__getitem__)]
            elif lab_c is not None:
                labs = [_lab_moyen(comp, int(x)) for x in autres_a]
                dist = [np.inf if lx is None else float(np.linalg.norm(lab_c - lx)) for lx in labs]
                cible = int(autres_a[int(np.argmin(dist))]) if np.isfinite(dist).any() else int(
                    max(autres_a.tolist(), key=lambda x: (comp.stats["px"][x], -x))
                )
            else:
                cible = int(max(autres_a.tolist(), key=lambda x: (comp.stats["px"][x], -x)))
            comp.fusionner(int(cible), c_i)
            n_actifs -= 1
            n += 1
    return n


def _rag2(comp: _Composantes, ctx: _Contexte) -> int:
    """Fusion non locale gloutonne des composantes, voisines ou non, sous tau_glob, hors frontieres en veto."""
    cfg = ctx.cfg
    tas: list = []
    compteur = itertools.count()

    def pousser(i: int, autres: np.ndarray) -> None:
        if autres.size == 0:
            return
        for b0 in range(0, autres.size, BATCH_RAG2):
            lot = autres[b0 : b0 + BATCH_RAG2]
            ia = np.full(lot.size, i, dtype=np.int64)
            dv = _divergence(_prendre(comp.stats, ia), _prendre(comp.stats, lot), ctx)
            for k_idx, j in enumerate(lot.tolist()):
                t = dv["total"][k_idx]
                if not np.isfinite(t) or t >= cfg.tau_glob:
                    continue
                if j in comp.adj[i] and comp.fraction_veto(i, j) >= cfg.seuil_veto_fraction:
                    continue
                a, b = (i, j) if i < j else (j, i)
                heapq.heappush(
                    tas,
                    (float(dv["cle"][k_idx]), next(compteur), a, b, int(comp.version[a]), int(comp.version[b])),
                )

    act = np.where(comp.actif)[0]
    for idx_a in range(act.size - 1):
        pousser(int(act[idx_a]), act[idx_a + 1 :])
    n = 0
    while tas:
        _, _, i, j, vi, vj = heapq.heappop(tas)
        if not (comp.actif[i] and comp.actif[j]) or comp.version[i] != vi or comp.version[j] != vj:
            continue
        if len(comp.membres[i]) < len(comp.membres[j]):
            i, j = j, i
        comp.fusionner(i, j)
        n += 1
        autres = np.where(comp.actif)[0]
        pousser(i, autres[autres != i])
    return n


def _renumeroter(labels: np.ndarray, px: np.ndarray) -> tuple[np.ndarray, int]:
    """Classes numerotees de 0 a K-1 par aire decroissante."""
    presentes, inv = np.unique(labels, return_inverse=True)
    aires = np.bincount(inv, weights=px, minlength=presentes.size)
    ordre = np.lexsort((presentes, -aires))
    renum = np.empty(presentes.size, dtype=np.int64)
    renum[ordre] = np.arange(presentes.size)
    return renum[inv].astype(np.int32), int(presentes.size)


def _stats_melange_convexe(st_cls: dict, a: int, b: int, thetas: np.ndarray) -> dict:
    """Statistiques synthetiques d'un melange convexe theta*A + (1-theta)*B (pondere par survie hors saturation)."""
    t = thetas.astype(np.float64)
    u = 1.0 - t

    nta, ntb = st_cls["nt"][a], st_cls["nt"][b]
    with np.errstate(invalid="ignore", divide="ignore"):
        pa = np.where(nta > 0, st_cls["ns"][a] / np.maximum(nta, 1e-300), 0.0)
        pb = np.where(ntb > 0, st_cls["ns"][b] / np.maximum(ntb, 1e-300), 0.0)
    qa = np.clip(1.0 - pa, 0.0, 1.0)
    qb = np.clip(1.0 - pb, 0.0, 1.0)
    nt_eff = np.where((nta > 0) & (ntb > 0), np.minimum(nta, ntb), 0.0)
    ns_m = (t[:, None, None] * pa[None] + u[:, None, None] * pb[None]) * nt_eff[None]
    nt_m = np.broadcast_to(nt_eff[None], ns_m.shape).copy()

    def mix_moy(num_k: str, w_k: str) -> tuple[np.ndarray, np.ndarray]:
        wa, wb = st_cls[w_k][a], st_cls[w_k][b]
        with np.errstate(invalid="ignore", divide="ignore"):
            ma = np.where(wa[..., None] > 0, st_cls[num_k][a] / np.maximum(wa, 1e-300)[..., None], 0.0)
            mb = np.where(wb[..., None] > 0, st_cls[num_k][b] / np.maximum(wb, 1e-300)[..., None], 0.0)
        fa = t[:, None, None] * np.where(wa > 0, qa, 0.0)[None]
        fb = u[:, None, None] * np.where(wb > 0, qb, 0.0)[None]
        denom = fa + fb
        ok = denom > 1e-9
        ta = np.where(ok, fa / np.maximum(denom, 1e-300), 0.0)
        ua = np.where(ok, fb / np.maximum(denom, 1e-300), 0.0)
        var_m = np.where(wa[None] > 0, ta**2 / np.maximum(wa[None], 1e-300), 0.0) + np.where(
            wb[None] > 0, ua**2 / np.maximum(wb[None], 1e-300), 0.0
        )
        w_eff = np.where(ok & (var_m > 0), 1.0 / np.maximum(var_m, 1e-300), 0.0)
        m_mix = np.where(ok[..., None], ta[..., None] * ma[None] + ua[..., None] * mb[None], 0.0)
        return m_mix * w_eff[..., None], w_eff

    S_m, W_m = mix_moy("S", "W")
    Sb_m, Wb_m = mix_moy("Sb", "Wb")
    ca_m = np.broadcast_to(np.maximum(st_cls["ca"][a], st_cls["ca"][b])[None], W_m.shape).copy()

    # Chromaticite speculaire : melange lineaire pondere par survie (un cote 100% sature laisse l'autre dominer)
    cwa, cwb = st_cls["cw"][a], st_cls["cw"][b]
    with np.errstate(invalid="ignore", divide="ignore"):
        ca_v = np.where(cwa[:, None] > 0, st_cls["cs"][a] / np.maximum(cwa, 1e-300)[:, None], 0.0)
        cb_v = np.where(cwb[:, None] > 0, st_cls["cs"][b] / np.maximum(cwb, 1e-300)[:, None], 0.0)
    ra_lin = np.exp(np.clip(ca_v, -3.0, 3.0))
    rb_lin = np.exp(np.clip(cb_v, -3.0, 3.0))
    fa_c = t[:, None] * (cwa > 0).astype(np.float64)[None]
    fb_c = u[:, None] * (cwb > 0).astype(np.float64)[None]
    den_c = fa_c + fb_c
    ok_c = den_c > 1e-9
    ta_c = np.where(ok_c, fa_c / np.maximum(den_c, 1e-300), 0.0)
    ua_c = np.where(ok_c, fb_c / np.maximum(den_c, 1e-300), 0.0)
    chi_mix = np.log(np.maximum(ta_c[:, :, None] * ra_lin[None] + ua_c[:, :, None] * rb_lin[None], 1e-6))
    var_c = np.where(cwa[None] > 0, ta_c**2 / np.maximum(cwa[None], 1e-300), 0.0) + np.where(
        cwb[None] > 0, ua_c**2 / np.maximum(cwb[None], 1e-300), 0.0
    )
    cw_eff = np.where(ok_c & (var_c > 0), 1.0 / np.maximum(var_c, 1e-300), 0.0)
    cs_m = np.where(ok_c[:, :, None], chi_mix, 0.0) * cw_eff[:, :, None]

    pwa, pwb = float(st_cls["pw"][a]), float(st_cls["pw"][b])
    if pwa > 0 and pwb > 0:
        pmix = t * (float(st_cls["ps"][a]) / pwa) + u * (float(st_cls["ps"][b]) / pwb)
        pw_m = np.full(t.size, min(pwa, pwb))
        ps_m = pmix * pw_m
    else:
        pw_m = np.zeros(t.size)
        ps_m = np.zeros(t.size)

    out = {
        "S": S_m,
        "W": W_m,
        "Sb": Sb_m,
        "Wb": Wb_m,
        "ca": ca_m,
        "ns": ns_m,
        "nt": nt_m,
        "cs": cs_m,
        "cw": cw_eff,
        "ps": ps_m,
        "pw": pw_m,
        "nobs": nt_m.sum((1, 2)),
        "px": t * float(st_cls["px"][a]) + u * float(st_cls["px"][b]),
        "nreg": np.ones(t.size),
    }
    if "lw" in st_cls:
        lwa, lwb = float(st_cls["lw"][a]), float(st_cls["lw"][b])
        if lwa > 0 and lwb > 0:
            lmix = t[:, None] * (st_cls["ls"][a] / lwa)[None] + u[:, None] * (st_cls["ls"][b] / lwb)[None]
            lw_m = np.full(t.size, min(lwa, lwb))
            out["ls"] = lmix * lw_m[:, None]
            out["lw"] = lw_m
        else:
            out["ls"] = np.zeros((t.size, 3))
            out["lw"] = np.zeros(t.size)
    if "rw" in st_cls:
        rwa, rwb = float(st_cls["rw"][a]), float(st_cls["rw"][b])
        if rwa > 0 and rwb > 0:
            rmix = t[:, None] * (st_cls["rs"][a] / rwa)[None] + u[:, None] * (st_cls["rs"][b] / rwb)[None]
            rw_m = np.full(t.size, min(rwa, rwb))
            out["rs"] = rmix * rw_m[:, None]
            out["rw"] = rw_m
        else:
            out["rs"] = np.zeros((t.size, st_cls["rs"].shape[1]))
            out["rw"] = np.zeros(t.size)
    return out


def _dissoudre_coutures(
    labels: np.ndarray, st: dict, ctx: _Contexte, aretes: np.ndarray, longueurs: np.ndarray
) -> tuple[np.ndarray, int]:
    """Dissout les rubans de frontiere mixtes (1 region de large, melange convexe de deux classes A != B).

    Protege les vraies bandes fines : `s02c_bande` n'a qu'un voisin (A == B) et une vraie 3e matiere
    (laiton entre aluminium et plastique) ne tombe pas dans le melange convexe de ses deux voisins.
    """
    thetas = np.array([0.15, 0.25, 0.35, 0.50, 0.65, 0.75, 0.85], dtype=np.float64)
    labels, k = _renumeroter(labels, st["px"])
    n_dissoutes = 0
    while k >= 3 and aretes.shape[0] > 0:
        st_cls = _somme_par_label(st, labels, k)
        lu, lv = labels[aretes[:, 0]], labels[aretes[:, 1]]
        bords = lu != lv
        if not bords.any():
            break
        # Detection des regions de bord (au moins un voisin dans une autre classe)
        est_bord = np.zeros(labels.size, dtype=bool)
        est_bord[aretes[bords, 0]] = True
        est_bord[aretes[bords, 1]] = True

        # Longueurs de frontiere partagee entre classes
        adj_len: list[dict[int, float]] = [dict() for _ in range(k)]
        for e in np.flatnonzero(bords):
            p, q = int(lu[e]), int(lv[e])
            lg = float(longueurs[e])
            adj_len[p][q] = adj_len[p].get(q, 0.0) + lg
            adj_len[q][p] = adj_len[q].get(p, 0.0) + lg

        dissoute = False
        # Inspecte des plus petites classes vers les plus grandes
        for c in range(k - 1, -1, -1):
            regs_c = np.flatnonzero(labels == c)
            if regs_c.size == 0:
                continue
            part_interieur = float((~est_bord[regs_c]).mean())
            if part_interieur >= 0.25:
                continue
            vois = sorted(adj_len[c].items(), key=lambda kv: -kv[1])
            if len(vois) < 2:
                continue
            (a, la), (b, lb) = vois[0], vois[1]
            tot_l = sum(v for _, v in vois)
            if tot_l <= 0.0 or (la + lb) < 0.75 * tot_l or lb < 0.15 * tot_l:
                continue
            if st_cls["px"][a] < st_cls["px"][c] or st_cls["px"][b] < st_cls["px"][c]:
                continue

            st_mix = _stats_melange_convexe(st_cls, a, b, thetas)
            st_c_rep = _prendre(st_cls, np.full(thetas.size, c, dtype=np.int64))
            dv_mix = _divergence(st_c_rep, st_mix, ctx)["total"]
            if not np.isfinite(dv_mix).any() or float(np.nanmin(dv_mix)) >= ctx.cfg.tau_glob:
                continue

            # Couture mixte confirmee : chaque region r de c rejoint a ou b selon la plus faible divergence
            st_r = _prendre(st, regs_c)
            da = _divergence(st_r, _prendre(st_cls, np.full(regs_c.size, a, dtype=np.int64)), ctx)["cle"]
            db = _divergence(st_r, _prendre(st_cls, np.full(regs_c.size, b, dtype=np.int64)), ctx)["cle"]
            choisir_a = np.where(np.isfinite(da) & np.isfinite(db), da <= db, np.isfinite(da) | (la >= lb))
            labels = labels.copy()
            labels[regs_c] = np.where(choisir_a, a, b)
            labels, k = _renumeroter(labels, st["px"])
            n_dissoutes += 1
            dissoute = True
            break
        if not dissoute:
            break
    return labels, n_dissoutes


def _affiner(labels: np.ndarray, st: dict, ctx: _Contexte, mat: csr_matrix) -> tuple[np.ndarray, int]:
    """Redecoupe bornee des bords : une region mesuree passe dans la classe voisine qui l'explique nettement mieux.

    Le nombre de passes et la marge sont fixes a l'avance. Corrige les fusions gloutonnes precoces d'une region
    isolee (bruit) sans creer de classe. Une region sans mesure garde sa classe.
    """
    labels, k = _renumeroter(labels, st["px"])
    r = labels.size
    deg = np.diff(mat.indptr)
    source = np.repeat(np.arange(r), deg)
    informe = st["nobs"] >= ctx.cfg.min_obs_region
    n_total = 0
    for _ in range(PASSES_AFFINAGE):
        if k < 2:
            break
        lab_v = labels[mat.indices]
        bord = np.zeros(r, dtype=bool)
        bord[source[lab_v != labels[source]]] = True
        bord &= informe
        if not bord.any():
            break
        garde = bord[source]
        rr = np.concatenate([np.where(bord)[0], source[garde]])
        cc = np.concatenate([labels[bord], lab_v[garde]])
        cles = np.unique(rr.astype(np.int64) * k + cc)
        rr, cc = cles // k, cles % k
        st_cls = _somme_par_label(st, labels, k)
        st_r = _prendre(st, rr)
        st_c = _prendre(st_cls, cc)
        est_propre = cc == labels[rr]
        peut_soustraire = est_propre & (st_cls["nreg"][cc] >= 2.0)
        if peut_soustraire.any():
            cles_pos = frozenset({"W", "Wb", "ca", "ns", "nt", "cw", "pw", "nobs", "px", "nreg", "lw", "rw"})
            st_c = {cle: v.copy() for cle, v in st_c.items()}
            for cle in st_c:
                st_c[cle][peut_soustraire] -= st_r[cle][peut_soustraire]
                if cle in cles_pos:
                    st_c[cle][peut_soustraire] = np.maximum(st_c[cle][peut_soustraire], 0.0)
        score = _divergence(st_r, st_c, ctx)["cle"]
        score = np.where(np.isfinite(score), score, np.inf)
        propre = np.full(r, np.inf)
        propre[rr[est_propre]] = score[est_propre]
        meilleur = np.full(r, np.inf)
        choix = labels.copy()
        ordre = np.lexsort((cc, score))
        vus = np.zeros(r, dtype=bool)
        for j in ordre:
            i = rr[j]
            if not vus[i]:
                vus[i] = True
                meilleur[i] = score[j]
                choix[i] = cc[j]
        bouger = (choix != labels) & (meilleur < propre - MARGE_AFFINAGE)
        if not bouger.any():
            break
        labels = np.where(bouger, choix, labels)
        n_total += int(bouger.sum())
        labels, k = _renumeroter(labels, st["px"])
    return labels, n_total


def _varpro_groupe(
    st_g: dict,
    centres: np.ndarray,
    cfg: ConfigFusion,
    *,
    plancher_sat: float = 0.0,
    chi_led_ref: np.ndarray | None = None,
    tranches_bornes: np.ndarray | None = None,
) -> dict[str, Any]:
    with np.errstate(invalid="ignore", divide="ignore"):
        wb = st_g["Wb"]
        ex = np.where(wb[..., None] > 0, st_g["Sb"] / wb[..., None], np.nan)
        taux = np.where(st_g["nt"] > 0, st_g["ns"] / st_g["nt"], np.nan)
        chi = np.where(st_g["cw"][..., None] > 0, st_g["cs"] / st_g["cw"][..., None], np.nan)
    return ajuster_varpro_region(
        ex, wb, taux, chi, st_g["cw"], centres, cfg,
        compte_tot=st_g["nt"],
        plancher_sat=plancher_sat,
        chi_led_ref=chi_led_ref,
        tranches_bornes=tranches_bornes,
    )


def _bornes_meta(d: DonneesRegions) -> np.ndarray | None:
    if isinstance(d.meta, dict) and d.meta.get("tranches_bornes_deg") is not None:
        b = np.asarray(d.meta["tranches_bornes_deg"], dtype=np.float64)
        if b.shape == (int(d.n_tranches), 2):
            return b
    return None


def _conducteur_regions(
    d: DonneesRegions, centres_t: np.ndarray, cfg: ConfigFusion
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """VarPro a un seul lobe, vectorisee sur toutes les regions, pour le terme de contraste conducteur.

    Estime aussi la teinte LED residuelle `chi_led_scene` sur les regions dielectriques (0.005 < f0 < 0.15)
    et integre la borne basse physique de saturation (`seuil_sature_brut`) pour les metaux miroirs.
    """
    bornes = _bornes_meta(d)
    a, _ = _atomes(centres_t, cfg.n_atomes_ggx, bornes=bornes)
    e = np.asarray(d.exces_brut_rvb, dtype=np.float64)
    pa = np.asarray(d.poids_ang, dtype=np.float64)
    ok = np.isfinite(e).all(-1) & np.isfinite(pa) & (pa > 0)
    w2 = np.where(ok, pa, 0.0)
    w = w2.sum(1)
    tot = w.sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        y = (np.where(ok[..., None], e, 0.0) * w2[..., None]).sum(1) / w[..., None]
        y = np.where(w[..., None] > 0, y, 0.0)
        wn = w / np.where(tot > 0, tot, 1.0)[:, None]
        chi = np.asarray(d.chi_spec, dtype=np.float64)
        cw = np.where(np.isfinite(chi).all(-1), np.nan_to_num(np.asarray(d.poids_chi, dtype=np.float64)).clip(0), 0.0)
        chi_m = (np.where(cw[..., None] > 0, chi, 0.0) * cw[..., None]).sum(1) / cw.sum(1)[:, None]
    mesure = cw.sum(1) > 0
    chi_m = np.where(mesure[:, None], chi_m, 0.0)

    # Passe 1 achromatique pour estimer f0 et auto-centrer la teinte LED sur les regions dielectriques
    yc = y - (wn[..., None] * y).sum(1, keepdims=True)
    ac = a[None, :, :] - (wn @ a)[:, None, :]
    s_nul = (wn[..., None] * yc**2).sum((1, 2))
    teinte_un = np.ones((len(chi_m), 3))
    num0 = np.einsum("rb,rbk,rbc,rc->rk", wn, ac, yc, teinte_un)
    den0 = np.einsum("rb,rbk->rk", wn, ac**2) * 3.0
    amp0 = np.where(den0 > 0, np.maximum(num0 / np.where(den0 > 0, den0, 1.0), 0.0), 0.0)
    sse0 = s_nul[:, None] - amp0 * num0
    k0 = np.argmin(sse0, axis=1)
    f0_0 = amp0[np.arange(len(k0)), k0]
    r2_0 = np.where(s_nul > 0, 1.0 - sse0[np.arange(len(k0)), k0] / np.where(s_nul > 0, s_nul, 1.0), 0.0).clip(0, 1)
    utile = (w > 0).sum(1) >= 2
    est_diel = utile & (r2_0 >= SEUIL_R2_LOBE) & (f0_0 > 0.005) & (f0_0 < 0.15) & mesure
    if int(est_diel.sum()) >= 5:
        chi_led_scene = np.median(chi_m[est_diel], axis=0)
    else:
        chi_led_scene = np.zeros(2, dtype=np.float64)

    chi_corr = np.clip(chi_m - chi_led_scene[None, :], -3.0, 3.0)
    teinte = np.clip(np.stack([np.exp(chi_corr[:, 0]), np.ones(len(chi_corr)), np.exp(chi_corr[:, 1])], 1), 0.05, 20.0)
    teinte = teinte / teinte.mean(1, keepdims=True)
    num = np.einsum("rb,rbk,rbc,rc->rk", wn, ac, yc, teinte)
    den = np.einsum("rb,rbk->rk", wn, ac**2) * (teinte**2).sum(1)[:, None]
    amp = np.where(den > 0, np.maximum(num / np.where(den > 0, den, 1.0), 0.0), 0.0)
    sse = s_nul[:, None] - amp * num
    k = np.argmin(sse, axis=1)
    f0 = amp[np.arange(len(k)), k]
    r2 = np.where(s_nul > 0, 1.0 - sse[np.arange(len(k)), k] / np.where(s_nul > 0, s_nul, 1.0), 0.0).clip(0, 1)

    # Borne basse physique de saturation pour les metaux miroirs (moka_pot, s06a)
    plancher_sat = float(d.meta.get("seuil_sature_brut", 0.0)) if isinstance(d.meta, dict) else 0.0
    cs = np.nan_to_num(np.asarray(d.compte_sature, dtype=np.float64)).clip(0)
    ca = np.nan_to_num(np.asarray(d.compte_ang, dtype=np.float64)).clip(0)
    taux_in = np.nan_to_num(np.asarray(d.taux_sature, dtype=np.float64), nan=0.0).clip(0.0, 1.0)
    nt = np.maximum(ca + cs, np.where((cs > 0) & (taux_in > 1e-6), np.rint(cs / np.maximum(taux_in, 1e-6)), ca + cs))
    cs_b = cs.sum(1)
    nt_b = nt.sum(1)
    taux_b = np.divide(cs_b, nt_b, out=np.zeros_like(cs_b), where=nt_b > 0)
    if plancher_sat > 0.0:
        a_max_b = np.maximum(a.max(axis=1), 1e-6)
        sat_fort = (taux_b >= 0.30) & (cs_b >= 1.0)
        f0_sat = np.where(sat_fort, (taux_b * plancher_sat) / a_max_b[None, :], 0.0).max(axis=1)
    else:
        f0_sat = np.zeros(len(chi_m), dtype=np.float64)

    f0_eff = np.maximum(f0, f0_sat)
    par_sat = f0_sat >= SEUIL_F0_CONDUCTEUR
    r2_eff = np.where(par_sat, 1.0, r2)
    utile_eff = utile | par_sat
    tot_eff = np.where(utile_eff, np.maximum(tot, cs_b.sum(1)), 0.0)

    log_t = np.log(teinte)
    chroma = np.linalg.norm(log_t - log_t.mean(1, keepdims=True), axis=1)
    p_amp = 1.0 / (1.0 + np.exp(-np.clip((f0_eff - SEUIL_F0_CONDUCTEUR) / 0.05, -50, 50)))
    p_tei_gate = 1.0 / (1.0 + np.exp(-np.clip((f0_eff - SEUIL_F0_CHROMA) / 0.03, -50, 50)))
    p_tei = np.where(
        mesure,
        (1.0 / (1.0 + np.exp(-np.clip((chroma - SEUIL_CHROMA) / 0.04, -50, 50)))) * p_tei_gate,
        0.0,
    )
    p = np.where(utile_eff, np.maximum(p_amp, p_tei) * np.minimum(1.0, r2_eff / SEUIL_R2_LOBE), 0.0)
    lobe = utile_eff & (r2_eff >= SEUIL_R2_LOBE) & (f0_eff > 0)
    est = lobe & ((f0_eff >= SEUIL_F0_CONDUCTEUR) | (mesure & (f0_eff >= SEUIL_F0_CHROMA) & (chroma >= SEUIL_CHROMA)))
    return p, tot_eff, est, chi_led_scene


def _preparer(donnees: DonneesRegions, cfg: ConfigFusion) -> dict[str, Any]:
    _verifier(donnees, cfg)
    r = int(donnees.n_regions)
    utilise = cfg.variante_albedo in ("C", "D")
    centres_t = np.asarray(donnees.tranches_centres_deg, dtype=np.float64)
    if r:
        p, pw, est_local, chi_led_scene = _conducteur_regions(donnees, centres_t, cfg)
    else:
        p = np.zeros(0)
        pw = np.zeros(0)
        est_local = np.zeros(0, bool)
        chi_led_scene = np.zeros(2)
    st = _stats_regions(donnees, utilise, p, pw)
    aretes, longueurs = _aretes_propres(donnees)
    ctx = _estimer_contexte(st, donnees, aretes, cfg, utilise)
    return {
        "st": st,
        "aretes": aretes,
        "longueurs": longueurs,
        "ctx": ctx,
        "est_local": est_local,
        "centres_t": centres_t,
        "chi_led_scene": chi_led_scene,
        "bornes": _bornes_meta(donnees),
    }


def fusionner_regions(donnees: DonneesRegions, cfg: ConfigFusion, *, affiner_pixels: bool = True) -> ResultatFusion:
    """Fusion RAG-1 locale puis RAG-2 non locale. K est estime (P4), tout point du masque est etiquete (Q16)."""
    prep = _preparer(donnees, cfg)
    st, aretes, longueurs, ctx = prep["st"], prep["aretes"], prep["longueurs"], prep["ctx"]
    r = int(donnees.n_regions)
    centres = np.asarray(donnees.centres_3d, dtype=np.float64)
    if r == 0:
        vide = np.zeros(0, dtype=np.int32)
        return ResultatFusion(vide, 0, 0, np.zeros(0), np.zeros(0, bool), 0, 0, 0, None,
                              {"variante": cfg.variante_albedo})

    mat, inc = _adjacence(r, aretes)
    if aretes.shape[0]:
        d0 = _divergence(_prendre(st, aretes[:, 0]), _prendre(st, aretes[:, 1]), ctx)
        derive0, veto = _classer_aretes(d0, aretes, centres, inc, ctx)
    else:
        d0 = {"total": np.zeros(0)}
        derive0 = np.zeros(0, dtype=bool)
        veto = np.zeros(0, dtype=bool)

    rag1 = _Rag1(st, ctx, aretes, longueurs, veto, mat, centres)
    rag1.lancer(d0, derive0)
    _, lab1 = np.unique(rag1.racine, return_inverse=True)
    k_rag1 = int(lab1.max()) + 1

    comp = _Composantes(st, lab1, k_rag1, aretes, longueurs, veto)
    _marquer_frontieres_fortes(comp, st, aretes, lab1, ctx)
    n_absorbees = _absorber_aveugles(comp, ctx)
    k_absorbe = int(comp.actif.sum())

    labels = comp.labels(r)
    n_affinees = n_rag2 = n_fortes = 0
    for _ in range(TOURS_RAG2):
        labels, n_aff = _affiner(labels, st, ctx, mat)
        labels, k2 = _renumeroter(labels, st["px"])
        comp = _Composantes(st, labels, k2, aretes, longueurs, veto)
        n_fortes = _marquer_frontieres_fortes(comp, st, aretes, labels, ctx)
        n2 = _rag2(comp, ctx)
        labels = comp.labels(r)
        n_affinees += n_aff
        n_rag2 += n2
        if n_aff == 0 and n2 == 0:
            break
    labels, n_coutures = _dissoudre_coutures(labels, st, ctx, aretes, longueurs)
    labels, n_aff = _affiner(labels, st, ctx, mat)
    n_affinees += n_aff
    labels, n_eclats = _absorber_eclats_aretes(labels, st, ctx, aretes, longueurs, prep["centres_t"], prep["chi_led_scene"], prep["bornes"], donnees)
    n_coutures += n_eclats
    labels, k = _renumeroter(labels, st["px"])

    st_cls = _somme_par_label(st, labels, k)
    est_cls = np.zeros(k, dtype=bool)
    infos_cls = []
    plancher_sat = float(donnees.meta.get("seuil_sature_brut", 0.0)) if isinstance(donnees.meta, dict) else 0.0
    for i in range(k):
        g = {cle: v[i] for cle, v in st_cls.items()}
        vp = _varpro_groupe(
            g, prep["centres_t"], cfg,
            plancher_sat=plancher_sat,
            chi_led_ref=prep["chi_led_scene"],
            tranches_bornes=prep["bornes"],
        )
        est_cls[i] = bool(vp["est_conducteur"])
        infos_cls.append({
            "est_conducteur": bool(vp["est_conducteur"]),
            "log_alpha_eff": vp["log_alpha_eff"],
            "f0_eff": vp["f0_eff"],
            "chroma": vp["chroma"],
            "aire_px": float(st_cls["px"][i]),
        })

    q = 1.0 - np.exp(-st["nobs"] / max(float(cfg.min_obs_region), 1.0))
    if k >= 2:
        propre = np.full(r, np.nan)
        autres = np.full(r, np.inf)
        for c in range(k):
            dk_c = np.empty(r, dtype=np.float64)
            for b0 in range(0, r, BATCH_RAG2):
                b1 = min(b0 + BATCH_RAG2, r)
                rr_lot = np.arange(b0, b1, dtype=np.int64)
                cc_lot = np.full(b1 - b0, c, dtype=np.int64)
                dk_c[b0:b1] = _divergence(_prendre(st, rr_lot), _prendre(st_cls, cc_lot), ctx)["total"]
            est_c = labels == c
            propre[est_c] = dk_c[est_c]
            autre_c = (~est_c) & np.isfinite(dk_c)
            autres[autre_c] = np.minimum(autres[autre_c], dk_c[autre_c])
        marge = np.where(np.isfinite(propre) & np.isfinite(autres), autres - propre, 0.0)
        sig = 1.0 / (1.0 + np.exp(-np.clip(marge, -50, 50)))
    else:
        sig = np.ones(r)
    confiance = np.clip(q * sig, 0.0, 1.0)

    carte = None
    if donnees.carte_regions is not None:
        carte = _projeter(labels, np.asarray(donnees.carte_regions), donnees.masque)
        if affiner_pixels and k >= 2 and donnees.px_hit_y is not None and donnees.px_hit_x is not None and donnees.px_spec_etroit is not None:
            carte = _affiner_pixels_bord(carte, labels, k, st_cls, donnees, ctx, aretes, est_cls=est_cls, infos_cls=infos_cls)

    diagnostics = {
        "variante": cfg.variante_albedo,
        "utilise_albedo": ctx.utilise_albedo,
        "surdispersion_lambda": float(np.median(ctx.lam)),
        "surdispersion_lambda_tranches": ctx.lam.tolist(),
        "k_diff_scene": float(ctx.k_diff_scene),
        "sigma2_chi": ctx.s2_chi,
        "chi_led_scene": prep["chi_led_scene"].tolist(),
        "echelle_relief": None if ctx.echelle_relief is None else ctx.echelle_relief.tolist(),
        "n_led": int(np.size(donnees.gains_led)),
        "n_tranches": int(donnees.n_tranches),
        "n_aretes": int(aretes.shape[0]),
        "n_aretes_derive": int(derive0.sum()),
        "n_fusions_derive": int(rag1.n_derives),
        "n_frontieres_fortes": int(n_fortes),
        "n_absorbees": int(n_absorbees),
        "n_coutures_dissoutes": int(n_coutures),
        "n_affinees": int(n_affinees),
        "k_apres_absorption": k_absorbe,
        "part_conducteur_local": float(np.mean(prep["est_local"])) if r else 0.0,
        "classes": infos_cls,
        "device": cfg.device,
    }
    return ResultatFusion(
        labels_regions=labels,
        k_rag1=k_rag1,
        k_final=k,
        confiance_regions=confiance,
        est_conducteur=est_cls[labels] if k else np.zeros(r, bool),
        n_fusions_rag1=int(rag1.n_fusions),
        n_fusions_rag2=int(n_rag2),
        n_vetos=int(veto.sum()),
        carte_labels=carte,
        diagnostics=diagnostics,
    )


def _absorber_eclats_aretes(
    labels: np.ndarray,
    st: dict,
    ctx: _Contexte,
    aretes: np.ndarray,
    longueurs: np.ndarray,
    centres_t: np.ndarray,
    chi_led_scene: np.ndarray,
    bornes: np.ndarray | None,
    donnees: DonneesRegions,
) -> tuple[np.ndarray, int]:
    """Absorbe les micro-eclats de bord purement peripheriques (<= 3 regions, 0 interieur, < 0.15% de l'aire, non metal colore).

    Protege les vraies bandes fines (`s02c` ~100 regions / 2.4%) et les petites pieces metalliques colorees
    (soupape laiton `moka_pot` ~13 regions / chroma > 0.35), tout en nettoyant les artefacts d'aretes geometriques
    isoles de 1 a 3 regions (11-28 px).
    """
    labels, k = _renumeroter(labels, st["px"])
    if k < 2 or aretes.shape[0] == 0:
        return labels, 0
    total_px = float(st["px"].sum())
    seuil_px = max(float(ctx.cfg.min_pixels_composante), 0.002 * total_px)
    plancher_sat = float(donnees.meta.get("seuil_sature_brut", 0.0)) if isinstance(donnees.meta, dict) else 0.0
    n_abs = 0
    while k >= 2:
        st_cls = _somme_par_label(st, labels, k)
        lu, lv = labels[aretes[:, 0]], labels[aretes[:, 1]]
        bords = lu != lv
        if not bords.any():
            break
        est_bord = np.zeros(labels.size, dtype=bool)
        est_bord[aretes[bords, 0]] = True
        est_bord[aretes[bords, 1]] = True
        adj_len: list[dict[int, float]] = [dict() for _ in range(k)]
        for e in np.flatnonzero(bords):
            p, q = int(lu[e]), int(lv[e])
            lg = float(longueurs[e])
            adj_len[p][q] = adj_len[p].get(q, 0.0) + lg
            adj_len[q][p] = adj_len[q].get(p, 0.0) + lg
        bouge = False
        for c in range(k - 1, -1, -1):
            regs_c = np.flatnonzero(labels == c)
            if regs_c.size == 0:
                continue
            if float(st_cls["px"][c]) >= seuil_px:
                continue
            if float((~est_bord[regs_c]).mean()) > 0.0:
                continue
            vois = sorted(adj_len[c].items(), key=lambda kv: -kv[1])
            if not vois:
                continue
            # Protege les veritables petites pieces en metal colore (Q14, ex. soupape laiton : signal speculaire positif)
            g_c = {cle: v[c] for cle, v in st_cls.items()}
            vp_c = _varpro_groupe(
                g_c, centres_t, ctx.cfg, plancher_sat=plancher_sat, chi_led_ref=chi_led_scene, tranches_bornes=bornes
            )
            spec_pos_c = float(st_cls["S"][c, :, ctx.etroit].sum()) > 0.0 if ctx.etroit.any() else True
            cw_c = float(st_cls["cw"][c].sum())
            if vp_c["est_conducteur"] and float(vp_c["chroma"]) >= 0.35 and spec_pos_c and cw_c >= 2.0:
                continue
            # Absorbe dans le voisin adjacent le plus compatible
            cands = np.array([v for v, _ in vois], dtype=np.int64)
            dv = _divergence(_prendre(st_cls, np.full(cands.size, c, dtype=np.int64)), _prendre(st_cls, cands), ctx)["cle"]
            cible = int(cands[int(np.nanargmin(dv))]) if np.isfinite(dv).any() else int(vois[0][0])
            labels = labels.copy()
            labels[regs_c] = cible
            labels, k = _renumeroter(labels, st["px"])
            n_abs += 1
            bouge = True
            break
        if not bouge:
            break
    return labels, n_abs


def _affiner_pixels_bord(
    carte: np.ndarray,
    labels_reg: np.ndarray,
    k: int,
    st_cls: dict,
    d: DonneesRegions,
    ctx: _Contexte,
    aretes: np.ndarray,
    n_passes: int = 2,
    beta_potts: float = 0.08,
    est_cls: np.ndarray | None = None,
    infos_cls: list[dict[str, Any]] | None = None,
) -> np.ndarray:
    """Affinage pixel-a-pixel strictement borne aux frontieres identifiables en coeur speculaire (K >= 2, zero effet si K == 1).

    Brise le plafond geometrique des regions de 2 mm sur les bandes fines (`s02c_bande`) et les transitions nettes
    sans creer ni detruire aucune classe, ni eroder les pieces minces (Potts faible + porte d'identifiabilite par paire :
    une frontiere purement chromatique entre conducteurs comme alu/laiton est laissee intacte).
    En variantes A/B, n'utilise que la photometrie (zero albedo).
    """
    if k < 2 or aretes.shape[0] == 0 or d.carte_regions is None:
        return carte
    lu, lv = labels_reg[aretes[:, 0]], labels_reg[aretes[:, 1]]
    bords_e = lu != lv
    if not bords_e.any():
        return carte

    # Modeles par classe sur le coeur speculaire (< 8 deg, repli < 15 deg) en espace variance-stabilise asinh
    et = ctx.tres_etroit if ctx.tres_etroit.any() else ctx.etroit
    if not et.any():
        return carte
    w_cls = st_cls["W"][:, :, et].sum(axis=(1, 2))  # [K]
    s_cls = st_cls["S"][:, :, et].sum(axis=(1, 2))  # [K, 3]
    mu_cls = np.where(w_cls[:, None] > 0, s_cls / np.maximum(w_cls, 1e-300)[:, None], np.nan)
    ns_cls = st_cls["ns"][:, :, et].sum(axis=(1, 2))
    nt_cls = st_cls["nt"][:, :, et].sum(axis=(1, 2))
    sat_cls = np.where(nt_cls > 0, ns_cls / np.maximum(nt_cls, 1e-300), 0.0)
    lam_etr = float(np.median(ctx.lam[et]))
    rel_etr = float(np.median(ctx.rel_tranche[et]))
    k2_etr = (PLANCHER_ABS ** 2) * lam_etr + (ctx.k_diff_scene ** 2)
    s0_etr = math.sqrt(max(k2_etr, 1e-12))
    ratio_etr = rel_etr / s0_etr
    u_cls = np.where(np.isfinite(mu_cls), np.arcsinh(ratio_etr * np.maximum(mu_cls, -1.5 * s0_etr)) / max(ratio_etr, 1e-12), np.nan)

    # Porte d'identifiabilite par paire : ne deplace les pixels que si le modele univarie (< 8 deg + sat) distingue
    # reellement c1 et c2 (evite d'eroder une frontiere purement chromatique entre deux conducteurs, ex. laiton/alu).
    paires_ok: set[tuple[int, int]] = set()
    for e in np.flatnonzero(bords_e):
        c1, c2 = int(lu[e]), int(lv[e])
        paire = (min(c1, c2), max(c1, c2))
        if paire in paires_ok:
            continue
        if est_cls is not None and infos_cls is not None:
            # Deux conducteurs dont au moins un est colore (laiton/or vs alu/acier) : frontiere portee par chi_spec
            if bool(est_cls[c1]) and bool(est_cls[c2]):
                ch1 = float(infos_cls[c1].get("chroma", 0.0))
                ch2 = float(infos_cls[c2].get("chroma", 0.0))
                if max(ch1, ch2) >= SEUIL_CHROMA:
                    continue
        sat_sep = abs(float(sat_cls[c1]) - float(sat_cls[c2])) >= 0.15
        u_sep = (
            np.isfinite(u_cls[c1]).all()
            and np.isfinite(u_cls[c2]).all()
            and float(np.linalg.norm(u_cls[c1] - u_cls[c2]) / (math.sqrt(3.0) * s0_etr)) >= 1.5
        )
        if sat_sep or u_sep:
            paires_ok.add(paire)
    if not paires_ok:
        return carte

    reg_bord = np.zeros(labels_reg.size, dtype=bool)
    vois_cls: list[set[int]] = [{int(labels_reg[r])} for r in range(labels_reg.size)]
    for e in np.flatnonzero(bords_e):
        u_r, v_r = int(aretes[e, 0]), int(aretes[e, 1])
        cu, cv = int(labels_reg[u_r]), int(labels_reg[v_r])
        if (min(cu, cv), max(cu, cv)) not in paires_ok:
            continue
        reg_bord[u_r] = True
        reg_bord[v_r] = True
        vois_cls[u_r].add(cv)
        vois_cls[v_r].add(cu)
    if not reg_bord.any():
        return carte

    hy = np.asarray(d.px_hit_y, dtype=np.int64)
    hx = np.asarray(d.px_hit_x, dtype=np.int64)
    px_spec = np.asarray(d.px_spec_etroit, dtype=np.float64)
    px_w = np.asarray(d.px_w_etroit, dtype=np.float64)
    px_sat = np.asarray(d.px_taux_sat, dtype=np.float64) if d.px_taux_sat is not None else np.zeros(len(hy))
    px_lab = np.asarray(d.px_lab, dtype=np.float64) if (ctx.utilise_albedo and d.px_lab is not None) else None
    reg_px = np.asarray(d.carte_regions, dtype=np.int64)[hy, hx]
    sel_px = (reg_px >= 0) & (reg_px < labels_reg.size) & reg_bord[np.clip(reg_px, 0, labels_reg.size - 1)]
    if not sel_px.any():
        return carte

    lab_cls = None
    if px_lab is not None and "lw" in st_cls:
        lw_c = st_cls["lw"]
        lab_cls = np.where(lw_c[:, None] > 0, st_cls["ls"] / np.maximum(lw_c, 1e-300)[:, None], np.nan)

    idx_b = np.flatnonzero(sel_px)
    ys_b, xs_b = hy[idx_b], hx[idx_b]
    regs_b = reg_px[idx_b]
    spec_b = px_spec[idx_b]  # [M, 3]
    w_b = px_w[idx_b]        # [M]
    sat_b = px_sat[idx_b]    # [M]
    lab_b = px_lab[idx_b] if px_lab is not None else None
    nu = float(ctx.cfg.nu_student)
    n_b_px = idx_b.size

    # Cout unitaire data[m, c] (>= 0, nul a l'accord exact) en espace lineaire BRDF symetrique
    # (preserve le point milieu lineaire exact sur les bandes fines comme s02c_bande, sans vol de bord).
    cout = np.full((n_b_px, k), np.inf, dtype=np.float64)
    ok_spec = np.isfinite(spec_b).all(axis=1) & (w_b >= 2.0)
    spec_pos = np.where(ok_spec[:, None], np.maximum(spec_b, -1.5 * s0_etr), 0.0)
    var_m_px = lam_etr / np.maximum(w_b, 1e-6)[:, None] + k2_etr + (rel_etr * spec_pos) ** 2
    for c in range(k):
        autorise = np.fromiter((c in vois_cls[int(r)] for r in regs_b), dtype=bool, count=n_b_px)
        if not autorise.any():
            continue
        dc = np.zeros(n_b_px, dtype=np.float64)
        if np.isfinite(mu_cls[c]).all():
            a_spec = autorise & ok_spec
            if a_spec.any():
                z_c = (spec_pos[a_spec] - mu_cls[c][None, :]) / np.sqrt(np.maximum(var_m_px[a_spec], 1e-12))
                dc[a_spec] += _phi(z_c, nu).mean(axis=1)
        elif sat_cls[c] > 0.30:
            a_non_sat = autorise & ok_spec & (sat_b < 0.05)
            if a_non_sat.any():
                dc[a_non_sat] += 2.0
        # Terme de saturation pixel a variance symetrique (evite qu'une classe saturee a 50 % vole les pixels non satures)
        dc[autorise] += 0.5 * ((sat_b[autorise] - sat_cls[c]) ** 2) / 0.04
        if lab_b is not None and lab_cls is not None and np.isfinite(lab_cls[c]).all():
            a_lab = autorise & np.isfinite(lab_b).all(axis=1)
            if a_lab.any():
                dlab = np.linalg.norm(lab_b[a_lab] - lab_cls[c][None, :], axis=1)
                q_s = 1.0 - np.exp(-w_b[a_lab] / 2.0)
                dc[a_lab] += ctx.cfg.poids_albedo * np.tanh(dlab / ECHELLE_LAB) * (1.0 - q_s)
        cout[autorise, c] = dc[autorise]

    out = carte.copy()
    # Ne deplace un pixel que s'il dispose d'un vrai signal speculaire/saturation (ou albedo en C/D)
    a_signal = ok_spec | (sat_b > 0.05) | (lab_b is not None)
    if not a_signal.any():
        return out
    h, w_img = out.shape
    masque = d.masque if d.masque is not None else (out >= 0)
    y_up = np.maximum(ys_b - 1, 0)
    y_dn = np.minimum(ys_b + 1, h - 1)
    x_lt = np.maximum(xs_b - 1, 0)
    x_rt = np.minimum(xs_b + 1, w_img - 1)
    m_up = (ys_b > 0) & masque[y_up, xs_b]
    m_dn = (ys_b + 1 < h) & masque[y_dn, xs_b]
    m_lt = (xs_b > 0) & masque[ys_b, x_lt]
    m_rt = (xs_b + 1 < w_img) & masque[ys_b, x_rt]

    for _ in range(n_passes):
        lu_n = out[y_up, xs_b]
        ld_n = out[y_dn, xs_b]
        ll_n = out[ys_b, x_lt]
        lr_n = out[ys_b, x_rt]
        energie = cout.copy()
        for c in range(k):
            meme = (
                (m_up & (lu_n == c)).astype(np.float64)
                + (m_dn & (ld_n == c)).astype(np.float64)
                + (m_lt & (ll_n == c)).astype(np.float64)
                + (m_rt & (lr_n == c)).astype(np.float64)
            )
            energie[:, c] -= beta_potts * meme
        nouv = np.where(a_signal, np.argmin(energie, axis=1).astype(np.int32), out[ys_b, xs_b])
        if np.array_equal(out[ys_b, xs_b], nouv):
            break
        out[ys_b, xs_b] = nouv
    if d.masque is not None:
        out[~d.masque] = -1
    return out


def _projeter(labels: np.ndarray, carte_regions: np.ndarray, masque: np.ndarray | None) -> np.ndarray:
    carte_regions = carte_regions.astype(np.int64)
    dedans = carte_regions >= 0
    out = np.full(carte_regions.shape, -1, dtype=np.int32)
    out[dedans] = labels[np.clip(carte_regions[dedans], 0, labels.size - 1)]
    if masque is not None:
        m = np.asarray(masque, dtype=bool)
        trous = m & ~dedans
        if trous.any() and dedans.any():
            from scipy import ndimage

            _, (iy, ix) = ndimage.distance_transform_edt(~dedans, return_indices=True)
            out[trous] = out[iy[trous], ix[trous]]
        out[~m] = -1
    return out


def _blocs(centres: np.ndarray, n_blocs: int) -> np.ndarray:
    r = centres.shape[0]
    n_blocs = max(1, min(n_blocs, r))
    depart = int(np.argmin(np.linalg.norm(centres - centres.mean(0), axis=1)))
    choisis = [depart]
    dist = np.linalg.norm(centres - centres[depart], axis=1)
    for _ in range(n_blocs - 1):
        j = int(np.argmax(dist))
        choisis.append(j)
        dist = np.minimum(dist, np.linalg.norm(centres - centres[j], axis=1))
    c = centres[choisis].copy()
    lab = np.zeros(r, dtype=np.int64)
    for _ in range(10):
        lab = np.argmin(np.linalg.norm(centres[:, None, :] - c[None, :, :], axis=2), axis=1)
        for k in range(c.shape[0]):
            if (lab == k).any():
                c[k] = centres[lab == k].mean(0)
    _, lab = np.unique(lab, return_inverse=True)
    return lab


def _distributions_homogenes(donnees: DonneesRegions, cfg: ConfigFusion
                             ) -> tuple[list[float], list[float], _Contexte, dict]:
    prep = _preparer(donnees, cfg)
    st, aretes, ctx = prep["st"], prep["aretes"], prep["ctx"]
    locales: list[float] = []
    globales: list[float] = []
    if aretes.shape[0]:
        d0 = _divergence(_prendre(st, aretes[:, 0]), _prendre(st, aretes[:, 1]), ctx)["total"]
        locales += d0[np.isfinite(d0)].tolist()
    r = int(donnees.n_regions)
    centres = np.asarray(donnees.centres_3d, dtype=np.float64)
    lab = _blocs(centres, int(np.clip(r // 30, 2, 12)))
    k = int(lab.max()) + 1
    if k >= 2:
        sb = _somme_par_label(st, lab, k)
        iu, ju = np.triu_indices(k, 1)
        dg = _divergence(_prendre(sb, iu), _prendre(sb, ju), ctx)["total"]
        globales += dg[np.isfinite(dg)].tolist()
        if aretes.shape[0]:
            lu, lv = lab[aretes[:, 0]], lab[aretes[:, 1]]
            fa, fb = [], []
            for p, q in {(int(min(a, b)), int(max(a, b))) for a, b in zip(lu, lv, strict=True) if a != b}:
                sel = ((lu == p) & (lv == q)) | ((lu == q) & (lv == p))
                bouts = aretes[sel]
                dans_p = lab[bouts[:, 0]] == p
                fa.append(np.unique(np.where(dans_p, bouts[:, 0], bouts[:, 1])))
                fb.append(np.unique(np.where(dans_p, bouts[:, 1], bouts[:, 0])))
            if fa:
                df = _divergence(_somme_groupes(st, fa), _somme_groupes(st, fb), ctx)["total"]
                locales += df[np.isfinite(df)].tolist()
    return locales, globales, ctx, st


def calibrer_seuils_hors_banc(
    donnees_rock: DonneesRegions,
    donnees_spheres: list[DonneesRegions] | None = None,
    cfg_base: ConfigFusion | None = None,
) -> dict[str, float]:
    """Calibre tau_loc et tau_glob sur `rock` (et les spheres de calibration si fournies), sans lire le banc.

    Remplace le calibrage pilote par un unique outlier (`1.5 * max_local`) par une calibration par quantile de queue
    (`FACTEUR_Q99_CALIBRATION * q99`) suivie d'une verification en boucle fermee sur tous les objets homogenes de
    calibration (`rock` et spheres en variantes A et D) jusqu'a `K = 1` partout, majoree d'une marge moderee
    (`MARGE_CALIBRATION`). Avec deux spheres (mate et brillante), la divergence entre elles est comparee aux seuils.
    """
    cfg0 = cfg_base or ConfigFusion()
    jeux = [donnees_rock] + list(donnees_spheres or [])
    loc_rock: list[float] = []
    q99_loc_list: list[float] = []
    q99_glob_list: list[float] = []
    max_loc: list[float] = []
    max_glob: list[float] = []
    contextes: list[tuple[_Contexte, dict]] = []
    for i, d in enumerate(jeux):
        for v in ("A", "D"):
            lo, gl, ctx, st = _distributions_homogenes(d, replace(cfg0, variante_albedo=v))
            if lo:
                q99_loc_list.append(float(np.quantile(lo, 0.99)))
                max_loc.append(float(np.max(lo)))
            if gl:
                # Amorce moderee (mediane des paires de blocs) : la boucle fermee K=1 ajuste ensuite tau_glob au strict necessaire
                q99_glob_list.append(float(np.quantile(gl, 0.50)))
                max_glob.append(float(np.max(gl)))
            if i == 0:
                loc_rock += lo
            if v == "A":
                contextes.append((ctx, st))
    nan = float("nan")
    q95_rock = float(np.quantile(loc_rock, 0.95)) if loc_rock else nan
    q99_rock = float(np.quantile(loc_rock, 0.99)) if loc_rock else nan
    m_loc = max(max_loc) if max_loc else 0.0
    m_glob = max(max_glob + max_loc) if (max_glob or max_loc) else 0.0
    q99_loc_max = max(q99_loc_list) if q99_loc_list else 0.0
    q99_glob_max = max(q99_glob_list + q99_loc_list) if (q99_glob_list or q99_loc_list) else 0.0
    tau_loc = max(FACTEUR_Q99_CALIBRATION * q99_loc_max, TAU_MIN_CALIBRATION)
    if np.isfinite(q99_rock):
        tau_loc = max(tau_loc, q99_rock + 1e-3)
    tau_glob = max(FACTEUR_Q99_CALIBRATION * q99_glob_max, tau_loc)
    poids_albedo = min(cfg0.poids_albedo, 0.25 * tau_loc)

    # Verifie les objets les plus petits en premier (spheres avant rock) pour accelerer les echecs precoces
    jeux_verif = sorted(jeux, key=lambda item: int(item.n_regions))

    def _verifier_k1(tl: float, tg: float) -> tuple[bool, bool]:
        """Verifie K <= 1 sur tous les jeux homogenes ; signale si un echec a une frontiere bloquee par veto local."""
        pa = min(cfg0.poids_albedo, 0.25 * tl)
        cfg_t = replace(cfg0, tau_loc=tl, tau_glob=tg, poids_albedo=pa)
        for d in jeux_verif:
            for v in ("A", "D"):
                r = fusionner_regions(d, replace(cfg_t, variante_albedo=v), affiner_pixels=False)
                if r.k_final > 1:
                    # Verifie si une frontiere entre les classes finales porte des aretes (veto local) ou si ce sont des ilots disjoints (RAG-2)
                    ar_d, _ = _aretes_propres(d)
                    touche_final = bool(ar_d.shape[0] and (r.labels_regions[ar_d[:, 0]] != r.labels_regions[ar_d[:, 1]]).any())
                    bloque_loc = touche_final and (r.n_vetos > 0) and (tl < tg * 0.95)
                    return False, bloque_loc
        return True, False

    iterations = 0
    dernier_echec: tuple[float, float] | None = None
    while iterations < ITERATIONS_CALIBRATION:
        iterations += 1
        ok, echec_local = _verifier_k1(tau_loc, tau_glob)
        if ok:
            break
        dernier_echec = (tau_loc, tau_glob)
        if echec_local:
            # Frontiere bloquee par veto local : relever directement tau_loc sans sur-gonfler tau_glob
            tau_loc *= PAS_CALIBRATION
            tau_glob = max(tau_glob, tau_loc)
        else:
            # Ilots disjoints (RAG-2) : relever tau_glob en priorite
            tau_glob *= PAS_CALIBRATION
            if tau_glob > 1.8 * tau_loc:
                tau_loc *= math.sqrt(PAS_CALIBRATION)
            tau_glob = max(tau_glob, tau_loc)
        poids_albedo = min(cfg0.poids_albedo, 0.25 * tau_loc)

    # Bissection entre le dernier echec et le premier succes, puis serrage de tau_glob au strict necessaire
    if dernier_echec is not None and ok:
        mid_loc = 0.5 * (dernier_echec[0] + tau_loc)
        mid_glob = max(0.5 * (dernier_echec[1] + tau_glob), mid_loc)
        if _verifier_k1(mid_loc, mid_glob)[0]:
            tau_loc, tau_glob = mid_loc, mid_glob
    if ok and tau_glob > 1.15 * tau_loc:
        for fac in (0.70, 0.85):
            cand_g = max(tau_loc, fac * tau_glob)
            if cand_g < tau_glob - 1e-6 and _verifier_k1(tau_loc, cand_g)[0]:
                tau_glob = cand_g
                break

    tau_loc *= MARGE_CALIBRATION
    tau_glob = max(tau_glob * MARGE_CALIBRATION, tau_loc)
    # Verification finale post-marge (un seuil legerement plus haut peut modifier l'ordre glouton de RAG-1)
    for _ in range(5):
        if _verifier_k1(tau_loc, tau_glob)[0]:
            break
        tau_glob *= PAS_CALIBRATION
        if tau_glob > 1.8 * tau_loc:
            tau_loc *= math.sqrt(PAS_CALIBRATION)
    poids_albedo = min(cfg0.poids_albedo, 0.25 * tau_loc)

    separation = nan
    ratio_pic_out = nan
    separees = nan
    if donnees_spheres is not None and len(donnees_spheres) == 2:
        (c0, s0), (c1, s1) = contextes[1], contextes[2]
        if s0["W"].shape[1:] == s1["W"].shape[1:]:
            rel = None
            if c0.echelle_relief is not None and c1.echelle_relief is not None:
                rel = np.maximum(c0.echelle_relief, c1.echelle_relief)
            rel_sp = 0.5 * (c0.rel_tranche + c1.rel_tranche)
            ctx = _Contexte(
                replace(cfg0, variante_albedo="A", tau_loc=tau_loc, tau_glob=tau_glob), c0.etroit, c0.tres_etroit,
                np.maximum(c0.lam, c1.lam), rel_sp,
                max(c0.k_diff_scene, c1.k_diff_scene),
                max(c0.s2_chi, c1.s2_chi), max(c0.seuil_sature_brut, c1.seuil_sature_brut), rel, False, c0.pas,
            )
            cles = [c for c in s0 if c in s1 and c not in ("ls", "lw")]
            g0 = {c: s0[c].sum(0, keepdims=True) for c in cles}
            g1 = {c: s1[c].sum(0, keepdims=True) for c in cles}
            sep_glob = float(_divergence(g0, g1, ctx)["total"][0])
            b0 = c0.tres_etroit if c0.tres_etroit.any() else c0.etroit
            if b0.any():
                w0_s = g0["W"][0, :, b0].sum()
                w1_s = g1["W"][0, :, b0].sum()
                m0_s = float(g0["S"][0, :, b0].sum() / max(w0_s * 3.0, 1e-9)) if w0_s > 0 else 0.0
                m1_s = float(g1["S"][0, :, b0].sum() / max(w1_s * 3.0, 1e-9)) if w1_s > 0 else 0.0
                ratio_pic_out = (max(m0_s, m1_s) + 1.0) / (min(max(m0_s, 0.0), max(m1_s, 0.0)) + 1.0)
            else:
                ratio_pic_out = 1.0
            # Verification stricte par la divergence reelle du solveur contre max(tau_loc, tau_glob) (sans repli ratio_pic)
            separation = sep_glob
            separees = 1.0 if (np.isfinite(sep_glob) and sep_glob > max(tau_loc, tau_glob)) else 0.0
            if separees < 1.0:
                warnings.warn("les deux spheres de calibration ne sont pas separees par les seuils retenus",
                              stacklevel=2)
    return {
        "tau_loc": float(tau_loc),
        "tau_glob": float(tau_glob),
        "poids_albedo": float(poids_albedo),
        "q95_rock": q95_rock,
        "q99_rock": q99_rock,
        "max_local": m_loc,
        "max_global": m_glob,
        "iterations": float(iterations),
        "separation_spheres": separation,
        "ratio_pic_spheres": ratio_pic_out,
        "spheres_separees": separees,
    }

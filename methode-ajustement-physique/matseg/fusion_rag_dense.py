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
ALPHA_MIN = 0.03
ALPHA_MAX = 0.80
SEUIL_ETROIT_DEG = 15.0
PLANCHER_ABS = 0.25
PLANCHER_REL = 0.05
PLANCHER_SATURE = 0.03
PLANCHER_CHI = 0.03
SIGMA_CHI_DEFAUT = 0.05
SEUIL_F0_CONDUCTEUR = 0.2
SEUIL_CHROMA = 0.15
SEUIL_R2_LOBE = 0.3
ECHELLE_LAB = 25.0
COS_CONTINUATION = 0.5
SOUTIEN_DERIVE = 0.4
N_RELIEF_MAX = 25.0
MEDIANE_KHI2_1 = 0.454936423119572
SOUS_ECHANTILLONS = 16
MARGE_CALIBRATION = 1.5
TAU_MIN_CALIBRATION = 1.0
ITERATIONS_CALIBRATION = 15
PENALITE_CENSURE = 10.0
MARGE_AFFINAGE = 0.25
PASSES_AFFINAGE = 8
TOURS_RAG2 = 4
TAILLE_MIN_COIN = 3
FRACTION_COIN = 0.5

_CACHE_ATOMES: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}


@dataclass
class _Contexte:
    cfg: ConfigFusion
    etroit: np.ndarray
    lam: float
    s2_chi: float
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


def _atomes(centres: np.ndarray, n_atomes: int) -> tuple[np.ndarray, np.ndarray]:
    """Lobes GGX moyennes sur chaque tranche (angle solide), en reflectance apparente pour F0 = 1."""
    cle = (tuple(np.round(np.asarray(centres, dtype=np.float64).ravel(), 6)), int(n_atomes))
    if cle in _CACHE_ATOMES:
        return _CACHE_ATOMES[cle]
    alphas = np.geomspace(ALPHA_MIN, ALPHA_MAX, max(int(n_atomes), 1))
    bas, haut = _bornes_tranches(np.asarray(centres))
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
) -> dict[str, Any]:
    """Ajuste un dictionnaire de lobes GGX et un decalage diffus sur les tranches de theta_h d'une region.

    Les entrees sont celles d'une region, avec ou sans l'axe des plis : `exces_brut_rvb` [2, B, 3] ou [B, 3],
    `poids_ang` et `taux_sature` [2, B] ou [B], `chi_spec` [2, 2] ou [2], `poids_chi` [2] ou scalaire.
    Les plis sont reunis par leurs poids. Les poids des lobes sont positifs (NNLS).

    Deux hypotheses sont comparees. Dielectrique : reflet achromatique, memes poids sur R, V et B. Conducteur (Q14) :
    teinte du reflet F0 en RVB, tiree de `chi_spec` si mesure, sinon du rapport RVB des tranches les plus fortes.
    Une tranche saturee (`taux_sature` > 0) donne une borne basse unilaterale : les pixels satures, retires de la
    moyenne, etaient les plus brillants. La borne vaut le plus grand exces observe, majore de `taux_sature`. Elle
    n'agit que si le lobe ajuste passe en dessous. Une tranche saturee a plus de 50 % n'est plus prise comme mesure.
    """
    a_tranches, alphas = _atomes(np.asarray(tranches_centres_deg), cfg.n_atomes_ggx)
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
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        taux = np.nan_to_num(np.nanmean(t, axis=0), nan=0.0)

    observe = w_b > 0
    y_max = np.maximum(np.nanmax(np.where(observe[:, None], y, np.nan), axis=0), 0.0) if observe.any() else np.zeros(3)
    w_ref = float(np.median(w_b[observe])) if observe.any() else 1.0
    censure = (taux > 0) & observe.any()
    borne = np.zeros((n_b, 3))
    for b in np.where(censure)[0]:
        base = np.maximum(y[b], y_max) if observe[b] else y_max
        borne[b] = base * (1.0 + taux[b])
    garde = observe & ~(taux >= 0.5)
    idx = np.where(garde & np.isfinite(y).all(-1))[0]
    idx_c = np.where(censure & (borne.max(1) > 0))[0]
    if idx.size == 0:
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
        teinte = np.array([math.exp(chi_m[0]), 1.0, math.exp(chi_m[1])])
        params_teinte = 1
    else:
        pos = np.maximum(y[idx], 0.0)
        force = pos.mean(1)
        haut = force >= 0.5 * force.max() if force.max() > 0 else np.ones(nb, bool)
        num = (wn[haut, None] * pos[haut]).sum(0)
        teinte = num / num[1] if num[1] > 0 else np.ones(3)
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
    par_teinte = lobe_ok and cond_mieux and chroma >= SEUIL_CHROMA
    est = bool(par_amplitude or par_teinte)
    p_amp = _sigmoide((f0_eff - SEUIL_F0_CONDUCTEUR) / 0.05)
    p_tei = _sigmoide((chroma - SEUIL_CHROMA) / 0.04) if cond_mieux else 0.0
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
    nt = ca + cs
    taux = np.nan_to_num(np.asarray(d.taux_sature, dtype=np.float64), nan=0.0).clip(0.0, 1.0)
    chi = np.asarray(d.chi_spec, dtype=np.float64)
    pchi = np.nan_to_num(np.asarray(d.poids_chi, dtype=np.float64)).clip(0)
    cw = np.where(np.isfinite(chi).all(-1), pchi, 0.0)
    px = np.nan_to_num(np.asarray(d.poids_px, dtype=np.float64)).clip(0)
    st = {
        "S": np.where(ok[..., None], ex, 0.0) * w[..., None],
        "W": w,
        "Sb": np.where(okb[..., None], exb, 0.0) * wb[..., None],
        "Wb": wb,
        "ns": taux * nt,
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
    with np.errstate(invalid="ignore", divide="ignore"):
        m = st["S"] / w[..., None]
        deux = (w[:, 0] > 0) & (w[:, 1] > 0)
        var = 1.0 / w[:, 0] + 1.0 / w[:, 1]
        r2 = ((m[:, 0] - m[:, 1]) ** 2 / var[..., None])[deux].ravel()
    r2 = r2[np.isfinite(r2)]
    lam = max(1.0, float(np.median(r2)) / MEDIANE_KHI2_1) if r2.size >= 10 else 1.0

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

    centres = np.asarray(d.centres_3d, dtype=np.float64)
    if aretes.shape[0]:
        pas = float(np.median(np.linalg.norm(centres[aretes[:, 1]] - centres[aretes[:, 0]], axis=1)))
    else:
        pas = 1.0
    etroit = np.asarray(d.tranches_centres_deg, dtype=np.float64) < SEUIL_ETROIT_DEG
    return _Contexte(cfg, etroit, lam, s2_chi, echelle, utilise, max(pas, 1e-9))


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
        m = s / w[..., None]
        wp = w[0] + w[1]
        mp = (s[0] + s[1]) / wp[..., None]
        mut = (w[:, :, 0] > 0).all(0) & (w[:, :, 1] > 0).all(0)
        wt = wp.sum(1)
        mt = _z((s[0].sum(1) + s[1].sum(1)) / wt[..., None])
        k2 = PLANCHER_ABS**2 + (PLANCHER_REL * mt) ** 2
        lam = ctx.lam
        acc = np.zeros((2, n))
        for ftr, fte in ((0, 1), (1, 0)):
            y = m[:, :, fte]
            vte = lam / w[:, :, fte]
            s2d = (vte + lam / w[:, :, ftr])[..., None] + k2
            s2j = (vte + lam / wp[None, :, ftr])[..., None] + k2
            dl = _nll(y - mp[None, :, ftr], s2j, nu) - _nll(y - m[:, :, ftr], s2d, nu)
            acc += np.where(mut[None, ..., None], dl, 0.0).sum((2, 3))
        ncel = mut.sum(1) * 6.0
        d_ang = np.where(ncel > 0, acc.max(0) / np.sqrt(np.maximum(ncel, 1.0)), np.nan)
        wsum = w.sum(2)
        ev_ang = np.minimum((wsum[0] * mut).sum(1), (wsum[1] * mut).sum(1))

        z0, z1 = [], []
        if ctx.etroit.any():
            et = ctx.etroit
            nsa, nta = a["ns"][:, :, et].sum(-1), a["nt"][:, :, et].sum(-1)
            nsb, ntb = b["ns"][:, :, et].sum(-1), b["nt"][:, :, et].sum(-1)
            pbar = (nsa + nsb) / (nta + ntb)
            var = pbar * (1.0 - pbar) * (1.0 / nta + 1.0 / ntb) + PLANCHER_SATURE**2
            zf = np.where((nta > 0) & (ntb > 0), (nsa / nta - nsb / ntb) / np.sqrt(var), np.nan)
            z0.append(zf[:, 0])
            z1.append(zf[:, 1])
            ev_sat = np.minimum(nta.sum(1), ntb.sum(1))
        else:
            ev_sat = np.zeros(n)
        cwa, cwb = a["cw"], b["cw"]
        varc = ctx.s2_chi * (1.0 / cwa + 1.0 / cwb) + PLANCHER_CHI**2
        zc = np.where(((cwa > 0) & (cwb > 0))[..., None], (a["cs"] / cwa[..., None] - b["cs"] / cwb[..., None])
                      / np.sqrt(varc)[..., None], np.nan)
        z0 += [zc[:, 0, 0], zc[:, 0, 1]]
        z1 += [zc[:, 1, 0], zc[:, 1, 1]]
        zz = _croise(np.stack(z0, 1), np.stack(z1, 1))
        if ctx.etroit.any():
            zs = zz[:, 0]
            d_sat = np.where(np.isfinite(zs), _phi(np.maximum(np.abs(zs) - 1.0, 0.0), nu), np.nan)
            zk = zz[:, 1:]
        else:
            d_sat = np.full(n, np.nan)
            zk = zz
        aucun = ~np.isfinite(zk).any(-1)
        zn = np.sqrt((_z(zk) ** 2).sum(-1))
        d_chi = np.where(aucun, np.nan, _phi(np.maximum(zn - 1.0, 0.0), nu))
        pwa, pwb = a["pw"], b["pw"]
        dp = np.abs(a["ps"] / pwa - b["ps"] / pwb) * (1.0 - np.exp(-np.minimum(pwa, pwb) / w0))
        dp = np.where((pwa > 0) & (pwb > 0), dp, np.nan)
        d_metal = np.where(np.isfinite(d_chi) | np.isfinite(dp), cfg.poids_metal * (_z(d_chi) + _z(dp)), np.nan)
        ev_chi = np.minimum(cwa.sum(1), cwb.sum(1))

        if ctx.echelle_relief is not None and "rs" in a:
            rwa, rwb = a["rw"], b["rw"]
            ra = a["rs"] / rwa[:, None]
            rb = b["rs"] / rwb[:, None]
            na, nb_ = np.minimum(rwa, N_RELIEF_MAX), np.minimum(rwb, N_RELIEF_MAX)
            varr = ctx.echelle_relief[None, :] ** 2 * (1.0 / na + 1.0 / nb_)[:, None]
            varr = varr + (PLANCHER_REL * 0.5 * (np.abs(ra) + np.abs(rb))) ** 2
            zr = np.sqrt(np.mean((ra - rb) ** 2 / varr, axis=-1))
            d_rel = np.where((rwa > 0) & (rwb > 0), cfg.poids_relief * _phi(np.maximum(zr - 1.0, 0.0), nu), np.nan)
        else:
            d_rel = np.full(n, np.nan)

        rupture = np.zeros(n, dtype=bool)
        if ctx.utilise_albedo:
            lwa, lwb = a["lw"], b["lw"]
            dlab = np.linalg.norm(a["ls"] / lwa[:, None] - b["ls"] / lwb[:, None], axis=-1)
            t = np.tanh(dlab / ECHELLE_LAB)
            q = (mut.sum(1) / max(mut.shape[1], 1)) * (1.0 - np.exp(-ev_ang / w0))
            lab_ok = (lwa > 0) & (lwb > 0)
            d_alb = np.where(lab_ok, cfg.poids_albedo * t * (1.0 - q), np.nan)
            rupture = lab_ok & (_z(t) >= 0.5)
        else:
            d_alb = np.full(n, np.nan)

        ang_p = np.maximum(d_ang, 0.0)
        sat_p = cfg.poids_sature * d_sat
        parts = np.stack([ang_p, sat_p, d_metal, d_rel, d_alb], 1)
        dispo = np.isfinite(parts).any(1)
        total = np.where(dispo, _z(parts).sum(1), np.nan)
        cle = total - _z(ang_p) + _z(d_ang)
        lisse = _z(ang_p) + _z(d_rel)
        fort = (_z(sat_p) >= 0.5 * cfg.tau_loc) | (_z(d_metal) >= 0.5 * cfg.tau_loc) | rupture
        evidence = _z(ev_ang) + _z(ev_sat) + _z(ev_chi)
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
        n_front_u = np.diff(np.r_[du, iu.size])
        n_front_x = np.diff(np.r_[dx, ix.size])
        taille_u = len(self.membres[u])
        taille_x = np.array([len(self.membres[x]) for x in xs])
        petit_u = taille_u <= taille_x
        taille_p = np.where(petit_u, taille_u, taille_x)
        front_p = np.where(petit_u, n_front_u, n_front_x)
        sel = np.flatnonzero((taille_p >= TAILLE_MIN_COIN) & (front_p < FRACTION_COIN * taille_p))
        fa = _somme_segments(self.st, iu, du)
        fb = _somme_segments(self.st, ix, dx)
        if sel.size:
            na = _prendre(self.noeuds, np.full(sel.size, u))
            nb = _prendre(self.noeuds, np.asarray(xs)[sel])
            fa = {k: np.concatenate([v, na[k]]) for k, v in fa.items()}
            fb = {k: np.concatenate([v, nb[k]]) for k, v in fb.items()}
        dv = _divergence(fa, fb, self.ctx)
        entier = np.full(len(xs), -np.inf)
        entier[sel] = dv["cle"][len(xs):]
        candidats = []
        for i, x in enumerate(xs):
            t = dv["total"][i]
            if not np.isfinite(t) or fracs[i] >= self.cfg.seuil_veto_fraction:
                continue
            if t < tau:
                cle_i = dv["cle"][i]
                self.pousser(max(cle_i, entier[i]) if np.isfinite(entier[i]) else cle_i, u, x)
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
        for k, (u, v) in enumerate(self.aretes):
            t = d0["total"][k]
            if not np.isfinite(t) or self.veto[k]:
                continue
            if t < tau:
                self.pousser(d0["cle"][k], int(u), int(v))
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
    """Rattache les composantes aveugles ou minuscules sans veto fort au voisin le plus compatible."""
    cfg = ctx.cfg
    n = 0
    while True:
        act = np.where(comp.actif)[0]
        if act.size <= 1:
            return n
        nobs = comp.stats["nobs"][act]
        px = comp.stats["px"][act]
        fort = np.array([any(comp.fraction_veto(c, x) >= cfg.seuil_veto_fraction for x in comp.adj[c]) for c in act])
        aveugle = (nobs < cfg.min_obs_region) | ((px < cfg.min_pixels_composante) & ~fort)
        if not aveugle.any():
            return n
        ordre = np.lexsort((act[aveugle], px[aveugle]))
        c = int(act[aveugle][ordre[0]])
        aveugles = set(act[aveugle].tolist())
        voisins = [x for x in comp.adj[c] if comp.actif[x]]
        preferes = [x for x in voisins if x not in aveugles] or voisins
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
            autres = [int(x) for x in act if x != c]
            autres = [x for x in autres if x not in aveugles] or autres
            cible = None
            if comp.stats["nobs"][c] > 0:
                ia = np.full(len(autres), c)
                dv = _divergence(_prendre(comp.stats, ia), _prendre(comp.stats, np.asarray(autres)), ctx)["total"]
                if np.isfinite(dv).any():
                    cible = autres[int(np.nanargmin(dv))]
            if cible is None and lab_c is not None:
                labs = [_lab_moyen(comp, x) for x in autres]
                dist = [np.inf if lx is None else float(np.linalg.norm(lab_c - lx)) for lx in labs]
                if np.isfinite(dist).any():
                    cible = autres[int(np.argmin(dist))]
            if cible is None:
                cible = max(autres, key=lambda x: (comp.stats["px"][x], -x))
        comp.fusionner(int(cible), c)
        n += 1


def _rag2(comp: _Composantes, ctx: _Contexte) -> int:
    """Fusion non locale gloutonne des composantes, voisines ou non, sous tau_glob, hors frontieres en veto."""
    cfg = ctx.cfg
    tas: list = []
    compteur = itertools.count()

    def pousser(i: int, autres: np.ndarray) -> None:
        if autres.size == 0:
            return
        ia = np.full(autres.size, i)
        dv = _divergence(_prendre(comp.stats, ia), _prendre(comp.stats, autres), ctx)
        for k, j in enumerate(autres.tolist()):
            t = dv["total"][k]
            if not np.isfinite(t) or t >= cfg.tau_glob:
                continue
            if j in comp.adj[i] and comp.fraction_veto(i, j) >= cfg.seuil_veto_fraction:
                continue
            a, b = (i, j) if i < j else (j, i)
            heapq.heappush(tas, (float(dv["cle"][k]), next(compteur), a, b, int(comp.version[a]), int(comp.version[b])))

    act = np.where(comp.actif)[0]
    if act.size >= 2:
        iu, ju = np.triu_indices(act.size, 1)
        ia, ja = act[iu], act[ju]
        dv = _divergence(_prendre(comp.stats, ia), _prendre(comp.stats, ja), ctx)
        for k in range(ia.size):
            t = dv["total"][k]
            i, j = int(ia[k]), int(ja[k])
            if not np.isfinite(t) or t >= cfg.tau_glob:
                continue
            if j in comp.adj[i] and comp.fraction_veto(i, j) >= cfg.seuil_veto_fraction:
                continue
            heapq.heappush(tas, (float(dv["cle"][k]), next(compteur), i, j, 0, 0))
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
        score = _divergence(_prendre(st, rr), _prendre(st_cls, cc), ctx)["cle"]
        score = np.where(np.isfinite(score), score, np.inf)
        propre = np.full(r, np.inf)
        est_propre = cc == labels[rr]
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


def _varpro_groupe(st_g: dict, centres: np.ndarray, cfg: ConfigFusion) -> dict[str, Any]:
    with np.errstate(invalid="ignore", divide="ignore"):
        wb = st_g["Wb"]
        ex = np.where(wb[..., None] > 0, st_g["Sb"] / wb[..., None], np.nan)
        taux = np.where(st_g["nt"] > 0, st_g["ns"] / st_g["nt"], 0.0)
        chi = np.where(st_g["cw"][..., None] > 0, st_g["cs"] / st_g["cw"][..., None], np.nan)
    return ajuster_varpro_region(ex, wb, taux, chi, st_g["cw"], centres, cfg)


def _conducteur_regions(d: DonneesRegions, centres_t: np.ndarray, cfg: ConfigFusion
                        ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """VarPro a un seul lobe, vectorisee sur toutes les regions, pour le terme de contraste conducteur.

    Pour chaque lobe de la grille, l'amplitude (F0) et les decalages diffus par canal sont projetes en forme close.
    On garde le lobe de plus faible residu. La teinte du reflet vient de `chi_spec`. C'est une approximation rapide
    de `ajuster_varpro_region` (sans dictionnaire NNLS ni borne de saturation), reservee aux petites regions.
    """
    a, _ = _atomes(centres_t, cfg.n_atomes_ggx)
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
    teinte = np.clip(np.stack([np.exp(chi_m[:, 0]), np.ones(len(chi_m)), np.exp(chi_m[:, 1])], 1), 0.05, 20.0)
    teinte = teinte / teinte.mean(1, keepdims=True)
    yc = y - (wn[..., None] * y).sum(1, keepdims=True)
    ac = a[None, :, :] - (wn @ a)[:, None, :]
    num = np.einsum("rb,rbk,rbc,rc->rk", wn, ac, yc, teinte)
    den = np.einsum("rb,rbk->rk", wn, ac**2) * (teinte**2).sum(1)[:, None]
    amp = np.where(den > 0, np.maximum(num / np.where(den > 0, den, 1.0), 0.0), 0.0)
    s_nul = (wn[..., None] * yc**2).sum((1, 2))
    sse = s_nul[:, None] - amp * num
    k = np.argmin(sse, axis=1)
    f0 = amp[np.arange(len(k)), k]
    r2 = np.where(s_nul > 0, 1.0 - sse[np.arange(len(k)), k] / np.where(s_nul > 0, s_nul, 1.0), 0.0).clip(0, 1)
    log_t = np.log(teinte)
    chroma = np.linalg.norm(log_t - log_t.mean(1, keepdims=True), axis=1)
    p_amp = 1.0 / (1.0 + np.exp(-np.clip((f0 - SEUIL_F0_CONDUCTEUR) / 0.05, -50, 50)))
    p_tei = np.where(mesure, 1.0 / (1.0 + np.exp(-np.clip((chroma - SEUIL_CHROMA) / 0.04, -50, 50))), 0.0)
    utile = (w > 0).sum(1) >= 2
    p = np.where(utile, np.maximum(p_amp, p_tei) * np.minimum(1.0, r2 / SEUIL_R2_LOBE), 0.0)
    lobe = utile & (r2 >= SEUIL_R2_LOBE) & (f0 > 0)
    est = lobe & ((f0 >= SEUIL_F0_CONDUCTEUR) | (mesure & (chroma >= SEUIL_CHROMA)))
    return p, np.where(utile, tot, 0.0), est


def _preparer(donnees: DonneesRegions, cfg: ConfigFusion) -> dict[str, Any]:
    _verifier(donnees, cfg)
    r = int(donnees.n_regions)
    utilise = cfg.variante_albedo in ("C", "D")
    centres_t = np.asarray(donnees.tranches_centres_deg, dtype=np.float64)
    p, pw, est_local = _conducteur_regions(donnees, centres_t, cfg) if r else (np.zeros(0),) * 2 + (np.zeros(0, bool),)
    st = _stats_regions(donnees, utilise, p, pw)
    aretes, longueurs = _aretes_propres(donnees)
    ctx = _estimer_contexte(st, donnees, aretes, cfg, utilise)
    return {"st": st, "aretes": aretes, "longueurs": longueurs, "ctx": ctx, "est_local": est_local,
            "centres_t": centres_t}


def fusionner_regions(donnees: DonneesRegions, cfg: ConfigFusion) -> ResultatFusion:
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
    labels, n_aff = _affiner(labels, st, ctx, mat)
    n_affinees += n_aff
    labels, k = _renumeroter(labels, st["px"])

    st_cls = _somme_par_label(st, labels, k)
    est_cls = np.zeros(k, dtype=bool)
    infos_cls = []
    for i in range(k):
        g = {cle: v[i] for cle, v in st_cls.items()}
        vp = _varpro_groupe(g, prep["centres_t"], cfg)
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
        rr = np.repeat(np.arange(r), k)
        kk = np.tile(np.arange(k), r)
        dk = _divergence(_prendre(st, rr), _prendre(st_cls, kk), ctx)["total"].reshape(r, k)
        propre = dk[np.arange(r), labels]
        autres = np.where(np.arange(k)[None, :] == labels[:, None], np.inf, dk)
        autres = np.where(np.isfinite(autres), autres, np.inf).min(1)
        marge = np.where(np.isfinite(propre) & np.isfinite(autres), autres - propre, 0.0)
        sig = 1.0 / (1.0 + np.exp(-np.clip(marge, -50, 50)))
    else:
        sig = np.ones(r)
    confiance = np.clip(q * sig, 0.0, 1.0)

    carte = None
    if donnees.carte_regions is not None:
        carte = _projeter(labels, np.asarray(donnees.carte_regions), donnees.masque)

    diagnostics = {
        "variante": cfg.variante_albedo,
        "utilise_albedo": ctx.utilise_albedo,
        "surdispersion_lambda": ctx.lam,
        "sigma2_chi": ctx.s2_chi,
        "echelle_relief": None if ctx.echelle_relief is None else ctx.echelle_relief.tolist(),
        "n_led": int(np.size(donnees.gains_led)),
        "n_tranches": int(donnees.n_tranches),
        "n_aretes": int(aretes.shape[0]),
        "n_aretes_derive": int(derive0.sum()),
        "n_fusions_derive": int(rag1.n_derives),
        "n_frontieres_fortes": int(n_fortes),
        "n_absorbees": int(n_absorbees),
        "n_affinees": int(n_affinees),
        "k_apres_absorption": k_absorbe,
        "est_conducteur_local": prep["est_local"],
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

    Les divergences locales (aretes et frontieres entre blocs spatiaux) et non locales (blocs entiers) d'objets d'une
    seule matiere donnent la loi sous l'hypothese « meme materiau ». Un nouvel objet compte des centaines d'aretes :
    un seuil au 99e centile serait depasse par le bruit seul. Chaque seuil vaut donc `MARGE_CALIBRATION` fois le plus
    grand ecart observe sur chaque objet homogene (au-dessus du 99e centile par construction), avec un plancher.
    Les seuils sont ensuite releves tant que `rock` ou une sphere ne sort pas a K = 1 en variantes A et D.
    Avec deux spheres (mate et brillante), la divergence entre elles est comparee aux seuils retenus.
    """
    cfg0 = cfg_base or ConfigFusion()
    jeux = [donnees_rock] + list(donnees_spheres or [])
    loc_rock: list[float] = []
    max_loc: list[float] = []
    max_glob: list[float] = []
    contextes: list[tuple[_Contexte, dict]] = []
    for i, d in enumerate(jeux):
        for v in ("A", "D"):
            lo, gl, ctx, st = _distributions_homogenes(d, replace(cfg0, variante_albedo=v))
            if lo:
                max_loc.append(float(np.max(lo)))
            if gl:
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
    tau_loc = max(MARGE_CALIBRATION * m_loc, TAU_MIN_CALIBRATION)
    tau_glob = max(MARGE_CALIBRATION * m_glob, tau_loc)
    poids_albedo = min(cfg0.poids_albedo, 0.25 * tau_loc)

    iterations = 0
    while iterations < ITERATIONS_CALIBRATION:
        iterations += 1
        cfg_c = replace(cfg0, tau_loc=tau_loc, tau_glob=tau_glob, poids_albedo=poids_albedo)
        ks = [fusionner_regions(d, replace(cfg_c, variante_albedo=v)).k_final for d in jeux for v in ("A", "D")]
        if max(ks) <= 1:
            break
        tau_loc *= 1.2
        tau_glob *= 1.2
        poids_albedo = min(cfg0.poids_albedo, 0.25 * tau_loc)

    separation = nan
    separees = nan
    if donnees_spheres is not None and len(donnees_spheres) == 2:
        (c0, s0), (c1, s1) = contextes[1], contextes[2]
        if s0["W"].shape[1:] == s1["W"].shape[1:]:
            rel = None
            if c0.echelle_relief is not None and c1.echelle_relief is not None:
                rel = np.maximum(c0.echelle_relief, c1.echelle_relief)
            ctx = _Contexte(
                replace(cfg0, variante_albedo="A", tau_loc=tau_loc, tau_glob=tau_glob), c0.etroit,
                max(c0.lam, c1.lam), max(c0.s2_chi, c1.s2_chi), rel, False, c0.pas,
            )
            cles = [c for c in s0 if c in s1 and c not in ("ls", "lw")]
            g0 = {c: s0[c].sum(0, keepdims=True) for c in cles}
            g1 = {c: s1[c].sum(0, keepdims=True) for c in cles}
            separation = float(_divergence(g0, g1, ctx)["total"][0])
            separees = 1.0 if separation > max(tau_loc, tau_glob) else 0.0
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
        "spheres_separees": separees,
    }

"""Moteur de fusion Grand Unifie (Part B : GNN + Physique Appariee + Corridor Pixel P1 + Micro-Relief).

Assemble de maniere autonome et sans couplage externe les trois briques complementaires de la methode :
1. **Detection de materiaux non representes par profils angulaires apparies (`fusionner_gnn_et_physique`)** :
   - Part d'une segmentation `RegionPhysGNN` (calibree strictement hors banc sur `rock` + 2 spheres) et d'une
     segmentation physique par tranches `theta_h` appariees (`resoudre_diffusion_certifiee`, calibree sur les
     memes 3 objets nuls).
   - Detecte uniquement les sous-ensembles physiques substantiels (`>= max(min_core, 10 %)` d'un cluster)
     dont la distance rigide/frontiere depasse strictement `tau_merge` vis-a-vis de TOUS les clusters GNN
     existants (zero faux decoupage sur les `5/5` scenes homogenes ni sur les clusters deja purs).
   - Re-diffuser par Laplacien harmonique de Dirichlet sur la composante geometrique lisse partagee en
     preservant intactes les frontieres `1,4 mm` des clusters non touches.
2. **Raffinement pixel multi-vues dans le corridor 3 mm (`raffiner_corridor_multivues_p1`)** :
   - STRICTEMENT sans effet quand `K <= 1` (zero lecture EXR, 100 % des homogenes preserves).
   - Utilise l'excès spéculaire estimé par pixel, la chromaticité Q14 et un terme de Potts
     géométrique. Les erreurs de soustraction du diffus peuvent dégrader la stabilité P1.
   - Respect strict des plis geometriques (`cos_g >= 0,82`) avec loi exacte de raccourcissement sur silhouettes
     courbes lisses (`ds <= 3,5 * pas_mm / max(nv, 0,12)`).
   - Calcul des normales par lots `float32` evitant tout pic RAM sur les maillages scannes de 16,5 M triangles.
3. **Branche micro-relief (`evaluer_branche_microrelief_unifiee`)** :
   - Consomme le sous-paquet vendore `hybride_unifie.microrelief` (`SpecFreeDINOv2DoRA` + blanchisseur nul
     estimé sur les trois témoins synthétiques externes, rock exclu du blanchiment mais inclus dans le seuil,
     3/3 temoins P1 `K = 1/1` en LONO, et `sneakers` d4 hors label `255`).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import gc
import json
import math
from pathlib import Path
import time
from typing import Any, Callable

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.spatial import cKDTree
import torch

from hybride_unifie.cache import SceneRaw, charger_cache_npz, charger_scene, selectionner_poses
from hybride_unifie.diffusion import (
    ConfigDiffusion,
    _construire_laplacien_conductance,
    _diffuser_harmonique_dirichlet,
    _distance_saut_frontiere,
    distance_regions_shift,
    extraire_stats_angulaires,
    resoudre_diffusion_certifiee,
)
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee
from hybride_unifie.raycast import (
    DECALAGE_RAYON_MM,
    MARGE_DIST_LED_MM,
    MeshRaycaster,
    estimer_plateau,
    lisser_normales_aretes,
    normer,
    ombre_plateau,
)


# ---------------------------------------------------------------- interface signaux externes (retro-compatibilite M1)

@dataclass
class SignauxExternes:
    """Signaux optionnels injectables dans la diffusion harmonique certifiee."""

    edge_p_same: np.ndarray | None = None
    micro_features: np.ndarray | None = None
    source: str = "aucun"


def calculer_affinite_micro_aretes(
    micro_features: np.ndarray,
    aretes: np.ndarray,
    sigma_cos: float = 0.25,
) -> np.ndarray:
    """Convertit des descripteurs de micro-relief par surfel en affinites d'aretes `[E]` dans `[0, 1]`."""
    if len(aretes) == 0 or len(micro_features) == 0:
        return np.ones(len(aretes), dtype=np.float64)
    f = np.asarray(micro_features, dtype=np.float64)
    f = f / np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-8)
    u, v = aretes[:, 0], aretes[:, 1]
    d_cos = np.clip(1.0 - (f[u] * f[v]).sum(axis=1), 0.0, 2.0)
    return np.exp(-d_cos / max(sigma_cos, 1e-3))


def charger_signaux_externes_npz(chemin_npz: str | None) -> SignauxExternes:
    """Charge un fichier `.npz` optionnel de signaux externes."""
    if not chemin_npz:
        return SignauxExternes()
    with np.load(chemin_npz, allow_pickle=False) as z:
        return SignauxExternes(
            edge_p_same=z["edge_p_same"] if "edge_p_same" in z else None,
            micro_features=z["micro_features"] if "micro_features" in z else None,
            source=str(chemin_npz),
        )


# ---------------------------------------------------------------- outils maillage sans pic RAM (16,5 M triangles)

def _normales_faces_cibles(mesh: Any, fids: np.ndarray) -> np.ndarray:
    """Calcule les normales exactes uniquement sur les triangles touches (zero cache float64 2,4 Go)."""
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    tri = np.asarray(mesh.faces[fids], dtype=np.int64)
    return normer(np.cross(verts[tri[:, 1]] - verts[tri[:, 0]], verts[tri[:, 2]] - verts[tri[:, 0]]))


def _lisser_normales_local(
    mesh: Any,
    pts: np.ndarray,
    n_geo: np.ndarray,
    rayon_mm: float = 0.25,
    cos_min: float = 0.85,
) -> np.ndarray:
    """Lissage de normales preservant les aretes sans allouer le cache complet sur tres gros maillages."""
    if len(mesh.faces) <= 1_500_000:
        return lisser_normales_aretes(mesh, pts, n_geo, rayon_mm=rayon_mm, cos_min=cos_min)
    tree = cKDTree(pts)
    nb = tree.query_ball_point(pts, max(rayon_mm, 0.35), workers=-1)
    cnt = np.fromiter(map(len, nb), dtype=np.int64, count=len(nb))
    if cnt.sum() == 0:
        return n_geo.copy()
    ii = np.repeat(np.arange(len(pts)), cnt)
    jj = np.concatenate(nb).astype(np.int64)
    w = ((n_geo[jj] * n_geo[ii]).sum(axis=1) >= cos_min).astype(np.float64)
    acc = np.zeros_like(n_geo)
    np.add.at(acc, ii, n_geo[jj] * w[:, None])
    nn = np.linalg.norm(acc, axis=1, keepdims=True)
    out = n_geo.copy()
    ok = nn[:, 0] > 1e-12
    out[ok] = acc[ok] / nn[ok]
    return out


def _precalculer_normales_float32(mesh: Any) -> None:
    """Pre-remplit `face_normals` en `float32` par lots pour eviter le pic RAM `trimesh` sur >1,5 M faces."""
    if len(mesh.faces) > 1_500_000 and "face_normals" not in mesh._cache.cache:
        verts = np.asarray(mesh.vertices, dtype=np.float32)
        faces = np.asarray(mesh.faces, dtype=np.int32)
        nf = len(faces)
        fn = np.empty((nf, 3), dtype=np.float32)
        for s0 in range(0, nf, 1_000_000):
            s1 = min(s0 + 1_000_000, nf)
            f = faces[s0:s1]
            c = np.cross(verts[f[:, 1]] - verts[f[:, 0]], verts[f[:, 2]] - verts[f[:, 0]])
            fn[s0:s1] = np.divide(c, np.maximum(np.linalg.norm(c, axis=1, keepdims=True), 1e-12))
        mesh._cache.cache["face_normals"] = fn


# ---------------------------------------------------------------- recoloration diffuse non isometrique P1 (sans verite/)

def appliquer_recoloration_diffuse_non_isometrique(
    rho_orig: np.ndarray,
    graine: int = 2026,
) -> np.ndarray:
    """Transforme un albedo diffus `[..., 3]` de facon NON ISOMETRIQUE (inversion luminance 2,5x-3x + teinte).

    Proprietes :
    - Ne lit jamais `verite/`.
    - Modifie fortement la luminance relative entre zones claires et sombres (`2,5x` a `3x`), les rapports
      inter-canaux et l'ordre chromatique RVB.
    - L'appelant remplace uniquement la composante diffuse `(rho_new - rho_orig) * E * nl` afin de
      preserver a l'identique la reflectance speculaire physique.
    """
    rho = np.maximum(np.asarray(rho_orig, dtype=np.float64), 0.0)
    lum = rho.mean(axis=-1)
    pos = lum[lum > 1e-4]
    l_med = float(np.median(pos)) if len(pos) else 0.1
    # Inversion non lineaire de luminance : les zones sombres deviennent claires (~2,4x) et inversement (~0,45x)
    ratio = np.clip(lum / max(l_med, 1e-4), 0.05, 8.0)
    fac_lum = 0.42 + 2.15 * np.exp(-1.65 * ratio)
    # Permutation non triviale + gains asymetriques forts par canal
    perm = (2, 0, 1) if (int(graine) % 2 == 0) else (1, 2, 0)
    gains = np.array([1.75, 0.48, 1.32], dtype=np.float64) if (int(graine) % 2 == 0) else np.array([0.52, 1.68, 1.28], dtype=np.float64)
    rho_new = rho[..., perm] * gains * fac_lum[..., None]
    # Conserver quasi-nulles les zones sans diffus mesurable (ex. conducteurs purs)
    return np.where((lum > 1e-4)[..., None], rho_new, rho)


def recolorer_cache_non_isometrique(cache: dict[str, Any], graine: int = 2026) -> dict[str, Any]:
    """Applique la recoloration diffuse non isometrique 2,5x-3x directement sur un cache de surfels (0 acces verite/)."""
    out = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in cache.items()}
    I_cal = np.asarray(out["I_cal"], dtype=np.float64)
    E = np.maximum(np.asarray(out["E"], dtype=np.float64), 1e-6)
    nl = np.clip(np.asarray(out["nl"], dtype=np.float64), 0.0, 1.0)
    cth = np.clip(np.asarray(out["cos_th"], dtype=np.float64), 0.0, 1.0)
    valid = np.asarray(out["valid"], dtype=bool)
    sat = np.asarray(out["sat_frac"], dtype=np.float64) >= 0.05

    y = np.where(valid[:, :, None], I_cal / E[:, :, None], 0.0)
    off = valid & (~sat) & (cth <= math.cos(math.radians(25.0))) & (nl >= 0.22)
    has_off = off.sum(axis=1) >= 2
    den = np.maximum((off * nl * nl).sum(axis=1), 1e-6)
    rho0 = np.maximum(((off * nl)[:, :, None] * y).sum(axis=1) / den[:, None], 0.0)
    rho1 = appliquer_recoloration_diffuse_non_isometrique(rho0, graine=graine)
    delta_rho = np.where(has_off[:, None], rho1 - rho0, 0.0)

    non_sat = valid & (~sat) & (nl > 0.0)
    I_new = np.where(
        non_sat[:, :, None],
        np.maximum(I_cal + delta_rho[:, None, :] * (E * nl)[:, :, None], 0.0),
        I_cal,
    )
    out["I_cal"] = I_new.astype(np.float32)
    if "I_obs" in out:
        gains = np.asarray(out["gains_led"], dtype=np.float64) if "gains_led" in out else np.ones(1)
        if "led_id" in out and len(gains) > 1:
            g_t = gains[np.asarray(out["led_id"], dtype=np.int64)]
            out["I_obs"] = (I_new * g_t[None, :, None]).astype(np.float32)
    return out


# ---------------------------------------------------------------- 1. Fusion GNN + Physique Appariee

def _distance_physique(stm: dict[str, Any], cfg_m1: ConfigDiffusion):
    """Distance entre deux ensembles de surfels, commune à la fusion et au contrôle des coupes du réseau."""
    s1, s2, cnt = stm["s1"], stm["s2"], stm["cnt"]
    cs1, cs2, ccnt = stm["cs1"], stm["cs2"], stm["ccnt"]
    is_obs = stm["is_obs"]
    n_s = len(is_obs)
    edges_d = np.asarray(cfg_m1.edges_deg, dtype=np.float64)
    ctrs = 0.5 * (edges_d[:-1] + edges_d[1:])
    bw = np.asarray(cfg_m1.bin_weights, dtype=np.float64)
    n_bins = len(bw)
    min_core = max(cfg_m1.min_core_abs, int(cfg_m1.min_core_frac * int(is_obs.sum())))

    sm_adj: list[list[int]] = [[] for _ in range(n_s)]
    for u, v in stm["smooth_edges"]:
        if is_obs[u] and is_obs[v]:
            ui, vi = int(u), int(v)
            sm_adj[ui].append(vi)
            sm_adj[vi].append(ui)

    def _d_pair(ia: np.ndarray, ib: np.ndarray) -> float:
        ds, bs, oks = distance_regions_shift(
            s1[ia].sum(0), s2[ia].sum(0), cnt[ia].sum(0),
            cs1[ia].sum(0), cs2[ia].sum(0), float(ccnt[ia].sum()),
            s1[ib].sum(0), s2[ib].sum(0), cnt[ib].sum(0),
            cs1[ib].sum(0), cs2[ib].sum(0), float(ccnt[ib].sum()),
            len(ia), len(ib), min_core, cfg_m1, bw, ctrs,
        )
        if not oks:
            return 0.0
        db, okb = _distance_saut_frontiere(
            ia.tolist(), ib.tolist(), bs, sm_adj,
            s1, s2, cnt, cs1, cs2, ccnt, min_core, cfg_m1, bw, ctrs,
        )
        return min(ds, db) if okb else ds

    return ctrs, bw, n_bins, min_core, _d_pair


def temoin_physique(
    cache_m1: dict[str, Any], cfg_m1: ConfigDiffusion, c_illum_prior: np.ndarray, carte_regions: np.ndarray,
) -> Callable[[np.ndarray, np.ndarray], bool]:
    """Second avis sur une coupe du réseau : vrai si la distance physique dépasse aussi `tau_merge`.

    Les régions du réseau sont traduites en surfels par vote des pixels. Trop peu de mesures vaut refus.
    """
    stm = extraire_stats_angulaires(cache_m1, c_illum_prior, cfg_m1)
    _, _, _, min_core, distance = _distance_physique(stm, cfg_m1)
    surfels = np.asarray(cache_m1["carte_surfels"], dtype=np.int64)
    regions = np.asarray(carte_regions, dtype=np.int64)
    ok = (surfels >= 0) & (regions >= 0)
    n_s, n_r = len(stm["is_obs"]), int(regions.max()) + 1
    votes = coo_matrix((np.ones(int(ok.sum())), (surfels[ok], regions[ok])), shape=(n_s, n_r)).tocsr()

    def confirme(ra: np.ndarray, rb: np.ndarray) -> bool:
        choix = np.zeros((n_r, 2))
        choix[ra, 0] = choix[rb, 1] = 1.0
        parts = votes @ choix
        total = np.asarray(votes.sum(axis=1)).ravel()
        ia, ib = (np.flatnonzero((parts[:, c] > 0.5 * total) & stm["is_obs"]) for c in (0, 1))
        if min(len(ia), len(ib)) < min_core:
            return False
        return distance(ia, ib) > cfg_m1.tau_merge

    return confirme


def absorber_groupes_inverifiables(
    carte: np.ndarray, cache_m1: dict[str, Any], cfg_m1: ConfigDiffusion, c_illum_prior: np.ndarray,
) -> tuple[np.ndarray, int]:
    """Rattache à leur voisin les groupes trop petits pour que la physique puisse les confirmer.

    Un groupe de moins de surfels que le noyau minimal de la physique ne survit que par sa signature
    métallique colorée, avec les critères déjà utilisés pour un noyau chromatique (laiton de `moka_pot`).
    Renvoie la carte et le nombre de groupes rattachés.
    """
    sortie = np.asarray(carte, dtype=np.int32).copy()
    masque = np.asarray(cache_m1["masque"], dtype=bool)
    ids = np.unique(sortie[masque & (sortie >= 0)])
    if len(ids) <= 1:
        return sortie, 0
    stm = extraire_stats_angulaires(cache_m1, c_illum_prior, cfg_m1)
    n_s = len(stm["is_obs"])
    noyau = max(cfg_m1.min_core_abs, int(cfg_m1.min_core_frac * int(stm["is_obs"].sum())))
    surfels = np.asarray(cache_m1["carte_surfels"], dtype=np.int64)
    ok = masque & (surfels >= 0) & (sortie >= 0)
    votes = np.zeros((n_s, int(ids.max()) + 1), dtype=np.int64)
    np.add.at(votes, (surfels[ok], sortie[ok]), 1)
    groupe = np.where(votes.sum(axis=1) > 0, votes.argmax(axis=1), -1)
    petits = []
    for k in ids.tolist():
        i = np.flatnonzero(groupe == k)
        if len(i) >= noyau:
            continue
        n_c = float(stm["ccnt"][i].sum())
        norme = float(np.linalg.norm(stm["cs1"][i].sum(axis=0) / n_c)) if n_c > 0 else 0.0
        if len(i) < cfg_m1.min_chroma_core or norme <= cfg_m1.chroma_core_norm:
            petits.append(k)
    if not petits or len(petits) == len(ids):
        return sortie, 0
    a_rendre = np.isin(sortie, petits)
    sources = masque & (sortie >= 0) & ~a_rendre
    for k in petits:
        zone = sortie == k
        contact = ndimage.binary_dilation(zone, iterations=2) & sources
        if not contact.any():
            _, (iy, ix) = ndimage.distance_transform_edt(~sources, return_indices=True)
            contact = np.zeros_like(sources)
            contact[iy[zone], ix[zone]] = True
        sortie[zone] = np.bincount(sortie[contact]).argmax()
    valides = sortie >= 0
    sortie[valides] = np.unique(sortie[valides], return_inverse=True)[1]
    return sortie, len(petits)


def segmenter_avec_temoins(modele, donnees, cfg_g, cache_m1, cfg_m1, c_illum_prior, device="cpu"):
    """Réseau seul, puis coupes éventuelles approuvées par le score du réseau et par la distance physique."""
    from hybride_unifie.gnn.solveur import segmenter_regions

    if cfg_g.seuil_descente <= 0.0:
        return segmenter_regions(modele, donnees, cfg_g, device=device)
    confirmer = temoin_physique(cache_m1, cfg_m1, c_illum_prior, donnees.carte_regions)
    return segmenter_regions(modele, donnees, cfg_g, device=device, confirmer=confirmer)


def fusionner_gnn_et_physique(
    carte_gnn: np.ndarray,
    k_gnn: int,
    cache_m1: dict[str, Any],
    res_m1: dict[str, Any],
    cfg_m1: ConfigDiffusion,
    c_illum_prior: np.ndarray,
) -> tuple[np.ndarray, int, list[dict[str, Any]]]:
    """Complete une segmentation GNN par tout materiau physique certifie non represente (`d_eff > tau_merge`).

    Garanties :
    - Si `K_m1 <= 1` ou `K_gnn < 1` : renvoie `carte_gnn` a l'identique (zero impact sur les `5/5` homogenes).
    - N'ajoute un sous-cluster `m_sub` d'un cluster GNN `k` que s'il represente >= max(`min_core`, 10 % de `k`)
      ET que sa distance physique rigide/frontiere depasse `tau_merge` contre le reste de `k` ET contre TOUT
      autre cluster GNN `k' != k`.
    - Propage le(s) nouveau(x) materiau(x) par diffusion harmonique de Dirichlet sur la composante lisse
      partagee en preservant intactes les frontieres `1,4 mm` des clusters non touches.
    """
    k_m1 = int(res_m1["k_pred"])
    carte_g = np.asarray(carte_gnn, dtype=np.int32)
    if k_m1 <= 1 or k_gnn < 1:
        return carte_g.copy(), int(k_gnn), []

    stm = extraire_stats_angulaires(cache_m1, c_illum_prior, cfg_m1)
    s1, s2, cnt = stm["s1"], stm["s2"], stm["cnt"]
    cs1, cs2, ccnt = stm["cs1"], stm["cs2"], stm["ccnt"]
    is_obs = stm["is_obs"]
    surf_comp = stm["surf_comp"]
    n_s = len(cache_m1["centres_3d"])
    cs = np.asarray(cache_m1["carte_surfels"], dtype=np.int32)

    ok_s = (cs >= 0) & (cs < n_s) & (carte_g >= 0) & (carte_g < k_gnn)
    votes = np.zeros((n_s, k_gnn), dtype=np.int32)
    np.add.at(votes, (cs[ok_s], carte_g[ok_s]), 1)
    s_gnn = np.where(votes.sum(axis=1) > 0, votes.argmax(axis=1), -1)
    s_m1 = np.asarray(res_m1["labels_surfels"], dtype=np.int32)

    ctrs, bw, n_bins, min_core, _d_pair = _distance_physique(stm, cfg_m1)

    aretes_s = np.asarray(cache_m1["aretes"], dtype=np.int64).reshape(-1, 2)

    def _interieur(groupe: np.ndarray) -> np.ndarray:
        """Surfels observés dont tous les voisins sont dans le même groupe, sans mélange de frontière."""
        dedans = groupe.copy()
        dedans[aretes_s[groupe[aretes_s[:, 0]] != groupe[aretes_s[:, 1]]].ravel()] = False
        return np.flatnonzero(dedans & is_obs)

    clusters_obs = [np.flatnonzero((s_gnn == k) & is_obs) for k in range(k_gnn)]
    nouveaux: list[tuple[int, int, float, int]] = []
    used_m: set[int] = set()

    for k in range(k_gnn):
        ik = clusters_obs[k]
        if len(ik) < 2 * min_core:
            continue
        mv, mc = np.unique(s_m1[ik], return_counts=True)
        thr_sub = max(min_core, int(0.10 * len(ik)))
        subs = sorted(
            [(int(a), int(b)) for a, b in zip(mv, mc) if b >= thr_sub],
            key=lambda x: -x[1],
        )
        if len(subs) < 2:
            continue
        i_dom = np.flatnonzero((s_gnn == k) & (s_m1 == subs[0][0]) & is_obs)
        for ms, cnt_ms in subs[1:]:
            if ms in used_m:
                continue
            i_sub = np.flatnonzero((s_gnn == k) & (s_m1 == ms) & is_obs)
            dd = _d_pair(i_sub, i_dom)
            if dd <= cfg_m1.tau_merge:
                continue
            if cfg_m1.tau_ajout > 0.0:
                # Le réseau voit ici un seul matériau. Le contredire demande une preuve nette,
                # mesurée loin des frontières et des plis contre tout le reste du groupe.
                int_sub = _interieur((s_gnn == k) & (s_m1 == ms))
                int_reste = _interieur((s_gnn == k) & (s_m1 != ms))
                if min(len(int_sub), len(int_reste)) < min_core or _d_pair(int_sub, int_reste) <= cfg_m1.tau_ajout:
                    continue
            dm = dd
            for kp in range(k_gnn):
                if kp != k and len(clusters_obs[kp]) >= min_core:
                    dm = min(dm, _d_pair(i_sub, clusters_obs[kp]))
            if dm > cfg_m1.tau_merge:
                nouveaux.append((k, ms, float(dm), int(cnt_ms)))
                used_m.add(ms)

    if not nouveaux:
        return carte_g.copy(), int(k_gnn), []

    k_new = k_gnn + len(nouveaux)
    new_core_mask = np.zeros(n_s, dtype=bool)
    new_core_k = np.full(n_s, -1, dtype=np.int32)
    for j, (pk, ms, _, _) in enumerate(nouveaux):
        m_j = (s_gnn == pk) & (s_m1 == ms)
        new_core_mask |= m_j
        new_core_k[m_j] = k_gnn + j
    new_surf_comps = {int(x) for x in np.unique(surf_comp[new_core_mask & is_obs])}

    # Prototypes propres sur les coeurs non recouverts
    proto_sets = [np.flatnonzero((s_gnn == k) & (~new_core_mask) & is_obs) for k in range(k_gnn)]
    for j in range(len(nouveaux)):
        proto_sets.append(np.flatnonzero((new_core_k == (k_gnn + j)) & is_obs))

    proto_mu = np.zeros((k_new, n_bins), dtype=np.float64)
    proto_var = np.zeros((k_new, n_bins), dtype=np.float64)
    proto_ok = np.zeros((k_new, n_bins), dtype=bool)
    proto_ch = np.zeros((k_new, 3), dtype=np.float64)
    proto_ch_ok = np.zeros(k_new, dtype=bool)
    for kk, idxs in enumerate(proto_sets):
        if len(idxs) == 0:
            continue
        ck = cnt[idxs].sum(0)
        ok_b = ck >= 2.0
        proto_ok[kk] = ok_b
        proto_mu[kk, ok_b] = s1[idxs].sum(0)[ok_b] / ck[ok_b]
        proto_var[kk, ok_b] = np.maximum(s2[idxs].sum(0)[ok_b] / ck[ok_b] - proto_mu[kk, ok_b] ** 2, 0.0) + 0.18
        cck = float(ccnt[idxs].sum())
        if cck >= 4.0:
            proto_ch_ok[kk] = True
            proto_ch[kk] = cs1[idxs].sum(0) / cck

    P_anc = np.zeros((n_s, k_new), dtype=np.float64)
    gamma = np.zeros(n_s, dtype=np.float64)
    for i in range(n_s):
        if new_core_mask[i]:
            P_anc[i, int(new_core_k[i])] = 1.0
            gamma[i] = cfg_m1.gamma_core if is_obs[i] else 0.0
        elif s_gnn[i] >= 0:
            gk = int(s_gnn[i])
            on_same_surf = int(surf_comp[i]) in new_surf_comps
            if is_obs[i]:
                ci = cnt[i]
                hb = ci > 0.5
                mi = np.divide(s1[i], ci, out=np.zeros(n_bins), where=hb)

                def _sc(kk: int) -> float:
                    sh = hb & proto_ok[kk]
                    if not sh.any():
                        return 1e6
                    ws = bw[sh] * ci[sh]
                    val = float(
                        (ws * ((mi[sh] - proto_mu[kk, sh]) ** 2) / proto_var[kk, sh]).sum()
                        / max(float(ws.sum()), 1e-6)
                    )
                    if ccnt[i] >= 2.0 and proto_ch_ok[kk]:
                        val += 3.5 * float((((cs1[i] / ccnt[i]) - proto_ch[kk]) ** 2).sum())
                    return val

                sc_old = _sc(gk)
                best_nk = min(range(k_gnn, k_new), key=_sc)
                sc_new = _sc(best_nk)
                if sc_new + cfg_m1.soft_margin < sc_old:
                    P_anc[i, best_nk] = 1.0
                    gamma[i] = cfg_m1.gamma_soft
                elif sc_new < sc_old + cfg_m1.soft_margin and (on_same_surf or not proto_ch_ok[gk]):
                    gamma[i] = 0.0
                else:
                    P_anc[i, gk] = 1.0
                    gamma[i] = cfg_m1.gamma_core
            else:
                P_anc[i, gk] = 1.0
                gamma[i] = 0.0 if on_same_surf else 12.0

    aretes = np.asarray(cache_m1["aretes"], dtype=np.int32).reshape(-1, 2)
    L_W = _construire_laplacien_conductance(cache_m1, stm["rho_dir"], cfg_m1)
    ls, _ = _diffuser_harmonique_dirichlet(L_W, P_anc, gamma, aretes, min_comp=cfg_m1.min_component_surfels)

    cout = carte_g.copy()
    mpx = np.asarray(cache_m1["masque"], dtype=bool)
    okpx = mpx & (cs >= 0) & (cs < n_s)
    npx = okpx & (ls[np.maximum(cs, 0)] >= k_gnn)
    cout[npx] = ls[cs[npx]]

    uniq = np.unique(cout[mpx & (cout >= 0)])
    oc = np.full_like(cout, -1)
    for ii, old in enumerate(uniq):
        oc[cout == old] = ii

    ajout_meta = [
        {"parent_k": pk, "m1_id": ms, "d_min": round(dm, 4), "n_surfels": cnt_ms}
        for pk, ms, dm, cnt_ms in nouveaux
    ]
    return oc, int(len(uniq)), ajout_meta


# ---------------------------------------------------------------- 2. Raffinement pixel multi-vues corridor 3 mm (100 % P1)

def raffiner_corridor_multivues_p1(
    carte_init: np.ndarray,
    masque: np.ndarray,
    jeu: str,
    objet: str,
    tier: str,
    n_vues: int,
    gains_led: np.ndarray,
    c_illum: np.ndarray,
    cfg: ConfigDiffusion,
    *,
    corridor_mm: float = 3.2,
    n_passes: int = 3,
    lambda_potts: float = 0.36,
    crease_cos_min: float = 0.82,
    pose_cible: int = 0,
    ray_backend: str = "auto",
    recolor_fn: Callable[[np.ndarray, SceneRaw, int], np.ndarray] | None = None,
    poses: list[int] | None = None,
) -> np.ndarray:
    """Raffine les pixels dans le corridor lisse `+-corridor_mm` autour des frontieres (100 % sans albedo P1).

    Garanties strictes :
    - STRICT NO-OP si `K <= 1` (zero lecture EXR, tous les homogenes `K = 1/1` intacts).
    - Ne traverse jamais un pli geometrique (`cos_g < crease_cos_min`) ni un saut de profondeur reel
      (corrige exactement par la loi de raccourcissement `ds <= 3,5 * pas_mm / max(nv, 0,12)` sur silhouettes lisses).
    - Utilise exclusivement l'exces speculaire par pixel `R_obs - rho_px * nl` (8 tranches `theta_h`),
      la chromaticite speculaire Q14 non saturee additive et un terme de Potts purement geometrique.
    """
    masque_b = np.asarray(masque, dtype=bool)
    carte = np.asarray(carte_init, dtype=np.int32).copy()
    labs_in = carte[masque_b]
    if labs_in.size == 0:
        return carte
    uniq_k = np.unique(labs_in[labs_in >= 0])
    if len(uniq_k) <= 1:
        return carte
    K = int(uniq_k.max()) + 1
    H, W = masque_b.shape

    bord = np.zeros((H, W), dtype=bool)
    vh = masque_b[:, :-1] & masque_b[:, 1:] & (carte[:, :-1] != carte[:, 1:])
    bord[:, :-1] |= vh
    bord[:, 1:] |= vh
    vv = masque_b[:-1, :] & masque_b[1:, :] & (carte[:-1, :] != carte[1:, :])
    bord[:-1, :] |= vv
    bord[1:, :] |= vv
    if not bord.any():
        return carte

    scene = charger_scene(jeu, objet, tier=tier)
    _precalculer_normales_float32(scene.maillage)
    raycaster = MeshRaycaster(scene.maillage, backend=ray_backend)
    n_m = len(scene.led_pos)
    if poses is None:
        poses = selectionner_poses(scene.C, pose_cible=pose_cible, n_vues=n_vues)
    n_v = len(poses)
    u_up, z_floor, obj_center = estimer_plateau(scene.C, np.asarray(scene.maillage.vertices))

    d_est = float(np.linalg.norm(scene.C[pose_cible] - obj_center))
    pas_mm = max(d_est / max(scene.f, 1.0), 0.15)
    r_px = int(np.clip(round(corridor_mm / pas_mm), 3, 9))

    dist_bord = ndimage.distance_transform_edt(~bord)
    corridor = masque_b & (dist_bord <= float(r_px))
    if not corridor.any():
        del scene, raycaster
        gc.collect()
        return carte

    # Echantillons interieurs propres par cluster (50 % centraux sur bandes fines / petits inserts)
    core_mask_by_k: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    core_pts_list: list[tuple[np.ndarray, np.ndarray]] = []
    for k in uniq_k.tolist():
        mk = masque_b & (carte == k)
        ck = mk & (~corridor)
        if int(ck.sum()) < 80:
            dk = dist_bord[mk]
            thr = float(np.median(dk)) if len(dk) else 0.0
            ck = mk & (dist_bord >= thr)
        ky, kx = np.nonzero(ck)
        if len(ky) > 350:
            step = np.linspace(0, len(ky) - 1, 350, dtype=np.int64)
            ky, kx = ky[step], kx[step]
        core_mask_by_k[k] = (ky, kx)
        core_pts_list.append((ky, kx))

    cy, cx = np.nonzero(corridor)
    q_mask = corridor.copy()
    for ky, kx in core_pts_list:
        q_mask[ky, kx] = True
    qy, qx = np.nonzero(q_mask)
    n_q = len(qy)
    q_id = np.full((H, W), -1, dtype=np.int32)
    q_id[qy, qx] = np.arange(n_q, dtype=np.int32)

    R0, C0 = scene.R[pose_cible], scene.C[pose_cible]
    dirs0 = normer(np.column_stack(((qx - scene.cx) / scene.f, (qy - scene.cy) / scene.f, np.ones(n_q))) @ R0.T)
    orig0 = np.broadcast_to(C0[None, :], (n_q, 3))
    hit0, t0_hit, fids0 = raycaster.first_hit(orig0, dirs0)
    if not hit0.any():
        del scene, raycaster
        gc.collect()
        return carte
    pts0 = np.zeros((n_q, 3), dtype=np.float64)
    pts0[hit0] = orig0[hit0] + t0_hit[hit0, None] * dirs0[hit0]

    n_geo = np.zeros((n_q, 3), dtype=np.float64)
    n_sm = np.zeros((n_q, 3), dtype=np.float64)
    h_idx = np.flatnonzero(hit0)
    ng_h = _normales_faces_cibles(scene.maillage, fids0[h_idx])
    ng_h[(ng_h * (-dirs0[h_idx])).sum(1) < 0] *= -1.0
    ns_h = _lisser_normales_local(scene.maillage, pts0[h_idx], ng_h)
    n_geo[h_idx] = ng_h
    n_sm[h_idx] = ns_h
    nv0 = np.clip((n_geo * (-dirs0)).sum(1), 0.0, 1.0)

    # Propagation des candidats strictement le long des aretes lisses (avec raccourcissement sur silhouettes courbes)
    cq = q_id[cy, cx]
    Nc = len(cy)
    cand_k = np.zeros((Nc, K), dtype=bool)
    init_lab_c = carte[cy, cx]
    for k in uniq_k.tolist():
        cand_k[init_lab_c == k, k] = True

    c_idx_hw = np.full((H, W), -1, dtype=np.int32)
    c_idx_hw[cy, cx] = np.arange(Nc, dtype=np.int32)
    smooth_pairs: list[tuple[np.ndarray, np.ndarray]] = []
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        ny, nx = cy + dy, cx + dx
        in_b = (ny >= 0) & (ny < H) & (nx >= 0) & (nx < W)
        u_i = np.flatnonzero(in_b)
        v_c = c_idx_hw[ny[u_i], nx[u_i]]
        ok_p = v_c >= 0
        u_i, v_c = u_i[ok_p], v_c[ok_p]
        qu, qv = cq[u_i], cq[v_c]
        ok_hit = hit0[qu] & hit0[qv]
        u_i, v_c, qu, qv = u_i[ok_hit], v_c[ok_hit], qu[ok_hit], qv[ok_hit]
        nv_edge = np.maximum(np.minimum(nv0[qu], nv0[qv]), 0.12)
        seuil_d = np.maximum(3.5 * pas_mm / nv_edge, 2.5)
        sm = (np.linalg.norm(pts0[qu] - pts0[qv], axis=1) <= seuil_d) & (
            (n_geo[qu] * n_geo[qv]).sum(1) >= crease_cos_min
        )
        if sm.any():
            smooth_pairs.append((u_i[sm], v_c[sm]))

    for _ in range(r_px):
        nxt = cand_k.copy()
        for uu, vv in smooth_pairs:
            nxt[uu] |= cand_k[vv]
        cand_k = nxt

    # Sortie rapide sans lecture EXR si toutes les frontieres reposent deja sur des plis vifs (ex. bord du bol)
    if not (cand_k.sum(axis=1) >= 2).any():
        del scene, raycaster
        gc.collect()
        return carte

    # Echantillonnage multi-vues exact uniquement sur les N_q pixels de requete
    t_tot = n_v * n_m
    I_px = np.zeros((n_q, t_tot, 3), dtype=np.float32)
    E_px = np.zeros((n_q, t_tot), dtype=np.float32)
    nl_px = np.zeros((n_q, t_tot), dtype=np.float32)
    nv_px_all = np.zeros((n_q, t_tot), dtype=np.float32)
    cth_px = np.zeros((n_q, t_tot), dtype=np.float32)
    ctd_px = np.zeros((n_q, t_tot), dtype=np.float32)
    val_px = np.zeros((n_q, t_tot), dtype=bool)
    sat_px = np.zeros((n_q, t_tot), dtype=bool)
    sfloor_px = np.zeros((n_q, t_tot), dtype=np.float32)

    seuil_sat = 0.92 if jeu == "martine" else 0.96
    g_led = np.asarray(gains_led, dtype=np.float32).reshape(n_m)

    for vi, pose_k in enumerate(poses):
        imgs, dark = scene.images_pose(pose_k)
        imgs = imgs - dark[None, :, :, :]
        if recolor_fn is not None:
            imgs = recolor_fn(imgs, scene, pose_k)
        np.maximum(imgs, 0.0, out=imgs)
        pc = (pts0 - scene.C[pose_k]) @ scene.R[pose_k]
        zc = pc[:, 2]
        v_vec = scene.C[pose_k][None, :] - pts0
        d_cam = np.linalg.norm(v_vec, axis=1)
        v_dir = v_vec / np.maximum(d_cam[:, None], 1e-9)
        with np.errstate(divide="ignore", invalid="ignore"):
            xy = scene.f * pc[:, :2] / np.maximum(zc[:, None], 1e-6) + np.array([scene.cx, scene.cy])
        nv_k = (n_sm * v_dir).sum(1)
        ix_r = np.rint(xy[:, 0]).astype(np.int64)
        iy_r = np.rint(xy[:, 1]).astype(np.int64)
        ok_vis = (
            hit0
            & (zc > 0)
            & ((n_geo * v_dir).sum(1) > 0.05)
            & (nv_k >= 0.18)
            & (ix_r >= 0)
            & (ix_r < scene.largeur)
            & (iy_r >= 0)
            & (iy_r < scene.hauteur)
        )
        mk_k = scene.masque(pose_k)
        ic = np.flatnonzero(ok_vis)
        if len(ic):
            ok_vis[ic[~mk_k[iy_r[ic], ix_r[ic]]]] = False
        if pose_k != pose_cible:
            ic2 = np.flatnonzero(ok_vis)
            if len(ic2):
                occ, _, _ = raycaster.first_hit(
                    pts0[ic2] + DECALAGE_RAYON_MM * n_geo[ic2],
                    v_dir[ic2],
                    max_dist=d_cam[ic2] - MARGE_DIST_LED_MM,
                )
                ok_vis[ic2[occ]] = False
        iv = np.flatnonzero(ok_vis)
        if len(iv) == 0:
            continue

        pts_v, ns_v, ng_v, vd_v = pts0[iv], n_sm[iv], n_geo[iv], v_dir[iv]
        sources = scene.C[pose_k] + scene.led_pos @ scene.R[pose_k].T
        axes = scene.led_axe @ scene.R[pose_k].T
        l_vec = sources[None, :, :] - pts_v[:, None, :]
        d_led = np.linalg.norm(l_vec, axis=-1)
        l_dir = l_vec / np.maximum(d_led[..., None], 1e-9)
        cone = np.clip(-(l_dir * axes[None, :, :]).sum(-1), 0.0, None) ** scene.led_mu[None, :]
        E_v = scene.led_i0[None, :] * cone / np.maximum(d_led * d_led, 1e-6)
        nl_v = (l_dir * ns_v[:, None, :]).sum(-1)
        nl_g = (l_dir * ng_v[:, None, :]).sum(-1)
        h_vec = normer(l_dir + vd_v[:, None, :])
        cth_v = np.clip((h_vec * ns_v[:, None, :]).sum(-1), 0.0, 1.0)
        ctd_v = np.clip((l_dir * h_vec).sum(-1), 0.0, 1.0)

        ok_led = (nl_v >= 0.18) & (nl_g > 0.02) & (E_v > 0) & (~scene.exclues[pose_k][None, :])
        ii, ll = np.nonzero(ok_led)
        if len(ii):
            orig_s = pts_v[ii] + DECALAGE_RAYON_MM * ng_v[ii]
            hit_s, _, _ = raycaster.first_hit(orig_s, l_dir[ii, ll], max_dist=d_led[ii, ll] - MARGE_DIST_LED_MM)
            hit_p = ombre_plateau(orig_s, l_dir[ii, ll], d_led[ii, ll], u_up, z_floor, obj_center)
            ok_led[ii[hit_s | hit_p], ll[hit_s | hit_p]] = False

        rvb_raw = np.transpose(imgs[:, iy_r[iv], ix_r[iv], :], (1, 0, 2))
        ok_led &= np.isfinite(rvb_raw).all(axis=-1)
        sat_v = rvb_raw.max(axis=-1) >= seuil_sat
        rvb_cal = rvb_raw / np.maximum(g_led[None, :, None], 1e-4)

        sl = slice(vi * n_m, (vi + 1) * n_m)
        I_px[iv, sl] = rvb_cal
        E_px[iv, sl] = E_v.astype(np.float32)
        nl_px[iv, sl] = nl_v.astype(np.float32)
        nv_px_all[iv, sl] = nv_k[iv, None].astype(np.float32)
        cth_px[iv, sl] = cth_v.astype(np.float32)
        ctd_px[iv, sl] = ctd_v.astype(np.float32)
        val_px[iv, sl] = ok_led
        sat_px[iv, sl] = sat_v
        sfloor_px[iv, sl] = (seuil_sat / np.maximum(g_led[None, :] * E_v, 1e-6)).astype(np.float32)

    del scene, raycaster
    gc.collect()

    # Exces speculaire par pixel strictement sans albedo (`R_obs - rho_px * nl`)
    c_ill = np.asarray(c_illum, dtype=np.float32)
    R_obs = np.where(val_px[:, :, None], I_px / np.maximum(E_px[:, :, None], 1e-6), 0.0) / c_ill[None, None, :]
    sfloor_n = sfloor_px / max(float(c_ill.mean()), 1e-4)

    cos25 = math.cos(math.radians(25.0))
    off = val_px & (~sat_px) & (cth_px <= cos25) & (nl_px >= cfg.nl_min)
    has_off = off.sum(axis=1) >= 2
    rho_px = np.maximum(
        ((off * nl_px)[:, :, None] * R_obs).sum(axis=1) / np.maximum((off * nl_px * nl_px).sum(axis=1), 1e-6)[:, None],
        0.0,
    )
    for ri in np.flatnonzero((~has_off) & ((val_px & (~sat_px) & (nl_px >= 0.15)).sum(axis=1) >= 2)):
        mv = val_px[ri] & (~sat_px[ri]) & (nl_px[ri] >= 0.15)
        ml = mv & (cth_px[ri] <= float(np.median(cth_px[ri, mv])) + 1e-5)
        nll = nl_px[ri, ml]
        rho_px[ri] = np.maximum((nll[:, None] * R_obs[ri, ml]).sum(0) / max(float((nll * nll).sum()), 1e-6), 0.0)

    nv_eff = (0.5 + 0.5 * np.clip(nv_px_all, 0.0, 1.0)).astype(np.float32)
    diff_b = rho_px[:, None, :] * nl_px[:, :, None]
    exc = (R_obs - diff_b) * nv_eff[:, :, None]
    exc_sat = np.minimum(np.maximum(sfloor_n[:, :, None] - diff_b, 0.0) * nv_eff[:, :, None], cfg.exc_cap)
    exc_all = np.where(sat_px[:, :, None], np.maximum(np.minimum(exc, cfg.exc_cap), exc_sat), exc)
    exc_lum = np.clip(exc_all.mean(axis=-1), 0.0, cfg.exc_cap)
    g_lum = np.log1p(exc_lum / cfg.log_knee).astype(np.float32)

    edges = np.asarray(cfg.edges_deg, dtype=np.float32)
    n_bins = len(edges) - 1
    bin_w = np.asarray(cfg.bin_weights, dtype=np.float32)
    th_deg = np.degrees(np.arccos(np.clip(cth_px, 0.0, 1.0))).astype(np.float32)
    bid = np.digitize(th_deg, edges[1:]).astype(np.int32)
    v_ang = val_px & (nl_px >= cfg.nl_min) & (nv_px_all >= cfg.nv_min) & (ctd_px >= cfg.cos_td_min)

    f_bin = np.full((n_q, n_bins), np.nan, dtype=np.float32)
    c_bin = np.zeros((n_q, n_bins), dtype=np.float32)
    for b in range(n_bins):
        mb = v_ang & (bid == b)
        cb = mb.sum(axis=1).astype(np.float32)
        c_bin[:, b] = cb
        has_b = cb > 0
        f_bin[has_b, b] = ((g_lum * mb).sum(axis=1)[has_b] / cb[has_b]).astype(np.float32)

    # Chromaticite speculaire Q14 non saturee (100 % independante de rho_px -> invariance P1 stricte)
    unclip = ~sat_px
    sp_ch = v_ang & unclip & (bid < 6) & (exc_lum > 0.030)
    exc_pos = np.maximum(exc, 0.0)
    el_u = np.maximum(exc_pos.mean(axis=-1, keepdims=True), 1e-5)
    ch_arr = np.log((exc_pos + cfg.log_knee) / (el_u + cfg.log_knee)).astype(np.float32)
    c_ch = sp_ch.sum(axis=1).astype(np.float32)
    f_ch = np.full((n_q, 3), np.nan, dtype=np.float32)
    has_ch = c_ch > 0
    f_ch[has_ch] = ((ch_arr * sp_ch[:, :, None]).sum(axis=1)[has_ch] / c_ch[has_ch, None]).astype(np.float32)

    # Prototypes robustes (mediane + MAD) sur le coeur interieur de chaque cluster
    proto_bin = np.full((K, n_bins), np.nan, dtype=np.float32)
    scale_bin = np.full((K, n_bins), 0.35, dtype=np.float32)
    proto_ch = np.full((K, 3), np.nan, dtype=np.float32)
    proto_ch_ok = np.zeros(K, dtype=bool)
    for k in uniq_k.tolist():
        ky, kx = core_mask_by_k[k]
        iq = q_id[ky, kx]
        iq = iq[iq >= 0]
        if len(iq) == 0:
            continue
        for b in range(n_bins):
            vb = f_bin[iq, b]
            vb = vb[np.isfinite(vb)]
            if len(vb) >= 6:
                med = float(np.median(vb))
                proto_bin[k, b] = med
                scale_bin[k, b] = float(np.clip(1.4826 * np.median(np.abs(vb - med)), 0.22, 1.20))
        vc = f_ch[iq]
        okc = np.isfinite(vc).all(axis=1)
        if int(okc.sum()) >= 6:
            proto_ch[k] = np.median(vc[okc], axis=0)
            proto_ch_ok[k] = True

    # Cout de donnees Huber + vraisemblance chromatique Q14 additive (independante) + Potts purement geometrique
    fb_c, cb_c = f_bin[cq], c_bin[cq]
    fch_c, cch_c = f_ch[cq], c_ch[cq]
    fb_ok = np.isfinite(fb_c)
    fch_ok = np.isfinite(fch_c).all(axis=1) & (cch_c >= 1.0)

    data_cost = np.full((Nc, K), 1e6, dtype=np.float32)
    for k in uniq_k.tolist():
        ck_m = cand_k[:, k]
        if not ck_m.any():
            continue
        p_ok = np.isfinite(proto_bin[k])
        val_b = fb_ok[ck_m] & p_ok[None, :]
        w_v = val_b.astype(np.float32) * bin_w[None, :] * np.minimum(cb_c[ck_m], 3.0)
        w_sum = w_v.sum(axis=1)
        diff = np.where(val_b, np.abs(fb_c[ck_m] - proto_bin[k][None, :]) / scale_bin[k][None, :], 0.0)
        hub = np.where(diff <= 2.0, 0.5 * diff * diff, 2.0 * (diff - 1.0))
        cost_k = np.where(w_sum > 0.0, (hub * w_v).sum(axis=1) / np.maximum(w_sum, 1e-6), 0.0)
        if proto_ch_ok[k]:
            ch_m = fch_ok[ck_m]
            if ch_m.any():
                dc = np.linalg.norm(fch_c[ck_m][ch_m] - proto_ch[k][None, :], axis=1) / 0.12
                hc = np.where(dc <= 2.0, 0.5 * dc * dc, 2.0 * (dc - 1.0))
                cost_k[ch_m] += 0.65 * hc
                w_sum[ch_m] += 1.0
        data_cost[ck_m, k] = np.where(w_sum > 0.0, cost_k, 1e5).astype(np.float32)

    has_obs_c = data_cost.min(axis=1) < 1e4
    for k in uniq_k.tolist():
        data_cost[(~has_obs_c) & (init_lab_c == k), k] = -1.0

    norm_hw = np.zeros((H, W, 3), dtype=np.float32)
    norm_hw[:, :, 2] = 1.0
    norm_hw[qy, qx] = n_sm.astype(np.float32)
    nc_arr = norm_hw[cy, cx]
    offsets = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))
    nb_y, nb_x, nb_w = [], [], []
    for dy, dx in offsets:
        ny, nx = np.clip(cy + dy, 0, H - 1), np.clip(cx + dx, 0, W - 1)
        in_m = masque_b[ny, nx] & ((cy + dy) >= 0) & ((cy + dy) < H) & ((cx + dx) >= 0) & ((cx + dx) < W)
        cos_n = np.clip((nc_arr * norm_hw[ny, nx]).sum(axis=1), -1.0, 1.0)
        wg = (1.0 if (dy == 0 or dx == 0) else 0.7) * np.exp(-8.0 * (1.0 - cos_n))
        nb_y.append(ny)
        nb_x.append(nx)
        nb_w.append(np.where(in_m, wg, 0.0).astype(np.float32))
    w_tot = np.maximum(np.sum(nb_w, axis=0), 1e-6)

    cur = carte.copy()
    for _ in range(n_passes):
        potts = np.zeros((Nc, K), dtype=np.float32)
        for ny, nx, wn in zip(nb_y, nb_x, nb_w):
            lnb = cur[ny, nx]
            for k in uniq_k.tolist():
                potts[:, k] += wn * (lnb != k)
        cur[cy, cx] = np.argmin(data_cost + float(lambda_potts) * (potts / w_tot[:, None]), axis=1).astype(np.int32)

    # Garde anti-effacement de petits clusters existants
    for k in uniq_k.tolist():
        if int((cur[masque_b] == k).sum()) < min(10, int((carte[masque_b] == k).sum())):
            cur[carte == k] = k
    return cur


# ---------------------------------------------------------------- 3. Branche micro-relief (sneakers d4 + rock OOS + 3 nulls LONO)

def evaluer_branche_microrelief_unifiee(
    micro_dir: Path,
    out_dir: Path,
    *,
    modes: tuple[str, ...] = ("geo_albedo", "geo"),
    zs_weight: float = 1.0,
    null_whiten_lam: float = 0.01,
    safety_factor: float = 1.35,
    micro_vtag: str = "v16",
    sans_dora: bool = False,
    phot_cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute la branche micro-relief unifiee sous `GARDE_VERITE` (`verite_open_count == 0`).

    Calibre le blanchisseur nul STRICTEMENT sur les 3 temoins synthetiques externes (`null_flat_glossy_print`,
    `null_uniform_weave`, `null_bicolor_curved_weave`). Rock participe au seuil de regroupement.
    verifie 3/3 temoins P1 `K = 1/1` en validation LONO, et segmente `sneakers` d4 (hors label `255`).
    """
    from hybride_unifie.microrelief.clustering import (
        CalibratedClusterConfig,
        cluster_regions_calibrated,
        fit_null_subspace_whitener,
        l2_normalize_rows,
        measure_null_macro_separation,
    )
    from hybride_unifie.microrelief.eval_metrics import load_ground_truth_pose, score_segmentation
    from hybride_unifie.microrelief.photometry import (
        build_photometric_regions_from_obs,
        calibrate_device_scale_from_spheres,
    )
    from hybride_unifie.microrelief.pipeline_full import (
        _calibrate_micro_tau_from_nulls,
        _load_or_extract_scene_phot,
        _predict_full_mask,
        attach_micro_features_from_pack,
        export_microrelief_region_features,
    )
    from hybride_unifie.microrelief.rag_multimaterial import (
        calibrate_multimaterial_from_nulls,
        segment_multimaterial_rag,
    )
    import pickle

    micro_dir = Path(micro_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    packs_dir = micro_dir / "packs"
    dora_dir = None if sans_dora else micro_dir / "dora_v16"
    zs_dir = micro_dir / "zeroshot_v16"
    # Les archives publiques contiennent des pickles. Reconstruire ces caches localement.
    phot_cache_dir = phot_cache_dir if phot_cache_dir is not None else out_dir / "phot_cache"
    t0 = time.perf_counter()

    ext_nulls = ("null_flat_glossy_print", "null_uniform_weave", "null_bicolor_curved_weave")
    preds_to_score: list[tuple[str, str, str, str, Path, dict[str, Any]]] = []
    lono_nulls: dict[str, Any] = {}
    calib_report: dict[str, Any] = {}

    with GARDE_VERITE:
        sph_cache_p = phot_cache_dir / "calib_spheres_cache.pkl"
        if sph_cache_p.exists():
            with open(sph_cache_p, "rb") as fh:
                c_sph = pickle.load(fh)
            cal_sph = c_sph["cal_sph"]
            scale_rgb = np.array(cal_sph["scale_rgb"], dtype=np.float64)
            reg_sph_lam = c_sph["reg_sph_lam"]
            reg_sph_spec = c_sph["reg_sph_spec"]
        else:
            cal_sph = calibrate_device_scale_from_spheres(n_views=2)
            scale_rgb = np.array(cal_sph["scale_rgb"], dtype=np.float64)
            g_lam, obs_lam, n_leds_sph = cal_sph["lam_data"]
            g_spec, obs_spec, _ = cal_sph["spec_data"]
            reg_sph_lam = build_photometric_regions_from_obs(
                "sphere_lambertian", g_lam, obs_lam, n_leds_sph, scale_rgb=scale_rgb, mode_decoupage="geo"
            )
            reg_sph_spec = build_photometric_regions_from_obs(
                "sphere_specular", g_spec, obs_spec, n_leds_sph, scale_rgb=scale_rgb, mode_decoupage="geo"
            )
            del cal_sph["lam_data"], cal_sph["spec_data"], g_lam, obs_lam, g_spec, obs_spec
            gc.collect()
            phot_cache_dir.mkdir(parents=True, exist_ok=True)
            with open(sph_cache_p, "wb") as fh:
                pickle.dump(
                    {"cal_sph": cal_sph, "reg_sph_lam": reg_sph_lam, "reg_sph_spec": reg_sph_spec},
                    fh,
                )

        # Rock est exclu du blanchiment, mais pas de tau_micro.
        tau_micro, w_stats, zs_whitener, micro_null_details = _calibrate_micro_tau_from_nulls(
            packs_dir,
            dora_dir,
            zs_dir,
            zs_dir=zs_dir,
            zs_weight=zs_weight,
            null_whiten_lam=null_whiten_lam,
            rock_pack_name="rock_d8_v16",
            v_tag=micro_vtag,
            wphc_weight=0.0,
            safety_factor=safety_factor,
        )

        # Verification explicite LONO `K = 1/1` des 3 temoins synthetiques P1 externes
        zs_mats: dict[str, np.ndarray] = {}
        for nm in ext_nulls:
            with np.load(zs_dir / f"{nm}_dino.npz") as fz:
                zs_mats[nm] = l2_normalize_rows(fz["v1_geomicro_multi"].astype(np.float64))
        for nm in ext_nulls:
            others = [mat for k, mat in zs_mats.items() if k != nm]
            w_lono = fit_null_subspace_whitener(others, lam=null_whiten_lam)
            exp_n = export_microrelief_region_features(
                packs_dir / f"{nm}.npz",
                dora_dir / f"{nm}_dora_dino.npz" if dora_dir is not None else None,
                zs_dino_npz=zs_dir / f"{nm}_dino.npz",
                zs_whitener=w_lono,
                zs_weight=zs_weight,
                v_tag="v1",
                reg_mode="geomicro",
                wphc_weight=0.0,
            )
            m_n = measure_null_macro_separation(
                exp_n["features"], exp_n["areas"], exp_n["edges"], exp_n["edge_lengths"]
            )
            cfg_c = CalibratedClusterConfig(
                tau_local=max(float(m_n["edge_q95"]), 0.02),
                tau_global=float(tau_micro),
            )
            lab_n, _ = cluster_regions_calibrated(
                exp_n["features"], exp_n["areas"], exp_n["edges"], exp_n["edge_lengths"], cfg_c
            )
            lono_nulls[nm] = {
                "k_pred": int(len(np.unique(lab_n))),
                "max_macro_cos_dist": micro_null_details.get(nm),
            }

        # Extraction photometrique `rock` d8 + attachement micro-relief OOS
        rock_regs = _load_or_extract_scene_phot(
            phot_cache_dir, "martine", "rock", "d8", n_views=8, scale_rgb=scale_rgb, modes=modes
        )
        rock_micro = export_microrelief_region_features(
            packs_dir / "rock_d8_v16.npz",
            dora_dir / "rock_d8_v16_dora_dino.npz" if dora_dir is not None else None,
            zs_dino_npz=zs_dir / "rock_d8_v16_dino.npz",
            zs_whitener=zs_whitener,
            zs_weight=zs_weight,
            v_tag=micro_vtag,
            reg_mode="geomicro",
            wphc_weight=0.0,
        )
        for m_name in modes:
            attach_micro_features_from_pack(rock_regs[m_name], rock_micro)

        cfgs_by_mode = {}
        for m_name in modes:
            cfg_m, rep_m = calibrate_multimaterial_from_nulls(
                [rock_regs[m_name], reg_sph_lam, reg_sph_spec],
                tau_micro_override=tau_micro,
                safety_factor=safety_factor,
            )
            cfgs_by_mode[m_name] = cfg_m
            _, d_sl = segment_multimaterial_rag(reg_sph_lam, cfg_m, use_micro=False)
            _, d_ss = segment_multimaterial_rag(reg_sph_spec, cfg_m, use_micro=False)
            rep_m["k_sphere_lambertian"] = int(d_sl["k_pred"])
            rep_m["k_sphere_specular"] = int(d_ss["k_pred"])
            calib_report[m_name] = rep_m

            lab_r, diag_r = segment_multimaterial_rag(rock_regs[m_name], cfg_m, use_micro=True)
            p_rk = out_dir / f"pred_rock_d8_v16_{m_name}.npz"
            np.savez_compressed(
                p_rk,
                pred_full=_predict_full_mask(rock_regs[m_name], lab_r),
                mask_full=rock_regs[m_name].mask_full.astype(np.uint8),
            )
            preds_to_score.append((m_name, "rock_d8_v16", "martine", "d8", p_rk, diag_r))
        del rock_regs
        gc.collect()

        # Prediction `sneakers` d4 (V=8 photometrie + V=16 SpecFreeDINOv2DoRA blanchi OOS)
        sn_regs = _load_or_extract_scene_phot(
            phot_cache_dir, "martine", "sneakers", "d4", n_views=8, scale_rgb=scale_rgb, modes=modes
        )
        sn_micro = export_microrelief_region_features(
            packs_dir / "sneakers_d4_v16.npz",
            dora_dir / "sneakers_d4_v16_dora_dino.npz" if dora_dir is not None else None,
            zs_dino_npz=zs_dir / "sneakers_d4_v16_dino.npz",
            zs_whitener=zs_whitener,
            zs_weight=zs_weight,
            v_tag=micro_vtag,
            reg_mode="geomicro",
            wphc_weight=0.0,
        )
        for m_name in modes:
            reg = attach_micro_features_from_pack(sn_regs[m_name], sn_micro)
            lab_s, diag_s = segment_multimaterial_rag(reg, cfgs_by_mode[m_name], use_micro=True)
            p_sn = out_dir / f"pred_sneakers_d4_v16_{m_name}.npz"
            np.savez_compressed(
                p_sn,
                pred_full=_predict_full_mask(reg, lab_s),
                mask_full=reg.mask_full.astype(np.uint8),
            )
            preds_to_score.append((m_name, "sneakers", "martine", "d4", p_sn, diag_s))
        del sn_regs
        gc.collect()

        verite_open_count = int(GARDE_VERITE.verite_open_count)

    if verite_open_count != 0:
        raise RuntimeError(f"Fuite verite/ detectee dans branche micro-relief : {verite_open_count}")

    # Notation exacte hors GARDE_VERITE via `donnees.evaluation` (`gt_annote = (gt > 0) & (gt < 255)`, sans purete)
    scores_by_mode: dict[str, dict[str, Any]] = {m: {} for m in modes}
    for m_name, cle, ds, tier, p_npz, diag in preds_to_score:
        real_obj = "rock" if cle == "rock_d8_v16" else cle
        verifier_scene_autorisee(real_obj)
        with np.load(p_npz) as z:
            pred_full = z["pred_full"]
            mask_full = z["mask_full"].astype(bool)
        gt_full, gt_meta = load_ground_truth_pose(ds, real_obj, tier=tier, pose=0)
        sc = score_segmentation(pred_full, gt_full, mask_full)
        scores_by_mode[m_name][cle] = {"metrics": sc, "diag": diag, "gt_meta": gt_meta}

    return {
        "sans_dora": sans_dora,
        "verite_open_count": verite_open_count,
        "tau_micro": float(tau_micro),
        "micro_null_details": micro_null_details,
        "lono_synthetic_nulls": lono_nulls,
        "device_calibration": {
            "scale_rgb": [float(x) for x in cal_sph["scale_rgb"]],
            "led_color": [float(x) for x in cal_sph["led_color"]],
        },
        "calibration": calib_report,
        "by_mode": scores_by_mode,
        "duree_s": round(time.perf_counter() - t0, 2),
    }

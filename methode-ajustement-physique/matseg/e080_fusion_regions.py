"""E080. Harnais d'evaluation S30 pour la fusion de regions denses (variantes A, B, C, D et temoins).

Cinq sous-commandes strictement separees :
1. `calibrer` : calibre les seuils hors banc sur `martine/rock` d8 (et spheres si presentes localement).
2. `predire` : gele les cartes des variantes S30 (`A`, `B`, `C`, `D`) et des temoins (`constante`, `couleur`)
   sans jamais ouvrir `verite/` (garde runtime `sys.addaudithook`).
3. `noter` : evalue les cartes gelees avec `donnees.evaluation` et affiche le tableau recapitulatif.
4. `figures` : genere les planches diagnostiques PNG a 5 panneaux (`<sortie>/figures/<objet>_v<V>.png`).
5. `tout` : enchaine `calibrer`, `predire`, `noter` et `figures`.
"""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Sequence
from dataclasses import fields as dataclass_fields
import gc
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

from donnees import evaluation as eval_socle
from matseg.mesures import racine
from matseg.sources import BANC, assurer
from matseg.types_regions import (
    GARDE_VERITE,
    TRANCHES_DEFAUT,
    ConfigFusion,
    ConfigPhotometrie,
    DonneesRegions,
    ResultatFusion,
)

SORTIE_DEFAUT = Path("runs/E080")
VUES_DEFAUT: tuple[int, ...] = (1, 8)
VARIANTES_S30: tuple[str, ...] = ("A", "B", "C", "D")
TEMOINS: tuple[str, ...] = ("constante", "couleur")
MODE_DECOUPAGE_VARIANTE: dict[str, str] = {
    "A": "geo",
    "B": "geo_albedo",
    "C": "geo",
    "D": "geo_albedo",
}
ECHELLE_RVB_DEFAUT: tuple[float, float, float] | None = None
TRANCHES_E080: tuple[tuple[float, float], ...] = TRANCHES_DEFAUT

# Scenes gelees du protocole S30 / E080.
# `plate` et `straw_hat` sont strictement reserves a E082 et interdits ici.
SCENE_CALIB: tuple[str, str, str] = ("martine", "rock", "d8")
SCENES_EVAL: tuple[tuple[str, str, str], ...] = (
    (BANC, "s01_sphere_coupee", "d8"),
    (BANC, "s03_croisement", "d8"),
    (BANC, "s02c_bande", "d8"),
    (BANC, "s04_facettes", "d8"),
    (BANC, "s06a_reflets", "d8"),
    (BANC, "s06b_rugosite_variable", "d8"),
    (BANC, "s07_bol", "d8"),
    ("martine", "moka_pot", "d8"),
)
# Scenes d4 micro-relief optionnelles (selectionnees explicitement via `--scenes sneakers`)
SCENES_RELIEF: tuple[tuple[str, str, str], ...] = (
    ("martine", "sneakers", "d4"),
)
SCENES_INTERDITES: frozenset[str] = frozenset({"plate", "straw_hat"})
SCENES_HOMOGENES: frozenset[str] = frozenset({"s04_facettes", "s06b_rugosite_variable"})
SCENES_MULTI: frozenset[str] = frozenset({
    "s01_sphere_coupee",
    "s03_croisement",
    "s02c_bande",
    "s06a_reflets",
    "s07_bol",
    "moka_pot",
})
CLASSES_CLES: dict[str, dict[str, str]] = {
    "s02c_bande": {"2": "bande"},
    "s06a_reflets": {"4": "acier", "5": "or"},
    "moka_pot": {"1": "alu", "2": "plastique", "3": "laiton"},
}

K_MAX_COULEUR = 6
N_GRAINES_KM = 5
MAX_ITER_KM = 20

_CHAMPS_CONFIG_FUSION: frozenset[str] = frozenset(f.name for f in dataclass_fields(ConfigFusion))


# ---------------------------------------------------------------- imports differes des modules voisins

def extraire_regions_scene(
    jeu: str,
    objet: str,
    tier: str = "d8",
    n_vues: int = 8,
    pose_cible: int = 0,
    cfg: ConfigPhotometrie | None = None,
    cache_dir: Path | None = None,
) -> DonneesRegions:
    """Point d'entree differe vers `matseg.photometrie_dense.extraire_regions_scene`."""
    _verifier_scene_autorisee(objet)
    from matseg.photometrie_dense import extraire_regions_scene as _extraire

    return _extraire(
        jeu=jeu,
        objet=objet,
        tier=tier,
        n_vues=n_vues,
        pose_cible=pose_cible,
        cfg=cfg,
        cache_dir=cache_dir,
    )


def _extraire_modes_scene(
    jeu: str,
    objet: str,
    modes: Sequence[str],
    tier: str = "d8",
    n_vues: int = 8,
    pose_cible: int = 0,
    micro_pentes: bool = False,
    echelle_rvb: tuple[float, float, float] | None = None,
    cache_dir: Path | None = None,
) -> dict[str, DonneesRegions]:
    """Extrait tous les modes requis en une seule lecture EXR (ou via `extraire_regions_scene` si mocke en test)."""
    _verifier_scene_autorisee(objet)
    # Si extraire_regions_scene a ete remplace (tests monkeypatch), deleguer mode par mode
    if extraire_regions_scene.__module__ != __name__:
        out: dict[str, DonneesRegions] = {}
        for mode in modes:
            cfg_p = ConfigPhotometrie(
                mode_decoupage=mode,
                tranches_theta_h=TRANCHES_E080,
                calculer_micro_pentes=bool(micro_pentes),
                echelle_rvb=echelle_rvb,
            )
            out[mode] = extraire_regions_scene(
                jeu=jeu, objet=objet, tier=tier, n_vues=n_vues, pose_cible=pose_cible,
                cfg=cfg_p, cache_dir=cache_dir,
            )
        return out
    from matseg.photometrie_dense import extraire_regions_multi_modes

    cfgs = {
        mode: ConfigPhotometrie(
            mode_decoupage=mode,
            tranches_theta_h=TRANCHES_E080,
            calculer_micro_pentes=bool(micro_pentes),
            echelle_rvb=echelle_rvb,
        )
        for mode in modes
    }
    return extraire_regions_multi_modes(
        jeu=jeu, objet=objet, cfgs=cfgs, tier=tier, n_vues=n_vues, pose_cible=pose_cible, cache_dir=cache_dir,
    )
def fusionner_regions(donnees: DonneesRegions, cfg: ConfigFusion) -> ResultatFusion:
    """Point d'entree differe vers `matseg.fusion_rag_dense.fusionner_regions`."""
    from matseg.fusion_rag_dense import fusionner_regions as _fusionner

    return _fusionner(donnees, cfg)


def calibrer_seuils_hors_banc(
    donnees_rock: DonneesRegions,
    donnees_spheres: list[DonneesRegions] | None = None,
    cfg_base: ConfigFusion | None = None,
) -> dict[str, float]:
    """Point d'entree differe vers `matseg.fusion_rag_dense.calibrer_seuils_hors_banc`."""
    from matseg.fusion_rag_dense import calibrer_seuils_hors_banc as _calibrer

    return _calibrer(donnees_rock, donnees_spheres=donnees_spheres, cfg_base=cfg_base)


# ---------------------------------------------------------------- garde anti-fuite verite/ et JSON sur

_GARDE = GARDE_VERITE


def _nettoyer_json(obj: Any) -> Any:
    """Convertit recursivement les types numpy, Path et NaN/inf en types JSON stricts."""
    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, np.ndarray):
        if obj.size > 64:
            fini = np.isfinite(obj.astype(np.float64, copy=False))
            moy = float(np.mean(obj.astype(np.float64, copy=False)[fini])) if fini.any() else None
            return {"shape": list(obj.shape), "dtype": str(obj.dtype), "mean": moy}
        return _nettoyer_json(obj.tolist())
    if isinstance(obj, dict):
        return {str(k): _nettoyer_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_nettoyer_json(v) for v in obj]
    return str(obj)


def _ecrire_json_atomique(chemin: Path, payload: Any) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    propre = _nettoyer_json(payload)
    texte = json.dumps(propre, indent=2, allow_nan=False)
    tmp = chemin.with_name(f"{chemin.name}.{os.getpid()}.tmp")
    tmp.write_text(texte, encoding="utf-8")
    os.replace(tmp, chemin)


def _verifier_scene_autorisee(objet: str) -> None:
    if objet in SCENES_INTERDITES:
        raise ValueError(f"Scene interdite en E080 (reservee a E082) : {objet}")


def _valider_vues(vues: Sequence[int]) -> tuple[int, ...]:
    propres: list[int] = []
    for v in vues:
        vi = int(v)
        if vi <= 0:
            raise ValueError(f"Nombre de vues invalide : {v}. Attendu entier strictement positif.")
        if vi not in propres:
            propres.append(vi)
    if not propres:
        raise ValueError("Au moins un nombre de vues doit etre demande.")
    return tuple(propres)


def _valider_variantes(variantes: Sequence[str]) -> tuple[str, ...]:
    propres: list[str] = []
    for var in variantes:
        v = str(var).strip().upper()
        if v not in VARIANTES_S30:
            raise ValueError(f"Variante inconnue : {var}. Attendu parmi {VARIANTES_S30}.")
        if v not in propres:
            propres.append(v)
    if not propres:
        raise ValueError("Au moins une variante S30 doit etre demandee.")
    return tuple(propres)


def _modes_decoupage(decoupage_rvb: bool) -> dict[str, str]:
    """Seules B et D utilisent la couleur pour découper. A et C restent géométriques."""
    modes = MODE_DECOUPAGE_VARIANTE.copy()
    if decoupage_rvb:
        modes.update(B="geo_rvb", D="geo_rvb")
    return modes


def _selectionner_scenes(filtre: Sequence[str] | None) -> tuple[tuple[str, str, str], ...]:
    toutes = (SCENE_CALIB, *SCENES_EVAL)
    catalogue = (*toutes, *SCENES_RELIEF)
    for _, obj, _ in catalogue:
        _verifier_scene_autorisee(obj)
    if not filtre:
        return toutes
    par_nom = {obj: entry for entry in catalogue for obj in (entry[1],)}
    choisies: list[tuple[str, str, str]] = []
    for nom in filtre:
        _verifier_scene_autorisee(nom)
        if nom not in par_nom:
            raise ValueError(f"Scene inconnue pour E080 : {nom}. Disponibles : {sorted(par_nom)}")
        if par_nom[nom] not in choisies:
            choisies.append(par_nom[nom])
    return tuple(choisies)


# ---------------------------------------------------------------- temoin couleur (k-means calibre sur rock)

def _dist_manquantes(X: np.ndarray, centres: np.ndarray) -> np.ndarray:
    """Distance quadratique moyenne par dimension mutuellement observee `[N, K]`, `inf` si aucune."""
    obs_x = np.isfinite(X)
    obs_c = np.isfinite(centres)
    X0 = np.where(obs_x, X, 0.0)
    C0 = np.where(obs_c, centres, 0.0)
    commun = obs_x[:, None, :] & obs_c[None, :, :]
    n_comm = commun.sum(axis=-1)
    diff2 = ((X0[:, None, :] - C0[None, :, :]) ** 2) * commun
    return np.divide(
        diff2.sum(axis=-1),
        n_comm,
        out=np.full(n_comm.shape, np.inf, dtype=np.float64),
        where=n_comm > 0,
    )


def _kmeans_manquants_un_k(
    X: np.ndarray,
    poids: np.ndarray,
    k: int,
    n_graines: int = N_GRAINES_KM,
    max_iter: int = MAX_ITER_KM,
) -> tuple[np.ndarray, float]:
    """K-means pondere a valeurs manquantes, renvoie `(labels, D_k)`."""
    n, d = X.shape
    obs = np.isfinite(X).any(axis=1)
    if obs.sum() == 0:
        return np.zeros(n, dtype=np.int32), 0.0

    X_obs = X[obs]
    w_obs = np.maximum(np.asarray(poids[obs], dtype=np.float64), 1e-12)
    w_tot = float(w_obs.sum())
    n_obs = len(X_obs)

    if k <= 1 or n_obs <= 1:
        centre = np.full((1, d), np.nan, dtype=np.float64)
        for j in range(d):
            m = np.isfinite(X_obs[:, j])
            if m.any():
                centre[0, j] = float(np.sum(w_obs[m] * X_obs[m, j]) / np.sum(w_obs[m]))
        d2 = _dist_manquantes(X_obs, centre)[:, 0]
        ok = np.isfinite(d2)
        dist = float(np.sum(w_obs[ok] * d2[ok]) / max(w_tot, 1e-12)) if ok.any() else 0.0
        labels = np.full(n, -1, dtype=np.int32)
        labels[obs] = 0
        return labels, dist

    k_eff = min(k, n_obs)
    n_dims_obs = np.isfinite(X_obs).sum(axis=1)
    meilleur_d = float("inf")
    meilleur_lab = np.full(n_obs, -1, dtype=np.int32)

    for s in range(n_graines):
        rng = np.random.default_rng(8000 + 31 * k + s)
        complets = np.flatnonzero(n_dims_obs == n_dims_obs.max())
        p0 = w_obs[complets] / w_obs[complets].sum()
        idx_c = [int(rng.choice(complets, p=p0))]
        centres = np.empty((k_eff, d), dtype=np.float64)
        centres[0] = X_obs[idx_c[0]]
        for c in range(1, k_eff):
            d2_c = _dist_manquantes(X_obs, centres[:c]).min(axis=1)
            fin = np.isfinite(d2_c) & (d2_c > 0)
            if fin.any():
                prob = np.where(fin, w_obs * d2_c, 0.0)
                prob /= prob.sum()
                suiv = int(rng.choice(n_obs, p=prob))
            else:
                suiv = int(rng.integers(0, n_obs))
            idx_c.append(suiv)
            centres[c] = X_obs[suiv]

        lab = np.full(n_obs, -1, dtype=np.int32)
        for _ in range(max_iter):
            d2 = _dist_manquantes(X_obs, centres)
            dmin = d2.min(axis=1)
            nouv = np.where(np.isfinite(dmin), d2.argmin(axis=1), -1).astype(np.int32)
            if np.array_equal(nouv, lab):
                break
            lab = nouv
            for c in range(k_eff):
                sel = lab == c
                if not sel.any():
                    continue
                wc = w_obs[sel]
                Xc = X_obs[sel]
                for j in range(d):
                    mj = np.isfinite(Xc[:, j])
                    if mj.any():
                        centres[c, j] = float(np.sum(wc[mj] * Xc[mj, j]) / np.sum(wc[mj]))
                    else:
                        centres[c, j] = np.nan

        d2 = _dist_manquantes(X_obs, centres)
        dmin = d2.min(axis=1)
        val = np.isfinite(dmin)
        if not val.any():
            continue
        dist = float(np.sum(w_obs[val] * dmin[val]) / max(w_tot, 1e-12))
        if dist < meilleur_d:
            meilleur_d = dist
            meilleur_lab = np.where(val, d2.argmin(axis=1), -1).astype(np.int32)

    labels = np.full(n, -1, dtype=np.int32)
    labels[obs] = meilleur_lab
    return labels, meilleur_d


def courbe_distorsion_couleur(
    X: np.ndarray,
    poids: np.ndarray,
    k_max: int = K_MAX_COULEUR,
) -> tuple[list[float], list[np.ndarray]]:
    ds: list[float] = []
    labs: list[np.ndarray] = []
    for k in range(1, k_max + 1):
        lab, d_k = _kmeans_manquants_un_k(X, poids, k)
        ds.append(float(d_k))
        labs.append(lab)
    return ds, labs


def choisir_k_penalise(ds: list[float], labs: list[np.ndarray], lam: float) -> tuple[int, np.ndarray, list[float]]:
    """Minimise `J_K = D_K + lam * (K - 1)` avec bris d'egalite vers le plus petit K."""
    js = [float(ds[k - 1] + lam * (k - 1)) for k in range(1, len(ds) + 1)]
    k_opt = 1
    j_opt = js[0]
    for k in range(2, len(js) + 1):
        if js[k - 1] < j_opt - 1e-12:
            j_opt = js[k - 1]
            k_opt = k
    return k_opt, labs[k_opt - 1], js


def _propager_labels_regions(labels: np.ndarray, aretes: np.ndarray, centres_3d: np.ndarray) -> np.ndarray:
    """Propage les etiquettes valides (`>= 0`) aux regions sans couleur (`-1`) par BFS puis plus proche 3D."""
    out = labels.astype(np.int32).copy()
    etiquetes = out >= 0
    if not etiquetes.any():
        return np.zeros(len(out), dtype=np.int32)
    if etiquetes.all():
        return out

    n = len(out)
    adj: list[list[int]] = [[] for _ in range(n)]
    if len(aretes):
        for u, v in aretes:
            adj[int(u)].append(int(v))
            adj[int(v)].append(int(u))

    q: deque[int] = deque(np.flatnonzero(etiquetes).tolist())
    while q:
        u = q.popleft()
        lab_u = out[u]
        for v in adj[u]:
            if out[v] < 0:
                out[v] = lab_u
                q.append(v)

    restants = out < 0
    if restants.any():
        vus = np.flatnonzero(out >= 0)
        _, proche = cKDTree(centres_3d[vus]).query(centres_3d[restants])
        out[restants] = out[vus[proche]]
    return out


def _features_couleur(donnees: DonneesRegions) -> np.ndarray:
    """Extrait l'espace couleur unique CIELab pour le temoin couleur (sans melange Lab/RVB)."""
    if donnees.albedo_lab is None:
        raise ValueError("albedo_lab absent pour le temoin couleur")
    return np.asarray(donnees.albedo_lab, dtype=np.float64)


def _calibrer_lambda_couleur(donnees_rock: DonneesRegions) -> tuple[float, list[float]]:
    X = _features_couleur(donnees_rock)
    W = np.asarray(donnees_rock.poids_px, dtype=np.float64)
    ds, _ = courbe_distorsion_couleur(X, W, k_max=K_MAX_COULEUR)
    pentes = [max(0.0, ds[0] - ds[k - 1]) / (k - 1) for k in range(2, K_MAX_COULEUR + 1)]
    lam = float(max(1.10 * max(pentes), 1e-12)) if pentes else 1e-12
    return lam, ds


# ---------------------------------------------------------------- projection pixels et couverture Q16

def _assurer_couverture_masque(carte: np.ndarray, masque: np.ndarray) -> np.ndarray:
    """Garantit 100 % de couverture sur `masque` (`>= 0`) et `-1` hors masque (Q16)."""
    m = np.asarray(masque, dtype=bool)
    out = np.asarray(carte, dtype=np.int32).copy()
    if out.shape != m.shape:
        raise ValueError(f"Formes incompatibles entre carte {out.shape} et masque {m.shape}")
    out[~m] = -1
    manque = m & (out < 0)
    if manque.any():
        valides = m & (out >= 0)
        if valides.any():
            _, idx = ndimage.distance_transform_edt(~valides, return_indices=True)
            out[manque] = out[idx[0][manque], idx[1][manque]]
        else:
            out[m] = 0
    return out


def _projeter_valeurs_regions(
    valeurs: np.ndarray,
    carte_regions: np.ndarray | None,
    masque: np.ndarray,
    defaut: float | int,
    dtype: Any,
) -> np.ndarray:
    """Projette un vecteur par region `[R]` sur la grille image `[H, W]`."""
    m = np.asarray(masque, dtype=bool)
    h, w = m.shape
    if carte_regions is None:
        out = np.full((h, w), defaut, dtype=dtype)
        return out
    reg = np.asarray(carte_regions, dtype=np.int32)
    if reg.shape != (h, w):
        raise ValueError(f"Formes incompatibles entre carte_regions {reg.shape} et masque {m.shape}")
    out = np.full((h, w), defaut, dtype=dtype)
    val_arr = np.asarray(valeurs, dtype=dtype)
    if (reg >= 0).any() and int(reg.max()) >= len(val_arr):
        raise ValueError(f"Taille de valeurs ({len(val_arr)}) insuffisante pour carte_regions (max={int(reg.max())})")
    ok = m & (reg >= 0)
    if ok.any():
        out[ok] = val_arr[reg[ok]]
    return out


def _extraire_rgb_moy(donnees: DonneesRegions, masque: np.ndarray) -> np.ndarray:
    """Recupere l'image RGB moyenne depuis `donnees.rgb_moy`, `meta` ou `albedo_rvb`."""
    h, w = masque.shape
    if donnees.rgb_moy is not None:
        arr = np.asarray(donnees.rgb_moy, dtype=np.float32)
        if arr.shape == (h, w, 3):
            return arr
    meta_rgb = donnees.meta.get("rgb_moy") if isinstance(donnees.meta, dict) else None
    if meta_rgb is not None:
        arr = np.asarray(meta_rgb, dtype=np.float32)
        if arr.shape == (h, w, 3):
            return arr
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    if donnees.carte_regions is not None and donnees.albedo_rvb is not None and len(donnees.albedo_rvb) > 0:
        reg = np.asarray(donnees.carte_regions, dtype=np.int32)
        alb = np.nan_to_num(np.asarray(donnees.albedo_rvb, dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0)
        ok = masque & (reg >= 0) & (reg < len(alb))
        if ok.any():
            rgb[ok] = alb[reg[ok]]
    return rgb


def _construire_config_fusion(
    variante: str,
    seuils: dict[str, Any],
    device: str,
) -> tuple[ConfigFusion, list[str]]:
    kwargs: dict[str, Any] = {"variante_albedo": variante, "device": device}
    ignorees: list[str] = []
    for cle, val in seuils.items():
        if cle in _CHAMPS_CONFIG_FUSION and cle not in ("variante_albedo", "device"):
            if val is not None:
                kwargs[cle] = val
        elif cle not in ("variante_albedo", "device"):
            ignorees.append(str(cle))
    return ConfigFusion(**kwargs), sorted(ignorees)


# ---------------------------------------------------------------- metriques (notation seule)

def nmi_score(a: np.ndarray, b: np.ndarray) -> float:
    table, _, _ = eval_socle.contingence(a, b)
    n = float(table.sum())
    if n <= 0:
        return 0.0
    p_ij = table / n
    p_i = p_ij.sum(axis=1)
    p_j = p_ij.sum(axis=0)
    h_i = float(-np.sum(p_i[p_i > 0] * np.log(p_i[p_i > 0])))
    h_j = float(-np.sum(p_j[p_j > 0] * np.log(p_j[p_j > 0])))
    if h_i <= 1e-12 and h_j <= 1e-12:
        return 1.0
    if h_i <= 1e-12 or h_j <= 1e-12:
        return 0.0
    nz = p_ij > 0
    exp = np.outer(p_i, p_j)
    mi = float(np.sum(p_ij[nz] * np.log(p_ij[nz] / np.maximum(exp[nz], 1e-30))))
    return float(np.clip(2.0 * mi / (h_i + h_j), 0.0, 1.0))


def _sanitiser_f1(res: dict[str, Any]) -> dict[str, Any]:
    """Convertit les NaN de `donnees.evaluation.f1_frontieres` en `None` pour un JSON standard."""
    out: dict[str, Any] = {}
    for k, v in res.items():
        if isinstance(v, float) and math.isnan(v):
            out[k] = None
        else:
            out[k] = v
    return out


def conservation_decoupage(carte_reg: np.ndarray, gt: np.ndarray, garder: np.ndarray) -> dict[str, Any]:
    """Calcule `A_max` et l'IoU maximale recuperable exacte `IoU*_c` de chaque classe vraie."""
    r = carte_reg[garder].ravel()
    y = gt[garder].ravel()
    if r.size == 0:
        return {"a_max": 0.0, "n_regions": 0, "iou_etoile_par_classe": {}}
    table, _, classes = eval_socle.contingence(r, y)
    a_max = float(table.max(axis=1).sum() / table.sum())
    totaux_r = table.sum(axis=1)
    iou_etoile: dict[str, float] = {}
    for j, cls in enumerate(classes):
        t = table[:, j].astype(np.float64)
        T = float(t.sum())
        if T <= 0:
            iou_etoile[str(int(cls))] = 0.0
            continue
        f = (totaux_r - t).astype(np.float64)
        pos = t > 0
        tp, fp = t[pos], f[pos]
        ordre = np.argsort(-(tp / (tp + fp)))
        cum_t = np.cumsum(tp[ordre])
        cum_f = np.cumsum(fp[ordre])
        iou_etoile[str(int(cls))] = float(np.max(cum_t / (T + cum_f)))
    return {
        "a_max": a_max,
        "n_regions": int(len(np.unique(r))),
        "iou_etoile_par_classe": iou_etoile,
    }


def charger_verite_pose(
    jeu: str, objet: str, tier: str = "d8", pose: int = 0
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Lit `materiau.png` et `purete.png` de la pose cible (notation et figures uniquement)."""
    _verifier_scene_autorisee(objet)
    base = racine() / jeu / objet / "verite"
    candidats = [base / tier / f"pose_{pose:02d}", base / f"pose_{pose:02d}"]
    dossier = next((c for c in candidats if (c / "materiau.png").exists()), None)
    if dossier is None:
        try:
            assurer(jeu, objet, tier, verite=True)
        except Exception:
            pass
        dossier = next((c for c in candidats if (c / "materiau.png").exists()), None)
    if dossier is None:
        raise FileNotFoundError(f"Verite introuvable pour {jeu}/{objet} pose {pose} dans {base}")
    meta_v: dict[str, Any] = {"purete_presente": False, "materiaux_version": None}
    mat_json = base / "materiaux.json"
    if mat_json.is_file():
        info_m = json.loads(mat_json.read_text(encoding="utf-8"))
        version = info_m.get("version")
        meta_v["materiaux_version"] = version
        if jeu == "martine" and objet in SCENES_MULTI and version is not None and int(version) < 1:
            raise ValueError(f"Version materiaux.json < 1 pour {jeu}/{objet} : {version}")
    mat = np.asarray(Image.open(dossier / "materiau.png"))
    pur_path = dossier / "purete.png"
    if pur_path.exists():
        pur = np.asarray(Image.open(pur_path)) > 0
        meta_v["purete_presente"] = True
    else:
        pur = (mat > 0) & (mat < 255)
    return mat, pur, meta_v


# ---------------------------------------------------------------- etapes calibrer / predire / noter

def _spheres_disponibles_localement() -> bool:
    """Verifie sans telecharger si les deux spheres reduites d4 existent localement (P8, hors banc)."""
    if extraire_regions_scene.__module__ != __name__:
        return False
    if "MATERIALS_SEG_DATA" not in os.environ:
        return False
    base = Path(os.environ["MATERIALS_SEG_DATA"]) / "derived" / "spheres"
    return (base / "lambertian_d4" / "vue_00.npz").is_file() and (base / "specular_d4" / "vue_00.npz").is_file()


def calibrer(
    dossier: Path = SORTIE_DEFAUT,
    vues: Sequence[int] = VUES_DEFAUT,
    variantes: Sequence[str] = VARIANTES_S30,
    device: str = "cpu",
    cache_dir: Path | None = None,
    micro_pentes: bool = False,
    pose_cible: int = 0,
    echelle_rvb: tuple[float, float, float] | None = ECHELLE_RVB_DEFAUT,
    utiliser_spheres: bool = True,
    decoupage_rvb: bool = False,
) -> dict[str, Any]:
    """Calibre dynamiquement l'echelle P8 et les seuils hors banc sur `martine/rock` (+ spheres si disponibles)."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    vars_ok = _valider_variantes(variantes)
    vues_ok = _valider_vues(vues)
    modes = _modes_decoupage(decoupage_rvb)
    modes_requis = sorted({"geo", *(modes[v] for v in vars_ok)})

    t0 = time.perf_counter()
    jeu, objet, tier = SCENE_CALIB
    _verifier_scene_autorisee(objet)
    avec_spheres = bool(utiliser_spheres) and _spheres_disponibles_localement()

    with _GARDE:
        echelle_eff = echelle_rvb
        if echelle_eff is None and avec_spheres:
            from matseg.photometrie_dense import calibrer_echelle_spheres

            echelle_eff = calibrer_echelle_spheres(
                n_vues=min(4, max(vues_ok)), pose_cible=pose_cible, cache_dir=cache_dir
            )

        cal: dict[str, Any] = {
            "scene": f"{jeu}/{objet}",
            "tier": tier,
            "pose_cible": int(pose_cible),
            "vues": list(vues_ok),
            "variantes": list(vars_ok),
            "device": device,
            "micro_pentes": bool(micro_pentes),
            "decoupage_rvb": decoupage_rvb,
            "echelle_rvb": list(echelle_eff) if echelle_eff is not None else None,
            "spheres_utilisees": ["lambertian", "specular"] if avec_spheres else [],
            "seuils": {},
            "lambda_couleur": {},
            "distorsions_couleur_rock": {},
        }

        for v in vues_ok:
            sv = str(v)
            cal["seuils"][sv] = {}
            rock_par_mode = _extraire_modes_scene(
                jeu=jeu,
                objet=objet,
                modes=modes_requis,
                tier=tier,
                n_vues=v,
                pose_cible=pose_cible,
                micro_pentes=bool(micro_pentes),
                echelle_rvb=echelle_eff,
                cache_dir=cache_dir,
            )

            spheres_par_mode: dict[str, list[DonneesRegions]] | None = None
            if avec_spheres:
                from matseg.photometrie_dense import extraire_regions_sphere_multi_modes

                cfgs_sph = {
                    mode: ConfigPhotometrie(
                        mode_decoupage=mode,
                        tranches_theta_h=TRANCHES_E080,
                        calculer_micro_pentes=bool(micro_pentes),
                        echelle_rvb=echelle_eff,
                    )
                    for mode in modes_requis
                }
                s_lam = extraire_regions_sphere_multi_modes(
                    "lambertian", cfgs_sph, n_vues=v, pose_cible=pose_cible, cache_dir=cache_dir
                )
                s_spc = extraire_regions_sphere_multi_modes(
                    "specular", cfgs_sph, n_vues=v, pose_cible=pose_cible, cache_dir=cache_dir
                )
                spheres_par_mode = {mode: [s_lam[mode], s_spc[mode]] for mode in modes_requis}

            lam_c, ds_c = _calibrer_lambda_couleur(rock_par_mode["geo"])
            cal["lambda_couleur"][sv] = lam_c
            cal["distorsions_couleur_rock"][sv] = ds_c

            seuils_par_mode: dict[str, dict[str, Any]] = {}
            for mode in modes_requis:
                cfg_base = ConfigFusion(variante_albedo="A", device=device)
                seuils_bruts = calibrer_seuils_hors_banc(
                    rock_par_mode[mode],
                    donnees_spheres=spheres_par_mode[mode] if spheres_par_mode is not None else None,
                    cfg_base=cfg_base,
                )
                seuils_par_mode[mode] = _nettoyer_json(dict(seuils_bruts))

            for var in vars_ok:
                mode = modes[var]
                cal["seuils"][sv][var] = dict(seuils_par_mode[mode])

            del rock_par_mode, spheres_par_mode
            gc.collect()

    cal["verite_open_count"] = len(_GARDE.ouvertures)
    cal["duree_s"] = float(time.perf_counter() - t0)
    _ecrire_json_atomique(dossier / "calibration.json", cal)
    return cal


def predire(
    dossier: Path = SORTIE_DEFAUT,
    vues: Sequence[int] | None = None,
    variantes: Sequence[str] | None = None,
    scenes: Sequence[str] | None = None,
    device: str = "cpu",
    cache_dir: Path | None = None,
    micro_pentes: bool | None = None,
    pose_cible: int | None = None,
) -> dict[str, Any]:
    """Produit et gele les cartes de segmentation pour les variantes S30 et temoins sans lire `verite/`."""
    dossier = Path(dossier)
    cal = json.loads((dossier / "calibration.json").read_text(encoding="utf-8"))
    vues_ok = _valider_vues(vues if vues is not None else cal["vues"])
    vars_ok = _valider_variantes(variantes if variantes is not None else cal["variantes"])
    pose_cal = int(cal.get("pose_cible", 0))
    pose_eff = pose_cal if pose_cible is None else int(pose_cible)
    if pose_eff != pose_cal:
        raise ValueError(f"pose_cible ({pose_eff}) differente de calibration.json ({pose_cal})")
    mp_cal = bool(cal.get("micro_pentes", False))
    mp_eff = mp_cal if micro_pentes is None else bool(micro_pentes)
    if mp_eff != mp_cal:
        raise ValueError(f"micro_pentes ({mp_eff}) different de calibration.json ({mp_cal})")
    for v in vues_ok:
        sv = str(v)
        if sv not in cal.get("seuils", {}) or sv not in cal.get("lambda_couleur", {}):
            raise ValueError(f"Vue V={v} absente de calibration.json (disponibles: {sorted(cal.get('seuils', {}))})")
        for var in vars_ok:
            if var not in cal["seuils"][sv]:
                raise ValueError(f"Variante {var} absente pour V={v} dans calibration.json")

    echelle_cal = cal.get("echelle_rvb")
    echelle_rvb: tuple[float, float, float] | None = (
        tuple(float(x) for x in echelle_cal) if echelle_cal is not None else None
    )
    cibles = _selectionner_scenes(scenes)

    modes = _modes_decoupage(cal.get("decoupage_rvb", False))
    modes_requis = sorted({"geo", *(modes[v] for v in vars_ok)})

    dir_pred = dossier / "predictions"
    dir_pred.mkdir(parents=True, exist_ok=True)
    manifeste: dict[str, Any] = {
        "vues": list(vues_ok),
        "variantes": list(vars_ok),
        "temoins": list(TEMOINS),
        "device": device,
        "micro_pentes": mp_eff,
        "decoupage_rvb": cal.get("decoupage_rvb", False),
        "pose_cible": pose_eff,
        "echelle_rvb": list(echelle_rvb) if echelle_rvb is not None else None,
        "scenes": {},
        "verite_open_count": 0,
    }
    t_debut = time.perf_counter()

    with _GARDE:
        for jeu, objet, tier in cibles:
            _verifier_scene_autorisee(objet)
            t_sc = time.perf_counter()
            meta_scene: dict[str, Any] = {
                "jeu": jeu,
                "objet": objet,
                "tier": tier,
                "pose_cible": pose_eff,
                "vues": {},
            }

            for v in vues_ok:
                sv = str(v)
                donnees_par_mode = _extraire_modes_scene(
                    jeu=jeu,
                    objet=objet,
                    modes=modes_requis,
                    tier=tier,
                    n_vues=v,
                    pose_cible=pose_eff,
                    micro_pentes=mp_eff,
                    echelle_rvb=echelle_rvb,
                    cache_dir=cache_dir,
                )

                d_geo = donnees_par_mode["geo"]
                if d_geo.masque is None:
                    raise ValueError(f"DonneesRegions.masque absent pour {objet} v={v}")
                masque = np.asarray(d_geo.masque, dtype=bool)
                rgb_moy = _extraire_rgb_moy(d_geo, masque)

                npz_payload: dict[str, np.ndarray] = {
                    "masque": masque,
                    "rgb_moy": rgb_moy,
                }
                for mode, regions in donnees_par_mode.items():
                    if regions.carte_regions is not None:
                        npz_payload[f"reg_{mode}"] = np.asarray(regions.carte_regions, dtype=np.int32)

                diag: dict[str, Any] = {}

                # Temoin 1 : constante (classe 0 sur 100 % du masque)
                carte_const = np.where(masque, 0, -1).astype(np.int32)
                npz_payload["pred_constante"] = carte_const
                diag["constante"] = {"k_pred_total": 1}

                # Temoin 2 : couleur (k-means sur albedo_lab des regions geo, K calibre sur rock)
                X_c = _features_couleur(d_geo)
                W_c = np.asarray(d_geo.poids_px, dtype=np.float64)
                ds_c, labs_c = courbe_distorsion_couleur(X_c, W_c, k_max=K_MAX_COULEUR)
                lam_c = float(cal["lambda_couleur"][sv])
                k_c, lab_c_reg, js_c = choisir_k_penalise(ds_c, labs_c, lam_c)
                lab_c_prop = _propager_labels_regions(lab_c_reg, d_geo.aretes, d_geo.centres_3d)
                carte_c_brut = _projeter_valeurs_regions(lab_c_prop, d_geo.carte_regions, masque, -1, np.int32)
                carte_c = _assurer_couverture_masque(carte_c_brut, masque)
                npz_payload["pred_couleur"] = carte_c
                diag["couleur"] = {
                    "k_pred_total": int(len(np.unique(carte_c[masque]))) if masque.any() else 0,
                    "k_choisi": int(k_c),
                    "D_k": ds_c,
                    "J_k": js_c,
                }

                # Variantes S30 (A, B, C, D)
                for var in vars_ok:
                    mode = modes[var]
                    d_mode = donnees_par_mode[mode]
                    seuils_var = cal["seuils"][sv][var]
                    cfg_fus, cles_ignorees = _construire_config_fusion(var, seuils_var, device=device)
                    res = fusionner_regions(d_mode, cfg_fus)

                    if res.carte_labels is not None:
                        carte_var = _assurer_couverture_masque(res.carte_labels, masque)
                    else:
                        brute = _projeter_valeurs_regions(
                            res.labels_regions, d_mode.carte_regions, masque, -1, np.int32
                        )
                        carte_var = _assurer_couverture_masque(brute, masque)

                    conf_var = _projeter_valeurs_regions(
                        np.clip(np.asarray(res.confiance_regions, dtype=np.float32), 0.0, 1.0),
                        d_mode.carte_regions,
                        masque,
                        0.0,
                        np.float32,
                    )
                    conf_var[~masque] = 0.0

                    npz_payload[f"pred_{var}"] = carte_var
                    npz_payload[f"conf_{var}"] = conf_var
                    diag[var] = {
                        "mode_decoupage": mode,
                        "k_pred_total": int(len(np.unique(carte_var[masque]))) if masque.any() else 0,
                        "k_rag1": int(res.k_rag1),
                        "k_final": int(res.k_final),
                        "n_fusions_rag1": int(res.n_fusions_rag1),
                        "n_fusions_rag2": int(res.n_fusions_rag2),
                        "n_vetos": int(res.n_vetos),
                        "confiance_moy": float(np.nanmean(res.confiance_regions)) if len(res.confiance_regions) else 0.0,
                        "part_conducteur": float(np.mean(res.est_conducteur)) if len(res.est_conducteur) else 0.0,
                        "cles_seuils_ignorees": cles_ignorees,
                        "diagnostics": res.diagnostics,
                    }

                npz_path = dir_pred / f"{objet}_v{sv}.npz"
                np.savez_compressed(npz_path, **npz_payload)
                meta_scene["vues"][sv] = {
                    "fichier": str(npz_path.name),
                    "n_regions_geo": int(d_geo.n_regions),
                    f"n_regions_{modes['D']}": (
                        int(donnees_par_mode[modes["D"]].n_regions)
                        if modes["D"] in donnees_par_mode
                        else None
                    ),
                    "diag": diag,
                }
                del donnees_par_mode, npz_payload
                gc.collect()

            meta_scene["duree_s"] = float(time.perf_counter() - t_sc)
            manifeste["scenes"][objet] = meta_scene
            manifeste["verite_open_count"] = len(_GARDE.ouvertures)
            manifeste["duree_totale_s"] = float(time.perf_counter() - t_debut)
            _ecrire_json_atomique(dossier / "predictions_manifest.json", manifeste)
            resume_v = " | ".join(
                f"V{sv}:" + ",".join(
                    f"{var}={meta_scene['vues'][sv]['diag'][var]['k_pred_total']}" for var in vars_ok
                )
                for sv in meta_scene["vues"]
            )
            print(f"[predire] {objet} ({tier}) : {meta_scene['duree_s']:.1f} s | {resume_v}", flush=True)

    manifeste["verite_open_count"] = len(_GARDE.ouvertures)
    manifeste["duree_totale_s"] = float(time.perf_counter() - t_debut)
    _ecrire_json_atomique(dossier / "predictions_manifest.json", manifeste)
    return manifeste


def _moyenne_valides(valeurs: Sequence[float | None]) -> float | None:
    propres = [float(v) for v in valeurs if v is not None and not math.isnan(float(v))]
    return float(np.mean(propres)) if propres else None


def noter(dossier: Path = SORTIE_DEFAUT, pose_cible: int | None = None) -> dict[str, Any]:
    """Note les predictions gelees avec `donnees.evaluation` sans appliquer `purete` aux frontieres."""
    dossier = Path(dossier)
    manifeste = json.loads((dossier / "predictions_manifest.json").read_text(encoding="utf-8"))
    dir_pred = dossier / "predictions"
    pose_man = int(manifeste.get("pose_cible", 0))
    if pose_cible is not None and int(pose_cible) != pose_man:
        raise ValueError(f"pose_cible ({pose_cible}) differente du manifeste ({pose_man})")
    pose = pose_man
    noms_variantes = tuple(TEMOINS) + tuple(manifeste.get("variantes", VARIANTES_S30))

    notes: dict[str, Any] = {
        "vues": list(manifeste.get("vues", VUES_DEFAUT)),
        "variantes": list(manifeste.get("variantes", VARIANTES_S30)),
        "temoins": list(TEMOINS),
        "pose_cible": pose,
        "verite_open_count_predire": int(manifeste.get("verite_open_count", -1)),
        "matseg_hf_revision": os.environ.get("MATSEG_HF_REVISION"),
        "scenes": {},
    }

    for objet, m_scene in manifeste["scenes"].items():
        _verifier_scene_autorisee(objet)
        jeu = m_scene["jeu"]
        tier = m_scene["tier"]
        gt, pure, meta_v = charger_verite_pose(jeu, objet, tier=tier, pose=pose)
        entree: dict[str, Any] = {"jeu": jeu, "tier": tier, "verite_meta": meta_v, "vues": {}}

        for sv, mv in m_scene["vues"].items():
            with np.load(dir_pred / mv["fichier"]) as data:
                masque = data["masque"].astype(bool)
                gt_annote = (gt > 0) & (gt < 255)
                gt_pur = gt_annote & pure
                px_hors_masque = int((gt_annote & ~masque).sum())

                cons: dict[str, Any] = {}
                for mode in ("geo", "geo_albedo", "geo_rvb"):
                    if f"reg_{mode}" in data:
                        cons[mode] = conservation_decoupage(data[f"reg_{mode}"], gt, gt_annote & masque)

                vars_out: dict[str, Any] = {}
                for nv in noms_variantes:
                    cle_pred = f"pred_{nv}"
                    if cle_pred not in data:
                        continue
                    pred = data[cle_pred]
                    couv_masque = float((pred[masque] >= 0).mean()) if masque.any() else 1.0
                    couv_gt = float((pred[gt_annote] >= 0).mean()) if gt_annote.any() else 1.0
                    # Metriques principales sur `gt_annote = (gt > 0) & (gt < 255)` SANS filtre `purete`
                    p_sel, g_sel = pred[gt_annote], gt[gt_annote]

                    if p_sel.size > 0:
                        miou_h, par_cls, _ = eval_socle.miou_hongrois(p_sel, g_sel)
                        miou_s = eval_socle.miou_symetrique(p_sel, g_sel)
                        ari_v = float(eval_socle.ari(p_sel, g_sel))
                        nmi_v = nmi_score(p_sel, g_sel)
                    else:
                        miou_h, par_cls, miou_s, ari_v, nmi_v = 0.0, {}, 0.0, 0.0, 0.0

                    p_pur, g_pur = pred[gt_pur], gt[gt_pur]
                    ari_pur = float(eval_socle.ari(p_pur, g_pur)) if p_pur.size > 0 else 0.0

                    # Frontieres sur `gt_annote` (`0 < gt < 255`) SANS `purete`
                    fr_1 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt, garder=gt_annote, tolerance=1))
                    fr_2 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt, garder=gt_annote, tolerance=2))

                    iou_cls = {str(int(k)): float(v) for k, v in par_cls.items()}
                    suivi_cles: dict[str, float | None] = {}
                    if objet in CLASSES_CLES:
                        for id_cls, nom_cls in CLASSES_CLES[objet].items():
                            suivi_cles[nom_cls] = iou_cls.get(id_cls)

                    vars_out[nv] = {
                        "ari": ari_v,
                        "ari_pur": ari_pur,
                        "nmi": nmi_v,
                        "miou": float(miou_h),
                        "miou_sym": float(miou_s),
                        "k_pred_total": int(len(np.unique(pred[masque]))) if masque.any() else 0,
                        "k_pred_eval": int(len(np.unique(p_sel))) if p_sel.size else 0,
                        "k_gt": int(len(np.unique(g_sel))) if g_sel.size else 0,
                        "iou_par_classe": iou_cls,
                        "iou_classes_cles": suivi_cles,
                        "couverture_masque": couv_masque,
                        "couverture_gt": couv_gt,
                        "pixels_gt_hors_masque": px_hors_masque,
                        "frontieres_tol1": fr_1,
                        "frontieres_tol2": fr_2,
                    }

                entree["vues"][sv] = {
                    "conservation_decoupage": cons,
                    "variantes": vars_out,
                }
        notes["scenes"][objet] = entree

    notes["synthese"] = _construire_synthese(notes, noms_variantes)
    _ecrire_json_atomique(dossier / "notes.json", notes)
    return notes


def _construire_synthese(notes: dict[str, Any], noms_variantes: Sequence[str]) -> dict[str, Any]:
    """Synthese multi-materiaux, controle homogenes hors calibration et controle calibration."""
    synthese: dict[str, Any] = {"vues": {}}
    vues_str = [str(v) for v in notes["vues"]]
    objet_calib = SCENE_CALIB[1]
    for sv in vues_str:
        multi_par_var: dict[str, Any] = {}
        hom_par_var: dict[str, Any] = {}
        calib_par_var: dict[str, Any] = {}
        cles_par_var: dict[str, Any] = {}

        for nv in noms_variantes:
            aris, nmis, mious, msyms, f1_1s, f1_2s, couvs = [], [], [], [], [], [], []
            k_hom: dict[str, int] = {}
            fausses_hom: list[float] = []
            k_cal: dict[str, int] = {}
            suivi_var: dict[str, dict[str, float | None]] = {}

            for objet, sc in notes["scenes"].items():
                if sv not in sc["vues"] or nv not in sc["vues"][sv]["variantes"]:
                    continue
                m = sc["vues"][sv]["variantes"][nv]
                if objet == objet_calib:
                    k_cal[objet] = int(m["k_pred_total"])
                    continue
                est_hom = (objet in SCENES_HOMOGENES) or (objet not in SCENES_MULTI and m["k_gt"] <= 1)
                if est_hom:
                    k_hom[objet] = int(m["k_pred_total"])
                    df = m["frontieres_tol1"].get("densite_fausses")
                    if df is not None:
                        fausses_hom.append(float(df))
                else:
                    aris.append(m["ari"])
                    nmis.append(m["nmi"])
                    mious.append(m["miou"])
                    msyms.append(m["miou_sym"])
                    f1_1s.append(m["frontieres_tol1"]["f1"])
                    f1_2s.append(m["frontieres_tol2"]["f1"])
                    couvs.append(m["couverture_gt"])
                if m["iou_classes_cles"]:
                    suivi_var[objet] = m["iou_classes_cles"]

            multi_par_var[nv] = {
                "n_scenes": len(aris),
                "ari_moy": _moyenne_valides(aris),
                "nmi_moy": _moyenne_valides(nmis),
                "miou_moy": _moyenne_valides(mious),
                "miou_sym_moy": _moyenne_valides(msyms),
                "f1_tol1_moy": _moyenne_valides(f1_1s),
                "f1_tol2_moy": _moyenne_valides(f1_2s),
                "couverture_min": float(min(couvs)) if couvs else None,
            }
            hom_par_var[nv] = {
                "n_scenes": len(k_hom),
                "k_pred_par_scene": k_hom,
                "taux_k1": float(np.mean([1.0 if k == 1 else 0.0 for k in k_hom.values()])) if k_hom else None,
                "densite_fausses_moy": _moyenne_valides(fausses_hom),
            }
            calib_par_var[nv] = k_cal
            cles_par_var[nv] = suivi_var

        synthese["vues"][sv] = {
            "multi_materiaux": multi_par_var,
            "homogenes": hom_par_var,
            "controle_calibration": calib_par_var,
            "classes_cles": cles_par_var,
        }
    return synthese


def _fmt_opt(val: float | None) -> str:
    return f"{val:6.3f}" if val is not None else "   n/a"


def afficher_resume(notes: dict[str, Any]) -> None:
    """Affiche le tableau recapitulatif par scene, les moyennes multi-materiaux et le controle homogene."""
    noms_variantes = tuple(notes.get("temoins", TEMOINS)) + tuple(notes.get("variantes", VARIANTES_S30))
    print("\n=== RESUME E080 (S30 : variantes A/B/C/D contre temoins) ===")
    print(
        f"{'Scene':24s} {'V':2s} {'Var':10s} {'K/Kg':5s} {'ARI':6s} {'NMI':6s} "
        f"{'mIoU':6s} {'mSym':6s} {'F1b1':6s} {'F1b2':6s} {'Couv':5s}"
    )
    for objet, sc in notes["scenes"].items():
        for sv, vd in sc["vues"].items():
            for nv in noms_variantes:
                if nv not in vd["variantes"]:
                    continue
                m = vd["variantes"][nv]
                print(
                    f"{objet:24s} {sv:2s} {nv:10s} {m['k_pred_total']:2d}/{m['k_gt']:<2d} "
                    f"{m['ari']:6.3f} {m['nmi']:6.3f} {m['miou']:6.3f} {m['miou_sym']:6.3f} "
                    f"{_fmt_opt(m['frontieres_tol1']['f1'])} {_fmt_opt(m['frontieres_tol2']['f1'])} "
                    f"{m['couverture_masque']:5.3f}"
                )

    print("\n=== CONSERVATION DU DECOUPAGE ===")
    for objet, sc in notes["scenes"].items():
        for sv, vd in sc["vues"].items():
            for mode, c in vd["conservation_decoupage"].items():
                print(
                    f"{objet:24s} V={sv} | {mode:10s} : n={c['n_regions']:4d} "
                    f"A_max={c['a_max']:.4f} IoU*={c['iou_etoile_par_classe']}"
                )

    print("\n=== MOYENNES MULTI-MATERIAUX ET CONTROLE HOMOGENES ===")
    for sv, syn in notes.get("synthese", {}).get("vues", {}).items():
        print(f"-- Vue V = {sv} --")
        print(f"{'Var':10s} {'ARI':6s} {'NMI':6s} {'mIoU':6s} {'mSym':6s} {'F1b1':6s} {'F1b2':6s} | {'Hom K=1':8s} {'FauxB':6s}")
        for nv in noms_variantes:
            mm = syn["multi_materiaux"].get(nv)
            hm = syn["homogenes"].get(nv)
            if not mm or not hm:
                continue
            tk1 = f"{hm['taux_k1']:8.2f}" if hm["taux_k1"] is not None else "     n/a"
            print(
                f"{nv:10s} {_fmt_opt(mm['ari_moy'])} {_fmt_opt(mm['nmi_moy'])} "
                f"{_fmt_opt(mm['miou_moy'])} {_fmt_opt(mm['miou_sym_moy'])} "
                f"{_fmt_opt(mm['f1_tol1_moy'])} {_fmt_opt(mm['f1_tol2_moy'])} | "
                f"{tk1} {_fmt_opt(hm['densite_fausses_moy'])}"
            )
        print("  Classes cles (IoU) :")
        for nv in noms_variantes:
            cles = syn["classes_cles"].get(nv)
            if cles:
                print(f"    {nv:10s} : {cles}")


# ---------------------------------------------------------------- visualisation diagnostique 5 panneaux

_PALETTE_CLASSES = np.array([
    [0.12, 0.47, 0.71],
    [1.00, 0.50, 0.05],
    [0.17, 0.63, 0.17],
    [0.84, 0.15, 0.16],
    [0.58, 0.40, 0.74],
    [0.55, 0.34, 0.29],
    [0.89, 0.47, 0.76],
    [0.74, 0.74, 0.13],
    [0.09, 0.75, 0.81],
    [0.95, 0.80, 0.25],
], dtype=np.float32)


def _tonemap_rgb(rgb_moy: np.ndarray | None, masque: np.ndarray) -> np.ndarray:
    h, w = masque.shape
    if rgb_moy is None:
        out = np.zeros((h, w, 3), dtype=np.float32)
        out[masque] = 0.5
        return out
    arr = np.nan_to_num(np.asarray(rgb_moy, dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0)
    if arr.ndim == 2:
        arr = np.repeat(arr[..., None], 3, axis=-1)
    vals = arr[masque]
    pos = vals[vals > 0]
    p98 = float(np.percentile(pos, 98.0)) if pos.size > 0 else 1.0
    if p98 <= 1e-12:
        p98 = 1.0
    norm = np.clip(arr / p98, 0.0, 1.0)
    srgb = np.power(norm, 1.0 / 2.2)
    srgb[~masque] = 0.0
    return srgb


def _colorier_gt(gt: np.ndarray, masque: np.ndarray) -> np.ndarray:
    h, w = gt.shape
    img = np.zeros((h, w, 3), dtype=np.float32)
    sans_avis = masque & (gt == 255)
    img[sans_avis] = 0.35
    classes = sorted(int(c) for c in np.unique(gt[masque]) if 0 < int(c) < 255)
    for idx, cls in enumerate(classes):
        img[masque & (gt == cls)] = _PALETTE_CLASSES[idx % len(_PALETTE_CLASSES)]
    return img


def _colorier_pred(pred: np.ndarray | None, gt: np.ndarray, masque: np.ndarray, eval_zone: np.ndarray) -> np.ndarray:
    h, w = masque.shape
    img = np.zeros((h, w, 3), dtype=np.float32)
    if pred is None:
        img[masque] = 0.25
        return img
    classes_gt = sorted(int(c) for c in np.unique(gt[masque]) if 0 < int(c) < 255)
    couleur_gt = {cls: idx for idx, cls in enumerate(classes_gt)}
    appariement: dict[int, int] = {}
    if eval_zone.any():
        _, par_cls, app_brut = eval_socle.miou_hongrois(pred[eval_zone], gt[eval_zone])
        appariement = {lp: lg for lp, lg in app_brut.items() if par_cls.get(lg, 0.0) > 0.0}
    prochain = len(classes_gt)
    for lab in sorted(int(c) for c in np.unique(pred[masque]) if int(c) >= 0):
        if lab in appariement and appariement[lab] in couleur_gt:
            c_idx = couleur_gt[appariement[lab]]
        else:
            c_idx = prochain
            prochain += 1
        img[masque & (pred == lab)] = _PALETTE_CLASSES[c_idx % len(_PALETTE_CLASSES)]
    return img


def _carte_erreurs(
    pred: np.ndarray | None,
    gt: np.ndarray,
    masque: np.ndarray,
    eval_zone: np.ndarray,
) -> np.ndarray:
    h, w = masque.shape
    img = np.zeros((h, w, 3), dtype=np.float32)
    if pred is None:
        img[masque] = np.array([0.20, 0.45, 0.85], dtype=np.float32)
        return img
    juste = np.zeros((h, w), dtype=bool)
    if eval_zone.any():
        _, _, appariement = eval_socle.miou_hongrois(pred[eval_zone], gt[eval_zone])
        for lp, lg in appariement.items():
            juste |= eval_zone & (pred == lp) & (gt == lg)
    faux = eval_zone & ~juste
    hors_pure = masque & ~eval_zone
    img[juste] = np.array([0.18, 0.72, 0.25], dtype=np.float32)
    img[faux] = np.array([0.85, 0.16, 0.16], dtype=np.float32)
    img[hors_pure] = np.array([0.20, 0.45, 0.85], dtype=np.float32)
    return img


def _boite_recadrage(masque: np.ndarray, marge: int = 8) -> tuple[slice, slice]:
    h, w = masque.shape
    ys, xs = np.nonzero(masque)
    if ys.size == 0:
        return slice(0, h), slice(0, w)
    y0 = max(int(ys.min()) - marge, 0)
    y1 = min(int(ys.max()) + marge + 1, h)
    x0 = max(int(xs.min()) - marge, 0)
    x1 = min(int(xs.max()) + marge + 1, w)
    return slice(y0, y1), slice(x0, x1)


def _titre_variante(nom: str, metriques: dict[str, Any] | None) -> str:
    if not metriques:
        return f"{nom}\n(absent)"
    return (
        f"{nom}\n"
        f"K={metriques.get('k_pred_total', '?')} | "
        f"ARI={metriques.get('ari', 0.0):.3f} | "
        f"mSym={metriques.get('miou_sym', 0.0):.3f}"
    )


def generer_figure_5_panneaux(
    out_png: Path,
    objet: str,
    n_vues: int,
    masque: np.ndarray,
    rgb_moy: np.ndarray | None,
    gt: np.ndarray,
    pred_a: np.ndarray | None,
    pred_d: np.ndarray | None,
    carte_confiance: np.ndarray | None,
    metriques_a: dict[str, Any] | None,
    metriques_d: dict[str, Any] | None,
    *,
    purete: np.ndarray | None = None,
) -> Path:
    """Genere une figure PNG diagnostique a 5 panneaux (matplotlib Agg, 180 dpi)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    m = np.asarray(masque, dtype=bool)
    gt_arr = np.asarray(gt)
    annote = m & (gt_arr > 0) & (gt_arr < 255)
    eval_zone = annote & np.asarray(purete, dtype=bool) if purete is not None else annote

    sy, sx = _boite_recadrage(m)
    pan1 = _tonemap_rgb(rgb_moy, m)[sy, sx]
    pan2 = _colorier_gt(gt_arr, m)[sy, sx]
    pan3 = _colorier_pred(pred_a, gt_arr, m, eval_zone)[sy, sx]
    pan4 = _colorier_pred(pred_d, gt_arr, m, eval_zone)[sy, sx]
    pan5 = _carte_erreurs(pred_d, gt_arr, m, eval_zone)[sy, sx]

    k_gt = int(len(np.unique(gt_arr[annote]))) if annote.any() else 0
    fig, axes = plt.subplots(1, 5, figsize=(20.0, 4.3), dpi=180)
    fig.suptitle(f"E080 : {objet} (V = {n_vues})", fontsize=13, fontweight="bold")

    panneaux = [
        (pan1, "Image moyenne RGB\n(tonemap p98)"),
        (pan2, f"Verite terrain\n(K_gt = {k_gt})"),
        (pan3, _titre_variante("Variante A (physique)", metriques_a)),
        (pan4, _titre_variante("Variante D (P1 albedo)", metriques_d)),
        (pan5, "Erreurs D (vert=juste,\nrouge=faux, bleu=hors pure)"),
    ]
    for ax, (img, titre) in zip(axes, panneaux):
        ax.imshow(img, interpolation="nearest")
        ax.set_title(titre, fontsize=9.5)
        ax.set_xticks([])
        ax.set_yticks([])

    # Contour de confiance / couverture sur le panneau 5
    ax5 = axes[4]
    m_crop = m[sy, sx]
    if m_crop.any() and (~m_crop).any():
        ax5.contour(m_crop.astype(np.float32), levels=[0.5], colors=["white"], linewidths=0.7)
    if carte_confiance is not None:
        conf_crop = np.nan_to_num(np.asarray(carte_confiance, dtype=np.float32), nan=0.0)[sy, sx]
        conf_crop = np.where(m_crop, conf_crop, 0.0)
        if float(conf_crop.min()) < 0.5 < float(conf_crop.max()):
            ax5.contour(conf_crop, levels=[0.5], colors=["yellow"], linestyles="--", linewidths=0.9)

    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.93))
    fig.savefig(out_png, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out_png


def figures(dossier: Path = SORTIE_DEFAUT, pose_cible: int | None = None) -> list[Path]:
    """Genere les PNG 5 panneaux sous `<sortie>/figures/<objet>_v<V>.png`."""
    dossier = Path(dossier)
    manifeste = json.loads((dossier / "predictions_manifest.json").read_text(encoding="utf-8"))
    notes_path = dossier / "notes.json"
    notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.exists() else None
    pose_man = int(manifeste.get("pose_cible", 0))
    if pose_cible is not None and int(pose_cible) != pose_man:
        raise ValueError(f"pose_cible ({pose_cible}) differente du manifeste ({pose_man})")
    pose = pose_man

    dir_pred = dossier / "predictions"
    dir_fig = dossier / "figures"
    dir_fig.mkdir(parents=True, exist_ok=True)
    produits: list[Path] = []

    for objet, m_scene in manifeste["scenes"].items():
        _verifier_scene_autorisee(objet)
        gt, pure, _ = charger_verite_pose(m_scene["jeu"], objet, tier=m_scene["tier"], pose=pose)
        for sv, mv in m_scene["vues"].items():
            with np.load(dir_pred / mv["fichier"]) as data:
                masque = data["masque"].astype(bool)
                rgb_moy = data["rgb_moy"] if "rgb_moy" in data else None
                pred_a = data["pred_A"] if "pred_A" in data else None
                pred_d = data["pred_D"] if "pred_D" in data else None
                conf_d = data["conf_D"] if "conf_D" in data else None

            met_a = None
            met_d = None
            if notes is not None and objet in notes.get("scenes", {}):
                v_notes = notes["scenes"][objet]["vues"].get(sv, {}).get("variantes", {})
                met_a = v_notes.get("A")
                met_d = v_notes.get("D")

            out_png = dir_fig / f"{objet}_v{sv}.png"
            generer_figure_5_panneaux(
                out_png=out_png,
                objet=objet,
                n_vues=int(sv),
                masque=masque,
                rgb_moy=rgb_moy,
                gt=gt,
                pred_a=pred_a,
                pred_d=pred_d,
                carte_confiance=conf_d,
                metriques_a=met_a,
                metriques_d=met_d,
                purete=pure,
            )
            produits.append(out_png)
    return produits


def verifier_recoloration_s03(
    dossier: Path = SORTIE_DEFAUT,
    n_vues: int = 8,
    variantes: Sequence[str] = VARIANTES_S30,
    pose_cible: int = 0,
    device: str = "cpu",
) -> dict[str, Any]:
    """Controle P1 d'invariance a la recoloration diffuse sur `s03_croisement` (permutation RVB diffuse avant extraction).

    Decompose chaque pixel de chaque vue en diffus estime (`rho_hat * E * nl`) + residu speculaire/bruit exact,
    permute la couleur diffuse (`[R, G, B] -> [G, B, R]`) en gardant intact le reflet speculaire et les drapeaux,
    re-extrait les regions et compare les segmentations originale et recoloree (verite jamais lue en inference).
    """
    from matseg.e083_signatures_denses import lancer_pixels_pose, selectionner_poses
    from matseg.mesures import charger_scene, mesures_pose
    from matseg.photometrie_dense import (
        _aretes_pixels_geometriques,
        _estimer_diffus_et_rebond,
        _lisser_normales_aretes,
        _masques_vue,
        construire_regions_depuis_table,
    )

    dossier = Path(dossier)
    cal = json.loads((dossier / "calibration.json").read_text(encoding="utf-8"))
    sv = str(int(n_vues))
    echelle_cal = cal.get("echelle_rvb")
    echelle_rvb = tuple(float(x) for x in echelle_cal) if echelle_cal is not None else None
    vars_ok = _valider_variantes(variantes)
    modes = _modes_decoupage(cal.get("decoupage_rvb", False))
    modes_requis = sorted({modes[v] for v in vars_ok})

    with _GARDE:
        scene = charger_scene("s03_croisement", tier="d8", jeu=BANC)
        poses = selectionner_poses(scene, pose_cible=pose_cible, n_vues=n_vues)
        n_leds = int(len(scene.led_pos))
        geom = lancer_pixels_pose(scene, pose=pose_cible)
        pts, n_geo = geom["points"], geom["normales"]
        n_lisse = _lisser_normales_aretes(scene, pts, n_geo, rayon=0.25, cos_min=0.85)
        obs_orig: list[dict[str, Any]] = []
        obs_recol: list[dict[str, Any]] = []
        cfg_ref = ConfigPhotometrie(tranches_theta_h=TRANCHES_E080, echelle_rvb=echelle_rvb)
        for k in poses:
            idx, tab = mesures_pose(scene, k, pts, n_lisse, n_geo, soustraire_noir=True, seuil_saturation=cfg_ref.seuil_saturation)
            ob = {
                "pose": int(k),
                "idx": idx.astype(np.int32),
                "rvb": np.asarray(tab["rvb"], dtype=np.float32),
                "E": np.asarray(tab["E"], dtype=np.float32),
                "nl": np.asarray(tab["nl"], dtype=np.float32),
                "nv": np.asarray(tab["nv"], dtype=np.float32),
                "theta_h": np.degrees(np.arccos(np.clip(tab["nh"], -1.0, 1.0))).astype(np.float32),
                "drapeaux": np.asarray(tab["drapeaux"], dtype=np.uint8),
                "led_ids": np.arange(tab["rvb"].shape[1], dtype=np.int32),
            }
            obs_orig.append(ob)
            # Permutation des canaux bruts du diffus, avant correction par echelle_rvb.
            _, valide_ns, _ = _masques_vue(ob, cfg_ref)
            E_s = np.maximum(ob["E"].astype(np.float64), 1e-6)
            nl_s = ob["nl"].astype(np.float64)
            rvb64 = ob["rvb"].astype(np.float64)
            loin = valide_ns & (ob["theta_h"] >= cfg_ref.seuil_diffus_deg)
            rho_v, _, ok_r = _estimer_diffus_et_rebond(rvb64 / E_s[..., None], nl_s, loin, cfg_ref.min_led_diffus, False)
            rho_safe = np.where(ok_r[:, None], rho_v, 0.0)
            # La moyenne RVB est conservée avant écrêtage, la luminance pondérée peut changer.
            rho_perm = rho_safe[:, [1, 2, 0]]
            delta_diff = (rho_perm - rho_safe)[:, None, :] * (E_s * nl_s)[..., None]
            rvb_new = np.maximum(rvb64 + delta_diff, 0.0).astype(np.float32)
            ob_r = dict(ob, rvb=rvb_new)
            obs_recol.append(ob_r)
        del scene
        gc.collect()

        aretes_px = _aretes_pixels_geometriques(
            geom["hit_y"], geom["hit_x"], pts, n_lisse, geom["masque"].shape,
            geom["pas_mm"], cos_discontinuite=cfg_ref.cos_discontinuite,
        )
        masque = np.asarray(geom["masque"], dtype=bool)
        cartes_orig: dict[str, np.ndarray] = {}
        cartes_recol: dict[str, np.ndarray] = {}
        cartes_fixes: dict[str, np.ndarray] = {}
        accord_bords: dict[str, float] = {}
        for mode in modes_requis:
            cfg_m = ConfigPhotometrie(mode_decoupage=mode, tranches_theta_h=TRANCHES_E080, echelle_rvb=echelle_rvb)
            d_o = construire_regions_depuis_table(
                pts, n_lisse, aretes_px, obs_orig, n_leds, geom["pas_mm"], cfg_m,
                hit_y=geom["hit_y"], hit_x=geom["hit_x"], masque_2d=masque,
            )
            d_r = construire_regions_depuis_table(
                pts, n_lisse, aretes_px, obs_recol, n_leds, geom["pas_mm"], cfg_m,
                hit_y=geom["hit_y"], hit_x=geom["hit_x"], masque_2d=masque,
            )
            # IoU des arêtes coupées, sans table dense entre milliers de régions.
            a, b = aretes_px.T
            ids_o = d_o.carte_regions[geom["hit_y"], geom["hit_x"]]
            ids_r = d_r.carte_regions[geom["hit_y"], geom["hit_x"]]
            bo, br = ids_o[a] != ids_o[b], ids_r[a] != ids_r[b]
            union = int((bo | br).sum())
            accord_bords[mode] = float((bo & br).sum() / union) if union else 1.0
            # Diagnostic distinct du score P1. Ne jamais utiliser cette carte pour la prédiction.
            d_fixe = d_r if np.array_equal(ids_o, ids_r) else construire_regions_depuis_table(
                pts, n_lisse, aretes_px, obs_recol, n_leds, geom["pas_mm"], cfg_m,
                hit_y=geom["hit_y"], hit_x=geom["hit_x"], masque_2d=masque, regions_fixes=ids_o,
            )
            for var in vars_ok:
                if modes[var] != mode:
                    continue
                cfg_f, _ = _construire_config_fusion(var, cal["seuils"][sv][var], device=device)
                ro = fusionner_regions(d_o, cfg_f)
                rr = fusionner_regions(d_r, cfg_f)
                cartes_orig[var] = _assurer_couverture_masque(ro.carte_labels, masque)
                cartes_recol[var] = _assurer_couverture_masque(rr.carte_labels, masque)
                rf = rr if d_fixe is d_r else fusionner_regions(d_fixe, cfg_f)
                cartes_fixes[var] = _assurer_couverture_masque(rf.carte_labels, masque)

    verite_opens = len(_GARDE.ouvertures)
    gt, _, _ = charger_verite_pose(BANC, "s03_croisement", tier="d8", pose=pose_cible)
    gt_ann = (gt > 0) & (gt < 255)
    bilan: dict[str, Any] = {
        "scene": "s03_croisement",
        "iou_bords_decoupage": accord_bords,
        "n_vues": int(n_vues),
        "verite_open_count": verite_opens,
        "variantes": {},
    }
    for var in vars_ok:
        po, pr = cartes_orig[var], cartes_recol[var]
        pf = cartes_fixes[var]
        ari_o = float(eval_socle.ari(po[gt_ann], gt[gt_ann]))
        ari_r = float(eval_socle.ari(pr[gt_ann], gt[gt_ann]))
        ari_oo = float(eval_socle.ari(po[gt_ann], pr[gt_ann]))
        ko = int(len(np.unique(po[masque])))
        kr = int(len(np.unique(pr[masque])))
        bilan["variantes"][var] = {
            "k_orig": ko,
            "k_recol": kr,
            "ari_orig": ari_o,
            "ari_recol": ari_r,
            "delta_ari": abs(ari_r - ari_o),
            "ari_orig_vs_recol": ari_oo,
            "diagnostic_decoupage_fixe": {
                "k": int(len(np.unique(pf[masque]))),
                "ari": float(eval_socle.ari(pf[gt_ann], gt[gt_ann])),
                "ari_orig_vs_fixe": float(eval_socle.ari(po[gt_ann], pf[gt_ann])),
            },
            "passe": bool(ko == 3 and kr == 3 and abs(ari_r - ari_o) <= 0.02),
        }
    _ecrire_json_atomique(dossier / f"recoloration_s03_v{sv}.json", bilan)
    return bilan


def evaluer_coherence_3d(
    dossier: Path = SORTIE_DEFAUT,
    objet: str = "moka_pot",
    n_vues: int = 8,
    variante: str = "D",
    poses_cibles: Sequence[int] | None = None,
    rayon_covis_mm: float = 2.5,
    pose_ref: int = 0,
    cache_dir: Path | None = None,
    device: str = "cpu",
    verifier_pose_independante: bool = True,
) -> dict[str, Any]:
    """Evalue la coherence 3D multi-vues (P7) par releve 3D sur la surface + reprojection et vote inter-poses.

    Sous `GARDE_VERITE` (`verite_open_count_3d == 0`) : releve les etiquettes gelees de `pose_ref` sur les points 3D
    du maillage, les reprojette sur 4 poses espacees (co-visibles <= `rayon_covis_mm` et couverture Q16 = 100 % sur
    tout le masque), et compare aussi avec une prediction strictement independante sur la deuxieme pose.
    Hors `GARDE_VERITE` : note chaque pose contre sa propre verite terrain independante (`gt_annote = 0 < gt < 255`,
    sans `purete`).
    """
    from matseg.e083_signatures_denses import lancer_pixels_pose, selectionner_poses
    from matseg.mesures import charger_scene

    _verifier_scene_autorisee(objet)
    dossier = Path(dossier)
    sv = str(int(n_vues))
    var = _valider_variantes([variante])[0]
    cal = json.loads((dossier / "calibration.json").read_text(encoding="utf-8"))
    echelle_cal = cal.get("echelle_rvb")
    echelle_rvb = tuple(float(x) for x in echelle_cal) if echelle_cal is not None else None
    mp_cal = bool(cal.get("micro_pentes", False))

    catalogue = {o: (j, o, t) for j, o, t in (SCENE_CALIB, *SCENES_EVAL, *SCENES_RELIEF)}
    if objet not in catalogue:
        raise ValueError(f"Scene inconnue pour coherence3d : {objet}")
    jeu, _, tier = catalogue[objet]
    fichier_pred = dossier / "predictions" / f"{objet}_v{sv}.npz"
    if not fichier_pred.is_file():
        raise FileNotFoundError(f"Prediction gelee absente : {fichier_pred}")
    with np.load(fichier_pred) as z:
        pred_ref = z[f"pred_{var}"].astype(np.int32)

    proj_par_pose: dict[int, dict[str, Any]] = {}
    cross_pose_info: dict[str, Any] = {}

    with _GARDE:
        scene = charger_scene(objet, tier=tier, jeu=jeu)
        if poses_cibles is None:
            poses_eval = selectionner_poses(scene, pose_cible=pose_ref, n_vues=4)
        else:
            poses_eval = [int(p) for p in poses_cibles]
            if pose_ref not in poses_eval:
                poses_eval = [int(pose_ref), *poses_eval]

        g_ref = lancer_pixels_pose(scene, pose=pose_ref)
        pts_ref = np.asarray(g_ref["points"], dtype=np.float64)
        hy_ref, hx_ref = np.asarray(g_ref["hit_y"], dtype=np.int64), np.asarray(g_ref["hit_x"], dtype=np.int64)
        lab_pts_ref = pred_ref[hy_ref, hx_ref].astype(np.int32)
        arbre_ref = cKDTree(pts_ref)
        c_ref = np.asarray(scene.C[pose_ref], dtype=np.float64)
        d_ref = c_ref / max(float(np.linalg.norm(c_ref)), 1e-12)

        for p in poses_eval:
            gp = lancer_pixels_pose(scene, pose=p)
            masque_p = np.asarray(gp["masque"], dtype=bool)
            pts_p = np.asarray(gp["points"], dtype=np.float64)
            hy_p, hx_p = np.asarray(gp["hit_y"], dtype=np.int64), np.asarray(gp["hit_x"], dtype=np.int64)
            dists, idx_near = arbre_ref.query(pts_p, workers=-1)
            carte_p = np.full(masque_p.shape, -1, dtype=np.int32)
            carte_p[hy_p, hx_p] = lab_pts_ref[idx_near]
            carte_p = _assurer_couverture_masque(carte_p, masque_p)
            covis_p = np.zeros(masque_p.shape, dtype=bool)
            covis_p[hy_p[dists <= rayon_covis_mm], hx_p[dists <= rayon_covis_mm]] = True
            cp = np.asarray(scene.C[p], dtype=np.float64)
            dp = cp / max(float(np.linalg.norm(cp)), 1e-12)
            ang = float(np.degrees(np.arccos(np.clip(float(d_ref @ dp), -1.0, 1.0))))
            proj_par_pose[int(p)] = {
                "angle_deg": ang,
                "masque": masque_p,
                "carte": carte_p,
                "covis": covis_p,
                "taux_covis": float(covis_p[masque_p].mean()) if masque_p.any() else 0.0,
            }

        # Controle non trivial : inference strictement independante sur la deuxieme pose (sans utiliser pose_ref)
        if verifier_pose_independante and len(poses_eval) >= 2:
            p_alt = int(poses_eval[1])
            mode_v = _modes_decoupage(cal.get("decoupage_rvb", False))[var]
            ds_alt = _extraire_modes_scene(
                jeu=jeu,
                objet=objet,
                modes=[mode_v],
                tier=tier,
                n_vues=n_vues,
                pose_cible=p_alt,
                micro_pentes=mp_cal,
                echelle_rvb=echelle_rvb,
                cache_dir=cache_dir,
            )
            cfg_f, _ = _construire_config_fusion(var, cal["seuils"][sv][var], device=device)
            res_alt = fusionner_regions(ds_alt[mode_v], cfg_f)
            masque_alt = proj_par_pose[p_alt]["masque"]
            pred_alt = _assurer_couverture_masque(res_alt.carte_labels, masque_alt)
            covis_alt = proj_par_pose[p_alt]["covis"] & masque_alt
            proj_alt = proj_par_pose[p_alt]["carte"]
            cross_pose_info = {
                "pose_alt": p_alt,
                "angle_deg": proj_par_pose[p_alt]["angle_deg"],
                "k_pred_ref": int(len(np.unique(pred_ref[pred_ref >= 0]))),
                "k_pred_alt": int(len(np.unique(pred_alt[masque_alt]))),
                "n_pixels_covis": int(covis_alt.sum()),
                "cross_ari_covis": float(eval_socle.ari(proj_alt[covis_alt], pred_alt[covis_alt])) if covis_alt.any() else 0.0,
                "cross_miou_sym_covis": float(eval_socle.miou_symetrique(proj_alt[covis_alt], pred_alt[covis_alt])) if covis_alt.any() else 0.0,
            }
        del scene
        gc.collect()

    verite_opens_3d = len(_GARDE.ouvertures)
    bilan: dict[str, Any] = {
        "scene": f"{jeu}/{objet}",
        "tier": tier,
        "n_vues": int(n_vues),
        "variante": var,
        "pose_ref": int(pose_ref),
        "rayon_covis_mm": float(rayon_covis_mm),
        "verite_open_count_3d": verite_opens_3d,
        "poses": {},
        "accord_independant_inter_poses": cross_pose_info,
    }
    aris_cov, mious_cov, msyms_cov = [], [], []
    aris_full, mious_full, msyms_full = [], [], []
    for p, info in proj_par_pose.items():
        gt_p, _, _ = charger_verite_pose(jeu, objet, tier=tier, pose=p)
        masque_p = info["masque"]
        carte_p = info["carte"]
        gt_ann = (gt_p > 0) & (gt_p < 255)
        n_excl_255 = int((gt_p == 255).sum())
        cov_mask = float((carte_p[masque_p] >= 0).mean()) if masque_p.any() else 1.0
        cov_gt = float((carte_p[gt_ann] >= 0).mean()) if gt_ann.any() else 1.0
        # 1) Full mask
        pf, gf = carte_p[gt_ann], gt_p[gt_ann]
        ari_f = float(eval_socle.ari(pf, gf)) if pf.size else 0.0
        miou_f, _, _ = eval_socle.miou_hongrois(pf, gf) if pf.size else (0.0, {}, {})
        msym_f = float(eval_socle.miou_symetrique(pf, gf)) if pf.size else 0.0
        # 2) Co-visible 3D (<= rayon_covis_mm)
        sel_c = gt_ann & info["covis"]
        pc, gc_ = carte_p[sel_c], gt_p[sel_c]
        ari_c = float(eval_socle.ari(pc, gc_)) if pc.size else 0.0
        miou_c, _, _ = eval_socle.miou_hongrois(pc, gc_) if pc.size else (0.0, {}, {})
        msym_c = float(eval_socle.miou_symetrique(pc, gc_)) if pc.size else 0.0
        aris_cov.append(ari_c); mious_cov.append(float(miou_c)); msyms_cov.append(msym_c)
        aris_full.append(ari_f); mious_full.append(float(miou_f)); msyms_full.append(msym_f)
        bilan["poses"][str(p)] = {
            "angle_deg": info["angle_deg"],
            "taux_covis": info["taux_covis"],
            "couverture_masque": cov_mask,
            "couverture_gt": cov_gt,
            "n_eval_pixels": int(gt_ann.sum()),
            "n_excluded_255": n_excl_255,
            "k_pred_total": int(len(np.unique(carte_p[masque_p]))) if masque_p.any() else 0,
            "k_gt": int(len(np.unique(gf))) if gf.size else 0,
            "full": {"ari": ari_f, "miou": float(miou_f), "miou_sym": msym_f},
            "covis_3d": {"ari": ari_c, "miou": float(miou_c), "miou_sym": msym_c},
        }
    bilan["resume"] = {
        "covis_3d_ari_moy": float(np.mean(aris_cov)),
        "covis_3d_ari_min": float(np.min(aris_cov)),
        "covis_3d_miou_moy": float(np.mean(mious_cov)),
        "covis_3d_msym_moy": float(np.mean(msyms_cov)),
        "full_ari_moy": float(np.mean(aris_full)),
        "full_ari_min": float(np.min(aris_full)),
        "full_miou_moy": float(np.mean(mious_full)),
        "full_msym_moy": float(np.mean(msyms_full)),
    }
    _ecrire_json_atomique(dossier / f"coherence3d_{objet}_v{sv}_{var}.json", bilan)
    return bilan


# ---------------------------------------------------------------- interface CLI

def _construire_parseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="E080 : harnais d'evaluation S30 (fusion RAG de regions denses, variantes A/B/C/D)"
    )
    p.add_argument("etape", choices=("calibrer", "predire", "noter", "figures", "recoloration", "coherence3d", "tout"))
    p.add_argument("--sortie", type=Path, default=SORTIE_DEFAUT)
    p.add_argument("--vues", type=int, nargs="+", default=None)
    p.add_argument("--variantes", type=str, nargs="+", default=None)
    p.add_argument("--scenes", type=str, nargs="*", default=None)
    p.add_argument("--device", type=str, choices=("cpu", "cuda"), default="cpu")
    p.add_argument("--cache-dir", type=Path, default=None)
    p.add_argument("--micro-pentes", action="store_true", default=None)
    p.add_argument("--decoupage-rvb", action="store_true",
                   help="E086, découpage RVB symétrique pour B et D (calibrer ou tout).")
    p.add_argument("--pose", type=int, default=None)
    return p


def main(argv: list[str] | None = None) -> None:
    parseur = _construire_parseur()
    args = parseur.parse_args(argv)
    if args.decoupage_rvb and args.etape not in ("calibrer", "tout"):
        parseur.error("--decoupage-rvb se fixe à la calibration, puis est relu dans calibration.json")
    if args.etape == "calibrer":
        cal = calibrer(
            dossier=args.sortie,
            vues=VUES_DEFAUT if args.vues is None else args.vues,
            variantes=VARIANTES_S30 if args.variantes is None else args.variantes,
            device=args.device,
            cache_dir=args.cache_dir,
            micro_pentes=bool(args.micro_pentes),
            decoupage_rvb=args.decoupage_rvb,
            pose_cible=0 if args.pose is None else args.pose,
        )
        print(json.dumps(_nettoyer_json(cal), indent=2))
    elif args.etape == "predire":
        predire(
            dossier=args.sortie,
            vues=args.vues,
            variantes=args.variantes,
            scenes=args.scenes,
            device=args.device,
            cache_dir=args.cache_dir,
            micro_pentes=args.micro_pentes,
            pose_cible=args.pose,
        )
    elif args.etape == "noter":
        notes = noter(dossier=args.sortie, pose_cible=args.pose)
        afficher_resume(notes)
    elif args.etape == "figures":
        chemins = figures(dossier=args.sortie, pose_cible=args.pose)
        print(f"[figures] {len(chemins)} planche(s) ecrite(s) dans {Path(args.sortie) / 'figures'}")
    elif args.etape == "recoloration":
        v_rec = 8 if args.vues is None else int(args.vues[-1])
        vars_eff = VARIANTES_S30 if args.variantes is None else args.variantes
        res_rec = verifier_recoloration_s03(
            dossier=args.sortie,
            n_vues=v_rec,
            variantes=vars_eff,
            pose_cible=0 if args.pose is None else args.pose,
            device=args.device,
        )
        print(json.dumps(_nettoyer_json(res_rec), indent=2))
    elif args.etape == "coherence3d":
        v_3d = 8 if args.vues is None else int(args.vues[-1])
        var_3d = "D" if args.variantes is None else str(args.variantes[0]).upper()
        sc_3d = "moka_pot" if not args.scenes else str(args.scenes[0])
        res_3d = evaluer_coherence_3d(
            dossier=args.sortie,
            objet=sc_3d,
            n_vues=v_3d,
            variante=var_3d,
            pose_ref=0 if args.pose is None else args.pose,
            cache_dir=args.cache_dir,
            device=args.device,
        )
        print(json.dumps(_nettoyer_json(res_3d), indent=2))
    elif args.etape == "tout":
        vues_eff = VUES_DEFAUT if args.vues is None else args.vues
        vars_eff = VARIANTES_S30 if args.variantes is None else args.variantes
        pose_eff = 0 if args.pose is None else args.pose
        mp_eff = bool(args.micro_pentes)
        calibrer(
            dossier=args.sortie,
            vues=vues_eff,
            variantes=vars_eff,
            device=args.device,
            cache_dir=args.cache_dir,
            micro_pentes=mp_eff,
            decoupage_rvb=args.decoupage_rvb,
            pose_cible=pose_eff,
        )
        predire(
            dossier=args.sortie,
            vues=vues_eff,
            variantes=vars_eff,
            scenes=args.scenes,
            device=args.device,
            cache_dir=args.cache_dir,
            micro_pentes=mp_eff,
            pose_cible=pose_eff,
        )
        notes = noter(dossier=args.sortie, pose_cible=pose_eff)
        afficher_resume(notes)
        chemins = figures(dossier=args.sortie, pose_cible=pose_eff)
        print(f"[figures] {len(chemins)} planche(s) ecrite(s) dans {Path(args.sortie) / 'figures'}")


if __name__ == "__main__":
    main()

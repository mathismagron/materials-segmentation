"""E083. Signatures angulaires denses par petites regions compactes (test falsifiable #1, S30).

Trois etapes strictement separees :
1. `calibrer` : estime l'echelle robuste `s` et les penalites `lambda` exclusivement sur `martine/rock` d8.
2. `predire` : produit et gele les cartes de segmentation (constante, couleur, ponctuel, regional 2 mm)
   ainsi que les decoupages de diagnostic (2 mm et 1 mm) sans jamais ouvrir `verite/`.
3. `noter` : evalue les cartes gelees face a `verite/` et rend le verdict GO / PIVOT / STOP.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.optimize import linear_sum_assignment
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from donnees import evaluation as eval_socle
from matseg.fusion_ideale_s30 import DECALAGE
from matseg.mesures import charger_scene, mesures_pose, normer, racine
from matseg.sources import BANC

SORTIE_DEFAUT = Path("runs/E083")
TRANCHES_THETA_H = ((0.0, 7.0), (7.0, 15.0), (15.0, 25.0))
SEUIL_DIFFUS_DEG = 25.0
MIN_LED_DIFFUS = 4
SEUIL_NL = 0.25
SEUIL_NV = 0.20
K_MAX = 6
N_GRAINES = 5
MAX_ITER_KM = 20
COS_DISCONTINUITE = math.cos(math.radians(35.0))

SCENES_EVAL = (
    (BANC, "s01_sphere_coupee", "d8"),
    (BANC, "s03_croisement", "d8"),
    (BANC, "s02c_bande", "d8"),
    (BANC, "s04_facettes", "d8"),
    (BANC, "s06b_rugosite_variable", "d8"),
    ("martine", "moka_pot", "d8"),
)
SCENE_CALIB = ("martine", "rock", "d8")
VUES_TEST = (1, 8)
VARIANTES = ("constante", "couleur", "ponctuel", "regional_2mm")


# ---------------------------------------------------------------- garde anti-fuite verite/

class _GardeVerite:
    """Interdit toute ouverture de fichier contenant `verite` pendant calibration et prediction."""

    def __init__(self) -> None:
        self.actif = False
        self.ouvertures: list[str] = []
        self._installe = False

    def _hook(self, event: str, args: tuple[Any, ...]) -> None:
        if not self.actif:
            return
        if event in ("open", "os.listdir", "os.scandir") and args:
            chemin = str(args[0]).replace("\\", "/").lower()
            if "/verite/" in chemin or chemin.endswith("/verite"):
                self.ouvertures.append(chemin)
                raise RuntimeError(f"Fuite verite/ detectee hors notation : {chemin}")

    def __enter__(self) -> "_GardeVerite":
        if not self._installe:
            sys.addaudithook(self._hook)
            self._installe = True
        self.ouvertures.clear()
        self.actif = True
        return self

    def __exit__(self, *_: Any) -> None:
        self.actif = False


_GARDE = _GardeVerite()


# ---------------------------------------------------------------- selection de poses et geometrie

def selectionner_poses(scene, pose_cible: int = 0, n_vues: int = 8) -> list[int]:
    """Choisit `pose_cible` puis `n_vues - 1` poses reparties a 360 deg (farthest-point deterministe)."""
    n_poses = len(scene.C)
    if n_vues <= 1 or n_poses <= 1:
        return [int(pose_cible)]
    dirs = normer(scene.C)
    ang_cible = np.degrees(np.arccos(np.clip(dirs @ dirs[pose_cible], -1.0, 1.0)))
    ang_all = np.degrees(np.arccos(np.clip(dirs @ dirs.T, -1.0, 1.0)))

    pref = [i for i in range(n_poses) if i != pose_cible and 12.0 <= ang_cible[i] <= 62.0]
    sec = [i for i in range(n_poses) if i != pose_cible and i not in pref and ang_cible[i] <= 78.0]
    reste = [i for i in range(n_poses) if i != pose_cible and i not in pref and i not in sec]

    choisies = [int(pose_cible)]
    for pool in (pref, sec, reste):
        dispo = list(pool)
        while len(choisies) < n_vues and dispo:
            meilleur = max(
                dispo,
                key=lambda idx: (min(float(ang_all[idx, c]) for c in choisies), -abs(float(ang_cible[idx]) - 35.0)),
            )
            choisies.append(int(meilleur))
            dispo.remove(meilleur)
    return choisies


def lancer_pixels_pose(scene, pose: int = 0) -> dict[str, Any]:
    """Lancer de rayons Embree pour tous les pixels du masque a la pose cible."""
    masque = scene.masque(pose)
    vy, vx = np.nonzero(masque)
    d_loc = np.stack([(vx - scene.cx) / scene.f, (vy - scene.cy) / scene.f, np.ones(len(vx))], axis=1)
    dirs = normer(d_loc @ scene.R[pose].T)
    orig = np.broadcast_to(scene.C[pose], dirs.shape)
    locs, idx_ray, faces = scene.rayons.intersects_location(orig, dirs, multiple_hits=False)

    ordre = np.argsort(idx_ray)
    locs = np.asarray(locs[ordre], dtype=np.float64)
    idx_ray = np.asarray(idx_ray[ordre], dtype=np.int64)
    faces = np.asarray(faces[ordre], dtype=np.int64)

    n_geo = np.asarray(scene.maillage.face_normals[faces], dtype=np.float64).copy()
    vers_cam = -dirs[idx_ray]
    n_geo[(n_geo * vers_cam).sum(axis=1) < 0] *= -1.0

    hit_y = vy[idx_ray]
    hit_x = vx[idx_ray]
    dist_cam = np.linalg.norm(scene.C[pose] - locs, axis=1)
    pas_mm = float(np.median(dist_cam) / scene.f) if len(dist_cam) else 0.5

    return {
        "masque": masque,
        "hit_y": hit_y,
        "hit_x": hit_x,
        "points": locs,
        "normales": n_geo,
        "pas_mm": pas_mm,
    }


def aretes_pixels_geometriques(hit_y: np.ndarray, hit_x: np.ndarray, points: np.ndarray,
                               normales: np.ndarray, forme: tuple[int, int], pas_mm: float) -> np.ndarray:
    """Aretes 4-voisines entre pixels touches, coupees aux discontinuites de profondeur ou de normale."""
    h, w = forme
    id_carte = np.full((h, w), -1, dtype=np.int32)
    id_carte[hit_y, hit_x] = np.arange(len(hit_y), dtype=np.int32)

    paires = []
    # Voisins horizontaux
    u_h, v_h = id_carte[:, :-1], id_carte[:, 1:]
    ok_h = (u_h >= 0) & (v_h >= 0)
    if ok_h.any():
        paires.append(np.column_stack((u_h[ok_h], v_h[ok_h])))
    # Voisins verticaux
    u_v, v_v = id_carte[:-1, :], id_carte[1:, :]
    ok_v = (u_v >= 0) & (v_v >= 0)
    if ok_v.any():
        paires.append(np.column_stack((u_v[ok_v], v_v[ok_v])))
    if not paires:
        return np.zeros((0, 2), dtype=np.int32)

    aretes = np.vstack(paires).astype(np.int32)
    seuil_dist = max(3.5 * pas_mm, 2.5)
    dist = np.linalg.norm(points[aretes[:, 0]] - points[aretes[:, 1]], axis=1)
    cos_n = (normales[aretes[:, 0]] * normales[aretes[:, 1]]).sum(axis=1)
    garder = (dist <= seuil_dist) & (cos_n >= COS_DISCONTINUITE)
    return aretes[garder]


def decouper_regions_compactes(points: np.ndarray, aretes: np.ndarray, taille_mm: float,
                               n_iter: int = 10) -> np.ndarray:
    """Regions compactes 3D de cote nominal `taille_mm`, coupees aux discontinuites et connexes."""
    n = len(points)
    if n == 0:
        return np.zeros(0, dtype=np.int32)
    x = points / float(taille_mm)
    cellules = np.floor(x + DECALAGE).astype(np.int64)
    z = np.unique(cellules, axis=0, return_inverse=True)[1].ravel()
    for _ in range(n_iter):
        comptes = np.bincount(z)
        actifs = comptes > 0
        centres = np.stack([np.bincount(z, weights=x[:, j]) for j in range(3)], axis=1)[actifs] / comptes[actifs, None]
        k = min(9, len(centres))
        _, proches = cKDTree(centres).query(x, k=k)
        proches = proches.reshape(n, k)
        d2 = ((x[:, None, :] - centres[proches]) ** 2).sum(axis=-1)
        z = proches[np.arange(n), d2.argmin(axis=1)]

    if len(aretes) == 0:
        return np.arange(n, dtype=np.int32)
    a, b = aretes[:, 0], aretes[:, 1]
    meme = z[a] == z[b]
    g = coo_matrix((np.ones(int(meme.sum()), dtype=np.int8), (a[meme], b[meme])), shape=(n, n))
    _, comp = connected_components(g, directed=False)
    return comp.astype(np.int32)


# ---------------------------------------------------------------- mesures angulaires

def extraire_observations_brutes(scene, geom: dict[str, Any], poses: list[int],
                                 seuil_saturation: float = 0.9) -> list[dict[str, Any]]:
    """Extrait pour chaque pose les mesures valides par pixel touche (pose 0 en premier)."""
    pts = geom["points"]
    nrm = geom["normales"]
    n_pts = len(pts)
    resultats = []
    for k in poses:
        idx_vis, tab = mesures_pose(
            scene, k, pts, nrm, nrm, soustraire_noir=True, seuil_saturation=seuil_saturation
        )
        drap = tab["drapeaux"]
        nl = tab["nl"]
        nv = tab["nv"]
        E = tab["E"]
        valide = (drap == 0) & (nl >= SEUIL_NL) & (nv[:, None] >= SEUIL_NV) & (E > 0)
        gris_E = tab["rvb_E"].mean(axis=-1)
        b = np.where(valide, gris_E / np.maximum(nl, SEUIL_NL), np.nan)
        theta_h = np.degrees(np.arccos(np.clip(tab["nh"], -1.0, 1.0)))

        loin = valide & (theta_h >= SEUIL_DIFFUS_DEG)
        assez_loin = loin.sum(axis=1) >= MIN_LED_DIFFUS
        diffus = np.full(len(idx_vis), np.nan, dtype=np.float64)
        if assez_loin.any():
            b_loin = np.where(loin[assez_loin], b[assez_loin], np.nan)
            diffus[assez_loin] = np.nanmedian(b_loin, axis=1)

        # Couleur moyenne sur les LED valides (drapeaux == 0)
        ok_rvb = (drap == 0) & np.isfinite(tab["rvb"]).all(axis=-1)
        somme_rvb = np.where(ok_rvb[..., None], tab["rvb"], 0.0).sum(axis=1)
        compte_rvb = ok_rvb.sum(axis=1).astype(np.int32)

        resultats.append({
            "pose": int(k),
            "idx": idx_vis.astype(np.int32),
            "valide": valide,
            "b": b.astype(np.float32),
            "theta_h": theta_h.astype(np.float32),
            "loin": loin,
            "diffus": diffus.astype(np.float32),
            "somme_rvb": somme_rvb.astype(np.float64),
            "compte_rvb": compte_rvb,
            "n_pts": n_pts,
        })
    return resultats


def estimer_echelle_diffus(obs_vues: list[dict[str, Any]]) -> float:
    """Echelle robuste (MAD) des residus diffus hors reflet (theta_h >= 25 deg), calibree sur rock."""
    residus = []
    for ob in obs_vues:
        ok = ob["loin"] & np.isfinite(ob["diffus"])[:, None]
        if ok.any():
            r = np.abs(ob["b"] - ob["diffus"][:, None])[ok]
            residus.append(r[np.isfinite(r)])
    if not residus:
        return 1e-3
    tout = np.concatenate(residus)
    if tout.size == 0:
        return 1e-3
    return float(max(1.4826 * float(np.median(tout)), 1e-6))


def accumuler_signatures(obs_vues: list[dict[str, Any]], n_pts: int, echelle_s: float) -> dict[str, np.ndarray]:
    """Agrege par pixel touche les sommes/effectifs des 3 tranches angulaires et la couleur RVB."""
    n_bins = len(TRANCHES_THETA_H)
    somme_bins = np.zeros((n_pts, n_bins), dtype=np.float64)
    compte_bins = np.zeros((n_pts, n_bins), dtype=np.int32)
    somme_rvb = np.zeros((n_pts, 3), dtype=np.float64)
    compte_rvb = np.zeros(n_pts, dtype=np.int32)

    for ob in obs_vues:
        idx = ob["idx"]
        np.add.at(somme_rvb, idx, ob["somme_rvb"])
        np.add.at(compte_rvb, idx, ob["compte_rvb"])

        diffus = ob["diffus"]
        ok_site = np.isfinite(diffus)
        if not ok_site.any():
            continue
        idx_ok = idx[ok_site]
        exces = np.maximum(0.0, ob["b"][ok_site] - diffus[ok_site, None])
        val_t = np.arcsinh(exces / float(echelle_s))
        th = ob["theta_h"][ok_site]
        valide = ob["valide"][ok_site]
        for j, (lo, hi) in enumerate(TRANCHES_THETA_H):
            dans = valide & (th >= lo) & (th < hi) & np.isfinite(val_t)
            if dans.any():
                s_loc = np.where(dans, val_t, 0.0).sum(axis=1)
                c_loc = dans.sum(axis=1).astype(np.int32)
                np.add.at(somme_bins[:, j], idx_ok, s_loc)
                np.add.at(compte_bins[:, j], idx_ok, c_loc)

    sig_px = np.divide(
        somme_bins, compte_bins, out=np.full_like(somme_bins, np.nan), where=compte_bins > 0
    )
    rvb_px = np.divide(
        somme_rvb, compte_rvb[:, None], out=np.full_like(somme_rvb, np.nan), where=compte_rvb[:, None] > 0
    )
    return {
        "somme_bins": somme_bins,
        "compte_bins": compte_bins,
        "sig_px": sig_px,
        "somme_rvb": somme_rvb,
        "compte_rvb": compte_rvb,
        "rvb_px": rvb_px,
    }


def agreger_par_regions(sig: dict[str, np.ndarray], regions: np.ndarray) -> dict[str, np.ndarray]:
    """Met en commun les effectifs et sommes par region compacte."""
    n_reg = int(regions.max()) + 1 if len(regions) else 0
    n_bins = sig["somme_bins"].shape[1]
    poids = np.bincount(regions, minlength=n_reg).astype(np.float64)
    somme_b = np.zeros((n_reg, n_bins), dtype=np.float64)
    compte_b = np.zeros((n_reg, n_bins), dtype=np.int32)
    for j in range(n_bins):
        somme_b[:, j] = np.bincount(regions, weights=sig["somme_bins"][:, j], minlength=n_reg)
        compte_b[:, j] = np.bincount(regions, weights=sig["compte_bins"][:, j], minlength=n_reg).astype(np.int32)
    sig_r = np.divide(somme_b, compte_b, out=np.full_like(somme_b, np.nan), where=compte_b > 0)

    somme_rvb = np.zeros((n_reg, 3), dtype=np.float64)
    for c in range(3):
        somme_rvb[:, c] = np.bincount(regions, weights=sig["somme_rvb"][:, c], minlength=n_reg)
    compte_rvb = np.bincount(regions, weights=sig["compte_rvb"], minlength=n_reg).astype(np.int32)
    rvb_r = np.divide(somme_rvb, compte_rvb[:, None], out=np.full_like(somme_rvb, np.nan), where=compte_rvb[:, None] > 0)
    return {"sig": sig_r, "rvb": rvb_r, "poids": poids, "compte_bins": compte_b}


# ---------------------------------------------------------------- regroupement a valeurs manquantes et K

def _dist_manquantes(X: np.ndarray, centres: np.ndarray) -> np.ndarray:
    """Distance quadratique moyenne par dimension mutuellement observee `[N, K]`, `inf` si aucune."""
    obs_x = np.isfinite(X)
    obs_c = np.isfinite(centres)
    X0 = np.where(obs_x, X, 0.0)
    C0 = np.where(obs_c, centres, 0.0)
    # (N, 1, D) vs (1, K, D) — D <= 3, K <= 6, tres rapide meme pour N = 100 000
    commun = obs_x[:, None, :] & obs_c[None, :, :]
    n_comm = commun.sum(axis=-1)
    diff2 = ((X0[:, None, :] - C0[None, :, :]) ** 2) * commun
    return np.divide(
        diff2.sum(axis=-1), n_comm, out=np.full(n_comm.shape, np.inf, dtype=np.float64), where=n_comm > 0
    )


def _kmeans_manquants_un_k(X: np.ndarray, poids: np.ndarray, k: int,
                           n_graines: int = N_GRAINES, max_iter: int = MAX_ITER_KM) -> tuple[np.ndarray, float]:
    """K-means pondere a valeurs manquantes sur les items observables, renvoie `(labels, D_k)`."""
    n, d = X.shape
    obs = np.isfinite(X).any(axis=1)
    if obs.sum() == 0:
        return np.zeros(n, dtype=np.int32), 0.0

    X_obs = X[obs]
    w_obs = poids[obs]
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
        dist = float(np.sum(w_obs[ok] * d2[ok]) / max(float(np.sum(w_obs[ok])), 1e-12)) if ok.any() else 0.0
        labels = np.full(n, -1, dtype=np.int32)
        labels[obs] = 0
        return labels, dist

    k_eff = min(k, n_obs)
    n_dims_obs = np.isfinite(X_obs).sum(axis=1)
    meilleur_d = float("inf")
    meilleur_lab = np.full(n_obs, -1, dtype=np.int32)

    for s in range(n_graines):
        rng = np.random.default_rng(8300 + 31 * k + s)
        # Initialisation k-means++ favorisant les items les mieux couverts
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


def courbe_distorsion(X: np.ndarray, poids: np.ndarray, k_max: int = K_MAX) -> tuple[list[float], list[np.ndarray]]:
    """Calcule `(D_1..D_kmax)` et les partitions brutes (avec `-1` pour items differes)."""
    ds, labs = [], []
    for k in range(1, k_max + 1):
        lab, d_k = _kmeans_manquants_un_k(X, poids, k)
        ds.append(float(d_k))
        labs.append(lab)
    return ds, labs


def choisir_k(ds: list[float], labs: list[np.ndarray], lam: float) -> tuple[int, np.ndarray, list[float]]:
    """Minimise `J_K = D_K + lam * (K - 1)` avec bris d'egalite vers le plus petit K."""
    js = [float(ds[k - 1] + lam * (k - 1)) for k in range(1, len(ds) + 1)]
    k_opt = 1
    j_opt = js[0]
    for k in range(2, len(js) + 1):
        if js[k - 1] < j_opt - 1e-12:
            j_opt = js[k - 1]
            k_opt = k
    return k_opt, labs[k_opt - 1], js


def propager_graphe(labels: np.ndarray, aretes: np.ndarray, coords: np.ndarray) -> np.ndarray:
    """Propage les etiquettes (`>= 0`) aux noeuds differes (`-1`) par BFS sur le graphe puis plus proche 3D."""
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
        _, proche = cKDTree(coords[vus]).query(coords[restants])
        out[restants] = out[vus[proche]]
    return out


def aretes_regions(regions: np.ndarray, aretes_px: np.ndarray) -> np.ndarray:
    """Graphe d'adjacence entre regions compactes."""
    if len(aretes_px) == 0:
        return np.zeros((0, 2), dtype=np.int32)
    ra = regions[aretes_px[:, 0]]
    rb = regions[aretes_px[:, 1]]
    diff = ra != rb
    if not diff.any():
        return np.zeros((0, 2), dtype=np.int32)
    paires = np.column_stack((np.minimum(ra[diff], rb[diff]), np.maximum(ra[diff], rb[diff])))
    return np.unique(paires, axis=0).astype(np.int32)


def projeter_carte_masque(labels_hit: np.ndarray, hit_y: np.ndarray, hit_x: np.ndarray,
                          masque: np.ndarray) -> np.ndarray:
    """Pose les etiquettes sur 100 % des pixels du masque (`-1` hors masque), conformement a Q16."""
    h, w = masque.shape
    carte = np.full((h, w), -1, dtype=np.int32)
    if len(hit_y) == 0:
        carte[masque] = 0
        return carte
    touche = np.zeros((h, w), dtype=bool)
    touche[hit_y, hit_x] = True
    carte[hit_y, hit_x] = labels_hit
    manque = masque & ~touche
    if manque.any():
        _, idx = ndimage.distance_transform_edt(~touche, return_indices=True)
        carte[manque] = carte[idx[0][manque], idx[1][manque]]
    return carte


# ---------------------------------------------------------------- metriques (notation seule)

def miou_symetrique(a: np.ndarray, b: np.ndarray) -> float:
    table, ia, ib = eval_socle.contingence(a, b)
    if table.size == 0:
        return 0.0
    union = table.sum(1, keepdims=True) + table.sum(0, keepdims=True) - table
    iou = table / np.maximum(union, 1)
    lignes, cols = linear_sum_assignment(-iou)
    return float(iou[lignes, cols].sum() / max(len(ia), len(ib), 1))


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


def _transitions_4(etiquettes: np.ndarray, garder: np.ndarray) -> tuple[np.ndarray, int]:
    h, w = etiquettes.shape
    b = np.zeros((h, w), dtype=bool)
    n_aretes = 0
    if h > 1:
        ok = garder[1:, :] & garder[:-1, :]
        n_aretes += int(ok.sum())
        b[:-1, :] |= (etiquettes[1:, :] != etiquettes[:-1, :]) & ok
    if w > 1:
        ok = garder[:, 1:] & garder[:, :-1]
        n_aretes += int(ok.sum())
        b[:, :-1] |= (etiquettes[:, 1:] != etiquettes[:, :-1]) & ok
    return b, n_aretes


def f1_frontieres(pred: np.ndarray, vrai: np.ndarray, garder: np.ndarray, tolerance: int = 1) -> dict[str, Any]:
    """F1 de frontieres sur `garder` (pixels annotes hors purete), `NaN` si aucune frontiere vraie."""
    b_pred, n_aretes = _transitions_4(pred, garder)
    b_vrai, _ = _transitions_4(vrai, garder)
    n_pred = int(b_pred.sum())
    n_vrai = int(b_vrai.sum())
    if n_vrai == 0:
        return {
            "precision": None,
            "rappel": None,
            "f1": None,
            "n_pred": n_pred,
            "n_vrai": 0,
            "densite_fausses": float(n_pred / n_aretes) if n_aretes > 0 else 0.0,
        }
    if n_pred == 0:
        return {"precision": 0.0, "rappel": 0.0, "f1": 0.0, "n_pred": 0, "n_vrai": n_vrai, "densite_fausses": 0.0}
    struct = ndimage.generate_binary_structure(2, 2)
    dil_v = ndimage.binary_dilation(b_vrai, structure=struct, iterations=int(tolerance)) if tolerance > 0 else b_vrai
    dil_p = ndimage.binary_dilation(b_pred, structure=struct, iterations=int(tolerance)) if tolerance > 0 else b_pred
    prec = float((b_pred & dil_v).sum() / n_pred)
    rec = float((b_vrai & dil_p).sum() / n_vrai)
    f1 = float(2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    fausses = int((b_pred & ~dil_v).sum())
    return {
        "precision": prec,
        "rappel": rec,
        "f1": f1,
        "n_pred": n_pred,
        "n_vrai": n_vrai,
        "densite_fausses": float(fausses / n_aretes) if n_aretes > 0 else 0.0,
    }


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


def charger_verite_pose(jeu: str, objet: str, tier: str = "d8", pose: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Lit `materiau.png` et `purete.png` de la pose cible (notation uniquement)."""
    base = racine() / jeu / objet / "verite"
    candidats = [base / tier / f"pose_{pose:02d}", base / f"pose_{pose:02d}"]
    dossier = next((c for c in candidats if (c / "materiau.png").exists()), None)
    if dossier is None:
        raise FileNotFoundError(f"Verite introuvable pour {jeu}/{objet} pose {pose} dans {base}")
    mat = np.asarray(Image.open(dossier / "materiau.png"))
    pur = np.asarray(Image.open(dossier / "purete.png")) > 0
    return mat, pur


# ---------------------------------------------------------------- pipeline 3 etapes

def _executer_scene(jeu: str, objet: str, tier: str, echelle_s: float | None = None,
                    lambdas: dict[str, dict[str, float]] | None = None,
                    pose_cible: int = 0) -> dict[str, Any]:
    """Charge la scene une fois, extrait `V = 1` et `V = 8` et produit soit calibration soit predictions."""
    t0 = time.perf_counter()
    scene = charger_scene(objet, tier=tier, jeu=jeu)
    geom = lancer_pixels_pose(scene, pose=pose_cible)
    poses_8 = selectionner_poses(scene, pose_cible=pose_cible, n_vues=8)
    obs_8 = extraire_observations_brutes(scene, geom, poses_8)

    pts = geom["points"]
    nrm = geom["normales"]
    n_pts = len(pts)
    forme = geom["masque"].shape
    aretes_px = aretes_pixels_geometriques(geom["hit_y"], geom["hit_x"], pts, nrm, forme, geom["pas_mm"])
    reg_2mm = decouper_regions_compactes(pts, aretes_px, taille_mm=2.0)
    reg_1mm = decouper_regions_compactes(pts, aretes_px, taille_mm=1.0)
    ar_reg_2mm = aretes_regions(reg_2mm, aretes_px)

    n_reg2 = int(reg_2mm.max()) + 1 if n_pts else 0
    centres_reg2 = np.zeros((n_reg2, 3), dtype=np.float64)
    poids_r2 = np.bincount(reg_2mm, minlength=n_reg2).astype(np.float64)
    for j in range(3):
        centres_reg2[:, j] = np.bincount(reg_2mm, weights=pts[:, j], minlength=n_reg2) / np.maximum(poids_r2, 1.0)

    if echelle_s is None:
        # Mode calibration sur rock
        s_par_v = {
            "1": estimer_echelle_diffus(obs_8[:1]),
            "8": estimer_echelle_diffus(obs_8),
        }
        cal: dict[str, Any] = {
            "scene": f"{jeu}/{objet}",
            "tier": tier,
            "pose_cible": pose_cible,
            "poses_8": poses_8,
            "pas_mm": geom["pas_mm"],
            "n_pixels_masque": int(geom["masque"].sum()),
            "n_pixels_touches": n_pts,
            "n_regions_2mm": n_reg2,
            "echelle_s": s_par_v,
            "lambdas": {"1": {}, "8": {}},
            "distorsions_rock": {"1": {}, "8": {}},
        }
        for v in VUES_TEST:
            sv = str(v)
            obs_v = obs_8[:1] if v == 1 else obs_8
            sig = accumuler_signatures(obs_v, n_pts, s_par_v[sv])
            agr = agreger_par_regions(sig, reg_2mm)
            poids_px = np.ones(n_pts, dtype=np.float64)
            specs = {
                "couleur": (agr["rvb"], agr["poids"]),
                "ponctuel": (sig["sig_px"], poids_px),
                "regional_2mm": (agr["sig"], agr["poids"]),
            }
            for nom_var, (X, W) in specs.items():
                ds, _ = courbe_distorsion(X, W, k_max=K_MAX)
                pentes = [max(0.0, ds[0] - ds[k - 1]) / (k - 1) for k in range(2, K_MAX + 1)]
                lam = float(max(1.10 * max(pentes), 1e-12))
                cal["lambdas"][sv][nom_var] = lam
                cal["distorsions_rock"][sv][nom_var] = ds
        cal["duree_s"] = float(time.perf_counter() - t0)
        return cal

    # Mode prediction gelee
    assert lambdas is not None
    carte_reg_2mm = projeter_carte_masque(reg_2mm, geom["hit_y"], geom["hit_x"], geom["masque"])
    carte_reg_1mm = projeter_carte_masque(reg_1mm, geom["hit_y"], geom["hit_x"], geom["masque"])
    sorties_v: dict[str, Any] = {}
    for v in VUES_TEST:
        sv = str(v)
        obs_v = obs_8[:1] if v == 1 else obs_8
        s_val = float(echelle_s[sv]) if isinstance(echelle_s, dict) else float(echelle_s)
        sig = accumuler_signatures(obs_v, n_pts, s_val)
        agr = agreger_par_regions(sig, reg_2mm)
        poids_px = np.ones(n_pts, dtype=np.float64)

        cartes: dict[str, np.ndarray] = {}
        diag: dict[str, Any] = {}

        # 1. Constante
        cartes["constante"] = np.where(geom["masque"], 0, -1).astype(np.int32)
        diag["constante"] = {"k_pred_total": 1, "taux_sans_signature": 0.0, "censure_k_max": False}

        # 2. Couleur (sur regions 2 mm)
        ds_c, labs_c = courbe_distorsion(agr["rvb"], agr["poids"], k_max=K_MAX)
        k_c, lab_c_reg, js_c = choisir_k(ds_c, labs_c, lambdas[sv]["couleur"])
        sans_c = float(agr["poids"][lab_c_reg < 0].sum() / max(float(agr["poids"].sum()), 1.0))
        lab_c_reg_p = propager_graphe(lab_c_reg, ar_reg_2mm, centres_reg2)
        cartes["couleur"] = projeter_carte_masque(lab_c_reg_p[reg_2mm], geom["hit_y"], geom["hit_x"], geom["masque"])
        diag["couleur"] = {
            "k_pred_total": int(len(np.unique(cartes["couleur"][geom["masque"]]))),
            "k_choisi": int(k_c),
            "taux_sans_signature": sans_c,
            "censure_k_max": bool(k_c == K_MAX),
            "D_k": ds_c,
            "J_k": js_c,
        }

        # 3. Angulaire ponctuel (par pixel)
        ds_p, labs_p = courbe_distorsion(sig["sig_px"], poids_px, k_max=K_MAX)
        k_p, lab_p, js_p = choisir_k(ds_p, labs_p, lambdas[sv]["ponctuel"])
        sans_p = float((lab_p < 0).mean()) if n_pts else 1.0
        lab_p_prop = propager_graphe(lab_p, aretes_px, pts)
        cartes["ponctuel"] = projeter_carte_masque(lab_p_prop, geom["hit_y"], geom["hit_x"], geom["masque"])
        diag["ponctuel"] = {
            "k_pred_total": int(len(np.unique(cartes["ponctuel"][geom["masque"]]))),
            "k_choisi": int(k_p),
            "taux_sans_signature": sans_p,
            "censure_k_max": bool(k_p == K_MAX),
            "D_k": ds_p,
            "J_k": js_p,
        }

        # 4. Angulaire regional 2 mm (candidat principal)
        ds_r, labs_r = courbe_distorsion(agr["sig"], agr["poids"], k_max=K_MAX)
        k_r, lab_r_reg, js_r = choisir_k(ds_r, labs_r, lambdas[sv]["regional_2mm"])
        sans_r = float(agr["poids"][lab_r_reg < 0].sum() / max(float(agr["poids"].sum()), 1.0))
        lab_r_reg_p = propager_graphe(lab_r_reg, ar_reg_2mm, centres_reg2)
        cartes["regional_2mm"] = projeter_carte_masque(
            lab_r_reg_p[reg_2mm], geom["hit_y"], geom["hit_x"], geom["masque"]
        )
        diag["regional_2mm"] = {
            "k_pred_total": int(len(np.unique(cartes["regional_2mm"][geom["masque"]]))),
            "k_choisi": int(k_r),
            "taux_sans_signature": sans_r,
            "censure_k_max": bool(k_r == K_MAX),
            "D_k": ds_r,
            "J_k": js_r,
            "taux_couverture_0_7_px": float((sig["compte_bins"][:, 0] > 0).mean()) if n_pts else 0.0,
            "taux_couverture_0_7_reg": float(
                agr["poids"][agr["compte_bins"][:, 0] > 0].sum() / max(float(agr["poids"].sum()), 1.0)
            ),
        }

        sorties_v[sv] = {
            "poses": poses_8[:1] if v == 1 else poses_8,
            "cartes": cartes,
            "diag": diag,
            "carte_reg_2mm": carte_reg_2mm,
            "carte_reg_1mm": carte_reg_1mm,
            "masque": geom["masque"],
        }

    return {
        "jeu": jeu,
        "objet": objet,
        "tier": tier,
        "pose_cible": pose_cible,
        "pas_mm": geom["pas_mm"],
        "n_pixels_masque": int(geom["masque"].sum()),
        "n_pixels_touches": n_pts,
        "n_regions_2mm": n_reg2,
        "n_regions_1mm": int(reg_1mm.max()) + 1 if n_pts else 0,
        "duree_s": float(time.perf_counter() - t0),
        "vues": sorties_v,
    }


def calibrer(dossier: Path = SORTIE_DEFAUT) -> dict[str, Any]:
    dossier.mkdir(parents=True, exist_ok=True)
    with _GARDE:
        jeu, objet, tier = SCENE_CALIB
        cal = _executer_scene(jeu, objet, tier, echelle_s=None, lambdas=None)
    cal["verite_open_count"] = len(_GARDE.ouvertures)
    (dossier / "calibration.json").write_text(json.dumps(cal, indent=2), encoding="utf-8")
    return cal


def predire(dossier: Path = SORTIE_DEFAUT) -> dict[str, Any]:
    cal = json.loads((dossier / "calibration.json").read_text(encoding="utf-8"))
    dir_pred = dossier / "predictions"
    dir_pred.mkdir(parents=True, exist_ok=True)
    manifeste: dict[str, Any] = {"scenes": {}, "verite_open_count": 0}
    t_debut = time.perf_counter()
    with _GARDE:
        for jeu, objet, tier in (SCENE_CALIB, *SCENES_EVAL):
            res = _executer_scene(jeu, objet, tier, echelle_s=cal["echelle_s"], lambdas=cal["lambdas"])
            meta_scene = {k: v for k, v in res.items() if k != "vues"}
            meta_scene["vues"] = {}
            for sv, sv_data in res["vues"].items():
                npz_path = dir_pred / f"{objet}_v{sv}.npz"
                np.savez_compressed(
                    npz_path,
                    masque=sv_data["masque"],
                    reg_2mm=sv_data["carte_reg_2mm"],
                    reg_1mm=sv_data["carte_reg_1mm"],
                    **{f"pred_{nv}": sv_data["cartes"][nv] for nv in VARIANTES},
                )
                meta_scene["vues"][sv] = {
                    "poses": sv_data["poses"],
                    "diag": sv_data["diag"],
                    "fichier": str(npz_path.name),
                }
            manifeste["scenes"][objet] = meta_scene
            print(f"[predire] {objet} ({tier}) : {res['duree_s']:.1f} s | "
                  f"V1 reg K={meta_scene['vues']['1']['diag']['regional_2mm']['k_pred_total']} | "
                  f"V8 reg K={meta_scene['vues']['8']['diag']['regional_2mm']['k_pred_total']}")
    manifeste["verite_open_count"] = len(_GARDE.ouvertures)
    manifeste["duree_totale_s"] = float(time.perf_counter() - t_debut)
    (dossier / "predictions_manifest.json").write_text(json.dumps(manifeste, indent=2), encoding="utf-8")
    return manifeste


def evaluer_verdict(notes: dict[str, Any]) -> dict[str, Any]:
    """Applique les criteres GO / PIVOT / STOP figes avant calcul."""
    def _g(obj: str, sv: str, var: str) -> dict[str, Any]:
        return notes["scenes"][obj]["vues"][sv]["variantes"][var]

    r_s04_1 = _g("s04_facettes", "1", "regional_2mm")
    r_s04_8 = _g("s04_facettes", "8", "regional_2mm")
    r_s06b_1 = _g("s06b_rugosite_variable", "1", "regional_2mm")
    r_s06b_8 = _g("s06b_rugosite_variable", "8", "regional_2mm")
    r_s01_8 = _g("s01_sphere_coupee", "8", "regional_2mm")
    r_s03_8 = _g("s03_croisement", "8", "regional_2mm")
    r_s01_1 = _g("s01_sphere_coupee", "1", "regional_2mm")
    r_s03_1 = _g("s03_croisement", "1", "regional_2mm")
    r_s02c_8 = _g("s02c_bande", "8", "regional_2mm")
    r_moka_8 = _g("moka_pot", "8", "regional_2mm")

    meilleur_temoin_s01 = max(_g("s01_sphere_coupee", "8", "couleur")["ari"],
                              _g("s01_sphere_coupee", "8", "ponctuel")["ari"])
    meilleur_temoin_s03 = max(_g("s03_croisement", "8", "couleur")["ari"],
                              _g("s03_croisement", "8", "ponctuel")["ari"])
    gain_moyen_v8 = 0.5 * ((r_s01_8["ari"] - meilleur_temoin_s01) + (r_s03_8["ari"] - meilleur_temoin_s03))

    iou_bande_s02c = float(r_s02c_8["iou_par_classe"].get("2", 0.0))
    couv_ok = all(
        notes["scenes"][o]["vues"][sv]["variantes"]["regional_2mm"]["couverture_masque"] == 1.0
        for _, o, _ in SCENES_EVAL for sv in ("1", "8")
    )

    go_checks = {
        "homogenes_k1": (
            r_s04_1["k_pred_total"] == 1 and r_s04_8["k_pred_total"] == 1
            and r_s06b_1["k_pred_total"] == 1 and r_s06b_8["k_pred_total"] == 1
        ),
        "s01_s03_v8_ari_ge_030": r_s01_8["ari"] >= 0.30 and r_s03_8["ari"] >= 0.30,
        "s01_s03_v1_ari_moy_ge_015_non_const": (
            0.5 * (r_s01_1["ari"] + r_s03_1["ari"]) >= 0.15
            and r_s01_1["k_pred_total"] >= 2 and r_s03_1["k_pred_total"] >= 2
        ),
        "gain_v8_temoins_ge_005": gain_moyen_v8 >= 0.05,
        "s02c_v8_iou_bande_ge_025": iou_bande_s02c >= 0.25,
        "moka_v8_k_ge_2_ari_ge_020": r_moka_8["k_pred_total"] >= 2 and r_moka_8["ari"] >= 0.20,
        "couverture_100_q16": couv_ok,
    }

    p_s01_1 = _g("s01_sphere_coupee", "1", "ponctuel")["ari"]
    p_s03_1 = _g("s03_croisement", "1", "ponctuel")["ari"]
    p_s01_8 = _g("s01_sphere_coupee", "8", "ponctuel")["ari"]
    p_s03_8 = _g("s03_croisement", "8", "ponctuel")["ari"]
    p_s02c_8 = float(_g("s02c_bande", "8", "ponctuel")["iou_par_classe"].get("2", 0.0))
    p_moka_8 = _g("moka_pot", "8", "ponctuel")["ari"]

    ameliore_point = (
        r_s01_1["ari"] > p_s01_1 + 1e-6 or r_s03_1["ari"] > p_s03_1 + 1e-6
        or r_s01_8["ari"] > p_s01_8 + 1e-6 or r_s03_8["ari"] > p_s03_8 + 1e-6
        or iou_bande_s02c > p_s02c_8 + 1e-6 or r_moka_8["ari"] > p_moka_8 + 1e-6
    )
    stop_faible = r_s01_8["ari"] < 0.10 and r_s03_8["ari"] < 0.10 and gain_moyen_v8 <= 0.05

    if all(go_checks.values()):
        verdict = "GO"
    elif stop_faible or not ameliore_point:
        verdict = "STOP"
    else:
        verdict = "PIVOT"

    return {
        "verdict": verdict,
        "go_checks": go_checks,
        "gain_moyen_v8_vs_meilleur_temoin": gain_moyen_v8,
        "iou_bande_s02c_v8": iou_bande_s02c,
        "ameliore_au_moins_un_indicateur_vs_point": ameliore_point,
        "stop_ari_s01_s03_sous_010": stop_faible,
    }


def noter(dossier: Path = SORTIE_DEFAUT) -> dict[str, Any]:
    manifeste = json.loads((dossier / "predictions_manifest.json").read_text(encoding="utf-8"))
    dir_pred = dossier / "predictions"
    notes: dict[str, Any] = {"scenes": {}}

    for jeu, objet, tier in (SCENE_CALIB, *SCENES_EVAL):
        gt, pure = charger_verite_pose(jeu, objet, tier=tier, pose=0)
        m_scene = manifeste["scenes"][objet]
        entree: dict[str, Any] = {"jeu": jeu, "tier": tier, "vues": {}}
        for sv in ("1", "8"):
            data = np.load(dir_pred / m_scene["vues"][sv]["fichier"])
            masque = data["masque"].astype(bool)
            annote = masque & (gt > 0) & (gt < 255)
            eval_pur = annote & pure

            cons_2 = conservation_decoupage(data["reg_2mm"], gt, annote)
            cons_1 = conservation_decoupage(data["reg_1mm"], gt, annote)
            vars_out: dict[str, Any] = {}
            for nv in VARIANTES:
                pred = data[f"pred_{nv}"]
                couv = float((pred[masque] >= 0).mean()) if masque.any() else 1.0
                p_sel, g_sel = pred[eval_pur], gt[eval_pur]
                miou_h, par_cls, _ = eval_socle.miou_hongrois(p_sel, g_sel)
                miou_s = miou_symetrique(p_sel, g_sel)
                ari_v = float(eval_socle.ari(p_sel, g_sel))
                nmi_v = nmi_score(p_sel, g_sel)
                fr_1 = f1_frontieres(pred, gt, garder=annote, tolerance=1)
                fr_2 = f1_frontieres(pred, gt, garder=annote, tolerance=2)
                d_pred = m_scene["vues"][sv]["diag"][nv]
                vars_out[nv] = {
                    "ari": ari_v,
                    "nmi": nmi_v,
                    "miou": float(miou_h),
                    "miou_sym": float(miou_s),
                    "k_pred_total": int(d_pred["k_pred_total"]),
                    "k_pred_eval": int(len(np.unique(p_sel))) if p_sel.size else 0,
                    "k_gt": int(len(np.unique(g_sel))) if g_sel.size else 0,
                    "iou_par_classe": {str(int(k)): float(v) for k, v in par_cls.items()},
                    "taux_sans_signature": float(d_pred["taux_sans_signature"]),
                    "censure_k_max": bool(d_pred["censure_k_max"]),
                    "couverture_masque": couv,
                    "frontieres_tol1": fr_1,
                    "frontieres_tol2": fr_2,
                }
            entree["vues"][sv] = {
                "poses": m_scene["vues"][sv]["poses"],
                "conservation_2mm": cons_2,
                "conservation_1mm": cons_1,
                "variantes": vars_out,
                "diag_regional": m_scene["vues"][sv]["diag"]["regional_2mm"],
            }
        notes["scenes"][objet] = entree

    notes["verdict"] = evaluer_verdict(notes)
    (dossier / "notes.json").write_text(json.dumps(notes, indent=2), encoding="utf-8")
    return notes


def afficher_resume(notes: dict[str, Any]) -> None:
    print("\n=== RESUME E083 (V = 1 et V = 8, d8, pose 0) ===")
    print(f"{'Scene':24s} {'V':2s} {'Var':12s} {'K/Kg':5s} {'ARI':6s} {'mIoU':6s} {'mSym':6s} {'F1b1':6s} {'NoSig':6s}")
    for _, obj, _ in (SCENE_CALIB, *SCENES_EVAL):
        for sv in ("1", "8"):
            for nv in ("constante", "couleur", "ponctuel", "regional_2mm"):
                m = notes["scenes"][obj]["vues"][sv]["variantes"][nv]
                f1 = m["frontieres_tol1"]["f1"]
                f1_s = f"{f1:6.3f}" if f1 is not None else "   n/a"
                print(
                    f"{obj:24s} {sv:2s} {nv:12s} {m['k_pred_total']:2d}/{m['k_gt']:<2d} "
                    f"{m['ari']:6.3f} {m['miou']:6.3f} {m['miou_sym']:6.3f} {f1_s} {m['taux_sans_signature']:6.3f}"
                )
    print("\n=== CONSERVATION DU DECOUPAGE (2 mm vs 1 mm) ===")
    for _, obj, _ in SCENES_EVAL:
        c2 = notes["scenes"][obj]["vues"]["8"]["conservation_2mm"]
        c1 = notes["scenes"][obj]["vues"]["8"]["conservation_1mm"]
        print(f"{obj:24s} | 2mm: n={c2['n_regions']:4d} A_max={c2['a_max']:.4f} IoU*={c2['iou_etoile_par_classe']}")
        print(f"{'':24s} | 1mm: n={c1['n_regions']:4d} A_max={c1['a_max']:.4f} IoU*={c1['iou_etoile_par_classe']}")
    print("\n=== VERDICT ===")
    print(json.dumps(notes["verdict"], indent=2))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="E083 : signatures angulaires denses par regions compactes")
    p.add_argument("etape", choices=("calibrer", "predire", "noter", "tout"))
    p.add_argument("--sortie", type=Path, default=SORTIE_DEFAUT)
    args = p.parse_args(argv)
    if args.etape == "calibrer":
        cal = calibrer(args.sortie)
        print(json.dumps(cal, indent=2))
    elif args.etape == "predire":
        predire(args.sortie)
    elif args.etape == "noter":
        notes = noter(args.sortie)
        afficher_resume(notes)
    elif args.etape == "tout":
        calibrer(args.sortie)
        predire(args.sortie)
        notes = noter(args.sortie)
        afficher_resume(notes)


if __name__ == "__main__":
    main()

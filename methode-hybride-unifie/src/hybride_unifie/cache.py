"""Extraction de cache de surfels et de rayons calibres (CPU local `embreex` ou GPU Vulcan).

Conventions strictes :
- 100 % P8 : le nombre de LED `M` vient dynamiquement du JSON de calibration, aucune constante
  codee en dur sur 30 LED ou sur l'echelle de MARTINE.
- Decoupage purement geometrique en surfels compacts (`~1,6 mm`), garantissant une invariance
  algebrique exacte a la recoloration diffuse (P1) et preservant les aretes vives (`s04_facettes`).
- Ombres portees exactes vers les LED (`0 < t < d_led - 0,15 mm`) + occlusion du plateau tournant.
- Transport 2 rebonds BVH pre-trace (`D->D` + `D->S`) pour les cavites (`s07_bol`, `moka_pot`).
- Calibration robuste des gains LED par moindres carres / medianes alternees STRICTEMENT sur `D_fit`
  (decoupe en carre latin `64 paves spatiaux x 4 groupes LED`).
- Extracteur lineaire hors-speculaire F1-4 de micro-pentes (invariant aux imprimes plats).
- Toutes les lectures passent sous `GARDE_VERITE` (`verite_open_count == 0`).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any

import numpy as np
import OpenEXR
from PIL import Image
from scipy import ndimage
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
import trimesh

from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee
from hybride_unifie.recoloration import recolorer_exr
from hybride_unifie.raycast import (
    DECALAGE_RAYON_MM,
    MARGE_DIST_LED_MM,
    MeshRaycaster,
    estimer_plateau,
    lisser_normales_aretes,
    normer,
    ombre_plateau,
    pretracer_transport_2rebonds,
)

W_MARTINE = np.diag([1.0, -1.0, -1.0])
RAYON_SPHERE_MM = {"lambertian": 60.5 / 2.0, "specular": 60.2 / 2.0}
FACTEUR_SPHERE_D4 = 4
BANC_DEFAUT = "synthetic-cluster"


def racine_donnees() -> Path:
    if "MATERIALS_SEG_DATA" not in os.environ:
        raise RuntimeError("Variable d'environnement MATERIALS_SEG_DATA absente.")
    return Path(os.environ["MATERIALS_SEG_DATA"])


def lire_exr(chemin: Path) -> np.ndarray:
    return OpenEXR.File(str(chemin)).channels()["RGB"].pixels.astype(np.float32)


@dataclass
class SceneRaw:
    jeu: str
    objet: str
    tier: str
    dossier: Path
    R: np.ndarray  # [N_poses, 3, 3]
    C: np.ndarray  # [N_poses, 3]
    f: float
    cx: float
    cy: float
    largeur: int
    hauteur: int
    led_pos: np.ndarray  # [M, 3]
    led_axe: np.ndarray  # [M, 3]
    led_mu: np.ndarray  # [M]
    led_i0: np.ndarray  # [M]
    exclues: np.ndarray  # [N_poses, M] bool
    maillage: trimesh.Trimesh
    est_sphere: bool = False
    sphere_cas: str = ""
    sphere_centre: np.ndarray | None = None
    sphere_rayon: float = 0.0

    def masque(self, k: int) -> np.ndarray:
        if self.est_sphere:
            z = np.load(self.dossier / f"vue_{k:02d}.npz")
            toile = np.zeros((self.hauteur, self.largeur), dtype=bool)
            x0, y0 = int(z["origine"][0]), int(z["origine"][1])
            m = z["masque"].astype(bool)
            toile[y0 : y0 + m.shape[0], x0 : x0 + m.shape[1]] = m
            return toile
        p = self.dossier / "masks" / f"pose_{k:02d}.png"
        return np.asarray(Image.open(p).convert("L")) > 127

    def images_pose(self, k: int) -> tuple[np.ndarray, np.ndarray]:
        """Lit les `M` images EXR et l'image noire d'une pose (`[M, H, W, 3]`, `[H, W, 3]`)."""
        n_m = len(self.led_pos)
        if self.est_sphere:
            z = np.load(self.dossier / f"vue_{k:02d}.npz")
            x0, y0 = int(z["origine"][0]), int(z["origine"][1])
            imgs_crop = z["images"].astype(np.float32)  # [M, h, w, 3]
            dark_crop = z["noire"].astype(np.float32)
            h_c, w_c = dark_crop.shape[:2]
            imgs = np.zeros((n_m, self.hauteur, self.largeur, 3), dtype=np.float32)
            dark = np.zeros((self.hauteur, self.largeur, 3), dtype=np.float32)
            imgs[:, y0 : y0 + h_c, x0 : x0 + w_c, :] = imgs_crop
            dark[y0 : y0 + h_c, x0 : x0 + w_c, :] = dark_crop
            return imgs, dark

        def _lire_led(led: int) -> np.ndarray:
            return lire_exr(self.dossier / "images" / f"pose_{k:02d}" / f"lighting_{led:02d}.exr")

        with ThreadPoolExecutor(max_workers=8) as pool:
            imgs = np.stack(list(pool.map(_lire_led, range(n_m))), axis=0)
        dark = lire_exr(self.dossier / "dark" / f"pose_{k:02d}.exr")
        return imgs, dark


def charger_scene(jeu: str, objet: str, tier: str = "d8") -> SceneRaw:
    """Charge une scene MARTINE, synthetic-cluster ou sphere de calibration (100 % P8, sous GARDE_VERITE)."""
    verifier_scene_autorisee(objet)
    racine = racine_donnees()

    if objet in ("sphere_lambertian", "sphere_specular"):
        cas = objet.split("_", 1)[1]
        src_d1 = racine / "martine" / "calibration" / "spheres" / cas / "d1"
        dossier_red = racine / "derived" / "spheres" / f"{cas}_d{FACTEUR_SPHERE_D4}"
        if not (dossier_red / "vue_00.npz").exists():
            raise FileNotFoundError(
                f"Vues reduites d4 absentes pour {objet} dans {dossier_red}. "
                "Verifier derived/spheres/."
            )
        sfm = json.loads((src_d1 / "sfm.json").read_text(encoding="utf-8"))
        ajuste = json.loads((src_d1.parent / "sphere.json").read_text(encoding="utf-8"))
        echelle = RAYON_SPHERE_MM[cas] / float(ajuste["radius"])
        poses_map = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
        ids = [v["poseId"] for v in sorted(ajuste["views"], key=lambda v: v["view"])]
        R = np.stack([np.array(poses_map[i]["rotation"], dtype=np.float64).reshape(3, 3) for i in ids])
        C = np.stack([np.array(poses_map[i]["center"], dtype=np.float64) for i in ids]) * echelle
        intr = sfm["intrinsics"][0]
        largeur, hauteur = int(intr["width"]), int(intr["height"])
        f = float(intr["focalLength"]) * largeur / float(intr["sensorWidth"])
        cx = largeur / 2.0 + float(intr["principalPoint"][0])
        cy = hauteur / 2.0 + float(intr["principalPoint"][1])
        leds = json.loads(
            (racine / "martine" / "calibration" / "lights" / "anisotropic.json").read_text(encoding="utf-8")
        )["leds"]
        leds = sorted(leds, key=lambda d: int(d["index"]))
        n_m = len(leds)
        centre = np.array(ajuste["centre"], dtype=np.float64) * echelle
        rayon = float(RAYON_SPHERE_MM[cas])
        maillage = trimesh.creation.icosphere(subdivisions=6, radius=rayon)
        maillage.apply_translation(centre)
        return SceneRaw(
            jeu="martine",
            objet=objet,
            tier=f"d{FACTEUR_SPHERE_D4}",
            dossier=dossier_red,
            R=R,
            C=C,
            f=f / FACTEUR_SPHERE_D4,
            cx=(cx - (FACTEUR_SPHERE_D4 - 1) / 2.0) / FACTEUR_SPHERE_D4,
            cy=(cy - (FACTEUR_SPHERE_D4 - 1) / 2.0) / FACTEUR_SPHERE_D4,
            largeur=largeur // FACTEUR_SPHERE_D4,
            hauteur=hauteur // FACTEUR_SPHERE_D4,
            led_pos=np.array([d["position"] for d in leds], dtype=np.float64),
            led_axe=np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64),
            led_mu=np.array([d.get("mu", 0.0) for d in leds], dtype=np.float64),
            led_i0=np.array([d["I0"] for d in leds], dtype=np.float64),
            exclues=np.zeros((len(ids), n_m), dtype=bool),
            maillage=maillage,
            est_sphere=True,
            sphere_cas=cas,
            sphere_centre=centre,
            sphere_rayon=rayon,
        )

    base = racine / jeu
    dossier = base / objet / "mvps" / tier
    sfm = json.loads((dossier / "sfm.json").read_text(encoding="utf-8"))
    transformations = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
    n_poses = len(vues)
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == vues[0]["intrinsicId"])
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    R = np.stack(
        [W_MARTINE @ np.array(transformations[vues[k]["poseId"]]["rotation"], dtype=np.float64).reshape(3, 3) for k in range(n_poses)]
    )
    C = np.stack(
        [W_MARTINE @ np.array(transformations[vues[k]["poseId"]]["center"], dtype=np.float64) for k in range(n_poses)]
    )

    leds_path = base / "calibration" / "lights" / "anisotropic.json"
    if not leds_path.exists():
        leds_path = racine / "martine" / "calibration" / "lights" / "anisotropic.json"
    leds = sorted(json.loads(leds_path.read_text(encoding="utf-8"))["leds"], key=lambda d: int(d["index"]))
    n_m = len(leds)

    exclues = np.zeros((n_poses, n_m), dtype=bool)
    excl_path = base / "docs" / "mvps_led_exclusions.json"
    if not excl_path.exists():
        excl_path = racine / "martine" / "docs" / "mvps_led_exclusions.json"
    if excl_path.exists():
        exclusions = json.loads(excl_path.read_text(encoding="utf-8"))
        for liste in (
            exclusions.get("all_objects", {}).get("leds", {}),
            exclusions.get("per_object", {}).get("objects", {}).get(objet, {}),
        ):
            for led_k, poses_list in liste.items():
                li = int(led_k)
                if 0 <= li < n_m:
                    for pk in poses_list:
                        if 0 <= int(pk) < n_poses:
                            exclues[int(pk), li] = True

    maillage = trimesh.load(base / objet / "gt" / "gt.ply", process=False)
    return SceneRaw(
        jeu=jeu,
        objet=objet,
        tier=tier,
        dossier=dossier,
        R=R,
        C=C,
        f=float(intr["focalLength"]) * largeur / float(intr["sensorWidth"]),
        cx=largeur / 2.0 + float(intr["principalPoint"][0]),
        cy=hauteur / 2.0 + float(intr["principalPoint"][1]),
        largeur=largeur,
        hauteur=hauteur,
        led_pos=np.array([d["position"] for d in leds], dtype=np.float64),
        led_axe=np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64),
        led_mu=np.array([d.get("mu", 0.0) for d in leds], dtype=np.float64),
        led_i0=np.array([d["I0"] for d in leds], dtype=np.float64),
        exclues=exclues,
        maillage=maillage,
    )


def selectionner_poses(C: np.ndarray, pose_cible: int = 0, n_vues: int = 8) -> list[int]:
    """Selection deterministe farthest-point de `n_vues` poses autour de `pose_cible` (100 % P8)."""
    n_poses = len(C)
    if n_vues <= 1 or n_poses <= 1:
        return [int(pose_cible)]
    centre_c = C - C.mean(axis=0, keepdims=True) if np.linalg.norm(C.mean(axis=0)) > 0.5 * np.linalg.norm(C, axis=1).mean() else C
    dirs = normer(centre_c)
    ang_cible = np.degrees(np.arccos(np.clip(dirs @ dirs[pose_cible], -1.0, 1.0)))
    ang_all = np.degrees(np.arccos(np.clip(dirs @ dirs.T, -1.0, 1.0)))
    pref = [i for i in range(n_poses) if i != pose_cible and 15.0 <= ang_cible[i] <= 76.0]
    sec = [i for i in range(n_poses) if i != pose_cible and i not in pref and ang_cible[i] <= 84.0]
    reste = [i for i in range(n_poses) if i != pose_cible and i not in pref and i not in sec]
    choisies = [int(pose_cible)]
    for pool in (pref, sec, reste):
        dispo = list(pool)
        while len(choisies) < n_vues and dispo:
            meilleur = max(
                dispo,
                key=lambda idx: (min(float(ang_all[idx, c]) for c in choisies), -abs(float(ang_cible[idx]) - 48.0)),
            )
            choisies.append(int(meilleur))
            dispo.remove(meilleur)
    return choisies


# ---------------------------------------------------------------- decoupage geometrique compact

def _aretes_pixels_geom(
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    points: np.ndarray,
    normales: np.ndarray,
    forme: tuple[int, int],
    pas_mm: float,
    cos_min: float = math.cos(math.radians(35.0)),
) -> tuple[np.ndarray, np.ndarray]:
    """Aretes 4-voisines entre pixels : `(aretes_lisses, aretes_toutes)`.

    `aretes_lisses` coupe aux sauts de profondeur ET aux plis de normale (`< 35 deg`), pour que
    chaque surfel reste sur une seule face lisse (crucial pour `s04_facettes`).
    `aretes_toutes` ne coupe qu'aux sauts de profondeur, gardant le graphe connecte a travers
    les plis geometriques d'un meme materiau (`s04_facettes`).
    """
    h, w = forme
    id_carte = np.full((h, w), -1, dtype=np.int32)
    id_carte[hit_y, hit_x] = np.arange(len(hit_y), dtype=np.int32)
    paires = []
    u_h, v_h = id_carte[:, :-1], id_carte[:, 1:]
    ok_h = (u_h >= 0) & (v_h >= 0)
    if ok_h.any():
        paires.append(np.column_stack((u_h[ok_h], v_h[ok_h])))
    u_v, v_v = id_carte[:-1, :], id_carte[1:, :]
    ok_v = (u_v >= 0) & (v_v >= 0)
    if ok_v.any():
        paires.append(np.column_stack((u_v[ok_v], v_v[ok_v])))
    if not paires:
        vide = np.zeros((0, 2), dtype=np.int32)
        return vide, vide
    aretes = np.vstack(paires).astype(np.int32)
    seuil_dist = max(3.5 * pas_mm, 2.5)
    dist = np.linalg.norm(points[aretes[:, 0]] - points[aretes[:, 1]], axis=1)
    cos_n = (normales[aretes[:, 0]] * normales[aretes[:, 1]]).sum(axis=1)
    ok_d = dist <= seuil_dist
    return aretes[ok_d & (cos_n >= cos_min)], aretes[ok_d]


def decouper_surfels_geometriques(
    points: np.ndarray,
    normales: np.ndarray,
    aretes_lisses: np.ndarray,
    taille_mm: float = 1.6,
    min_px: int = 4,
) -> np.ndarray:
    """Decoupe purement geometrique en surfels compacts (`0` entree couleur -> invariance P1 exacte)."""
    n = len(points)
    if n == 0:
        return np.zeros(0, dtype=np.int32)
    x3 = points / float(taille_mm)
    # Graine deterministe sur grille decalee 3D + normale
    cell = np.floor(x3 + 0.37).astype(np.int64)
    z = np.unique(cell, axis=0, return_inverse=True)[1].ravel()
    X = np.hstack([x3, 1.5 * normales])
    d = X.shape[1]
    for _ in range(8):
        cnt = np.bincount(z)
        act = cnt > 0
        centres = np.stack([np.bincount(z, weights=X[:, j]) for j in range(d)], axis=1)[act] / cnt[act, None]
        k = min(9, len(centres))
        _, proches = cKDTree(centres).query(X, k=k, workers=-1)
        proches = proches.reshape(n, k)
        d2 = ((X[:, None, :] - centres[proches]) ** 2).sum(axis=-1)
        z = proches[np.arange(n), d2.argmin(axis=1)]

    # Composantes connexes le long des aretes lisses (ne traverse jamais un pli de > 35 deg!)
    if len(aretes_lisses):
        a, b = aretes_lisses[:, 0], aretes_lisses[:, 1]
        meme = z[a] == z[b]
        g = coo_matrix((np.ones(int(meme.sum()), dtype=np.int8), (a[meme], b[meme])), shape=(n, n))
        comp = connected_components(g, directed=False)[1].astype(np.int32)
    else:
        comp = np.arange(n, dtype=np.int32)

    # Absorption des eclats < min_px uniquement dans un voisin d'arete lisse
    if len(aretes_lisses) and min_px > 1:
        for _ in range(4):
            n_reg = int(comp.max()) + 1
            tailles = np.bincount(comp, minlength=n_reg)
            est_petit = (tailles > 0) & (tailles < min_px)
            if not est_petit.any():
                break
            ra, rb = comp[aretes_lisses[:, 0]], comp[aretes_lisses[:, 1]]
            diff = ra != rb
            if not diff.any():
                break
            u, v = ra[diff], rb[diff]
            src = np.concatenate([u[est_petit[u]], v[est_petit[v]]])
            dst = np.concatenate([v[est_petit[u]], u[est_petit[v]]])
            if len(src) == 0:
                break
            cles = src.astype(np.int64) * n_reg + dst.astype(np.int64)
            uniq, cnts = np.unique(cles, return_counts=True)
            us, vs = uniq // n_reg, uniq % n_reg
            meilleur: dict[int, tuple[tuple[int, int, int], int]] = {}
            for ui, vi, c_val in zip(us.tolist(), vs.tolist(), cnts.tolist()):
                score = (0 if est_petit[vi] else 1, c_val, int(tailles[vi]))
                cur = meilleur.get(ui)
                if cur is None or score > cur[0]:
                    meilleur[ui] = (score, vi)
            parent = np.arange(n_reg, dtype=np.int32)

            def trouver(x: int) -> int:
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = int(parent[x])
                return x

            bouge = False
            for ui, (_, vi) in meilleur.items():
                ru, rv = trouver(ui), trouver(vi)
                if ru != rv:
                    if tailles[rv] > tailles[ru] or (tailles[rv] == tailles[ru] and rv < ru):
                        parent[ru] = rv
                    else:
                        parent[rv] = ru
                    bouge = True
            if not bouge:
                break
            racines = np.array([trouver(i) for i in range(n_reg)], dtype=np.int32)
            comp = np.unique(racines[comp], return_inverse=True)[1].astype(np.int32)
    return comp


# ---------------------------------------------------------------- carre latin + calibration gains LED (P8)

def construire_carre_latin(
    centres_3d: np.ndarray,
    led_pos: np.ndarray,
    n_paves: int = 64,
    n_groupes_led: int = 4,
    graine: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """Partitionne les surfels en `<= n_paves` paves compacts et les `M` LED en `n_groupes_led` groupes equilibres.

    100 % P8 : trie les LED par elevation puis azimut et alterne `0, 1, 2, 3`, ce qui garantit
    que chaque groupe couvre tous les anneaux et toutes les directions pour tout `M >= 4`.
    """
    r = len(centres_3d)
    n_p = min(n_paves, max(1, r // 8))
    rng = np.random.default_rng(graine)
    if n_p <= 1:
        patch_id = np.zeros(r, dtype=np.int32)
    else:
        # Farthest-point seeding deterministe puis 10 passes k-means 3D
        centres = np.empty((n_p, 3), dtype=np.float64)
        idx0 = int(np.argmin(centres_3d[:, 0] + centres_3d[:, 1] + centres_3d[:, 2]))
        centres[0] = centres_3d[idx0]
        d2_min = np.full(r, np.inf, dtype=np.float64)
        for p in range(1, n_p):
            d2_new = ((centres_3d - centres[p - 1]) ** 2).sum(axis=1)
            d2_min = np.minimum(d2_min, d2_new)
            centres[p] = centres_3d[int(np.argmax(d2_min))]
        patch_id = np.zeros(r, dtype=np.int32)
        for _ in range(10):
            _, patch_id = cKDTree(centres).query(centres_3d, workers=-1)
            patch_id = patch_id.astype(np.int32)
            for p in range(n_p):
                sel = patch_id == p
                if sel.any():
                    centres[p] = centres_3d[sel].mean(axis=0)
                else:
                    centres[p] = centres_3d[int(rng.integers(0, r))]

    n_m = len(led_pos)
    g_n = min(n_groupes_led, max(1, n_m))
    pos = np.asarray(led_pos, dtype=np.float64)
    rad_xy = np.hypot(pos[:, 0], pos[:, 1])
    azim = np.arctan2(pos[:, 1], pos[:, 0])
    # Quantifier le rayon en anneaux aproximatifs puis trier par azimut pour equilibrer les 4 groupes
    rang_rad = np.argsort(rad_xy)
    led_group = np.zeros(n_m, dtype=np.int32)
    taille_anneau = max(g_n, int(math.ceil(n_m / max(1, round(n_m / 10.0)))))
    for s0 in range(0, n_m, taille_anneau):
        bloc = rang_rad[s0 : min(s0 + taille_anneau, n_m)]
        bloc_tri = bloc[np.argsort(azim[bloc])]
        for k, idx_l in enumerate(bloc_tri):
            led_group[int(idx_l)] = (k + (s0 // taille_anneau)) % g_n
    return patch_id, led_group


def calibrer_gains_led_dfit(
    I_obs: np.ndarray,
    E: np.ndarray,
    nl: np.ndarray,
    cos_th: np.ndarray,
    valid: np.ndarray,
    sat_frac: np.ndarray,
    pose_id: np.ndarray,
    led_id: np.ndarray,
    fit_mask: np.ndarray,
    n_leds: int,
    seuil_diffus_deg: float = 25.0,
) -> np.ndarray:
    """Calibration robuste des `M` gains LED STRICTEMENT sur `D_fit` (100 % P8, zero fuite `D_val`)."""
    gains_un = np.ones(n_leds, dtype=np.float64)
    rad = I_obs.mean(axis=-1).astype(np.float64)  # [R, T]
    cos_seuil = math.cos(math.radians(seuil_diffus_deg))
    util = (
        valid
        & fit_mask
        & (sat_frac < 0.05)
        & (cos_th <= cos_seuil)
        & (rad > 3e-4)
        & (E > 0)
        & (nl > 0.20)
        & np.isfinite(rad)
    )
    n_tot_fit = int((valid & fit_mask).sum())
    if n_tot_fit == 0 or int(util.sum()) < max(100, int(0.08 * n_tot_fit)):
        return gains_un

    # Regrouper par (surfel, pose) afin que chaque ligne ait sa propre constante diffuse a_(i, v)
    uniq_poses = np.unique(pose_id)
    y_rows = []
    led_rows = []
    ok_rows = []
    for p_v in uniq_poses:
        cols = np.flatnonzero(pose_id == p_v)
        if len(cols) < 4:
            continue
        u_sub = util[:, cols]
        keep = u_sub.sum(axis=1) >= 4
        if not keep.any():
            continue
        r_s = rad[keep][:, cols]
        e_s = E[keep][:, cols]
        nl_s = nl[keep][:, cols]
        ok_s = u_sub[keep]
        with np.errstate(divide="ignore", invalid="ignore"):
            y_s = np.where(ok_s, np.log(r_s / np.maximum(e_s * nl_s, 1e-12)), np.nan)
        y_rows.append(y_s)
        led_rows.append(np.broadcast_to(led_id[cols][None, :], y_s.shape))
        ok_rows.append(ok_s)

    if not y_rows:
        return gains_un
    # Harmoniser la largeur de colonnes si besoin
    max_c = max(arr.shape[1] for arr in y_rows)
    n_r = sum(arr.shape[0] for arr in y_rows)
    Y = np.full((n_r, max_c), np.nan, dtype=np.float64)
    L_id = np.zeros((n_r, max_c), dtype=np.int64)
    OK = np.zeros((n_r, max_c), dtype=bool)
    off = 0
    for y_s, l_s, o_s in zip(y_rows, led_rows, ok_rows):
        h_s, w_s = y_s.shape
        Y[off : off + h_s, :w_s] = y_s
        L_id[off : off + h_s, :w_s] = l_s
        OK[off : off + h_s, :w_s] = o_s
        off += h_s

    if len(Y) > 25000:
        step = int(math.ceil(len(Y) / 25000))
        Y, L_id, OK = Y[::step], L_id[::step], OK[::step]

    u = np.zeros(n_leds, dtype=np.float64)
    a = np.zeros(len(Y), dtype=np.float64)
    garde = OK.copy()
    for passe in range(8):
        if passe >= 1:
            res = np.where(OK, Y - u[L_id] - a[:, None], np.nan)
            # Quantiles Q20..Q70 par ligne
            n_ok = OK.sum(axis=1)
            trie = np.sort(np.where(OK, res, np.inf), axis=1)
            q20 = trie[np.arange(len(Y)), np.floor(0.20 * np.maximum(n_ok - 1, 0)).astype(int)]
            q70 = trie[np.arange(len(Y)), np.floor(0.70 * np.maximum(n_ok - 1, 0)).astype(int)]
            garde = OK & (res >= q20[:, None] - 1e-12) & (res <= q70[:, None] + 1e-12)
            trop_peu = garde.sum(axis=1) < 3
            garde[trop_peu] = OK[trop_peu]

        cnt_m = np.bincount(L_id[garde], minlength=n_leds)
        if not (cnt_m > 0).any():
            return gains_un
        if passe < 5:
            vals = np.where(garde, Y - u[L_id], np.nan)
            n_g = garde.sum(axis=1)
            trie = np.sort(np.where(garde, vals, np.inf), axis=1)
            a = np.where(n_g > 0, trie[np.arange(len(Y)), np.maximum(n_g // 2, 0)], 0.0)
            reste = Y - a[:, None]
            for m in np.flatnonzero(cnt_m > 0):
                u[m] = float(np.median(reste[garde & (L_id == m)]))
        else:
            # Complement de Schur exact (CPU, matrice M x M avec M ~ 30)
            n_l = garde.sum(axis=1).astype(np.float64)
            ok_l = n_l > 0
            y0 = np.where(garde[ok_l], Y[ok_l], 0.0)
            moy = y0.sum(axis=1) / n_l[ok_l]
            rr, cc = np.nonzero(garde[ok_l])
            l_sel = L_id[ok_l][rr, cc]
            onehot = np.zeros((int(ok_l.sum()), n_leds), dtype=np.float64)
            onehot[rr, l_sel] = 1.0
            s_led = onehot / np.sqrt(n_l[ok_l])[:, None]
            K = np.diag(onehot.sum(axis=0)) - s_led.T @ s_led
            rhs = np.zeros(n_leds, dtype=np.float64)
            np.add.at(rhs, l_sel, (y0 - moy[:, None])[rr, cc])
            vals_e, vecs_e = np.linalg.eigh(K)
            inv_e = np.where(vals_e > 1e-9 * max(vals_e.max(), 1.0), 1.0 / np.where(vals_e > 0, vals_e, 1.0), 0.0)
            u = vecs_e @ (inv_e * (vecs_e.T @ rhs))
            a = np.zeros(len(Y), dtype=np.float64)
            a[ok_l] = moy - (onehot * u[None, :]).sum(axis=1) / n_l[ok_l]

        avec = cnt_m > 0
        u[avec] -= u[avec].mean()
        u[~avec] = 0.0

    return np.clip(np.exp(u), 0.4, 2.5)


# ---------------------------------------------------------------- micro-pentes F1-4 lineaires hors-speculaire

def _resoudre_3x3_ferme(A: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a00, a01, a02 = A[:, 0, 0], A[:, 0, 1], A[:, 0, 2]
    a11, a12, a22 = A[:, 1, 1], A[:, 1, 2], A[:, 2, 2]
    c00 = a11 * a22 - a12 * a12
    c01 = a02 * a12 - a01 * a22
    c02 = a01 * a12 - a02 * a11
    c11 = a00 * a22 - a02 * a02
    c12 = a01 * a02 - a00 * a12
    c22 = a00 * a11 - a01 * a01
    det = a00 * c00 + a01 * c01 + a02 * c02
    trace = a00 + a11 + a22
    ok = np.isfinite(det) & (det > 1e-9 * np.maximum(trace, 1e-30) ** 3)
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    x = np.stack(
        [
            c00 * b[:, 0] + c01 * b[:, 1] + c02 * b[:, 2],
            c01 * b[:, 0] + c11 * b[:, 1] + c12 * b[:, 2],
            c02 * b[:, 0] + c12 * b[:, 1] + c22 * b[:, 2],
        ],
        axis=1,
    ) * inv[:, None]
    return x, ok


def _lisser_2d_nan(vals: np.ndarray, ys: np.ndarray, xs: np.ndarray, forme: tuple[int, int], sigma: float) -> np.ndarray:
    ok = np.isfinite(vals)
    num = np.zeros(forme, dtype=np.float64)
    den = np.zeros(forme, dtype=np.float64)
    num[ys[ok], xs[ok]] = vals[ok]
    den[ys[ok], xs[ok]] = 1.0
    num = ndimage.gaussian_filter(num, sigma, mode="constant")
    den = ndimage.gaussian_filter(den, sigma, mode="constant")
    out = np.divide(num, den, out=np.full(forme, np.nan), where=den > 1e-9)
    return out[ys, xs]


def extraire_micro_relief_f14_pose0(
    rvb: np.ndarray,
    E: np.ndarray,
    l_dir: np.ndarray,
    normales: np.ndarray,
    cos_th: np.ndarray,
    valide: np.ndarray,
    hit_y: np.ndarray,
    hit_x: np.ndarray,
    forme: tuple[int, int],
    pas_mm: float,
    comp: np.ndarray,
    n_reg: int,
    seuil_diffus_deg: float = 28.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Extracteur lineaire hors-speculaire F1-4 sur la pose cible -> `micro_feat [R, 6]` + `t_aniso [R, 3]`.

    Conforme au Lemme F1-4 (`DEEP_DIVE_BLUEPRINTS.md`) : zero log-ratio inter-pixels,
    soustraction passe-haut et compensation affine `[1, rho_hf]` pour garantir ~0 sur un imprime plat verni.
    """
    n_px = len(normales)
    rad = rvb.mean(axis=-1).astype(np.float64)  # [N_px, M]
    cos_seuil = math.cos(math.radians(seuil_diffus_deg))
    nl = (l_dir * normales[:, None, :]).sum(axis=-1)
    ok = valide & (cos_th <= cos_seuil) & (E > 0) & (nl > 0.20) & np.isfinite(rad)

    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(ok, rad / np.maximum(E * nl, 1e-12), np.nan)
    n_ok = ok.sum(axis=1)
    trie = np.sort(np.where(ok, ratio, np.inf), axis=1)
    rho = np.where(n_ok >= 4, trie[np.arange(n_px), np.maximum(n_ok // 2, 0)], np.nan)
    q75 = np.where(n_ok >= 4, trie[np.arange(n_px), np.floor(0.75 * np.maximum(n_ok - 1, 0)).astype(int)], np.nan)
    # Exclure aussi le quartile superieur par pixel contre toute queue speculaire residuelle
    ok &= np.isfinite(rho)[:, None] & (rho[:, None] > 1e-5) & (ratio <= q75[:, None] + 1e-12)

    ref = np.where(np.abs(normales[:, :1]) < 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    t1 = normer(ref - (ref * normales).sum(axis=1, keepdims=True) * normales)
    t2 = np.cross(normales, t1)
    l1 = (l_dir * t1[:, None, :]).sum(axis=-1)
    l2 = (l_dir * t2[:, None, :]).sum(axis=-1)

    rho0 = np.where(np.isfinite(rho), rho, 0.0)[:, None]
    r_ie = np.where(ok, rad / np.maximum(E, 1e-12), 0.0)
    e_res = np.where(ok, r_ie - rho0 * nl, 0.0)
    base = np.where(ok[..., None], np.stack([nl, rho0 * l1, rho0 * l2], axis=-1), 0.0)
    A = np.einsum("nmi,nmj->nij", base, base)
    b = np.einsum("nmi,nm->ni", base, e_res)
    coef, bien = _resoudre_3x3_ferme(A, b)
    bien &= ok.sum(axis=1) >= 4

    pred_e = np.einsum("nmi,ni->nm", base, np.where(bien[:, None], coef, 0.0))
    abs_res = np.where(ok, np.abs(e_res - pred_e), np.nan)
    n_k = ok.sum(axis=1)
    trie_r = np.sort(np.where(ok, abs_res, np.inf), axis=1)
    med_r = np.where(bien, trie_r[np.arange(n_px), np.maximum(n_k // 2, 0)], np.nan)
    trie_nl = np.sort(np.where(ok, nl, np.inf), axis=1)
    nl_med = np.where(bien, trie_nl[np.arange(n_px), np.maximum(n_k // 2, 0)], 1.0)
    sh_mad = np.where(bien, 1.4826 * med_r / np.maximum(rho0[:, 0] * nl_med, 1e-5), np.nan)

    pente = np.where(bien[:, None], np.clip(coef[:, 1:3], -2.0, 2.0), np.nan)
    sigma_px = max(1.0, 1.5 / max(pas_mm, 1e-3))
    hf = np.full((n_px, 2), np.nan, dtype=np.float64)
    rho_hf = rho - _lisser_2d_nan(rho, hit_y, hit_x, forme, sigma_px)
    rho_hf0 = np.where(np.isfinite(rho_hf), rho_hf, 0.0)
    m_rho = float(np.nanmean(rho)) if np.isfinite(rho).any() else 1.0
    reg = (0.02 * m_rho) ** 2
    var_r = _lisser_2d_nan(np.where(np.isfinite(rho_hf), rho_hf0**2, np.nan), hit_y, hit_x, forme, sigma_px)
    for k in range(2):
        g_hf = pente[:, k] - _lisser_2d_nan(pente[:, k], hit_y, hit_x, forme, sigma_px)
        cov = _lisser_2d_nan(np.where(np.isfinite(g_hf) & np.isfinite(rho_hf), g_hf * rho_hf0, np.nan), hit_y, hit_x, forme, sigma_px)
        beta = np.where(np.isfinite(cov) & np.isfinite(var_r), cov / (var_r + reg), 0.0)
        hf[:, k] = g_hf - beta * rho_hf0

    # Agregation par surfel en tenseur de structure 2x2 invariant en rotation (formule fermee, ZERO eigvalsh!)
    S = csr_matrix((np.ones(n_px, dtype=np.float64), (comp, np.arange(n_px))), shape=(n_reg, n_px))
    bon = np.isfinite(hf).all(axis=1)
    g0 = np.where(bon, hf[:, 0], 0.0)
    g1 = np.where(bon, hf[:, 1], 0.0)
    g2 = g0 * g0 + g1 * g1
    cnt = np.asarray(S @ bon.astype(np.float64)).ravel()
    ok_r = cnt > 0
    mxx = np.divide(np.asarray(S @ (g0 * g0)).ravel(), cnt, out=np.zeros(n_reg), where=ok_r)
    myy = np.divide(np.asarray(S @ (g1 * g1)).ravel(), cnt, out=np.zeros(n_reg), where=ok_r)
    mxy = np.divide(np.asarray(S @ (g0 * g1)).ravel(), cnt, out=np.zeros(n_reg), where=ok_r)
    m4 = np.divide(np.asarray(S @ (g2 * g2)).ravel(), cnt, out=np.zeros(n_reg), where=ok_r)
    sh_ok = np.isfinite(sh_mad)
    sh_cnt = np.asarray(S @ sh_ok.astype(np.float64)).ravel()
    sh_r = np.divide(np.asarray(S @ np.where(sh_ok, sh_mad, 0.0)).ravel(), sh_cnt, out=np.zeros(n_reg), where=sh_cnt > 0)

    tr = mxx + myy
    disc = np.sqrt(np.maximum((mxx - myy) ** 2 + 4.0 * mxy * mxy, 0.0))
    l_max = np.sqrt(np.maximum(0.5 * (tr + disc), 0.0))
    l_min = np.sqrt(np.maximum(0.5 * (tr - disc), 0.0))
    aniso = np.divide(disc, tr + 1e-8)
    kurt = np.clip(np.divide(m4, tr * tr + 1e-8) - 2.0, -2.0, 10.0)
    rms_g = np.sqrt(np.maximum(tr, 0.0))

    # Orientation principale de la trame dans le repere 3D (alignement GGX anisotrope)
    angle = 0.5 * np.arctan2(2.0 * mxy, mxx - myy)
    # Moyenne des tangentes t1, t2 par surfel
    t1_r = normer(np.asarray(S @ t1))
    t2_r = normer(np.asarray(S @ t2))
    t_aniso = normer(np.cos(angle)[:, None] * t1_r + np.sin(angle)[:, None] * t2_r)

    micro_feat = np.stack(
        [
            np.log1p(l_max / 0.05),
            np.log1p(l_min / 0.05),
            aniso,
            np.log1p(np.maximum(sh_r, 0.0) / 0.05),
            kurt / 5.0,
            np.log1p(rms_g / 0.05),
        ],
        axis=1,
    ).astype(np.float32)
    return micro_feat, t_aniso.astype(np.float32)


def _bilineaire_stack(imgs: np.ndarray, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Interpolation bilineaire d'un lot `[M, H, W, 3]` aux coordonnees `xy [N, 2]`.

    Renvoie `(valeurs [N, M, 3], max_coin [N, M])`.
    """
    x0 = np.floor(xy[:, 0]).astype(np.int64)
    y0 = np.floor(xy[:, 1]).astype(np.int64)
    ax = (xy[:, 0] - x0).astype(np.float32)[:, None, None]
    ay = (xy[:, 1] - y0).astype(np.float32)[:, None, None]
    # imgs[:, y, x, :] -> [M, N, 3] -> transpose [N, M, 3]
    c00 = np.transpose(imgs[:, y0, x0, :], (1, 0, 2))
    c10 = np.transpose(imgs[:, y0, x0 + 1, :], (1, 0, 2))
    c01 = np.transpose(imgs[:, y0 + 1, x0, :], (1, 0, 2))
    c11 = np.transpose(imgs[:, y0 + 1, x0 + 1, :], (1, 0, 2))
    val = (c00 * (1.0 - ax) + c10 * ax) * (1.0 - ay) + (c01 * (1.0 - ax) + c11 * ax) * ay
    maxi = np.maximum(np.maximum(c00.max(axis=-1), c10.max(axis=-1)), np.maximum(c01.max(axis=-1), c11.max(axis=-1)))
    return val, maxi


def _estimer_teinte_speculaire(imgs_pose0: np.ndarray, masque0: np.ndarray) -> np.ndarray:
    """Estime la teinte de l'eclairage depuis l'exces speculaire (max - mediane par pixel) sur la pose 0."""
    pix = imgs_pose0[:, masque0, :]  # [M, N_m, 3]
    if pix.shape[1] < 10:
        return np.ones(3, dtype=np.float32)
    # Soustraire la mediane par pixel (composante diffuse) pour isoler les vrais reflets achromatiques
    med_px = np.median(pix, axis=0, keepdims=True)
    exc = np.maximum(pix - med_px, 0.0)
    lum = exc.mean(axis=-1)
    q99 = float(np.quantile(lum, 0.995))
    fort = exc[lum >= q99]
    if len(fort) < 10 or q99 < 1e-4:
        return np.ones(3, dtype=np.float32)
    teinte = np.median(fort, axis=0).astype(np.float32)
    return teinte / max(float(teinte.mean()), 1e-6)


def extraire_cache_scene(
    jeu: str,
    objet: str,
    tier: str = "d8",
    n_vues: int = 8,
    pose_cible: int = 0,
    taille_surfel_mm: float = 1.6,
    seuil_saturation: float = 0.90,
    ray_backend: str = "auto",
    recolor_perm: tuple[int, int, int] | None = None,
    c_led_recol: tuple[float, float, float] | None = None,
    inclure_2rebonds: bool = True,
    sortie_npz: Path | None = None,
    recoloration_exr: str | None = None,
    poses: list[int] | None = None,
    strategie_vues: str = "reparties",
) -> dict[str, Any]:
    """Extrait le cache complet d'un objet (surfels, rayons multi-vues, 2 rebonds BVH, F1-4) sous `GARDE_VERITE`."""
    verifier_scene_autorisee(objet)
    t0 = time.perf_counter()

    with GARDE_VERITE:
        scene = charger_scene(jeu, objet, tier=tier)
        if poses is None:
            poses = selectionner_poses(scene.C, pose_cible=pose_cible, n_vues=n_vues)
        elif len(poses) != n_vues or len(set(poses)) != n_vues or poses[0] != pose_cible:
            raise ValueError("Poses imposées incompatibles avec n_vues ou la pose cible")
        raycaster = MeshRaycaster(scene.maillage, backend=ray_backend)
        n_m = len(scene.led_pos)
        n_v = len(poses)

        # 1. Lancer de rayons camera sur la pose cible
        masque0 = scene.masque(pose_cible)
        vy, vx = np.nonzero(masque0)
        d_loc = np.stack([(vx - scene.cx) / scene.f, (vy - scene.cy) / scene.f, np.ones(len(vx))], axis=1)
        dirs0 = normer(d_loc @ scene.R[pose_cible].T)
        orig0 = np.broadcast_to(scene.C[pose_cible], dirs0.shape)
        hit0, t0_hit, faces0 = raycaster.first_hit(orig0, dirs0)
        idx_h = np.flatnonzero(hit0)
        hit_y = vy[idx_h]
        hit_x = vx[idx_h]
        points = orig0[idx_h] + t0_hit[idx_h, None] * dirs0[idx_h]
        faces_h = faces0[idx_h]

        if scene.est_sphere and scene.sphere_centre is not None:
            n_geo = normer(points - scene.sphere_centre[None, :])
            n_smooth = n_geo.copy()
        else:
            n_geo = np.asarray(scene.maillage.face_normals[faces_h], dtype=np.float64).copy()
            vers_cam = -dirs0[idx_h]
            n_geo[(n_geo * vers_cam).sum(axis=1) < 0] *= -1.0
            n_smooth = lisser_normales_aretes(scene.maillage, points, n_geo, rayon_mm=0.25, cos_min=0.85)

        dist_cam = np.linalg.norm(scene.C[pose_cible] - points, axis=1)
        pas_mm = float(np.median(dist_cam) / scene.f) if len(dist_cam) else 0.5
        n_px = len(points)

        # 2. Decoupage geometrique en surfels compacts (ZERO couleur)
        aretes_lisses, aretes_toutes = _aretes_pixels_geom(hit_y, hit_x, points, n_smooth, masque0.shape, pas_mm)
        comp = decouper_surfels_geometriques(points, n_smooth, aretes_lisses, taille_mm=taille_surfel_mm, min_px=4)
        n_reg = int(comp.max()) + 1 if n_px > 0 else 0

        # Projection pixel 100 % sur masque0 (Q16)
        carte_surfels = np.full(masque0.shape, -1, dtype=np.int32)
        if n_px > 0:
            touche = np.zeros(masque0.shape, dtype=bool)
            touche[hit_y, hit_x] = True
            carte_surfels[hit_y, hit_x] = comp
            manque = masque0 & ~touche
            if manque.any():
                idx_edt = ndimage.distance_transform_edt(~touche, return_indices=True)[1]
                carte_surfels[manque] = carte_surfels[idx_edt[0][manque], idx_edt[1][manque]]
        else:
            carte_surfels[masque0] = 0

        S = csr_matrix((np.ones(n_px, dtype=np.float64), (comp, np.arange(n_px))), shape=(n_reg, n_px))
        poids_px = np.asarray(S.sum(axis=1)).ravel()
        areas_mm2 = (poids_px * (pas_mm * pas_mm)).astype(np.float32)
        centres_3d = (np.asarray(S @ points) / np.maximum(poids_px, 1.0)[:, None]).astype(np.float64)
        nm_acc = np.asarray(S @ n_smooth)
        normales_reg = normer(nm_acc)

        # Graphe d'adjacence sur surfels (sur `aretes_toutes` pour relier les facettes de `s04`!)
        if len(aretes_toutes):
            ra, rb = comp[aretes_toutes[:, 0]], comp[aretes_toutes[:, 1]]
            diff = ra != rb
            if diff.any():
                paires = np.column_stack((np.minimum(ra[diff], rb[diff]), np.maximum(ra[diff], rb[diff])))
                aretes_reg, longueurs_reg = np.unique(paires, axis=0, return_counts=True)
                aretes_reg = aretes_reg.astype(np.int32)
                longueurs_reg = longueurs_reg.astype(np.float32)
            else:
                aretes_reg = np.zeros((0, 2), dtype=np.int32)
                longueurs_reg = np.zeros(0, dtype=np.float32)
        else:
            aretes_reg = np.zeros((0, 2), dtype=np.int32)
            longueurs_reg = np.zeros(0, dtype=np.float32)

        # 3. Plateau tournant (100 % P8)
        u_up, z_floor, obj_center = estimer_plateau(scene.C, np.asarray(scene.maillage.vertices))

        # 4. Mesures multi-vues agregees par surfel (`[R, V*M, ...]`)
        t_tot = n_v * n_m
        I_obs = np.zeros((n_reg, t_tot, 3), dtype=np.float32)
        E_arr = np.zeros((n_reg, t_tot), dtype=np.float32)
        l_arr = np.zeros((n_reg, t_tot, 3), dtype=np.float32)
        v_arr = np.zeros((n_reg, t_tot, 3), dtype=np.float32)
        nl_arr = np.zeros((n_reg, t_tot), dtype=np.float32)
        nv_arr = np.zeros((n_reg, t_tot), dtype=np.float32)
        cos_th_arr = np.zeros((n_reg, t_tot), dtype=np.float32)
        cos_td_arr = np.zeros((n_reg, t_tot), dtype=np.float32)
        valid_arr = np.zeros((n_reg, t_tot), dtype=bool)
        sat_frac_arr = np.zeros((n_reg, t_tot), dtype=np.float32)
        sat_floor_arr = np.zeros((n_reg, t_tot), dtype=np.float32)
        pose_id_arr = np.repeat(np.arange(n_v, dtype=np.int32), n_m)
        led_id_arr = np.tile(np.arange(n_m, dtype=np.int32), n_v)

        rgb_moy_img = np.zeros((*masque0.shape, 3), dtype=np.float32)
        micro_feat = np.zeros((n_reg, 6), dtype=np.float32)
        t_aniso = np.zeros((n_reg, 3), dtype=np.float32)
        teinte_recol: np.ndarray | None = None
        recol_delta_rel = 0.0

        for vi, pose_k in enumerate(poses):
            imgs, dark = scene.images_pose(pose_k)
            imgs = imgs - dark[None, :, :, :]

            if recoloration_exr is not None:
                if recolor_perm is not None:
                    raise ValueError("Deux transformations P1 demandées sur les mêmes images")
                m_k = scene.masque(pose_k)
                recol = recolorer_exr(imgs, m_k, recoloration_exr)
                if vi == 0:
                    recol_delta_rel = float(
                        np.abs(recol[:, m_k] - imgs[:, m_k]).mean() / max(float(np.abs(imgs[:, m_k]).mean()), 1e-9)
                    )
                imgs = recol

            if recolor_perm is not None:
                if teinte_recol is None:
                    if c_led_recol is not None:
                        teinte_recol = np.asarray(c_led_recol, dtype=np.float32)
                        teinte_recol = teinte_recol / max(float(teinte_recol.mean()), 1e-6)
                    else:
                        teinte_recol = _estimer_teinte_speculaire(imgs, scene.masque(pose_k))
                imgs_orig = imgs.copy()
                # Balance des blancs -> permutation cyclique RVB -> restauration teinte LED
                # Le reflet dielectrique achromatique est EXACTEMENT conserve, les albedos diffus sont permutes!
                wb = imgs / np.maximum(teinte_recol[None, None, None, :], 1e-4)
                wb_perm = wb[..., list(recolor_perm)]
                imgs = wb_perm * teinte_recol[None, None, None, :]
                if vi == 0:
                    m_k = scene.masque(pose_k)
                    recol_delta_rel = float(
                        np.abs(imgs[:, m_k] - imgs_orig[:, m_k]).mean()
                        / max(float(np.abs(imgs_orig[:, m_k]).mean()), 1e-9)
                    )

            # Visibilite camera des pixels 3D dans la pose `pose_k`
            pc = (points - scene.C[pose_k]) @ scene.R[pose_k]
            z_cam = pc[:, 2]
            v_vec = scene.C[pose_k][None, :] - points
            d_cam = np.linalg.norm(v_vec, axis=1)
            v_dir = v_vec / np.maximum(d_cam[:, None], 1e-9)
            with np.errstate(divide="ignore", invalid="ignore"):
                xy = scene.f * pc[:, :2] / np.maximum(z_cam[:, None], 1e-6) + np.array([scene.cx, scene.cy])
            nv_px = (n_smooth * v_dir).sum(axis=1)
            ok_vis = (
                (z_cam > 0)
                & ((n_geo * v_dir).sum(axis=1) > 0.05)
                & (nv_px >= 0.18)
                & (xy[:, 0] >= 0)
                & (xy[:, 0] < scene.largeur - 1)
                & (xy[:, 1] >= 0)
                & (xy[:, 1] < scene.hauteur - 1)
            )
            masque_k = scene.masque(pose_k)
            idx_cand = np.flatnonzero(ok_vis)
            if len(idx_cand):
                x0i = np.floor(xy[idx_cand, 0]).astype(int)
                y0i = np.floor(xy[idx_cand, 1]).astype(int)
                in_m = (
                    masque_k[y0i, x0i]
                    & masque_k[y0i, x0i + 1]
                    & masque_k[y0i + 1, x0i]
                    & masque_k[y0i + 1, x0i + 1]
                )
                ok_vis[idx_cand[~in_m]] = False
            if pose_k != pose_cible:
                idx_c2 = np.flatnonzero(ok_vis)
                if len(idx_c2):
                    occ_cam, _, _ = raycaster.first_hit(
                        points[idx_c2] + DECALAGE_RAYON_MM * n_geo[idx_c2],
                        v_dir[idx_c2],
                        max_dist=d_cam[idx_c2] - MARGE_DIST_LED_MM,
                    )
                    ok_vis[idx_c2[occ_cam]] = False

            idx_v = np.flatnonzero(ok_vis)
            if len(idx_v) == 0:
                continue

            pts_v = points[idx_v]
            ns_v = n_smooth[idx_v]
            ng_v = n_geo[idx_v]
            vd_v = v_dir[idx_v]
            nv_v = nv_px[idx_v]
            comp_v = comp[idx_v]

            sources = scene.C[pose_k] + scene.led_pos @ scene.R[pose_k].T  # [M, 3]
            axes = scene.led_axe @ scene.R[pose_k].T  # [M, 3]
            l_vec = sources[None, :, :] - pts_v[:, None, :]  # [Nv, M, 3]
            d_led = np.linalg.norm(l_vec, axis=-1)
            l_dir = l_vec / np.maximum(d_led[..., None], 1e-9)
            cone = np.clip(-(l_dir * axes[None, :, :]).sum(axis=-1), 0.0, None) ** scene.led_mu[None, :]
            E_v = scene.led_i0[None, :] * cone / np.maximum(d_led * d_led, 1e-6)
            nl_v = (l_dir * ns_v[:, None, :]).sum(axis=-1)
            nl_geo = (l_dir * ng_v[:, None, :]).sum(axis=-1)
            h_vec = normer(l_dir + vd_v[:, None, :])
            cos_th_v = np.clip((h_vec * ns_v[:, None, :]).sum(axis=-1), -1.0, 1.0)
            cos_td_v = np.clip((l_dir * h_vec).sum(axis=-1), -1.0, 1.0)

            # Ombres portees exactes (t < d_led - 0.15 mm) + plateau tournant (P8)
            ok_led = (nl_v >= 0.18) & (nl_geo > 0.02) & (E_v > 0) & (~scene.exclues[pose_k][None, :])
            # Raycast d'ombre sur un sous-echantillon ou tous les pixels visibles (rapide avec Embree; par surfel sinon)
            # Pour allier precision et vitesse : on lance les rayons d'ombre directement depuis les pixels visibles
            # en mode Embree, et depuis les centres de surfels si repli CPU pur.
            if raycaster.backend == "embree" and len(idx_v) <= 220_000:
                ii, ll = np.nonzero(ok_led)
                if len(ii):
                    orig_s = pts_v[ii] + DECALAGE_RAYON_MM * ng_v[ii]
                    dirs_s = l_dir[ii, ll]
                    dist_s = d_led[ii, ll]
                    hit_s, _, _ = raycaster.first_hit(orig_s, dirs_s, max_dist=dist_s - MARGE_DIST_LED_MM)
                    hit_p = ombre_plateau(orig_s, dirs_s, dist_s, u_up, z_floor, obj_center)
                    ombre_s = hit_s | hit_p
                    ok_led[ii[ombre_s], ll[ombre_s]] = False
            else:
                # Lancer par surfel (4000 * 30 = 120k rayons au lieu de 3M, ultra rapide sur GPU/CPU!)
                l_reg = sources[None, :, :] - centres_3d[:, None, :]
                d_reg = np.linalg.norm(l_reg, axis=-1)
                ld_reg = l_reg / np.maximum(d_reg[..., None], 1e-9)
                nl_reg = (ld_reg * normales_reg[:, None, :]).sum(axis=-1)
                cand_r = (nl_reg > 0.05) & (~scene.exclues[pose_k][None, :])
                ri, mi = np.nonzero(cand_r)
                ombre_reg = np.zeros((n_reg, n_m), dtype=bool)
                if len(ri):
                    orig_r = centres_3d[ri] + DECALAGE_RAYON_MM * normales_reg[ri]
                    hit_r, _, _ = raycaster.first_hit(orig_r, ld_reg[ri, mi], max_dist=d_reg[ri, mi] - MARGE_DIST_LED_MM)
                    hit_pr = ombre_plateau(orig_r, ld_reg[ri, mi], d_reg[ri, mi], u_up, z_floor, obj_center)
                    ombre_reg[ri[hit_r | hit_pr], mi[hit_r | hit_pr]] = True
                ok_led &= ~ombre_reg[comp_v]

            rvb_v, max_coin = _bilineaire_stack(imgs, xy[idx_v])
            ok_led &= np.isfinite(rvb_v).all(axis=-1)
            sat_v = max_coin >= seuil_saturation

            # Image RGB moyenne sur pose 0 pour diagnostics visuels + micro-pentes F1-4
            if vi == 0:
                cnt_px = ok_led.sum(axis=1)
                somme_px = np.where(ok_led[..., None], np.maximum(rvb_v, 0.0), 0.0).sum(axis=1)
                ok_p0 = cnt_px > 0
                rgb_moy_img[hit_y[idx_v[ok_p0]], hit_x[idx_v[ok_p0]]] = (
                    somme_px[ok_p0] / cnt_px[ok_p0, None]
                ).astype(np.float32)

                # Micro-pentes F1-4 sur tous les pixels pose 0
                if len(idx_v) == n_px:
                    micro_feat, t_aniso = extraire_micro_relief_f14_pose0(
                        rvb_v, E_v, l_dir, ns_v, cos_th_v, ok_led & (~sat_v),
                        hit_y, hit_x, masque0.shape, pas_mm, comp, n_reg,
                    )
                else:
                    # Remapper sur n_px complet
                    rvb_full = np.zeros((n_px, n_m, 3), dtype=np.float32)
                    E_full = np.zeros((n_px, n_m), dtype=np.float32)
                    l_full = np.zeros((n_px, n_m, 3), dtype=np.float32)
                    ct_full = np.zeros((n_px, n_m), dtype=np.float32)
                    ok_full = np.zeros((n_px, n_m), dtype=bool)
                    rvb_full[idx_v] = rvb_v
                    E_full[idx_v] = E_v
                    l_full[idx_v] = l_dir
                    ct_full[idx_v] = cos_th_v
                    ok_full[idx_v] = ok_led & (~sat_v)
                    micro_feat, t_aniso = extraire_micro_relief_f14_pose0(
                        rvb_full, E_full, l_full, n_smooth, ct_full, ok_full,
                        hit_y, hit_x, masque0.shape, pas_mm, comp, n_reg,
                    )

            # Agregation exacte par surfel pour la vue `vi`
            S_v = csr_matrix((np.ones(len(idx_v), dtype=np.float64), (comp_v, np.arange(len(idx_v)))), shape=(n_reg, len(idx_v)))
            col_slice = slice(vi * n_m, (vi + 1) * n_m)

            cnt_all = np.asarray(S_v @ ok_led.astype(np.float64))  # [R, M]
            cnt_sat = np.asarray(S_v @ (ok_led & sat_v).astype(np.float64))  # [R, M]
            ns_mask = ok_led & (~sat_v)
            cnt_ns = np.asarray(S_v @ ns_mask.astype(np.float64))  # [R, M]

            # Pour la moyenne d'intensite : utiliser les pixels non satures s'il y en a >= 50 %, sinon tous (censure Tobit)
            use_all = cnt_sat > 0.25 * np.maximum(cnt_all, 1.0)
            w_pix = np.where(use_all[comp_v], ok_led, ns_mask).astype(np.float64)
            w_den = np.maximum(np.asarray(S_v @ w_pix), 1.0)

            for c in range(3):
                I_obs[:, col_slice, c] = (np.asarray(S_v @ (rvb_v[:, :, c] * w_pix)) / w_den).astype(np.float32)

            ok_f = ok_led.astype(np.float64)
            den_all = np.maximum(cnt_all, 1.0)
            E_arr[:, col_slice] = (np.asarray(S_v @ (E_v * ok_f)) / den_all).astype(np.float32)
            nl_arr[:, col_slice] = (np.asarray(S_v @ (nl_v * ok_f)) / den_all).astype(np.float32)
            nv_reg_v = np.asarray(S_v @ (nv_v[:, None] * ok_f)) / den_all
            nv_arr[:, col_slice] = nv_reg_v.astype(np.float32)
            cos_th_arr[:, col_slice] = (np.asarray(S_v @ (cos_th_v * ok_f)) / den_all).astype(np.float32)
            cos_td_arr[:, col_slice] = (np.asarray(S_v @ (cos_td_v * ok_f)) / den_all).astype(np.float32)

            for ax in range(3):
                l_arr[:, col_slice, ax] = (np.asarray(S_v @ (l_dir[:, :, ax] * ok_f)) / den_all).astype(np.float32)
                v_arr[:, col_slice, ax] = (np.asarray(S_v @ (vd_v[:, ax : ax + 1] * ok_f)) / den_all).astype(np.float32)

            valid_arr[:, col_slice] = cnt_all >= 1.0
            sat_frac_arr[:, col_slice] = np.divide(cnt_sat, den_all, out=np.zeros_like(cnt_sat), where=cnt_all > 0).astype(np.float32)
            # Plancher de saturation en unites normalisees I / E
            sat_floor_arr[:, col_slice] = np.divide(
                float(seuil_saturation), np.maximum(E_arr[:, col_slice], 1e-6)
            ).astype(np.float32)

        # Normaliser les directions moyennes l et v sur surfels valides
        l_arr = normer(l_arr.astype(np.float64)).astype(np.float32)
        v_arr = normer(v_arr.astype(np.float64)).astype(np.float32)

        # 5. Decoupe en carre latin `64 paves x 4 groupes LED` + calibration gains LED sur `D_fit` UNIQUEMENT
        patch_id, led_group = construire_carre_latin(centres_3d, scene.led_pos, n_paves=64, n_groupes_led=4, graine=0)
        val_group_surfel = patch_id % max(int(led_group.max()) + 1, 1)  # [R]
        led_grp_t = led_group[led_id_arr]  # [T]
        val_mask = val_group_surfel[:, None] == led_grp_t[None, :]  # [R, T]
        fit_mask = ~val_mask

        gains_led = calibrer_gains_led_dfit(
            I_obs, E_arr, nl_arr, cos_th_arr, valid_arr, sat_frac_arr, pose_id_arr, led_id_arr, fit_mask, n_m
        )
        # Appliquer les gains calibres directement aux radiances observees
        I_cal = (I_obs / gains_led[led_id_arr][None, :, None]).astype(np.float32)

        # 6. Pre-tracer le transport 2 rebonds BVH (`D->D` + `D->S`) avec albedo initial hors-reflet sur D_fit
        cos25 = math.cos(math.radians(25.0))
        ok_diff = valid_arr & fit_mask & (sat_frac_arr < 0.05) & (cos_th_arr <= cos25) & (nl_arr > 0.2) & (E_arr > 0)
        rho0_surf = np.full((n_reg, 3), np.nan, dtype=np.float64)
        for c in range(3):
            ratio_c = np.where(ok_diff, I_cal[:, :, c] / np.maximum(E_arr * nl_arr, 1e-12), np.nan)
            n_c = ok_diff.sum(axis=1)
            trie_c = np.sort(np.where(ok_diff, ratio_c, np.inf), axis=1)
            rho0_surf[:, c] = np.where(n_c >= 3, trie_c[np.arange(n_reg), np.maximum(n_c // 2, 0)], np.nan)
        rho0_surf = np.clip(np.nan_to_num(rho0_surf, nan=0.0), 0.0, None)

        if inclure_2rebonds:
            b2 = pretracer_transport_2rebonds(
                raycaster=raycaster,
                surfel_pts=centres_3d,
                surfel_nrm=normales_reg,
                surfel_rho0=rho0_surf,
                poses_R=scene.R[poses],
                poses_C=scene.C[poses],
                led_pos=scene.led_pos,
                led_axe=scene.led_axe,
                led_mu=scene.led_mu,
                led_i0=scene.led_i0,
                exclues_poses=scene.exclues[poses],
                u_up=u_up,
                z_floor=z_floor,
                obj_center=obj_center,
                n_macro=512,
                n_hemi=64,
                graine=0,
            )
            ao = b2["ao"]
            e_dd = b2["e_dd"].reshape(n_reg, t_tot, 3)
            e_ds_narrow = b2["e_ds_narrow"].reshape(n_reg, t_tot, 3)
            e_ds_broad = b2["e_ds_broad"].reshape(n_reg, t_tot, 3)
        else:
            ao = np.ones(n_reg, dtype=np.float32)
            e_dd = np.zeros((n_reg, t_tot, 3), dtype=np.float32)
            e_ds_narrow = np.zeros((n_reg, t_tot, 3), dtype=np.float32)
            e_ds_broad = np.zeros((n_reg, t_tot, 3), dtype=np.float32)

        verite_count = GARDE_VERITE.verite_open_count

    cache: dict[str, Any] = {
        "I_cal": I_cal.astype(np.float16),
        "E": E_arr.astype(np.float32),
        "l_dir": l_arr.astype(np.float16),
        "v_dir": v_arr.astype(np.float16),
        "nl": nl_arr.astype(np.float16),
        "nv": nv_arr.astype(np.float16),
        "cos_th": cos_th_arr.astype(np.float16),
        "cos_td": cos_td_arr.astype(np.float16),
        "valid": valid_arr,
        "sat_frac": sat_frac_arr.astype(np.float16),
        "sat_floor": sat_floor_arr.astype(np.float32),
        "pose_id": pose_id_arr,
        "led_id": led_id_arr,
        "patch_id": patch_id,
        "led_group": led_group,
        "fit_mask": fit_mask,
        "val_mask": val_mask,
        "gains_led": gains_led.astype(np.float32),
        "ao": ao.astype(np.float32),
        "e_dd": e_dd.astype(np.float16),
        "e_ds_narrow": e_ds_narrow.astype(np.float16),
        "e_ds_broad": e_ds_broad.astype(np.float16),
        "micro_feat": micro_feat.astype(np.float32),
        "t_aniso": t_aniso.astype(np.float32),
        "centres_3d": centres_3d.astype(np.float32),
        "normales": normales_reg.astype(np.float32),
        "areas_mm2": areas_mm2.astype(np.float32),
        "aretes": aretes_reg.astype(np.int32),
        "longueurs_aretes": longueurs_reg.astype(np.float32),
        "carte_surfels": carte_surfels.astype(np.int32),
        "masque": masque0.astype(bool),
        "rgb_moy": rgb_moy_img.astype(np.float16),
        "meta_json": np.array(
            json.dumps(
                {
                    "jeu": jeu,
                    "objet": objet,
                    "tier": tier,
                    "n_vues": int(n_v),
                    "poses": [int(p) for p in poses],
                    "strategie_vues": strategie_vues,
                    "pose_cible": int(pose_cible),
                    "n_leds": int(n_m),
                    "n_surfels": int(n_reg),
                    "pas_mm": float(pas_mm),
                    "taille_surfel_mm": float(taille_surfel_mm),
                    "seuil_saturation": float(seuil_saturation),
                    "ray_backend": raycaster.backend,
                    "ao_min": float(ao.min()) if len(ao) else 1.0,
                    "ao_mean": float(ao.mean()) if len(ao) else 1.0,
                    "recolor_perm": list(recolor_perm) if recolor_perm is not None else None,
                    "recoloration_exr": recoloration_exr,
                    "recol_delta_rel": float(recol_delta_rel),
                    "verite_open_count": int(verite_count),
                    "duree_extraction_s": float(time.perf_counter() - t0),
                }
            )
        ),
    }

    if sortie_npz is not None:
        sortie_npz = Path(sortie_npz)
        sortie_npz.parent.mkdir(parents=True, exist_ok=True)
        tmp = sortie_npz.with_name(f"{sortie_npz.stem}.{os.getpid()}.tmp.npz")
        np.savez_compressed(tmp, **cache)
        os.replace(tmp, sortie_npz)
    return cache


def charger_cache_npz(chemin: Path) -> dict[str, Any]:
    """Charge un cache `.npz` (passe sous `GARDE_VERITE` si active)."""
    with np.load(chemin, allow_pickle=False) as z:
        out = {k: z[k] for k in z.files}
    if "meta_json" in out:
        out["meta"] = json.loads(str(out["meta_json"].item()))
    return out

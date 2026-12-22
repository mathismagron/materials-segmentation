"""Chargement OpenEXR, cameras, LED, lancer de rayons embreex et helpers multi-vues (100 % CPU, P8)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from typing import Any

import numpy as np
import OpenEXR
from PIL import Image
import trimesh

from spectral_physique.garde import verifier_scene_autorisee

try:
    from trimesh.ray.ray_pyembree import RayMeshIntersector as _EmbreexIntersector
except Exception:
    _EmbreexIntersector = None  # type: ignore[assignment]

# Convention de repere : gt.ply est dans le repere sfm.json a W = diag(1, -1, -1) pres
W_CAMERA = np.diag([1.0, -1.0, -1.0])

# Drapeaux de qualite photometrique
OMBRE = 1
NL_NEGATIF = 2
SATURE = 4
LED_EXCLUE = 8

# Poses d'evaluation deterministes partagees (V = 8)
POSES_EVAL_V8 = (0, 24, 73, 8, 10, 77, 83, 13)

# Rayons nominaux des spheres de calibration MARTINE (en mm)
RAYON_SPHERE_MM = {
    "lambertian": 60.5 / 2.0,
    "specular": 60.2 / 2.0,
}

# Modes de transformation P1 exr_v1 (alignes sur origin/fix/hybride-controle-permutation)
MODES_EXR_V1 = ("iso", "gains", "noniso3x")
VERSION_EXR_V1 = "exr_v1"

DECALAGE_RAYON_MM = 0.05
PAQUET_RAYONS = 300_000
BLOC_NORMALES = 200_000


def racine_donnees() -> Path:
    """Racine locale ou conteneur des donnees via MATERIALS_SEG_DATA."""
    if "MATERIALS_SEG_DATA" not in os.environ:
        raise RuntimeError("Variable d'environnement MATERIALS_SEG_DATA absente.")
    return Path(os.environ["MATERIALS_SEG_DATA"])


def normer(vecteurs: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    """Normalise des vecteurs selon leur dernier axe sans division par zero."""
    v = np.asarray(vecteurs, dtype=np.float64)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, eps)


def lire_exr(chemin: str | Path) -> np.ndarray:
    """Lit une image OpenEXR lineaire et renvoie un tableau float32 (H, W, 3)."""
    p = Path(chemin)
    verifier_scene_autorisee(p)
    exr = OpenEXR.File(str(p))
    canaux = exr.channels()
    if "RGB" in canaux:
        arr = np.asarray(canaux["RGB"].pixels, dtype=np.float32)
        if arr.ndim == 3 and arr.shape[2] >= 3:
            return arr[:, :, :3].copy()
    if all(c in canaux for c in ("R", "G", "B")):
        return np.stack(
            [
                np.asarray(canaux["R"].pixels, dtype=np.float32),
                np.asarray(canaux["G"].pixels, dtype=np.float32),
                np.asarray(canaux["B"].pixels, dtype=np.float32),
            ],
            axis=-1,
        )
    raise ValueError(f"Canaux RGB introuvables dans {p} : {list(canaux.keys())}")


def lire_masque(chemin: str | Path) -> np.ndarray:
    """Lit un masque binaire PNG en bool (H, W)."""
    p = Path(chemin)
    verifier_scene_autorisee(p)
    return np.asarray(Image.open(p).convert("L")) > 127


def _recoloration_diffuse_non_isometrique(rho_orig: np.ndarray, graine: int = 2026) -> np.ndarray:
    """Transformation diffuse non isometrique (inversion luminance 2,5x-3x et teinte)."""
    rho = np.maximum(np.asarray(rho_orig, dtype=np.float64), 0.0)
    lum = rho.mean(axis=-1)
    pos = lum[lum > 1e-4]
    l_med = float(np.median(pos)) if len(pos) else 0.1
    ratio = np.clip(lum / max(l_med, 1e-4), 0.05, 8.0)
    fac_lum = 0.42 + 2.15 * np.exp(-1.65 * ratio)
    if int(graine) % 2 == 0:
        perm = (2, 0, 1)
        gains = np.array([1.75, 0.48, 1.32], dtype=np.float64)
    else:
        perm = (1, 2, 0)
        gains = np.array([0.52, 1.68, 1.28], dtype=np.float64)
    rho_new = rho[..., perm] * gains * fac_lum[..., None]
    return np.where((lum > 1e-4)[..., None], rho_new, rho)


def appliquer_exr_v1(
    images: np.ndarray,
    masque: np.ndarray,
    mode: str,
    graine: int = 2026,
) -> np.ndarray:
    """Applique la transformation exr_v1 sur une pile [M, H, W, 3] apres soustraction du noir.

    Alignement exact sur `origin/fix/hybride-controle-permutation` :
    - `iso` : permutation cyclique RGB (1, 2, 0).
    - `gains` : permutation (1, 2, 0) multipliee par des gains uniformes [0.65, 1.35] (seed 42).
    - `noniso3x` : inversion non lineaire de luminance + permutation + gains asymetriques.
    """
    if mode not in MODES_EXR_V1:
        raise ValueError(f"Mode exr_v1 inconnu : {mode!r} (attendu dans {MODES_EXR_V1})")
    sortie = np.asarray(images, dtype=np.float32).copy()
    m = np.asarray(masque, dtype=bool)
    if not m.any():
        return sortie
    px = np.asarray(sortie[:, m, :], dtype=np.float64)
    med = np.median(px, axis=0)
    if mode == "noniso3x":
        cible = _recoloration_diffuse_non_isometrique(med, graine=graine)
    else:
        cible = med[:, [1, 2, 0]]
        if mode == "gains":
            cible = cible * np.random.default_rng(42).uniform(0.65, 1.35, 3)
    lumiere = np.maximum(px.mean(axis=-1), 0.0)
    niveau = np.maximum(med.mean(axis=-1), 1e-5)
    poids = np.minimum(lumiere / niveau[None, :], 1.25)
    delta = (cible - med)[None, :, :] * poids[..., None]
    sature = px.max(axis=-1, keepdims=True) >= 0.96
    sortie[:, m, :] = np.where(sature, px, np.maximum(px + delta, 0.0)).astype(np.float32)
    return sortie


class _IntersecteurLotsCPU:
    """Repli Moller-Trumbore par lots (memoire bornee) si embreex n'est pas installe."""

    def __init__(self, maillage: trimesh.Trimesh, lot_faces: int = 150_000) -> None:
        self._verts = np.ascontiguousarray(maillage.vertices, dtype=np.float32)
        self._faces = np.ascontiguousarray(maillage.faces, dtype=np.int32)
        self._lot_faces = int(lot_faces)

    def _intersecter(
        self,
        orig: np.ndarray,
        dirs: np.ndarray,
        max_t: np.ndarray | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        o64 = np.asarray(orig, dtype=np.float64)
        d64 = np.asarray(dirs, dtype=np.float64)
        n_r = len(o64)
        best_t = np.full(n_r, np.inf, dtype=np.float64) if max_t is None else max_t.astype(np.float64).copy()
        best_f = np.full(n_r, -1, dtype=np.int64)
        for f0 in range(0, len(self._faces), self._lot_faces):
            fc = self._faces[f0 : f0 + self._lot_faces]
            v0 = self._verts[fc[:, 0]].astype(np.float64)
            v1 = self._verts[fc[:, 1]].astype(np.float64)
            v2 = self._verts[fc[:, 2]].astype(np.float64)
            e1 = v1 - v0
            e2 = v2 - v0
            bmin = np.minimum(np.minimum(v0, v1), v2)
            bmax = np.maximum(np.maximum(v0, v1), v2)
            inv_d = np.where(np.abs(d64) > 1e-12, 1.0 / np.where(np.abs(d64) > 1e-12, d64, 1.0), 1e12)
            for rk in range(n_r):
                t1_b = (bmin - o64[rk]) * inv_d[rk]
                t2_b = (bmax - o64[rk]) * inv_d[rk]
                tmin = np.maximum.reduce(np.minimum(t1_b, t2_b), axis=1)
                tmax = np.minimum.reduce(np.maximum(t1_b, t2_b), axis=1)
                cand = np.flatnonzero((tmax >= np.maximum(tmin, 1e-6)) & (tmin < best_t[rk]))
                if cand.size == 0:
                    continue
                e1c, e2c, v0c = e1[cand], e2[cand], v0[cand]
                pvec = np.cross(d64[rk], e2c)
                det = (e1c * pvec).sum(axis=1)
                ok = np.abs(det) > 1e-12
                if not ok.any():
                    continue
                inv_det = 1.0 / det[ok]
                tvec = o64[rk] - v0c[ok]
                u = (tvec * pvec[ok]).sum(axis=1) * inv_det
                ok2 = (u >= -1e-6) & (u <= 1.0 + 1e-6)
                if not ok2.any():
                    continue
                qvec = np.cross(tvec[ok2], e1c[ok][ok2])
                v = (d64[rk] * qvec).sum(axis=1) * inv_det[ok2]
                ok3 = (v >= -1e-6) & (u[ok2] + v <= 1.0 + 1e-6)
                if not ok3.any():
                    continue
                t_hit = (e2c[ok][ok2][ok3] * qvec[ok3]).sum(axis=1) * inv_det[ok2][ok3]
                ok4 = (t_hit > 1e-6) & (t_hit < best_t[rk])
                if ok4.any():
                    j_min = int(np.argmin(t_hit[ok4]))
                    best_t[rk] = float(t_hit[ok4][j_min])
                    best_f[rk] = int(f0 + cand[ok][ok2][ok3][ok4][j_min])
        return best_t, best_f

    def intersects_location(
        self,
        ray_origins: np.ndarray,
        ray_directions: np.ndarray,
        multiple_hits: bool = False,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        del multiple_hits
        best_t, best_f = self._intersecter(ray_origins, ray_directions)
        idx = np.flatnonzero(best_f >= 0)
        locs = (
            np.asarray(ray_origins, dtype=np.float64)[idx]
            + best_t[idx, None] * np.asarray(ray_directions, dtype=np.float64)[idx]
        )
        return locs, idx, best_f[idx]

    def intersects_first(self, ray_origins: np.ndarray, ray_directions: np.ndarray) -> np.ndarray:
        _, best_f = self._intersecter(ray_origins, ray_directions)
        return best_f

    def intersects_any(self, ray_origins: np.ndarray, ray_directions: np.ndarray) -> np.ndarray:
        _, best_f = self._intersecter(ray_origins, ray_directions)
        return best_f >= 0


def creer_intersecteur(maillage: trimesh.Trimesh, exiger_embreex: bool = False) -> Any:
    """Construit l'intersecteur de rayons CPU via embreex (repli borne en memoire si absent)."""
    if _EmbreexIntersector is not None:
        return _EmbreexIntersector(maillage)
    if exiger_embreex:
        raise RuntimeError("embreex est requis pour creer l'intersecteur CPU.")
    return _IntersecteurLotsCPU(maillage)


def normales_faces_blocs(
    maillage: trimesh.Trimesh,
    indices_faces: np.ndarray,
    bloc: int = BLOC_NORMALES,
) -> np.ndarray:
    """Calcule les normales unitaires de faces en float32 par blocs (maillages jusqu'a 28M faces).

    Evite d'allouer le cache interne float64 `maillage.face_normals`.
    """
    idx = np.asarray(indices_faces, dtype=np.int64)
    n = len(idx)
    out = np.zeros((n, 3), dtype=np.float32)
    if n == 0:
        return out
    verts = maillage.vertices
    faces = maillage.faces
    for start in range(0, n, int(bloc)):
        end = min(n, start + int(bloc))
        f = faces[idx[start:end]]
        v0 = np.asarray(verts[f[:, 0]], dtype=np.float32)
        v1 = np.asarray(verts[f[:, 1]], dtype=np.float32)
        v2 = np.asarray(verts[f[:, 2]], dtype=np.float32)
        cross = np.cross(v1 - v0, v2 - v0)
        norm = np.linalg.norm(cross, axis=1, keepdims=True)
        out[start:end] = np.where(norm > 1e-12, cross / np.maximum(norm, 1e-12), np.array([0.0, 0.0, 1.0], dtype=np.float32))
    return out


@dataclass
class SceneData:
    """Representation unifiee d'une scene MVPS et de sa calibration (P8, M LED arbitraire)."""

    jeu: str
    objet: str
    tier: str
    dossier: Path
    R: np.ndarray  # (P, 3, 3) float64
    C: np.ndarray  # (P, 3) float64 en mm
    f: float
    cx: float
    cy: float
    largeur: int
    hauteur: int
    led_pos: np.ndarray  # (M, 3) float64 en mm
    led_axe: np.ndarray  # (M, 3) float64
    led_mu: np.ndarray  # (M,) float64
    led_i0: np.ndarray  # (M,) float64
    exclues: np.ndarray  # (P, M) bool
    poses_disponibles: tuple[int, ...]
    maillage: trimesh.Trimesh
    rayons: Any
    est_sphere: bool = False
    centre_sphere: np.ndarray | None = None
    rayon_sphere_mm: float = 0.0

    @property
    def n_leds(self) -> int:
        return int(len(self.led_pos))

    @property
    def n_poses(self) -> int:
        return int(len(self.C))

    def masque(self, pose: int) -> np.ndarray:
        return lire_masque(self.dossier / "masks" / f"pose_{pose:02d}.png")

    def image(self, pose: int, led: int) -> np.ndarray:
        return lire_exr(self.dossier / "images" / f"pose_{pose:02d}" / f"lighting_{led:02d}.exr")

    def noire(self, pose: int) -> np.ndarray:
        return lire_exr(self.dossier / "dark" / f"pose_{pose:02d}.exr")


@lru_cache(maxsize=4)
def _charger_npz_sphere(chemin_str: str) -> dict[str, np.ndarray]:
    with np.load(chemin_str) as z:
        return {k: z[k].copy() for k in z.files}


def _reduire_bloc(arr: np.ndarray, facteur: int) -> np.ndarray:
    h = (arr.shape[0] // facteur) * facteur
    w = (arr.shape[1] // facteur) * facteur
    sub = arr[:h, :w].astype(np.float32)
    return sub.reshape(h // facteur, facteur, w // facteur, facteur, *sub.shape[2:]).mean(axis=(1, 3))


@dataclass
class SceneSphereData(SceneData):
    """Sphere de calibration MARTINE (mate ou brillante), echelle remise en mm via rayon nominal."""

    cas: str = ""
    facteur_reduction: int = 4
    dossier_reduit: Path | None = None

    def _coller_reduit(self, valeurs: np.ndarray, pose: int) -> np.ndarray:
        assert self.dossier_reduit is not None
        z = _charger_npz_sphere(str(self.dossier_reduit / f"vue_{pose:02d}.npz"))
        toile = np.zeros((self.hauteur, self.largeur, *valeurs.shape[2:]), dtype=valeurs.dtype)
        x0, y0 = int(z["origine"][0]), int(z["origine"][1])
        toile[y0 : y0 + valeurs.shape[0], x0 : x0 + valeurs.shape[1]] = valeurs
        return toile

    def masque(self, pose: int) -> np.ndarray:
        if self.dossier_reduit is not None and (self.dossier_reduit / f"vue_{pose:02d}.npz").is_file():
            z = _charger_npz_sphere(str(self.dossier_reduit / f"vue_{pose:02d}.npz"))
            return self._coller_reduit(z["masque"].astype(bool), pose)
        m = lire_masque(self.dossier / "masks" / f"view_{pose:02d}.png")
        return _reduire_bloc(m.astype(np.float32), self.facteur_reduction) > 0.5

    def image(self, pose: int, led: int) -> np.ndarray:
        if self.dossier_reduit is not None and (self.dossier_reduit / f"vue_{pose:02d}.npz").is_file():
            z = _charger_npz_sphere(str(self.dossier_reduit / f"vue_{pose:02d}.npz"))
            return self._coller_reduit(z["images"][led].astype(np.float32), pose)
        img = lire_exr(self.dossier / "images" / f"view_{pose:02d}" / f"lighting_{led:02d}.exr")
        return _reduire_bloc(img, self.facteur_reduction)

    def noire(self, pose: int) -> np.ndarray:
        if self.dossier_reduit is not None and (self.dossier_reduit / f"vue_{pose:02d}.npz").is_file():
            z = _charger_npz_sphere(str(self.dossier_reduit / f"vue_{pose:02d}.npz"))
            return self._coller_reduit(z["noire"].astype(np.float32), pose)
        dk = lire_exr(self.dossier / "dark" / f"view_{pose:02d}.exr")
        return _reduire_bloc(dk, self.facteur_reduction)


def _charger_leds(chemin_json: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    verifier_scene_autorisee(chemin_json)
    data = json.loads(chemin_json.read_text(encoding="utf-8"))
    leds = sorted(data["leds"], key=lambda d: int(d["index"]))
    pos = np.asarray([d["position"] for d in leds], dtype=np.float64)
    axe = np.asarray([d.get("axis", [0.0, 0.0, 1.0]) for d in leds], dtype=np.float64)
    mu = np.asarray([d.get("mu", 0.0) for d in leds], dtype=np.float64)
    i0 = np.asarray([d["I0"] for d in leds], dtype=np.float64)
    return pos, axe, mu, i0


def _charger_exclusions(chemin_json: Path, objet: str, n_poses: int, n_leds: int) -> np.ndarray:
    exclues = np.zeros((n_poses, n_leds), dtype=bool)
    if not chemin_json.is_file():
        return exclues
    data = json.loads(chemin_json.read_text(encoding="utf-8"))
    sources = [data.get("all_objects", {}).get("leds", {})]
    per_obj = data.get("per_object", {}).get("objects", {})
    if objet in per_obj:
        sources.append(per_obj[objet])
    for mapping in sources:
        for led_key, poses in mapping.items():
            led_i = int(led_key)
            if 0 <= led_i < n_leds:
                for p in poses:
                    if 0 <= int(p) < n_poses:
                        exclues[int(p), led_i] = True
    return exclues


def _detecter_poses_disponibles(dossier_mvps: Path, n_poses_sfm: int) -> tuple[int, ...]:
    img_dir = dossier_mvps / "images"
    if not img_dir.is_dir():
        return tuple(range(n_poses_sfm))
    trouvees: list[int] = []
    for p in img_dir.iterdir():
        if not p.is_dir():
            continue
        m = re.match(r"^(?:pose|view)_(\d+)$", p.name)
        if m:
            idx = int(m.group(1))
            if 0 <= idx < n_poses_sfm:
                trouvees.append(idx)
    return tuple(sorted(set(trouvees))) if trouvees else tuple(range(n_poses_sfm))


def resoudre_jeu_scene(objet: str, jeu: str | None = None, root: Path | None = None) -> tuple[str, str]:
    """Resolve automatiquement (jeu, tier) sans utiliser aucun nom ferme."""
    verifier_scene_autorisee(objet)
    base = root if root is not None else racine_donnees()
    if jeu is not None:
        return jeu, ("d4" if jeu == "synthetic-cluster" or objet == "sneakers" else "d8")
    for candidat_jeu in ("synthetic-cluster", "synthetic", "martine"):
        dossier_mvps = base / candidat_jeu / objet / "mvps"
        if dossier_mvps.is_dir():
            for tier in ("d4", "d8"):
                if (dossier_mvps / tier / "sfm.json").is_file():
                    return candidat_jeu, tier
    raise FileNotFoundError(f"Scene introuvable sous {base} : {objet}")


def charger_scene(
    objet: str,
    tier: str | None = None,
    *,
    jeu: str | None = None,
    root: Path | None = None,
    modele_led: str = "anisotropic",
    retournement_w: bool = True,
    exiger_embreex: bool = False,
    maillage_existant: tuple[trimesh.Trimesh, Any] | None = None,
) -> SceneData:
    """Charge une scene synthetic (s00..s07), synthetic-cluster (s09..s15) ou MARTINE autorisee."""
    verifier_scene_autorisee(objet)
    base = root if root is not None else racine_donnees()
    if jeu is None or tier is None:
        j_auto, t_auto = resoudre_jeu_scene(objet, jeu=jeu, root=base)
        jeu = jeu or j_auto
        tier = tier or t_auto
    racine_jeu = base / jeu
    dossier = racine_jeu / objet / "mvps" / tier
    verifier_scene_autorisee(dossier)
    sfm_path = dossier / "sfm.json"
    if not sfm_path.is_file():
        raise FileNotFoundError(f"sfm.json introuvable : {sfm_path}")

    sfm = json.loads(sfm_path.read_text(encoding="utf-8"))
    transformations = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues: dict[int, dict[str, Any]] = {}
    for v in sfm["views"]:
        m = re.search(r"pose_(\d+)", v["path"])
        if m:
            vues[int(m.group(1))] = v
    pose_indices = sorted(vues)
    n_poses = max(pose_indices) + 1
    intr_ids = {v["intrinsicId"] for v in vues.values()}
    if len(intr_ids) != 1:
        raise ValueError(f"Plusieurs jeux d'intrinseques detectes dans {sfm_path}")
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == next(iter(intr_ids)))
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    f = float(intr["focalLength"]) * largeur / float(intr["sensorWidth"])
    cx = largeur / 2.0 + float(intr["principalPoint"][0])
    cy = hauteur / 2.0 + float(intr["principalPoint"][1])

    mat_w = W_CAMERA if retournement_w else np.eye(3, dtype=np.float64)
    R = np.zeros((n_poses, 3, 3), dtype=np.float64)
    C = np.zeros((n_poses, 3), dtype=np.float64)
    for k, v in vues.items():
        tr = transformations[v["poseId"]]
        R[k] = mat_w @ np.asarray(tr["rotation"], dtype=np.float64).reshape(3, 3)
        C[k] = mat_w @ np.asarray(tr["center"], dtype=np.float64)

    # Chercher la calibration des LED (fallback propre sur synthetic/ si synthetic-cluster/ est vide)
    led_json = racine_jeu / "calibration" / "lights" / f"{modele_led}.json"
    if not led_json.is_file() and jeu == "synthetic-cluster":
        led_json = base / "synthetic" / "calibration" / "lights" / f"{modele_led}.json"
    led_pos, led_axe, led_mu, led_i0 = _charger_leds(led_json)
    n_leds = len(led_pos)

    excl_json = racine_jeu / "docs" / "mvps_led_exclusions.json"
    if not excl_json.is_file() and jeu == "synthetic-cluster":
        excl_json = base / "synthetic" / "docs" / "mvps_led_exclusions.json"
    exclues = _charger_exclusions(excl_json, objet, n_poses, n_leds)

    poses_dispo = _detecter_poses_disponibles(dossier, n_poses)

    if maillage_existant is not None:
        maillage, rayons = maillage_existant
    else:
        ply_path = racine_jeu / objet / "gt" / "gt.ply"
        verifier_scene_autorisee(ply_path)
        maillage = trimesh.load(ply_path, process=False)
        rayons = creer_intersecteur(maillage, exiger_embreex=exiger_embreex)

    return SceneData(
        jeu=jeu,
        objet=objet,
        tier=tier,
        dossier=dossier,
        R=R,
        C=C,
        f=f,
        cx=cx,
        cy=cy,
        largeur=largeur,
        hauteur=hauteur,
        led_pos=led_pos,
        led_axe=led_axe,
        led_mu=led_mu,
        led_i0=led_i0,
        exclues=exclues,
        poses_disponibles=poses_dispo,
        maillage=maillage,
        rayons=rayons,
    )


def charger_sphere_calibration(
    cas: str,
    *,
    facteur_reduction: int = 4,
    root: Path | None = None,
    modele_led: str = "anisotropic",
    exiger_embreex: bool = False,
) -> SceneSphereData:
    """Charge une sphere de calibration MARTINE (`lambertian` ou `specular`), echelle en mm."""
    if cas not in RAYON_SPHERE_MM:
        raise ValueError(f"Cas de sphere inconnu : {cas!r} (attendu {list(RAYON_SPHERE_MM)})")
    base = root if root is not None else racine_donnees()
    dossier_sphere = base / "martine" / "calibration" / "spheres" / cas
    dossier_d1 = dossier_sphere / "d1"
    verifier_scene_autorisee(dossier_d1)
    dossier_reduit = base / "derived" / "spheres" / f"{cas}_d{facteur_reduction}"
    utilise_reduit = dossier_reduit.is_dir() and (dossier_reduit / "vue_00.npz").is_file()

    sfm = json.loads((dossier_d1 / "sfm.json").read_text(encoding="utf-8"))
    ajuste = json.loads((dossier_sphere / "sphere.json").read_text(encoding="utf-8"))
    rayon_mm = float(RAYON_SPHERE_MM[cas])
    echelle = rayon_mm / float(ajuste["radius"])
    poses_map = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues_tri = sorted(ajuste["views"], key=lambda v: int(v["view"]))
    ids = [v["poseId"] for v in vues_tri]
    R = np.stack([np.asarray(poses_map[i]["rotation"], dtype=np.float64).reshape(3, 3) for i in ids])
    C = np.stack([np.asarray(poses_map[i]["center"], dtype=np.float64) for i in ids]) * echelle

    intr = sfm["intrinsics"][0]
    largeur_d1, hauteur_d1 = int(intr["width"]), int(intr["height"])
    f_d1 = float(intr["focalLength"]) * largeur_d1 / float(intr["sensorWidth"])
    cx_d1 = largeur_d1 / 2.0 + float(intr["principalPoint"][0])
    cy_d1 = hauteur_d1 / 2.0 + float(intr["principalPoint"][1])

    led_json = base / "martine" / "calibration" / "lights" / f"{modele_led}.json"
    led_pos, led_axe, led_mu, led_i0 = _charger_leds(led_json)
    exclues = np.zeros((len(ids), len(led_pos)), dtype=bool)

    centre = np.asarray(ajuste["centre"], dtype=np.float64) * echelle
    maillage = trimesh.creation.icosphere(subdivisions=6, radius=rayon_mm)
    maillage.apply_translation(centre)
    rayons = creer_intersecteur(maillage, exiger_embreex=exiger_embreex)

    fr = int(facteur_reduction)
    return SceneSphereData(
        jeu="martine_spheres",
        objet=f"sphere_{cas}",
        tier=f"d{fr}",
        dossier=dossier_d1,
        R=R,
        C=C,
        f=f_d1 / fr,
        cx=(cx_d1 - (fr - 1) / 2.0) / fr,
        cy=(cy_d1 - (fr - 1) / 2.0) / fr,
        largeur=largeur_d1 // fr,
        hauteur=hauteur_d1 // fr,
        led_pos=led_pos,
        led_axe=led_axe,
        led_mu=led_mu,
        led_i0=led_i0,
        exclues=exclues,
        poses_disponibles=tuple(range(len(ids))),
        maillage=maillage,
        rayons=rayons,
        est_sphere=True,
        centre_sphere=centre,
        rayon_sphere_mm=rayon_mm,
        cas=cas,
        facteur_reduction=fr,
        dossier_reduit=dossier_reduit if utilise_reduit else None,
    )


def selectionner_poses(scene: SceneData, pose_cible: int = 0, n_vues: int = 8) -> list[int]:
    """Selection deterministe des poses (V = 1 ou V = 8).

    En V = 8 avec pose_cible = 0, utilise POSES_EVAL_V8 si toutes sont disponibles.
    Sinon, effectue une selection gloutonne par ecart angulaire maximal (P8).
    """
    dispo = list(scene.poses_disponibles)
    if pose_cible not in dispo:
        raise ValueError(f"Pose cible {pose_cible} absente des poses disponibles {dispo}")
    if n_vues <= 1 or len(dispo) <= 1:
        return [int(pose_cible)]
    if n_vues == 8 and pose_cible == 0 and all(p in dispo for p in POSES_EVAL_V8):
        return [int(p) for p in POSES_EVAL_V8]
    centres = scene.C[dispo]
    dirs = normer(centres)
    idx_cible = dispo.index(pose_cible)
    ang_cible = np.degrees(np.arccos(np.clip(dirs @ dirs[idx_cible], -1.0, 1.0)))
    ang_all = np.degrees(np.arccos(np.clip(dirs @ dirs.T, -1.0, 1.0)))
    pref = [i for i in range(len(dispo)) if i != idx_cible and 12.0 <= ang_cible[i] <= 62.0]
    sec = [i for i in range(len(dispo)) if i != idx_cible and i not in pref and ang_cible[i] <= 78.0]
    reste = [i for i in range(len(dispo)) if i != idx_cible and i not in pref and i not in sec]
    choisies = [idx_cible]
    for pool in (pref, sec, reste):
        local = list(pool)
        while len(choisies) < n_vues and local:
            meilleur = max(
                local,
                key=lambda i: (min(float(ang_all[i, c]) for c in choisies), -abs(float(ang_cible[i]) - 35.0)),
            )
            choisies.append(meilleur)
            local.remove(meilleur)
    return [int(dispo[i]) for i in choisies]


def charger_pile_exr(
    scene: SceneData,
    pose: int,
    *,
    soustraire_noir: bool = True,
    mode_exr_v1: str | None = None,
    graine_exr_v1: int = 2026,
    n_threads: int = 4,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Charge la pile EXR [M, H, W, 3] d'une pose, le masque bool et les LED exclues."""
    masque = scene.masque(pose)
    n_leds = scene.n_leds

    def _lire(led: int) -> np.ndarray:
        return scene.image(pose, led)

    with ThreadPoolExecutor(max_workers=max(1, int(n_threads))) as pool:
        pile = np.stack(list(pool.map(_lire, range(n_leds))), axis=0).astype(np.float32)
    if soustraire_noir:
        noire = scene.noire(pose).astype(np.float32)
        pile -= noire[None, :, :, :]
    if mode_exr_v1 is not None:
        pile = appliquer_exr_v1(pile, masque, mode_exr_v1, graine=graine_exr_v1)
    return pile, masque, scene.exclues[pose, :n_leds].copy()


def charger_multi_vues(
    scene: SceneData,
    pose_cible: int = 0,
    n_vues: int = 8,
    **kwargs: Any,
) -> dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Charge les piles EXR pour V = 8 poses deterministes ou V = 1 pose cible."""
    poses = selectionner_poses(scene, pose_cible=pose_cible, n_vues=n_vues)
    return {int(p): charger_pile_exr(scene, int(p), **kwargs) for p in poses}


def projeter_points(scene: SceneData, pose: int, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Projette des points 3D (mm, repere maillage) dans la vue pose (pixels x, y et z camera)."""
    pc = (np.asarray(points, dtype=np.float64) - scene.C[pose]) @ scene.R[pose]
    z = pc[:, 2]
    inv_z = np.where(np.abs(z) > 1e-9, 1.0 / np.where(np.abs(z) > 1e-9, z, 1.0), 0.0)
    xy = np.stack([scene.f * pc[:, 0] * inv_z + scene.cx, scene.f * pc[:, 1] * inv_z + scene.cy], axis=1)
    return xy, z


def echantillonner_bilineaire(image: np.ndarray, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Echantillonnage bilineaire d'une image (H, W, C) en coordonnees (x, y) continues."""
    h, w = image.shape[:2]
    x = np.clip(xy[:, 0], 0.0, w - 1.0001)
    y = np.clip(xy[:, 1], 0.0, h - 1.0001)
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0)[:, None].astype(np.float32)
    fy = (y - y0)[:, None].astype(np.float32)
    p00 = image[y0, x0]
    p10 = image[y0, x0 + 1]
    p01 = image[y0 + 1, x0]
    p11 = image[y0 + 1, x0 + 1]
    val = (1.0 - fy) * ((1.0 - fx) * p00 + fx * p10) + fy * ((1.0 - fx) * p01 + fx * p11)
    maxi = np.maximum.reduce([p00.max(axis=-1), p10.max(axis=-1), p01.max(axis=-1), p11.max(axis=-1)])
    return val.astype(np.float32), maxi.astype(np.float32)


def visibilite_leds(
    scene: SceneData,
    points: np.ndarray,
    n_geo: np.ndarray,
    directions_l: np.ndarray,
    distances_d: np.ndarray,
    *,
    decalage_mm: float = DECALAGE_RAYON_MM,
    paquet: int = PAQUET_RAYONS,
) -> np.ndarray:
    """Lance des rayons d'ombre via embreex. Renvoie bool (N_rayons,) = True si occulte avant la LED."""
    n_ray = len(points)
    occ = np.zeros(n_ray, dtype=bool)
    if n_ray == 0:
        return occ
    pts = np.asarray(points, dtype=np.float64)
    ng = np.asarray(n_geo, dtype=np.float64)
    dirs = np.asarray(directions_l, dtype=np.float64)
    dists = np.asarray(distances_d, dtype=np.float64)
    for start in range(0, n_ray, int(paquet)):
        end = min(n_ray, start + int(paquet))
        orig = pts[start:end] + decalage_mm * ng[start:end]
        d_sub = dirs[start:end]
        dist_max = dists[start:end] - 2.0 * decalage_mm
        locs, idx_ray, _ = scene.rayons.intersects_location(orig, d_sub, multiple_hits=False)
        if len(idx_ray) > 0:
            t_hit = np.linalg.norm(locs - orig[idx_ray], axis=1)
            occ[start + idx_ray[t_hit < dist_max[idx_ray]]] = True
    return occ


def visibilite_camera(
    scene: SceneData,
    pose: int,
    points: np.ndarray,
    n_geo: np.ndarray,
    *,
    decalage_mm: float = DECALAGE_RAYON_MM,
    paquet: int = PAQUET_RAYONS,
) -> np.ndarray:
    """Renvoie un masque bool (N,) indiquant quels points 3D sont visibles depuis la pose."""
    pts = np.asarray(points, dtype=np.float64)
    ng = np.asarray(n_geo, dtype=np.float64)
    xy, z = projeter_points(scene, pose, pts)
    dans = (z > 0.0) & (xy[:, 0] >= 0.0) & (xy[:, 0] < scene.largeur - 1) & (xy[:, 1] >= 0.0) & (xy[:, 1] < scene.hauteur - 1)
    vers_cam = scene.C[pose] - pts
    dist = np.linalg.norm(vers_cam, axis=1)
    dirs = vers_cam / np.maximum(dist[:, None], 1e-12)
    face_cam = (dirs * ng).sum(axis=1) > 0.0
    cand = np.flatnonzero(dans & face_cam)
    vis = np.zeros(len(pts), dtype=bool)
    if len(cand) > 0:
        occ = visibilite_leds(scene, pts[cand], ng[cand], dirs[cand], dist[cand], decalage_mm=decalage_mm, paquet=paquet)
        vis[cand[~occ]] = True
    return vis


def lancer_pixels_pose(scene: SceneData, pose: int = 0, pas: int = 1) -> dict[str, Any]:
    """Lancer de rayons CPU (embreex) pour tous les pixels du masque de la pose cible."""
    masque = scene.masque(pose)
    m_lance = masque
    if pas > 1:
        grille = np.zeros_like(masque, dtype=bool)
        grille[::pas, ::pas] = True
        m_lance = masque & grille
    vy, vx = np.nonzero(m_lance)
    n_ray = len(vy)
    locs_out = np.empty((n_ray, 3), dtype=np.float32)
    faces_out = np.full(n_ray, -1, dtype=np.int32)
    dirs_out = np.empty((n_ray, 3), dtype=np.float32)
    for start in range(0, n_ray, PAQUET_RAYONS):
        end = min(n_ray, start + PAQUET_RAYONS)
        d_loc = np.stack(
            [(vx[start:end] - scene.cx) / scene.f, (vy[start:end] - scene.cy) / scene.f, np.ones(end - start)],
            axis=1,
        )
        dirs = normer(d_loc @ scene.R[pose].T)
        dirs_out[start:end] = dirs.astype(np.float32)
        orig = np.broadcast_to(scene.C[pose], dirs.shape)
        locs, idx_ray, faces = scene.rayons.intersects_location(orig, dirs, multiple_hits=False)
        if len(idx_ray) > 0:
            # Garder le premier hit le plus proche si plusieurs hits retournes
            t_hit = np.linalg.norm(locs - scene.C[pose], axis=1)
            ordre = np.argsort(t_hit)
            idx_ray = idx_ray[ordre]
            locs = locs[ordre]
            faces = faces[ordre]
            _, uniq = np.unique(idx_ray, return_index=True)
            i_u = start + idx_ray[uniq]
            locs_out[i_u] = locs[uniq].astype(np.float32)
            faces_out[i_u] = faces[uniq].astype(np.int32)

    ok = faces_out >= 0
    hit_y = vy[ok].astype(np.int32)
    hit_x = vx[ok].astype(np.int32)
    points = locs_out[ok]
    faces_hit = faces_out[ok]
    dirs_hit = dirs_out[ok]

    if scene.est_sphere and scene.centre_sphere is not None:
        normales = normer(points.astype(np.float64) - scene.centre_sphere[None, :]).astype(np.float32)
    else:
        normales = normales_faces_blocs(scene.maillage, faces_hit)
    flip = ((normales * (-dirs_hit)).sum(axis=1)) < 0.0
    normales[flip] *= -1.0

    dist_cam = np.linalg.norm(scene.C[pose][None, :].astype(np.float32) - points, axis=1)
    pas_mm = float(np.median(dist_cam) / scene.f) if len(dist_cam) else 0.5
    return {
        "masque": masque,
        "hit_y": hit_y,
        "hit_x": hit_x,
        "points": points,
        "normales": normales,
        "faces": faces_hit,
        "pas_mm": pas_mm,
    }


def mesures_pose_depuis_pile(
    scene: SceneData,
    pose: int,
    points: np.ndarray,
    normales: np.ndarray,
    n_geo: np.ndarray,
    pile_exr: np.ndarray,
    *,
    visible: np.ndarray | None = None,
    seuil_saturation: float = 0.90,
    verifier_ombres: bool = True,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Calcule les grandeurs photometriques et angles physiques sur une pile EXR deja chargee."""
    pts = np.asarray(points, dtype=np.float64)
    n_arr = np.asarray(normales, dtype=np.float64)
    ng = np.asarray(n_geo, dtype=np.float64)
    if visible is None:
        visible = visibilite_camera(scene, pose, pts, ng)
    idx = np.flatnonzero(visible)
    if len(idx) == 0:
        n_leds = scene.n_leds
        return idx, {
            "obs_pixel": np.zeros((0, 2), dtype=np.float32),
            "nv": np.zeros((0,), dtype=np.float32),
            "l": np.zeros((0, n_leds, 3), dtype=np.float32),
            "d": np.zeros((0, n_leds), dtype=np.float32),
            "E": np.zeros((0, n_leds), dtype=np.float32),
            "nl": np.zeros((0, n_leds), dtype=np.float32),
            "nh": np.zeros((0, n_leds), dtype=np.float32),
            "theta_h": np.zeros((0, n_leds), dtype=np.float32),
            "theta_d": np.zeros((0, n_leds), dtype=np.float32),
            "angle_lh": np.zeros((0, n_leds), dtype=np.float32),
            "rvb": np.zeros((0, n_leds, 3), dtype=np.float32),
            "rvb_E": np.zeros((0, n_leds, 3), dtype=np.float32),
            "drapeaux": np.zeros((0, n_leds), dtype=np.uint8),
            "led_ids": np.arange(n_leds, dtype=np.int32),
        }

    p_v, n_v, ng_v = pts[idx], n_arr[idx], ng[idx]
    xy, _ = projeter_points(scene, pose, p_v)
    v = normer(scene.C[pose] - p_v)
    sources = scene.C[pose] + scene.led_pos @ scene.R[pose].T
    axes = scene.led_axe @ scene.R[pose].T

    l_vec = sources[None, :, :] - p_v[:, None, :]
    d = np.linalg.norm(l_vec, axis=-1)
    l_dir = l_vec / np.maximum(d[..., None], 1e-12)
    E = scene.led_i0[None, :] * (np.clip(-(l_dir * axes[None, :, :]).sum(axis=-1), 0.0, None) ** scene.led_mu[None, :]) / np.maximum(d ** 2, 1e-12)
    nl = (l_dir * n_v[:, None, :]).sum(axis=-1)
    nv = (n_v * v).sum(axis=-1)
    h = normer(l_dir + v[:, None, :])
    nh = np.clip((h * n_v[:, None, :]).sum(axis=-1), -1.0, 1.0)
    lh = np.clip((l_dir * h).sum(axis=-1), -1.0, 1.0)
    theta_h = np.degrees(np.arccos(nh))
    theta_d = np.degrees(np.arccos(lh))

    n_leds = scene.n_leds
    drapeaux = np.zeros((len(idx), n_leds), dtype=np.uint8)
    drapeaux[nl <= 0.0] |= NL_NEGATIF
    face_eclairee = (l_dir * ng_v[:, None, :]).sum(axis=-1) > 0.0
    drapeaux[(nl > 0.0) & (~face_eclairee)] |= OMBRE
    if verifier_ombres:
        ii, ll = np.nonzero((nl > 0.0) & face_eclairee)
        if len(ii) > 0:
            occ = visibilite_leds(scene, p_v[ii], ng_v[ii], l_dir[ii, ll], d[ii, ll])
            drapeaux[ii[occ], ll[occ]] |= OMBRE
    drapeaux[:, scene.exclues[pose, :n_leds]] |= LED_EXCLUE

    rvb = np.empty((len(idx), n_leds, 3), dtype=np.float32)
    for led in range(n_leds):
        val, maxi = echantillonner_bilineaire(pile_exr[led], xy)
        rvb[:, led, :] = val
        drapeaux[maxi >= float(seuil_saturation), led] |= SATURE

    rvb_E = np.divide(rvb, E[..., None].astype(np.float32), out=np.zeros_like(rvb), where=E[..., None] > 0.0)
    return idx, {
        "obs_pixel": xy.astype(np.float32),
        "nv": nv.astype(np.float32),
        "l": l_dir.astype(np.float32),
        "d": d.astype(np.float32),
        "E": E.astype(np.float32),
        "nl": nl.astype(np.float32),
        "nh": nh.astype(np.float32),
        "theta_h": theta_h.astype(np.float32),
        "theta_d": theta_d.astype(np.float32),
        "angle_lh": theta_d.astype(np.float32),
        "rvb": rvb,
        "rvb_E": rvb_E,
        "drapeaux": drapeaux,
        "led_ids": np.arange(n_leds, dtype=np.int32),
    }


def mesures_pose(
    scene: SceneData,
    pose: int,
    points: np.ndarray,
    normales: np.ndarray,
    n_geo: np.ndarray,
    *,
    visible: np.ndarray | None = None,
    soustraire_noir: bool = True,
    seuil_saturation: float = 0.90,
    mode_exr_v1: str | None = None,
    graine_exr_v1: int = 2026,
    verifier_ombres: bool = True,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Charge la pile EXR d'une pose (optionnellement transformee exr_v1) et mesure les points."""
    pile, _, _ = charger_pile_exr(
        scene,
        pose,
        soustraire_noir=soustraire_noir,
        mode_exr_v1=mode_exr_v1,
        graine_exr_v1=graine_exr_v1,
    )
    return mesures_pose_depuis_pile(
        scene,
        pose,
        points,
        normales,
        n_geo,
        pile,
        visible=visible,
        seuil_saturation=seuil_saturation,
        verifier_ombres=verifier_ombres,
    )
